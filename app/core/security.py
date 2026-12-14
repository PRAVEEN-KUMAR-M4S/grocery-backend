from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.tokens import TokenError, decode_token
from app.db.sqlite_client import get_sqlite_connection
from app.services import users as users_service

bearer_scheme = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    """The authenticated user attached to a request (from our own access token)."""

    id: str
    email: str | None = None
    full_name: str | None = None
    is_admin: bool = False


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


async def get_current_admin(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Allow only accounts with users.is_admin = 1.

    The flag is read from the database on each call, so removing admin rights
    takes effect immediately even while old tokens are still valid.
    """
    from contextlib import closing

    with closing(get_sqlite_connection()) as client:
        row = users_service.get_user(client, current_user.id)

    if row is None:
        raise _unauthorized("Account no longer exists")
    if not row.get("is_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return CurrentUser(
        id=row["id"],
        email=row.get("email"),
        full_name=row.get("full_name"),
        is_admin=True,
    )
