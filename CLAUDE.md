# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Bibliotek es una API de diario de lecturas estilo Letterboxd (FastAPI + SQLAlchemy 2 + PostgreSQL 18, Python 3.14, gestionado con `uv`). Los comentarios, docstrings, nombres de tests y mensajes de error de la API están en **español** (rioplatense); los identificadores del código, en inglés. Mantené esa convención.

## Comandos

```bash
docker compose up -d                 # Postgres (crea las bases `bibliotek` y `bibliotek_test` la primera vez que se inicia el volumen)
uv sync                              # instala dependencias
uv run alembic upgrade head          # aplica las migraciones a DATABASE_URL
uv run fastapi dev app/main.py       # servidor de desarrollo, docs en http://localhost:8000/docs

uv run pytest                                    # todos los tests
uv run pytest tests/test_auth.py::test_login_con_username_o_email   # un solo test
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests                            # modo strict + plugin de pydantic
uv run alembic revision --autogenerate -m "mensaje"
uv run python -m app.jobs.refresh_books --limit 200 --older-than-days 30   # refresca libros desde Open Library
```

El `.env` (copiado de `.env.example`) debe definir `DATABASE_URL`, `TEST_DATABASE_URL` (distinta de `DATABASE_URL`) y `JWT_SECRET_KEY` (≥32 caracteres). `OPENLIBRARY_CONTACT` es opcional (email/teléfono para el User-Agent; con él Open Library permite 3 req/s en vez de 1). El `.env` no se versiona: nunca escribas datos personales en `.env.example` ni en el código.

## Arquitectura

- **Paquetes por funcionalidad** en `app/` (`users`, `auth`, `books`, `shelf`, `diary`, `lists`, `social`), cada uno con `models.py` y, cuando se implementen, `schemas.py`, `service.py` y `router.py`. Por ahora `users`, `auth` y `books` tienen routers; el resto son solo modelos. Los routers se montan bajo el prefijo `/api` en `app/main.py`.
- **Tareas programadas** en `app/jobs/`: módulos ejecutables con `python -m` (argparse + logging), pensados para dispararse desde un cron externo. Procesan de a un ítem con commit por ítem y, si uno falla, hacen `rollback`, lo registran y siguen.
- **Los servicios no conocen HTTP**: reciben una `Session`, lanzan excepciones de dominio (p. ej. `EmailTakenError`, `InvalidRefreshTokenError`) y el router las traduce a `HTTPException`. Los servicios hacen `db.commit()` ellos mismos.
- **Dependencias compartidas** en `app/auth/dependencies.py`: `DbSession` y `CurrentUser` (alias `Annotated`). Usalas en las firmas de las rutas.
- **Los modelos nuevos deben importarse en `app/models.py`** para registrarse en `Base.metadata`; el `env.py` de Alembic lee la metadata desde ahí.
- **`app/core/db.py`** define tipos de columna reutilizables (`UUIDPk` = UUID v7 generado en Python con default `uuidv7()` en el servidor, `CreatedAt`, `UpdatedAt`) y una convención de nombres para constraints e índices. `Base` usa `eager_defaults` (RETURNING).
- **`updated_at` lo mantiene un trigger de Postgres** (`set_updated_at()`), creado a mano en la migración inicial. El autogenerate de Alembic no detecta triggers: toda tabla nueva con `updated_at` necesita agregar su trigger a mano en la migración (y borrarlo en el `downgrade`).
- La integridad en la base es intencional: unicidad sin distinguir mayúsculas con índices sobre `lower(email)`/`lower(username)`, constraints `CHECK`, `ON DELETE CASCADE`. Las búsquedas por email/username usan `func.lower(...)`. Las calificaciones van de 1 a 10 (= ½ a 5 estrellas).
- **Auth**: access token JWT de corta duración en el header `Authorization`; refresh token opaco (guardado con hash SHA-256) en una cookie httpOnly, `SameSite=strict`, limitada a `/api/auth`. Los refresh tokens rotan en cada uso y pertenecen a un `family_id`; si se reutiliza un token revocado, se revoca toda la familia. Las contraseñas usan Argon2id, con verificación contra un hash ficticio cuando el usuario no existe (tiempo constante).
- **Libros y Open Library** (`app/books/`): se modela la **obra** (work), no la edición; `books.external_id` y `authors.external_id` guardan la clave de Open Library sin prefijo (`OL14860424W`, `OL2631008A`). La búsqueda (`GET /api/books/search`) consulta Open Library **sin escribir en la base**; un libro se importa recién al abrir su ficha (`GET /api/books/ol/{ol_key}` → `service.get_or_import`). `sync_from_openlibrary` hace upsert de libro y autores con `INSERT ... ON CONFLICT` (seguro ante requests simultáneos), reemplaza `book_authors` respetando el orden y actualiza `synced_at`. Las portadas se guardan como `cover_id` y las URLs (small/medium/large) se arman al responder con `cover_urls()`.
- **Cliente de Open Library** (`app/books/openlibrary.py`): valida toda respuesta externa con modelos de Pydantic, sigue las redirecciones de obras fusionadas (`/type/redirect`), aplica un rate limiter por proceso y traduce fallas a `OpenLibraryError` (→ 503 en el router) y `WorkNotFoundError` (→ 404). Una sola instancia por proceso, creada en el `lifespan` de `app/main.py` y obtenida con la dependencia `OpenLibrary` (`app/books/dependencies.py`). Respetá las reglas de uso de Open Library: nada de descargas masivas y siempre con `User-Agent`.
- La configuración sale de `app/core/config.py` mediante `get_settings()` (cacheado); `app/core/db.py` crea el engine al importarse.

## Tests

- Los tests corren contra un Postgres real en `TEST_DATABASE_URL`. `tests/conftest.py` reemplaza `DATABASE_URL` por la base de prueba **antes** de importar `app.core.db`, así que los imports de la app tienen que quedar debajo de ese bloque.
- El fixture `engine` (de sesión) corre `downgrade base` y luego `upgrade head` de Alembic en cada corrida, así que los `downgrade` de las migraciones tienen que funcionar.
- Cada test corre dentro de una transacción que se deshace al final; los `commit()` de los servicios se convierten en SAVEPOINTs. Usá el fixture `client` (TestClient con `get_db` sobrescrito) y los helpers de `tests/helpers.py` (`register`, `login`, `use_refresh_cookie`).
- **Los tests nunca usan la red.** `client` también reemplaza el cliente de Open Library por `FakeOpenLibrary` (`tests/fake_openlibrary.py`, basado en `httpx.MockTransport` y sin rate limit). Cargá datos con `fake_openlibrary.add_book(...)` / `add_redirect(...)`, simulá caídas con `fake_openlibrary.fail_with = 503` y revisá `fake_openlibrary.requests` para comprobar cuántas llamadas se hicieron. Para probar servicios o jobs directamente, usá el fixture `openlibrary` (cliente ya conectado al falso).

## Lint y tipado

Ruff (largo de línea 100) activa bandit (`S`) y `DTZ`: usá siempre datetimes con zona horaria (`datetime.now(UTC)`). mypy corre en `--strict`: todas las funciones necesitan anotaciones completas, incluidos los tests.
