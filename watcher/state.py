"""seen.json: which postings were seen, and the health of each source."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable

VERSION = 1
MAX_LINES = 20_000        # per source
FORGET_LINES_AFTER = 30   # days; a line that returns after this counts as new again
MAX_FAILURES = 99


class StateError(Exception):
    pass


def line_hash(line: str) -> str:
    return hashlib.sha256(" ".join(line.casefold().split()).encode("utf-8", "replace")).hexdigest()[:10]


class State:
    def __init__(self, data: dict[str, Any] | None = None):
        data = data or {}
        self.postings: dict[str, str] = data.get("postings", {})
        self.sources: dict[str, dict[str, Any]] = data.get("sources", {})
        self.last_heartbeat: str | None = data.get("last_heartbeat")

    @classmethod
    def load(cls, path: Path) -> "State":
        """A missing file is a first run. A damaged one is an error: treating it
        as a first run would silently swallow everything that is new."""
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise StateError(f"{path} is not valid JSON; restore it from git history") from exc
        if not (isinstance(data, dict) and isinstance(data.get("postings"), dict)
                and isinstance(data.get("sources"), dict)
                and all(isinstance(v, dict) for v in data["sources"].values())):
            raise StateError(f"{path} has an unexpected structure; restore it from git history")
        return cls(data)

    def save(self, path: Path) -> None:
        payload = {
            "version": VERSION,
            "last_heartbeat": self.last_heartbeat,
            "sources": self.sources,
            "postings": self.postings,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, path)

    # -- postings ----------------------------------------------------------
    def is_seen(self, key: str) -> bool:
        return key in self.postings

    def mark_seen(self, key: str, first_seen: str) -> None:
        self.postings.setdefault(key, first_seen)

    # -- sources -----------------------------------------------------------
    def source(self, source_id: str) -> dict[str, Any]:
        return self.sources.setdefault(source_id, {"failures": 0})

    def is_baselined(self, source_id: str) -> bool:
        return bool(self.sources.get(source_id, {}).get("baselined"))

    def record_failure(self, source_id: str, error: str) -> int:
        rec = self.source(source_id)
        rec["failures"] = min(rec.get("failures", 0) + 1, MAX_FAILURES)
        rec["last_error"] = error[:200]
        return rec["failures"]

    def record_success(self, source_id: str, count: int, warnings: Iterable[str] = ()) -> None:
        rec = self.source(source_id)
        rec.pop("warning", None)
        if warning := "; ".join(warnings)[:200]:
            rec["warning"] = warning
        rec["failures"] = 0
        rec.pop("last_error", None)
        # A source that used to list things and now lists nothing may have been redesigned.
        if count:
            rec["had_postings"] = True
            rec.pop("empty_runs", None)
        elif rec.get("had_postings"):
            rec["empty_runs"] = min(rec.get("empty_runs", 0) + 1, 3)

    # -- page text ---------------------------------------------------------
    def new_lines(self, source_id: str, lines: Iterable[str]) -> list[str]:
        rec = self.sources.get(source_id, {})
        known = set(rec.get("lines", [])) | set(rec.get("gone", {}))
        return [line for line in list(lines)[:MAX_LINES] if line_hash(line) not in known]

    def record_page(self, source_id: str, lines: list[str], today: date) -> None:
        """Store hashes of the current lines. Lines that vanish are remembered for
        a month so a rotating banner does not alert every time it comes round."""
        rec = self.source(source_id)
        current = {line_hash(line) for line in lines[:MAX_LINES]}
        cutoff = (today - timedelta(days=FORGET_LINES_AFTER)).isoformat()
        gone = {h: d for h, d in rec.get("gone", {}).items() if h not in current and d >= cutoff}
        for h in rec.get("lines", []):
            if h not in current:
                gone.setdefault(h, today.isoformat())
        rec["page_hash"] = hashlib.sha256("\n".join(sorted(current)).encode()).hexdigest()[:16]
        rec["lines"] = sorted(current)
        rec["gone"] = gone
