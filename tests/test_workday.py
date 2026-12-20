import pytest

from conftest import fixture_bytes
from fetchers import workday
from watcher.httpclient import FetchError

URL = "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/Careers/jobs"
OPTIONS = {"host": "acme.wd3.myworkdayjobs.com", "tenant": "acme", "site": "Careers"}
FACETS = {"locationCountry": ["abc"]}


@pytest.fixture
def source(make_source):
    return make_source("acme", "workday", facets=FACETS, **OPTIONS)


def job(number, **extra):  # synthetic
    return {"title": f"Job {number}", "externalPath": f"/job/Windhoek/Job_R{number}", **extra}


def test_reads_jobs(source, make_ctx):
    # jobs.json: real FirstRand response trimmed to 3 of 6 jobs, total adjusted, facets removed
    ctx = make_ctx({URL: fixture_bytes("workday", "jobs.json")})
    postings = workday.fetch(source, ctx)
    assert [p.title for p in postings] == [
        "Contractor", "Information Security Specialist", "Senior Business and Commercial Credit Manager"]
    assert postings[0].url == "https://acme.wd3.myworkdayjobs.com/Careers/job/Windhoek/Contractor_R56098"
    assert postings[0].snippet == "Windhoek | Namibia | R56098 | Fixed Term Contract | FNB"
    assert ctx.http.calls == [
        ("POST", URL, {"appliedFacets": FACETS, "limit": 20, "offset": 0, "searchText": ""})]


def test_search_text_is_sent_and_facets_are_optional(make_source, make_ctx):
    ctx = make_ctx({URL: {"total": 1, "jobPostings": [job(1)]}})
    workday.fetch(make_source(type="workday", search_text="Namibia", **OPTIONS), ctx)
    payload = ctx.http.calls[0][2]
    assert payload["searchText"] == "Namibia" and payload["appliedFacets"] == {}


def paged(count):
    """Like the real endpoint: only the first page has the total."""
    def answer(url, payload):
        start = payload["offset"]
        jobs = [job(n) for n in range(start, min(start + payload["limit"], count))]
        return {"total": 0 if start else count, "jobPostings": jobs}
    return answer


@pytest.mark.parametrize("count, requests", [(20, 1), (45, 3), (500, 10)])
def test_paging(source, make_ctx, count, requests):
    ctx = make_ctx(paged(count))
    assert len({p.url for p in workday.fetch(source, ctx)}) == min(count, 200)
    assert len(ctx.http.calls) == requests


def test_snippet_has_location_but_no_relative_dates(source, make_ctx):
    item = job(1, locationsText="2 Locations", postedOn="Posted Today",
               bulletFields=["R1", "Posted 3 Days Ago", "Posted 30+ Days Ago", "5 days left to apply", None])
    posting, = workday.fetch(source, make_ctx({URL: {"total": 1, "jobPostings": [item]}}))
    assert posting.snippet == "2 Locations | R1"


def test_empty_list_is_not_an_error(source, make_ctx):
    assert workday.fetch(source, make_ctx({URL: {"total": 0, "jobPostings": []}})) == []


BAD_JOBS = [None, {}, {"title": " ", "externalPath": "/job/x"}, {"title": "No link"}]


def test_malformed_jobs_are_skipped(source, make_ctx):
    body = {"total": 5, "jobPostings": [*BAD_JOBS, job(1)]}
    assert [p.title for p in workday.fetch(source, make_ctx({URL: body}))] == ["Job 1"]


@pytest.mark.parametrize("body", [
    "<html>blocked</html>", [], {"message": "no"}, {"total": 1, "jobPostings": None},
    {"jobPostings": [job(1)]}, {"total": 6, "jobPostings": []}, {"total": 4, "jobPostings": BAD_JOBS},
])
def test_unexpected_response_is_an_error(source, make_ctx, body):
    with pytest.raises(FetchError):
        workday.fetch(source, make_ctx({URL: body}))


@pytest.mark.parametrize("change", [{"host": None}, {"tenant": ""}, {"site": None}, {"facets": ["abc"]}])
def test_bad_options_are_an_error(make_source, make_ctx, change):
    with pytest.raises(FetchError, match="option"):
        workday.fetch(make_source(type="workday", **{**OPTIONS, **change}), make_ctx({}))
