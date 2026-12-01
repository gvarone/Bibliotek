from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.shelf.models import ShelfEntry
from tests.fake_mailer import FakeMailer
from tests.fake_openlibrary import FakeOpenLibrary
from tests.helpers import auth_headers, import_book

SHELF = "/api/v1/users/me/shelf"


@pytest.fixture
def headers(client: TestClient, mailer: FakeMailer) -> dict[str, str]:
    return auth_headers(client, mailer)


@pytest.fixture
def book_id(client: TestClient, fake_openlibrary: FakeOpenLibrary) -> str:
    return import_book(client, fake_openlibrary)


def test_agregar_un_libro_a_la_estanteria(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    response = client.put(
        f"{SHELF}/{book_id}", json={"status": "READ", "rating": 9}, headers=headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "READ"
    assert body["rating"] == 9
    assert body["book"]["title"] == "Rayuela"
    assert body["book"]["authors"] == ["Julio Cortázar"]

    mine = client.get(f"{SHELF}/{book_id}", headers=headers)
    assert mine.status_code == 200
    assert mine.json()["status"] == "READ"


def test_put_reemplaza_el_estado_completo(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    client.put(f"{SHELF}/{book_id}", json={"status": "READ", "rating": 9}, headers=headers)

    body = client.put(f"{SHELF}/{book_id}", json={"status": "ABANDONED"}, headers=headers).json()

    assert body["status"] == "ABANDONED"
    assert body["rating"] is None  # lo que no se manda queda vacío


@pytest.mark.parametrize("status", ["WANT_TO_READ", "READING"])
def test_no_se_califica_lo_que_no_se_termino(
    client: TestClient, headers: dict[str, str], book_id: str, status: str
) -> None:
    response = client.put(
        f"{SHELF}/{book_id}", json={"status": status, "rating": 7}, headers=headers
    )
    assert response.status_code == 422


@pytest.mark.parametrize("rating", [0, 11])
def test_la_nota_va_de_1_a_10(
    client: TestClient, headers: dict[str, str], book_id: str, rating: int
) -> None:
    response = client.put(
        f"{SHELF}/{book_id}", json={"status": "READ", "rating": rating}, headers=headers
    )
    assert response.status_code == 422


def test_la_base_rechaza_nota_sin_terminar(
    client: TestClient, headers: dict[str, str], book_id: str, db: Session
) -> None:
    """El CHECK de la base es la red de seguridad si algún código se saltea la validación."""
    client.put(f"{SHELF}/{book_id}", json={"status": "READ", "rating": 8}, headers=headers)

    with pytest.raises(IntegrityError):
        db.execute(update(ShelfEntry).values(status="READING"))


def test_libro_inexistente_da_404(client: TestClient, headers: dict[str, str]) -> None:
    response = client.put(f"{SHELF}/{uuid4()}", json={"status": "READ"}, headers=headers)
    assert response.status_code == 404


def test_libro_que_no_esta_en_la_estanteria_da_404(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    assert client.get(f"{SHELF}/{book_id}", headers=headers).status_code == 404


def test_sacar_un_libro(client: TestClient, headers: dict[str, str], book_id: str) -> None:
    client.put(f"{SHELF}/{book_id}", json={"status": "READING"}, headers=headers)

    assert client.delete(f"{SHELF}/{book_id}", headers=headers).status_code == 204
    assert client.get(f"{SHELF}/{book_id}", headers=headers).status_code == 404


def test_modificar_la_estanteria_requiere_login(client: TestClient, book_id: str) -> None:
    assert client.put(f"{SHELF}/{book_id}", json={"status": "READ"}).status_code == 401


# ---- Estantería pública --------------------------------------------------------------------


def test_la_estanteria_es_publica_y_filtrable(
    client: TestClient, headers: dict[str, str], fake_openlibrary: FakeOpenLibrary
) -> None:
    rayuela = import_book(client, fake_openlibrary)
    bestiario = import_book(client, fake_openlibrary, "OL1W", "Bestiario")
    client.put(f"{SHELF}/{rayuela}", json={"status": "READ"}, headers=headers)
    client.put(f"{SHELF}/{bestiario}", json={"status": "WANT_TO_READ"}, headers=headers)

    todo = client.get("/api/v1/users/guido/shelf").json()  # sin login
    leidos = client.get("/api/v1/users/GUIDO/shelf", params={"status": "READ"}).json()

    assert todo["total"] == 2
    assert [e["book"]["title"] for e in todo["items"]] == ["Bestiario", "Rayuela"]
    assert leidos["total"] == 1
    assert leidos["items"][0]["book"]["title"] == "Rayuela"


def test_la_estanteria_se_pagina(
    client: TestClient, headers: dict[str, str], fake_openlibrary: FakeOpenLibrary
) -> None:
    for i in range(3):
        book = import_book(client, fake_openlibrary, f"OL{i + 1}W", f"Libro {i}")
        client.put(f"{SHELF}/{book}", json={"status": "WANT_TO_READ"}, headers=headers)

    page = client.get("/api/v1/users/guido/shelf", params={"page": 2, "limit": 2}).json()

    assert page["total"] == 3
    assert len(page["items"]) == 1


def test_estanteria_de_usuario_inexistente(client: TestClient) -> None:
    assert client.get("/api/v1/users/nadie/shelf").status_code == 404
