from fastapi.testclient import TestClient

from tests.fake_mailer import FakeMailer
from tests.fake_openlibrary import FakeOpenLibrary

PASSWORD = "una-contraseña-segura"


def register_unverified(
    client: TestClient, username: str = "guido", email: str = "guido@example.com"
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "username": username, "password": PASSWORD},
    )
    assert response.status_code == 202, response.text


def register(
    client: TestClient,
    mailer: FakeMailer,
    username: str = "guido",
    email: str = "guido@example.com",
) -> dict[str, object]:
    """Registra y confirma el email con el link recibido. Devuelve el usuario verificado."""
    register_unverified(client, username, email)
    response = client.post(
        "/api/v1/auth/verify-email", json={"token": mailer.last_token(email.strip().lower())}
    )
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def login(client: TestClient, identifier: str = "guido", password: str = PASSWORD) -> str:
    response = client.post(
        "/api/v1/auth/login", data={"username": identifier, "password": password}
    )
    assert response.status_code == 200, response.text
    token: str = response.json()["access_token"]
    return token


def use_refresh_cookie(client: TestClient, token: str) -> None:
    """Reemplaza la cookie de refresh del cliente (simula a otra persona usando ese token)."""
    client.cookies.clear()
    client.cookies.set("refresh_token", token)


def auth_headers(client: TestClient, mailer: FakeMailer, username: str = "guido") -> dict[str, str]:
    """Registra, verifica e inicia sesión. Devuelve el header Authorization."""
    register(client, mailer, username, f"{username}@example.com")
    return {"Authorization": f"Bearer {login(client, username)}"}


def import_book(
    client: TestClient, fake: FakeOpenLibrary, ol_key: str = "OL14860424W", title: str = "Rayuela"
) -> str:
    """Carga el libro en el Open Library falso, lo importa y devuelve su id en Bibliotek."""
    fake.add_book(ol_key, title, [("OL2631008A", "Julio Cortázar")], year=1963)
    response = client.get(f"/api/v1/books/ol/{ol_key}")
    assert response.status_code == 200, response.text
    book_id: str = response.json()["id"]
    return book_id
