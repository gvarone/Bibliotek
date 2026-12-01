from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.auth.dependencies import CurrentUser, DbSession
from app.books import service as books_service
from app.core.pagination import Page, PageLimit, PageNumber
from app.diary import service
from app.diary.schemas import ReadingLogCreate, ReadingLogRead, ReadingLogUpdate
from app.users import service as users_service

router = APIRouter(tags=["diary"])

_NOT_FOUND = "Lectura no encontrada"


@router.post("/diary", status_code=status.HTTP_201_CREATED)
def create_reading(data: ReadingLogCreate, user: CurrentUser, db: DbSession) -> ReadingLogRead:
    """Registra una lectura en mi diario y actualiza mi estantería.

    Con fecha de fin, el libro pasa a "leído" y la nota (si hay) pasa a ser la vigente. Sin
    fecha de fin es una lectura en curso: el libro pasa a "leyendo" (salvo una relectura).
    """
    try:
        log = service.create(db, user, data)
    except books_service.BookNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Libro no encontrado") from None
    except service.InvalidReadingError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return service.to_read(log)


@router.get("/diary/{log_id}")
def read_reading(log_id: UUID, db: DbSession) -> ReadingLogRead:
    log = service.get(db, log_id)
    if log is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND)
    return service.to_read(log)


@router.patch("/diary/{log_id}")
def update_reading(
    log_id: UUID, data: ReadingLogUpdate, user: CurrentUser, db: DbSession
) -> ReadingLogRead:
    """Modifica una lectura propia. Solo cambian los campos que se mandan."""
    try:
        log = service.update(db, user, log_id, data.model_dump(exclude_unset=True))
    except service.ReadingLogNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
    except service.NotOwnerError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Solo podés modificar tus propias lecturas"
        ) from None
    except service.InvalidReadingError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    return service.to_read(log)


@router.delete("/diary/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reading(log_id: UUID, user: CurrentUser, db: DbSession) -> None:
    try:
        service.delete(db, user, log_id)
    except service.ReadingLogNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _NOT_FOUND) from None
    except service.NotOwnerError:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Solo podés borrar tus propias lecturas"
        ) from None


@router.get("/users/{username}/diary")
def list_diary(
    username: str,
    db: DbSession,
    year: Annotated[int | None, Query(ge=1000, le=9999, description="Año de fin")] = None,
    page: PageNumber = 1,
    limit: PageLimit = 20,
) -> Page[ReadingLogRead]:
    """Diario público de un usuario: lecturas en curso primero, después por fecha de fin."""
    user = users_service.get_by_username(db, username)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuario no encontrado")
    total, logs = service.list_for_user(db, user.id, year, page=page, limit=limit)
    return Page(total=total, page=page, limit=limit, items=[service.to_read(log) for log in logs])
