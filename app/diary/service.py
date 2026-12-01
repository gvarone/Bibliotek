"""Diario: cada lectura de un libro (con relecturas), su nota y su reseña.

Registrar o editar una lectura actualiza la estantería (ver `shelf.service.record_reading`),
en la misma transacción: el diario y la estantería nunca quedan desincronizados.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import exists, extract, func, select
from sqlalchemy.orm import Session, selectinload

from app.books import service as books_service
from app.core.pagination import offset
from app.diary.models import ReadingLog
from app.diary.schemas import ReadingLogCreate, ReadingLogRead
from app.shelf import service as shelf_service
from app.users.models import User


class ReadingLogNotFoundError(Exception):
    pass


class NotOwnerError(Exception):
    pass


class InvalidReadingError(Exception):
    """Los datos de la lectura no son coherentes (el mensaje explica por qué)."""


# Campos que, si cambian, afectan a la estantería.
_SHELF_FIELDS = frozenset({"finished_on", "rating"})


def create(db: Session, user: User, data: ReadingLogCreate) -> ReadingLog:
    """Registra una lectura.

    Raises:
        books_service.BookNotFoundError: el libro no existe en Bibliotek.
        InvalidReadingError: fechas o nota incoherentes.
    """
    books_service.require(db, data.book_id)
    _check(data.started_on, data.finished_on, data.rating)
    is_reread = data.is_reread
    if is_reread is None:
        is_reread = _has_finished_reading(db, user.id, data.book_id)

    log = ReadingLog(
        user_id=user.id,
        book_id=data.book_id,
        started_on=data.started_on,
        finished_on=data.finished_on,
        rating=data.rating,
        review_text=data.review_text,
        contains_spoiler=data.contains_spoiler,
        is_reread=is_reread,
    )
    db.add(log)
    db.flush()
    _sync_shelf(db, log)
    db.commit()
    return log


def get(db: Session, log_id: UUID) -> ReadingLog | None:
    return db.get(ReadingLog, log_id)


def update(db: Session, user: User, log_id: UUID, changes: dict[str, Any]) -> ReadingLog:
    """Modifica una lectura propia. `changes` tiene solo los campos que se mandaron.

    Raises:
        ReadingLogNotFoundError, NotOwnerError, InvalidReadingError.
    """
    log = _owned(db, user, log_id)
    # contains_spoiler e is_reread no admiten null: mandar null no cambia nada.
    changes = {
        key: value
        for key, value in changes.items()
        if value is not None or key not in {"contains_spoiler", "is_reread"}
    }
    _check(
        changes.get("started_on", log.started_on),
        changes.get("finished_on", log.finished_on),
        changes.get("rating", log.rating),
    )
    for key, value in changes.items():
        setattr(log, key, value)
    db.flush()
    if _SHELF_FIELDS & changes.keys():
        _sync_shelf(db, log)
    db.commit()
    return log


def delete(db: Session, user: User, log_id: UUID) -> None:
    """Borra una lectura propia. La estantería no cambia (sigue el estado vigente)."""
    db.delete(_owned(db, user, log_id))
    db.commit()


def list_for_user(
    db: Session, user_id: UUID, year: int | None, *, page: int, limit: int
) -> tuple[int, list[ReadingLog]]:
    """Diario de un usuario: primero las lecturas en curso, después por fecha de fin."""
    query = select(ReadingLog).where(ReadingLog.user_id == user_id)
    if year is not None:
        query = query.where(extract("year", ReadingLog.finished_on) == year)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    logs = db.scalars(
        query.options(selectinload(ReadingLog.book), selectinload(ReadingLog.user))
        .order_by(
            ReadingLog.finished_on.desc().nulls_first(),
            ReadingLog.created_at.desc(),
            ReadingLog.id.desc(),
        )
        .offset(offset(page, limit))
        .limit(limit)
    ).all()
    return total, list(logs)


def to_read(log: ReadingLog) -> ReadingLogRead:
    return ReadingLogRead(
        id=log.id,
        username=log.user.username,
        book=books_service.to_summary(log.book),
        started_on=log.started_on,
        finished_on=log.finished_on,
        is_reread=log.is_reread,
        rating=log.rating,
        review_text=log.review_text,
        contains_spoiler=log.contains_spoiler,
        created_at=log.created_at,
        updated_at=log.updated_at,
    )


# ---- Internos ----------------------------------------------------------------------------


def _check(started_on: date | None, finished_on: date | None, rating: int | None) -> None:
    """Reglas de una lectura. La base las garantiza con CHECKs; acá se explican al usuario."""
    # Un día de margen: "hoy" en UTC puede ser todavía "ayer" en la zona del usuario.
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    if finished_on is not None and finished_on > tomorrow:
        raise InvalidReadingError("La fecha de fin no puede ser futura")
    if started_on is not None and started_on > tomorrow:
        raise InvalidReadingError("La fecha de inicio no puede ser futura")
    if started_on is not None and finished_on is not None and finished_on < started_on:
        raise InvalidReadingError("La fecha de fin no puede ser anterior a la de inicio")
    if rating is not None and finished_on is None:
        raise InvalidReadingError("Para calificar una lectura, indicá la fecha de fin")


def _owned(db: Session, user: User, log_id: UUID) -> ReadingLog:
    log = get(db, log_id)
    if log is None:
        raise ReadingLogNotFoundError
    if log.user_id != user.id:
        raise NotOwnerError
    return log


def _has_finished_reading(db: Session, user_id: UUID, book_id: UUID) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(
                    ReadingLog.user_id == user_id,
                    ReadingLog.book_id == book_id,
                    ReadingLog.finished_on.is_not(None),
                )
            )
        )
    )


def _sync_shelf(db: Session, log: ReadingLog) -> None:
    shelf_service.record_reading(
        db, log.user_id, log.book_id, finished=log.finished_on is not None, rating=log.rating
    )
