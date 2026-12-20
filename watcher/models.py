"""Plain data types shared by every module."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit

_TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|_ga|jobindex)$", re.I)


# Changes every day, so it must not make an old advert look new.
_RELATIVE_DATE = re.compile(
    r"\b(posted\s+)?(\d+|an?|one)\+?\s+(minute|hour|day|week|month)s?\s+(ago|left)\b|\bposted\s+(today|yesterday)\b", re.I)


def strip_invisible(text: str) -> str:
    """Without soft hyphens and zero-width characters, which split words unseen."""
    return "".join(c for c in text or "" if unicodedata.category(c) != "Cf")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def normalise_title(title: str) -> str:
    """Title without case, punctuation or extra whitespace."""
    text = unicodedata.normalize("NFKC", strip_invisible(title)).casefold()
    text = _RELATIVE_DATE.sub(" ", text)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def normalise_url(url: str) -> str:
    """URL for comparison only: no scheme, default port, fragment, tracking
    parameters or trailing slash, and one way of percent-encoding."""
    try:
        parts = urlsplit((url or "").strip())
        host = re.sub(r":(80|443)$", "", parts.netloc.lower())
    except ValueError:
        return (url or "").strip()
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k))
    )
    path = quote(unquote(parts.path.rstrip("/"), errors="surrogateescape"), safe="/", errors="surrogateescape")
    return f"//{host}{path}" + (f"?{query}" if query else "")


@dataclass
class Posting:
    """One advert found on one source. `title` and `url` identify it."""

    source_id: str
    title: str
    url: str
    snippet: str = ""
    found_at: str = field(default_factory=lambda: utcnow().isoformat())
    # Filled in later by the runner, never part of the identity:
    pdf_text: str = ""
    note: str = ""
    description: str = ""      # text of the advert itself, for the report
    full_advert: bool = False  # description was read from the advert, not from the list
    closes: str = ""           # ISO date
    posted: str = ""           # ISO date, known for few adverts
    kind: str = "listing"  # or "page-change"

    def __post_init__(self) -> None:
        self.title, self.snippet = strip_invisible(self.title), strip_invisible(self.snippet)

    @property
    def key(self) -> str:
        raw = "\x1f".join((self.source_id, normalise_title(self.title), normalise_url(self.url)))
        return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:24]


@dataclass
class Source:
    """One entry of sources.yaml. Unknown YAML keys end up in `options`."""

    id: str
    name: str
    url: str
    type: str
    enabled: bool = True
    sector: str = ""
    fit: str = "medium"
    financial: bool = False
    note: str = ""
    options: dict[str, Any] = field(default_factory=dict)
