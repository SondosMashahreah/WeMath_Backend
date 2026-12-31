"""Read-only smoke checks. Traffic tests only run on the isolated loopback QA server."""
import argparse
import math
import time
from concurrent.futures import ThreadPoolExecutor
import httpx

LOCAL = "http://127.0.0.1:8118"
LIVE = "https://wemath-backend.onrender.com"
PATHS = ["/api/health", "/api/db-health", "/api/curriculum/catalog"]


def check(client, path):
    start = time.perf_counter()
    response = client.get(path)
    response.raise_for_status()
    data = response.json()
    if path == PATHS[2]:
        if not isinstance(data.get("books"), list) or not data["books"]:
            raise RuntimeError("Empty curriculum")
    elif data.get("success") is not True:
        raise RuntimeError(f"{path} unsuccessful")
    return (time.perf_counter() - start) * 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["smoke", "live-smoke", "load", "stress"])
    mode = parser.parse_args().mode
    live = mode == "live-smoke"
    with httpx.Client(base_url=LIVE if live else LOCAL, timeout=90 if live else 10,
                      trust_env=False, follow_redirects=False) as client:
        if not live:
            marker = client.get("/qa-ready")
            if marker.status_code != 200 or marker.json() != {"isolated": True}:
                raise SystemExit("Start the disposable QA server first")
        for path in PATHS:
            print(path, "OK", round(check(client, path)), "ms")
        if mode in ("smoke", "live-smoke"):
            return

        def visit(index):
            try:
                return check(client, PATHS[index % len(PATHS)])
            except (httpx.HTTPError, ValueError, RuntimeError):
                return None

        failed = False
        for workers in ([5, 10] if mode == "load" else [15, 30, 45]):
            count = workers * 6
            with ThreadPoolExecutor(max_workers=workers) as pool:
                samples = sorted(v for v in pool.map(visit, range(count)) if v is not None)
            errors = count - len(samples)
            p95 = samples[math.ceil(len(samples)*.95)-1] if samples else float("inf")
            print(f"workers={workers} requests={count} errors={errors} p95_ms={p95:.1f}")
            failed |= errors > 0 or p95 > 2000
            if errors > count * .05:
                break
        print("Recovery", round(check(client, PATHS[1])), "ms")
        if failed:
            raise SystemExit("Local budget exceeded: review errors or p95 > 2000 ms")


if __name__ == "__main__":
    main()
