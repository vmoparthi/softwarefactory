"""The shape of every model reply, and the error for a reply that stays invalid."""

from typing import Self

from pydantic import Field, model_validator
from sf_core.base import Model
from sf_core.gates import Choice, Finding


class InvalidOutput(Exception):
    """The model's reply was still invalid after one repair."""


class AgentReply[A](Model):
    """What a working agent sends back: an artifact, or a question for a person."""

    artifact: A | None = None
    choices: list[Choice] = []
    question: Choice | None = None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.artifact is None and self.question is None:
            raise ValueError("send an artifact or a question")
        return self


class ReviewReply(Model):
    """Both fields are required, so a missing score or list is never read as a pass."""

    score: float = Field(ge=0, le=1)
    findings: list[Finding]
