"""Any JSON endpoint that returns a list of adverts.

Options in sources.yaml (keys may be dotted, e.g. location.city):
  api_url:       the endpoint (default: `url`, which is the page for people)
  list_path:     where the list is, e.g. items (default: the response itself)
  title_key:     key of the title (required)
  title_prefix:  text put before every title
  link_template: e.g. "https://example.com/job/{id}", filled from the item (required)
  snippet_keys:  keys whose values form the snippet
  closing_key:   key of the closing date
  next_key:      key of the next page's URL; followed on the same host only

Only the configured keys reach a Posting: these APIs also return people's
names, phone numbers and email addresses.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from bs4 import BeautifulSoup

from fetchers import FetchContext
from watcher.httpclient import FetchError
from watcher.details import any_date
from watcher.models import Posting, Source

MAX_PAGES = 5


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    opts = source.options
    url = opts.get("api_url") or source.url
    visited: set[str] = set()
    postings: list[Posting] = []
    items_seen = 0
    while url and url not in visited:
        if len(visited) == MAX_PAGES:
            ctx.log.warning("%s: more than %d pages, the rest is not read", source.id, MAX_PAGES)
            break
        visited.add(url)
        data = ctx.http.get(url).json()
        items = _lookup(data, opts.get("list_path"))
        if not isinstance(items, list):
            raise FetchError(f"no list at {opts.get('list_path') or 'the top level'!r} in the JSON from {url}")
        items_seen += len(items)
        postings += [p for item in items if (p := _posting(item, source))]
        url = _next_url(url, data, source, ctx)
    if items_seen and not postings:
        raise FetchError(f"none of the {items_seen} items has the configured title and link keys")
    return postings


def _next_url(url: str, data: Any, source: Source, ctx: FetchContext) -> str:
    key = source.options.get("next_key")
    target = _lookup(data, key) if key else None
    if not target:
        return ""
    try:
        target = urljoin(url, str(target))
        same_host = urlsplit(target).netloc.lower() == urlsplit(url).netloc.lower()
    except ValueError as exc:
        raise FetchError("malformed link to the next page") from exc
    if not same_host:
        ctx.log.warning("%s: next page is on another host, not followed", source.id)
        return ""
    return target


def _posting(item: Any, source: Source) -> Posting | None:
    """None if the item has no usable title or link."""
    opts = source.options
    title = _text(_lookup(item, opts["title_key"]))
    template = opts["link_template"]
    fields = {key: _text(_lookup(item, key)) for key in re.findall(r"{([^{}]+)}", template)}
    if not title or not all(fields.values()):
        return None
    link = re.sub(r"{([^{}]+)}", lambda m: quote(fields[m[1]], safe=""), template)
    snippet = " | ".join(filter(None, (_text(_lookup(item, key)) for key in opts.get("snippet_keys") or [])))
    posting = Posting(source.id, " ".join(f"{opts.get('title_prefix') or ''}{title}".split()), link, snippet)
    if opts.get("closing_key"):
        posting.closes = any_date(_text(_lookup(item, opts["closing_key"])))
    return posting


def _lookup(data: Any, path: str | None) -> Any:
    for key in path.split(".") if path else []:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _text(value: Any) -> str:
    """Plain text of a scalar or a list of scalars. Objects are ignored: they may hold personal data."""
    if isinstance(value, list):
        return ", ".join(filter(None, (_text(v) for v in value if not isinstance(v, list))))
    if value is None or isinstance(value, (dict, bool)):
        return ""
    text = str(value)
    if "<" in text or "&" in text:
        text = BeautifulSoup(text, "lxml").get_text(" ")
    return " ".join(text.split())
