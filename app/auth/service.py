"""Registro, verificación de email, recuperación de contraseña, login, rotación de refresh
tokens y logout.

Los servicios no mandan emails: devuelven los `Email` a enviar y el router los despacha en
segundo plano. Así la lógica se testea sin SMTP y la respuesta no espera al envío.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import emails, limits
from app.auth.models import EmailToken, RefreshToken, TokenPurpose
from app.core import rate_limit
from app.core.config import get_settings
from app.core.mail import Email
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.users import service as users_service
from app.users.models import User
from app.users.schemas import UserCreate


class InvalidCredentialsError(Exception):
    pass


class EmailNotVerifiedError(Exception):
    pass


class InvalidRefreshTokenError(Exception):
    pass


class InvalidEmailTokenError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    refresh_token: str


# ---- Registro y verificación de email --------------------------------------------------


def register(db: Session, data: UserCreate) -> list[Email]:
    """Registra un usuario y devuelve los emails a enviar.

    El resultado visible es el mismo exista o no el email, para no revelar quién tiene
    cuenta: si es nuevo, se crea la cuenta sin verificar y se manda el link; si ya existe,
    se le avisa al dueño por mail. El username sí puede dar error (es público de todos
    modos, porque aparece en la URL del perfil).

    Raises:
        users_service.UsernameTakenError: el username ya está en uso.
    """
    # El hash (lo más lento) se calcula en todos los caminos: así el tiempo de respuesta
    # tampoco delata si el email existía.
    password_hash = hash_password(data.password)

    if users_service.get_by_username(db, data.username) is not None:
        raise users_service.UsernameTakenError

    existing = users_service.get_by_email(db, data.email)
    if existing is not None:
        if existing.is_verified:
            return [emails.account_exists_email(existing)]
        # Se registró pero nunca confirmó: le reenviamos el link.
        return [emails.verification_email(existing, _issue_email_token(db, existing))]

    try:
        user = users_service.create_user(db, data, password_hash)
    except users_service.EmailTakenError:
        return []  # alguien registró el mismo email en paralelo: misma respuesta, sin mail
    return [emails.verification_email(user, _issue_email_token(db, user))]


def resend_verification(db: Session, email: str) -> list[Email]:
    """Reenvía el link de verificación si corresponde. Nunca revela si el email existe."""
    user = users_service.get_by_email(db, email)
    if user is None or user.is_verified:
        return []
    return [emails.verification_email(user, _issue_email_token(db, user))]


def verify_email(db: Session, raw_token: str) -> User:
    user = _consume_email_token(db, raw_token, TokenPurpose.VERIFY_EMAIL)
    db.commit()
    return user


# ---- Recuperación de contraseña --------------------------------------------------------


def request_password_reset(db: Session, email: str) -> list[Email]:
    """Manda el link para elegir una contraseña nueva. Nunca revela si el email existe."""
    user = users_service.get_by_email(db, email)
    if user is None:
        return []
    token = _issue_email_token(db, user, TokenPurpose.RESET_PASSWORD)
    return [emails.password_reset_email(user, token)]


def reset_password(db: Session, raw_token: str, new_password: str) -> list[Email]:
    """Cambia la contraseña con el token del link y cierra todas las sesiones del usuario.

    Raises:
        InvalidEmailTokenError: el token no existe, ya se usó, venció o es de otro propósito.
    """
    password_hash = hash_password(new_password)  # antes del lock: es lo más lento
    user = _consume_email_token(db, raw_token, TokenPurpose.RESET_PASSWORD)
    user.password_hash = password_hash
    # Si alguien tenía la sesión (o la contraseña), deja de servirle.
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()
    # El dueño ya demostró quién es: se le devuelven los intentos de login.
    for identifier in (user.username, user.email):
        rate_limit.reset(db, limits.LOGIN_FAILURES_PER_ACCOUNT, limits.account_key(identifier))
    return [emails.password_changed_email(user)]


# ---- Tokens de email -------------------------------------------------------------------


def _consume_email_token(db: Session, raw_token: str, purpose: TokenPurpose) -> User:
    """Marca como usado un token válido y devuelve su usuario (sin hacer commit).

    Abrir un link mandado al email prueba que la casilla es del usuario, así que también
    deja la cuenta verificada si todavía no lo estaba.

    Raises:
        InvalidEmailTokenError: el token no existe, ya se usó, venció o es de otro propósito.
    """
    token = db.scalar(
        select(EmailToken)
        .where(EmailToken.token_hash == hash_token(raw_token), EmailToken.purpose == purpose)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise InvalidEmailTokenError
    user = db.get_one(User, token.user_id)
    token.used_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now
    return user


def _token_ttl(purpose: TokenPurpose) -> timedelta:
    settings = get_settings()
    if purpose is TokenPurpose.RESET_PASSWORD:
        return timedelta(minutes=settings.password_reset_ttl_minutes)
    return timedelta(hours=settings.email_token_ttl_hours)


def _issue_email_token(
    db: Session, user: User, purpose: TokenPurpose = TokenPurpose.VERIFY_EMAIL
) -> str:
    """Crea un token de un solo uso e invalida los anteriores del mismo propósito."""
    now = datetime.now(UTC)
    db.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user.id,
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw = generate_refresh_token()
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(raw),
            expires_at=now + _token_ttl(purpose),
        )
    )
    db.commit()
    return raw


# ---- Login y sesiones ------------------------------------------------------------------


def authenticate(db: Session, identifier: str, password: str) -> User:
    """Valida credenciales. Solo después de una contraseña correcta se informa si falta
    verificar el email (quien la sabe es el dueño de la cuenta)."""
    user = users_service.get_by_login(db, identifier)
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise InvalidCredentialsError
    if not user.is_verified:
        raise EmailNotVerifiedError
    return user


def _issue(db: Session, user_id: UUID, family_id: UUID) -> IssuedTokens:
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_token(raw_refresh),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_ttl_days),
        )
    )
    db.commit()
    return IssuedTokens(access_token=create_access_token(user_id), refresh_token=raw_refresh)


def login(db: Session, user: User) -> IssuedTokens:
    """Inicia una sesión nueva: una familia de refresh tokens nueva."""
    return _issue(db, user.id, family_id=uuid7())


def _revoke_family(db: Session, family_id: UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()


def refresh(db: Session, raw_refresh: str) -> IssuedTokens:
    """Canjea un refresh token por uno nuevo (rotación) y un access token nuevo."""
    token = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(raw_refresh))
        .with_for_update()
    )
    if token is None:
        raise InvalidRefreshTokenError
    if token.revoked_at is not None:
        # Un token ya usado volvió a aparecer: alguien más lo tiene. Se corta la sesión entera.
        _revoke_family(db, token.family_id)
        raise InvalidRefreshTokenError
    if token.expires_at <= datetime.now(UTC):
        raise InvalidRefreshTokenError

    token.revoked_at = datetime.now(UTC)
    return _issue(db, token.user_id, family_id=token.family_id)


def logout(db: Session, raw_refresh: str) -> None:
    """Cierra la sesión: revoca toda la familia del token (si existe)."""
    token = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_refresh))
    )
    if token is not None:
        _revoke_family(db, token.family_id)
