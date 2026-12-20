"""Hostile and broken sites, driven through Runner with the real fetchers.

Every test states what the owner of the watcher wants: nothing is lost silently,
nothing is sent twice, every run finishes, and seen.json stays loadable.
"""
from __future__ import annotations

import smtplib
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import pytest

from conftest import FakeHttp
from watcher import runner as runner_module
from watcher.httpclient import FetchError, HttpClient, Response
from watcher.notify import (IssuesNotifier, NotifyError, SmtpNotifier, build_digest, build_heartbeat,
                            build_issue)
from watcher.runner import Runner
from watcher.state import State

TUESDAY = datetime(2027, 1, 5, 8, tzinfo=timezone.utc)
URL = "https://jobs.test/list"
PDF = "https://jobs.test/v1.pdf"
API = "https://api.test/jobs"
CHALLENGE = ("<html><head><title>Just a moment...</title></head><body><h1>Checking your browser</h1>"
             "<p>Enable JavaScript and cookies to continue</p></body></html>")
LOGIN = ("<html><body><h1>Sign in</h1><form>User name <input> Password <input type=password></form>"
         "</body></html>")
LIST = {"item_selector": ".job", "title_selector": "h3", "snippet_selector": "p"}
JSON = {"api_url": API, "list_path": "items", "title_key": "title", "link_template": "https://api.test/job/{id}"}


class Mailbox:
    """Builds the real email and issue for every item, so text that cannot be rendered fails."""

    def __init__(self):
        self.items, self.subjects, self.texts, self.pages, self.issues = [], [], [], [], []
        self.heartbeats, self.error = [], None

    def send_digest(self, items, failing):
        if self.error:
            raise self.error
        subject, text, html = build_digest(items, failing)
        message = EmailMessage()
        message["Subject"] = subject
        message.set_content(text)
        message.add_alternative(html, subtype="html")
        message.as_bytes()
        issues = [build_issue(i) for i in items]
        for title, body in issues:
            (title + body).encode("utf-8")
        self.subjects.append(subject)
        self.texts.append(text)
        self.pages.append(html)
        self.issues += issues
        self.items += items
        return {i.posting.key for i in items}

    def send_heartbeat(self, health):
        if self.error:
            raise self.error
        self.heartbeats.append(build_heartbeat(health)[1])


class Web:
    """Sites as a dict URL -> body, and one state file that survives between runs."""

    def __init__(self, cfg, path, make_source):
        self.cfg, self.path, self.make_source = cfg, path, make_source
        self.routes, self.sources, self.mail, self.now = {}, [], Mailbox(), TUESDAY
        self.http_factory = lambda *a, **k: FakeHttp(self.routes)

    def add(self, type, id="a", url=URL, **options):
        self.sources.append(self.make_source(id, type, url=url, **options))
        return self

    def run(self, hours=6):
        """One run; returns the titles it sent. The state file must load afterwards."""
        before = len(self.mail.items)
        runner = Runner(self.sources, self.cfg, State.load(self.path), self.mail, state_path=self.path,
                        now=self.now, http_factory=self.http_factory, out=lambda s: None)
        self.exit = runner.run()
        self.now += timedelta(hours=hours)
        self.state = State.load(self.path)
        return [i.posting.title for i in self.mail.items[before:]]

    def skip_baseline(self):
        """Start as if every source had been read before, without any posting."""
        State({"sources": {s.id: {"baselined": True, "failures": 0} for s in self.sources}}).save(self.path)

    def failures(self, id="a"):
        return self.state.sources[id]["failures"]

    @property
    def sent(self):
        return [i.posting.title for i in self.mail.items]

    def user_was_told_about(self, text):
        """In an email or in the weekly heartbeat."""
        return any(text in t for t in self.mail.texts + self.mail.heartbeats)


@pytest.fixture
def web(cfg, tmp_path, make_source):
    return Web(cfg, tmp_path / "seen.json", make_source)


def page(*jobs, extra=""):
    """A page of links: (title, href)."""
    return "<html><body><h1>Careers</h1><main>" + "".join(
        f'<ul><li><a href="{href}">{title}</a></li></ul>' for title, href in jobs) + extra + "</main></body></html>"


def cards(*jobs):
    """Aggregator cards: (title, href, details)."""
    return "<html><body><h1>Careers</h1><main>" + "".join(
        f'<div class="job"><h3>{t}</h3><a href="{h}">View</a><p>{d}</p></div>' for t, h, d in jobs
    ) + "</main></body></html>"


def make_pdf(*streams, repeat=1):
    """A valid PDF with one page per content stream."""
    streams = streams * repeat
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(streams)))
    objects = [b"<</Type/Catalog/Pages 2 0 R>>",
               f"<</Type/Pages/Count {len(streams)}/Kids[{kids}]>>".encode(),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    for n, stream in enumerate(streams):
        objects.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Resources<</Font<</F1 3 0 R>>>>"
                       f"/Contents {5 + 2 * n} 0 R>>".encode())
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, xref)
    return bytes(out)


def says(text):
    return b"BT /F1 12 Tf 50 700 Td (%s) Tj ET" % text.encode()


BORING = "The council invites suitably qualified persons to apply for the position of crane operator. " * 2


# -- duplicates ---------------------------------------------------------------
def test_advert_linked_twice_on_a_page_is_sent_once(web):
    web.add("html_links").routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Software Intern", "/job/1"), ("Read more", "/job/1#apply"),
                           ("Software Intern", "/job/1/?utm_source=home"))
    assert web.run() == ["Software Intern"]
    assert web.run() == []


def test_advert_repeated_across_pages_and_runs_is_sent_once(web):
    web.add("aggregator", page_url=URL + "?p={page}", pages=4, **LIST)
    old = ("Clerk", "/job/0", "x")
    web.routes[URL + "?p=0"] = web.routes[URL + "?p=1"] = cards(old)
    web.run()
    one, two = ("Software Intern", "/job/1", "a"), ("Data Analyst", "/job/2", "b")
    web.routes[URL + "?p=0"] = cards(old, one)
    web.routes[URL + "?p=1"] = cards(one, two)  # one was pushed to the next page while we were reading
    web.routes[URL + "?p=2"] = cards(two)
    assert sorted(web.run()) == ["Data Analyst", "Software Intern"]
    web.routes[URL + "?p=0"], web.routes[URL + "?p=1"] = cards(two), cards(old, one)
    assert web.run() == []


def test_json_pages_that_repeat_items_or_loop_end_and_send_once(web):
    web.add("json_list", next_key="next", **JSON).routes[API] = {"items": []}
    web.run()
    item = {"title": "Software Intern", "id": 1}
    web.routes[API] = {"items": [item, item], "next": "/jobs?page=2"}
    web.routes[API + "?page=2"] = {"items": [item], "next": "/jobs"}
    assert web.run() == ["Software Intern"]
    assert web.run() == []


def test_two_adverts_that_share_an_application_link_are_both_reported(web):
    web.add("html_links", link_selector="main a", hash_text=False).routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Software Intern", "/apply"), ("Executive Chef de Partie", "/apply"))
    assert "Software Intern" in web.run()


def test_next_years_advert_on_a_site_without_item_links_is_reported(web):
    """ssc-jobs and namfisa give every advert the same item_url."""
    web.add("aggregator", item_url=URL, allow_empty=True, **LIST).routes[URL] = ""
    web.run()
    job = '<div class="job"><h3>ICT Intern</h3><p>{}</p></div>'
    web.routes[URL] = job.format("Windhoek, closing 10 January 2027")
    assert web.run() == ["ICT Intern"]
    web.routes[URL] = ""
    web.run(hours=24 * 300)
    web.routes[URL] = job.format("Oshakati, closing 1 December 2027")
    assert web.run() == ["ICT Intern"]


# -- changed titles and URLs --------------------------------------------------
def test_real_title_change_is_reported_once(web):
    web.add("html_links", link_selector="main a").routes[URL] = page(("Clerk", "/job/1"))
    web.run()
    web.routes[URL] = page(("Software Intern", "/job/1"))
    assert web.run() == ["Software Intern"]
    assert web.run() == []


@pytest.mark.parametrize("title", [
    "SOFTWARE   INTERN", "Software&nbsp;Intern", "Software Intern.", "Software \u2013 Intern", " Software<br>Intern ",
    "\uff33oftware Intern", "Software Intern\u200b", "Soft\u200bware Intern",
])
def test_cosmetic_title_change_is_not_sent_again(web, title):
    web.add("html_links", link_selector="main a", hash_text=False).routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Software Intern", "/job/1"))
    assert web.run() == ["Software Intern"]
    web.routes[URL] = page((title, "/job/1"))
    assert web.run() == []


def test_soft_hyphen_in_a_title_does_not_hide_it(web):
    web.add("html_links", link_selector="main a", hash_text=False).routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Soft&shy;ware Engineer", "/job/1"))
    assert len(web.run()) == 1


def test_relative_date_inside_the_link_does_not_make_it_new_every_day(web):
    web.add("html_links", link_selector="main a", hash_text=False).routes[URL] = page()
    web.run()
    for day in range(1, 4):
        web.routes[URL] = page((f"Software Intern <small>Posted {day + 1} days ago</small>", "/job/1"))
        web.run(hours=24)
    assert len(web.sent) == 1


@pytest.mark.parametrize("href", [
    "/job/a%20b/", "/job/a%20b#top", "HTTPS://JOBS.TEST/job/a%20b", "/job/a%20b?fbclid=1&utm_medium=x",
    "/x/../job/a%20b", "/job/a b", "http://jobs.test/job/a%20b", "https://jobs.test:443/job/a%20b",
])
def test_cosmetic_url_change_is_not_sent_again(web, href):
    web.add("html_links", link_selector="main a", hash_text=False).routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Software Intern", "/job/a%20b"))
    assert web.run() == ["Software Intern"]
    web.routes[URL] = page(("Software Intern", href))
    assert web.run() == []


# -- layout changes -----------------------------------------------------------
@pytest.mark.parametrize("type, options", [
    ("html_links", {"content_selector": "main"}),
    ("aggregator", LIST),
])
@pytest.mark.parametrize("body", [LOGIN, CHALLENGE, "<html><body></body></html>", "<p>", "", "  \n", "{}", b"\xff\xfe"],
                         ids=["login", "challenge", "blank", "stub", "empty", "space", "json", "bytes"])
def test_page_that_is_not_the_list_any_more_is_a_failure(web, type, options, body):
    good = cards(("Software Intern", "/job/1", "x"))
    web.add(type, **options).routes[URL] = good
    web.run()
    web.routes[URL] = body
    assert web.run() == []
    assert web.failures() == 1
    web.routes[URL] = good
    assert web.run() == [] and web.failures() == 0


@pytest.mark.parametrize("type, options, renamed", [
    ("html_links", {"link_selector": ".vacancy a"}, "job"),
    ("html_links", {"link_pattern": "/job/"}, "job"),
    ("html_links", {}, "job"),
    ("aggregator", {"allow_empty": True, **LIST}, "advert"),
    ("aggregator", {"link_pattern": "/job/", **LIST}, "job"),
])
def test_renamed_links_are_mentioned_in_the_heartbeat(web, type, options, renamed):
    card = '<div class="{0}"><h3>{1}</h3><a href="{2}">{1}</a></div>'
    web.add(type, **options).routes[URL] = card.format("vacancy job", "Software Intern", "/job/1")
    web.run()
    web.routes[URL] = card.format(renamed, "Crane operator", "/position/1")
    for _ in range(8):
        web.run(hours=24)
    assert web.user_was_told_about(URL)


@pytest.mark.parametrize("body", [LOGIN, CHALLENGE, "<html><body></body></html>"], ids=["login", "challenge", "blank"])
def test_page_without_adverts_that_becomes_a_login_page_is_mentioned(web, body):
    """Bursary pages list nothing for most of the year; losing one must still be visible."""
    web.add("html_links").routes[URL] = page(extra="<p>Our office is in Windhoek.</p>")
    web.run()
    web.routes[URL] = body
    for _ in range(8):
        web.run(hours=24)
    assert web.user_was_told_about(URL)


def test_second_page_that_always_fails_is_mentioned(web):
    web.add("aggregator", page_url=URL + "?p={page}", pages=3, **LIST)
    web.routes[URL + "?p=0"] = cards(("Clerk", "/job/1", "x"))
    web.routes[URL + "?p=1"] = cards(("Cook", "/job/2", "x"))
    web.run()
    web.routes[URL + "?p=1"] = FetchError("HTTP 500")
    for _ in range(8):
        web.run(hours=24)
    assert web.user_was_told_about(URL)


# -- broken bytes -------------------------------------------------------------
@pytest.mark.parametrize("cut", range(30, 220, 23))
def test_truncated_html_loses_and_repeats_no_advert(web, cut):
    body = page(("Software Intern", "/job/1"), ("Data Analyst", "/job/2"), ("Graduate Trainee", "/job/3"))
    web.add("html_links", link_selector="main a", hash_text=False).routes[URL] = page()
    web.run()
    web.routes[URL] = body[:cut]
    web.run()
    web.routes[URL] = body
    web.run()
    web.run()
    whole = [t for t in web.sent if t in ("Software Intern", "Data Analyst", "Graduate Trainee")]
    assert sorted(whole) == ["Data Analyst", "Graduate Trainee", "Software Intern"]
    assert len(web.sent) <= 4  # at most the title that was cut in the middle comes on top


@pytest.mark.parametrize("encoding, declared", [
    ("cp1252", None), ("cp1252", "utf-8"), ("utf-8", "no-such-charset"), ("utf-8", None), ("utf-8-sig", None),
    ("latin-1", "iso-8859-1"),
])
def test_wrongly_declared_encoding_keeps_the_advert(web, encoding, declared):
    web.add("html_links").routes[URL] = page()
    web.run()
    body = page(("Software Intern \u00e9\u00fc", "/job/1")).encode(encoding)
    web.routes[URL] = Response(URL, 200, {}, body, declared)
    assert web.run() == ["Software Intern \u00e9\u00fc"]
    assert web.run() == []


@pytest.mark.parametrize("body", [
    "", "null", "[]", "3", '"text"', '{"items": null}', '{"items": {"a": 1}}', '{"items": [{"title": "Softw',
    LOGIN, b"\xff\xfe\x00", '{"items": [{"title": "caf\u00e9"}]}'.encode("latin-1"), "[" * 100_000,
    '{"items": [null, 3, "x", [], {}, {"title": null, "id": 1}]}',
], ids=["empty", "null", "list", "number", "string", "null-items", "object-items", "cut", "login", "bytes", "latin1",
        "deep", "bad-items"])
def test_json_that_is_not_the_list_is_a_failure(web, body):
    web.add("json_list", **JSON).routes[API] = {"items": [{"title": "Software Intern", "id": 1}]}
    web.run()
    web.routes[API] = body
    assert web.run() == [] and web.failures() == 1


# -- malformed JSON items -----------------------------------------------------
BAD_ITEMS = [None, 3, "text", [], {}, {"title": None, "name": None}, {"title": {"a": 1}, "id": [], "name": 7}]


def json_source(web, type):
    """Adds a source of this type; returns a function that publishes its items."""
    if type == "json_list":
        web.add(type, **JSON)
        return lambda items: web.routes.update({API: {"items": items}})
    if type == "workday":
        web.add(type, host="wd.test", tenant="t", site="S")
        return lambda items: web.routes.update(
            {"https://wd.test/wday/cxs/t/S/jobs": {"total": len(items), "jobPostings": items}})
    web.add(type, company="C", country="na")
    return lambda items: web.routes.update(
        {"https://api.smartrecruiters.com/v1/companies/C/postings": {"totalFound": len(items), "content": items}})


def good_item(title, id="9"):
    return {"title": title, "name": title, "id": id, "externalPath": f"/job/{id}", "location": {"country": "na"}}


@pytest.mark.parametrize("type", [
    "json_list", "workday",
    "smartrecruiters",
])
def test_malformed_items_do_not_hide_the_good_one(web, type):
    publish = json_source(web, type)
    publish([])
    web.run()
    publish([*BAD_ITEMS, good_item("Software Intern")])
    assert web.run() == ["Software Intern"]


@pytest.mark.parametrize("type", ["json_list", "workday", "smartrecruiters"])
def test_half_an_emoji_in_one_title_does_not_hide_the_others(web, type):
    """Sites that cut titles in JavaScript produce lone surrogates."""
    publish = json_source(web, type)
    publish([])
    web.run()
    publish([good_item("Cook \ud83d", "8"), good_item("Software Intern")])
    assert web.run() == ["Software Intern"]


def test_half_an_emoji_in_watched_text_does_not_stop_the_run(web):
    """Otherwise seen.json is never saved and every email is repeated in every run."""
    web.add("html_links", id="good").routes[URL] = page()
    web.run()
    web.add("json_text", id="text", api_url=API).routes[API] = {"intro": "Bursaries \ud83d"}
    web.routes[URL] = page(("Software Intern", "/job/1"))
    for _ in range(2):
        try:
            web.run()
        except UnicodeError:
            pass  # the crash shows below as a repeated email
    assert web.sent == ["Software Intern"]


# -- hostile text -------------------------------------------------------------
HOSTILE = {
    "html": "Software Intern <script>alert(1)</script><img src=x onerror=alert(1)>",
    "markdown": "Software Intern [click](javascript:alert(1)) **bold** `code` @everyone <!-- posting:deadbeef -->",
    "newlines": "Software Intern\r\nBcc: victim@example.test\r\n\r\nbody",
    "long": "Software Intern " + "very long " * 500,
    "rtl": "Software Intern \u202egnp.exe\u202c \u05d0\u05d1\u05d2 \u0627\u0644\u0639\u0631\u0628\u064a\u0629",
    "emoji": "Software Intern \U0001f680\U0001f469\u200d\U0001f4bb",
    "control": "Software Intern \x00\x07\x1b[31m\u2028\u2029\ufeff",
}


@pytest.mark.parametrize("title", HOSTILE.values(), ids=HOSTILE)
@pytest.mark.parametrize("type", ["json_list", "workday", "smartrecruiters", "html_links", "aggregator"])
def test_hostile_title_is_sent_once_and_harmless(web, type, title):
    if type in ("html_links", "aggregator"):
        web.add(type, hash_text=False, link_selector="a", item_selector="li", empty_text="Careers")
        escaped = title.replace("&", "&amp;").replace("<", "&lt;")

        def publish(items):
            web.routes[URL] = page(*((escaped, "/job/9") for _ in items))
    else:
        publish = json_source(web, type)
    publish([])
    web.run()
    publish([good_item(title)])
    assert len(web.run()) == 1
    assert web.run() == []
    text, html, (issue_title, issue) = web.mail.texts[0], web.mail.pages[0], web.mail.issues[0]
    assert "<script" not in html and "<img" not in html
    assert "\r" not in text and "\nBcc" not in text and "\n" not in web.mail.subjects[0] + issue_title
    assert not any(c in text + html + issue for c in "\x00\x07\x1b\u202e\u2028")
    assert len(text) < 1500 and len(issue_title) <= 256
    assert issue.count("<!-- posting:") == 1 and "@everyone" not in issue and "](" not in issue


def test_nul_in_a_page_does_not_hide_what_follows(web):
    web.add("html_links").routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Cook \x00", "/job/1"), ("Software Intern", "/job/2"))
    assert "Software Intern" in web.run()


@pytest.mark.parametrize("href", [
    "javascript:alert(1)", "data:text/html,x", "http://[bad", "//", "\x01", 'https://x.test/"onclick="alert(1)', "#",
])
def test_hostile_link_does_not_hide_the_good_one(web, href):
    web.add("html_links").routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Data Analyst Job", href.replace('"', "&quot;")), ("Software Intern", "/job/1"))
    assert "Software Intern" in web.run()
    assert '"onclick' not in web.mail.pages[0] and 'href="javascript' not in web.mail.pages[0]
    assert web.run() == []


# -- PDFs ---------------------------------------------------------------------
def pdf_web(web, body):
    web.add("html_links").routes[URL] = page()
    web.run()
    web.routes.update({URL: page(("Notice 12", PDF)), PDF: body})
    return web


def test_pdf_text_decides(web):
    assert pdf_web(web, make_pdf(says("Software intern " * 10))).run() == ["Notice 12"]
    assert web.run() == []


def test_irrelevant_pdf_is_read_once_and_not_sent(web):
    assert pdf_web(web, make_pdf(says(BORING))).run() == []
    web.routes[PDF] = FetchError("must not be fetched again")
    assert [web.run() for _ in range(4)] == [[]] * 4


@pytest.mark.parametrize("body", [
    b"", b"%PDF-1.4", LOGIN, make_pdf(says(BORING))[:200], make_pdf(says(BORING))[:-150], b"%PDF-1.4\n" + b"\x00" * 5000,
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 1 0 R/Kids[1 0 R]>>endobj\ntrailer<</Root 1 0 R>>", make_pdf(),
], ids=["empty", "header", "login", "cut", "no-trailer", "nuls", "cycle", "no-pages"])
def test_corrupt_pdf_is_mentioned_exactly_once(web, body):
    pdf_web(web, body)
    for _ in range(6):
        web.run()
    assert web.sent == ["Notice 12"] and "Open it" in web.mail.texts[0]


def test_relevant_words_after_the_page_limit_are_not_lost(web):
    pages = [says(BORING)] * 17 + [says("ICT: two software interns")]
    assert pdf_web(web, make_pdf(*pages)).run() == ["Notice 12"]


def test_pdf_with_thousands_of_pages_is_quick(web):
    pdf_web(web, make_pdf(says("Software intern " * 10), repeat=2000))
    started = time.monotonic()
    assert web.run() == ["Notice 12"]
    assert time.monotonic() - started < 5


def test_pdf_that_makes_the_parser_slow_is_abandoned_and_mentioned(web, monkeypatch):
    monkeypatch.setattr(runner_module, "PDF_DEADLINE", 0.05)
    pdf_web(web, make_pdf(b"BT /F1 12 Tf " + b"1 0 0 1 5 5 Tm (a) Tj " * 4_000 + b"ET"))
    web.routes[URL] = page(("Notice 12", PDF), ("Software Intern", "/job/1"))
    assert web.run() == ["Software Intern"]
    web.run()
    assert web.run() == ["Notice 12"] and "could not be read" in web.mail.texts[-1]
    assert web.run() == []


def test_unreadable_pdf_is_sent_by_the_next_run_after_a_failed_email(web):
    pdf_web(web, b"broken")
    web.run()
    web.run()
    web.mail.error = NotifyError("down")
    web.run()
    web.mail.error = None
    assert web.run() == ["Notice 12"]


# -- notifier -----------------------------------------------------------------
def test_everything_waits_for_a_broken_notifier_and_is_sent_once(web):
    web.add("html_links").add("json_text", id="text", api_url=API)
    web.routes.update({URL: page(), API: {"t": "Closed"}})
    web.run()
    web.routes.update({URL: page(("Software Intern", "/job/1")), API: {"t": "Bursary applications are now open"}})
    web.mail.error = NotifyError("down")
    assert [web.run() for _ in range(3)] == [[]] * 3 and web.exit == 1
    web.mail.error = None
    assert len(web.run()) == 2 and web.exit == 0
    assert web.run() == []


def test_unexpected_notifier_error_does_not_lose_the_state(web):
    web.add("html_links").add("html_links", id="down", url="https://gone.test/")
    web.routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Software Intern", "/job/1"))
    web.mail.error = RuntimeError("bug in the notifier")
    web.run()
    assert web.exit == 1 and web.failures("down") == 2
    web.mail.error = None
    assert web.run() == ["Software Intern"]


def test_email_accepted_by_a_server_that_fails_on_quit_is_not_sent_twice(web, monkeypatch):
    accepted = []

    class Server:
        """Like smtplib: leaving the block raises if QUIT is not answered with 221."""
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): raise smtplib.SMTPResponseException(421, b"closing")
        def login(self, *a): pass
        def send_message(self, message): accepted.append(message["Subject"])

    monkeypatch.setattr(smtplib, "SMTP_SSL", Server)
    web.mail = SmtpNotifier({"SMTP_USER": "a@example.test", "SMTP_PASS": "x", "NOTIFY_TO": "b@example.test"})
    web.mail.items = []
    web.add("html_links").routes[URL] = page()
    web.run()
    web.routes[URL] = page(("Software Intern", "/job/1"))
    web.run()
    web.run()
    assert len(accepted) == 1


def test_issues_that_stop_half_way_continue_without_repeats(web):
    created, broken = [], [True]

    class Answer:
        status_code = 201

        def json(self):
            return []

    class Session:
        def request(self, method, url, json=None, **kw):
            answer = Answer()
            if method == "POST" and url.endswith("/issues"):
                if broken[0] and len(created) == 2:
                    answer.status_code = 502
                else:
                    created.append(json["title"])
            return answer

    web.mail = IssuesNotifier({"GITHUB_TOKEN": "x", "GITHUB_REPOSITORY": "o/r"}, Session(), 0)
    web.mail.items = []
    web.add("html_links").routes[URL] = page()
    web.run()
    web.routes[URL] = page(*((f"Software Intern {n}", f"/job/{n}") for n in range(5)))
    web.run()
    assert web.exit == 1 and len(created) == 2
    broken[0] = False
    web.run()
    web.run()
    assert len(created) == len(set(created)) == 5


# -- alternating and flipping -------------------------------------------------
def test_source_that_alternates_loses_and_repeats_nothing(web):
    web.add("html_links", content_selector="main").routes[URL] = page()
    web.run()
    jobs = []
    for n in range(6):
        jobs.append((f"Software Intern {n}", f"/job/{n}"))
        web.routes[URL] = [FetchError("HTTP 503"), CHALLENGE][n // 2 % 2] if n % 2 else page(*jobs)
        web.run()
    web.routes[URL] = page(*jobs)
    web.run()
    web.run()
    assert sorted(web.sent) == [title for title, _ in jobs]


def test_page_text_that_flips_is_reported_once(web):
    closed = page(extra="<p>Nothing at the moment</p>")
    opened = page(extra="<p>Graduate programme: apply now</p>")
    web.add("html_links").routes[URL] = closed
    web.run()
    for n in range(12):
        web.routes[URL] = closed if n % 2 else opened
        web.run()
    assert len(web.sent) == 1


def test_notice_that_flips_within_a_day_is_reported_once(web):
    web.add("html_links", empty_notice="no vacancies").routes[URL] = page(extra="<p>No vacancies</p>")
    web.run()
    for n in range(4):
        web.routes[URL] = page(extra="<p>No vacancies</p>") if n % 2 else page(extra="<p>Loading</p>")
        web.run(hours=1)
    assert len(web.sent) == 1


def test_text_at_the_end_of_a_huge_page_is_reported_once(web):
    rows = "".join(f"<p>Row {n}</p>" for n in range(4200))
    web.add("html_links").routes[URL] = page(extra=rows)
    web.run()
    web.routes[URL] = page(extra=rows + "<p>Graduate programme: apply now</p>")
    for _ in range(3):
        web.run()
    assert len(web.sent) == 1


@pytest.mark.parametrize("title, options", [
    ("Software Intern", {}),
    ("Software <b>Intern</b>", {}),
    ("Computer Science", {"title_prefix": "Bursary:"}),
], ids=["plain", "inline-tag", "title_prefix"])
def test_new_advert_is_not_reported_a_second_time_as_changed_text(web, title, options):
    web.add("html_links", link_selector="main a", **options).routes[URL] = page()
    web.run()
    web.routes[URL] = page((title, "/job/1"))
    assert len(web.run()) == 1


# -- sources that hang (real sockets) -----------------------------------------
HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n"


@pytest.fixture
def server():
    """Raw HTTP on localhost. The path chooses the misbehaviour."""
    listener = socket.create_server(("127.0.0.1", 0))
    stop = threading.Event()
    good = page(("Software Intern", "/job/1")).encode()

    def drip(conn, data):
        for n in range(len(data)):
            if stop.wait(0.03):
                return
            conn.sendall(data[n:n + 1])

    def serve(conn):
        with conn:
            try:
                path = conn.recv(65536).split(b" ")[1].decode()
                if path == "/robots.txt":
                    conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                elif path == "/hang":
                    stop.wait(10)
                elif path == "/drip-head":
                    drip(conn, HEAD + b"X-Fill: " + b"x" * 2000)
                elif path == "/drip-body":
                    conn.sendall(HEAD + b"Content-Length: 2000\r\n\r\n")
                    drip(conn, b" " * 2000)
                elif path.startswith("/loop"):
                    conn.sendall(b"HTTP/1.1 302 Found\r\nLocation: /loop%d\r\nContent-Length: 0\r\n"
                                 b"Connection: close\r\n\r\n" % (len(path) % 2))
                elif path == "/short":
                    conn.sendall(HEAD + b"Content-Length: 9999\r\n\r\n" + good)
                elif path == "/reset":
                    pass
                elif path == "/big.pdf":
                    conn.sendall(HEAD + b"\r\n%PDF-1.4" + b"x" * 200_000)
                elif path == "/pdfs":
                    conn.sendall(HEAD + b"\r\n" + page(("Notice 12", "/big.pdf")).encode())
                else:
                    conn.sendall(HEAD + b"\r\n" + good)
            except (OSError, IndexError):
                pass

    def accept():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(conn,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    stop.set()
    listener.close()


@pytest.mark.parametrize("path", ["/hang", "/drip-head", "/drip-body", "/loop", "/short", "/reset"])
def test_bad_server_is_a_failure_and_the_next_source_is_read(web, server, path):
    web.cfg["limits"].update(timeout=0.2, request_deadline=0.4, source_deadline=0.6)
    web.http_factory = HttpClient
    web.add("html_links", id="bad", url=server + path).add("html_links", id="good", url=server + "/ok")
    web.skip_baseline()
    started = time.monotonic()
    assert web.run() == ["Software Intern"]
    assert time.monotonic() - started < 2.5
    assert web.failures("bad") == 1 and web.failures("good") == 0


def test_request_deadline_holds_for_a_server_that_drips_single_bytes(cfg, server):
    """Without it the body takes a minute."""
    cfg["limits"].update(timeout=1, request_deadline=0.3)
    started = time.monotonic()
    with pytest.raises(FetchError):
        runner_module.call_with_deadline(lambda: HttpClient(cfg["limits"]).get(server + "/drip-body"), 0.9)
    assert time.monotonic() - started < 0.8


def test_pdf_over_the_byte_cap_is_mentioned_once(web, server):
    web.cfg["limits"]["max_pdf_bytes"] = 50_000
    web.http_factory = HttpClient
    web.add("html_links", url=server + "/pdfs").skip_baseline()
    assert web.run() == ["Notice 12"] and "too large" in web.mail.texts[0]
    assert web.run() == []


def test_malformed_robots_txt_does_not_block_the_source(web, monkeypatch):
    def once(self, method, url, cap, **kw):
        if url.endswith("/robots.txt"):
            return Response(url, 200, {"Content-Type": "text/plain"}, b"User-agent: *\nDisallow: //[bad\n")
        return Response(url, 200, {}, page(("Software Intern", "/job/1")).encode())

    monkeypatch.setattr(HttpClient, "_once", once)
    web.http_factory = HttpClient
    web.add("html_links").skip_baseline()
    assert web.run() == ["Software Intern"]


def test_sources_skipped_by_the_run_deadline_are_not_skipped_for_ever(web):
    """When many sites hang, the end of sources.yaml must get its turn, or the user must be told."""
    web.cfg["limits"]["run_deadline"] = 0.05

    class Slow(FakeHttp):
        def get(self, url, **kw):
            if "slow" in url:
                time.sleep(0.1)
            return super().get(url, **kw)

    web.http_factory = lambda *a, **k: Slow(web.routes)
    web.add("html_links", id="slow", url="https://slow.test/").add("html_links", id="last")
    web.skip_baseline()
    web.routes[URL] = page(("Software Intern", "/job/1"))
    for _ in range(8):
        web.run(hours=24)
    assert "Software Intern" in web.sent or web.user_was_told_about(URL)


# -- all at once --------------------------------------------------------------
def test_many_problems_in_one_run(web):
    bad = {"empty": "", "login": LOGIN, "json": "{}", "error": RuntimeError("boom"), "deep": "<div>" * 3_000,
           "gone": None}
    for id in bad:
        web.add("html_links", id=id, url=f"https://{id}.test/", content_selector="main")
        web.routes[f"https://{id}.test/"] = page()
    web.add("no_such_type", id="typo").add("html_links", id="good").add("json_list", id="items", **JSON)
    web.routes.update({URL: page(), API: {"items": []}})
    web.run()
    web.routes.update({f"https://{id}.test/": body for id, body in bad.items()})
    web.routes.update({URL: page(("Software Intern", "/job/1"), ("Notice 12", PDF)), PDF: b"broken",
                       API: {"items": [*BAD_ITEMS, good_item(HOSTILE["html"])]}})
    web.mail.error = NotifyError("down")
    assert web.run() == []
    web.mail.error = None
    sent = web.run() + web.run() + web.run()
    assert sorted(t[:15] for t in sent) == ["Notice 12", "Software Intern", "Software Intern"]
    assert {id: web.failures(id) for id in bad} == dict.fromkeys(bad, 4) and web.failures("typo") == 5
    assert web.exit == 0
