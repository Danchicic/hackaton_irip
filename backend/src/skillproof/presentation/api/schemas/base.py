from pydantic import BaseModel, ConfigDict


class Schema(BaseModel):
    """Response schema: built from application DTOs (dataclasses) by attribute access."""

    model_config = ConfigDict(from_attributes=True)


class RequestSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
