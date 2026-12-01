from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.security import OAuth2PasswordRequestForm

from app.auth import limits, service
from app.auth.dependencies import DbSession
from app.auth.schemas import (
    ForgotPasswordRequest,
    MessageResponse,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from app.core import rate_limit
from app.core.config import AUTH_PREFIX, get_settings
from app.core.mail import Email, Mailer, MailerDep
from app.users import service as users_service
from app.users.schemas import UserCreate, UserPrivate

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = AUTH_PREFIX  # el navegador solo la manda a /api/v1/auth/*

REGISTER_MESSAGE = (
    "Si el email es válido, te enviamos un link para confirmar la cuenta. Revisá tu casilla."
)
RESET_LINK_SENT_MESSAGE = (
    "Si hay una cuenta con ese email, te enviamos un link para elegir una contraseña nueva. "
    "Revisá tu casilla."
)
INVALID_LINK = "El link no es válido o ya venció. Pedí uno nuevo."


def _set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_ttl_days * 24 * 60 * 60,
        path=REFRESH_COOKIE_PATH,
        httponly=True,  # JavaScript no la puede leer (protege ante XSS)
        secure=settings.cookie_secure,  # solo por HTTPS en producción
        samesite="strict",  # no viaja en requests desde otros sitios (protege ante CSRF)
    )


def _token_response(response: Response, tokens: service.IssuedTokens) -> TokenResponse:
    _set_refresh_cookie(response, tokens.refresh_token)
    return TokenResponse(
        access_token=tokens.access_token,
        expires_in=get_settings().access_token_ttl_minutes * 60,
    )


def _too_many_attempts(error: rate_limit.RateLimitedError) -> HTTPException:
    minutes = -(-error.retry_after_seconds // 60)  # redondeo hacia arriba
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Demasiados intentos. Probá de nuevo en {minutes} minuto(s).",
        headers={"Retry-After": str(error.retry_after_seconds)},
    )


def _send_later(background: BackgroundTasks, mailer: Mailer, emails: list[Email]) -> None:
    for email in emails:
        background.add_task(mailer.send, email)


@router.post("/register", status_code=status.HTTP_202_ACCEPTED)
def register(
    data: UserCreate,
    db: DbSession,
    request: Request,
    background: BackgroundTasks,
    mailer: MailerDep,
) -> MessageResponse:
    """Crea la cuenta (sin activar) y manda un link de confirmación por email.

    Responde lo mismo aunque el email ya esté registrado, para no revelar quién tiene cuenta.
    """
    try:
        rate_limit.hit(db, limits.REGISTER_PER_IP, f"ip:{limits.client_ip(request)}")
        emails = service.register(db, data)
    except rate_limit.RateLimitedError as exc:
        raise _too_many_attempts(exc) from None
    except users_service.UsernameTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "El username ya está en uso") from None
    _send_later(background, mailer, emails)
    return MessageResponse(detail=REGISTER_MESSAGE)


@router.post("/verify-email")
def verify_email(data: VerifyEmailRequest, db: DbSession) -> UserPrivate:
    """Confirma el email con el token del link. El token es de un solo uso."""
    try:
        user = service.verify_email(db, data.token)
    except service.InvalidEmailTokenError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, INVALID_LINK) from None
    return UserPrivate.model_validate(user)


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
def resend_verification(
    data: ResendVerificationRequest,
    db: DbSession,
    request: Request,
    background: BackgroundTasks,
    mailer: MailerDep,
) -> MessageResponse:
    try:
        rate_limit.hit(db, limits.RESEND_PER_IP, f"ip:{limits.client_ip(request)}")
        rate_limit.hit(db, limits.RESEND_PER_EMAIL, f"email:{data.email}")
    except rate_limit.RateLimitedError as exc:
        raise _too_many_attempts(exc) from None
    _send_later(background, mailer, service.resend_verification(db, data.email))
    return MessageResponse(detail=REGISTER_MESSAGE)


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    data: ForgotPasswordRequest,
    db: DbSession,
    request: Request,
    background: BackgroundTasks,
    mailer: MailerDep,
) -> MessageResponse:
    """Manda un link para elegir una contraseña nueva.

    Responde lo mismo aunque el email no tenga cuenta, para no revelar quién está registrado.
    """
    try:
        rate_limit.hit(db, limits.FORGOT_PASSWORD_PER_IP, f"ip:{limits.client_ip(request)}")
        rate_limit.hit(db, limits.FORGOT_PASSWORD_PER_EMAIL, f"email:{data.email}")
    except rate_limit.RateLimitedError as exc:
        raise _too_many_attempts(exc) from None
    _send_later(background, mailer, service.request_password_reset(db, data.email))
    return MessageResponse(detail=RESET_LINK_SENT_MESSAGE)


@router.post("/reset-password")
def reset_password(
    data: ResetPasswordRequest,
    db: DbSession,
    background: BackgroundTasks,
    mailer: MailerDep,
) -> MessageResponse:
    """Cambia la contraseña con el token del link y cierra todas las sesiones abiertas."""
    try:
        emails = service.reset_password(db, data.token, data.password)
    except service.InvalidEmailTokenError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, INVALID_LINK) from None
    _send_later(background, mailer, emails)
    return MessageResponse(
        detail="Listo, tu contraseña cambió. Iniciá sesión con la contraseña nueva."
    )


@router.post("/login")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbSession,
    request: Request,
    response: Response,
) -> TokenResponse:
    """Login con username **o** email en el campo `username` (formato OAuth2)."""
    account_key = limits.account_key(form.username)
    ip_key = f"ip:{limits.client_ip(request)}"
    try:
        rate_limit.check(db, limits.LOGIN_FAILURES_PER_ACCOUNT, account_key)
        rate_limit.check(db, limits.LOGIN_FAILURES_PER_IP, ip_key)
    except rate_limit.RateLimitedError as exc:
        raise _too_many_attempts(exc) from None

    try:
        user = service.authenticate(db, form.username, form.password)
    except service.InvalidCredentialsError:
        rate_limit.record(db, limits.LOGIN_FAILURES_PER_ACCOUNT, account_key)
        rate_limit.record(db, limits.LOGIN_FAILURES_PER_IP, ip_key)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except service.EmailNotVerifiedError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Tenés que confirmar tu email antes de iniciar sesión.",
        ) from None

    rate_limit.reset(db, limits.LOGIN_FAILURES_PER_ACCOUNT, account_key)
    return _token_response(response, service.login(db, user))


@router.post("/refresh")
def refresh(
    db: DbSession,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> TokenResponse:
    if refresh_token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta el refresh token")
    try:
        tokens = service.refresh(db, refresh_token)
    except service.InvalidRefreshTokenError:
        response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión inválida o vencida") from None
    return _token_response(response, tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    db: DbSession,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> None:
    if refresh_token is not None:
        service.logout(db, refresh_token)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
