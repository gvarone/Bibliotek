from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAt, UUIDPk


class RefreshToken(Base):
    """Refresh token emitido a un usuario. Se guarda solo el hash SHA-256, nunca el token.

    Rotación: cada uso revoca el token y emite otro de la misma `family_id`. Si llega un
    token ya revocado, alguien lo reutilizó (posible robo) y se revoca toda la familia.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[UUIDPk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    family_id: Mapped[UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[CreatedAt]


class TokenPurpose(StrEnum):
    VERIFY_EMAIL = "VERIFY_EMAIL"
    # Para "olvidé mi contraseña" (todavía no implementado).
    RESET_PASSWORD = "RESET_PASSWORD"  # noqa: S105  (no es una contraseña)


class EmailToken(Base):
    """Token de un solo uso enviado por email. Se guarda solo el hash SHA-256."""

    __tablename__ = "email_tokens"

    id: Mapped[UUIDPk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[TokenPurpose] = mapped_column(
        Enum(TokenPurpose, native_enum=False, length=20, create_constraint=True, name="purpose")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[CreatedAt]


class RateLimitEvent(Base):
    """Un intento contado por el límite de intentos (p. ej. un login fallido desde una IP).

    `key` identifica a quién se limita: 'ip:1.2.3.4', 'account:guido', 'email:x@y.com'.
    Las filas viejas las borra el job de limpieza.
    """

    __tablename__ = "rate_limit_events"
    __table_args__ = (Index("ix_rate_limit_events_lookup", "action", "key", "created_at"),)

    id: Mapped[UUIDPk]
    action: Mapped[str] = mapped_column(String(50))
    key: Mapped[str] = mapped_column(String(320))
    created_at: Mapped[CreatedAt]
