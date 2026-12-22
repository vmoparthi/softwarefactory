"""Reads the file that says which model does what."""

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, ValidationError, field_validator
from sf_core.base import Model
from sf_core.enums import ModelTier
from sf_core_sdk.interfaces import ModelProvider
from sf_core_sdk.limits import TokenLimit

from sf_providers_agentcore.bedrock import BedrockChoice, BedrockModel, create_client


class ModelSettings(Model):
    provider: Literal["bedrock"]
    region: str | None = Field(default=None, description="Leave out to use your AWS profile's")
    token_limit: int = Field(default=1_000_000, gt=0, description="For one run, in and out")
    models: dict[ModelTier, BedrockChoice]

    @field_validator("models", mode="before")
    @classmethod
    def _allow_plain_ids(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        items: Any = value.items()  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        return {tier: {"id": m} if isinstance(m, str) else m for tier, m in items}

    @field_validator("models")
    @classmethod
    def _every_tier(cls, value: dict[ModelTier, BedrockChoice]) -> dict[ModelTier, BedrockChoice]:
        if missing := [tier.value for tier in ModelTier if tier not in value]:
            raise ValueError(f"choose a model for: {', '.join(missing)}")
        return value

    def connect(self) -> ModelProvider:
        return TokenLimit(BedrockModel(self.models, create_client(self.region)), self.token_limit)


def load_settings(path: Path) -> ModelSettings:
    """ValueError, with a message for people, if the file can't be used."""
    try:
        return ModelSettings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except OSError as error:
        raise ValueError(f"Can't read {path}: {error.strerror}") from None
    except yaml.YAMLError as error:
        raise ValueError(f"{path} isn't valid YAML: {error}") from None
    except ValidationError as error:
        problems = [
            f"  {'.'.join(str(part) for part in e['loc']) or 'file'}: {e['msg']}"
            for e in error.errors(include_url=False)
        ]
        raise ValueError("\n".join([f"{path} has problems:", *problems])) from None
