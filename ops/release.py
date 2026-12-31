"""Render revision-aware deploy and bounded smoke checks, no third-party imports."""
import argparse
import json
import os
import re
import time
from urllib.parse import urlsplit, parse_qs
from urllib.request import build_opener, HTTPRedirectHandler, Request


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, post=False):
    request = Request(url, method="POST" if post else "GET", headers={"Cache-Control":"no-cache"})
    with build_opener(NoRedirect).open(request, timeout=20) as response:
        if not 200 <= response.status < 300:
            raise ValueError("Unexpected status")
        if post:
            return None, {}
        return response.read(8_000_000), response.headers


def ready(base, kind, expected):
    if kind == "api":
        body, headers = fetch(base+"/api/health")
        actual = headers.get("X-WeMath-Revision")
        if json.loads(body).get("success") is not True or (expected and actual != expected):
            return False
        return (json.loads(fetch(base+"/api/db-health")[0]).get("success") is True and
                bool(json.loads(fetch(base+"/api/curriculum/catalog")[0]).get("books")))
    body, _ = fetch(base+"/wm-release.json?t="+str(time.time_ns()))
    actual = json.loads(body).get("revision")
    if not re.fullmatch("[0-9a-f]{40}", actual or "") or (expected and actual != expected):
        return False
    html, _ = fetch(base+"/")
    return b'id="root"' in html and b'/assets/' in html


def deploy_hook(secret, revision):
    u = urlsplit(secret)
    if (u.scheme != "https" or u.netloc != "api.render.com" or not u.path.startswith("/deploy/")
            or not parse_qs(u.query).get("key") or "ref" in parse_qs(u.query)
            or u.fragment or not re.fullmatch("[0-9a-f]{40}", revision)):
        raise SystemExit("Invalid Render hook or Git revision")
    try:
        fetch(secret+"&ref="+revision, post=True)
    except Exception:
        raise SystemExit("Deploy not confirmed. Check Render before retrying.") from None


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("kind",choices=["api","site"])
    parser.add_argument("--deploy",action="store_true")
    args=parser.parse_args()
    base=os.environ["SERVICE_URL"].rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", base):
        raise SystemExit("Expected HTTPS service origin")
    revision=os.environ["GITHUB_SHA"] if args.deploy else None
    if revision:
        deploy_hook(os.environ["RENDER_DEPLOY_HOOK"], revision)
    stop=time.monotonic()+(900 if revision else 125)
    while True:
        try:
            if ready(base,args.kind,revision):
                print("Smoke passed",args.kind,revision or "current")
                return
        except Exception:
            pass
        if time.monotonic() >= stop:
            raise SystemExit("Health or revision check failed. Inspect Render events and logs.")
        time.sleep(15)


if __name__=="__main__":
    main()
