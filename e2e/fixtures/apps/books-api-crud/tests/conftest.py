import itertools
import json
import os
import random
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
DATA_FILE = Path(__file__).parent / "data" / "books.json"


@pytest.fixture(scope="session")
def client() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        yield client


@pytest.fixture(scope="session")
def books_data() -> list[dict]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def unique_isbn() -> Callable[[str], str]:
    """Replace the last 7 digits of an ISBN with a per-run sequence number.

    The sequence starts at a random point, so repeated runs on the same
    database do not collide with each other or with existing books.
    """
    sequence = itertools.count(random.randrange(9_000_000))

    def make(isbn: str) -> str:
        return f"{isbn[:6]}{next(sequence):07d}"

    return make


@pytest.fixture
def book_payload(books_data, unique_isbn) -> Callable[[int], dict]:
    """Return a copy of a book from books.json with a unique ISBN."""

    def make(index: int = 0) -> dict:
        book = dict(books_data[index])
        book["isbn"] = unique_isbn(book["isbn"])
        return book

    return make


@pytest.fixture
def create_book(client) -> Iterator[Callable[[dict], dict]]:
    """Create books through the API and delete them after the test."""
    created_ids: list[int] = []

    def create(payload: dict) -> dict:
        response = client.post("/books", json=payload)
        assert response.status_code == 201, response.text
        book = response.json()
        created_ids.append(book["id"])
        return book

    yield create

    for book_id in created_ids:
        client.delete(f"/books/{book_id}")


@pytest.fixture
def catalog(books_data, book_payload, create_book) -> list[dict]:
    """All books from books.json, created for the current test."""
    return [create_book(book_payload(index)) for index in range(len(books_data))]


@pytest.fixture
def missing_book_id(client, book_payload) -> int:
    """Id of a book that existed and was deleted, so it surely does not exist now."""
    response = client.post("/books", json=book_payload(0))
    assert response.status_code == 201, response.text
    book_id = response.json()["id"]
    assert client.delete(f"/books/{book_id}").status_code == 204
    return book_id
