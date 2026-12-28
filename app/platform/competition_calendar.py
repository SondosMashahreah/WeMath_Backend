"""Public schedule for one of the three featured local competitions."""
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.platform.models import PlatformEntry

FEATURED_COMPETITIONS = frozenset({
    "local-inclusive-math-tools", "local-math-tools", "local-super-pi",
})


def read_competition_calendar(db: Session, competition_id: str, month: str, mode: str,
                              day: date | None, offset: int, q: str):
    if competition_id not in FEATURED_COMPETITIONS:
        from app.platform.domain import PlatformError
        raise PlatformError("المسابقة غير موجودة", 404)
    today = __import__('datetime').datetime.now(ZoneInfo('Asia/Jerusalem')).date()
    year, number = map(int, month.split('-'))
    first = date(year, number, 1)
    after = date(year + (number == 12), number % 12 + 1, 1)
    base = [
        PlatformEntry.section == 'competitions',
        PlatformEntry.category == 'scientific',
        PlatformEntry.published.is_(True), PlatformEntry.is_demo.is_(False),
        PlatformEntry.archived.is_(False),
        PlatformEntry.details['competition_key'].as_string() == competition_id,
    ]
    if q.strip():
        base.append(or_(
            PlatformEntry.title.icontains(q.strip(), autoescape=True),
            PlatformEntry.summary.icontains(q.strip(), autoescape=True),
        ))
    def count(extra):
        return db.scalar(select(func.count()).select_from(PlatformEntry).where(*base, *extra)) or 0
    counts = {
        'month': count([PlatformEntry.event_date >= first, PlatformEntry.event_date < after]),
        'upcoming': count([PlatformEntry.event_date >= today]),
        'past': count([PlatformEntry.event_date < today]),
        'undated': count([PlatformEntry.event_date.is_(None)]),
    }
    by_mode = {
        'month': [PlatformEntry.event_date >= first, PlatformEntry.event_date < after],
        'upcoming': [PlatformEntry.event_date >= today],
        'past': [PlatformEntry.event_date < today],
        'undated': [PlatformEntry.event_date.is_(None)],
        'day': [PlatformEntry.event_date == (day or today)],
    }
    filters = [*base, *by_mode[mode]]
    total = db.scalar(select(func.count()).select_from(PlatformEntry).where(*filters)) or 0
    rows = db.scalars(select(PlatformEntry).where(*filters).order_by(
        PlatformEntry.event_date.asc().nulls_last(), PlatformEntry.id,
    ).offset(offset).limit(20)).all()
    all_month = db.execute(select(PlatformEntry.event_date, func.count()).where(
        *base, PlatformEntry.event_date >= first, PlatformEntry.event_date < after,
    ).group_by(PlatformEntry.event_date)).all()
    from app.platform.service import entry_payload
    return {
        'today': today.isoformat(),
        'days': {d.isoformat(): count for d, count in all_month},
        'counts': counts,
        'total': total,
        'items': [entry_payload(row) for row in rows],
        'offset': offset,
        'limit': 20,
    }
