"""Family projection. Only explicit learning events count, never automatic saves."""
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from app.activities.contracts import digest

LOCAL = ZoneInfo("Asia/Jerusalem")


def local_time(stamp):
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(LOCAL)


def periods(events, days, today):
    # Two adjacent windows with equal numbers of local calendar days.
    def window(end):
        start = end - timedelta(days=days - 1)
        selected = [e for e in events if start <= e["at"].date() <= end]
        return {
            "start": start, "end": end,
            "days": len({e["at"].date() for e in selected}),
            "starts": sum(e["kind"] in ("start", "retry") for e in selected),
            "completions": sum(e["kind"] == "finish" for e in selected),
            "lessons": sum(e["kind"] == "lesson_done" for e in selected),
        }
    return {"current": window(today), "previous": window(today - timedelta(days=days))}


def family_report(context, published, attempts, progress, units, topics, seconds, view, finished):
    events, seen, latest_practice = [], set(), {}
    revisions = {}
    for row in reversed(attempts):
        key = (row.lesson_id, row.activity, row.resource_key)
        if key not in published:
            continue
        if key not in revisions:
            revisions[key] = digest(published[key])
        if row.content_revision != revisions[key]:
            continue
        lesson, unit, book = context[row.lesson_id]
        item = published[key]
        base = dict(title=item["title"], lesson=lesson.title, unit=unit.title,
                    lesson_id=lesson.id, unit_id=unit.id, book_id=book.id,
                    activity=row.activity, resource_key=row.resource_key)
        events.append(dict(base, at=local_time(row.started_at), kind="retry" if key in seen else "start"))
        seen.add(key)
        if row.completed_at:
            event = dict(base, at=local_time(row.completed_at), kind="finish")
            result = row.result or {}
            if row.activity not in ("worksheet","quiz") and result.get("max_score"):
                event.update(score=result["score"], maximum=result["max_score"])
                # Keep every finish in history, but classify only the latest completed practice.
                if key not in latest_practice or event["at"] >= latest_practice[key]["at"]:
                    latest_practice[key] = event
            events.append(event)

    for lesson_id, record in progress.items():
        lesson, unit, book = context[lesson_id]
        base = dict(title=lesson.title, lesson=lesson.title, unit=unit.title,
                    lesson_id=lesson.id, unit_id=unit.id, book_id=book.id)
        events.append(dict(base, at=local_time(record.started_at), kind="lesson"))
        if lesson_id in finished:
            events.append(dict(base, at=local_time(finished[lesson_id]), kind="lesson_done"))
        elif record.updated_at > record.started_at and record.last_activity == "opened":
            events.append(dict(base, at=local_time(record.updated_at), kind="visit"))

    events.sort(key=lambda e: e["at"], reverse=True)
    today = datetime.now(LOCAL).date()
    report = {
        "published": len(published),
        "completed": sum(u["completed"] for u in units),
        "lessons_completed": sum(u["lessons_completed"] for u in units),
        "lessons": len(context), "seconds": seconds,
        "last": events[0] if events else None,
        "days": periods(events, 30, today)["current"]["days"],
    }
    if view == "summary":
        return report
    practice = latest_practice.values()
    review = sorted((e for e in practice if e["score"] < e["maximum"]),
                    key=lambda e: e["at"], reverse=True)
    return {
        **report, "units": units, "goals": topics, "history": events[:20],
        "periods": {str(n): periods(events, n, today) for n in (7, 30)},
        "review": review,
        "successful": sorted((e for e in practice if e["score"] == e["maximum"]),
                             key=lambda e: e["at"], reverse=True),
    }
