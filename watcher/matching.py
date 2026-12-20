"""Keyword relevance. The word lists live in config.yaml."""
from __future__ import annotations

import re
from typing import Any, Iterable

from .models import Posting


def _pattern(keyword: str) -> str:
    """Whole-word pattern. Plurals match too; a trailing * matches any ending.

    Short all-capital keywords (IT, AI, ML, ICT, WIL, HR) are case-sensitive,
    otherwise "IT" would match the word "it" in every sentence.
    """
    keyword = keyword.strip()
    wildcard = keyword.endswith("*")
    stem = keyword.rstrip("*")
    body = r"[\s\-\u2010-\u2015]+".join(re.escape(word) for word in re.split(r"[\s\-]+", stem))
    if wildcard:
        body += r"\w*"
    elif stem.endswith("y") and not stem.isupper():
        body = body[:-1] + r"(?:y|ies)"
    else:
        body += r"(?:s|'s|\u2019s)?"
    acronym = stem.isupper() and len(stem) <= 4
    return rf"(?<!\w){body}(?!\w)" if acronym else rf"(?i:(?<!\w){body}(?!\w))"


class KeywordSet:
    def __init__(self, keywords: Iterable[str]):
        self._items = [(str(k), re.compile(_pattern(str(k)))) for k in keywords if str(k).strip(" *")]

    def found(self, text: str) -> list[str]:
        return [name for name, rx in self._items if rx.search(text or "")]


class Matcher:
    """Decides whether a posting is worth an email.

    1. A tech keyword in the title always wins ("ICT, HR and Marketing interns").
    2. Otherwise an exclude keyword in the title rejects it, unless the title also
       has a programme keyword and the text has `pdf_min_matches` tech keywords
       ("Bursaries: Nursing, Engineering, Science" may include computing).
    3. Otherwise any include keyword in the title or snippet accepts it.
    4. Otherwise the PDF text needs `pdf_min_matches` distinct include keywords.

    Excludes are deliberately not applied to snippets or PDF text: nearly every
    advert ends with "send your CV to Human Resources".
    """

    def __init__(self, cfg: dict[str, Any]):
        self.tech = KeywordSet(cfg["include"]["tech"])
        self.programme = KeywordSet(cfg["include"]["programme"])
        self.exclude = KeywordSet(cfg.get("exclude") or [])
        self.signals = KeywordSet(cfg.get("page_change_signals") or [])
        self.financial = KeywordSet(cfg.get("financial_terms") or [])
        self.pdf_min = int(cfg.get("pdf_min_matches", 2))

    def _included(self, text: str) -> list[str]:
        return self.tech.found(text) + self.programme.found(text)

    def excluded_by_title(self, posting: Posting) -> bool:
        return not self.tech.found(posting.title) and bool(self.exclude.found(posting.title))

    def needs_pdf(self, posting: Posting) -> bool:
        """Can the text of the PDF still change the decision?"""
        return not self.excluded_by_title(posting) or bool(self.programme.found(posting.title))

    def is_relevant(self, posting: Posting) -> bool:
        if posting.kind == "page-change":
            return bool(self._included(posting.snippet) or self.signals.found(posting.snippet))
        if self.excluded_by_title(posting):
            body = f"{posting.snippet}\n{posting.pdf_text}"
            return bool(self.programme.found(posting.title)) and len(self.tech.found(body)) >= self.pdf_min
        if self._included(f"{posting.title}\n{posting.snippet}"):
            return True
        return bool(posting.pdf_text) and len(set(self._included(posting.pdf_text))) >= self.pdf_min

    def is_financial(self, posting: Posting) -> bool:
        return bool(self.financial.found(f"{posting.title}\n{posting.snippet}"))
