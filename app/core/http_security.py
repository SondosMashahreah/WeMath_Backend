"""Bearer API browser policy. No cookie credentials."""
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings


def install_security(app):
    origins = [settings.FRONTEND_URL.rstrip("/")]
    if not settings.production:
        origins.extend(f"http://{host}:{port}" for host in ("localhost", "127.0.0.1")
                       for port in (5173, 5174))

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # Validation errors may otherwise repeat a whole credential-bearing body.
        return JSONResponse({"detail": "راجعي الحقول المطلوبة وصحة القيم."}, status_code=422)

    @app.middleware("http")
    async def guard(request, call_next):
        origin = request.headers.get("origin")
        write = request.method not in {"GET", "HEAD", "OPTIONS"}
        if write and origin is not None and origin not in origins:
            response = JSONResponse({"detail": "مصدر الطلب غير مسموح"}, status_code=403)
        else:
            response = await call_next(request)
        headers = response.headers
        headers["X-Content-Type-Options"] = "nosniff"
        headers["Referrer-Policy"] = "no-referrer"
        headers["X-Frame-Options"] = "DENY"
        headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.production:
            headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path.startswith("/api/"):
            headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            if "authorization" in request.headers or write or request.url.path.startswith("/api/auth/"):
                headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_credentials=False,
        allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Range", "X-WeMath-Preview", "If-None-Match"],
        expose_headers=["Content-Range", "Accept-Ranges", "Retry-After", "Content-Disposition"],
    )
