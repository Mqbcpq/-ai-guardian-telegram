from sqlalchemy import select
from app.ai import classify_message
from app.config import settings
from app.db import SessionLocal
from app.models import MemberState, ModerationEvent

async def evaluate(chat_id: int, user_id: int, message_id: int, text: str, is_admin: bool):
    if is_admin:
        return {"action": "allow", "category": "none", "confidence": 0, "reason": "Admin exemption"}
    if not text or not text.strip():
        return {"action": "allow", "category": "none", "confidence": 0, "reason": "No text"}

    result, provider = await classify_message(text)
    if result is None:
        return {"action": "allow", "category": "none", "confidence": 0,
                "reason": "AI unavailable; no automated punishment", "provider": provider}

    category = result["category"]
    confidence = result["confidence"]
    action = "allow"
    if category in {"spam", "suspicious_link", "scam"} and confidence >= settings.delete_threshold:
        action = "delete"
    elif category in {"harassment", "threat"} and confidence >= settings.warn_threshold:
        action = "warn"
    elif confidence >= settings.warn_threshold and category != "none":
        action = "warn"

    session = SessionLocal()
    try:
        state = session.scalar(select(MemberState).where(
            MemberState.chat_id == str(chat_id), MemberState.user_id == str(user_id)))
        if state is None:
            state = MemberState(chat_id=str(chat_id), user_id=str(user_id), warnings=0)
            session.add(state)
            session.flush()
        if action == "warn":
            state.warnings += 1
            if state.warnings >= settings.warnings_before_mute and confidence >= settings.mute_threshold:
                action = "mute"
        session.add(ModerationEvent(
            chat_id=str(chat_id), user_id=str(user_id), message_id=str(message_id),
            category=category, confidence=confidence, action=action,
            explanation=f"{result['reason']} [provider={provider}]"
        ))
        session.commit()
        return {"action": action, "category": category, "confidence": confidence,
                "reason": result["reason"], "warnings": state.warnings, "provider": provider}
    finally:
        session.close()
