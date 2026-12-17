from datetime import UTC, datetime
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    model_validator,
)

MIN_YEAR = 1450
MAX_PAGES = 2**31 - 1  # fits the PostgreSQL integer column


def check_year(value: int) -> int:
    current_year = datetime.now(UTC).year
    if not MIN_YEAR <= value <= current_year:
        raise ValueError(f"year must be between {MIN_YEAR} and {current_year}")
    return value


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Author = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Year = Annotated[int, AfterValidator(check_year)]
Isbn = Annotated[str, StringConstraints(pattern=r"^[0-9]{13}$")]
Pages = Annotated[int, Field(gt=0, le=MAX_PAGES)]


class BookIn(BaseModel):
    """Full book representation, used by POST and PUT."""

    title: Title
    author: Author
    year: Year
    isbn: Isbn
    pages: Pages | None = None
    available: bool = True


class BookPatch(BaseModel):
    """Partial update: only the fields present in the request are changed."""

    title: Title | None = None
    author: Author | None = None
    year: Year | None = None
    isbn: Isbn | None = None
    pages: Pages | None = None
    available: bool | None = None

    @model_validator(mode="after")
    def reject_null_for_required_fields(self) -> Self:
        # Only `pages` may be cleared with null; other fields must keep a value.
        for name in ("title", "author", "year", "isbn", "available"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be null")
        return self


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str
    year: int
    isbn: str
    pages: int | None
    available: bool
    created_at: datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> datetime:
        return value.astimezone(UTC)


class BookList(BaseModel):
    items: list[BookOut]
    total: int
