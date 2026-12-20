"""Plain data types shared by every module."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|_ga|jobindex)$", re.I)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def normalise_title(title: str) -> str:
    """Title without case, punctuation or extra whitespace."""
    text = unicodedata.normalize("NFKC", title or "").casefold()
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def normalise_url(url: str) -> str:
    """Canonical URL: no fragment, no tracking parameters, no trailing slash."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return (url or "").strip()
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING.match(k))
    )
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), query, ""))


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
    kind: str = "listing"  # or "page-change"

    @property
    def key(self) -> str:
        raw = "\x1f".join((self.source_id, normalise_title(self.title), normalise_url(self.url)))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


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
