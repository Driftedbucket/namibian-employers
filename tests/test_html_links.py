"""Files in fixtures/html_links are trimmed real pages; inline HTML here is synthetic."""
import pytest

from conftest import fixture_bytes
from fetchers import html_links
from watcher.httpclient import FetchError

URL = "https://example.test/careers"


@pytest.fixture
def run(make_source, make_ctx):
    """run(html, **options) -> postings; run.ctx is the context of the last call."""
    def _run(html, url=URL, **options):
        _run.ctx = make_ctx({url: html})
        return html_links.fetch(make_source(type="html_links", url=url, **options), _run.ctx)
    return _run


def titles(postings):
    return [p.title for p in postings]


# -- real pages ------------------------------------------------------------
def test_paratus_cards(run):
    postings = run(fixture_bytes("html_links", "paratus.html"), "https://jobs-na.paratus.africa/jobs",
                   content_selector="#jobs_grid", link_selector="#jobs_grid a[href]")
    assert titles(postings) == ["Senior System Analyst / Feature Analyst", "Creditors Clerk"]
    assert postings[1].url == "https://jobs-na.paratus.africa/jobs/creditors-clerk-36"
    assert postings[1].snippet.startswith("The Creditors Clerk is responsible for the accurate and timely")
    assert len(postings[0].snippet) == 300 and postings[0].snippet.endswith("...")
    assert "Due Date" in run.ctx.page_lines and "Jobs" not in run.ctx.page_lines


@pytest.mark.parametrize("options", [
    {"content_selector": "[itemprop=articleBody]", "link_pattern": "/IMAGES/company/vacancies/"},
    {},  # the heuristic finds the same advert, and not the "print" link
])
def test_telecom_pdf(run, options):
    posting, = run(fixture_bytes("html_links", "telecom.html"), "https://telecom.na/vacancies", **options)
    assert (posting.title, posting.snippet) == ("CHIEF FINANCE OFFICER", "")
    assert posting.url == "https://telecom.na/images/company/vacancies/CFO_-_A5_ADVERT.pdf"


def test_no_vacancies_is_an_empty_list(run):
    page = fixture_bytes("html_links", "telecom_empty.html")
    assert run(page, content_selector="#vacancies", link_selector="#vacancies a[href]") == []
    assert "No vacancies available" in run.ctx.page_lines


def test_generic_link_text_uses_the_heading(run):
    posting, = run(fixture_bytes("html_links", "mtc_bursary.html"), content_selector="main",
                   link_pattern="/applicant/bursaries/", title_prefix="MTC Bursary:")
    assert posting.title == "MTC Bursary: Unlock Your Future"
    assert posting.snippet.startswith("Online bursary applications are now open.")


@pytest.mark.parametrize("options", [
    {"link_selector": 'article[data-at="job-item"] a[data-at="job-item-title"]', "hash_text": False}, {}])
def test_pnet_card(run, options):
    url = "https://www.pnet.co.za/cmp/en/Capricorn-6022/jobs"
    posting, = run(fixture_bytes("html_links", "pnet.html"), url, **options)
    assert posting.title == "Credit Officer (RB4- RB6)- Ondangwa Branch"
    assert posting.snippet == "Ondangwa Effective administrative management of the credit facilities. 1 week ago"
    assert (run.ctx.page_lines is None) == bool(options)


def test_download_links_in_a_table_are_named_by_their_row(run):
    postings = run(fixture_bytes("html_links", "ongwediva.html"), "https://ongwediva.com.na/vacancies/",
                   content_selector="table.document-library-table",
                   link_selector="table.document-library-table a.dll-download-button")
    assert titles(postings) == ["Technical Services Officer", "Chief Executive Officer"]
    assert "Closing: 25 November 2026" in postings[1].snippet


def test_bare_url_as_link_text_is_not_a_title(run):
    posting, = run(fixture_bytes("html_links", "sanlam.html"), content_selector=".sanlam-content",
                   link_pattern="careers.sanlamcloud.co.za")
    assert (posting.title, "22 December 2026" in posting.snippet) == ("Administration Specialist", True)


# -- choosing links --------------------------------------------------------
def test_heuristic(run):
    html = """<nav><a href="/jobs">Jobs</a></nav>
      <main><a href="/careers">Vacancies</a> <a href="#jobs">Jobs</a> <a href="?page=2">2</a>
      <a href="mailto:jobs@example.test">Job applications</a> <a href="tel:000">Job line</a>
      <a href="https://www.facebook.com/sharer?u=jobs">Share job</a>
      <a href="/about">About</a> <a href="/internal">International</a>
      <a href="/a.PDF?v=1">Analyst</a> <a href="/wil_intern_2027">Engineering</a>
      <a href="/x">Graduate Programme</a> <a href="https://fedex.com/bursaries">Study help</a></main>
      <footer><a href="/privacy.pdf">Privacy</a></footer>"""
    assert titles(run(html)) == ["Analyst", "Engineering", "Graduate Programme", "Study help"]


def test_exclude_pattern_checks_url_and_text(run):
    html = '<a href="/d/1">Tender 5</a><a href="/tender/2">Two</a><a href="/d/3">Three</a>'
    assert titles(run(html, link_pattern="/d/|/tender/", exclude_pattern="tender")) == ["Three"]


def test_all_content_matches_are_searched(run):
    html = '<div class="c"><a href="/1">One</a></div><a href="/2">Two</a><div class="c"><a href="/3">Three</a></div>'
    assert titles(run(html, content_selector=".c", link_selector="a")) == ["One", "Three"]


def test_base_tag_is_respected(run):
    posting, = run('<base href="https://example.test/sub/"><a href="a.pdf">Analyst</a>')
    assert posting.url == "https://example.test/sub/a.pdf"


# -- titles ----------------------------------------------------------------
@pytest.mark.parametrize("html, title", [
    ('<a href="/a.pdf"><img alt="ICT Intern"></a>', "ICT Intern"),
    ('<a href="/a.pdf" aria-label="Read more about ICT Intern">Read more</a>', "Read more about ICT Intern"),
    ('<h2>Old</h2><h3>ICT Intern <a href="/a.pdf">Download PDF (2 MB)</a></h3>', "ICT Intern"),
    ('<h2>Old</h2><h3>ICT Intern</h3><h4> </h4><p><a href="/a.pdf">Click here</a></p>', "ICT Intern"),
    ('<h3>Old</h3><div class="job-card"><a href="/a.pdf">View</a><h3>ICT Intern</h3></div>', "ICT Intern"),
    ('<h2>Old</h2><ul><li>ICT Intern <a href="/a.pdf">Download</a></li></ul>', "ICT Intern"),
    ('<a href="/f/ICT%20Intern_-_2027.pdf">Download</a>', "ICT Intern 2027"),
    ('<a href="/jobs/7">Apply now</a>', "Apply now"),
])
def test_title_sources(run, html, title):
    assert titles(run(html)) == [title]


@pytest.mark.parametrize("html", [
    '<li>Closes Friday <a href="/a.pdf">ICT Intern</a> <a href="/a.pdf#top">Download</a></li>',
    '<li><a href="/a.pdf"><img src="x.png"></a> <a href="/a.pdf">ICT Intern</a> Closes Friday</li>',
])
def test_same_url_twice_keeps_the_better_title(run, html):
    posting, = run("<h2>Vacancies</h2>" + html)
    assert posting.title == "ICT Intern"
    assert "Closes Friday" in posting.snippet


def test_snippet_never_mixes_postings(run):
    postings = run('<article>Internship news <a href="/a.pdf">One</a> <a href="/b.pdf">Two</a></article>')
    assert [p.snippet for p in postings] == ["", ""]


# -- errors ----------------------------------------------------------------
def test_content_selector_without_match_is_an_error(run):
    with pytest.raises(FetchError, match="#gone"):
        run("<p>new design</p>", content_selector="#gone")


def test_malformed_links_are_skipped_unless_all_are(run):
    bad = '<a class="j" href="javascript:void(0)">A</a><a class="j">B</a><a class="j" href="/c"></a>'
    assert titles(run(bad + '<a class="j" href="/d">D</a>', link_selector=".j")) == ["D"]
    with pytest.raises(FetchError, match="none of the 3"):
        run(bad, link_selector=".j")


@pytest.mark.parametrize("body", [
    "<title>Just a moment...</title><p>Checking your browser</p>",
    "<h1>Scheduled maintenance</h1><p>Please verify you are human</p>",
    "<h1>Sign in</h1><input type='password'>",
    "<main></main>",
])
def test_pages_that_are_not_the_page_are_errors(run, body):
    with pytest.raises(FetchError):
        run(body)


def test_a_real_page_may_have_a_login_box_and_mention_maintenance(run):
    body = "<input type='password'>" + "<p>Vacancies at the site maintenance department.</p>" * 40
    assert run(body) == []


def test_page_text_proves_the_page(run):
    assert run("<h1>Nedbank  Jobs</h1>", page_text="nedbank jobs") == []
    with pytest.raises(FetchError, match="page_text"):
        run("<h1>Something else</h1>", page_text="nedbank jobs")
