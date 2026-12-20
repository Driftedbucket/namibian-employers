import logging

import pytest

from conftest import fixture_bytes
from fetchers import aggregator
from watcher.httpclient import FetchError

URL = "https://example.test/jobs"
CARDS = {"item_selector": ".card"}
SSC = {
    "url": "https://ssc.test/Vacancy",
    "page_url": "https://ssc.test/Vacancies?PageNumber={page}&GroupID=0", "first_page": 1, "pages": 5,
    "item_selector": ".job-card", "title_selector": "strong.job-title", "snippet_selector": "p.job-details",
    "item_url": "https://ssc.test/Vacancy", "allow_empty": True,
}
PNET = {
    "item_selector": 'article[data-at="job-item"]',
    "title_selector": 'a[data-at="job-item-title"]', "link_selector": 'a[data-at="job-item-title"]',
    "snippet_selector": '[data-at="job-item-company-name"], [data-at="job-item-location"], [data-at="jobcard-content"]',
    "link_pattern": "namibia|windhoek",
}


@pytest.fixture
def run(make_source, make_ctx):
    def run(routes, **options):
        ctx = make_ctx(routes if isinstance(routes, dict) or callable(routes) else {URL: routes})
        run.calls = ctx.http.calls
        return aggregator.fetch(make_source("agg", "aggregator", **options), ctx)
    return run


def card(n):
    return f'<div class="card"><a href="/job/{n}">Job {n}</a> Windhoek</div>'


def paged(pages):
    """Synthetic list: page number -> body."""
    return {f"{URL}?page={n}": body for n, body in pages.items()}


# -- real markup -----------------------------------------------------------
def test_ssc_cards_without_links(run):
    page = "https://ssc.test/Vacancies?PageNumber={}&GroupID=0"
    found = run({page.format(1): fixture_bytes("aggregator", "ssc.html"), page.format(2): b""}, **SSC)
    assert [p.title for p in found] == [
        "Regional Compliance Officer Eenhana (Paterson Job Grade C5)",
        "Regional Compliance Officer Luderitz (Paterson Job Grade C5)",
    ]
    assert all(p.url.startswith("https://ssc.test/Vacancy?ref=") for p in found)
    assert len({p.key for p in found}) == 2
    assert found[0].snippet.startswith("Job Reference #: SSC-77")
    assert len(run.calls) == 2  # stops at the empty page


def test_pnet_keeps_namibian_links_and_stable_text(run):
    posting, = run(fixture_bytes("aggregator", "pnet.html"), **PNET)
    assert posting.title == "Graduate Intern X3, Windhoek Namibia"
    assert posting.url.endswith("--4322753-inline.html")
    assert posting.snippet.startswith("Santam Insurance - Head Office | Windhoek | ")
    assert "ago" not in posting.snippet.split()
    assert len(posting.snippet) <= 300


def test_swakopmund_title_is_not_the_link_text(run):
    posting, = run(fixture_bytes("aggregator", "swakopmund.html"),
                   item_selector="section#services .card", title_selector="h5", link_selector="a.tp-btn")
    assert posting.title.startswith("10X FIRE FIGHTER INTERNSHIP & 4X")
    assert posting.url == "https://swakopmun.com/uploads/files/sj71nkby0_m94e5.pdf"
    assert posting.snippet.startswith("Applications are hereby invited")


def test_ongwediva_title_comes_from_the_row(run):
    found = run(fixture_bytes("aggregator", "ongwediva.html"),
                item_selector="table.document-library-table tbody tr", title_selector="td:nth-of-type(2)",
                link_selector="a.dll-download-button", snippet_selector="td:nth-of-type(3)")
    assert [p.title for p in found] == ["Technical Services Officer", "Chief Executive Officer"]
    assert found[0].url.endswith("/2026/11/TSO-New-Era-21-Oct-2026.pdf")
    assert found[0].snippet == "Closing: Wednesday, November 18, 2026 @ 17H00"


# -- synthetic pages -------------------------------------------------------
def test_defaults(run):
    html = ('<a class="card" href="/job/1">Data  Intern</a>'
            '<div class="card"><h3>Clerk</h3><a href="#">Share</a><a href="/job/2">Open</a></div>')
    first, second = run(html, **CARDS)
    assert (first.title, first.url, first.snippet) == ("Data Intern", "https://example.test/job/1", "")
    assert second.url == "https://example.test/job/2"
    second = run(html, **CARDS, title_selector="h3", item_url="https://example.test/all")[0]
    assert (second.title, second.snippet) == ("Clerk", "Share Open")


def test_follows_pages_until_nothing_is_new(run):
    found = run(paged({0: card(1) + card(2), 1: card(2) + card(3), 2: card(3), 3: card(4)}),
                page_url=URL + "?page={page}", pages=4, **CARDS)
    assert [p.url[-1] for p in found] == ["1", "2", "3"]
    assert len(run.calls) == 3


def test_a_page_dropped_by_link_pattern_does_not_stop_paging(run):
    found = run(paged({0: card(1), 1: card(2), 2: card(3)}), page_url=URL + "?page={page}", pages=3,
                link_pattern="/job/3$", **CARDS)
    assert [p.url[-1] for p in found] == ["3"]


def test_failing_later_page_keeps_the_earlier_ones(run, caplog):
    with caplog.at_level(logging.WARNING):
        found = run(paged({0: card(1)}), page_url=URL + "?page={page}", pages=3, **CARDS)
    assert len(found) == 1
    assert "page 2 failed" in caplog.text


def test_failing_first_page_is_an_error(run):
    with pytest.raises(FetchError):
        run(paged({1: card(1)}), page_url=URL + "?page={page}", pages=3, **CARDS)


def test_no_items_must_be_proven(run):
    html = "<p>There are no   vacancies now</p>"
    with pytest.raises(FetchError, match="item_selector"):
        run(html, **CARDS)
    with pytest.raises(FetchError, match="item_selector"):
        run(html, **CARDS, empty_text="nothing open")
    assert run(html, **CARDS, empty_text="No vacancies") == []
    with pytest.raises(FetchError, match="item_selector"):
        run(html, **CARDS, allow_empty=True)  # only for a response without any content


def test_empty_body_needs_allow_empty(run):
    with pytest.raises(FetchError):
        run(b"", **CARDS, empty_text=".*")
    assert run(b" \n", **CARDS, allow_empty=True) == []


def test_malformed_items(run):
    bad = '<div class="card">No link</div><div class="card"><a href="/job/9"></a></div>'
    assert [p.title for p in run(bad + card(1), **CARDS, title_selector="a")] == ["Job 1"]
    with pytest.raises(FetchError, match="none of the 2 items"):
        run(bad, **CARDS, title_selector="a")


def test_relative_links_follow_base_href(make_source, make_ctx):
    page = '<base href="/"><div class="i"><a href="careers/4/">Intern</a></div>'
    source = make_source(type="aggregator", url="https://x.test/careers/28/", item_selector=".i")
    posting, = aggregator.fetch(source, make_ctx({source.url: page}))
    assert posting.url == "https://x.test/careers/4/"


def test_card_without_a_link_next_to_normal_cards_is_kept(run):
    found = run(card(1) + '<div class="card"><h3>ICT Intern</h3><p>Email your CV</p></div>', **CARDS)
    assert len(found) == 2
    assert found[1].url.startswith("https://example.test/jobs?ref=")


def test_redesign_without_any_links_is_an_error(run):
    with pytest.raises(FetchError, match="title and a link"):
        run('<div class="card"><h3>ICT Intern</h3></div>', **CARDS)


def test_link_pattern_also_accepts_the_location_text(run):
    cards = card(1).replace("Windhoek", "Swakopmund") + card(2)
    assert [p.title for p in run(cards, **CARDS, title_selector="a", link_pattern="swakopmund")] == ["Job 1"]
