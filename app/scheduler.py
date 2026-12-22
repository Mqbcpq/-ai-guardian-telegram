from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import distinct
from app.models import ModerationEvent
from app.moderation import report_counts
from app.telegram import send_message
from app.config import settings
from app.db import SessionLocal

scheduler = AsyncIOScheduler(timezone="UTC")

async def deliver_scheduled_reports(days: int):
    session = SessionLocal()
    try:
        chats = [row[0] for row in session.query(distinct(ModerationEvent.chat_id)).all()]
    finally:
        session.close()
    for chat_id in chats:
        try:
            report = report_counts(int(chat_id), days)
            await send_message(int(chat_id),
                f"گزارش خودکار {days} روز اخیر\nرویدادها: {report['total']}\nاقدامات: {report['counts']}")
        except Exception:
            continue

def start_scheduler():
    if not settings.scheduled_reports_enabled or scheduler.running:
        return
    scheduler.add_job(deliver_scheduled_reports, "cron", hour=settings.daily_report_hour_utc,
                      minute=5, args=[1], id="daily_reports", replace_existing=True)
    scheduler.add_job(deliver_scheduled_reports, "cron", day_of_week=settings.weekly_report_weekday,
                      hour=settings.daily_report_hour_utc, minute=15, args=[7],
                      id="weekly_reports", replace_existing=True)
    scheduler.start()

def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
