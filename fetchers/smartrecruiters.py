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
    for page in range(MAX_PAGES):
        data = ctx.http.get(
            API.format(company=company),
            params={"country": country, "limit": PAGE_SIZE, "offset": page * PAGE_SIZE},
        ).json()
        if not isinstance(data, dict) or not isinstance(data.get("content"), list):
            raise FetchError("unexpected SmartRecruiters response shape")
        for job in data["content"]:
            location = job.get("location") or {}
            # Do not rely on the server-side filter alone.
            if (location.get("country") or "").lower() != country:
                continue
            labels = [
                location.get("city"),
                (job.get("department") or {}).get("label"),
                (job.get("function") or {}).get("label"),
                (job.get("experienceLevel") or {}).get("label"),
                (job.get("typeOfEmployment") or {}).get("label"),
            ]
            postings.append(
                Posting(
                    source_id=source.id,
                    title=job["name"].strip(),
                    url=f"https://jobs.smartrecruiters.com/{company}/{job['id']}",
                    snippet=" | ".join(label for label in labels if label),
                )
            )
        if (page + 1) * PAGE_SIZE >= int(data.get("totalFound") or 0):
            break
    return postings
