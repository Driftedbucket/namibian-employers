"""HTML helpers shared by html_links and aggregator."""
from __future__ import annotations

from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from watcher.httpclient import FetchError, Response

_INVISIBLE = ("script", "style", "noscript", "template", "svg", "iframe")


def parse(response: Response) -> BeautifulSoup:
    """Soup without invisible elements. Raises if the response is not a web page."""
    head = response.content[:2000].lstrip().lower()
    if not response.content.strip():
        raise FetchError(f"empty response from {response.url}")
    if head.startswith((b"%pdf", b"{", b"[")):
        raise FetchError(f"expected HTML from {response.url}")
    soup = BeautifulSoup(response.text, "lxml")
    for tag in soup(_INVISIBLE):
        tag.decompose()
    return soup


def base_url(soup: BeautifulSoup, response: Response) -> str:
    """What relative links are relative to: <base href> if the page has one."""
    tag = soup.find("base", href=True)
    return (absolute(response.url, tag["href"]) if tag else "") or response.url


def text_of(tag: Tag | None) -> str:
    return " ".join(tag.get_text(" ").split()) if tag else ""


def visible_lines(root: Tag) -> list[str]:
    """Distinct visible text lines in page order."""
    lines = (" ".join(s.split()) for s in root.get_text("\n").splitlines())
    return list(dict.fromkeys(line for line in lines if line))


def absolute(base: str, href: str) -> str:
    """Absolute http(s) URL, or "" for mailto:, javascript:, # and broken links."""
    href = (href or "").strip()
    if not href or href.startswith("#"):
        return ""
    try:
        url = urljoin(base, href)
    except ValueError:
        return ""
    return url if url.lower().startswith(("http://", "https://")) else ""
