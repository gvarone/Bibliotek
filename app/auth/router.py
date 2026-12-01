from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.auth import service
from app.auth.dependencies import DbSession
from app.auth.schemas import TokenResponse
from app.core.config import get_settings
from app.users import service as users_service
from app.users.schemas import UserCreate, UserPrivate

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth"  # el navegador solo la manda a /api/auth/*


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


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(data: UserCreate, db: DbSession) -> UserPrivate:
    try:
        user = users_service.create_user(db, data)
    except users_service.EmailTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "El email ya está registrado") from None
    except users_service.UsernameTakenError:
        raise HTTPException(status.HTTP_409_CONFLICT, "El username ya está en uso") from None
    return UserPrivate.model_validate(user)


@router.post("/login")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DbSession,
    response: Response,
) -> TokenResponse:
    """Login con username **o** email en el campo `username` (formato OAuth2)."""
    try:
        user = service.authenticate(db, form.username, form.password)
    except service.InvalidCredentialsError:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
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
