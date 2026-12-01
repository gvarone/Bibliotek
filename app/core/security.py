"""Hash de contraseñas, tokens JWT de acceso y tokens de refresco opacos."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

# Argon2id con los parámetros recomendados por pwdlib.
_password_hash = PasswordHash.recommended()

# Hash válido de una contraseña cualquiera: se verifica contra él cuando el usuario no
# existe, para que el login tarde lo mismo y no revele qué usuarios están registrados.
_DUMMY_HASH = _password_hash.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False
    return _password_hash.verify(password, password_hash)


class InvalidTokenError(Exception):
    """El token de acceso es inválido, está vencido o no es de tipo 'access'."""


def create_access_token(user_id: UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> UUID:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "type"]},
        )
        if payload["type"] != "access":
            raise InvalidTokenError
        return UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidTokenError from exc


def generate_refresh_token() -> str:
    """Token aleatorio opaco (no es un JWT): su validez se consulta en la base.

    Se usa para refresh tokens y para los tokens de los emails.
    """
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """Hash con el que se guardan los tokens opacos (nunca se guarda el token en sí).

    SHA-256 alcanza: el token ya tiene 384 bits de entropía, no hace falta Argon2.
    """
    return hashlib.sha256(token.encode()).hexdigest()
