"""Job: vuelve a traer de Open Library los libros con datos más viejos.

Pensado para correr en horarios de poco tráfico, disparado por un cron externo:

    uv run python -m app.jobs.refresh_books --limit 200 --older-than-days 30

Procesa de a un libro, con commit por libro: si uno falla, se registra y sigue con el resto.
El cliente respeta el límite de requests por segundo de Open Library.
"""

import argparse
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.books import service
from app.books.models import Book
from app.books.openlibrary import OpenLibraryClient, OpenLibraryError, WorkNotFoundError
from app.core.db import SessionLocal

logger = logging.getLogger("bibliotek.jobs.refresh_books")


@dataclass
class RefreshReport:
    refreshed: int = 0
    not_found: int = 0
    failed: int = 0


def books_to_refresh(db: Session, *, limit: int, older_than: timedelta) -> list[str]:
    """Claves de Open Library de los libros a refrescar, primero los nunca sincronizados."""
    cutoff = datetime.now(UTC) - older_than
    keys = db.scalars(
        select(Book.external_id)
        .where(
            Book.external_id.is_not(None),
            or_(Book.synced_at.is_(None), Book.synced_at < cutoff),
        )
        .order_by(Book.synced_at.asc().nulls_first())
        .limit(limit)
    )
    return [key for key in keys if key is not None]


def refresh_books(
    db: Session, client: OpenLibraryClient, *, limit: int, older_than: timedelta
) -> RefreshReport:
    report = RefreshReport()
    for ol_key in books_to_refresh(db, limit=limit, older_than=older_than):
        try:
            service.sync_from_openlibrary(db, client, ol_key)
            report.refreshed += 1
        except WorkNotFoundError:
            # La obra ya no existe en Open Library: se conservan nuestros datos.
            db.rollback()
            report.not_found += 1
            logger.warning("Obra %s no encontrada en Open Library", ol_key)
        except OpenLibraryError:
            db.rollback()
            report.failed += 1
            logger.exception("Error refrescando %s", ol_key)
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--limit", type=int, default=200, help="máximo de libros a refrescar")
    parser.add_argument(
        "--older-than-days", type=int, default=30, help="refrescar si pasaron más de N días"
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as db, OpenLibraryClient() as client:
        report = refresh_books(
            db, client, limit=args.limit, older_than=timedelta(days=args.older_than_days)
        )
    logger.info(
        "Listo: %d actualizados, %d no encontrados, %d con error",
        report.refreshed,
        report.not_found,
        report.failed,
    )


if __name__ == "__main__":
    main()
