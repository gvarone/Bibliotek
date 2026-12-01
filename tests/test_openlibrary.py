"""Tests del cliente y del parseo de respuestas de Open Library."""

import pytest
from pydantic import ValidationError

from app.books.openlibrary import (
    OpenLibraryClient,
    OpenLibraryError,
    SearchDoc,
    Work,
    WorkNotFoundError,
)
from tests.fake_openlibrary import FakeOpenLibrary


def test_descripcion_como_objeto() -> None:
    work = Work.model_validate(
        {
            "key": "/works/OL1W",
            "title": "Rayuela",
            "description": {"type": "/type/text", "value": "Novela."},
        }
    )
    assert work.key == "OL1W"
    assert work.description == "Novela."


def test_portada_ignora_el_menos_uno() -> None:
    work = Work.model_validate({"key": "/works/OL1W", "title": "X", "covers": [-1, 55]})
    assert work.cover_id == 55


def test_isbn13_elige_el_primero_de_13_digitos() -> None:
    doc = SearchDoc.model_validate(
        {"key": "/works/OL1W", "title": "X", "isbn": ["8489666156", "9788432221552"]}
    )
    assert doc.isbn13 == "9788432221552"


def test_sigue_redirecciones_de_obras_fusionadas(fake_openlibrary: FakeOpenLibrary) -> None:
    fake_openlibrary.add_book("OL2W", "Rayuela", [("OL1A", "Julio Cortázar")])
    fake_openlibrary.add_redirect("OL1W", "OL2W")

    with fake_openlibrary.client() as client:
        assert client.get_work("OL1W").key == "OL2W"


def test_obra_inexistente(openlibrary: OpenLibraryClient) -> None:
    with pytest.raises(WorkNotFoundError):
        openlibrary.get_work("OL404W")


@pytest.mark.parametrize("status", [429, 500, 503])
def test_errores_del_servidor(fake_openlibrary: FakeOpenLibrary, status: int) -> None:
    fake_openlibrary.fail_with = status
    with fake_openlibrary.client() as client, pytest.raises(OpenLibraryError):
        client.search("rayuela")


def test_manda_user_agent(fake_openlibrary: FakeOpenLibrary) -> None:
    with fake_openlibrary.client() as client:
        client.search("rayuela")
    assert fake_openlibrary.requests[0].headers["User-Agent"].startswith("Bibliotek/")


@pytest.mark.parametrize(
    "data",
    [
        {"key": "/works/../../etc", "title": "X"},
        {"key": "/works/OL1W", "title": "X", "author_key": ["OL1A", "javascript:alert(1)"]},
    ],
)
def test_rechaza_claves_con_formato_invalido(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SearchDoc.model_validate(data)


def test_respuesta_con_clave_invalida_es_error_de_open_library(
    fake_openlibrary: FakeOpenLibrary,
) -> None:
    fake_openlibrary.add_book("OL1W", "X", [("OL1A", "Autor")])
    fake_openlibrary.works["OL1W"]["key"] = "/works/<script>"

    with fake_openlibrary.client() as client, pytest.raises(OpenLibraryError):
        client.get_work("OL1W")
