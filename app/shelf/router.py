from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.auth.dependencies import CurrentUser, DbSession
from app.books import service as books_service
from app.core.pagination import Page, PageLimit, PageNumber
from app.shelf import service
from app.shelf.models import ShelfStatus
from app.shelf.schemas import ShelfEntryRead, ShelfEntryWrite
from app.users import service as users_service

router = APIRouter(tags=["shelf"])


@router.get("/users/me/shelf/{book_id}")
def read_my_entry(book_id: UUID, user: CurrentUser, db: DbSession) -> ShelfEntryRead:
    """Estado y nota del libro en mi estantería (404 si no está)."""
    entry = service.get_entry(db, user.id, book_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El libro no está en tu estantería")
    return service.to_read(entry)


@router.put("/users/me/shelf/{book_id}")
def set_my_entry(
    book_id: UUID, data: ShelfEntryWrite, user: CurrentUser, db: DbSession
) -> ShelfEntryRead:
    """Agrega el libro a mi estantería o reemplaza su estado y su nota."""
    try:
        entry = service.set_entry(db, user.id, book_id, data.status, data.rating)
    except books_service.BookNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Libro no encontrado") from None
    return service.to_read(entry)


@router.delete("/users/me/shelf/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_entry(book_id: UUID, user: CurrentUser, db: DbSession) -> None:
    """Saca el libro de mi estantería. Las lecturas del diario no se borran."""
    service.remove_entry(db, user.id, book_id)


@router.get("/users/{username}/shelf")
def list_shelf(
    username: str,
    db: DbSession,
    status_: Annotated[ShelfStatus | None, Query(alias="status")] = None,
    page: PageNumber = 1,
    limit: PageLimit = 20,
) -> Page[ShelfEntryRead]:
    """Estantería pública de un usuario, lo más reciente primero."""
    user = users_service.get_by_username(db, username)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    total, entries = service.list_for_user(db, user.id, status_, page=page, limit=limit)
    return Page(total=total, page=page, limit=limit, items=[service.to_read(e) for e in entries])
