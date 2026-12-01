from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.fake_mailer import FakeMailer
from tests.helpers import register


def test_perfil_publico_no_expone_email(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)

    response = client.get("/api/v1/users/GUIDO")

    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "guido"
    assert "email" not in body


def test_perfil_inexistente(client: TestClient) -> None:
    assert client.get("/api/v1/users/nadie").status_code == 404


def test_trigger_actualiza_updated_at(client: TestClient, db: Session, mailer: FakeMailer) -> None:
    register(client, mailer)

    # Aunque se intente fijar otro valor, el trigger lo pisa con now().
    db.execute(text("UPDATE users SET updated_at = '2000-01-01' WHERE username = 'guido'"))
    updated_at = db.scalar(text("SELECT updated_at FROM users WHERE username = 'guido'"))

    assert updated_at is not None
    assert updated_at.year != 2000
