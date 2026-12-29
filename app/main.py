from app.daily.api import router as daily_router
from app.activities.api import router as activities_router
from time import perf_counter

from fastapi import FastAPI, HTTPException
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from app.domain.learning import DomainError
from app.api.insights import router as insights_router
from app.api.studio import router as studio_router
from app.api.family import router as family_router
from app.api.learning import router as learning_router
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.cms.api import router as cms_router
from app.cms.management import router as management_router
from app.cms.coverage import router as coverage_router
from app.games.api import router as games_router
from app.cms.media import router as media_router
from app.cms.workshop_calendar import router as workshop_calendar_router
from app.exams.api import router as exams_router
from app.platform.api import install_platform
from app.api.curriculum import router as curriculum_router
from app.api.users import router as users_router
from app.core.config import settings
from app.db.database import engine

from app.ai.api import router as ai_router


from app.cms.jobs import lifespan
from app.cms.lifecycle import router as lifecycle_router
from app.cms.grading import router as grading_router
app = FastAPI(
    lifespan=lifespan,
    title=settings.APP_NAME,
    version="1.0.0",
)


@app.exception_handler(HTTPException)
async def localized_service_error(request, exc):
    if request.url.path.startswith("/api/ai/") and exc.status_code >= 500:
        detail = ("تأخر رد المساعد. حاولي بعد قليل." if exc.status_code == 504
                  else "تعذّر الحصول على رد من المساعد. حاولي بعد قليل.")
        return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=exc.headers)
    return await http_exception_handler(request, exc)


@app.middleware("http")
async def request_timing(request, call_next):
    started = perf_counter()
    response = await call_next(request)
    if request.url.path.startswith(("/api/auth", "/api/parents")):
        elapsed_ms = (perf_counter() - started) * 1000
        response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.1f}"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
        settings.FRONTEND_URL,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


install_platform(app)
app.include_router(ai_router)
app.include_router(daily_router)
app.include_router(cms_router)
app.include_router(lifecycle_router)
app.include_router(grading_router)
app.include_router(management_router)
app.include_router(coverage_router)
app.include_router(games_router)
app.include_router(media_router)
app.include_router(workshop_calendar_router)
app.include_router(exams_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(curriculum_router)
app.include_router(family_router)
app.include_router(studio_router)
app.include_router(insights_router)
app.include_router(learning_router)
app.include_router(activities_router)


@app.exception_handler(DomainError)
async def domain_error_handler(_request, exc):
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@app.get("/")
def root():
    return {
        "name": "WeMath API",
        "status": "running",
    }


@app.get("/api/health")
def health_check():
    return {
        "success": True,
        "message": "WeMath API is running",
    }


@app.get("/api/db-health")
def database_health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"success": True}
    except Exception:
        return JSONResponse(status_code=503, content={
            "success": False, "detail": "تعذر الاتصال بقاعدة البيانات. حاولي لاحقًا."
        })
