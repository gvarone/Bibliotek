from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAt, UpdatedAt, UUIDPk


class Role(StrEnum):
    USER = "USER"
    ADMIN = "ADMIN"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # Únicos sin distinguir mayúsculas: no pueden convivir "Guido" y "guido".
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
        Index("uq_users_username_lower", text("lower(username)"), unique=True),
        CheckConstraint("username ~ '^[A-Za-z0-9_]{3,30}$'", name="username_format"),
    )

    id: Mapped[UUIDPk]
    email: Mapped[str] = mapped_column(String(254))
    username: Mapped[str] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(50))
    bio: Mapped[str | None] = mapped_column(Text)
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, length=20, create_constraint=True, name="role"),
        default=Role.USER,
        server_default=Role.USER.value,
    )
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]
