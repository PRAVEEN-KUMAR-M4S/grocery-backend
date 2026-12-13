from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.tokens import TokenError, decode_token

bearer_scheme = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    """The authenticated user attached to a request (from our own access token)."""

    id: str
    email: str | None = None
    full_name: str | None = None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> CurrentUser:
    """Validate the access token sent as `Authorization: Bearer <jwt>`."""
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Missing bearer token")

    try:
        claims = decode_token(credentials.credentials, "access")
    except TokenError as exc:
        raise _unauthorized(str(exc)) from exc

    return CurrentUser(
        id=claims["sub"], email=claims.get("email"), full_name=claims.get("name")
    )
