"""Read-only PostgreSQL preflight and a private, non-overwriting custom-format dump."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
from datetime import datetime, timezone

from sqlalchemy import inspect, text

from app.db.database import engine


def check(db):
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    db.execute(text("SET LOCAL statement_timeout = '60s'"))
    db.execute(text("SET LOCAL lock_timeout = '4s'"))
    revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    print("Alembic", revision)
    if revision not in {"wemath_coverage_20261228", "wm_db_integrity_20261229", "wm_draft_key_20261231"}:
        raise SystemExit("Unexpected revision. Review pending migrations before continuing.")
    tables = set(inspect(db).get_table_names())
    checks = {
        "cms_history_v1": """version < 1 OR NOT EXISTS (SELECT FROM cms_content c WHERE c.id=t.content)
          OR (actor IS NOT NULL AND NOT EXISTS (SELECT FROM users u WHERE u.id=t.actor))
          OR (publisher IS NOT NULL AND NOT EXISTS (SELECT FROM users u WHERE u.id=t.publisher))""",
        "cms_attempt_deadlines": "NOT EXISTS (SELECT FROM activity_attempts a WHERE a.id=t.attempt)",
        "security_windows": "hits <= 0",
        "security_recovery": "NOT EXISTS (SELECT FROM users u WHERE u.id=t.user_id)",
        "activity_attempts": "version < 1 OR active_seconds < 0 OR hints_used < 0 OR interactions < 0",
        "cms_content": "version < 1",
        "daily_attempts": "earned < 0 OR choice NOT BETWEEN 0 AND 3",
        "cms_published_media": """NOT EXISTS (SELECT FROM cms_content c JOIN cms_media_assets m
            ON c.workspace_id=m.workspace_id AND c.module=m.module
            WHERE m.id=t.asset_id AND c.id=t.content_id)""",
    }
    issues = 0
    for table, predicate in checks.items():
        if table not in tables:
            if revision == "wemath_coverage_20261228" and table in {
                    "security_windows", "security_recovery", "cms_attempt_deadlines", "cms_history_v1"}:
                print(table, "to be created")
                continue
            raise SystemExit("Missing required table: " + table)
        count = db.scalar(text(f"SELECT count(*) FROM {table} t WHERE {predicate}"))
        print(table, "invalid rows:", count)
        issues += count
    external = db.scalar(text("""SELECT count(*) FROM cms_media_assets
        WHERE octet_length(data)=0 OR data IN (convert_to('R2','UTF8'),convert_to('T2','UTF8'))
        OR kind='r2_pending'"""))
    print("External or pending media to review separately:", external)
    print("Runtime can create in public:", db.scalar(text(
        "SELECT has_schema_privilege(current_user,'public','CREATE')")))
    if issues:
        raise SystemExit("Stop. Review inconsistent data. No changes were made.")


def backup(folder):
    url = engine.url
    if not (url.host and url.database and url.username):
        raise SystemExit("Use a direct database URL with an explicit host, database and user.")
    if set(url.query) - {"sslmode", "sslrootcert", "sslcert", "sslkey", "channel_binding", "connect_timeout"}:
        raise SystemExit("Unsupported URL options. Use a direct pg_dump connection instead.")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PG') and
           k.upper() not in ('DATABASE_URL','JWT_SECRET_KEY','SUPABASE_SECRET_KEY','OPENAI_API_KEY')}
    env.update(PGHOST=url.host, PGPORT=str(url.port or 5432), PGDATABASE=url.database,
               PGUSER=url.username, PGCONNECT_TIMEOUT="10")
    if url.password is not None:
        env["PGPASSWORD"] = url.password
    for k,v in url.query.items():
        env["PGCHANNELBINDING" if k == "channel_binding" else "PG" + k.upper()] = v
    if not all(shutil.which(tool) for tool in ("pg_dump", "pg_restore")):
        raise SystemExit("Install PostgreSQL client tools and add their bin directory to PATH.")
    folder = folder.expanduser().resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[1]):
        raise SystemExit("Keep backups outside the repository.")
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = folder / datetime.now(timezone.utc).strftime("wemath-%Y%m%dT%H%M%S%fZ.dump")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as out:
        try:
            subprocess.run(["pg_dump", "-w", "-Fc", "--no-acl", "--lock-wait-timeout=10s"],
                           env=env, stdout=out, check=True)
            out.flush()
            os.fsync(out.fileno())
            subprocess.run(["pg_restore", "--list", str(path)], env=env, check=True, stdout=subprocess.DEVNULL)
        except BaseException:
            out.close()
            path.unlink(missing_ok=True)
            raise
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1048576), b""):
            digest.update(chunk)
    with path.with_suffix(".sha256").open("x", encoding="ascii") as receipt:
        receipt.write(f"{digest.hexdigest()}  {path.name}\n")
    print("Database only. Copy external objects separately. Restore-test before deployment.", path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", type=Path, help="Private directory outside this repository")
    parser.add_argument("--rehearse", action="store_true", help="Check then restore the new backup on a temporary localhost server")
    args = parser.parse_args()
    if args.rehearse and not args.backup:
        parser.error("--rehearse requires --backup DIRECTORY")
    if engine.dialect.name != "postgresql":
        parser.error("PostgreSQL only")
    if args.rehearse or not args.backup:
        with engine.connect() as connection:
            check(connection)
    if args.backup:
        archive = backup(args.backup)
        if args.rehearse:
            from scripts.rehearse_database import rehearse
            rehearse(archive)
