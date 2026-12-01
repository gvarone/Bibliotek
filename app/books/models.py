from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, CreatedAt, UpdatedAt, UUIDPk


class Author(Base):
    """Autor. Caché local de Open Library (external_id = clave de autor, ej. 'OL23919A')."""

    __tablename__ = "authors"

    id: Mapped[UUIDPk]
    external_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class BookAuthor(Base):
    """Relación muchos-a-muchos libro <-> autor, con el orden en que aparecen."""

    __tablename__ = "book_authors"

    book_id: Mapped[UUID] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), primary_key=True
    )
    author_id: Mapped[UUID] = mapped_column(
        ForeignKey("authors.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")


class Book(Base):
    """Libro. Caché local de Open Library (external_id = clave de obra, ej. 'OL45883W')."""

    __tablename__ = "books"
    __table_args__ = (
        # Búsqueda de texto completo por título. 'simple' no aplica reglas de un idioma
        # en particular, porque los títulos vienen en muchos idiomas.
        Index(
            "ix_books_title_fts",
            text("to_tsvector('simple', title)"),
            postgresql_using="gin",
        ),
    )

    id: Mapped[UUIDPk]
    external_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    isbn13: Mapped[str | None] = mapped_column(String(13), index=True)
    title: Mapped[str] = mapped_column(String(500))
    # ID de portada de Open Library; las URLs de cada tamaño se arman al responder.
    cover_id: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    publication_year: Mapped[int | None] = mapped_column(SmallInteger)
    # Última vez que se trajeron los datos de Open Library (lo usa el job de refresco).
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    authors: Mapped[list[Author]] = relationship(
        secondary="book_authors",
        order_by=BookAuthor.position,
        lazy="selectin",
    )
