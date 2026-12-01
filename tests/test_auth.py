import pytest
from fastapi.testclient import TestClient

from tests.helpers import PASSWORD, login, register, use_refresh_cookie


def test_register_devuelve_el_usuario_sin_contraseña(client: TestClient) -> None:
    body = register(client, email="Guido@Example.com ")

    assert body["username"] == "guido"
    assert body["email"] == "guido@example.com"  # normalizado
    assert body["role"] == "USER"
    assert "password" not in body
    assert "password_hash" not in body


@pytest.mark.parametrize(
    ("username", "email", "detail"),
    [
        ("otro", "GUIDO@example.com", "El email ya está registrado"),
        ("GUIDO", "otro@example.com", "El username ya está en uso"),
    ],
)
def test_register_rechaza_duplicados_sin_importar_mayusculas(
    client: TestClient, username: str, email: str, detail: str
) -> None:
    register(client)

    response = client.post(
        "/api/auth/register",
        json={"email": email, "username": username, "password": PASSWORD},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == detail


@pytest.mark.parametrize("username", ["ab", "con espacio", "acentuá", "x" * 31])
def test_register_valida_el_formato_del_username(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "username": username, "password": PASSWORD},
    )
    assert response.status_code == 422


@pytest.mark.parametrize("identifier", ["guido", "GUIDO", "guido@example.com"])
def test_login_con_username_o_email(client: TestClient, identifier: str) -> None:
    register(client)

    response = client.post("/api/auth/login", data={"username": identifier, "password": PASSWORD})

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    cookie = response.headers["set-cookie"]
    assert "refresh_token=" in cookie
    assert "HttpOnly" in cookie
    assert "Path=/api/auth" in cookie
    assert "SameSite=strict" in cookie


@pytest.mark.parametrize(
    ("identifier", "password"),
    [("guido", "contraseña-incorrecta"), ("no-existe", PASSWORD)],
)
def test_login_rechaza_credenciales_invalidas(
    client: TestClient, identifier: str, password: str
) -> None:
    register(client)

    response = client.post("/api/auth/login", data={"username": identifier, "password": password})

    assert response.status_code == 401
    assert response.json()["detail"] == "Usuario o contraseña incorrectos"


def test_me_requiere_token(client: TestClient) -> None:
    assert client.get("/api/users/me").status_code == 401
    headers = {"Authorization": "Bearer token-invalido"}
    assert client.get("/api/users/me", headers=headers).status_code == 401


def test_me_devuelve_el_usuario_logueado(client: TestClient) -> None:
    register(client)
    token = login(client)

    response = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["username"] == "guido"


def test_refresh_rota_el_token(client: TestClient) -> None:
    register(client)
    login(client)
    first_refresh = client.cookies["refresh_token"]

    response = client.post("/api/auth/refresh")

    assert response.status_code == 200
    assert response.json()["access_token"]
    assert client.cookies["refresh_token"] != first_refresh


def test_reusar_un_refresh_token_revoca_toda_la_sesion(client: TestClient) -> None:
    register(client)
    login(client)
    stolen = client.cookies["refresh_token"]
    client.post("/api/auth/refresh")  # el usuario legítimo rota el token
    current = client.cookies["refresh_token"]

    # Alguien usa el token viejo (robado): se rechaza...
    use_refresh_cookie(client, stolen)
    assert client.post("/api/auth/refresh").status_code == 401

    # ...y también queda invalidado el token vigente del usuario legítimo.
    use_refresh_cookie(client, current)
    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_sin_cookie(client: TestClient) -> None:
    assert client.post("/api/auth/refresh").status_code == 401


def test_logout_invalida_el_refresh_token(client: TestClient) -> None:
    register(client)
    login(client)
    refresh_token = client.cookies["refresh_token"]

    assert client.post("/api/auth/logout").status_code == 204

    use_refresh_cookie(client, refresh_token)
    assert client.post("/api/auth/refresh").status_code == 401
