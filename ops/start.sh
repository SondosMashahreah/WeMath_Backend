#!/bin/sh
set -eu
case "${WM_ENV:-}" in staging|production) ;; *) echo "Set WM_ENV to staging or production" >&2; exit 1;; esac
python -m ops.preflight
python -m alembic upgrade head
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" \
  --workers 1 --limit-concurrency "${WM_CONCURRENCY:-64}" --timeout-keep-alive 5 --timeout-graceful-shutdown 25
