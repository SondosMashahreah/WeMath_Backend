"""Small per-process cache for the single, public curriculum snapshot."""
from gzip import compress
from threading import Lock
from time import monotonic

from fastapi import Response
from fastapi.responses import JSONResponse


def accepts_gzip(value):
    for part in value.lower().split(","):
        name, *params = part.strip().split(";")
        if name.strip() == "gzip":
            for param in params:
                key, _, weight = param.partition("=")
                if key.strip() == "q":
                    try:
                        return 0 < float(weight) <= 1
                    except ValueError:
                        return False
            return True
    return False


class CatalogCache:
    def __init__(self, ttl=60):
        self.ttl = ttl
        self.lock = Lock()
        self.expires = 0
        self.bind = None

    def response(self, db, load, encoding):
        bind = db.get_bind()
        # Serialize cold misses only for this endpoint. Never cache a failed load.
        with self.lock:
            if bind is not self.bind or monotonic() >= self.expires:
                raw = JSONResponse(load(db)).body
                zipped = compress(raw, compresslevel=5, mtime=0)
                self.raw, self.zipped = raw, zipped
                self.bind = bind
                self.expires = monotonic() + self.ttl
            seconds = max(0, int(self.expires - monotonic()))
            headers = {"Vary": "Accept-Encoding", "Cache-Control": f"public, max-age={seconds}, must-revalidate"}
            data = self.raw
            if accepts_gzip(encoding):
                data = self.zipped
                headers["Content-Encoding"] = "gzip"
        return Response(data, media_type="application/json", headers=headers)
