# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Bibliotek es una API de diario de lecturas estilo Letterboxd (FastAPI + SQLAlchemy 2 + PostgreSQL 18, Python 3.14, gestionado con `uv`). Los comentarios, docstrings, nombres de tests y mensajes de error de la API están en **español** (rioplatense); los identificadores del código, en inglés. Mantené esa convención.

## Comandos

```bash
docker compose up -d                 # Postgres (crea `bibliotek` y `bibliotek_test` la primera vez) + Mailpit (bandeja en http://localhost:8025)
uv sync                              # instala dependencias
uv run pre-commit install            # hooks de git: ruff, mypy y chequeos de config al commitear; pytest al pushear
uv run alembic upgrade head          # aplica las migraciones a DATABASE_URL
uv run fastapi dev app/main.py       # servidor de desarrollo, docs en http://localhost:8000/docs

uv run pytest                                    # todos los tests
uv run pytest tests/test_auth.py::test_login_con_username_o_email   # un solo test
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests                            # modo strict + plugin de pydantic
uv run alembic revision --autogenerate -m "mensaje"
uv run python -m app.jobs.refresh_books --limit 200 --older-than-days 30   # refresca libros desde Open Library
uv run python -m app.jobs.cleanup                # borra intentos, tokens de email y refresh tokens vencidos
uv run pip-audit --skip-editable                 # dependencias con vulnerabilidades conocidas
```

El `.env` (copiado de `.env.example`) debe definir `POSTGRES_PASSWORD` (la lee docker-compose), `DATABASE_URL` y `TEST_DATABASE_URL` con esa contraseña (distintas entre sí) y `JWT_SECRET_KEY` (≥32 caracteres). Los valores SMTP por defecto apuntan a Mailpit. `OPENLIBRARY_CONTACT` es opcional (email/teléfono para el User-Agent; con él Open Library permite 3 req/s en vez de 1). El `.env` no se versiona: nunca escribas datos personales en `.env.example` ni en el código. `tests/test_env_example.py` exige que `.env.example` documente solo settings de `Settings` o variables de `docker-compose.yml`, y que incluya los obligatorios: si agregás o renombrás un setting, actualizá `.env.example`.

## Arquitectura

- **Paquetes por funcionalidad** en `app/` (`users`, `auth`, `books`, `shelf`, `diary`, `lists`, `social`), cada uno con `models.py` y, cuando se implementen, `schemas.py`, `service.py` y `router.py`. Por ahora `users`, `auth`, `books`, `shelf` y `diary` tienen routers; `lists` y `social` son solo modelos. Los routers se montan bajo `API_PREFIX` (`/api/v1`, definido en `app/core/config.py`) en `app/main.py`; usá `API_PREFIX`/`AUTH_PREFIX` en vez de escribir la ruta a mano.
- **Tareas programadas** en `app/jobs/`: módulos ejecutables con `python -m` (argparse + logging), pensados para dispararse desde un cron externo. Procesan de a un ítem con commit por ítem y, si uno falla, hacen `rollback`, lo registran y siguen.
- **Los servicios no conocen HTTP**: reciben una `Session`, lanzan excepciones de dominio (p. ej. `EmailTakenError`, `InvalidRefreshTokenError`) y el router las traduce a `HTTPException`. Los servicios hacen `db.commit()` ellos mismos.
- **Dependencias compartidas** en `app/auth/dependencies.py`: `DbSession` y `CurrentUser` (alias `Annotated`). Usalas en las firmas de las rutas.
- **Los modelos nuevos deben importarse en `app/models.py`** para registrarse en `Base.metadata`; el `env.py` de Alembic lee la metadata desde ahí.
- **`app/core/db.py`** define tipos de columna reutilizables (`UUIDPk` = UUID v7 generado en Python con default `uuidv7()` en el servidor, `CreatedAt`, `UpdatedAt`) y una convención de nombres para constraints e índices. `Base` usa `eager_defaults` (RETURNING).
- **`updated_at` lo mantiene un trigger de Postgres** (`set_updated_at()`), creado a mano en la migración inicial. El autogenerate de Alembic no detecta triggers: toda tabla nueva con `updated_at` necesita agregar su trigger a mano en la migración (y borrarlo en el `downgrade`).
- La integridad en la base es intencional: unicidad sin distinguir mayúsculas con índices sobre `lower(email)`/`lower(username)`, constraints `CHECK`, `ON DELETE CASCADE`. Las búsquedas por email/username usan `func.lower(...)`. Las calificaciones van de 1 a 10 (= ½ a 5 estrellas).
- **Registro sin enumeración de emails**: `POST /api/v1/auth/register` responde siempre `202` con el mismo mensaje. `auth.service.register` crea la cuenta sin verificar y devuelve el mail con el link; si el email ya existe, devuelve un aviso para el dueño (o reenvía el link si nunca verificó). El hash de la contraseña se calcula en todos los caminos (tiempo constante). Solo el username repetido da `409` (es público). No agregues respuestas que distingan si un email existe.
- **Recuperar contraseña**: `forgot-password` responde siempre `202` (misma regla de no enumeración) y manda un token `RESET_PASSWORD`, que vence en `PASSWORD_RESET_TTL_MINUTES` (60 por defecto, mucho menos que el de verificación). `reset-password` cambia el hash, revoca **todos** los refresh tokens del usuario, limpia su contador de logins fallidos y manda un aviso de "tu contraseña cambió"; no inicia sesión. Consumir cualquier token de email (`_consume_email_token`) también deja la cuenta verificada. Los access tokens ya emitidos siguen valiendo hasta que vencen (15 min).
- **Emails**: los servicios **no mandan mails**, devuelven `list[Email]` y el router los despacha con `BackgroundTasks` vía la dependencia `MailerDep` (`app/core/mail.py`; `SmtpMailer` creado en el `lifespan`). Los textos están en `app/auth/emails.py`. Los tokens de email van en `email_tokens` (hash SHA-256, `purpose`, un solo uso, vencimiento según el propósito en `_token_ttl`); emitir uno nuevo invalida los anteriores del mismo propósito. Los links apuntan a `FRONTEND_URL`.
- **Login**: un usuario sin `email_verified_at` no puede iniciar sesión (`403`), pero ese error solo aparece tras una contraseña correcta.
- **Límite de intentos** (`app/core/rate_limit.py`, límites en `app/auth/limits.py`): ventana deslizante guardada en la tabla `rate_limit_events`. `check` + `record` para contar solo fallos (login: por cuenta y por IP; un login correcto hace `reset` de la cuenta), `hit` para contar siempre (registro, reenvío). `RateLimitedError` → `429` con `Retry-After`. La IP sale de `request.client.host`: detrás de un proxy, uvicorn necesita `--proxy-headers`.
- **Configuración segura**: `ENVIRONMENT=production` valida al arrancar (cookie `Secure`, CORS y `FRONTEND_URL` https sin localhost, `SMTP_STARTTLS`, clave JWT distinta de la de ejemplo). Si agregás un setting sensible, sumalo a `_check_production` en `app/core/config.py` y a `tests/test_security.py`.
- **Headers de seguridad** en `app/core/middleware.py` (CSP estricta salvo en `/docs`, `/redoc` y `/openapi.json`, `no-store` en `/api/v1/auth/*`, HSTS solo en producción).
- **Auth**: access token JWT de corta duración en el header `Authorization`; refresh token opaco (guardado con hash SHA-256) en una cookie httpOnly, `SameSite=strict`, limitada a `/api/v1/auth`. Los refresh tokens rotan en cada uso y pertenecen a un `family_id`; si se reutiliza un token revocado, se revoca toda la familia. Las contraseñas usan Argon2id, con verificación contra un hash ficticio cuando el usuario no existe (tiempo constante).
- **Libros y Open Library** (`app/books/`): se modela la **obra** (work), no la edición; `books.external_id` y `authors.external_id` guardan la clave de Open Library sin prefijo (`OL14860424W`, `OL2631008A`). La búsqueda (`GET /api/v1/books/search`) consulta Open Library **sin escribir en la base**; un libro se importa recién al abrir su ficha (`GET /api/v1/books/ol/{ol_key}` → `service.get_or_import`). `sync_from_openlibrary` hace upsert de libro y autores con `INSERT ... ON CONFLICT` (seguro ante requests simultáneos), reemplaza `book_authors` respetando el orden y actualiza `synced_at`. Las portadas se guardan como `cover_id` y las URLs (small/medium/large) se arman al responder con `cover_urls()`.
- **Estantería y diario** (`app/shelf/`, `app/diary/`): públicos para leer (`GET /users/{username}/shelf` y `/diary`, sin login), solo el dueño escribe. La estantería guarda **una** entrada por usuario y libro (`PUT /users/me/shelf/{book_id}` reemplaza estado y nota, con upsert `ON CONFLICT`); el diario guarda **cada** lectura (`/diary`, con relecturas). Registrar o editar fecha de fin/nota de una lectura actualiza la estantería en la misma transacción vía `shelf.service.record_reading`: terminada → `READ` y su nota pasa a ser la vigente; en curso → `READING`, salvo que ya estuviera leído. Borrar una lectura no toca la estantería. Reglas de nota, validadas en la API y con `CHECK` en la base: la estantería solo califica `READ`/`ABANDONED` (`RATEABLE_STATUSES`) y una lectura solo con fecha de fin. Las rutas `/users/me/...` no chocan con `/users/{username}/...` porque `me` no es un username válido (mínimo 3 caracteres).
- **Listados**: paginación con `Page[T]`, `PageNumber`, `PageLimit` y `offset()` de `app/core/pagination.py`; los libros dentro de listados van como `BookSummary` (`books.service.to_summary`). Los servicios que reciben un `book_id` usan `books.service.require` (`BookNotFoundError` → 404).
- **Cliente de Open Library** (`app/books/openlibrary.py`): valida toda respuesta externa con modelos de Pydantic, sigue las redirecciones de obras fusionadas (`/type/redirect`), aplica un rate limiter por proceso y traduce fallas a `OpenLibraryError` (→ 503 en el router) y `WorkNotFoundError` (→ 404). Una sola instancia por proceso, creada en el `lifespan` de `app/main.py` y obtenida con la dependencia `OpenLibrary` (`app/books/dependencies.py`). Respetá las reglas de uso de Open Library: nada de descargas masivas y siempre con `User-Agent`.
- La configuración sale de `app/core/config.py` mediante `get_settings()` (cacheado); `app/core/db.py` crea el engine al importarse.

## Tests

- Los tests corren contra un Postgres real en `TEST_DATABASE_URL`. `tests/conftest.py` reemplaza `DATABASE_URL` por la base de prueba **antes** de importar `app.core.db`, así que los imports de la app tienen que quedar debajo de ese bloque.
- El fixture `engine` (de sesión) corre `downgrade base` y luego `upgrade head` de Alembic en cada corrida, así que los `downgrade` de las migraciones tienen que funcionar.
- Cada test corre dentro de una transacción que se deshace al final; los `commit()` de los servicios se convierten en SAVEPOINTs. Usá el fixture `client` (TestClient con `get_db` sobrescrito) y los helpers de `tests/helpers.py`: `register(client, mailer)` registra **y verifica** (lee el token del mail), `register_unverified(client)` deja la cuenta sin confirmar, `login`, `use_refresh_cookie`.
- Los emails no se mandan: `client` reemplaza el mailer por `FakeMailer` (`tests/fake_mailer.py`). Pedí el fixture `mailer` y usá `mailer.to(email)` / `mailer.last_token(email)`. Las `BackgroundTasks` corren al terminar cada request del `TestClient`.
- Los límites de intentos aplican en los tests (la IP del `TestClient` es siempre `testclient`). Cada test arranca con la tabla vacía porque se deshace la transacción.
- **Los tests nunca usan la red.** `client` también reemplaza el cliente de Open Library por `FakeOpenLibrary` (`tests/fake_openlibrary.py`, basado en `httpx.MockTransport` y sin rate limit). Cargá datos con `fake_openlibrary.add_book(...)` / `add_redirect(...)`, simulá caídas con `fake_openlibrary.fail_with = 503` y revisá `fake_openlibrary.requests` para comprobar cuántas llamadas se hicieron. Para probar servicios o jobs directamente, usá el fixture `openlibrary` (cliente ya conectado al falso).

## Lint y tipado

Ruff (largo de línea 100) activa bandit (`S`) y `DTZ`: usá siempre datetimes con zona horaria (`datetime.now(UTC)`). mypy corre en `--strict`: todas las funciones necesitan anotaciones completas, incluidos los tests.
