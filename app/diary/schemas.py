from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.books.schemas import BookSummary
from app.shelf.schemas import Rating

ReviewText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
]


class ReadingLogCreate(BaseModel):
    book_id: UUID
    started_on: date | None = None
    # Sin fecha de fin = lectura en curso (todavía no se puede calificar).
    finished_on: date | None = None
    rating: Rating | None = None
    review_text: ReviewText | None = None
    contains_spoiler: bool = False
    # Si no se indica, es relectura cuando ya hay una lectura terminada del mismo libro.
    is_reread: bool | None = None


class ReadingLogUpdate(BaseModel):
    """Cambios parciales: solo se modifica lo que se manda (null borra el valor)."""

    started_on: date | None = None
    finished_on: date | None = None
    rating: Rating | None = None
    review_text: ReviewText | None = None
    contains_spoiler: bool | None = None
    is_reread: bool | None = None


class ReadingLogRead(BaseModel):
    id: UUID
    username: str
    book: BookSummary
    started_on: date | None
    finished_on: date | None
    is_reread: bool
    rating: int | None
    review_text: str | None
    contains_spoiler: bool
    created_at: datetime
    updated_at: datetime
