from datetime import datetime, timezone
from email.message import EmailMessage
import smtplib

from sqlalchemy import select, cast, String
from app.models import Audit, Role, UserRole
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.user import User
from .models import CompetitionNotification, PlatformEntry


def mail_choice(uid):
    return select(Audit.action).where(
        Audit.target == cast(uid, String),
        Audit.action.in_(("privacy.mail_on", "privacy.mail_off", "account.email", "privacy.approved")),
    ).order_by(Audit.id.desc()).limit(1).correlate(User).scalar_subquery()


def _message(entry, email):
    message = EmailMessage()
    message["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    message["To"] = email
    message["Subject"] = f"مسابقة جديدة على WE MATH: {entry.title}"
    message.set_content(
        f"تم نشر مسابقة جديدة على منصة WE MATH.\n\n{entry.title}\n{entry.summary}\n"
        f"التاريخ: {entry.event_date or 'يحدد لاحقًا'}\n\nسجّل الدخول إلى المنصة للاطلاع على التفاصيل."
    )
    return message


def dispatch_competition_email(entry_id: str):
    db = SessionLocal()
    try:
        entry = db.get(PlatformEntry, entry_id)
        if not entry or entry.section != "competitions" or not entry.published:
            return
        excluded = select(UserRole.user_id).join(Role).where(Role.name.not_in(("teacher", "parent")))
        users = db.scalars(select(User).where(
            User.is_active, User.email.is_not(None), User.id.not_in(excluded),
            mail_choice(User.id) == "privacy.mail_on",
        ).order_by(User.id)).all()
        if not users:
            return
        if not settings.SMTP_HOST:
            return
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
            if settings.SMTP_STARTTLS:
                smtp.starttls()
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
            for user in users:
                existing = db.scalar(select(CompetitionNotification).where(CompetitionNotification.entry_id == entry_id, CompetitionNotification.user_id == user.id))
                if existing and existing.status == "sent":
                    continue
                row = existing or CompetitionNotification(entry_id=entry_id, user_id=user.id, email="", status="pending")
                if not existing:
                    db.add(row)
                    try:
                        db.flush()
                    except IntegrityError:
                        db.rollback()
                        continue
                try:
                    smtp.send_message(_message(entry, user.email))
                    row.status, row.error = "sent", None
                except Exception as exc:  # retain a retryable audit record; do not fail other recipients.
                    row.status, row.error = "failed", type(exc).__name__
                row.attempted_at = datetime.now(timezone.utc)
                db.commit()
    finally:
        db.close()
