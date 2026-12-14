from contextlib import closing, contextmanager

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.passwords import hash_password, verify_password
from app.core.security import CurrentUser, get_current_user
from app.core.tokens import TokenError, create_token_pair, decode_token
from app.db.sqlite_client import get_sqlite_connection
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    SignUpRequest,
    UpdatePasswordRequest,
    UserOut,
)
from app.schemas.common import MessageResponse
from app.services import users as users_service
from app.services.users import UserExists

router = APIRouter(prefix="/auth", tags=["auth"])

# Checked when the email is unknown, so a missing account costs the same time as a
# wrong password and cannot be distinguished by timing.
_DUMMY_HASH = hash_password("not-a-real-password")


def _db():
    return closing(get_sqlite_connection())


@contextmanager
def _db_errors(action: str):
    """Turn a failed database call into a 502 instead of an unhandled 500.
    """
    try:
        yield
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not {action}: {exc}",
        ) from exc


def _user_out(row: dict) -> UserOut:
    return UserOut(
        id=str(row["id"]),
        email=row.get("email"),
        full_name=row.get("full_name"),
        is_admin=bool(row.get("is_admin")),
        created_at=row.get("created_at"),
    )


def _auth_response(row: dict) -> AuthResponse:
    access_token, expires_in, refresh_token, _ = create_token_pair(row)
    return AuthResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        user=_user_out(row),
    )


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
    )


@router.post("/signup", response_model=AuthResponse, status_code=201)
async def signup(payload: SignUpRequest) -> AuthResponse:
    """Create an account and return a token pair straight away (no email step)."""
    email = payload.email.lower()
    with _db_errors("create account"):
        with _db() as client:
            if users_service.get_user_by_email(client, email) is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email already registered",
                )
            try:
                row = users_service.create_user(
                    client, email, payload.password, payload.full_name
                )
            except UserExists as exc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email already registered",
                ) from exc
    return _auth_response(row)


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest) -> AuthResponse:
    """Exchange email + password for an access/refresh token pair."""
    with _db_errors("sign in"):
        with _db() as client:
            row = users_service.get_user_by_email(client, payload.email)
    if row is None or not verify_password(payload.password, row.get("password_hash", "")):
        if row is None:
            verify_password(payload.password, _DUMMY_HASH)
        raise _invalid_credentials()
    return _auth_response(row)


@router.post("/refresh", response_model=AuthResponse)
async def refresh_token(payload: RefreshRequest) -> AuthResponse:
    """Exchange a refresh token for a fresh pair (must belong to a live account)."""
    try:
        claims = decode_token(payload.refresh_token, "refresh")
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc

    with _db_errors("refresh session"):
        with _db() as client:
            row = users_service.get_user(client, claims["sub"])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer exists"
        )
    return _auth_response(row)


@router.post("/logout", response_model=MessageResponse)
async def logout(current_user: CurrentUser = Depends(get_current_user)) -> MessageResponse:
    """Tokens are stateless, so logout is the client discarding its pair.
    """
    return MessageResponse(message="Logged out")


@router.get("/me", response_model=UserOut)
async def me(current_user: CurrentUser = Depends(get_current_user)) -> UserOut:
    """Return the authenticated account from the database."""
    with _db_errors("load account"):
        with _db() as client:
            row = users_service.get_user(client, current_user.id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer exists"
        )
    return _user_out(row)


@router.put("/password", response_model=MessageResponse)
async def update_password(
    payload: UpdatePasswordRequest,
    current_user: CurrentUser = Depends(get_current_user),
) -> MessageResponse:
    """Change the caller's password; the current one must be supplied."""
    with _db_errors("change password"):
        with _db() as client:
            row = users_service.get_user_by_email(
                client, current_user.email or ""
            )
            if row is None or not verify_password(
                payload.current_password, row.get("password_hash", "")
            ):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Current password is wrong",
                )
            users_service.update_password(
                client, current_user.id, payload.new_password
            )
    return MessageResponse(message="Password updated")
