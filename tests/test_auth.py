from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.models import EmailToken
from tests.fake_mailer import FakeMailer
from tests.helpers import PASSWORD, login, register, register_unverified, use_refresh_cookie

# ---- Registro y verificación de email -------------------------------------------------------


def test_registro_manda_link_y_la_cuenta_queda_sin_verificar(
    client: TestClient, mailer: FakeMailer
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "Guido@Example.com ", "username": "guido", "password": PASSWORD},
    )

    assert response.status_code == 202
    [email] = mailer.to("guido@example.com")  # email normalizado
    assert "/verify-email?token=" in email.body
    login_response = client.post(
        "/api/v1/auth/login", data={"username": "guido", "password": PASSWORD}
    )
    assert login_response.status_code == 403


def test_verificar_email_activa_la_cuenta(client: TestClient, mailer: FakeMailer) -> None:
    body = register(client, mailer)

    assert body["is_verified"] is True
    assert body["email"] == "guido@example.com"
    assert "password_hash" not in body
    assert login(client)


def test_registro_con_email_existente_responde_igual_y_avisa_al_dueño(
    client: TestClient, mailer: FakeMailer
) -> None:
    register(client, mailer)
    nuevo = client.post(
        "/api/v1/auth/register",
        json={"email": "nuevo@example.com", "username": "nuevo", "password": PASSWORD},
    )

    repetido = client.post(
        "/api/v1/auth/register",
        json={"email": "GUIDO@example.com", "username": "otro", "password": PASSWORD},
    )

    # Misma respuesta que un registro nuevo: no se revela que el email existe.
    assert (repetido.status_code, repetido.json()) == (nuevo.status_code, nuevo.json())
    aviso = mailer.to("guido@example.com")[-1]
    assert aviso.subject == "Intento de registro en Bibliotek"
    assert "token" not in aviso.body


def test_registro_repetido_sin_verificar_reenvia_el_link(
    client: TestClient, mailer: FakeMailer
) -> None:
    register_unverified(client)
    register_unverified(client, username="otro")

    first, second = mailer.to("guido@example.com")
    assert "/verify-email?token=" in second.body
    assert first.body != second.body


def test_username_repetido_da_409(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)

    response = client.post(
        "/api/v1/auth/register",
        json={"email": "otro@example.com", "username": "GUIDO", "password": PASSWORD},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "El username ya está en uso"


@pytest.mark.parametrize("username", ["ab", "con espacio", "acentuá", "x" * 31])
def test_register_valida_el_formato_del_username(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "a@example.com", "username": username, "password": PASSWORD},
    )
    assert response.status_code == 422


def test_token_de_verificacion_es_de_un_solo_uso(client: TestClient, mailer: FakeMailer) -> None:
    register_unverified(client)
    token = mailer.last_token("guido@example.com")

    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400


def test_token_de_verificacion_vencido(client: TestClient, mailer: FakeMailer, db: Session) -> None:
    register_unverified(client)
    db.execute(update(EmailToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))

    token = mailer.last_token("guido@example.com")
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400


def test_un_link_nuevo_invalida_el_anterior(client: TestClient, mailer: FakeMailer) -> None:
    register_unverified(client)
    viejo = mailer.last_token("guido@example.com")
    client.post("/api/v1/auth/resend-verification", json={"email": "guido@example.com"})
    nuevo = mailer.last_token("guido@example.com")

    assert client.post("/api/v1/auth/verify-email", json={"token": viejo}).status_code == 400
    assert client.post("/api/v1/auth/verify-email", json={"token": nuevo}).status_code == 200


def test_reenvio_no_revela_si_el_email_existe(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)  # ya verificado: no se le manda nada
    existente = client.post("/api/v1/auth/resend-verification", json={"email": "guido@example.com"})
    inexistente = client.post(
        "/api/v1/auth/resend-verification", json={"email": "nadie@example.com"}
    )

    assert existente.status_code == inexistente.status_code == 202
    assert existente.json() == inexistente.json()
    assert len(mailer.to("guido@example.com")) == 1  # solo el link original


# ---- Login ---------------------------------------------------------------------------------


@pytest.mark.parametrize("identifier", ["guido", "GUIDO", "guido@example.com"])
def test_login_con_username_o_email(
    client: TestClient, mailer: FakeMailer, identifier: str
) -> None:
    register(client, mailer)

    response = client.post(
        "/api/v1/auth/login", data={"username": identifier, "password": PASSWORD}
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    cookie = response.headers["set-cookie"]
    assert "refresh_token=" in cookie
    assert "HttpOnly" in cookie
    assert "Path=/api/v1/auth" in cookie
    assert "SameSite=strict" in cookie


@pytest.mark.parametrize(
    ("identifier", "password"),
    [("guido", "contraseña-incorrecta"), ("no-existe", PASSWORD)],
)
def test_login_rechaza_credenciales_invalidas(
    client: TestClient, mailer: FakeMailer, identifier: str, password: str
) -> None:
    register(client, mailer)

    response = client.post(
        "/api/v1/auth/login", data={"username": identifier, "password": password}
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Usuario o contraseña incorrectos"


def test_cuenta_sin_verificar_con_contraseña_incorrecta_da_401(client: TestClient) -> None:
    """El 403 de 'confirmá tu email' solo aparece con la contraseña correcta."""
    register_unverified(client)
    response = client.post(
        "/api/v1/auth/login", data={"username": "guido", "password": "contraseña-incorrecta"}
    )
    assert response.status_code == 401


# ---- Límite de intentos --------------------------------------------------------------------


def test_bloquea_la_cuenta_tras_5_logins_fallidos(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    bad = {"username": "guido", "password": "incorrecta"}
    for _ in range(5):
        assert client.post("/api/v1/auth/login", data=bad).status_code == 401

    # Ni siquiera la contraseña correcta entra mientras dura el bloqueo.
    response = client.post("/api/v1/auth/login", data={"username": "GUIDO", "password": PASSWORD})

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_login_correcto_reinicia_el_contador(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    bad = {"username": "guido", "password": "incorrecta"}
    for _ in range(4):
        client.post("/api/v1/auth/login", data=bad)
    login(client)

    for _ in range(4):
        assert client.post("/api/v1/auth/login", data=bad).status_code == 401


def test_limita_registros_por_ip(client: TestClient) -> None:
    for i in range(10):
        register_unverified(client, username=f"user{i}", email=f"user{i}@example.com")

    response = client.post(
        "/api/v1/auth/register",
        json={"email": "x@example.com", "username": "user_x", "password": PASSWORD},
    )
    assert response.status_code == 429


def test_limita_reenvios_por_email(client: TestClient, mailer: FakeMailer) -> None:
    register_unverified(client)
    for _ in range(3):
        client.post("/api/v1/auth/resend-verification", json={"email": "guido@example.com"})

    response = client.post("/api/v1/auth/resend-verification", json={"email": "guido@example.com"})

    assert response.status_code == 429
    assert len(mailer.to("guido@example.com")) == 4  # registro + 3 reenvíos


# ---- Sesión --------------------------------------------------------------------------------


def test_me_requiere_token(client: TestClient) -> None:
    assert client.get("/api/v1/users/me").status_code == 401
    headers = {"Authorization": "Bearer token-invalido"}
    assert client.get("/api/v1/users/me", headers=headers).status_code == 401


def test_me_devuelve_el_usuario_logueado(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    token = login(client)

    response = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["username"] == "guido"


def test_refresh_rota_el_token(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    login(client)
    first_refresh = client.cookies["refresh_token"]

    response = client.post("/api/v1/auth/refresh")

    assert response.status_code == 200
    assert response.json()["access_token"]
    assert client.cookies["refresh_token"] != first_refresh


def test_reusar_un_refresh_token_revoca_toda_la_sesion(
    client: TestClient, mailer: FakeMailer
) -> None:
    register(client, mailer)
    login(client)
    stolen = client.cookies["refresh_token"]
    client.post("/api/v1/auth/refresh")  # el usuario legítimo rota el token
    current = client.cookies["refresh_token"]

    # Alguien usa el token viejo (robado): se rechaza...
    use_refresh_cookie(client, stolen)
    assert client.post("/api/v1/auth/refresh").status_code == 401

    # ...y también queda invalidado el token vigente del usuario legítimo.
    use_refresh_cookie(client, current)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_refresh_sin_cookie(client: TestClient) -> None:
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_invalida_el_refresh_token(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    login(client)
    refresh_token = client.cookies["refresh_token"]

    assert client.post("/api/v1/auth/logout").status_code == 204

    use_refresh_cookie(client, refresh_token)
    assert client.post("/api/v1/auth/refresh").status_code == 401


# ---- Recuperar contraseña ------------------------------------------------------------------

NEW_PASSWORD = "otra-contraseña-nueva"


def _forgot(client: TestClient, email: str = "guido@example.com") -> int:
    response = client.post("/api/v1/auth/forgot-password", json={"email": email})
    return response.status_code


def _reset(client: TestClient, token: str, password: str = NEW_PASSWORD) -> int:
    response = client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": password}
    )
    return response.status_code


def test_olvide_mi_contraseña_no_revela_si_el_email_existe(
    client: TestClient, mailer: FakeMailer
) -> None:
    register(client, mailer)
    existente = client.post("/api/v1/auth/forgot-password", json={"email": "GUIDO@example.com"})
    inexistente = client.post("/api/v1/auth/forgot-password", json={"email": "nadie@example.com"})

    assert existente.status_code == inexistente.status_code == 202
    assert existente.json() == inexistente.json()
    assert mailer.to("nadie@example.com") == []
    assert "reset-password?token=" in mailer.to("guido@example.com")[-1].body


def test_resetear_cambia_la_contraseña(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    _forgot(client)

    assert _reset(client, mailer.last_token("guido@example.com")) == 200

    login(client, password=NEW_PASSWORD)
    viejo = client.post("/api/v1/auth/login", data={"username": "guido", "password": PASSWORD})
    assert viejo.status_code == 401
    assert mailer.to("guido@example.com")[-1].subject == "Tu contraseña de Bibliotek cambió"


def test_resetear_cierra_todas_las_sesiones(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    login(client)
    sesion_abierta = client.cookies["refresh_token"]
    _forgot(client)

    _reset(client, mailer.last_token("guido@example.com"))

    use_refresh_cookie(client, sesion_abierta)
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_token_de_reset_es_de_un_solo_uso(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    _forgot(client)
    token = mailer.last_token("guido@example.com")

    assert _reset(client, token) == 200
    assert _reset(client, token, password="un-tercer-intento") == 400


def test_token_de_reset_vencido(client: TestClient, mailer: FakeMailer, db: Session) -> None:
    register(client, mailer)
    _forgot(client)
    db.execute(update(EmailToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))

    assert _reset(client, mailer.last_token("guido@example.com")) == 400


def test_token_de_reset_vence_antes_que_el_de_verificacion(
    client: TestClient, mailer: FakeMailer, db: Session
) -> None:
    register(client, mailer)
    _forgot(client)

    token = db.scalars(select(EmailToken).where(EmailToken.used_at.is_(None))).one()
    assert token.expires_at - token.created_at <= timedelta(hours=1, seconds=5)


def test_pedir_otro_reset_invalida_el_anterior(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    _forgot(client)
    viejo = mailer.last_token("guido@example.com")
    _forgot(client)
    nuevo = mailer.last_token("guido@example.com")

    assert _reset(client, viejo) == 400
    assert _reset(client, nuevo) == 200


def test_tokens_de_verificacion_y_de_reset_no_se_intercambian(
    client: TestClient, mailer: FakeMailer
) -> None:
    register_unverified(client)
    verificacion = mailer.last_token("guido@example.com")
    assert _reset(client, verificacion) == 400

    _forgot(client)
    reset = mailer.last_token("guido@example.com")
    response = client.post("/api/v1/auth/verify-email", json={"token": reset})
    assert response.status_code == 400


def test_resetear_verifica_la_cuenta(client: TestClient, mailer: FakeMailer) -> None:
    """El link llegó a su casilla: eso prueba que el email es suyo."""
    register_unverified(client)
    _forgot(client)

    _reset(client, mailer.last_token("guido@example.com"))

    login(client, password=NEW_PASSWORD)


def test_resetear_desbloquea_el_login(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    bad = {"username": "guido@example.com", "password": "incorrecta"}
    for _ in range(5):
        client.post("/api/v1/auth/login", data=bad)
    _forgot(client)

    _reset(client, mailer.last_token("guido@example.com"))

    login(client, identifier="guido@example.com", password=NEW_PASSWORD)


def test_limita_pedidos_de_reset_por_email(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    for _ in range(3):
        assert _forgot(client) == 202

    assert _forgot(client) == 429


def test_reset_valida_la_contraseña_nueva(client: TestClient, mailer: FakeMailer) -> None:
    register(client, mailer)
    _forgot(client)

    assert _reset(client, mailer.last_token("guido@example.com"), password="corta") == 422
