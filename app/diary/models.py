from datetime import date
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.books.models import Book
from app.core.db import Base, CreatedAt, UpdatedAt, UUIDPk
from app.users.models import User


class ReadingLog(Base):
    """Entrada del diario: una lectura de un libro (puede haber varias, p. ej. relecturas).

    La reseña es opcional y vive dentro de la entrada, como en Letterboxd. `rating` guarda
    la nota que el usuario le dio en ese momento (1-10).
    """

    __tablename__ = "reading_logs"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 10", name="rating_range"),
        CheckConstraint(
            "finished_on IS NULL OR started_on IS NULL OR finished_on >= started_on",
            name="dates_order",
        ),
        # Una lectura en curso (sin fecha de fin) todavía no tiene nota.
        CheckConstraint("rating IS NULL OR finished_on IS NOT NULL", name="rating_requires_finish"),
        # El diario de un usuario se lista por fecha de fin, de la más reciente a la más vieja.
        Index("ix_reading_logs_user_finished", "user_id", "finished_on"),
    )

    id: Mapped[UUIDPk]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    book_id: Mapped[UUID] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    started_on: Mapped[date | None] = mapped_column(Date)
    finished_on: Mapped[date | None] = mapped_column(Date)
    is_reread: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    review_text: Mapped[str | None] = mapped_column(Text)
    contains_spoiler: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    book: Mapped[Book] = relationship()
    user: Mapped[User] = relationship()


class Like(Base):
    """'Me gusta' de un usuario sobre una entrada del diario (una vez por entrada)."""

    __tablename__ = "likes"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    reading_log_id: Mapped[UUID] = mapped_column(
        ForeignKey("reading_logs.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[CreatedAt]
