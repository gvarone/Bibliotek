"""Lógica de negocio de usuarios. No sabe nada de HTTP: lanza excepciones de dominio."""

from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.users.models import User
from app.users.schemas import UserCreate


class EmailTakenError(Exception):
    pass


class UsernameTakenError(Exception):
    pass


def get_by_id(db: Session, user_id: UUID) -> User | None:
    return db.get(User, user_id)


def get_by_username(db: Session, username: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.username) == username.lower()))


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


def get_by_login(db: Session, identifier: str) -> User | None:
    """Busca por email si el identificador tiene '@', si no por username."""
    if "@" in identifier:
        return get_by_email(db, identifier)
    return get_by_username(db, identifier)


def create_user(db: Session, data: UserCreate, password_hash: str) -> User:
    """Crea un usuario sin verificar. El hash se calcula afuera (ver auth.service.register)."""
    if get_by_email(db, data.email) is not None:
        raise EmailTakenError
    if get_by_username(db, data.username) is not None:
        raise UsernameTakenError

    user = User(
        email=data.email,
        username=data.username,
        display_name=data.display_name,
        password_hash=password_hash,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        # Dos registros simultáneos pueden pasar los chequeos de arriba: la base decide.
        db.rollback()
        if isinstance(exc.orig, UniqueViolation) and exc.orig.diag.constraint_name:
            if "email" in exc.orig.diag.constraint_name:
                raise EmailTakenError from exc
            if "username" in exc.orig.diag.constraint_name:
                raise UsernameTakenError from exc
        raise
    return user
