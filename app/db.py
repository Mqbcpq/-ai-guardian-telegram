from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings

url = settings.database_url
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

def init_db():
    from app.models import (ModerationEvent, MemberState, ChatSettings, Appeal,
                            CustomRule, ModeratorRole, QuarantineCase)
    Base.metadata.create_all(bind=engine)

    # Minimal additive migration for existing installations. Never drops user data.
    columns = {
        "context_memory": "BOOLEAN NOT NULL DEFAULT TRUE",
        "finglish_detection": "BOOLEAN NOT NULL DEFAULT TRUE",
        "sarcasm_detection": "BOOLEAN NOT NULL DEFAULT TRUE",
        "wave_detection": "BOOLEAN NOT NULL DEFAULT TRUE",
        "image_moderation": "BOOLEAN NOT NULL DEFAULT FALSE",
        "link_reputation": "BOOLEAN NOT NULL DEFAULT TRUE",
        "duplicate_detection": "BOOLEAN NOT NULL DEFAULT TRUE",
        "behavior_anomaly": "BOOLEAN NOT NULL DEFAULT TRUE",
        "impersonation_guard": "BOOLEAN NOT NULL DEFAULT TRUE",
        "quarantine": "BOOLEAN NOT NULL DEFAULT TRUE",
        "advanced_panel": "BOOLEAN NOT NULL DEFAULT TRUE",
        "role_permissions": "BOOLEAN NOT NULL DEFAULT TRUE",
        "ticket_appeals": "BOOLEAN NOT NULL DEFAULT TRUE",
        "analytics": "BOOLEAN NOT NULL DEFAULT TRUE",
        "custom_rules": "BOOLEAN NOT NULL DEFAULT TRUE",
        "multi_group": "BOOLEAN NOT NULL DEFAULT TRUE",
        "personalized_welcome": "BOOLEAN NOT NULL DEFAULT TRUE",
        "rules_assistant": "BOOLEAN NOT NULL DEFAULT TRUE",
        "health_monitor": "BOOLEAN NOT NULL DEFAULT TRUE",
        "simulation_mode": "BOOLEAN NOT NULL DEFAULT TRUE",
    }
    inspector = inspect(engine)
    existing = {column["name"] for column in inspector.get_columns("chat_settings")}
    with engine.begin() as connection:
        for name, ddl in columns.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE chat_settings ADD COLUMN {name} {ddl}"))
