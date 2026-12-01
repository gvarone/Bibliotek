"""Motor de SQLAlchemy, sesiones y clase base de los modelos."""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid7

from sqlalchemy import DateTime, FetchedValue, MetaData, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, mapped_column, sessionmaker

from app.core.config import get_settings

# Nombres predecibles para constraints e índices: Alembic los necesita para poder
# generar migraciones que los modifiquen o borren.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # Usa RETURNING para traer en la misma consulta los valores que calcula la base
    # (ids por defecto, created_at, updated_at del trigger) en vez de releerlos después.
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012


# ---- Tipos de columna reutilizables -------------------------------------------------

# UUID v7: ordenable por fecha de creación (mejor para los índices que el v4).
# Python lo genera antes del INSERT, así el objeto tiene id sin esperar a la base;
# el default del servidor cubre los INSERT hechos a mano en SQL.
UUIDPk = Annotated[
    UUID,
    mapped_column(primary_key=True, default=uuid7, server_default=text("uuidv7()")),
]

CreatedAt = Annotated[
    datetime,
    mapped_column(DateTime(timezone=True), server_default=text("now()")),
]

# updated_at lo mantiene el trigger set_updated_at() de la base (ver la migración inicial).
# FetchedValue le avisa a SQLAlchemy que la base lo cambia, para que lo relea tras un UPDATE.
UpdatedAt = Annotated[
    datetime,
    mapped_column(
        DateTime(timezone=True), server_default=text("now()"), server_onupdate=FetchedValue()
    ),
]


# ---- Sesiones --------------------------------------------------------------------------

engine = create_engine(str(get_settings().database_url), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Dependencia de FastAPI: una sesión por request, cerrada al terminar."""
    with SessionLocal() as session:
        yield session
