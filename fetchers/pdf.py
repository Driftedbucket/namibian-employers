"""PDF reading. `read_pdf` is also called by the runner for every new PDF link.

As a source type: the URL is one PDF that is replaced in place. It gives one
posting named after the source, and new text in the PDF is reported as a page change.
There is no OCR.
"""
from __future__ import annotations

import io

from pypdf import PageObject, PdfReader

from fetchers import FetchContext
from watcher.httpclient import FetchError
from watcher.models import Posting, Source

MAX_CHARS = 100_000


def read_pdf(url: str, ctx: FetchContext) -> str:
    """Text on one line, or "" if the PDF has only images. Sets ctx.pdf_incomplete."""
    return " ".join(_lines(url, ctx))[:MAX_CHARS]


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    lines = _lines(source.url, ctx)
    if not lines:
        raise FetchError(f"no readable text, so changes cannot be detected: {source.url}")
    ctx.page_lines = list(dict.fromkeys(lines))
    return [Posting(source.id, source.name, source.url)]


def _has_images(page: PageObject) -> bool:
    try:
        return "/XObject" in page["/Resources"]
    except Exception:  # noqa: BLE001 - no resources, or broken ones
        return False


def _lines(url: str, ctx: FetchContext) -> list[str]:
    content = ctx.http.get(url, max_bytes=ctx.limits["max_pdf_bytes"]).content
    if b"%PDF-" not in content[:1024]:
        raise FetchError(f"not a PDF: {url}")
    try:
        # pypdf tries the empty password by itself; with any other, reading the pages fails.
        pages = PdfReader(io.BytesIO(content)).pages
        count = min(len(pages), ctx.limits["max_pdf_pages"])
        ctx.pdf_incomplete = len(pages) > count
    except Exception as exc:  # noqa: BLE001 - broken files raise all kinds of errors
        raise FetchError(f"broken or protected PDF ({type(exc).__name__}): {url}") from exc
    if not count:
        raise FetchError(f"PDF without pages: {url}")

    lines: list[str] = []
    size, error = 0, None
    for number in range(count):
        try:
            text = pages[number].extract_text()
        except Exception as exc:  # noqa: BLE001 - keep the other pages
            ctx.log.info("page %d unreadable (%s): %s", number + 1, type(exc).__name__, url)
            error = exc
            ctx.pdf_incomplete = True
            continue
        if not text.strip() and _has_images(pages[number]):
            ctx.pdf_incomplete = True
        # Badly mapped fonts can give NULs and lone surrogates, which cannot be hashed or emailed.
        text = text.replace("\0", "").encode("utf-8", "ignore").decode("utf-8")
        lines += [line for raw in text.splitlines() if (line := " ".join(raw.split()))]
        size += len(text)
        if size >= MAX_CHARS:
            break
    if error and not lines:
        raise FetchError(f"no page could be read ({type(error).__name__}): {url}") from error
    return lines
