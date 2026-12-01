from typing import Annotated

from fastapi import Depends, Request

from app.books.openlibrary import OpenLibraryClient


def get_openlibrary_client(request: Request) -> OpenLibraryClient:
    """Cliente compartido por toda la app (se crea y cierra en el lifespan de app.main).

    Uno solo por proceso: reutiliza conexiones y respeta un único límite de requests/s.
    """
    client: OpenLibraryClient = request.app.state.openlibrary
    return client


OpenLibrary = Annotated[OpenLibraryClient, Depends(get_openlibrary_client)]
