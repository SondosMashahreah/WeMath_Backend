"""Exercise migrations and restore using synthetic curriculum data on loopback only."""
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    for program in ("pg_ctl", "pg_dump", "pg_restore", "initdb"):
        if not shutil.which(program):
            raise SystemExit(f"Missing PostgreSQL binary: {program}")
    with TemporaryDirectory(prefix="wm-test-") as folder:
        root = Path(folder)
        cluster = root / "data"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        password = secrets.token_hex(24)
        pw = root / "password"
        pw.write_text(password, encoding="ascii")
        env = {key: value for key, value in os.environ.items() if key.upper() in {
            "PATH", "HOME", "USERPROFILE", "TMP", "TEMP", "TMPDIR", "SYSTEMROOT", "WINDIR",
            "LANG", "LOCALAPPDATA", "APPDATA", "PATHEXT", "COMSPEC", "LD_LIBRARY_PATH"}}
        env.update(JWT_SECRET_KEY=secrets.token_hex(32), FRONTEND_URL="http://127.0.0.1:4178",
                   DATABASE_URL=f"postgresql+psycopg://qa:{password}@127.0.0.1:{port}/postgres")

        def run(*args):
            subprocess.run(args, check=True, env=env, cwd=Path(__file__).resolve().parents[1])

        run("initdb", "-D", cluster, "-U", "qa", "--auth=scram-sha-256",
            "--no-locale", "--encoding=UTF8", "--pwfile=" + str(pw))
        pw.unlink()
        with (cluster / "postgresql.conf").open("a", encoding="ascii") as stream:
            stream.write(f"\nlisten_addresses='127.0.0.1'\nport={port}\nunix_socket_directories=''\n")
        run("pg_ctl", "-D", cluster, "-l", root / "postgres.log", "-w", "start")
        try:
            run(sys.executable, "-m", "alembic", "upgrade", "wemath_coverage_20261228")
            run(sys.executable, "-m", "scripts.db_safety", "--backup", root / "backup", "--rehearse")
            for _ in range(2):
                run(sys.executable, "-m", "alembic", "upgrade", "head")
            run(sys.executable, "-m", "scripts.db_safety")
            run(sys.executable, "-m", "alembic", "current", "--check-heads")
        finally:
            run("pg_ctl", "-D", cluster, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    main()
