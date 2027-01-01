import os
import re
from time import perf_counter

from fastapi import Depends, FastAPI, Request
from app.api.routes import mount_v1
from app.core import observability as obs
from app.api.privacy import router as privacy_router
from app.api.observability import router as ops_router
from app.core.api_errors import install_errors, trace
from app.schemas.api import ApiError, Live, Health
from fastapi.responses import JSONResponse
from app.auth.limits import request_budget
from app.cms.jobs import lifespan
from app.core.http_security import install_security
from sqlalchemy import text

from app.core.config import settings
from app.db.database import engine


app = FastAPI(
    debug=False,
    lifespan=lifespan,
    dependencies=[Depends(request_budget)],
    openapi_url=None if settings.production else "/openapi.json",
    title=settings.APP_NAME,
    version="1.1.0",
    description="WE MATH API v1 · Stable /api paths. X-Request-ID identifies requests. "
                "Use a new major path for future incompatible contracts.",
    responses={status: {"model": ApiError} for status in (422, 500, 503)},
)


install_errors(app)


@app.middleware("http")
async def request_timing(request, call_next):
    started = perf_counter()
    token = obs.begin(trace(request))
    try:
        try:
            response = await call_next(request)
        except Exception as exc:
            response = await app.exception_handlers[Exception](request, exc)
        obs.finish(request, response.status_code, perf_counter() - started)
    finally:
        obs.end(token)
    revision = os.getenv("RENDER_GIT_COMMIT") or os.getenv("WM_RELEASE_SHA", "")
    if request.url.path == "/api/health" and re.fullmatch(r"[0-9a-f]{40}", revision):
        response.headers["X-WeMath-Revision"] = revision
    response.headers["X-Request-ID"] = trace(request)
    if request.url.path.startswith("/api/"):
        response.headers["X-API-Version"] = "1"
        elapsed_ms = (perf_counter() - started) * 1000
        response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.1f}"
    return response


install_security(app)
mount_v1(app)
app.include_router(ops_router)
app.include_router(privacy_router)
obs.privacy()
obs.instrument(engine)


@app.get("/", tags=["Operations"])
def root():
    return {
        "name": "WeMath API",
        "status": "running",
    }


@app.get("/api/health", tags=["Operations"], response_model=Live, summary="Liveness without dependencies")
def health_check():
    return {
        "success": True,
        "message": "WeMath API is running",
    }


@app.get("/api/db-health", tags=["Operations"], response_model=Health, summary="Database readiness")
def database_health_check(request: Request):
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"success": True}
    except Exception:
        return JSONResponse(status_code=503, content={
            "success": False, "code": "unavailable", "request_id": trace(request), "detail": "تعذر الاتصال بقاعدة البيانات. حاولي لاحقًا."
        })
