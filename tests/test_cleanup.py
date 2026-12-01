from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth.models import EmailToken, RateLimitEvent, RefreshToken
from app.jobs.cleanup import cleanup
from tests.fake_mailer import FakeMailer
from tests.helpers import login, register


def _count(db: Session, model: type[EmailToken | RateLimitEvent | RefreshToken]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_limpieza_borra_solo_lo_vencido(
    client: TestClient, mailer: FakeMailer, db: Session
) -> None:
    register(client, mailer)
    login(client)
    client.post("/api/v1/auth/login", data={"username": "nadie", "password": "x"})
    long_ago = datetime.now(UTC) - timedelta(days=60)
    db.execute(update(RateLimitEvent).values(created_at=long_ago))
    db.execute(update(EmailToken).values(expires_at=long_ago))
    vigentes = _count(db, RefreshToken)

    deleted = cleanup(db)

    assert deleted["rate_limit_events"] == 3  # registro por IP + login fallido (cuenta e IP)
    assert deleted["email_tokens"] == 1
    assert deleted["refresh_tokens"] == 0
    assert _count(db, RefreshToken) == vigentes
