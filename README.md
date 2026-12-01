# 📚 Bibliotek

**Tu diario de lecturas.** Registrá los libros que leés, calificalos, escribí reseñas,
armá listas y seguí lo que leen tus amigos. Inspirado en Letterboxd, pero para libros.

> 🚧 **En desarrollo.** Hoy funcionan el registro con verificación de email, login, perfiles y
> la búsqueda e importación de libros; el resto está en el [roadmap](#️-roadmap).

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2-D71F00?logo=sqlalchemy&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18-4169E1?logo=postgresql&logoColor=white)
![mypy](https://img.shields.io/badge/mypy-strict-2A6DB2)
![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)

---

## ✨ Funcionalidades

| | Funcionalidad |
|---|---|
| ✅ | Registro con confirmación por email y login con username **o** email |
| ✅ | Sesiones con access token + refresh token rotativo |
| ✅ | Recuperar la contraseña por email (cierra todas las sesiones abiertas) |
| ✅ | Límite de intentos en login y registro |
| ✅ | Perfiles públicos de usuario |
| ✅ | Búsqueda de libros en Open Library, importación bajo demanda y portadas |
| 🔜 | Estantería: *quiero leer*, *leyendo*, *leído*, *abandonado* |
| 🔜 | Diario de lecturas con relecturas, calificación de ½ a 5 ★ y reseñas |
| 🔜 | Likes en reseñas, listas personalizadas, seguir usuarios y feed de actividad |

## 🔒 Seguridad

- **El registro no revela qué emails tienen cuenta.** `POST /register` responde siempre
  `202` con el mismo mensaje. Si el email es nuevo, se crea la cuenta sin activar y se manda
  un link de confirmación; si ya existía, se le avisa por mail al dueño real. El hash de la
  contraseña se calcula en todos los casos, para que el tiempo de respuesta tampoco lo delate.
- **Verificación de email con tokens de un solo uso**, guardados hasheados, con vencimiento
  de 24 h; pedir un link nuevo invalida el anterior. Los mails se envían en segundo plano.
- **Límite de intentos guardado en Postgres** (ventana deslizante): 5 logins fallidos por
  cuenta y 20 por IP cada 15 min, y límites al registro y al reenvío de emails. Funciona igual
  con varios procesos o servidores, sin sumar Redis. Responde `429` con `Retry-After`.
- **La app no arranca en producción con configuración insegura**: con `ENVIRONMENT=production`
  exige cookie `Secure`, CORS y frontend solo por `https`, SMTP con TLS y una clave JWT que no
  sea la de ejemplo.
- **Headers de seguridad** en todas las respuestas (`Content-Security-Policy`,
  `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, HSTS en producción) y
  `Cache-Control: no-store` en las respuestas de autenticación.
- **Datos externos validados:** las respuestas de Open Library pasan por modelos de Pydantic
  que exigen el formato exacto de cada clave antes de guardarlas.
- **Dependencias auditadas** con `pip-audit` y actualizadas por Dependabot.
- **Base de datos solo accesible desde la máquina local** en desarrollo (`127.0.0.1`), con
  credenciales fuera del repositorio.
- **Contraseñas con Argon2id** (`pwdlib`) y comparación en tiempo constante aunque el usuario
  no exista.

## 🧠 Decisiones técnicas

- **Refresh tokens con rotación y detección de robo.** Cada refresh token se usa una sola vez
  y se guarda hasheado (SHA-256). Si un token ya usado vuelve a aparecer, se asume que fue
  robado y se revoca toda la sesión. Viaja en una cookie `httpOnly` + `SameSite=strict`
  limitada a `/api/v1/auth`; el access token (JWT, 15 min) va en el header `Authorization`.
- **Libros desde Open Library, importados bajo demanda.** La búsqueda consulta Open Library
  sin escribir en la base; un libro se guarda (con sus autores) recién cuando alguien abre su
  ficha. Las respuestas externas se validan con Pydantic, se siguen las obras fusionadas y la
  importación usa `INSERT ... ON CONFLICT` para que dos requests simultáneos no choquen.
  El cliente respeta el límite de requests por segundo y se identifica con `User-Agent`.
- **Job de sincronización** (`app/jobs/refresh_books.py`): vuelve a traer los libros con
  datos más viejos, de a uno y respetando el límite de la API, pensado para correr por cron en
  horarios de poco tráfico.
- **Tests sin red:** Open Library se reemplaza por un servidor falso (`httpx.MockTransport`)
  y los emails se guardan en memoria, así los tests son rápidos y deterministas.
- **Integridad en la base, no solo en el código.** Unicidad sin distinguir mayúsculas con
  índices sobre `lower(email)` y `lower(username)`, `CHECK` para rangos y fechas, claves
  foráneas con `ON DELETE CASCADE`.
- **`updated_at` mantenido por un trigger** de Postgres: es correcto aunque alguien
  modifique la base por fuera de la aplicación.
- **UUID v7** como clave primaria: no se pueden adivinar como un autoincremental, pero se
  ordenan por fecha de creación y no fragmentan los índices como el UUID v4.
- **Diario fiel a Letterboxd.** La estantería guarda el estado y la nota *actual* de cada
  libro; el diario guarda cada lectura (incluidas relecturas) con la nota y la reseña de ese
  momento. Calificación de 1 a 10 = ½ a 5 estrellas.
- **Migraciones con Alembic** y una suite de tests que recrea la base desde cero en cada
  corrida, probando también el `downgrade`.
- **Tipado estricto** (`mypy --strict` + plugin de Pydantic) y Ruff con reglas de seguridad
  (bandit) y de fechas sin zona horaria.
- **Código organizado por funcionalidad** (`users/`, `auth/`, `books/`…), cada una con sus
  modelos, schemas, servicio y router. Los servicios no conocen HTTP: lanzan excepciones de
  dominio que el router traduce a códigos de estado.

## 🗄️ Modelo de datos

```mermaid
erDiagram
    users ||--o{ shelf_entries : "tiene en su estantería"
    users ||--o{ reading_logs : "registra"
    users ||--o{ lists : "crea"
    users ||--o{ likes : "da"
    users ||--o{ follows : "sigue"
    users ||--o{ refresh_tokens : "sesiones"
    users ||--o{ email_tokens : "links por email"
    books ||--o{ shelf_entries : ""
    books ||--o{ reading_logs : ""
    books ||--o{ book_authors : ""
    authors ||--o{ book_authors : ""
    books ||--o{ list_books : ""
    lists ||--o{ list_books : "contiene"
    reading_logs ||--o{ likes : "recibe"

    users {
        uuid id PK
        string email UK "único con lower()"
        string username UK "único con lower()"
        string password_hash
        string role "USER | ADMIN"
        timestamptz email_verified_at "NULL = sin confirmar"
    }
    books {
        uuid id PK
        string external_id UK "Open Library"
        string isbn13
        string title "índice de texto completo"
        int cover_id "portada de Open Library"
        smallint publication_year
        timestamptz synced_at "última sincronización"
    }
    authors {
        uuid id PK
        string external_id UK
        string name
    }
    shelf_entries {
        uuid id PK
        uuid user_id FK
        uuid book_id FK
        string status "WANT_TO_READ | READING | READ | ABANDONED"
        smallint rating "1-10, nota actual"
    }
    reading_logs {
        uuid id PK
        uuid user_id FK
        uuid book_id FK
        date started_on
        date finished_on
        bool is_reread
        smallint rating "1-10"
        text review_text
        bool contains_spoiler
    }
    lists {
        uuid id PK
        uuid user_id FK
        string name
        bool is_public
    }
```

## 🚀 Correr localmente

Requisitos: [Docker](https://docs.docker.com/engine/install/) y [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/gvarone/Bibliotek.git && cd Bibliotek

cp .env.example .env              # completá POSTGRES_PASSWORD, DATABASE_URL y JWT_SECRET_KEY
docker compose up -d              # Postgres 18 (base principal + tests) y Mailpit
uv sync                           # crea el entorno e instala dependencias
uv run pre-commit install         # activa los hooks de git (lint y tipos al commitear, tests al pushear)
uv run alembic upgrade head       # aplica las migraciones
uv run fastapi dev app/main.py    # http://localhost:8000/docs
```

En **`/docs`** está la documentación interactiva:

1. Registrate con `POST /api/v1/auth/register`.
2. Abrí **http://localhost:8025** (Mailpit, atrapa los mails de desarrollo), copiá el token
   del link y confirmalo con `POST /api/v1/auth/verify-email`.
3. Tocá **Authorize** e iniciá sesión para probar los endpoints protegidos.

### Comandos útiles

```bash
uv run pytest                                           # tests (usan TEST_DATABASE_URL)
uv run ruff check . && uv run ruff format --check .     # lint y formato
uv run mypy app tests                                   # chequeo de tipos
uv run alembic revision --autogenerate -m "mensaje"     # nueva migración
uv run python -m app.jobs.refresh_books --limit 200     # refrescar libros desde Open Library
uv run python -m app.jobs.cleanup                       # borrar tokens e intentos vencidos
uv run pip-audit --skip-editable                        # buscar dependencias vulnerables
uv run pre-commit run --all-files                       # correr los hooks de git a mano
uv run pre-commit autoupdate                            # actualizar los hooks externos
```

### Estructura

```
app/
├── core/        configuración, base, seguridad, emails, límite de intentos, headers
├── auth/        registro, verificación de email, login, refresh tokens
├── users/       registro y perfiles
├── books/       libros, autores y cliente de Open Library
├── shelf/       estantería
├── diary/       diario de lecturas, reseñas y likes
├── lists/       listas de libros
├── social/      seguimiento entre usuarios
├── jobs/        tareas programadas (refresco de libros, limpieza)
└── main.py
alembic/         migraciones
tests/
```

## 🗺️ Roadmap

- [x] Esquema de la base y migración inicial
- [x] Registro, login, refresh y logout
- [x] Verificación de email, límite de intentos y endurecimiento de seguridad
- [x] Recuperar contraseña ("olvidé mi contraseña")
- [x] Búsqueda e importación de libros desde Open Library
- [x] Job de sincronización de libros
- [ ] Estantería y diario de lecturas
- [ ] Reseñas y likes
- [ ] Listas
- [ ] Seguir usuarios y feed de actividad
- [ ] CI con GitHub Actions (tests, lint, `pip-audit` y cron de los jobs)
- [ ] Frontend
- [ ] Deploy con demo pública
