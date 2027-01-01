from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings


pool_options = {}
if make_url(settings.DATABASE_URL).get_backend_name() == "postgresql":
    # Per process. Keep bursts bounded on small instances.
    pool_options = dict(pool_size=settings.DB_POOL_SIZE, max_overflow=settings.DB_POOL_OVERFLOW,
                        pool_timeout=10, pool_use_lifo=True)

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    hide_parameters=True,
    **pool_options,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()