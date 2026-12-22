import hmac
import json
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from sqlalchemy import select
from app.config import settings
from app.db import init_db, SessionLocal
from app.models import ChatSettings, Appeal, ModerationEvent
from app.moderation import evaluate, report_counts
from app.features import duplicate_fingerprint, link_risk, remember_context, image_needs_review, behavior_burst
from app.telegram import (send_message, delete_message, mute_member, get_chat_member,
                          get_chat_administrators, answer_callback)

_activity = defaultdict(deque)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="AI Guardian", version="0.3.0", lifespan=lifespan)

@app.get("/")
async def root():
    return {"name": "AI Guardian", "status": "running", "version": "0.3.0"}

@app.get("/health")
async def health():
    return {"status": "ok"}

def _settings(chat_id: int):
    session = SessionLocal()
    try:
        value = session.get(ChatSettings, str(chat_id))
        if value is None:
            value = ChatSettings(chat_id=str(chat_id))
            session.add(value)
            session.commit()
        return {key: getattr(value, key) for key in ("anti_raid","welcome","smart_help","context_memory","finglish_detection","sarcasm_detection","wave_detection","image_moderation","link_reputation","duplicate_detection","behavior_anomaly","impersonation_guard","quarantine","advanced_panel","role_permissions","ticket_appeals","analytics","custom_rules","multi_group","personalized_welcome","rules_assistant","health_monitor","simulation_mode")}
    finally:
        session.close()

def _is_admin(status: str):
    return status in {"creator", "administrator"}

async def _admin(chat_id: int, user_id: int):
    try:
        return _is_admin((await get_chat_member(chat_id, user_id)).get("status", ""))
    except Exception:
        return False

def _panel_markup(flags):
    names = [
        ("anti_raid", "ضدحمله"), ("welcome", "خوشامدگویی"),
        ("smart_help", "راهنمای هوشمند"), ("context_memory", "حافظه زمینه"),
        ("finglish_detection", "فینگلیش"), ("sarcasm_detection", "کنایه"),
        ("wave_detection", "موج تخلف"), ("image_moderation", "بررسی تصویر"),
        ("link_reputation", "بررسی لینک"), ("duplicate_detection", "تبلیغ تکراری"),
        ("behavior_anomaly", "رفتار غیرعادی"), ("impersonation_guard", "جعل هویت"),
        ("quarantine", "قرنطینه"), ("advanced_panel", "پنل پیشرفته"),
        ("role_permissions", "سطوح دسترسی"), ("ticket_appeals", "تیکت اعتراض"),
        ("analytics", "تحلیل آمار"), ("custom_rules", "قوانین سفارشی"),
        ("multi_group", "چندگروهی"), ("personalized_welcome", "خوشامد شخصی"),
        ("rules_assistant", "دستیار قوانین"), ("health_monitor", "سلامت سرویس"),
        ("simulation_mode", "حالت آزمایشی")
    ]
    rows = []
    for key, label in names:
        rows.append([{"text": f"{label}: {'روشن' if flags.get(key, False) else 'خاموش'}",
                      "callback_data": f"toggle:{key}"}])
    rows.append([{"text": "گزارش ۲۴ ساعت", "callback_data": "report:1"},
                 {"text": "گزارش ۷ روز", "callback_data": "report:7"}])
    return {"inline_keyboard": rows}

def _record_raid_event(chat_id, user_id, message_id):
    session = SessionLocal()
    try:
        session.add(ModerationEvent(chat_id=str(chat_id), user_id=str(user_id),
            message_id=str(message_id), category="spam", confidence=0.8, action="delete",
            explanation="Anti-raid burst threshold exceeded"))
        session.commit()
    finally:
        session.close()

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
        if chat_id and await _admin(chat_id, actor.get("id", 0)):
            if data.startswith("toggle:"):
                key = data.split(":", 1)[1]
                if key in {"anti_raid","welcome","smart_help","context_memory","finglish_detection","sarcasm_detection","wave_detection","image_moderation","link_reputation","duplicate_detection","behavior_anomaly","impersonation_guard","quarantine","advanced_panel","role_permissions","ticket_appeals","analytics","custom_rules","multi_group","personalized_welcome","rules_assistant","health_monitor","simulation_mode"}:
                    session = SessionLocal()
                    try:
                        cfg = session.get(ChatSettings, str(chat_id)) or ChatSettings(chat_id=str(chat_id))
                        setattr(cfg, key, not bool(getattr(cfg, key)))
                        session.add(cfg)
                        session.commit()
                        flags = {name: getattr(cfg, name) for name in ("anti_raid","welcome","smart_help","context_memory","finglish_detection","sarcasm_detection","wave_detection","image_moderation","link_reputation","duplicate_detection","behavior_anomaly","impersonation_guard","quarantine","advanced_panel","role_permissions","ticket_appeals","analytics","custom_rules","multi_group","personalized_welcome","rules_assistant","health_monitor","simulation_mode")}
                    finally:
                        session.close()
                    await send_message(chat_id, "تنظیمات پنل به‌روزرسانی شد.", reply_markup=_panel_markup(flags))
            elif data.startswith("report:"):
                days = int(data.split(":", 1)[1])
                report = report_counts(chat_id, days)
                await send_message(chat_id, f"گزارش {days} روز اخیر\nتعداد رویدادها: {report['total']}\nجزئیات: {report['counts']}")
            elif data.startswith("appeal:"):
                appeal_id = int(data.split(":", 1)[1])
                session = SessionLocal()
                try:
                    item = session.get(Appeal, appeal_id)
                    if item and item.chat_id == str(chat_id):
                        item.status = "reviewed"
                        session.commit()
                        await send_message(chat_id, f"اعتراض شماره {appeal_id} به‌عنوان بررسی‌شده ثبت شد.")
                finally:
                    session.close()
        else:
            await answer_callback(callback["id"], "فقط مدیران گروه می‌توانند از پنل استفاده کنند.")
            return {"ok": True}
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
        if flags["welcome"] and flags["personalized_welcome"]
            for newcomer in new_members:
                await send_message(chat_id, f"به گروه خوش آمدی، {newcomer.get('first_name', 'دوست عزیز')}! برای آشنایی با قوانین از /rules استفاده کن.")
        try:
            admins = await get_chat_administrators(chat_id)
            admin_ids = {a.get("user", {}).get("id") for a in admins}
            admin_names = {str(a.get("user", {}).get("first_name", "")).casefold()
                           for a in admins if a.get("user", {}).get("id") not in {n.get("id") for n in new_members}}
            for newcomer in new_members:
                if flags["impersonation_guard"] and newcomer.get("id") not in admin_ids and str(newcomer.get("first_name", "")).casefold() in admin_names:
                    await send_message(chat_id, "⚠️ نام عضو تازه‌وارد شبیه نام یکی از مدیران است؛ هویت او را از روی شناسه حساب بررسی کنید.")
        except Exception:
            pass
        return {"ok": True}

    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        if command in {"/help", "/start"}:
            await send_message(chat_id, "🛡 AI Guardian v0.3\n/help | /status | /rules\n/panel پنل مدیر | /report | /weekly\n/appeal متن اعتراض | /backup | /restore JSON")
        elif command == "/status":
            await send_message(chat_id, f"وضعیت: فعال\nهوش مصنوعی: {'فعال' if settings.ai_enabled else 'غیرفعال'}\nبن دائمی خودکار: غیرفعال")
        elif command == "/rules":
            await send_message(chat_id, "قوانین: اسپم، کلاهبرداری، لینک مشکوک، تهدید و آزار هدفمند ممنوع است. شوخی و اختلاف نظر معمولی تخلف محسوب نمی‌شود. تصمیم‌های شدید قابل بررسی مدیر هستند.")
        elif command == "/panel":
            if await _admin(chat_id, user_id):
                await send_message(chat_id, "پنل مدیریت AI Guardian", reply_markup=_panel_markup(_settings(chat_id)))
            else:
                await send_message(chat_id, "این دستور فقط برای مدیران گروه است.")
        elif command in {"/report", "/weekly"}:
            if await _admin(chat_id, user_id):
                days = 7 if command == "/weekly" else 1
                report = report_counts(chat_id, days)
                await send_message(chat_id, f"گزارش {days} روز اخیر\nرویدادها: {report['total']}\nاقدامات: {report['counts']}")
            else:
                await send_message(chat_id, "گزارش فقط برای مدیران قابل مشاهده است.")
        elif command == "/appeals":
            if await _admin(chat_id, user_id):
                session = SessionLocal()
                try:
                    items = session.scalars(select(Appeal).where(Appeal.chat_id == str(chat_id), Appeal.status == "open").order_by(Appeal.id.desc()).limit(10)).all()
                    if not items:
                        await send_message(chat_id, "اعتراض بازی وجود ندارد.")
                    for item in items:
                        await send_message(chat_id, f"اعتراض #{item.id} از کاربر {item.user_id}: {item.message[:700]}",
                            reply_markup={"inline_keyboard": [[{"text": "ثبت بررسی", "callback_data": f"appeal:{item.id}"}]]})
                finally:
                    session.close()
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        elif command == "/appeal":
            appeal_text = text.partition(" ")[2].strip()
            if appeal_text:
                session = SessionLocal()
                try:
                    session.add(Appeal(chat_id=str(chat_id), user_id=str(user_id), message=appeal_text))
                    session.commit()
                finally:
                    session.close()
                await send_message(chat_id, "اعتراض ثبت شد. مدیران می‌توانند با /appeals آن را بررسی کنند.")
            else:
                await send_message(chat_id, "برای ثبت اعتراض بنویسید: /appeal توضیح اعتراض")
        elif command == "/backup":
            if await _admin(chat_id, user_id):
                flags = _settings(chat_id)
                backup = {"chat_id": str(chat_id), **flags}
                await send_message(chat_id, "پشتیبان تنظیمات (JSON):\n" + json.dumps(backup, ensure_ascii=False))
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        elif command == "/restore":
            if await _admin(chat_id, user_id):
                try:
                    data = json.loads(text.partition(" ")[2].strip())
                    if str(data.get("chat_id")) != str(chat_id) or not all(isinstance(data.get(k), bool) for k in ("anti_raid", "welcome", "smart_help")):
                        raise ValueError("Invalid backup")
                    session = SessionLocal()
                    try:
                        cfg = session.get(ChatSettings, str(chat_id)) or ChatSettings(chat_id=str(chat_id))
                        for key in ("anti_raid", "welcome", "smart_help"):
                            setattr(cfg, key, data[key])
                        session.add(cfg)
                        session.commit()
                    finally:
                        session.close()
                    await send_message(chat_id, "تنظیمات از پشتیبان بازیابی شد.")
                except Exception:
                    await send_message(chat_id, "فایل پشتیبان معتبر نیست. JSON خروجی /backup را بدون تغییر بعد از /restore قرار دهید.")
            else:
                await send_message(chat_id, "فقط مدیران دسترسی دارند.")
        return {"ok": True}

    if sender.get("is_bot") or not text.strip():
        return {"ok": True}
    try:
        member = await get_chat_member(chat_id, user_id)
        is_admin = _is_admin(member.get("status", ""))
    except Exception:
        return {"ok": True}
    flags = _settings(chat_id)
    if flags["smart_help"] and text.strip().lower() in {"قوانین", "راهنما", "help"}:
        await send_message(chat_id, "برای دیدن قوانین گروه /rules را بزنید.")
        return {"ok": True}

    # Image detection is review-only until a vision provider is configured.
    if flags["image_moderation"] and image_needs_review(message):
        await send_message(chat_id, "🖼️ یک تصویر برای بررسی مدیر علامت‌گذاری شد؛ تشخیص خودکار تصویر هنوز به سرویس بینایی متصل نیست.")
        return {"ok": True}

    if flags["anti_raid"] and not is_admin and behavior_burst(chat_id, user_id, limit=8, window=10):
        if not flags["simulation_mode"]:
            try:
                await delete_message(chat_id, message_id)
            except Exception:
                pass
        _record_raid_event(chat_id, user_id, message_id)
        return {"ok": True}

    duplicate = False
    if flags["duplicate_detection"]:
        _, duplicate = duplicate_fingerprint(chat_id, text)
    link_reasons = link_risk(text) if flags["link_reputation"] else []
    reply = message.get("reply_to_message") or {}
    context = (reply.get("text") or reply.get("caption") or "")[:1200]
    if flags["context_memory"]:
        context = (context + "\n" + remember_context(chat_id, user_id, text))[-1800:]
    verdict = await evaluate(chat_id, user_id, message_id, text, is_admin, context,
                             simulation=flags["simulation_mode"])
    if duplicate or link_reasons:
        session = SessionLocal()
        try:
            session.add(ModerationEvent(chat_id=str(chat_id), user_id=str(user_id),
                message_id=str(message_id), category="duplicate" if duplicate else "link_review",
                confidence=0.65, action="review" if flags["simulation_mode"] else "flag",
                explanation=str({"duplicate": duplicate, "link_review_reasons": link_reasons})[:500]))
            session.commit()
        finally:
            session.close()
        if flags["simulation_mode"]:
            return {"ok": True}
        if duplicate:
            try:
                await delete_message(chat_id, message_id)
            except Exception:
                pass
            return {"ok": True}

    action = verdict["action"]
    if action == "delete":
        try:
            await delete_message(chat_id, message_id)
            await send_message(chat_id, f"⚠️ پیام مشکوک حذف شد. دسته: {verdict['category']} | امتیاز ریسک: {verdict.get('risk_score', 0)}. برای اعتراض /appeal را بزنید.")
        except Exception:
            pass
    elif action == "warn":
        await send_message(chat_id, f"⚠️ لطفاً قوانین گروه را رعایت کنید. دسته: {verdict['category']} | اخطار: {verdict.get('warnings', 0)} | ریسک: {verdict.get('risk_score', 0)}", reply_to=message_id)
    elif action == "mute":
        try:
            await mute_member(chat_id, user_id, settings.mute_minutes)
            await send_message(chat_id, f"🔇 محدودیت موقت {settings.mute_minutes} دقیقه‌ای اعمال شد. برای اعتراض /appeal را بزنید.")
        except Exception:
            await send_message(chat_id, "⚠️ نیاز به بررسی مدیر: اعمال محدودیت موقت ناموفق بود.")
    return {"ok": True}
