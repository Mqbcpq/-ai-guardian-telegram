import hmac
import json
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from sqlalchemy import select
from app.config import settings
from app.db import init_db, SessionLocal, engine
from app.models import ChatSettings, Appeal, ModerationEvent, CustomRule, ModeratorRole, QuarantineCase, MemberState
from app.moderation import evaluate, report_counts
from app.features import (duplicate_fingerprint, link_risk, extract_urls, remember_context,
                          image_needs_review, behavior_burst, finglish_hint,
                          custom_rule_match)
from app.telegram import (send_message, delete_message, mute_member, ban_member, get_chat_member,
                          get_chat_administrators, answer_callback, register_webhook)
from app.integrations import check_url_reputation, inspect_telegram_photo, send_outage_alert, cache_client, shared_duplicate_seen
from app.scheduler import start_scheduler, stop_scheduler

FEATURES = (
    "anti_raid", "welcome", "smart_help", "context_memory", "finglish_detection",
    "sarcasm_detection", "wave_detection", "image_moderation", "link_reputation",
    "duplicate_detection", "behavior_anomaly", "impersonation_guard", "quarantine",
    "advanced_panel", "role_permissions", "ticket_appeals", "analytics", "custom_rules",
    "multi_group", "personalized_welcome", "rules_assistant", "health_monitor", "simulation_mode"
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.telegram_bot_token and settings.telegram_webhook_secret:
        base_url = settings.public_base_url.rstrip("/") or "https://ai-guardian-telegram.onrender.com"
        try:
            await register_webhook(f"{base_url}/telegram/webhook", settings.telegram_webhook_secret)
            print("Telegram webhook registered.")
        except Exception as exc:
            # Keep the health endpoint available so configuration/API errors are diagnosable.
            print(f"Telegram webhook registration failed: {type(exc).__name__}: {exc}")
    else:
        print("Telegram webhook not registered: bot token or webhook secret is missing.")
    start_scheduler()
    yield
    stop_scheduler()

app = FastAPI(title="AI Guardian", version="0.5.0", lifespan=lifespan)


@app.get("/dashboard")
async def dashboard(x_dashboard_token: str | None = Header(default=None)):
    if not settings.dashboard_token or not x_dashboard_token or not hmac.compare_digest(settings.dashboard_token, x_dashboard_token):
        raise HTTPException(status_code=401, detail="dashboard access denied")
    session = SessionLocal()
    try:
        chat_ids = session.scalars(select(ChatSettings.chat_id)).all()
        event_chats = session.scalars(select(ModerationEvent.chat_id).distinct()).all()
        all_chats = sorted(set(chat_ids) | set(event_chats))
        groups = []
        for chat_id in all_chats:
            recent = report_counts(int(chat_id), 7)
            groups.append({"chat_id": chat_id, "events_last_7_days": recent["total"], "actions": recent["counts"]})
        return {"groups": groups, "group_count": len(groups), "privacy": "chat IDs only; no message text"}
    finally:
        session.close()

@app.get("/")
async def root():
    return {"name": "AI Guardian", "status": "running", "version": "0.5.0"}

@app.get("/health")
async def health():
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
        cache = await cache_client()
        redis_status = "ok" if cache else ("not_configured" if not settings.redis_url else "unavailable")
        if cache is not None:
            await cache.aclose()
        if settings.redis_url and redis_status == "unavailable":
            await send_outage_alert("AI Guardian health check degraded: configured Redis is unavailable")
            raise HTTPException(status_code=503, detail={"database": "ok", "redis": "unavailable"})
        return {"status": "ok", "database": "ok", "redis": redis_status}
    except Exception:
        await send_outage_alert("AI Guardian health check failed: database unavailable")
        raise HTTPException(status_code=503, detail="database unavailable")

def _settings(chat_id: int):
    session = SessionLocal()
    try:
        value = session.get(ChatSettings, str(chat_id))
        if value is None:
            value = ChatSettings(chat_id=str(chat_id))
            session.add(value)
            session.commit()
        return {key: bool(getattr(value, key)) for key in FEATURES}
    finally:
        session.close()

def _is_admin(status: str):
    return status in {"creator", "administrator"}

async def _admin(chat_id: int, user_id: int):
    try:
        return _is_admin((await get_chat_member(chat_id, user_id)).get("status", ""))
    except Exception:
        return False

async def _can_review(chat_id: int, user_id: int):
    if await _admin(chat_id, user_id):
        return True
    session = SessionLocal()
    try:
        role = session.scalar(select(ModeratorRole).where(
            ModeratorRole.chat_id == str(chat_id), ModeratorRole.user_id == str(user_id)))
        return bool(role and role.role in {"reviewer", "moderator"})
    finally:
        session.close()

def _panel_markup(flags):
    labels = {
        "anti_raid":"ضدحمله", "welcome":"خوشامدگویی", "smart_help":"راهنمای هوشمند",
        "context_memory":"حافظه زمینه", "finglish_detection":"فینگلیش", "sarcasm_detection":"کنایه",
        "wave_detection":"موج تخلف", "image_moderation":"بررسی تصویر", "link_reputation":"بررسی لینک",
        "duplicate_detection":"تبلیغ تکراری", "behavior_anomaly":"رفتار غیرعادی",
        "impersonation_guard":"جعل هویت", "quarantine":"قرنطینه", "advanced_panel":"پنل پیشرفته",
        "role_permissions":"سطوح دسترسی", "ticket_appeals":"تیکت اعتراض", "analytics":"تحلیل آمار",
        "custom_rules":"قوانین سفارشی", "multi_group":"چندگروهی",
        "personalized_welcome":"خوشامد شخصی", "rules_assistant":"دستیار قوانین",
        "health_monitor":"سلامت سرویس", "simulation_mode":"حالت آزمایشی"
    }
    rows = [[{"text": f"{label}: {'روشن' if flags.get(key) else 'خاموش'}",
              "callback_data": f"toggle:{key}"}] for key, label in labels.items()]
    rows.append([{"text":"گزارش ۲۴ ساعت","callback_data":"report:1"},
                 {"text":"گزارش ۷ روز","callback_data":"report:7"}])
    return {"inline_keyboard": rows}

def _event(chat_id, user_id, message_id, category, action, explanation, confidence=0.65):
    session = SessionLocal()
    try:
        session.add(ModerationEvent(chat_id=str(chat_id), user_id=str(user_id),
            message_id=str(message_id), category=category, confidence=confidence,
            action=action, explanation=str(explanation)[:500]))
        session.commit()
    finally:
        session.close()

async def _auto_remove_and_warn(chat_id, user_id, message_id, category, reason):
    """Remove a confirmed text violation, count a warning, and apply the configured third-strike ban."""
    try:
        await delete_message(chat_id, message_id)
        deleted = True
    except Exception as exc:
        deleted = False
        _event(chat_id, user_id, message_id, category, "delete_failed", type(exc).__name__)
    session = SessionLocal()
    try:
        state = session.scalar(select(MemberState).where(
            MemberState.chat_id == str(chat_id), MemberState.user_id == str(user_id)))
        if state is None:
            state = MemberState(chat_id=str(chat_id), user_id=str(user_id), warnings=1)
            session.add(state)
        else:
            state.warnings += 1
        warnings = state.warnings
        session.add(ModerationEvent(chat_id=str(chat_id), user_id=str(user_id),
            message_id=str(message_id), category=category, confidence=0.9,
            action="delete_warn", explanation=str(reason)[:500]))
        session.commit()
    finally:
        session.close()
    if warnings >= settings.warnings_before_mute:
        try:
            await ban_member(chat_id, user_id, settings.ban_hours)
            await send_message(chat_id, f"⛔ پس از {warnings} اخطار، کاربر برای {settings.ban_hours} ساعت محروم شد.")
        except Exception as exc:
            _event(chat_id, user_id, message_id, category, "ban_failed", type(exc).__name__)
            await send_message(chat_id, f"⚠️ پیام {'حذف شد' if deleted else 'حذف نشد'}. اخطار {warnings} ثبت شد؛ بن ناموفق بود، مجوز Ban users را بررسی کنید.")
    else:
        status = "پیام حذف شد" if deleted else "حذف پیام ناموفق بود؛ مجوز Delete messages را بررسی کنید"
        await send_message(chat_id, f"⚠️ {status}. اخطار {warnings} از {settings.warnings_before_mute} ثبت شد.")

async def _quarantine_notice(chat_id, user_id, message_id, reason):
    session = SessionLocal()
    try:
        case = QuarantineCase(chat_id=str(chat_id), user_id=str(user_id),
            message_id=str(message_id), reason=str(reason)[:500])
        session.add(case)
        session.commit()
        case_id = case.id
    finally:
        session.close()
    await send_message(chat_id,
        f"🔎 مورد شماره {case_id} برای بررسی مدیر علامت‌گذاری شد. تا تصمیم مدیر اقدامی تنبیهی انجام نمی‌شود.",
        reply_markup={"inline_keyboard":[[
            {"text":"محدودیت موقت","callback_data":f"quarantine:{case_id}:restrict"},
            {"text":"رد گزارش","callback_data":f"quarantine:{case_id}:dismiss"}]]})

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    expected = settings.telegram_webhook_secret
    if not expected or not x_telegram_bot_api_secret_token or not hmac.compare_digest(expected, x_telegram_bot_api_secret_token):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    update = await request.json()

    callback = update.get("callback_query")
    if callback:
        data = callback.get("data", "")
        actor = callback.get("from", {})
        msg = callback.get("message", {})
        chat_id = (msg.get("chat") or {}).get("id")
        user_id = actor.get("id", 0)
        if not chat_id or not await _can_review(chat_id, user_id):
            await answer_callback(callback["id"], "دسترسی لازم را ندارید.")
            return {"ok": True}
        if data.startswith("toggle:"):
            if not await _admin(chat_id, user_id):
                await answer_callback(callback["id"], "فقط مدیر اصلی می‌تواند تنظیمات را تغییر دهد.")
                return {"ok": True}
            key = data.split(":", 1)[1]
            if key in FEATURES:
                session = SessionLocal()
                try:
                    cfg = session.get(ChatSettings, str(chat_id)) or ChatSettings(chat_id=str(chat_id))
                    setattr(cfg, key, not bool(getattr(cfg, key)))
                    session.add(cfg)
                    session.commit()
                    flags = {name: bool(getattr(cfg, name)) for name in FEATURES}
                finally:
                    session.close()
                await send_message(chat_id, "تنظیمات به‌روزرسانی شد.", reply_markup=_panel_markup(flags))
        elif data.startswith("report:"):
            days = int(data.split(":", 1)[1])
            report = report_counts(chat_id, days)
            await send_message(chat_id, f"گزارش {days} روز اخیر\nرویدادها: {report['total']}\nجزئیات: {report['counts']}")
        elif data.startswith("appeal:"):
            appeal_id = int(data.split(":", 1)[1])
            session = SessionLocal()
            try:
                item = session.get(Appeal, appeal_id)
                if item and item.chat_id == str(chat_id):
                    item.status = "reviewed"
                    session.commit()
                    await send_message(chat_id, f"اعتراض شماره {appeal_id} بررسی‌شده ثبت شد.")
            finally:
                session.close()
        elif data.startswith("quarantine:"):
            _, raw_id, decision = data.split(":", 2)
            session = SessionLocal()
            try:
                case = session.get(QuarantineCase, int(raw_id))
                if not case or case.chat_id != str(chat_id) or case.status != "pending":
                    await answer_callback(callback["id"], "این مورد قبلاً بررسی شده یا وجود ندارد.")
                    return {"ok": True}
                if decision == "restrict":
                    # Reviewers may triage cases, but only a real Telegram group
                    # administrator may approve a restriction.
                    if not await _admin(chat_id, user_id):
                        await answer_callback(callback["id"], "اعمال محدودیت فقط با تأیید مدیر اصلی مجاز است.")
                        return {"ok": True}
                    try:
                        await mute_member(chat_id, int(case.user_id), settings.mute_minutes)
                        case.status = "restricted_by_admin"
                        _event(chat_id, case.user_id, case.message_id, "quarantine", "admin_mute", "Approved by group moderator")
                    except Exception:
                        await answer_callback(callback["id"], "اعمال محدودیت ناموفق بود؛ دسترسی ربات را بررسی کنید.")
                        return {"ok": True}
                else:
                    case.status = "dismissed"
                session.commit()
            finally:
                session.close()
            await send_message(chat_id, f"پرونده قرنطینه {raw_id}: {case.status}")
        await answer_callback(callback["id"])
        return {"ok": True}

    message = update.get("message") or update.get("edited_message")
    if not message:
        return {"ok": True}
    chat, sender = message.get("chat", {}), message.get("from", {})
    text = message.get("text") or message.get("caption") or ""
    chat_id, user_id, message_id = chat.get("id"), sender.get("id"), message.get("message_id")
    if not chat_id or not user_id or not message_id:
        return {"ok": True}

    new_members = message.get("new_chat_members") or []
    if new_members:
        flags = _settings(chat_id)
        if flags["welcome"] and flags["personalized_welcome"]:
            for newcomer in new_members:
                await send_message(chat_id, f"به گروه خوش آمدی، {newcomer.get('first_name', 'دوست عزیز')}! برای آشنایی با قوانین از /rules استفاده کن.")
        if flags["impersonation_guard"]:
            try:
                admins = await get_chat_administrators(chat_id)
                admin_ids = {a.get("user", {}).get("id") for a in admins}
                admin_names = {str(a.get("user", {}).get("first_name", "")).casefold()
                               for a in admins if a.get("user", {}).get("id") not in {n.get("id") for n in new_members}}
                for newcomer in new_members:
                    if newcomer.get("id") not in admin_ids and str(newcomer.get("first_name", "")).casefold() in admin_names:
                        await send_message(chat_id, "⚠️ نام عضو تازه‌وارد شبیه نام مدیر است؛ این فقط یک هشدار ظاهری است و هویت را ثابت نمی‌کند.")
            except Exception:
                pass
        return {"ok": True}

    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        args = text.partition(" ")[2].strip()
        if command in {"/help", "/start"}:
            await send_message(chat_id, "🛡 AI Guardian v0.5\n/help | /status | /rules\n/panel | /report | /weekly\n/appeal متن | /appeals\n/rule_add عبارت | /rule_list | /rule_remove شناسه\n/mod_grant شناسه reviewer|moderator | /mod_revoke شناسه\n/backup | /restore JSON")
        elif command == "/status":
            flags = _settings(chat_id)
            mode = "آزمایشی (اقدام واقعی انجام نمی‌شود)" if flags["simulation_mode"] else "عملیاتی (حذف و اخطار فعال است)"
            await send_message(chat_id, f"وضعیت: فعال\nهوش مصنوعی: {'فعال' if settings.ai_enabled else 'غیرفعال'}\nحالت نظارت: {mode}\nبن موقت پس از {settings.warnings_before_mute} اخطار: {settings.ban_hours} ساعت")
        elif command == "/rules":
            session = SessionLocal()
            try:
                rules = session.scalars(select(CustomRule).where(CustomRule.chat_id == str(chat_id), CustomRule.enabled == True)).all()
                custom = "\n".join(f"• {r.phrase}" for r in rules[:20])
            finally:
                session.close()
            await send_message(chat_id, "قوانین پایه: فحاشی، توهین هدفمند، اسپم و کلاهبرداری ممنوع؛ شوخی و اختلاف نظر معمولی تخلف نیست.\nقوانین گروه:\n" + (custom or "هنوز قانون سفارشی ثبت نشده است."))
        elif command == "/panel":
            if await _admin(chat_id, user_id):
                await send_message(chat_id, "پنل مدیریت AI Guardian", reply_markup=_panel_markup(_settings(chat_id)))
            else:
                await send_message(chat_id, "این دستور فقط برای مدیران گروه است.")
        elif command in {"/report", "/weekly"}:
            if await _can_review(chat_id, user_id):
                days = 7 if command == "/weekly" else 1
                report = report_counts(chat_id, days)
                await send_message(chat_id, f"گزارش {days} روز اخیر\nرویدادها: {report['total']}\nاقدامات: {report['counts']}")
            else:
                await send_message(chat_id, "گزارش فقط برای مدیران و ناظران مجاز است.")
        elif command == "/appeal":
            if args:
                session = SessionLocal()
                try:
                    session.add(Appeal(chat_id=str(chat_id), user_id=str(user_id), message=args[:2000]))
                    session.commit()
                finally:
                    session.close()
                await send_message(chat_id, "اعتراض ثبت شد. مدیران می‌توانند آن را بررسی کنند.")
            else:
                await send_message(chat_id, "روش ثبت: /appeal توضیح اعتراض")
        elif command == "/appeals":
            if await _can_review(chat_id, user_id):
                session = SessionLocal()
                try:
                    items = session.scalars(select(Appeal).where(Appeal.chat_id == str(chat_id), Appeal.status == "open").order_by(Appeal.id.desc()).limit(10)).all()
                    if not items:
                        await send_message(chat_id, "اعتراض بازی وجود ندارد.")
                    for item in items:
                        await send_message(chat_id, f"اعتراض #{item.id} (شناسه کاربر: {item.user_id}): {item.message[:500]}",
                            reply_markup={"inline_keyboard":[[{"text":"ثبت بررسی","callback_data":f"appeal:{item.id}"}]]})
                finally:
                    session.close()
            else:
                await send_message(chat_id, "فقط مدیران و ناظران مجاز دسترسی دارند.")
        elif command == "/rule_add":
            if await _admin(chat_id, user_id) and args:
                session = SessionLocal()
                try:
                    session.add(CustomRule(chat_id=str(chat_id), phrase=args[:180], created_by=str(user_id)))
                    session.commit()
                finally:
                    session.close()
                await send_message(chat_id, "قانون سفارشی اضافه شد. این عبارت برای علامت‌گذاری و بررسی استفاده می‌شود، نه حذف خودکار.")
            else:
                await send_message(chat_id, "فقط مدیر گروه می‌تواند قانون اضافه کند. روش: /rule_add عبارت")
        elif command == "/rule_list":
            if await _admin(chat_id, user_id):
                session = SessionLocal()
                try:
                    rules = session.scalars(select(CustomRule).where(CustomRule.chat_id == str(chat_id), CustomRule.enabled == True)).all()
                    result = "\n".join(f"{r.id}: {r.phrase}" for r in rules) or "قانونی ثبت نشده است."
                finally:
                    session.close()
                await send_message(chat_id, result[:3500])
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        elif command == "/rule_remove":
            if await _admin(chat_id, user_id):
                try:
                    rule_id = int(args)
                    session = SessionLocal()
                    try:
                        rule = session.get(CustomRule, rule_id)
                        if rule and rule.chat_id == str(chat_id):
                            rule.enabled = False
                            session.commit()
                            outcome = "قانون غیرفعال شد."
                        else:
                            outcome = "قانون پیدا نشد."
                    finally:
                        session.close()
                    await send_message(chat_id, outcome)
                except ValueError:
                    await send_message(chat_id, "روش: /rule_remove شناسه")
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        elif command == "/mod_grant":
            if await _admin(chat_id, user_id):
                parts = args.split()
                if len(parts) == 2 and parts[1] in {"reviewer", "moderator"} and parts[0].lstrip("-").isdigit():
                    session = SessionLocal()
                    try:
                        session.add(ModeratorRole(chat_id=str(chat_id), user_id=parts[0], role=parts[1], granted_by=str(user_id)))
                        session.commit()
                    finally:
                        session.close()
                    await send_message(chat_id, "نقش ثبت شد. ناظر می‌تواند گزارش‌ها و اعتراض‌ها را بررسی کند؛ تغییر تنظیمات همچنان فقط برای مدیر اصلی است.")
                else:
                    await send_message(chat_id, "روش: /mod_grant شناسه reviewer یا /mod_grant شناسه moderator")
            else:
                await send_message(chat_id, "فقط مدیر اصلی می‌تواند نقش بدهد.")
        elif command == "/mod_revoke":
            if await _admin(chat_id, user_id):
                session = SessionLocal()
                try:
                    role = session.scalar(select(ModeratorRole).where(ModeratorRole.chat_id == str(chat_id), ModeratorRole.user_id == args))
                    if role:
                        session.delete(role)
                        session.commit()
                        outcome = "دسترسی ناظر لغو شد."
                    else:
                        outcome = "نقشی برای این شناسه پیدا نشد."
                finally:
                    session.close()
                await send_message(chat_id, outcome)
            else:
                await send_message(chat_id, "فقط مدیر اصلی می‌تواند نقش لغو کند.")
        elif command == "/backup":
            if await _admin(chat_id, user_id):
                session = SessionLocal()
                try:
                    cfg = session.get(ChatSettings, str(chat_id))
                    flags = {key: bool(getattr(cfg, key)) for key in FEATURES} if cfg else _settings(chat_id)
                    rules = session.scalars(select(CustomRule).where(CustomRule.chat_id == str(chat_id), CustomRule.enabled == True)).all()
                    backup = {"chat_id":str(chat_id), "flags":flags, "rules":[r.phrase for r in rules]}
                finally:
                    session.close()
                await send_message(chat_id, "پشتیبان تنظیمات:\n" + json.dumps(backup, ensure_ascii=False)[:3500])
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        elif command == "/restore":
            if await _admin(chat_id, user_id):
                try:
                    data = json.loads(args)
                    if not isinstance(data, dict):
                        raise ValueError("invalid backup")
                    flags = data.get("flags")
                    rules = data.get("rules", [])
                    if str(data.get("chat_id")) != str(chat_id) or not isinstance(flags, dict):
                        raise ValueError("backup belongs to another group or has invalid flags")
                    if any(key not in FEATURES or not isinstance(value, bool) for key, value in flags.items()):
                        raise ValueError("invalid flags")
                    if not isinstance(rules, list) or len(rules) > 100:
                        raise ValueError("invalid rules")
                    if any(not isinstance(phrase, str) or not phrase.strip() or len(phrase) > 180 for phrase in rules):
                        raise ValueError("invalid rule entry")
                    session = SessionLocal()
                    try:
                        cfg = session.get(ChatSettings, str(chat_id)) or ChatSettings(chat_id=str(chat_id))
                        for key, value in flags.items():
                            setattr(cfg, key, value)
                        session.add(cfg)
                        session.query(CustomRule).filter(CustomRule.chat_id == str(chat_id)).delete()
                        for phrase in rules:
                            session.add(CustomRule(chat_id=str(chat_id), phrase=phrase, created_by=str(user_id)))
                        session.commit()
                    except Exception:
                        session.rollback()
                        raise
                    finally:
                        session.close()
                    await send_message(chat_id, "تنظیمات و قوانین پشتیبان بازیابی شدند.")
                except Exception:
                    await send_message(chat_id, "پشتیبان معتبر نیست یا با این گروه مطابقت ندارد.")
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        return {"ok": True}

    if sender.get("is_bot"):
        return {"ok": True}
    if not text.strip() and not image_needs_review(message):
        return {"ok": True}
    try:
        member = await get_chat_member(chat_id, user_id)
        is_admin = _is_admin(member.get("status", ""))
    except Exception:
        return {"ok": True}
    if is_admin:
        return {"ok": True}

    flags = _settings(chat_id)
    if flags["smart_help"] and text.strip().lower() in {"قوانین", "راهنما", "help"}:
        await send_message(chat_id, "برای دیدن قوانین گروه /rules را بزنید.")
        return {"ok": True}

    if flags["anti_raid"] and flags["behavior_anomaly"] and behavior_burst(chat_id, user_id, limit=8, window=10):
        _event(chat_id, user_id, message_id, "spam", "would_slow_down" if flags["simulation_mode"] else "burst_review", "Per-user burst heuristic")
        if not flags["simulation_mode"]:
            await _quarantine_notice(chat_id, user_id, message_id, "Unusual message burst; moderator review required.")
        return {"ok": True}

    if flags["image_moderation"] and image_needs_review(message):
        photos = message.get("photo") or []
        file_id = photos[-1].get("file_id") if photos else (message.get("document") or {}).get("file_id")
        if file_id:
            try:
                image_result = await inspect_telegram_photo(file_id)
                if image_result.get("verdict") in {"review", "harmful"}:
                    await _quarantine_notice(chat_id, user_id, message_id,
                        "Image model review signal: " + str(image_result.get("reason", "uncertain"))[:220])
                return {"ok": True}
            except Exception:
                await _quarantine_notice(chat_id, user_id, message_id, "Image provider unavailable; human review required.")
                return {"ok": True}
        await _quarantine_notice(chat_id, user_id, message_id, "Image could not be retrieved; human review required.")
        return {"ok": True}

    session = SessionLocal()
    try:
        rules = session.scalars(select(CustomRule).where(CustomRule.chat_id == str(chat_id), CustomRule.enabled == True)).all()
        phrases = [rule.phrase for rule in rules]
    finally:
        session.close()
    matched_rule = custom_rule_match(text, phrases) if flags["custom_rules"] else None
    if matched_rule:
        _event(chat_id, user_id, message_id, "custom_rule", "flag", f"Matched custom phrase: {matched_rule}")
        if not flags["simulation_mode"]:
            await _auto_remove_and_warn(chat_id, user_id, message_id, "custom_rule", f"Matched group rule: {matched_rule}")
        return {"ok": True}

    duplicate = False
    if flags["duplicate_detection"]:
        digest, duplicate = duplicate_fingerprint(chat_id, text)
        shared_duplicate = await shared_duplicate_seen(chat_id, digest)
        if shared_duplicate is not None:
            duplicate = shared_duplicate
    link_reasons = link_risk(text) if flags["link_reputation"] else []
    if flags["link_reputation"]:
        urls = extract_urls(text, limit=3)
        for raw_url in urls:
            checked = await check_url_reputation(raw_url if "://" in raw_url else "http://" + raw_url)
            if checked.get("verdict") == "flagged":
                link_reasons.append("live_reputation_flagged")
    reply = message.get("reply_to_message") or {}
    context = (reply.get("text") or reply.get("caption") or "")[:1200]
    if flags["context_memory"]:
        context = (context + "\n" + remember_context(chat_id, user_id, text))[-1800:]
    if flags["finglish_detection"] and finglish_hint(text):
        context += "\nNote: likely Finglish transliteration; interpret language context carefully."
    verdict = await evaluate(chat_id, user_id, message_id, text, is_admin, context, simulation=flags["simulation_mode"])

    if duplicate or link_reasons:
        _event(chat_id, user_id, message_id, "duplicate" if duplicate else "link_review",
               "review" if flags["simulation_mode"] else "flag",
               {"duplicate":duplicate, "link_review_reasons":link_reasons})
        if flags["simulation_mode"]:
            return {"ok": True}
        await _auto_remove_and_warn(chat_id, user_id, message_id,
            "duplicate" if duplicate else "suspicious_link",
            f"Duplicate/link signal: {link_reasons}")
        return {"ok": True}

    action = verdict["action"]
    if action == "delete":
        deleted = True
        try:
            await delete_message(chat_id, message_id)
        except Exception as exc:
            deleted = False
            _event(chat_id, user_id, message_id, verdict.get("category", "moderation"), "delete_failed", type(exc).__name__)
        notice = "پیام حذف شد." if deleted else "ربات نتوانست پیام را حذف کند؛ مجوز حذف پیام را بررسی کنید."
        await send_message(chat_id, f"⚠️ {notice} دسته: {verdict['category']} | اخطار {verdict.get('warnings', 0)} از {settings.warnings_before_mute}. برای اعتراض: /appeal توضیح")

    elif action == "warn":
        await send_message(chat_id, f"لطفاً قوانین گروه را رعایت کنید. دسته: {verdict['category']} | اخطار: {verdict.get('warnings', 0)}", reply_to=message_id)
    elif action == "ban":
        # A failed delete must never prevent the third-strike temporary ban.
        try:
            await delete_message(chat_id, message_id)
        except Exception as exc:
            _event(chat_id, user_id, message_id, "moderation", "delete_failed_before_ban", type(exc).__name__)
        try:
            await ban_member(chat_id, user_id, settings.ban_hours)
            await send_message(chat_id, f"⛔ کاربر پس از {verdict.get('warnings', 0)} اخطار، به مدت {settings.ban_hours} ساعت از گروه محروم شد.")
        except Exception as exc:
            _event(chat_id, user_id, message_id, "moderation", "ban_failed", type(exc).__name__)
            await send_message(chat_id, "⚠️ محرومیت ناموفق بود؛ مجوز Ban users ربات را بررسی کنید.")
    elif action == "mute":
        await _quarantine_notice(chat_id, user_id, message_id, "Repeated high-confidence moderation signals; moderator approval required.")
    return {"ok": True}
