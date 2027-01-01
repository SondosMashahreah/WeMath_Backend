"""Bounded, process-local operational data. No raw paths, identities or payloads."""
from collections import deque
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
from math import ceil
import os
from pathlib import Path
from threading import Lock
from time import monotonic, process_time

from sqlalchemy import event

_current = ContextVar("request_observation", default=None)
_lock = Lock()
_events = deque(maxlen=5000)
_queries = deque(maxlen=5000)
_signals = deque(maxlen=500)
_started = monotonic()
_cpu = (_started, process_time(), None)
_log = logging.getLogger("wemath.events")
_log.setLevel(logging.INFO)
if not _log.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(handler)
_log.propagate = False


def privacy():
    # Access logs would include query strings, signed URLs and user IDs.
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("httpx", "httpcore", "sqlalchemy.engine", "botocore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def begin(request_id):
    return _current.set({"request_id": request_id, "queries": 0, "db_ms": 0.0})


def end(token):
    _current.reset(token)


def outgoing():
    state = _current.get()
    return {"X-Client-Request-Id": state["request_id"]} if state else {}


def emit(event_name, level=logging.INFO, **fields):
    row = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "event": event_name, "level": logging.getLevelName(level), **fields}
    state = _current.get()
    if state:
        row["request_id"] = state["request_id"]
    _log.log(level, json.dumps(row, separators=(",", ":")))


def signal(kind):
    with _lock:
        _signals.append((monotonic(), kind))
    emit(kind, logging.WARNING)


def finish(request, status, duration):
    route = getattr(request.scope.get("route"), "path", None) or "unmatched"
    state = _current.get() or {}
    elapsed = round(duration * 1000, 1)
    method = request.method if request.method in {"GET","POST","PATCH","DELETE","PUT","HEAD","OPTIONS"} else "OTHER"
    if route not in ("/api/ops/status", "/api/cms/observability", "/api/ops/client/{kind}"):
        with _lock:
            _events.append((monotonic(), status, elapsed, route, state.get("request_id")))
    level = logging.ERROR if status >= 500 else logging.WARNING if elapsed >= 2000 else logging.INFO
    emit("http", level, method=method, route=route, status=status, duration_ms=elapsed,
         queries=state.get("queries", 0), db_ms=round(state.get("db_ms", 0), 1))


def instrument(engine):
    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, params, context, many):
        context.wm_start = monotonic()

    def record(context, failed):
        start = getattr(context, "wm_start", None)
        if start is None:
            return
        elapsed = (monotonic() - start) * 1000
        with _lock:
            _queries.append((monotonic(), elapsed, failed))
        state = _current.get()
        if state:
            state["queries"] += 1
            state["db_ms"] += elapsed

    @event.listens_for(engine, "after_cursor_execute")
    def after(conn, cursor, statement, params, context, many):
        record(context, False)

    @event.listens_for(engine, "handle_error")
    def failed(info):
        record(info.execution_context, True)


def resources():
    global _cpu
    rss = None
    try:
        pages = int(Path("/proc/self/statm").read_text().split()[1])
        rss = round(pages * os.sysconf("SC_PAGE_SIZE") / 1048576, 1)
    except (AttributeError, OSError, IndexError, ValueError):
        pass
    with _lock:
        then, used, pct = _cpu
        now, current = monotonic(), process_time()
        if now - then >= 1:
            pct = round(100 * (current - used) / (now - then), 1)
            _cpu = (now, current, pct)
    return rss, pct


def p95(values):
    data = sorted(values)
    return round(data[ceil(len(data)*.95)-1], 1) if data else None


def snapshot(engine):
    cutoff = monotonic() - 900
    with _lock:
        requests = [r for r in _events if r[0] >= cutoff]
        sql = [q for q in _queries if q[0] >= cutoff]
        notices = [k for t, k in _signals if t >= cutoff]
    errors = [r for r in requests if r[1] >= 500]
    rss, cpu = resources()
    return dict(uptime_s=int(monotonic()-_started), requests=len(requests),
                errors=len(errors), slow=sum(r[2] >= 2000 for r in requests),
                p95_ms=p95(r[2] for r in requests), queries=len(sql),
                sql_p95_ms=p95(q[1] for q in sql), sql_errors=sum(q[2] for q in sql),
                connections=getattr(engine.pool, "checkedout", lambda: None)(),
                rss_mb=rss, cpu_pct=cpu,
                browser_errors=sum(k.startswith("client_") for k in notices),
                job_errors=sum(k.startswith("job_") for k in notices),
                recent=[dict(status=r[1], route=r[3], request_id=r[4],
                             age_s=int(monotonic()-r[0])) for r in reversed(errors[-5:])])


def alerts(data):
    flags = []
    if data["errors"] >= 3:
        flags.append("server")
    if data["requests"] >= 20 and (data["p95_ms"] or 0) >= 2000:
        flags.append("latency")
    if data["queries"] >= 20 and (data["sql_p95_ms"] or 0) >= 500:
        flags.append("database")
    if data["job_errors"]:
        flags.append("jobs")
    if (data["rss_mb"] or 0) >= 400:
        flags.append("memory")
    if (data["cpu_pct"] or 0) >= 85:
        flags.append("cpu")
    return flags


# optional mail is sent by the background worker, never by a request
_last_alert = None


def notify(engine, settings):
    global _last_alert
    recipient = os.environ.get("WM_ALERT_EMAIL")
    if not recipient or os.environ.get("WM_ENV") != "production":
        return
    now = monotonic()
    if _last_alert is not None and now - _last_alert < 1800:
        return
    flags = alerts(snapshot(engine))
    if not flags:
        return
    import smtplib
    import ssl
    from email.message import EmailMessage
    _last_alert = now
    try:
        if not settings.SMTP_STARTTLS:
            raise ValueError
        mail = EmailMessage()
        mail["From"] = settings.SMTP_FROM_EMAIL
        mail["To"] = recipient
        mail["Subject"] = "WeMath | Production alert"
        mail.set_content("Check admin overview and Render logs. Signals: " + ", ".join(flags))
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=8) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(mail)
        emit("alert_sent")
    except Exception:
        emit("alert_delivery_failed", logging.ERROR)
        _last_alert = now - 1500
