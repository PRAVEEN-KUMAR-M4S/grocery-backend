"""Stateless access / refresh tokens (HS256 JWTs signed with JWT_SECRET)."""

from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings

ACCESS = "access"
REFRESH = "refresh"


class TokenError(Exception):
    """The token is malformed, expired, wrongly signed, or of the wrong type."""


def _issue(user: dict, kind: str, lifetime: timedelta) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user["id"]),
        "email": user.get("email"),
        "name": user.get("full_name"),
        "typ": kind,
        "iat": now,
        "exp": now + lifetime,
    }
    token = jwt.encode(claims, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, int(lifetime.total_seconds())


def create_token_pair(user: dict) -> tuple[str, int, str, int]:
    """(access_token, access_ttl_seconds, refresh_token, refresh_ttl_seconds)."""
    access_token, access_ttl = _issue(
        user, ACCESS, timedelta(minutes=settings.ACCESS_TOKEN_TTL_MINUTES)
    )
    refresh_token, refresh_ttl = _issue(
        user, REFRESH, timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS)
    )
    return access_token, access_ttl, refresh_token, refresh_ttl


def decode_token(token: str, expected_type: str) -> dict:
    try:
        claims = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Invalid token") from exc

    if claims.get("typ") != expected_type:
        raise TokenError(f"Expected a {expected_type} token")
    return claims
