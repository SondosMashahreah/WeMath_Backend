from datetime import datetime, timedelta, timezone

import jwt
from jwt.exceptions import InvalidTokenError

from app.core.config import settings


def create_access_token(subject: str, token_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": subject,
        "iat": now,
        "iss": "wemath",
        "aud": "wemath-api",
        "ver": token_version,
        "exp": expires_at,
    }

    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience="wemath-api", issuer="wemath",
            options={"require": ["sub", "exp", "iat", "iss", "aud", "ver"], "strict_aud": True},
        )

        subject = payload["sub"]
        if (not isinstance(subject, str) or not subject.isascii() or not subject.isdecimal()
                or len(subject) > 10 or not 0 < int(subject) <= 2147483647
                or type(payload["ver"]) is not int):
            return None
        return payload

    except (InvalidTokenError, TypeError, ValueError, OverflowError):
        return None
