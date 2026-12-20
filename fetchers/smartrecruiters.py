"""SmartRecruiters public Posting API. Reference implementation for fetchers.

Options in sources.yaml:
  company: company identifier, e.g. AngloAmericanDeBeersGroup
  country: two-letter country code, e.g. na
"""
from __future__ import annotations

from fetchers import FetchContext
from watcher.httpclient import FetchError
from watcher.models import Posting, Source

API = "https://api.smartrecruiters.com/v1/companies/{company}/postings"
PAGE_SIZE = 100
MAX_PAGES = 5


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    company = source.options["company"]
    country = source.options["country"].lower()
    postings: list[Posting] = []
    listed = skipped = 0
    for page in range(MAX_PAGES):
        data = ctx.http.get(
            API.format(company=company),
            params={"country": country, "limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
        ).json()
        if not isinstance(data, dict) or not isinstance(data.get("content"), list):
            raise FetchError("unexpected SmartRecruiters response shape")
        for job in data["content"]:
            listed += 1
            if not isinstance(job, dict) or not job.get("id") or not str(job.get("name") or "").strip():
                skipped += 1
                continue
            location = _dict(job.get("location"))
            # Do not rely on the server-side filter alone.
            if str(location.get("country") or "").lower() != country:
                continue
            labels = [
                location.get("city"),
                _dict(job.get("department")).get("label"),
                _dict(job.get("function")).get("label"),
                _dict(job.get("experienceLevel")).get("label"),
                _dict(job.get("typeOfEmployment")).get("label"),
            ]
            postings.append(
                Posting(
                    source_id=source.id,
                    title=" ".join(str(job["name"]).split()),
                    url=f"https://jobs.smartrecruiters.com/{company}/{job['id']}",
                    snippet=" | ".join(str(label) for label in labels if label),
                )
            )
        if (page + 1) * PAGE_SIZE >= int(data.get("totalFound") or 0):
            break
    if skipped and skipped == listed:
        raise FetchError("no SmartRecruiters job has a name and an id")
    return postings


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}
