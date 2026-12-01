from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, Enum, ForeignKey, SmallInteger, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.books.models import Book
from app.core.db import Base, CreatedAt, UpdatedAt, UUIDPk


class ShelfStatus(StrEnum):
    WANT_TO_READ = "WANT_TO_READ"
    READING = "READING"
    READ = "READ"
    ABANDONED = "ABANDONED"


# Estados en los que se puede calificar (el CHECK rating_requires_read lo garantiza).
RATEABLE_STATUSES = frozenset({ShelfStatus.READ, ShelfStatus.ABANDONED})


class ShelfEntry(Base):
    """Estado actual de un libro para un usuario (uno por usuario + libro).

    `rating` es la calificación vigente del usuario para el libro, y la que se usa para
    calcular el promedio del libro. Escala 1-10 = ½ a 5 estrellas.
    """

    __tablename__ = "shelf_entries"
    __table_args__ = (
        UniqueConstraint("user_id", "book_id"),
        CheckConstraint("rating BETWEEN 1 AND 10", name="rating_range"),
        # Solo se califica lo que se terminó o se abandonó.
        CheckConstraint(
            "rating IS NULL OR status IN ('READ', 'ABANDONED')", name="rating_requires_read"
        ),
    )

    id: Mapped[UUIDPk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    book_id: Mapped[UUID] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    status: Mapped[ShelfStatus] = mapped_column(
        Enum(ShelfStatus, native_enum=False, length=20, create_constraint=True, name="status")
    )
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    book: Mapped[Book] = relationship()
