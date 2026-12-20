"""Workday career sites, through the JSON endpoint their own search page uses.

Options in sources.yaml:
  host: e.g. firstrand.wd3.myworkdayjobs.com
  tenant: e.g. firstrand
  site: career site name, the first part of the public path, e.g. FRB
  facets: optional filters, sent as appliedFacets, e.g. {locationCountry: [<id>]}
  search_text: optional search words (default "")
"""
from __future__ import annotations

import re
from typing import Any

from fetchers import FetchContext
from watcher.httpclient import FetchError
from watcher.models import Posting, Source

PAGE_SIZE = 20  # 50 gives HTTP 400
MAX_PAGES = 10
# "Posted 3 Days Ago", "Posted Today", "5 days left to apply": changes daily.
_RELATIVE_DATE = re.compile(r"^posted\b|\bago$|\bleft to apply\b", re.I)


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    missing = [name for name in ("host", "tenant", "site") if not source.options.get(name)]
    if missing:
        raise FetchError(f"missing option(s): {', '.join(missing)}")
    host, tenant, site = (source.options[name] for name in ("host", "tenant", "site"))
    facets = source.options.get("facets") or {}
    if not isinstance(facets, dict):
        raise FetchError("option facets must be a mapping")

    jobs: list[Any] = []
    total = 0
    for page in range(MAX_PAGES):
        data = ctx.http.post_json(
            f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
            {"appliedFacets": facets, "limit": PAGE_SIZE, "offset": page * PAGE_SIZE,
             "searchText": source.options.get("search_text") or ""},
        ).json()
        if not isinstance(data, dict) or not isinstance(data.get("jobPostings"), list):
            raise FetchError("unexpected Workday response shape")
        if page == 0:  # later pages say 0
            total = data.get("total")
            if not isinstance(total, int):
                raise FetchError("Workday response without a total")
        jobs += data["jobPostings"]
        if not data["jobPostings"] or len(jobs) >= total:
            break
    if len(jobs) < total:
        if not jobs:
            raise FetchError(f"Workday reports {total} job(s) but lists none")
        ctx.log.warning("%s: read %d of %d jobs", source.id, len(jobs), total)

    postings = [p for p in (_posting(source, f"https://{host}/{site}", job) for job in jobs) if p]
    if jobs and not postings:
        raise FetchError("no Workday job has a usable title and link")
    return postings


def _posting(source: Source, base: str, job: Any) -> Posting | None:
    if not isinstance(job, dict):
        return None
    title, path = _clean(job.get("title")), _clean(job.get("externalPath"))
    if not title or not path.startswith("/"):
        return None
    bullets = job.get("bulletFields")
    labels = [_clean(v) for v in [job.get("locationsText"), *(bullets if isinstance(bullets, list) else [])]]
    snippet = " | ".join(v for v in labels if v and not _RELATIVE_DATE.search(v))
    return Posting(source_id=source.id, title=title, url=base + path, snippet=snippet)


def _clean(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""
