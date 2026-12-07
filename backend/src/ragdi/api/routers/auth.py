"""Authentication, user profile, and session management API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import (
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    AuthenticatedPrincipal,
    get_current_principal,
    verify_csrf,
)
from ragdi.core.config import get_settings
from ragdi.core.database import get_db_session
from ragdi.core.exceptions import AuthenticationError, ValidationError
from ragdi.schemas.auth import (
    AuthTokenResponse,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserSummary,
    VerifyEmailRequest,
)
from ragdi.security.passwords import hash_password, verify_password
from ragdi.security.rate_limit import rate_limiter
from ragdi.services.auth_service import (
    IssuedAuthSession,
    authenticate_user,
    get_user_organizations,
    register_user,
    request_password_reset,
    reset_password_with_token,
    revoke_all_user_sessions,
    revoke_session,
    rotate_refresh_token,
    verify_email_token,
)

router = APIRouter(tags=["authentication"])


def _set_auth_cookies(response: Response, issued: IssuedAuthSession) -> None:
    settings = get_settings()
    max_age = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=issued.refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=max_age,
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=issued.csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=max_age,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


def _to_token_response(issued: IssuedAuthSession) -> AuthTokenResponse:
    return AuthTokenResponse(
        access_token=issued.access_token,
        expires_in_seconds=issued.expires_in_seconds,
        csrf_token=issued.csrf_token,
        user=UserSummary.model_validate(issued.user),
        organizations=issued.organizations,
    )


@router.post("/auth/register", response_model=AuthTokenResponse, status_code=201)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    ip = request.client.host if request.client else "unknown"
    await rate_limiter.check_limit(f"register:{ip}", limit=15, window_seconds=60)

    issued, _verify_tok = await register_user(
        session,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        organization_name=payload.organization_name,
        ip_address=ip,
        user_agent=request.headers.get("User-Agent"),
    )
    await session.commit()
    _set_auth_cookies(response, issued)
    return _to_token_response(issued)


@router.post("/auth/login", response_model=AuthTokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    settings = get_settings()
    ip = request.client.host if request.client else "unknown"
    await rate_limiter.check_limit(
        f"login:{ip}:{payload.email.lower()}",
        limit=settings.rate_limit_login_per_minute,
        window_seconds=60,
    )
    issued = await authenticate_user(
        session,
        email=payload.email,
        password=payload.password,
        ip_address=ip,
        user_agent=request.headers.get("User-Agent"),
    )
    await session.commit()
    _set_auth_cookies(response, issued)
    return _to_token_response(issued)


@router.post("/auth/refresh", response_model=AuthTokenResponse)
async def refresh_tokens(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    verify_csrf(request)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise AuthenticationError("Missing refresh token cookie")
    ip = request.client.host if request.client else None
    issued = await rotate_refresh_token(
        session,
        raw_refresh_token=raw_refresh,
        ip_address=ip,
        user_agent=request.headers.get("User-Agent"),
    )
    await session.commit()
    _set_auth_cookies(response, issued)
    return _to_token_response(issued)


@router.post("/auth/logout")
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    await revoke_session(session, raw_refresh_token=raw_refresh, session_id=None)
    await session.commit()
    _clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.post("/auth/logout-all")
async def logout_all(
    response: Response,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await revoke_all_user_sessions(session, user_id=principal.user.id)
    await session.commit()
    _clear_auth_cookies(response)
    return {"status": "logged_out_all_devices"}


@router.post("/auth/verify-email")
async def verify_email(
    payload: VerifyEmailRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    user = await verify_email_token(session, raw_token=payload.token)
    await session.commit()
    return {"verified": True, "email": user.email}


@router.post("/auth/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    ip = request.client.host if request.client else "unknown"
    await rate_limiter.check_limit(f"pwreset:{ip}", limit=5, window_seconds=60)
    await request_password_reset(session, email=payload.email)
    await session.commit()
    return {"status": "If an account exists for that email, recovery instructions have been sent."}


@router.post("/auth/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await reset_password_with_token(session, raw_token=payload.token, new_password=payload.new_password)
    await session.commit()
    return {"status": "password_reset"}


@router.get("/users/me")
async def get_profile(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    orgs = await get_user_organizations(session, principal.user.id)
    return {
        "user": UserSummary.model_validate(principal.user),
        "organizations": orgs,
    }


@router.patch("/users/me", response_model=UserSummary)
async def update_profile(
    payload: UpdateProfileRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> UserSummary:
    user = principal.user
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.new_password is not None:
        if not payload.current_password or not verify_password(payload.current_password, user.password_hash):
            raise ValidationError("Current password is incorrect")
        user.password_hash = hash_password(payload.new_password)
    await session.commit()
    await session.refresh(user)
    return UserSummary.model_validate(user)
