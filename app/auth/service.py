"""Login, emisión y rotación de refresh tokens, logout."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.models import RefreshToken
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_password,
)
from app.users import service as users_service
from app.users.models import User


class InvalidCredentialsError(Exception):
    pass


class InvalidRefreshTokenError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    refresh_token: str


def authenticate(db: Session, identifier: str, password: str) -> User:
    user = users_service.get_by_login(db, identifier)
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise InvalidCredentialsError
    return user


def _issue(db: Session, user_id: UUID, family_id: UUID) -> IssuedTokens:
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_refresh_token(raw_refresh),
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
        .where(RefreshToken.token_hash == hash_refresh_token(raw_refresh))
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
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_refresh))
    )
    if token is not None:
        _revoke_family(db, token.family_id)
