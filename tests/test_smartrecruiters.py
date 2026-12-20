import pytest

from conftest import fixture_bytes
from fetchers import smartrecruiters
from watcher.httpclient import FetchError

URL = "https://api.smartrecruiters.com/v1/companies/Acme/postings"


@pytest.fixture
def source(make_source):
    return make_source("acme", "smartrecruiters", company="Acme", country="na")


def test_keeps_only_the_configured_country(source, make_ctx):
    ctx = make_ctx({URL: fixture_bytes("smartrecruiters", "postings.json")})
    posting, = smartrecruiters.fetch(source, ctx)
    assert posting.title.startswith("WIL Internship")
    assert posting.url == "https://jobs.smartrecruiters.com/Acme/SYNTHETIC-1"
    assert posting.snippet.startswith("Windhoek")
    assert ctx.http.calls[0][2]["country"] == "na"


def test_empty_list_is_not_an_error(source, make_ctx):
    assert smartrecruiters.fetch(source, make_ctx({URL: fixture_bytes("smartrecruiters", "empty.json")})) == []


def test_follows_pages(source, make_ctx):
    def answer(url, params):
        job = {"id": str(params["offset"]), "name": "Intern", "location": {"country": "na"}}
        return {"totalFound": 150, "content": [job]}
    assert [p.url[-3:] for p in smartrecruiters.fetch(source, make_ctx(answer))] == ["e/0", "100"]


@pytest.mark.parametrize("body", ["<html>blocked</html>", {"message": "no"}, []])
def test_unexpected_response_is_an_error(source, make_ctx, body):
    with pytest.raises(FetchError):
        smartrecruiters.fetch(source, make_ctx({URL: body}))
