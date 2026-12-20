"""HTML lists of items (cards, table rows), optionally paginated.

Options in sources.yaml:
  item_selector:    CSS, one match per advert (required)
  title_selector:   CSS inside the item (default: the item's text)
  link_selector:    CSS inside the item (default: its first usable a[href], or the item itself)
  snippet_selector: CSS inside the item, all matches are joined (default: the text without the title)
  link_pattern:     regex on the absolute URL; other items are dropped
  page_url:         URL template with {page} (default: only `url` is read)
  first_page:       number of the first page (default 0)
  pages:            how many pages to read at most (default 1)
  item_url:         URL for items that have no link of their own
  empty_text:       regex on the page text that proves that "no items" is genuine
  allow_empty:      accept a first page without items, even an empty response
"""
from __future__ import annotations

import re

from bs4 import Tag

from fetchers import FetchContext
from fetchers._html import absolute, base_url, parse, text_of
from watcher.httpclient import FetchError
from watcher.models import Posting, Source

SNIPPET_LENGTH = 300


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    opts = source.options
    if opts.get("page_url"):
        first = int(opts.get("first_page", 0))
        urls = [opts["page_url"].replace("{page}", str(first + n)) for n in range(int(opts.get("pages", 1)))]
    else:
        urls = [source.url]

    found: dict[str, Posting] = {}
    items_seen = 0
    for number, url in enumerate(urls):
        try:
            base, items = _items(url, ctx, opts, first=number == 0)
        except FetchError as exc:
            if number == 0:
                raise
            ctx.log.warning("%s: page %d failed, keeping the earlier pages: %s", source.id, number + 1, exc)
            break
        items_seen += len(items)
        postings = [p for item in items if (p := _posting(item, base, source))]
        new = {p.key: p for p in postings if p.key not in found}
        if number and not new:
            break
        found.update(new)
    if items_seen and not found:
        raise FetchError(f"none of the {items_seen} items has a title and a link")
    pattern = re.compile(opts.get("link_pattern") or "", re.I)
    return [p for p in found.values() if pattern.search(p.url)]


def _items(url: str, ctx: FetchContext, opts: dict, *, first: bool) -> tuple[str, list[Tag]]:
    """Base URL for the links of the page, and its items."""
    response = ctx.http.get(url)
    if opts.get("allow_empty") and not response.content.strip():
        return response.url, []
    soup = parse(response)
    items = soup.select(opts["item_selector"])
    if first and not items and not opts.get("allow_empty"):
        empty_text = opts.get("empty_text")
        if not (empty_text and re.search(empty_text, text_of(soup), re.I)):
            raise FetchError(f"item_selector matches nothing at {response.url}")
    return base_url(soup, response), items


def _posting(item: Tag, base: str, source: Source) -> Posting | None:
    """None if the item has no usable title or link."""
    opts = source.options
    title = text_of(item.select_one(opts["title_selector"]) if opts.get("title_selector") else item)
    if opts.get("link_selector"):
        links = item.select(opts["link_selector"])
    else:
        links = [item] if item.name == "a" else item.select("a[href]")
    urls = (absolute(base, link.get("href", "")) for link in links)
    url = next(filter(None, urls), "") or opts.get("item_url")
    if not title or not url:
        return None
    if opts.get("snippet_selector"):
        # Responsive pages often contain the same text twice.
        snippet = " | ".join(dict.fromkeys(filter(None, map(text_of, item.select(opts["snippet_selector"])))))
    else:
        snippet = " ".join(text_of(item).replace(title, "", 1).split())
    return Posting(source.id, title, url, snippet[:SNIPPET_LENGTH].rstrip())
