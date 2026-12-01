"""Libros: búsqueda en Open Library, importación bajo demanda y sincronización."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.books.models import Author, Book, BookAuthor
from app.books.openlibrary import OpenLibraryClient, WorkNotFoundError, cover_urls
from app.books.schemas import (
    AuthorRead,
    BookRead,
    BookSearchItem,
    BookSearchPage,
    BookSummary,
    CoverUrls,
)


class BookNotFoundError(Exception):
    pass


def get_by_id(db: Session, book_id: UUID) -> Book | None:
    return db.get(Book, book_id)


def require(db: Session, book_id: UUID) -> Book:
    """Devuelve el libro o lanza BookNotFoundError (para servicios que reciben un book_id)."""
    book = db.get(Book, book_id)
    if book is None:
        raise BookNotFoundError
    return book


def get_by_ol_key(db: Session, ol_key: str) -> Book | None:
    return db.scalar(select(Book).where(Book.external_id == ol_key))


def search(
    db: Session, client: OpenLibraryClient, query: str, *, page: int, limit: int
) -> BookSearchPage:
    """Busca en Open Library sin guardar nada; marca los libros que ya tenemos."""
    result = client.search(query, page=page, limit=limit)
    keys = [doc.key for doc in result.docs]
    rows = db.execute(select(Book.external_id, Book.id).where(Book.external_id.in_(keys)))
    known = {external_id: book_id for external_id, book_id in rows}
    items = [
        BookSearchItem(
            ol_key=doc.key,
            title=doc.title,
            authors=doc.author_name,
            first_publish_year=doc.first_publish_year,
            edition_count=doc.edition_count,
            cover=_covers(doc.cover_i),
            book_id=known.get(doc.key),
        )
        for doc in result.docs
    ]
    return BookSearchPage(total=result.num_found, page=page, limit=limit, items=items)


def get_or_import(db: Session, client: OpenLibraryClient, ol_key: str) -> Book:
    """Devuelve el libro local; si no existe, lo trae de Open Library y lo guarda."""
    book = get_by_ol_key(db, ol_key)
    if book is not None:
        return book
    return sync_from_openlibrary(db, client, ol_key)


def sync_from_openlibrary(db: Session, client: OpenLibraryClient, ol_key: str) -> Book:
    """Trae una obra de Open Library e inserta o actualiza el libro y sus autores.

    Usa INSERT ... ON CONFLICT, así dos requests que importan el mismo libro a la vez no
    chocan con la restricción de unicidad: el segundo simplemente actualiza.
    """
    work = client.get_work(ol_key)  # sigue redirecciones: work.key es la clave vigente
    doc = client.get_search_doc(work.key)
    if doc is None:
        raise WorkNotFoundError

    now = datetime.now(UTC)
    values = {
        "external_id": work.key,
        "title": work.title,
        "description": work.description,
        "cover_id": doc.cover_i or work.cover_id,
        "publication_year": doc.first_publish_year,
        "isbn13": doc.isbn13,
        "synced_at": now,
    }
    book_id = db.scalars(
        insert(Book)
        .values(**values)
        .on_conflict_do_update(index_elements=[Book.external_id], set_=values)
        .returning(Book.id)
    ).one()

    author_ids = [
        _upsert_author(db, key, name)
        for key, name in dict(zip(doc.author_key, doc.author_name, strict=False)).items()
    ]
    db.execute(delete(BookAuthor).where(BookAuthor.book_id == book_id))
    for position, author_id in enumerate(author_ids):
        db.add(BookAuthor(book_id=book_id, author_id=author_id, position=position))
    db.commit()

    # populate_existing: si el libro ya estaba en la sesión, recarga los datos nuevos.
    return db.get_one(Book, book_id, populate_existing=True)


def _upsert_author(db: Session, ol_key: str, name: str) -> UUID:
    return db.scalars(
        insert(Author)
        .values(external_id=ol_key, name=name)
        .on_conflict_do_update(index_elements=[Author.external_id], set_={"name": name})
        .returning(Author.id)
    ).one()


def _covers(cover_id: int | None) -> CoverUrls | None:
    urls = cover_urls(cover_id)
    return CoverUrls(**urls) if urls else None


def to_summary(book: Book) -> BookSummary:
    return BookSummary(
        id=book.id,
        ol_key=book.external_id,
        title=book.title,
        authors=[author.name for author in book.authors],
        publication_year=book.publication_year,
        cover=_covers(book.cover_id),
    )


def to_read(book: Book) -> BookRead:
    return BookRead(
        id=book.id,
        ol_key=book.external_id,
        title=book.title,
        authors=[AuthorRead(id=a.id, name=a.name, ol_key=a.external_id) for a in book.authors],
        description=book.description,
        publication_year=book.publication_year,
        isbn13=book.isbn13,
        cover=_covers(book.cover_id),
    )
