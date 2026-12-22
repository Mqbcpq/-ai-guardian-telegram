import hmac
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException, Request
from app.config import settings
from app.db import init_db
from app.moderation import evaluate
from app.telegram import send_message, delete_message, mute_member, get_chat_member

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="AI Guardian", version="0.1.0", lifespan=lifespan)

@app.get("/")
async def root():
    return {"name": "AI Guardian", "status": "running"}

@app.get("/health")
async def health():
    return {"status": "ok"}

@app.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    expected = settings.telegram_webhook_secret
    if not expected or not x_telegram_bot_api_secret_token or not hmac.compare_digest(
        expected, x_telegram_bot_api_secret_token
    ):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")

    update = await request.json()
    message = update.get("message") or update.get("edited_message")
    if not message:
        return {"ok": True}

    chat = message.get("chat", {})
    sender = message.get("from", {})
    text = message.get("text") or message.get("caption") or ""
    chat_id = chat.get("id")
    user_id = sender.get("id")
    message_id = message.get("message_id")

    if not chat_id or not user_id or not message_id:
        return {"ok": True}

    if text.startswith("/"):
        command = text.split()[0].split("@")[0].lower()
        if command in {"/help", "/start"}:
            await send_message(chat_id,
                "🛡 AI Guardian فعال است.\\n/help راهنما\\n/status وضعیت\\n/rules قوانین پیش‌فرض")
        elif command == "/status":
            ai = "فعال" if settings.ai_enabled else "غیرفعال"
            await send_message(chat_id, f"وضعیت: فعال\\nهوش مصنوعی: {ai}\\nمسدودسازی دائمی خودکار: غیرفعال")
        elif command == "/rules":
            await send_message(chat_id,
                "قوانین: اسپم و کلاهبرداری ممنوع؛ لینک مشکوک بررسی می‌شود؛ توهین و تهدید بررسی می‌شود. "
                "مسدودسازی دائمی فقط با تصمیم مدیر انسانی انجام می‌شود.")
        return {"ok": True}

    if sender.get("is_bot") or not text.strip():
        return {"ok": True}

    try:
        member = await get_chat_member(chat_id, user_id)
        status = member.get("status", "")
        is_admin = status in {"creator", "administrator"}
    except Exception:
        return {"ok": True}

    verdict = await evaluate(chat_id, user_id, message_id, text, is_admin)
    action = verdict["action"]
    if action == "delete":
        try:
            await delete_message(chat_id, message_id)
            await send_message(chat_id, "⚠️ یک پیام مشکوک حذف شد. اگر اشتباهی رخ داده، با مدیر گروه تماس بگیرید.")
        except Exception:
            pass
    elif action == "warn":
        await send_message(chat_id,
            f"⚠️ لطفاً قوانین گروه را رعایت کنید. (دسته‌بندی: {verdict['category']})",
            reply_to=message_id)
    elif action == "mute":
        try:
            await mute_member(chat_id, user_id, settings.mute_minutes)
            await send_message(chat_id, f"🔇 به دلیل تکرار تخلف، محدودیت موقت {settings.mute_minutes} دقیقه‌ای اعمال شد.")
        except Exception:
            await send_message(chat_id, "⚠️ نیاز به بررسی مدیر: ربات نتوانست محدودیت موقت اعمال کند.")
    return {"ok": True}
