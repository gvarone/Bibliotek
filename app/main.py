from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth.router import router as auth_router
from app.books.openlibrary import OpenLibraryClient
from app.books.router import router as books_router
from app.core.config import API_PREFIX, get_settings
from app.core.mail import SmtpMailer
from app.core.middleware import security_headers
from app.diary.router import router as diary_router
from app.shelf.router import router as shelf_router
from app.users.router import router as users_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Recursos compartidos que viven mientras corre la app."""
    app.state.mailer = SmtpMailer()
    with OpenLibraryClient() as openlibrary:
        app.state.openlibrary = openlibrary
        yield


app = FastAPI(
    lifespan=lifespan,
    title="Bibliotek API",
    description="Registrá, calificá y reseñá los libros que leés.",
    version="0.1.0",
)

app.middleware("http")(security_headers)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,  # necesario para que el navegador mande la cookie de refresh
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix=API_PREFIX)
api.include_router(auth_router)
api.include_router(users_router)
api.include_router(books_router)
api.include_router(shelf_router)
api.include_router(diary_router)


@api.get("/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(api)
