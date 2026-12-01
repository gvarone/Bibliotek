"""Importa todos los modelos para que queden registrados en Base.metadata (lo usa Alembic)."""

from app.auth.models import RefreshToken
from app.books.models import Author, Book, BookAuthor
from app.core.db import Base
from app.diary.models import Like, ReadingLog
from app.lists.models import BookList, ListBook
from app.shelf.models import ShelfEntry, ShelfStatus
from app.social.models import Follow
from app.users.models import Role, User

__all__ = [
    "Author",
    "Base",
    "Book",
    "BookAuthor",
    "BookList",
    "Follow",
    "Like",
    "ListBook",
    "ReadingLog",
    "RefreshToken",
    "Role",
    "ShelfEntry",
    "ShelfStatus",
    "User",
]
