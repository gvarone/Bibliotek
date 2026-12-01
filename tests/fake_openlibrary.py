"""Open Library falso para los tests: responde desde diccionarios en memoria."""

import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.books.openlibrary import OpenLibraryClient


@dataclass
class FakeOpenLibrary:
    works: dict[str, dict[str, Any]] = field(default_factory=dict)
    docs: dict[str, dict[str, Any]] = field(default_factory=dict)
    fail_with: int | None = None  # forzar un código de error en todas las respuestas
    requests: list[httpx.Request] = field(default_factory=list)

    def add_book(
        self,
        key: str,
        title: str,
        authors: list[tuple[str, str]],
        *,
        year: int | None = 2000,
        cover: int | None = 123,
        description: object = "Una sinopsis.",
        isbn: list[str] | None = None,
    ) -> None:
        self.works[key] = {
            "key": f"/works/{key}",
            "title": title,
            "description": description,
            "covers": [cover] if cover else [],
            "type": {"key": "/type/work"},
        }
        self.docs[key] = {
            "key": f"/works/{key}",
            "title": title,
            "author_key": [a[0] for a in authors],
            "author_name": [a[1] for a in authors],
            "first_publish_year": year,
            "cover_i": cover,
            "edition_count": 3,
            "isbn": isbn if isbn is not None else ["8489666156", "9788432221552"],
        }

    def add_redirect(self, old_key: str, new_key: str) -> None:
        self.works[old_key] = {
            "key": f"/works/{old_key}",
            "type": {"key": "/type/redirect"},
            "location": f"/works/{new_key}",
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_with is not None:
            return httpx.Response(self.fail_with)
        path = request.url.path
        if path == "/search.json":
            query = request.url.params["q"]
            if query.startswith("key:/works/"):
                doc = self.docs.get(query.removeprefix("key:/works/"))
                docs = [doc] if doc else []
            else:
                docs = [d for d in self.docs.values() if query.lower() in d["title"].lower()]
            return httpx.Response(200, json={"num_found": len(docs), "docs": docs})
        if path.startswith("/works/") and path.endswith(".json"):
            work = self.works.get(path.removeprefix("/works/").removesuffix(".json"))
            if work is None:
                return httpx.Response(404, json={"error": "notfound"})
            return httpx.Response(200, content=json.dumps(work))
        return httpx.Response(404)

    def client(self) -> OpenLibraryClient:
        return OpenLibraryClient(
            transport=httpx.MockTransport(self.handler), requests_per_second=10_000
        )
