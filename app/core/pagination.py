"""Paginación por número de página, común a todos los listados."""

from typing import Annotated

from fastapi import Query
from pydantic import BaseModel

PageNumber = Annotated[int, Query(ge=1, le=1000)]
PageLimit = Annotated[int, Query(ge=1, le=100)]


class Page[T](BaseModel):
    total: int
    page: int
    limit: int
    items: list[T]


def offset(page: int, limit: int) -> int:
    return (page - 1) * limit
