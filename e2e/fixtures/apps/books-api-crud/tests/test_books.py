import uuid
from datetime import UTC, datetime, timedelta

import pytest

BOOK_NOT_FOUND = {"detail": "Book not found"}
DUPLICATE_ISBN = {"detail": "Book with this ISBN already exists"}
REQUIRED_FIELDS = ("title", "author", "year", "isbn")


def fetch_all(client, **params) -> list[dict]:
    """Walk through every page of GET /books, so the result does not depend on the database size."""
    items: list[dict] = []
    offset = 0
    while True:
        response = client.get("/books", params={**params, "limit": 100, "offset": offset})
        assert response.status_code == 200, response.text
        page = response.json()["items"]
        items.extend(page)
        if len(page) < 100:
            return items
        offset += 100


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_book(book_payload, create_book):
    payload = book_payload(0)
    del payload["available"]

    book = create_book(payload)

    assert isinstance(book["id"], int)
    for field, value in payload.items():
        assert book[field] == value
    assert book["available"] is True
    created_at = datetime.fromisoformat(book["created_at"])
    assert created_at.utcoffset() == timedelta(0)
    assert abs(datetime.now(UTC) - created_at) < timedelta(minutes=5)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", ""),
        ("title", "   "),
        ("year", 1449),
        ("year", datetime.now(UTC).year + 1),
        ("isbn", "978500000001"),
        ("isbn", "978500000001X"),
        ("pages", 0),
    ],
    ids=["empty-title", "blank-title", "year-too-old", "year-in-future",
         "isbn-12-digits", "isbn-with-letter", "zero-pages"],
)
def test_create_book_validation(client, book_payload, field, value):
    payload = book_payload(0)
    payload[field] = value

    response = client.post("/books", json=payload)

    assert response.status_code == 422


def test_create_book_duplicate_isbn(client, book_payload, create_book):
    existing = create_book(book_payload(0))
    duplicate = {**book_payload(1), "isbn": existing["isbn"]}

    response = client.post("/books", json=duplicate)

    assert response.status_code == 409
    assert response.json() == DUPLICATE_ISBN


def test_get_book(client, book_payload, create_book):
    book = create_book(book_payload(0))

    response = client.get(f"/books/{book['id']}")

    assert response.status_code == 200
    assert response.json() == book


def test_get_missing_book(client, missing_book_id):
    response = client.get(f"/books/{missing_book_id}")

    assert response.status_code == 404
    assert response.json() == BOOK_NOT_FOUND


def test_list_contains_created_books(client, catalog):
    response = client.get("/books")
    assert response.status_code == 200
    assert response.json()["total"] >= len(catalog)

    items = fetch_all(client)
    ids = [item["id"] for item in items]
    assert ids == sorted(ids)
    listed = {item["id"]: item for item in items}
    for book in catalog:
        assert listed[book["id"]] == book


def test_filter_by_author_ignores_case(client, catalog):
    surname = catalog[0]["author"].split()[-1]
    query = surname[1:5].upper()  # e.g. "Северова" -> "ЕВЕР"

    items = fetch_all(client, author=query)

    assert all(query.lower() in item["author"].lower() for item in items)
    found_ids = {item["id"] for item in items}
    for book in catalog:
        expected = query.lower() in book["author"].lower()
        assert (book["id"] in found_ids) == expected


@pytest.mark.parametrize("available", [True, False])
def test_filter_by_available(client, catalog, available):
    items = fetch_all(client, available=available)

    assert all(item["available"] is available for item in items)
    found_ids = {item["id"] for item in items}
    for book in catalog:
        assert (book["id"] in found_ids) == (book["available"] is available)


def test_pagination(client, book_payload, create_book):
    # A unique author marker isolates this test from any other books in the database.
    marker = uuid.uuid4().hex
    created = []
    for index in range(3):
        payload = book_payload(index)
        payload["author"] = f"{payload['author']} {marker}"
        created.append(create_book(payload))
    ids = [book["id"] for book in created]

    def page(limit: int, offset: int) -> dict:
        response = client.get("/books", params={"author": marker, "limit": limit, "offset": offset})
        assert response.status_code == 200, response.text
        return response.json()

    first = page(limit=2, offset=0)
    assert [item["id"] for item in first["items"]] == ids[:2]
    assert first["total"] == 3

    second = page(limit=2, offset=2)
    assert [item["id"] for item in second["items"]] == ids[2:]
    assert second["total"] == 3

    beyond = page(limit=2, offset=3)
    assert beyond["items"] == []
    assert beyond["total"] == 3


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}],
    ids=["limit-0", "limit-101", "negative-offset"],
)
def test_pagination_validation(client, params):
    response = client.get("/books", params=params)

    assert response.status_code == 422


def test_put_replaces_all_fields(client, book_payload, create_book):
    book = create_book(book_payload(0))
    replacement = book_payload(3)

    response = client.put(f"/books/{book['id']}", json=replacement)

    assert response.status_code == 200
    updated = response.json()
    assert updated == {**replacement, "id": book["id"], "created_at": book["created_at"]}
    assert client.get(f"/books/{book['id']}").json() == updated


@pytest.mark.parametrize("missing_field", REQUIRED_FIELDS)
def test_put_without_required_field(client, book_payload, create_book, missing_field):
    book = create_book(book_payload(0))
    replacement = book_payload(1)
    del replacement[missing_field]

    response = client.put(f"/books/{book['id']}", json=replacement)

    assert response.status_code == 422
    assert client.get(f"/books/{book['id']}").json() == book


def test_put_missing_book(client, book_payload, missing_book_id):
    response = client.put(f"/books/{missing_book_id}", json=book_payload(1))

    assert response.status_code == 404
    assert response.json() == BOOK_NOT_FOUND


def test_patch_changes_only_sent_fields(client, book_payload, create_book):
    book = create_book(book_payload(0))

    response = client.patch(f"/books/{book['id']}", json={"title": "Новое название", "available": False})

    assert response.status_code == 200
    expected = {**book, "title": "Новое название", "available": False}
    assert response.json() == expected
    assert client.get(f"/books/{book['id']}").json() == expected


def test_patch_with_isbn_of_another_book(client, book_payload, create_book):
    first = create_book(book_payload(0))
    second = create_book(book_payload(1))

    response = client.patch(f"/books/{second['id']}", json={"isbn": first["isbn"]})

    assert response.status_code == 409
    assert response.json() == DUPLICATE_ISBN
    assert client.get(f"/books/{second['id']}").json() == second


def test_delete_book(client, book_payload, create_book):
    book = create_book(book_payload(0))

    response = client.delete(f"/books/{book['id']}")
    assert response.status_code == 204
    assert response.content == b""

    response = client.get(f"/books/{book['id']}")
    assert response.status_code == 404
    assert response.json() == BOOK_NOT_FOUND

    response = client.delete(f"/books/{book['id']}")
    assert response.status_code == 404
    assert response.json() == BOOK_NOT_FOUND
