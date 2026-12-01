"""Fixtures de pytest.

Los tests usan una base Postgres real (TEST_DATABASE_URL), migrada con Alembic una vez por
sesión. Cada test corre dentro de una transacción que se deshace al final, así los tests no
se pisan entre sí y no hace falta limpiar tablas.
"""

import os
from collections.abc import Iterator

import pytest

from app.core.config import get_settings

# ---- Apuntar la app a la base de prueba ANTES de importar app.core.db (crea el engine) ----
_settings = get_settings()
if _settings.test_database_url is None:
    raise RuntimeError("Definí TEST_DATABASE_URL en .env para correr los tests")
if _settings.test_database_url == _settings.database_url:
    raise RuntimeError("TEST_DATABASE_URL no puede ser igual a DATABASE_URL (se borra en cada run)")
os.environ["DATABASE_URL"] = str(_settings.test_database_url)
os.environ["COOKIE_SECURE"] = "false"  # el TestClient habla HTTP, no HTTPS
get_settings.cache_clear()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.books.dependencies import get_openlibrary_client  # noqa: E402
from app.books.openlibrary import OpenLibraryClient  # noqa: E402
from app.core.db import engine as app_engine  # noqa: E402
from app.core.db import get_db  # noqa: E402
from app.core.mail import get_mailer  # noqa: E402
from app.main import app  # noqa: E402
from tests.fake_mailer import FakeMailer  # noqa: E402
from tests.fake_openlibrary import FakeOpenLibrary  # noqa: E402


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """Base de prueba recreada desde cero con las migraciones (prueba también el downgrade)."""
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", str(get_settings().database_url))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield app_engine
    app_engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    with engine.connect() as connection:
        transaction = connection.begin()
        # Los commit() del código se convierten en SAVEPOINTs dentro de la transacción del test.
        session = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
            autoflush=False,
        )
        yield session
        session.close()
        transaction.rollback()


@pytest.fixture
def fake_openlibrary() -> FakeOpenLibrary:
    return FakeOpenLibrary()


@pytest.fixture
def openlibrary(fake_openlibrary: FakeOpenLibrary) -> Iterator[OpenLibraryClient]:
    with fake_openlibrary.client() as ol_client:
        yield ol_client


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
def client(db: Session, openlibrary: OpenLibraryClient, mailer: FakeMailer) -> Iterator[TestClient]:
    """Cliente HTTP de la app con la base de prueba, Open Library falso y emails en memoria."""
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_openlibrary_client] = lambda: openlibrary
    app.dependency_overrides[get_mailer] = lambda: mailer
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
