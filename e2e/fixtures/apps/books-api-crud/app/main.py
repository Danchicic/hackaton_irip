from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db import Base, engine, get_session
from app.models import Book
from app.schemas import BookIn, BookList, BookOut, BookPatch

BOOK_NOT_FOUND = "Book not found"
DUPLICATE_ISBN = "Book with this ISBN already exists"
MAX_BOOK_ID = 2**31 - 1  # upper bound of the PostgreSQL integer primary key


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Books API", lifespan=lifespan)

SessionDep = Annotated[Session, Depends(get_session)]


@app.exception_handler(OperationalError)
async def database_unavailable(request: Request, exc: OperationalError) -> JSONResponse:
    # Never leak driver messages to the client.
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Database unavailable"},
    )


def get_book_or_404(session: Session, book_id: int) -> Book:
    # An id outside the column range cannot exist; checking it first avoids a database error.
    book = session.get(Book, book_id) if 0 < book_id <= MAX_BOOK_ID else None
    if book is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=BOOK_NOT_FOUND)
    return book


def commit_or_409(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError:
        # The only constraint a valid payload can violate is the unique ISBN.
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_ISBN)


@app.get("/health")
def health(session: SessionDep) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post("/books", response_model=BookOut, status_code=status.HTTP_201_CREATED)
def create_book(payload: BookIn, session: SessionDep) -> Book:
    book = Book(**payload.model_dump())
    session.add(book)
    commit_or_409(session)
    session.refresh(book)
    return book


@app.get("/books", response_model=BookList)
def list_books(
    session: SessionDep,
    author: str | None = None,
    available: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    filters = []
    if author is not None:
        filters.append(Book.author.icontains(author, autoescape=True))
    if available is not None:
        filters.append(Book.available == available)

    total = session.scalar(select(func.count()).select_from(Book).where(*filters))
    items = session.scalars(
        select(Book).where(*filters).order_by(Book.id).limit(limit).offset(offset)
    ).all()
    return {"items": items, "total": total}


@app.get("/books/{book_id}", response_model=BookOut)
def get_book(book_id: int, session: SessionDep) -> Book:
    return get_book_or_404(session, book_id)


@app.put("/books/{book_id}", response_model=BookOut)
def replace_book(book_id: int, payload: BookIn, session: SessionDep) -> Book:
    book = get_book_or_404(session, book_id)
    # PUT replaces every field: omitted optional fields fall back to their defaults.
    for field, value in payload.model_dump().items():
        setattr(book, field, value)
    commit_or_409(session)
    return book


@app.patch("/books/{book_id}", response_model=BookOut)
def update_book(book_id: int, payload: BookPatch, session: SessionDep) -> Book:
    book = get_book_or_404(session, book_id)
    # PATCH changes only the fields that were sent in the request body.
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(book, field, value)
    commit_or_409(session)
    return book


@app.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, session: SessionDep) -> None:
    book = get_book_or_404(session, book_id)
    session.delete(book)
    session.commit()
