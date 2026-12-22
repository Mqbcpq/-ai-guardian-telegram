from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from app.ai import classify_message
from app.config import settings
from app.db import SessionLocal
from app.models import MemberState, ModerationEvent

async def evaluate(chat_id: int, user_id: int, message_id: int, text: str, is_admin: bool, context: str = "", simulation: bool = True):
    if is_admin or not text or not text.strip():
        return {"action": "allow", "category": "none", "confidence": 0, "reason": "Exempt or empty"}
    result, provider = await classify_message(text, context)
    if result is None:
        return {"action": "allow", "category": "none", "confidence": 0,
                "reason": "AI unavailable; no automated punishment", "provider": provider}

    category, confidence = result["category"], result["confidence"]
    tone = result.get("tone", "unclear")
    action = "allow"
    # Joking/unclear tone lowers the chance of false-positive harassment action.
    if category == "profanity" and confidence >= settings.warn_threshold:
        # Clear abusive profanity is removed immediately and also counts as a warning.
        action = "delete"
    elif category == "harassment" and confidence >= settings.delete_threshold:
        action = "delete"
    elif category in {"spam", "suspicious_link", "scam"} and confidence >= settings.delete_threshold:
        action = "delete"
    elif category in {"harassment", "threat"} and confidence >= settings.warn_threshold:
        action = "warn"
    elif confidence >= settings.warn_threshold and category != "none":
        action = "warn"

    session = SessionLocal()
    try:
        state = session.scalar(select(MemberState).where(
            MemberState.chat_id == str(chat_id), MemberState.user_id == str(user_id)))
        current_warnings = state.warnings if state is not None else 0
        proposed_warnings = current_warnings + (1 if action in {"warn", "delete"} else 0)
        risk_score = min(100, proposed_warnings * 20 + (20 if category in {"threat", "scam"} else 0))
        if proposed_warnings >= settings.warnings_before_mute and confidence >= settings.warn_threshold:
            action = "ban"
        # Simulation must not mutate warning counters; otherwise dry-runs can later
        # cause an unexpected mute after simulation is switched off.
        if not simulation:
            if state is None:
                state = MemberState(chat_id=str(chat_id), user_id=str(user_id), warnings=proposed_warnings)
                session.add(state)
            else:
                state.warnings = proposed_warnings
        logged_action = f"would_{action}" if simulation and action != "allow" else action
        session.add(ModerationEvent(
            chat_id=str(chat_id), user_id=str(user_id), message_id=str(message_id),
            category=category, confidence=confidence, action=logged_action,
            explanation=f"{result['reason']} [tone={tone}; risk={risk_score}; provider={provider}; simulation={simulation}]"
        ))
        session.commit()
        effective_action = "allow" if simulation else action
        return {"action": effective_action, "would_action": action, "simulation": simulation,
                "category": category, "confidence": confidence,
                "reason": result["reason"], "warnings": proposed_warnings,
                "risk_score": risk_score, "tone": tone, "provider": provider}
    finally:
        session.close()

def report_counts(chat_id: int, days: int = 1):
    session = SessionLocal()
    try:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        events = session.scalars(select(ModerationEvent).where(
            ModerationEvent.chat_id == str(chat_id), ModerationEvent.created_at >= since)).all()
        counts = {}
        for event in events:
            counts[event.action] = counts.get(event.action, 0) + 1
        return {"total": len(events), "counts": counts}
    finally:
        session.close()
