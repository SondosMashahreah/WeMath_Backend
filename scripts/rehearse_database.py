"""Rehearse a TRUSTED WeMath pg_dump locally. No connection to the live database."""
import argparse
import hashlib
from pathlib import Path
import os
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

import psycopg
from psycopg import sql

BASE = Path(__file__).resolve().parents[1]


def fingerprint(conn):
    """Compare existing rows, not sequence state or newly introduced empty columns."""
    conn.execute("SET LOCAL TIME ZONE 'UTC'")
    rows = {}
    tables = conn.execute("""SELECT schemaname, tablename FROM pg_tables
        WHERE schemaname IN ('public','wemath_curriculum') AND tablename <> 'alembic_version'""")
    for schema, name in tables.fetchall():
        source = sql.Identifier(schema, name)
        item = sql.SQL("to_jsonb(r)")
        if (schema, name) == ('public', 'studio_recipients'):
            item = sql.SQL("""CASE WHEN to_jsonb(r)->>'revoked_at' IS NULL
                           THEN to_jsonb(r) - 'revoked_at' ELSE to_jsonb(r) END""")
        stmt = sql.SQL('SELECT ({})::text COLLATE "C" FROM {} r ORDER BY 1').format(item, source)
        digest = hashlib.sha256()
        count = 0
        with conn.cursor(name="wm_compare") as cur:
            cur.execute(stmt)
            for line, in cur:
                digest.update(line.encode("utf-8") + b"\n")
                count += 1
        rows[schema, name] = count, digest.digest()
    return rows


def rehearse(archive):
    receipt = archive.with_suffix(".sha256").read_text(encoding="ascii").split()[0]
    digest = hashlib.sha256()
    with archive.open("rb") as src:
        for block in iter(lambda: src.read(1048576), b""):
            digest.update(block)
    if digest.hexdigest() != receipt:
        raise SystemExit("Backup checksum failed. No server started.")
    for tool in ("initdb", "pg_ctl", "pg_restore"):
        if not shutil.which(tool):
            raise SystemExit(f"Add PostgreSQL bin to PATH. Missing {tool}")
    with TemporaryDirectory(prefix="wemath-drill-") as tmp:
        work = Path(tmp)
        data = work / "cluster"
        password = secrets.token_hex(32)
        pw = work / "password"
        pw.write_text(password, encoding="ascii")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        # Never use the app's .env database, existing PG service or real deployment credentials.
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "HOME", "TEMP", "TMP", "TMPDIR", "USERPROFILE", "SYSTEMROOT", "WINDIR",
            "COMSPEC", "LANG", "LOCALAPPDATA", "APPDATA", "PATHEXT", "LD_LIBRARY_PATH"}}
        env.update(PGHOST="127.0.0.1", PGPORT=str(port), PGUSER="wm_drill", PGDATABASE="postgres",
                   PGPASSWORD=password, PGCONNECT_TIMEOUT="5", JWT_SECRET_KEY=secrets.token_hex(32),
                   DATABASE_URL=f"postgresql+psycopg://wm_drill:{password}@127.0.0.1:{port}/postgres")
        def run(*cmd):
            subprocess.run(cmd, check=True, env=env, cwd=BASE)
        run("initdb", "-D", str(data), "-U", "wm_drill", "--auth=scram-sha-256",
            "--no-locale", "--encoding=UTF8", "--pwfile=" + str(pw))
        pw.unlink()
        with (data / "postgresql.conf").open("a", encoding="ascii") as cfg:
            cfg.write(f"\nlisten_addresses='127.0.0.1'\nport={port}\nunix_socket_directories=''\n")
        run("pg_ctl", "-D", str(data), "-l", str(work / "postgres.log"), "-w", "start")
        try:
            toc = work / "restore.list"
            listing = subprocess.check_output(
                ["pg_restore", "--list", str(archive)], env=env, cwd=BASE)
            toc.write_bytes(b"".join(
                line for line in listing.splitlines(keepends=True)
                if line.split()[3:6] != [b"SCHEMA", b"-", b"public"]))
            run("pg_restore", "-w", "-L", str(toc), "--no-owner", "--no-privileges", "--exit-on-error",
                "--single-transaction", "-d", "postgres", str(archive))
            def snapshot():
                with psycopg.connect(host="127.0.0.1", port=port, user="wm_drill",
                                     password=password, dbname="postgres", connect_timeout=5) as conn:
                    return fingerprint(conn)
            run(sys.executable, "-m", "scripts.db_safety")
            before = snapshot()
            run(sys.executable, "-m", "alembic", "upgrade", "head")
            run(sys.executable, "-m", "scripts.db_safety")
            after = snapshot()
            if any(after.get(key) != value for key, value in before.items()):
                raise SystemExit("Existing data changed in rehearsal. Stop.")
            print("PASS: restored and upgraded a local copy.", len(before), "tables,",
                  sum(v[0] for v in before.values()), "existing rows. External storage not included.")
        finally:
            run("pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    rehearse(parser.parse_args().archive.resolve())
