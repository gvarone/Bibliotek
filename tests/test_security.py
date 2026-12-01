"""Configuración segura para producción y headers de seguridad."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import EXAMPLE_JWT_SECRET, Settings

SECRET = "x" * 40
DB = "postgresql+psycopg://u:p@localhost/db"


def _production(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "production",
        "database_url": DB,
        "jwt_secret_key": SECRET,
        "cookie_secure": True,
        "cors_origins": "https://bibliotek.example.com",
        "frontend_url": "https://bibliotek.example.com",
        "smtp_starttls": True,
    }
    values.update(overrides)
    # model_validate no lee variables de entorno ni .env: el test queda aislado.
    return Settings.model_validate(values)


def test_produccion_con_configuracion_segura() -> None:
    assert _production().is_production


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"jwt_secret_key": EXAMPLE_JWT_SECRET}, "JWT_SECRET_KEY"),
        ({"cors_origins": "http://bibliotek.example.com"}, "CORS_ORIGINS"),
        ({"cors_origins": "https://localhost:5173"}, "CORS_ORIGINS"),
        ({"frontend_url": "http://bibliotek.example.com"}, "FRONTEND_URL"),
        ({"smtp_starttls": False}, "SMTP_STARTTLS"),
    ],
)
def test_produccion_rechaza_configuracion_insegura(
    overrides: dict[str, object], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        _production(**overrides)


def test_desarrollo_permite_configuracion_local() -> None:
    settings = Settings.model_validate(
        {
            "environment": "development",
            "database_url": DB,
            "jwt_secret_key": SECRET,
            "cookie_secure": False,
            "cors_origins": "http://localhost:5173",
        }
    )
    assert not settings.is_production


def test_headers_de_seguridad_en_la_api(client: TestClient) -> None:
    headers = client.get("/api/v1/health").headers

    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert "Strict-Transport-Security" not in headers  # solo en producción


def test_docs_no_lleva_la_csp_estricta(client: TestClient) -> None:
    response = client.get("/docs")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers


def test_respuestas_de_auth_no_se_cachean(client: TestClient) -> None:
    response = client.post("/api/v1/auth/refresh")
    assert response.headers["Cache-Control"] == "no-store"
