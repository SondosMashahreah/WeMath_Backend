"""Disposable loopback server for browser and load tests. Run as a separate process."""
import os
import secrets
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import chdir


def main():
    import uvicorn
    from sqlalchemy import event
    from datetime import date

    with TemporaryDirectory(prefix="wemath-qa-") as folder, chdir(folder):
        # Never import app settings before isolating the process from a developer's .env.
        os.environ.update(DATABASE_URL="sqlite:///" + (Path(folder) / "qa.db").as_posix(),
                          JWT_SECRET_KEY=secrets.token_hex(32), FRONTEND_URL="http://127.0.0.1:4178",
                          CMS_STORAGE="database", RENDER="false", SMTP_HOST="127.0.0.1")
        for key in list(os.environ):
            if key.upper().startswith(("R2_", "OPENAI_", "SUPABASE_", "N8N_")):
                del os.environ[key]
        from app.main import app
        from app.db.base import Base
        from app.db.database import engine, SessionLocal, get_db
        from app.models import Role, CurriculumBook, CurriculumUnit, CurriculumLesson

        if engine.url.get_backend_name() != "sqlite" or Path(engine.url.database).resolve() != Path(folder) / "qa.db":
            raise RuntimeError("QA database isolation failed")
        engine.update_execution_options(schema_translate_map={"wemath_curriculum": None})

        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(engine)
        with SessionLocal.begin() as db:
            db.add_all(Role(name=name) for name in ("student", "parent", "admin"))
            book = CurriculumBook(id="qa-book", grade=1, semester=1, period_label="الفصل الأول",
                                  title="رياضيات الاختبار", source_url="https://example.org/qa.pdf",
                                  catalog_urls=[], source_sha256="a"*64, snapshot_date=date(2026, 1, 1))
            unit = CurriculumUnit(id="qa-unit", number_in_book=1, position=1, title="وحدة الأشكال")
            unit.lessons = [CurriculumLesson(id="qa-lesson", position=1, title="درس المثلث")]
            book.units = [unit]
            db.add(book)

        # Suppress production scheduling in the disposable server.
        app.dependency_overrides[get_db] = get_db

        @app.get("/qa-ready", include_in_schema=False)
        def ready():
            return {"isolated": True}

        try:
            uvicorn.run(app, host="127.0.0.1", port=8118, access_log=False)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
