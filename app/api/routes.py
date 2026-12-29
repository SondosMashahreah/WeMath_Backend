"""Mount v1 once. Preserve route ordering and the existing /api URLs."""
from app.daily.api import router as daily_router
from app.activities.api import router as activities_router
from app.api.insights import router as insights_router
from app.api.studio import router as studio_router
from app.api.family import router as family_router
from app.api.learning import router as learning_router
from app.auth.recovery import router as recovery_router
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
from app.ai.api import router as ai_router
from app.cms.lifecycle import router as lifecycle_router
from app.cms.grading import router as grading_router


def mount_v1(app):
    app.include_router(recovery_router)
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
