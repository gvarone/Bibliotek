"""Job: borra datos de autenticación que ya no sirven.

    uv run python -m app.jobs.cleanup

- Intentos del límite de intentos de más de un día (la ventana más larga es de 1 hora).
- Tokens de email vencidos o usados hace más de 7 días.
- Refresh tokens vencidos (los revocados se conservan hasta vencer: sirven para detectar
  la reutilización de un token robado).
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Delete, delete, or_
from sqlalchemy.orm import Session

from app.auth.models import EmailToken, RefreshToken
from app.core import rate_limit
from app.core.db import SessionLocal

logger = logging.getLogger("bibliotek.jobs.cleanup")


def _delete(db: Session, statement: Delete) -> int:
    result = cast(CursorResult[Any], db.execute(statement))
    return result.rowcount


def cleanup(db: Session) -> dict[str, int]:
    now = datetime.now(UTC)
    deleted = {
        "rate_limit_events": rate_limit.delete_older_than(db, timedelta(days=1)),
        "email_tokens": _delete(
            db,
            delete(EmailToken).where(
                or_(
                    EmailToken.expires_at < now,
                    EmailToken.used_at < now - timedelta(days=7),
                )
            ),
        ),
        "refresh_tokens": _delete(db, delete(RefreshToken).where(RefreshToken.expires_at < now)),
    }
    db.commit()
    return deleted


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as db:
        deleted = cleanup(db)
    logger.info("Borrados: %s", ", ".join(f"{k}={v}" for k, v in deleted.items()))


if __name__ == "__main__":
    main()
