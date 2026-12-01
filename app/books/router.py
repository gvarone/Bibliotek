from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.auth.dependencies import DbSession
from app.books import service
from app.books.dependencies import OpenLibrary
from app.books.openlibrary import WORK_ID_PATTERN, OpenLibraryError, WorkNotFoundError
from app.books.schemas import BookRead, BookSearchPage

router = APIRouter(prefix="/books", tags=["books"])

_UNAVAILABLE = "Open Library no está disponible en este momento, probá de nuevo más tarde"


@router.get("/search")
def search_books(
    db: DbSession,
    client: OpenLibrary,
    q: Annotated[str, Query(min_length=2, max_length=200, description="Título, autor o ISBN")],
    page: Annotated[int, Query(ge=1, le=100)] = 1,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> BookSearchPage:
    """Busca libros en Open Library. No guarda nada en la base."""
    try:
        return service.search(db, client, q, page=page, limit=limit)
    except OpenLibraryError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _UNAVAILABLE) from None


@router.get("/ol/{ol_key}")
def get_book_by_ol_key(
    db: DbSession,
    client: OpenLibrary,
    ol_key: Annotated[str, Path(pattern=WORK_ID_PATTERN, examples=["OL14860424W"])],
) -> BookRead:
    """Ficha de un libro por su clave de Open Library. Si no está en Bibliotek, lo importa."""
    try:
        book = service.get_or_import(db, client, ol_key)
    except WorkNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Libro no encontrado") from None
    except OpenLibraryError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _UNAVAILABLE) from None
    return service.to_read(book)


@router.get("/{book_id}")
def get_book(db: DbSession, book_id: UUID) -> BookRead:
    book = service.get_by_id(db, book_id)
    if book is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Libro no encontrado")
    return service.to_read(book)
