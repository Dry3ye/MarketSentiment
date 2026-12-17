"""Configuration loading (brief §5 / config/). All tunables live in YAML, never
in code. Environment variables override secrets/keys."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def load_yaml(name: str) -> dict[str, Any]:
    with open(CONFIG_DIR / name, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Config:
    drivers: dict = field(default_factory=dict)
    weights: dict = field(default_factory=dict)
    events: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    nasdaq: dict = field(default_factory=dict)

    @staticmethod
    def load() -> "Config":
        return Config(
            drivers=load_yaml("drivers.yaml"),
            weights=load_yaml("weights.yaml"),
            events=load_yaml("events.yaml"),
            sources=load_yaml("sources.yaml"),
            nasdaq=load_yaml("weights_nasdaq100.yaml"),
        )

    def source_env_key(self, source_id: str) -> str:
        return f"{source_id.upper()}_API_KEY"

    def key_for(self, source_id: str) -> str | None:
        # explicit param, then env
        src = next((s for s in self.sources.get("sources", []) if s["id"] == source_id), None)
        if src:
            k = src.get("params", {}).get("api_key")
            if k:
                return k
        return os.environ.get(self.source_env_key(source_id)) or os.environ.get("OPENROUTER_API_KEY") if source_id == "openrouter" else os.environ.get(self.source_env_key(source_id))
