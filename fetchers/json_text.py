"""Pages whose text is one JSON file that a script turns into a page.

There are no separate adverts: the runner reports new text. Options:
  api_url: the JSON file (`url` is the page for people)
"""
from __future__ import annotations

from typing import Any, Iterator

from fetchers import FetchContext
from watcher.httpclient import FetchError
from watcher.models import Posting, Source


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    data = ctx.http.get(source.options["api_url"]).json()
    ctx.page_lines = list(dict.fromkeys(_strings(data)))
    if not ctx.page_lines:
        raise FetchError("the JSON file contains no text")
    return []


def _strings(value: Any, key: str = "") -> Iterator[str]:
    if isinstance(value, dict):
        for name, child in value.items():
            yield from _strings(child, name)
    elif isinstance(value, list):
        for child in value:
            yield from _strings(child, key)
    elif isinstance(value, str) and value.strip():
        text = " ".join(value.split())
        # A bare date says nothing in an email without its name.
        yield f"{key}: {text}" if text[:1].isdigit() else text
