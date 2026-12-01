from uuid import UUID

from pydantic import BaseModel


class CoverUrls(BaseModel):
    small: str
    medium: str
    large: str


class AuthorRead(BaseModel):
    id: UUID
    name: str
    ol_key: str | None


class BookRead(BaseModel):
    id: UUID
    ol_key: str | None
    title: str
    authors: list[AuthorRead]
    description: str | None
    publication_year: int | None
    isbn13: str | None
    cover: CoverUrls | None


class BookSummary(BaseModel):
    """Datos mínimos de un libro para mostrarlo dentro de listados (estantería, diario)."""

    id: UUID
    ol_key: str | None
    title: str
    authors: list[str]
    publication_year: int | None
    cover: CoverUrls | None


class BookSearchItem(BaseModel):
    """Resultado de búsqueda. `book_id` está si el libro ya existe en Bibliotek."""

    ol_key: str
    title: str
    authors: list[str]
    first_publish_year: int | None
    edition_count: int
    cover: CoverUrls | None
    book_id: UUID | None


class BookSearchPage(BaseModel):
    total: int
    page: int
    limit: int
    items: list[BookSearchItem]
