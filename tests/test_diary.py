from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.fake_mailer import FakeMailer
from tests.fake_openlibrary import FakeOpenLibrary
from tests.helpers import auth_headers, import_book

DIARY = "/api/v1/diary"
SHELF = "/api/v1/users/me/shelf"


@pytest.fixture
def headers(client: TestClient, mailer: FakeMailer) -> dict[str, str]:
    return auth_headers(client, mailer)


@pytest.fixture
def book_id(client: TestClient, fake_openlibrary: FakeOpenLibrary) -> str:
    return import_book(client, fake_openlibrary)


def _log(client: TestClient, headers: dict[str, str], **data: Any) -> dict[str, Any]:
    response = client.post(DIARY, json=data, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def _shelf(client: TestClient, headers: dict[str, str], book_id: str) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"{SHELF}/{book_id}", headers=headers).json()
    return body


# ---- Registrar lecturas --------------------------------------------------------------------


def test_registrar_una_lectura_terminada(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    log = _log(
        client,
        headers,
        book_id=book_id,
        started_on="2026-10-01",
        finished_on="2026-10-20",
        rating=9,
        review_text="  Una obra maestra.  ",
        contains_spoiler=False,
    )

    assert log["username"] == "guido"
    assert log["book"]["title"] == "Rayuela"
    assert log["rating"] == 9
    assert log["review_text"] == "Una obra maestra."
    assert log["is_reread"] is False

    # La estantería se actualiza sola: leído, con la nota de la lectura.
    shelf = _shelf(client, headers, book_id)
    assert (shelf["status"], shelf["rating"]) == ("READ", 9)


def test_lectura_en_curso_pone_el_libro_en_leyendo(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    _log(client, headers, book_id=book_id, started_on="2026-11-01")

    assert _shelf(client, headers, book_id)["status"] == "READING"


def test_relectura_en_curso_no_saca_el_libro_de_leidos(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    _log(client, headers, book_id=book_id, finished_on="2025-05-01", rating=8)

    relectura = _log(client, headers, book_id=book_id, started_on="2026-11-01")

    assert relectura["is_reread"] is True  # ya había una lectura terminada
    shelf = _shelf(client, headers, book_id)
    assert (shelf["status"], shelf["rating"]) == ("READ", 8)


def test_la_ultima_nota_pasa_a_ser_la_vigente(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    _log(client, headers, book_id=book_id, finished_on="2020-01-01", rating=6)
    _log(client, headers, book_id=book_id, finished_on="2026-01-01", rating=10)

    assert _shelf(client, headers, book_id)["rating"] == 10


def test_lectura_sin_nota_conserva_la_nota_vigente(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    client.put(f"{SHELF}/{book_id}", json={"status": "READ", "rating": 7}, headers=headers)

    _log(client, headers, book_id=book_id, finished_on="2026-01-01")

    assert _shelf(client, headers, book_id)["rating"] == 7


def test_relectura_se_puede_indicar_a_mano(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    """Para quien leyó el libro antes de usar Bibliotek."""
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01", is_reread=True)
    assert log["is_reread"] is True


@pytest.mark.parametrize(
    ("data", "detail"),
    [
        ({"rating": 8}, "Para calificar una lectura, indicá la fecha de fin"),
        (
            {"started_on": "2026-05-10", "finished_on": "2026-05-01"},
            "La fecha de fin no puede ser anterior a la de inicio",
        ),
        (
            {"finished_on": str(datetime.now(UTC).date() + timedelta(days=5))},
            "La fecha de fin no puede ser futura",
        ),
    ],
)
def test_rechaza_lecturas_incoherentes(
    client: TestClient,
    headers: dict[str, str],
    book_id: str,
    data: dict[str, Any],
    detail: str,
) -> None:
    response = client.post(DIARY, json={"book_id": book_id, **data}, headers=headers)

    assert response.status_code == 422
    assert response.json()["detail"] == detail


def test_libro_inexistente_da_404(client: TestClient, headers: dict[str, str]) -> None:
    response = client.post(DIARY, json={"book_id": str(uuid4())}, headers=headers)
    assert response.status_code == 404


def test_registrar_requiere_login(client: TestClient, book_id: str) -> None:
    assert client.post(DIARY, json={"book_id": book_id}).status_code == 401


# ---- Editar y borrar -----------------------------------------------------------------------


def test_editar_solo_cambia_lo_que_se_manda(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01", rating=6)

    response = client.patch(
        f"{DIARY}/{log['id']}", json={"review_text": "Mejor de lo que recordaba."}, headers=headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["review_text"] == "Mejor de lo que recordaba."
    assert (body["finished_on"], body["rating"]) == ("2026-01-01", 6)


def test_editar_la_nota_actualiza_la_estanteria(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01", rating=6)

    client.patch(f"{DIARY}/{log['id']}", json={"rating": 9}, headers=headers)

    assert _shelf(client, headers, book_id)["rating"] == 9


def test_terminar_una_lectura_en_curso(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    log = _log(client, headers, book_id=book_id, started_on="2026-11-01")

    response = client.patch(
        f"{DIARY}/{log['id']}", json={"finished_on": "2026-11-15", "rating": 8}, headers=headers
    )

    assert response.status_code == 200
    shelf = _shelf(client, headers, book_id)
    assert (shelf["status"], shelf["rating"]) == ("READ", 8)


def test_editar_valida_el_resultado_combinado(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01", rating=6)

    # Borrar la fecha de fin dejaría una nota en una lectura sin terminar.
    response = client.patch(f"{DIARY}/{log['id']}", json={"finished_on": None}, headers=headers)

    assert response.status_code == 422


def test_no_se_pueden_editar_ni_borrar_lecturas_ajenas(
    client: TestClient, mailer: FakeMailer, headers: dict[str, str], book_id: str
) -> None:
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01")
    otra = auth_headers(client, mailer, "otra")

    patch = client.patch(f"{DIARY}/{log['id']}", json={"rating": 1}, headers=otra)
    delete = client.delete(f"{DIARY}/{log['id']}", headers=otra)

    assert patch.status_code == delete.status_code == 403


def test_borrar_una_lectura_no_toca_la_estanteria(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01", rating=7)

    assert client.delete(f"{DIARY}/{log['id']}", headers=headers).status_code == 204
    assert client.get(f"{DIARY}/{log['id']}").status_code == 404
    assert _shelf(client, headers, book_id)["status"] == "READ"


# ---- Diario público ------------------------------------------------------------------------


def test_el_diario_es_publico_y_ordenado(
    client: TestClient, headers: dict[str, str], fake_openlibrary: FakeOpenLibrary
) -> None:
    rayuela = import_book(client, fake_openlibrary)
    bestiario = import_book(client, fake_openlibrary, "OL1W", "Bestiario")
    _log(client, headers, book_id=rayuela, finished_on="2025-03-01")
    _log(client, headers, book_id=bestiario, finished_on="2026-02-01")
    _log(client, headers, book_id=rayuela, started_on="2026-11-01")  # en curso

    diario = client.get("/api/v1/users/guido/diary").json()  # sin login

    assert diario["total"] == 3
    fechas = [(e["book"]["title"], e["finished_on"]) for e in diario["items"]]
    assert fechas == [("Rayuela", None), ("Bestiario", "2026-02-01"), ("Rayuela", "2025-03-01")]


def test_el_diario_se_filtra_por_año(
    client: TestClient, headers: dict[str, str], book_id: str
) -> None:
    _log(client, headers, book_id=book_id, finished_on="2025-03-01")
    _log(client, headers, book_id=book_id, finished_on="2026-02-01")

    diario = client.get("/api/v1/users/guido/diary", params={"year": 2025}).json()

    assert diario["total"] == 1
    assert diario["items"][0]["finished_on"] == "2025-03-01"


def test_una_lectura_es_publica(client: TestClient, headers: dict[str, str], book_id: str) -> None:
    log = _log(client, headers, book_id=book_id, finished_on="2026-01-01", review_text="Genial")

    response = client.get(f"{DIARY}/{log['id']}")

    assert response.status_code == 200
    assert response.json()["review_text"] == "Genial"
