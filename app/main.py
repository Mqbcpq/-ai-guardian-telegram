import hmac
import json
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from sqlalchemy import select
from app.config import settings
from app.db import init_db, SessionLocal
from app.models import ChatSettings, Appeal, ModerationEvent
from app.moderation import evaluate, report_counts
from app.telegram import (send_message, delete_message, mute_member, get_chat_member,
                          get_chat_administrators, answer_callback)

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="AI Guardian", version="0.2.0", lifespan=lifespan)

@app.get("/")
async def root():
    return {"name": "AI Guardian", "status": "running", "version": "0.2.0"}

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
        return {"anti_raid": value.anti_raid, "welcome": value.welcome, "smart_help": value.smart_help}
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
    return {"inline_keyboard": [
        [{"text": f"ضدحمله: {'روشن' if flags['anti_raid'] else 'خاموش'}", "callback_data": "toggle:anti_raid"}],
        [{"text": f"خوشامدگویی: {'روشن' if flags['welcome'] else 'خاموش'}", "callback_data": "toggle:welcome"}],
        [{"text": f"راهنمای هوشمند: {'روشن' if flags['smart_help'] else 'خاموش'}", "callback_data": "toggle:smart_help"}],
        [{"text": "گزارش ۲۴ ساعت", "callback_data": "report:1"},
         {"text": "گزارش ۷ روز", "callback_data": "report:7"}]
    ]}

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
                if key in {"anti_raid", "welcome", "smart_help"}:
                    session = SessionLocal()
                    try:
                        cfg = session.get(ChatSettings, str(chat_id)) or ChatSettings(chat_id=str(chat_id))
                        setattr(cfg, key, not bool(getattr(cfg, key)))
                        session.add(cfg); session.commit()
                        flags = {"anti_raid": cfg.anti_raid, "welcome": cfg.welcome, "smart_help": cfg.smart_help}
                    finally:
                        session.close()
                    await send_message(chat_id, "تنظیمات پنل به‌روزرسانی شد.", reply_markup=_panel_markup(flags))
            elif data.startswith("report:"):
                days = int(data.split(":", 1)[1])
                report = report_counts(chat_id, days)
                await send_message(chat_id, f"گزارش {days} روز اخیر\nتعداد رویدادها: {report['total']}\nجزئیات: {report['counts']}")
        else:
            await answer_callback(callback["id"], "فقط مدیران گروه می‌توانند از پنل استفاده کنند.")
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

    # Welcome new members, while checking names that imitate current admins.
    new_members = message.get("new_chat_members") or []
    if new_members:
        flags = _settings(chat_id)
        if flags["welcome"]:
            for newcomer in new_members:
                await send_message(chat_id, f"به گروه خوش آمدی، {newcomer.get('first_name', 'دوست عزیز')}! برای آشنایی با قوانین از /rules استفاده کن.")
        try:
            admins = await get_chat_administrators(chat_id)
            admin_names = {str((a.get("user") or {}).get("first_name", "")).casefold()
                           for a in admins if (a.get("user") or {}).get("id") != (new_members[0] or {}).get("id")}
            for newcomer in new_members:
                if str(newcomer.get("first_name", "")).casefold() in admin_names and newcomer.get("id") not in {a.get("user", {}).get("id") for a in admins}:
                    await send_message(chat_id, "⚠️ نام عضو تازه‌وارد شبیه نام یکی از مدیران است؛ هویت او را از روی شناسه حساب بررسی کنید.")
        except Exception:
            pass
        return {"ok": True}

    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        if command in {"/help", "/start"}:
            await send_message(chat_id, "🛡 AI Guardian v0.2\n/help راهنما | /status وضعیت | /rules قوانین\n/panel پنل مدیر | /report گزارش روزانه | /weekly گزارش هفتگی\n/appeal متن اعتراض")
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
        elif command == "/appeal":
            appeal_text = text.partition(" ")[2].strip()
            if appeal_text:
                session = SessionLocal()
                try:
                    session.add(Appeal(chat_id=str(chat_id), user_id=str(user_id), message=appeal_text))
                    session.commit()
                finally:
                    session.close()
                await send_message(chat_id, "اعتراض ثبت شد و برای بررسی مدیران در صف قرار گرفت.")
            else:
                await send_message(chat_id, "برای ثبت اعتراض بنویسید: /appeal توضیح اعتراض")
        elif command == "/backup":
            if await _admin(chat_id, user_id):
                session = SessionLocal()
                try:
                    cfg = session.get(ChatSettings, str(chat_id))
                    backup = {"chat_id": str(chat_id), "anti_raid": bool(cfg.anti_raid) if cfg else True,
                              "welcome": bool(cfg.welcome) if cfg else True, "smart_help": bool(cfg.smart_help) if cfg else True}
                finally:
                    session.close()
                await send_message(chat_id, "پشتیبان تنظیمات (JSON):\n" + json.dumps(backup, ensure_ascii=False))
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

    # Simple burst guard: repeated high-volume links/messages are handled by AI moderation;
    # no punitive action is taken from a single rate signal.
    context = ""
    reply = message.get("reply_to_message") or {}
    context = (reply.get("text") or reply.get("caption") or "")[:1200]
    verdict = await evaluate(chat_id, user_id, message_id, text, is_admin, context)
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
