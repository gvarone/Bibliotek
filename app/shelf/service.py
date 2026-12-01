"""Estantería: el estado actual y la nota vigente de cada libro para cada usuario."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.books import service as books_service
from app.core.pagination import offset
from app.shelf.models import RATEABLE_STATUSES, ShelfEntry, ShelfStatus
from app.shelf.schemas import ShelfEntryRead


def get_entry(db: Session, user_id: UUID, book_id: UUID) -> ShelfEntry | None:
    return db.scalar(
        select(ShelfEntry).where(ShelfEntry.user_id == user_id, ShelfEntry.book_id == book_id)
    )


def set_entry(
    db: Session, user_id: UUID, book_id: UUID, status: ShelfStatus, rating: int | None
) -> ShelfEntry:
    """Pone el libro en la estantería con ese estado y esa nota (o los reemplaza).

    Raises:
        books_service.BookNotFoundError: el libro no existe en Bibliotek.
    """
    books_service.require(db, book_id)
    entry = _upsert(db, user_id, book_id, status, rating)
    db.commit()
    return entry


def remove_entry(db: Session, user_id: UUID, book_id: UUID) -> None:
    db.execute(
        delete(ShelfEntry).where(ShelfEntry.user_id == user_id, ShelfEntry.book_id == book_id)
    )
    db.commit()


def record_reading(
    db: Session, user_id: UUID, book_id: UUID, *, finished: bool, rating: int | None
) -> None:
    """Refleja en la estantería una lectura del diario (sin commit: lo hace quien llama).

    - Lectura terminada: el libro pasa a "leído"; si la lectura tiene nota, esa es la nueva
      nota vigente (si no, se conserva la que había).
    - Lectura en curso: pasa a "leyendo", salvo que ya estuviera leído (es una relectura y
      el libro sigue contando como leído) o leyéndose.
    """
    entry = get_entry(db, user_id, book_id)
    if finished:
        kept = entry.rating if entry is not None and entry.status in RATEABLE_STATUSES else None
        _upsert(db, user_id, book_id, ShelfStatus.READ, rating if rating is not None else kept)
    elif entry is None or entry.status in (ShelfStatus.WANT_TO_READ, ShelfStatus.ABANDONED):
        _upsert(db, user_id, book_id, ShelfStatus.READING, None)


def list_for_user(
    db: Session, user_id: UUID, status: ShelfStatus | None, *, page: int, limit: int
) -> tuple[int, list[ShelfEntry]]:
    """Estantería de un usuario, lo más reciente primero."""
    query = select(ShelfEntry).where(ShelfEntry.user_id == user_id)
    if status is not None:
        query = query.where(ShelfEntry.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    entries = db.scalars(
        query.options(selectinload(ShelfEntry.book))
        .order_by(ShelfEntry.updated_at.desc(), ShelfEntry.id.desc())
        .offset(offset(page, limit))
        .limit(limit)
    ).all()
    return total, list(entries)


def to_read(entry: ShelfEntry) -> ShelfEntryRead:
    return ShelfEntryRead(
        book=books_service.to_summary(entry.book),
        status=entry.status,
        rating=entry.rating,
        updated_at=entry.updated_at,
    )


def _upsert(
    db: Session, user_id: UUID, book_id: UUID, status: ShelfStatus, rating: int | None
) -> ShelfEntry:
    """INSERT ... ON CONFLICT: seguro si llegan dos requests a la vez para el mismo libro."""
    values = {"status": status, "rating": rating}
    entry_id = db.scalars(
        insert(ShelfEntry)
        .values(user_id=user_id, book_id=book_id, **values)
        .on_conflict_do_update(index_elements=[ShelfEntry.user_id, ShelfEntry.book_id], set_=values)
        .returning(ShelfEntry.id)
    ).one()
    # populate_existing: si la entrada ya estaba en la sesión, recarga los valores nuevos.
    return db.get_one(ShelfEntry, entry_id, populate_existing=True)
