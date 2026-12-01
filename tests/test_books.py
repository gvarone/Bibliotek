from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.books.models import Author, Book
from app.books.openlibrary import OpenLibraryClient
from app.jobs.refresh_books import refresh_books
from tests.fake_openlibrary import FakeOpenLibrary

RAYUELA = "OL14860424W"


def _add_rayuela(fake: FakeOpenLibrary) -> None:
    fake.add_book(
        RAYUELA,
        "Rayuela",
        [("OL2631008A", "Julio Cortázar")],
        year=1963,
        cover=1047466,
        description={"type": "/type/text", "value": "Novela de Cortázar."},
    )


def _count(db: Session, model: type[Book] | type[Author]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


# ---- Búsqueda ------------------------------------------------------------------------------


def test_busqueda_no_guarda_nada(
    client: TestClient, db: Session, fake_openlibrary: FakeOpenLibrary
) -> None:
    _add_rayuela(fake_openlibrary)

    response = client.get("/api/v1/books/search", params={"q": "rayuela"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["ol_key"] == RAYUELA
    assert item["authors"] == ["Julio Cortázar"]
    assert item["cover"]["medium"].endswith("/b/id/1047466-M.jpg")
    assert item["book_id"] is None
    assert _count(db, Book) == 0


def test_busqueda_marca_los_libros_ya_importados(
    client: TestClient, fake_openlibrary: FakeOpenLibrary
) -> None:
    _add_rayuela(fake_openlibrary)
    book_id = client.get(f"/api/v1/books/ol/{RAYUELA}").json()["id"]

    item = client.get("/api/v1/books/search", params={"q": "rayuela"}).json()["items"][0]

    assert item["book_id"] == book_id


def test_busqueda_con_open_library_caido(
    client: TestClient, fake_openlibrary: FakeOpenLibrary
) -> None:
    fake_openlibrary.fail_with = 503
    assert client.get("/api/v1/books/search", params={"q": "rayuela"}).status_code == 503


def test_busqueda_valida_parametros(client: TestClient) -> None:
    assert client.get("/api/v1/books/search", params={"q": "a"}).status_code == 422
    assert client.get("/api/v1/books/search", params={"q": "ab", "limit": 51}).status_code == 422


# ---- Importación ---------------------------------------------------------------------------


def test_importa_el_libro_con_sus_autores_en_orden(
    client: TestClient, fake_openlibrary: FakeOpenLibrary
) -> None:
    fake_openlibrary.add_book(
        "OL1W", "Buenos presagios", [("OL1A", "Terry Pratchett"), ("OL2A", "Neil Gaiman")]
    )

    response = client.get("/api/v1/books/ol/OL1W")

    assert response.status_code == 200
    book = response.json()
    assert book["title"] == "Buenos presagios"
    assert [a["name"] for a in book["authors"]] == ["Terry Pratchett", "Neil Gaiman"]
    assert book["isbn13"] == "9788432221552"
    assert book["description"] == "Una sinopsis."


def test_la_segunda_vez_no_consulta_open_library(
    client: TestClient, db: Session, fake_openlibrary: FakeOpenLibrary
) -> None:
    _add_rayuela(fake_openlibrary)
    first = client.get(f"/api/v1/books/ol/{RAYUELA}").json()
    requests_after_import = len(fake_openlibrary.requests)

    second = client.get(f"/api/v1/books/ol/{RAYUELA}").json()

    assert second["id"] == first["id"]
    assert len(fake_openlibrary.requests) == requests_after_import
    assert _count(db, Book) == 1


def test_autor_compartido_no_se_duplica(
    client: TestClient, db: Session, fake_openlibrary: FakeOpenLibrary
) -> None:
    _add_rayuela(fake_openlibrary)
    fake_openlibrary.add_book("OL2W", "Bestiario", [("OL2631008A", "Julio Cortázar")])

    client.get(f"/api/v1/books/ol/{RAYUELA}")
    client.get("/api/v1/books/ol/OL2W")

    assert _count(db, Author) == 1


def test_obra_fusionada_se_guarda_con_la_clave_vigente(
    client: TestClient, fake_openlibrary: FakeOpenLibrary
) -> None:
    _add_rayuela(fake_openlibrary)
    fake_openlibrary.add_redirect("OL1W", RAYUELA)

    assert client.get("/api/v1/books/ol/OL1W").json()["ol_key"] == RAYUELA


def test_importar_libro_inexistente(client: TestClient) -> None:
    assert client.get("/api/v1/books/ol/OL404W").status_code == 404


def test_clave_de_open_library_invalida(client: TestClient) -> None:
    assert client.get("/api/v1/books/ol/no-es-una-clave").status_code == 422


def test_ficha_por_id_local(client: TestClient, fake_openlibrary: FakeOpenLibrary) -> None:
    _add_rayuela(fake_openlibrary)
    book_id = client.get(f"/api/v1/books/ol/{RAYUELA}").json()["id"]

    response = client.get(f"/api/v1/books/{book_id}")

    assert response.status_code == 200
    assert response.json()["title"] == "Rayuela"


def test_ficha_por_id_inexistente(client: TestClient) -> None:
    response = client.get("/api/v1/books/00000000-0000-7000-8000-000000000000")
    assert response.status_code == 404


# ---- Job de refresco -----------------------------------------------------------------------


def test_job_refresca_solo_los_libros_viejos(
    client: TestClient,
    db: Session,
    fake_openlibrary: FakeOpenLibrary,
    openlibrary: OpenLibraryClient,
) -> None:
    _add_rayuela(fake_openlibrary)
    fake_openlibrary.add_book("OL2W", "Bestiario", [("OL2631008A", "Julio Cortázar")])
    client.get(f"/api/v1/books/ol/{RAYUELA}")
    client.get("/api/v1/books/ol/OL2W")
    # Rayuela quedó vieja; Bestiario está al día.
    db.execute(
        update(Book)
        .where(Book.external_id == RAYUELA)
        .values(synced_at=datetime.now(UTC) - timedelta(days=60))
    )
    fake_openlibrary.works[RAYUELA]["title"] = "Rayuela (edición revisada)"
    fake_openlibrary.works["OL2W"]["title"] = "Bestiario (no debería cambiar)"

    report = refresh_books(db, openlibrary, limit=10, older_than=timedelta(days=30))

    assert report.refreshed == 1
    titles = set(db.scalars(select(Book.title).execution_options(populate_existing=True)))
    assert titles == {"Rayuela (edición revisada)", "Bestiario"}


def test_job_cuenta_las_obras_que_ya_no_existen(
    client: TestClient,
    db: Session,
    fake_openlibrary: FakeOpenLibrary,
    openlibrary: OpenLibraryClient,
) -> None:
    _add_rayuela(fake_openlibrary)
    client.get(f"/api/v1/books/ol/{RAYUELA}")
    del fake_openlibrary.works[RAYUELA]

    report = refresh_books(db, openlibrary, limit=10, older_than=timedelta(0))

    assert report.not_found == 1
    assert _count(db, Book) == 1  # se conservan nuestros datos
