"""Loads and validates sources.yaml and config.yaml."""
from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Any

import yaml

from .models import Source


class ConfigError(Exception):
    pass


DEFAULT_LIMITS = {
    "timeout": 20,               # seconds without any data before a request is abandoned
    "request_deadline": 45,      # seconds for one whole request, however slowly it drips
    "source_deadline": 120,      # seconds for one whole source
    "run_deadline": 1200,        # seconds for the whole run
    "delay_between_sources": 2,
    "delay_between_requests": 1,
    "retry_delay": 3,
    "rate_limit_delay": 20,      # before the one retry after HTTP 429
    "max_page_bytes": 5_000_000,
    "max_pdf_bytes": 10_000_000,
    "max_pdf_pages": 15,
    "max_pdfs_per_source": 10,
    "failure_threshold": 3,
}


def _read_yaml(path: Path) -> Any:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a mapping")
    return data


def load_config(path: Path) -> dict[str, Any]:
    cfg = _read_yaml(path)
    include = cfg.get("include") or {}
    for group in ("tech", "programme"):
        if not isinstance(include.get(group), list) or not include[group]:
            raise ConfigError(f"{path}: include.{group} must be a non-empty list")
    cfg["limits"] = {**DEFAULT_LIMITS, **(cfg.get("limits") or {})}
    return cfg


def load_sources(path: Path) -> list[Source]:
    data = _read_yaml(path)
    known = {f.name for f in fields(Source)} - {"options"}
    sources: list[Source] = []
    ids: set[str] = set()
    for index, entry in enumerate(data.get("sources") or []):
        missing = [k for k in ("id", "name", "url", "type") if not entry.get(k)]
        if missing:
            raise ConfigError(f"{path}: source #{index + 1} lacks {', '.join(missing)}")
        if entry["id"] in ids:
            raise ConfigError(f"{path}: duplicate source id {entry['id']!r}")
        ids.add(entry["id"])
        sources.append(
            Source(
                **{k: v for k, v in entry.items() if k in known},
                options={k: v for k, v in entry.items() if k not in known},
            )
        )
    if not sources:
        raise ConfigError(f"{path}: no sources defined")
    return sources
