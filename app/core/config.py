"""Configuración de la aplicación, leída de variables de entorno o del archivo .env."""

from functools import lru_cache
from typing import Annotated, Literal, Self
from urllib.parse import urlparse

from pydantic import Field, PostgresDsn, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Prefijo de todas las rutas de la API. Si algún día hay cambios incompatibles, se publica
# una /api/v2 que convive con esta.
API_PREFIX = "/api/v1"
AUTH_PREFIX = f"{API_PREFIX}/auth"

# Valor de ejemplo de .env.example: nunca puede usarse en producción.
EXAMPLE_JWT_SECRET = "cambiar-por-una-clave-larga-y-aleatoria"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "production"] = "development"

    database_url: PostgresDsn
    test_database_url: PostgresDsn | None = None

    jwt_secret_key: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = Field(default=15, gt=0)
    refresh_token_ttl_days: int = Field(default=30, gt=0)

    cookie_secure: bool = True
    cors_origins: Annotated[list[str], NoDecode] = []

    # URL del frontend: los links de los emails apuntan ahí (p. ej. /verify-email?token=...).
    frontend_url: str = "http://localhost:5173"
    email_token_ttl_hours: int = Field(default=24, gt=0)
    # El link de "olvidé mi contraseña" da acceso a la cuenta: vence mucho antes.
    password_reset_ttl_minutes: int = Field(default=60, gt=0)

    # Envío de emails por SMTP. Los valores por defecto apuntan a Mailpit (docker-compose).
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "Bibliotek <no-reply@bibliotek.local>"

    openlibrary_base_url: str = "https://openlibrary.org"
    openlibrary_covers_url: str = "https://covers.openlibrary.org"
    # Email o teléfono de contacto para el User-Agent (Open Library da 3 req/s en vez de 1).
    openlibrary_contact: str = ""
    openlibrary_timeout_seconds: float = Field(default=10, gt=0)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _check_production(self) -> Self:
        """En producción, la app se niega a arrancar con una configuración insegura.

        Así un olvido al hacer el deploy (p. ej. dejar COOKIE_SECURE=false) se detecta al
        iniciar, en vez de quedar expuesto en silencio.
        """
        if not self.is_production:
            return self
        problems = []
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE debe ser true (la cookie de sesión solo por HTTPS)")
        if self.jwt_secret_key == EXAMPLE_JWT_SECRET:
            problems.append("JWT_SECRET_KEY sigue siendo el valor de ejemplo")
        if urlparse(self.frontend_url).scheme != "https":
            problems.append("FRONTEND_URL debe usar https (los links de los emails apuntan ahí)")
        if not self.smtp_starttls:
            problems.append("SMTP_STARTTLS debe ser true (los emails llevan tokens)")
        for origin in self.cors_origins:
            parsed = urlparse(origin)
            if parsed.scheme != "https" or parsed.hostname in {"localhost", "127.0.0.1"}:
                problems.append(f"CORS_ORIGINS solo admite orígenes https públicos: {origin!r}")
        if problems:
            # Pydantic lo convierte en ValidationError: la app no arranca y muestra el detalle.
            raise ValueError("Configuración insegura para producción:\n- " + "\n- ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # los valores obligatorios vienen del entorno / .env
