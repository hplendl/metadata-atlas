"""Load YAML configuration for multiple Portal / Server environments."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from atlas.util import repo_root


class ConfigError(ValueError):
    pass


def load_config(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        for candidate in (Path("config.yaml"), Path("config.example.yaml"), repo_root() / "config.example.yaml"):
            if candidate.is_file():
                path = candidate
                break
        else:
            raise ConfigError("No config.yaml or config.example.yaml found.")
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data["_config_path"] = str(path.resolve())
    data["_config_dir"] = str(path.resolve().parent)
    return data


def environment(cfg: dict[str, Any], name: str) -> dict[str, Any]:
    envs = cfg.get("environments") or {}
    if name not in envs:
        known = ", ".join(sorted(envs)) or "(none)"
        raise ConfigError(f"Unknown environment {name!r}. Known: {known}")
    env = dict(envs[name])
    env["name"] = name
    env["defaults"] = cfg.get("defaults") or {}
    env["segments"] = cfg.get("segments") or {}
    env["_config_dir"] = Path(cfg.get("_config_dir") or ".")
    return env


def resolve_data_file(env: dict[str, Any], key: str, default_rel: str) -> Path:
    defaults = env.get("defaults") or {}
    rel = defaults.get(key) or default_rel
    path = Path(rel)
    if not path.is_absolute():
        path = Path(env.get("_config_dir") or repo_root()) / path
        if not path.is_file():
            alt = repo_root() / default_rel
            if alt.is_file():
                return alt
    return path
