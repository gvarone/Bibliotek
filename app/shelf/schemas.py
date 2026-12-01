from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from app.books.schemas import BookSummary
from app.shelf.models import RATEABLE_STATUSES, ShelfStatus

# 1-10 = ½ a 5 estrellas.
Rating = Annotated[int, Field(ge=1, le=10, description="1 a 10 (½ a 5 estrellas)")]


class ShelfEntryWrite(BaseModel):
    """Estado completo del libro en la estantería (PUT: lo que no se manda queda vacío)."""

    status: ShelfStatus
    rating: Rating | None = None

    @model_validator(mode="after")
    def _rating_requires_read(self) -> Self:
        if self.rating is not None and self.status not in RATEABLE_STATUSES:
            raise ValueError("Solo se puede calificar un libro leído o abandonado")
        return self


class ShelfEntryRead(BaseModel):
    book: BookSummary
    status: ShelfStatus
    rating: int | None
    updated_at: datetime
