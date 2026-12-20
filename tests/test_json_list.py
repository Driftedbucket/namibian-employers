import logging

import pytest

from conftest import fixture_bytes
from fetchers import json_list
from watcher.httpclient import FetchError

API = "https://example.test/api/jobs"
BASIC = {"api_url": API, "list_path": "items", "title_key": "title", "link_template": "https://example.test/job/{id}"}


@pytest.fixture
def run(make_source, make_ctx):
    def run(routes, **options):
        ctx = make_ctx(routes if isinstance(routes, dict) and API in routes else {API: routes})
        run.calls = ctx.http.calls
        return json_list.fetch(make_source("api", "json_list", **{**BASIC, **options}), ctx)
    return run


def job(n):
    return {"id": n, "title": f"Job {n}"}


# -- real responses --------------------------------------------------------
def test_careers_page(run):
    posting, = run(fixture_bytes("json_list", "careers_page.json"), list_path="results", title_key="position_name",
                   link_template="https://www.careers-page.com/altusict/job/{hash}",
                   snippet_keys=["location_display", "description"], next_key="next")
    assert posting.title == "Senior ICT Infrastructure Engineer"
    assert posting.url == "https://www.careers-page.com/altusict/job/RY64594R"
    assert posting.snippet.startswith("Windhoek, Namibia | Senior ICT Infrastructure Engineer The successful")
    assert "<" not in posting.snippet


def test_jobportunities(run):
    found = run(fixture_bytes("json_list", "jobportunities.json"),
                link_template="https://jobportunities.net/Pages/Search-Jobs/Details/?jobId={jobId}",
                snippet_keys=["employer", "town", "categories", "closingDate"])
    assert [p.url[-4:] for p in found] == ["2991", "3007"]
    assert found[0].snippet == ("Arandis Town Council | Arandis | Administration professionals, "
                                "Business and administration professionals | 2026-12-21")


def test_internships(run):
    found = run(fixture_bytes("json_list", "internships.json"), list_path="openAvailableInternship",
                title_key="internship_name", title_prefix="Internship: ",
                link_template="https://nationalinternship.mtc.com.na/internships?id={id}",
                snippet_keys=["company_name", "town_city", "closing_date"])
    assert found[0].title == "Internship: Information Communication Technology"
    assert found[0].url.endswith("?id=1162")
    assert found[0].snippet == "Example Employer A | Windhoek | 2027-01-08"


# -- synthetic responses ---------------------------------------------------
def test_only_configured_keys_reach_the_posting(run):
    item = {**job(1), "contact": {"name": "PRIVATE"}, "supervisor_email": "PRIVATE"}
    posting, = run({"items": [item]}, snippet_keys=["contact", "town"])  # an object is never dumped
    assert posting.snippet == ""
    assert "PRIVATE" not in repr(posting)


def test_dotted_keys_html_and_quoting(run):
    item = {"ref": {"code": "a/b c"}, "title": "R&amp;D <b>Intern</b>", "place": {"city": " Windhoek "}, "pay": None}
    posting, = run({"data": {"jobs": [item]}}, list_path="data.jobs", snippet_keys=["place.city", "pay", "place.x"],
                   link_template="https://example.test/job/{ref.code}")
    assert (posting.title, posting.snippet) == ("R&D Intern", "Windhoek")
    assert posting.url == "https://example.test/job/a%2Fb%20c"


def test_list_at_the_top_level_and_default_url(make_source, make_ctx):
    source = make_source(title_key="title", link_template="https://example.test/job/{id}")
    assert len(json_list.fetch(source, make_ctx({source.url: [job(1)]}))) == 1


def test_follows_next_on_the_same_host_only(run, caplog):
    routes = {API: {"items": [job(1)], "next": "/api/jobs?page=2"},
              API + "?page=2": {"items": [job(2)], "next": "https://evil.test/jobs"}}
    with caplog.at_level(logging.WARNING):
        assert [p.title for p in run(routes, next_key="next")] == ["Job 1", "Job 2"]
    assert len(run.calls) == 2
    assert "another host" in caplog.text
    assert len(run(routes)) == 1  # no next_key, no paging


def test_paging_is_bounded(run):
    routes = {API: {"items": [job(0)], "next": "?page=1"}}
    routes |= {f"{API}?page={n}": {"items": [job(n)], "next": f"?page={n + 1}"} for n in range(1, 10)}
    assert len(run(routes, next_key="next")) == 5
    assert len(run({API: {"items": [job(0)], "next": API}}, next_key="next")) == 1  # a loop


def test_empty_list_is_not_an_error(run):
    assert run({"items": []}) == []


@pytest.mark.parametrize("body", ["<html>blocked</html>", {"message": "no"}, {"items": None}, {"items": {}}, []])
def test_unexpected_response_is_an_error(run, body):
    with pytest.raises(FetchError):
        run(body)


def test_malformed_items(run):
    bad = [None, "text", {"id": 1}, {"title": "No id"}, {"id": 2, "title": " "}]
    assert [p.title for p in run({"items": bad + [job(3)]})] == ["Job 3"]
    with pytest.raises(FetchError, match="none of the 5 items"):
        run({"items": bad})
