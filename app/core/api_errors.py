"""HTTP error boundary. No rejected values, SQL or external response bodies."""
import logging
from uuid import uuid4
from app.core.observability import emit

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException

from app.domain.learning import DomainError
from app.platform.domain import PlatformError
from app.schemas.api import ApiError

log = logging.getLogger(__name__)
CODES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
         405: "method_not_allowed", 408: "upload_timeout", 409: "conflict", 413: "too_large", 415: "unsupported_media",
         422: "invalid_input", 429: "rate_limited", 500: "internal_error", 502: "upstream_error",
         503: "unavailable", 504: "upstream_timeout"}


def trace(request):
    if not hasattr(request.state, "request_id"):
        request.state.request_id = uuid4().hex
    return request.state.request_id


def problem(request, status, detail, headers=None):
    body = ApiError(detail=detail, code=CODES.get(status, f"http_{status}"), request_id=trace(request))
    return JSONResponse(body.model_dump(), status_code=status,
                        headers={**(headers or {}), "Cache-Control": "no-store", "X-Request-ID": body.request_id})


def install_errors(app):
    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        status = exc.status_code
        detail = exc.detail if isinstance(exc.detail, str) else "تعذّر تنفيذ الطلب."
        if request.url.path.startswith("/api/ai/") and status >= 500:
            detail = ("تأخر رد المساعد. حاولي بعد قليل." if status == 504
                      else "تعذّر الحصول على رد من المساعد. حاولي بعد قليل.")
        elif detail in ("Not Found", "Method Not Allowed"):
            detail = "المسار غير موجود." if status == 404 else "طريقة الطلب غير مدعومة."
        return problem(request, status, detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return problem(request, 422, "راجعي الحقول المطلوبة وصحة القيم.")

    @app.exception_handler(PlatformError)
    @app.exception_handler(DomainError)
    async def domain(request, exc):
        return problem(request, exc.status, exc.message if isinstance(exc, PlatformError) else str(exc))

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def database(request, exc):
        state = getattr(getattr(exc, "orig", None), "sqlstate", None)
        if state in {"40001", "40P01"}:
            return problem(request, 409, "تعارض تحديثان. حدّثي البيانات ثم أعيدي المحاولة.")
        emit("database_failure", logging.ERROR, error_type=type(exc).__name__)
        return problem(request, 503, "قاعدة البيانات غير متاحة حاليًا. حاولي لاحقًا.")

    @app.exception_handler(Exception)
    async def fallback(request, exc):
        emit("unexpected_failure", logging.ERROR, error_type=type(exc).__name__)
        return problem(request, 500, "تعذّر إتمام الطلب. احتفظي برقم الطلب عند التواصل مع الدعم.")
