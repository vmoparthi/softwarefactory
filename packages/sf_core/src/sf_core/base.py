"""Shared building blocks for every model."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

NonEmpty = Annotated[str, Field(min_length=1)]


class Model(BaseModel):
    """Immutable, and rejects unknown fields so bad agent output fails early."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        json_schema_serialization_defaults_required=True,  # what we send always has every field
    )


def new_id() -> str:
    return str(uuid4())


def now() -> datetime:
    return datetime.now(UTC)
