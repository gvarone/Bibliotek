from fastapi.testclient import TestClient

PASSWORD = "una-contraseña-segura"


def register(
    client: TestClient, username: str = "guido", email: str = "guido@example.com"
) -> dict[str, object]:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def login(client: TestClient, identifier: str = "guido", password: str = PASSWORD) -> str:
    response = client.post("/api/auth/login", data={"username": identifier, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["access_token"]
    return token


def use_refresh_cookie(client: TestClient, token: str) -> None:
    """Reemplaza la cookie de refresh del cliente (simula a otra persona usando ese token)."""
    client.cookies.clear()
    client.cookies.set("refresh_token", token)
