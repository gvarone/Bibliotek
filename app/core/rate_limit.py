"""Límite de intentos con ventana deslizante, guardado en Postgres.

Al vivir en la base, el conteo es el mismo para todos los procesos y servidores de la app
y sobrevive a reinicios, sin sumar infraestructura (como Redis).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.orm import Session

from app.auth.models import RateLimitEvent


@dataclass(frozen=True, slots=True)
class Limit:
    action: str
    max_attempts: int
    window: timedelta


class RateLimitedError(Exception):
    def __init__(self, retry_after: timedelta) -> None:
        super().__init__("Demasiados intentos")
        self.retry_after_seconds = max(1, int(retry_after.total_seconds()) + 1)


def check(db: Session, limit: Limit, key: str) -> None:
    """Lanza RateLimitedError si `key` ya agotó sus intentos en la ventana de `limit`."""
    since = datetime.now(UTC) - limit.window
    count, oldest = db.execute(
        select(func.count(), func.min(RateLimitEvent.created_at)).where(
            RateLimitEvent.action == limit.action,
            RateLimitEvent.key == key,
            RateLimitEvent.created_at > since,
        )
    ).one()
    if count >= limit.max_attempts and oldest is not None:
        # Se libera un intento cuando el más viejo de la ventana sale de ella.
        raise RateLimitedError(retry_after=oldest + limit.window - datetime.now(UTC))


def record(db: Session, limit: Limit, key: str) -> None:
    db.add(RateLimitEvent(action=limit.action, key=key))
    db.commit()


def hit(db: Session, limit: Limit, key: str) -> None:
    """Chequea y registra el intento (para acciones que cuentan siempre, no solo si fallan)."""
    check(db, limit, key)
    record(db, limit, key)


def reset(db: Session, limit: Limit, key: str) -> None:
    db.execute(
        delete(RateLimitEvent).where(
            RateLimitEvent.action == limit.action, RateLimitEvent.key == key
        )
    )
    db.commit()


def delete_older_than(db: Session, age: timedelta) -> int:
    # Un DELETE devuelve un CursorResult (tiene rowcount), aunque el tipo diga Result.
    result = cast(
        CursorResult[Any],
        db.execute(
            delete(RateLimitEvent).where(RateLimitEvent.created_at < datetime.now(UTC) - age)
        ),
    )
    db.commit()
    return result.rowcount
