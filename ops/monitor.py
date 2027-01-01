"""External checks with bounded retries, no response content in logs."""
import json
import os
import re
import time
from release import fetch


def check(base):
    for path in ("/api/health", "/api/db-health", "/api/curriculum/catalog"):
        body, _ = fetch(base + path)
        data = json.loads(body)
        if not (data.get("books") if path.endswith("catalog") else data.get("success") is True):
            raise ValueError("Invalid health response")


def run(base, probe=check, pause=time.sleep):
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", base):
        raise SystemExit("Invalid origin")
    for attempt in range(3):
        started = time.monotonic()
        try:
            probe(base)
            seconds = time.monotonic() - started
            print(json.dumps({"probe":"api","attempt":attempt+1,"seconds":round(seconds,2)}))
            if seconds <= 12:
                return
            print("::warning::Slow response")
        except Exception:
            print("::warning::Probe failed")
        if attempt < 2:
            pause(15)
    raise SystemExit("::error::API, database or catalog unavailable or slow after three checks")


if __name__ == "__main__":
    run(os.environ["SERVICE_URL"].rstrip("/"))
