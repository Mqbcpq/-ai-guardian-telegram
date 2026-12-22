from datetime import datetime, timezone
from sqlalchemy import String, Integer, Float, DateTime, Text, Boolean, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

def utcnow():
    return datetime.now(timezone.utc)

class MemberState(Base):
    __tablename__ = "member_state"
    __table_args__ = (UniqueConstraint("chat_id", "user_id", name="uq_chat_user"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    warnings: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class ModerationEvent(Base):
    __tablename__ = "moderation_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    message_id: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float] = mapped_column(Float)
    action: Mapped[str] = mapped_column(String(30))
    explanation: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

class ChatSettings(Base):
    __tablename__ = "chat_settings"
    chat_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    anti_raid: Mapped[bool] = mapped_column(Boolean, default=True)
    welcome: Mapped[bool] = mapped_column(Boolean, default=True)
    smart_help: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Optional feature switches; live moderation is the default for new groups.
    context_memory: Mapped[bool] = mapped_column(Boolean, default=True)
    finglish_detection: Mapped[bool] = mapped_column(Boolean, default=True)
    sarcasm_detection: Mapped[bool] = mapped_column(Boolean, default=True)
    wave_detection: Mapped[bool] = mapped_column(Boolean, default=True)
    image_moderation: Mapped[bool] = mapped_column(Boolean, default=False)
    link_reputation: Mapped[bool] = mapped_column(Boolean, default=True)
    duplicate_detection: Mapped[bool] = mapped_column(Boolean, default=True)
    behavior_anomaly: Mapped[bool] = mapped_column(Boolean, default=True)
    impersonation_guard: Mapped[bool] = mapped_column(Boolean, default=True)
    quarantine: Mapped[bool] = mapped_column(Boolean, default=True)
    advanced_panel: Mapped[bool] = mapped_column(Boolean, default=True)
    role_permissions: Mapped[bool] = mapped_column(Boolean, default=True)
    ticket_appeals: Mapped[bool] = mapped_column(Boolean, default=True)
    analytics: Mapped[bool] = mapped_column(Boolean, default=True)
    custom_rules: Mapped[bool] = mapped_column(Boolean, default=True)
    multi_group: Mapped[bool] = mapped_column(Boolean, default=True)
    personalized_welcome: Mapped[bool] = mapped_column(Boolean, default=True)
    rules_assistant: Mapped[bool] = mapped_column(Boolean, default=True)
    health_monitor: Mapped[bool] = mapped_column(Boolean, default=True)
    simulation_mode: Mapped[bool] = mapped_column(Boolean, default=False)

class Appeal(Base):
    __tablename__ = "appeals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomRule(Base):
    __tablename__ = "custom_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    phrase: Mapped[str] = mapped_column(String(180))
    created_by: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModeratorRole(Base):
    __tablename__ = "moderator_roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(20), default="reviewer")
    granted_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QuarantineCase(Base):
    __tablename__ = "quarantine_cases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    message_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
