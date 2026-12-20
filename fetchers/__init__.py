"""Fetcher registry.

A fetcher is a module `fetchers/<type>.py` with one function:

    def fetch(source: Source, ctx: FetchContext) -> list[Posting]

Rules:
* Return every posting found, relevant or not. Filtering is the runner's job.
* Raise FetchError (or let any exception escape) when the source cannot be read
  or does not look as expected. Never return [] to hide a problem.
* Use only ctx.http for network access.
* Append to ctx.warnings if the source was only partly read; the weekly
  heartbeat shows it.
* Optionally set ctx.page_lines to the visible text lines of the page; the
  runner then detects and reports text changes between runs.
"""
from __future__ import annotations

import importlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from watcher.httpclient import FetchError, HttpClient
from watcher.models import Posting, Source


@dataclass
class FetchContext:
    http: HttpClient
    limits: dict[str, Any]
    page_lines: list[str] | None = None
    warnings: list[str] = field(default_factory=list)
    pdf_incomplete: bool = False  # set by pdf.read_pdf if it could not read every page
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("watcher.fetch"))


def get_fetcher(type_name: str) -> Callable[[Source, FetchContext], list[Posting]]:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", type_name):
        raise FetchError(f"invalid source type {type_name!r}")
    try:
        return importlib.import_module(f"fetchers.{type_name}").fetch
    except (ModuleNotFoundError, AttributeError) as exc:
        raise FetchError(f"no fetcher for source type {type_name!r}") from exc
