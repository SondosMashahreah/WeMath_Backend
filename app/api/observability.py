from collections import deque
from threading import Lock
from time import monotonic
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from app.cms.dependencies import admin
from app.core.config import settings
from app.core.observability import alerts, signal, snapshot
from app.db.database import engine

router = APIRouter(tags=["Operations"])
_reports = deque(maxlen=60)
_lock = Lock()


@router.get("/api/cms/observability")
def overview(user=Depends(admin)):
    data = snapshot(engine)
    return {**data, "alerts": alerts(data)}


@router.post("/api/ops/client/{kind}", status_code=204)
async def browser_signal(request: Request, kind: Literal["script", "promise", "network", "render"]):
    # Untrusted hints only. No arbitrary text, persistence or email triggers.
    if request.headers.get("origin") != settings.FRONTEND_URL.rstrip("/"):
        raise HTTPException(403)
    if request.headers.get("content-length", "0") != "0" or "transfer-encoding" in request.headers:
        raise HTTPException(413)
    now = monotonic()
    with _lock:
        if len(_reports) == _reports.maxlen and now - _reports[0] < 60:
            raise HTTPException(429)
        _reports.append(now)
    signal("client_" + kind)
    return Response(status_code=204)
