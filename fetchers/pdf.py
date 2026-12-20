"""PDF reading. `read_pdf` is also called by the runner for every new PDF link."""
from __future__ import annotations

from fetchers import FetchContext
from watcher.models import Posting, Source


def read_pdf(url: str, ctx: FetchContext) -> str:
    raise NotImplementedError


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    raise NotImplementedError
