"""Cliente HTTP de Open Library.

Todo lo que llega de la API externa se valida con modelos de Pydantic: si Open Library
cambia el formato, fallamos acá con un error claro en vez de guardar datos rotos.

Reglas de uso: https://openlibrary.org/developers/api
"""

import re
import threading
import time
from types import TracebackType
from typing import Annotated, Any, Self

import httpx
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, ValidationError

from app.core.config import get_settings

WORK_ID_PATTERN = r"^OL\d+W$"
AUTHOR_ID_PATTERN = r"^OL\d+A$"
SEARCH_FIELDS = "key,title,author_name,author_key,first_publish_year,cover_i,edition_count,isbn"


class OpenLibraryError(Exception):
    """Open Library no respondió o respondió algo inesperado."""


class WorkNotFoundError(Exception):
    pass


# ---- Formato de las respuestas de Open Library -----------------------------------------


def _strip_prefix(prefix: str) -> Any:
    """'/works/OL1W' -> 'OL1W' (guardamos solo el identificador)."""
    return BeforeValidator(lambda v: v.removeprefix(prefix) if isinstance(v, str) else v)


# Claves validadas: aunque vengan de Open Library, son datos externos que terminan en la
# base y en URLs, así que se exige el formato exacto (una clave rara se rechaza entera).
WorkKey = Annotated[str, _strip_prefix("/works/"), StringConstraints(pattern=WORK_ID_PATTERN)]
AuthorKey = Annotated[str, StringConstraints(pattern=AUTHOR_ID_PATTERN)]


def _text_value(value: object) -> object:
    """La descripción llega como texto o como {"type": "/type/text", "value": "..."}."""
    if isinstance(value, dict):
        return value.get("value")
    return value


class SearchDoc(BaseModel):
    key: WorkKey
    title: str
    author_name: list[str] = []
    author_key: list[AuthorKey] = []
    first_publish_year: int | None = None
    cover_i: int | None = None
    edition_count: int = 0
    isbn: list[str] = []

    @property
    def isbn13(self) -> str | None:
        return next((i for i in self.isbn if len(i) == 13 and i.isdigit()), None)


class SearchResponse(BaseModel):
    num_found: int
    docs: list[SearchDoc]


class Work(BaseModel):
    key: WorkKey
    title: str
    description: Annotated[str | None, BeforeValidator(_text_value)] = None
    covers: list[int] = Field(default_factory=list)

    @property
    def cover_id(self) -> int | None:
        # Open Library usa -1 para "sin portada".
        return next((c for c in self.covers if c > 0), None)


class _TypeRef(BaseModel):
    key: str = ""


class _Redirect(BaseModel):
    """Las obras fusionadas devuelven {"type": {"key": "/type/redirect"}, "location": ...}."""

    type: _TypeRef = _TypeRef()
    location: Annotated[str, _strip_prefix("/works/")] = ""


# ---- Cliente ---------------------------------------------------------------------------


class _RateLimiter:
    """Asegura un intervalo mínimo entre requests (por proceso)."""

    def __init__(self, requests_per_second: float) -> None:
        self._interval = 1 / requests_per_second
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._next_allowed - now
            if delay > 0:
                time.sleep(delay)
            self._next_allowed = max(now, self._next_allowed) + self._interval


class OpenLibraryClient:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        requests_per_second: float | None = None,
    ) -> None:
        settings = get_settings()
        contact = settings.openlibrary_contact.strip()
        user_agent = "Bibliotek/0.1 (+https://github.com/gvarone/Bibliotek"
        user_agent += f"; {contact})" if contact else ")"
        # Sin datos de contacto Open Library permite 1 req/s; con contacto, 3.
        self._limiter = _RateLimiter(requests_per_second or (3 if contact else 1))
        self._http = httpx.Client(
            base_url=settings.openlibrary_base_url,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=settings.openlibrary_timeout_seconds,
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _get(self, path: str, params: dict[str, str | int] | None = None) -> httpx.Response:
        self._limiter.wait()
        try:
            response = self._http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise OpenLibraryError(f"No se pudo conectar con Open Library: {exc}") from exc
        if response.status_code >= 500 or response.status_code == 429:
            raise OpenLibraryError(f"Open Library respondió {response.status_code}")
        return response

    def search(self, query: str, *, page: int = 1, limit: int = 20) -> SearchResponse:
        response = self._get(
            "/search.json",
            params={"q": query, "fields": SEARCH_FIELDS, "page": page, "limit": limit},
        )
        return self._parse(response, SearchResponse)

    def get_search_doc(self, work_id: str) -> SearchDoc | None:
        """Datos de búsqueda de una obra puntual: trae autores, año e ISBN en un request."""
        response = self._get(
            "/search.json",
            params={"q": f"key:/works/{work_id}", "fields": SEARCH_FIELDS, "limit": 1},
        )
        docs = self._parse(response, SearchResponse).docs
        return docs[0] if docs else None

    def get_work(self, work_id: str) -> Work:
        """Datos de una obra. Si fue fusionada con otra, sigue la redirección (una vez)."""
        for _ in range(2):
            if not re.fullmatch(WORK_ID_PATTERN, work_id):
                raise WorkNotFoundError
            response = self._get(f"/works/{work_id}.json")
            if response.status_code == 404:
                raise WorkNotFoundError
            redirect = self._parse(response, _Redirect)
            if redirect.type.key != "/type/redirect":
                return self._parse(response, Work)
            work_id = redirect.location
        raise OpenLibraryError(f"Demasiadas redirecciones para la obra {work_id}")

    @staticmethod
    def _parse[M: BaseModel](response: httpx.Response, model: type[M]) -> M:
        if response.status_code != 200:
            raise OpenLibraryError(f"Open Library respondió {response.status_code}")
        try:
            return model.model_validate_json(response.content)
        except ValidationError as exc:
            raise OpenLibraryError(f"Respuesta inesperada de Open Library: {exc}") from exc


def cover_urls(cover_id: int | None) -> dict[str, str] | None:
    if cover_id is None:
        return None
    base = f"{get_settings().openlibrary_covers_url}/b/id/{cover_id}"
    return {"small": f"{base}-S.jpg", "medium": f"{base}-M.jpg", "large": f"{base}-L.jpg"}
