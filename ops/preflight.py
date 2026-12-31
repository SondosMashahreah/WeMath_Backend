"""Fail before migrations on a mismatched deployment target."""
import os
from urllib.parse import urlsplit
from sqlalchemy.engine import make_url
from app.core.config import settings


def validate(env, cfg):
    tier = env.get("WM_ENV")
    if tier not in ("staging", "production"):
        raise SystemExit("Unknown deployment environment")
    branch = env.get("RENDER_GIT_BRANCH")
    if branch and branch != ("main" if tier == "production" else "staging"):
        raise SystemExit("Wrong Git branch for this service")
    frontend = urlsplit(cfg.FRONTEND_URL)
    if not frontend.hostname or frontend.scheme != "https" or frontend.hostname != env.get("WM_EXPECTED_FRONTEND_HOST"):
        raise SystemExit("Unexpected frontend host")
    db = make_url(cfg.DATABASE_URL)
    if (db.drivername != "postgresql+psycopg" or not db.username or not db.host or not db.database
            or db.query.get("sslmode") not in ("require", "verify-ca", "verify-full")
            or (db.host, db.database, db.username) != (env.get("WM_DB_HOST"), env.get("WM_DB_NAME"), env.get("WM_DB_USER"))):
        raise SystemExit("Unexpected database target or missing TLS")
    if tier == "staging":
        prod = env.get("WM_PRODUCTION_PROJECT_REF", "").strip()
        if not prod or prod in db.host or prod in (db.username or ""):
            raise SystemExit("Staging requires a different Supabase project")
        if frontend.hostname == "wemath.onrender.com" or cfg.CMS_STORAGE != "database" or any(
                [cfg.R2_ACCESS_KEY_ID, cfg.R2_SECRET_ACCESS_KEY, cfg.SUPABASE_SECRET_KEY,
                 cfg.N8N_WEBHOOK_URL, env.get("OPENAI_API_KEY"), cfg.SMTP_HOST not in ("localhost","127.0.0.1")]):
            raise SystemExit("Staging must use isolated local media and no live providers")
    if not 4 <= int(env.get("WM_CONCURRENCY","64")) <= 512:
        raise SystemExit("WM_CONCURRENCY out of bounds")


if __name__ == "__main__":
    validate(os.environ, settings)
