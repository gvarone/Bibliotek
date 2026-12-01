from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String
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
