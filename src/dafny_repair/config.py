"""Model catalog and request settings fixed by the paper baseline."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]
MODEL_CATALOG_PATH = REPO_ROOT / "configs" / "paper_models.json"


class ModelConfigurationError(ValueError):
    """Raised when a model profile or its credentials are unavailable."""


@dataclass(frozen=True)
class ModelProfile:
    key: str
    label: str
    model_id: str
    base_url: str
    api_key_env: str | None = None
    fixed_api_key: str | None = None

    def resolve_api_key(self, env: Mapping[str, str] | None = None) -> str:
        if self.fixed_api_key:
            return self.fixed_api_key
        source = os.environ if env is None else env
        if not self.api_key_env:
            raise ModelConfigurationError(f"No API key configuration for model {self.key}")
        value = source.get(self.api_key_env)
        if not value:
            raise ModelConfigurationError(
                f"Environment variable {self.api_key_env} is required for model {self.key}"
            )
        return value


@dataclass(frozen=True)
class PaperRequestSettings:
    temperature: float
    max_tokens: int
    prompt_version: str


def _load_catalog() -> tuple[PaperRequestSettings, tuple[ModelProfile, ...]]:
    payload = json.loads(MODEL_CATALOG_PATH.read_text(encoding="utf-8"))
    settings = PaperRequestSettings(
        temperature=float(payload["temperature"]),
        max_tokens=int(payload["max_tokens"]),
        prompt_version=str(payload["prompt_version"]),
    )
    profiles = tuple(
        ModelProfile(
            key=str(item["key"]),
            label=str(item["label"]),
            model_id=str(item["model_id"]),
            base_url=str(item["base_url"]),
            api_key_env=item.get("api_key_env"),
            fixed_api_key=item.get("fixed_api_key"),
        )
        for item in payload["models"]
    )
    return settings, profiles


REQUEST_SETTINGS, PAPER_MODELS = _load_catalog()
_MODEL_BY_KEY = {profile.key: profile for profile in PAPER_MODELS}


def get_model_profile(key: str) -> ModelProfile:
    try:
        return _MODEL_BY_KEY[key]
    except KeyError as exc:
        supported = ", ".join(sorted(_MODEL_BY_KEY))
        raise ModelConfigurationError(
            f"Unknown paper model {key!r}; supported models: {supported}"
        ) from exc
