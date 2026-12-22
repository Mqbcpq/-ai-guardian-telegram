import httpx
from app.config import settings

API = "https://api.telegram.org"

async def call(method: str, payload: dict):
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(f"{API}/bot{settings.telegram_bot_token}/{method}", json=payload)
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", "Telegram API error"))
        return data.get("result")

async def register_webhook(url: str, secret_token: str):
    """Register this app's Telegram webhook using the configured shared secret."""
    return await call("setWebhook", {"url": url, "secret_token": secret_token})


async def send_message(chat_id: int, text: str, reply_to: int | None = None, reply_markup: dict | None = None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_to:
        payload["reply_to_message_id"] = reply_to
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return await call("sendMessage", payload)

async def answer_callback(callback_id: str, text: str = ""):
    return await call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

async def delete_message(chat_id: int, message_id: int):
    return await call("deleteMessage", {"chat_id": chat_id, "message_id": message_id})

async def mute_member(chat_id: int, user_id: int, minutes: int):
    from datetime import datetime, timezone, timedelta
    until = int((datetime.now(timezone.utc) + timedelta(minutes=minutes)).timestamp())
    permissions = {"can_send_messages": False, "can_send_audios": False, "can_send_documents": False,
        "can_send_photos": False, "can_send_videos": False, "can_send_video_notes": False,
        "can_send_voice_notes": False, "can_send_polls": False, "can_send_other_messages": False,
        "can_add_web_page_previews": False}
    return await call("restrictChatMember", {"chat_id": chat_id, "user_id": user_id,
        "permissions": permissions, "until_date": until})

async def ban_member(chat_id: int, user_id: int, hours: int = 24):
    """Temporarily ban a member; Telegram lifts the ban at until_date."""
    from datetime import datetime, timezone, timedelta
    until = int((datetime.now(timezone.utc) + timedelta(hours=hours)).timestamp())
    return await call("banChatMember", {"chat_id": chat_id, "user_id": user_id,
        "until_date": until, "revoke_messages": False})


async def get_chat_member(chat_id: int, user_id: int):
    return await call("getChatMember", {"chat_id": chat_id, "user_id": user_id})

async def get_chat_administrators(chat_id: int):
    return await call("getChatAdministrators", {"chat_id": chat_id})
