import sys
import time
import types
from datetime import datetime, timedelta, timezone

import pytest

from watcher.httpclient import FetchError, TooLarge
from watcher.models import Posting
from watcher.notify import NotifyError
from watcher.runner import Runner
from watcher.state import State

TUESDAY = datetime(2027, 1, 5, 8, tzinfo=timezone.utc)


class Recorder:
    def __init__(self):
        self.digests, self.heartbeats, self.fail = [], [], False

    def send_digest(self, items, failing):
        if self.fail:
            raise NotifyError("down")
        self.digests.append(([i.posting for i in items], failing))
        return {i.posting.key for i in items}

    def send_heartbeat(self, health):
        self.heartbeats.append(health)


class World:
    """A fake set of sites: id -> list of postings, or an exception, or a callable."""

    def __init__(self, cfg, tmp_path, make_source):
        self.cfg, self.path, self.make_source = cfg, tmp_path / "seen.json", make_source
        self.sites, self.lines, self.mail, self.now, self.meta = {}, {}, Recorder(), TUESDAY, {}

    def fetch(self, source, ctx):
        answer = self.sites[source.id]
        if callable(answer):
            answer = answer()
        if isinstance(answer, Exception):
            raise answer
        ctx.page_lines = self.lines.get(source.id)
        return [Posting(source.id, *args) for args in answer]

    def run(self, **kw):
        sources = [self.make_source(id, **self.meta.get(id, {})) for id in self.sites]
        runner = Runner(sources, self.cfg, State.load(self.path), self.mail, state_path=self.path,
                        now=self.now, http_factory=lambda *a, **k: None, out=lambda s: None, **kw)
        return runner.run()

    @property
    def sent(self):
        return [p.title for posts, _ in self.mail.digests for p in posts]


@pytest.fixture
def world(cfg, tmp_path, make_source, monkeypatch):
    w = World(cfg, tmp_path, make_source)
    monkeypatch.setitem(sys.modules, "fetchers.fake", types.SimpleNamespace(fetch=w.fetch))
    return w


OLD = ("Software Intern", "https://x.test/1")
NEW = ("Data Analyst Graduate", "https://x.test/2")


def test_first_run_sends_nothing_and_second_run_sends_only_new(world):
    world.sites["a"] = [OLD]
    assert world.run() == 0
    assert world.mail.digests == [] and world.mail.heartbeats == []
    assert len(State.load(world.path).postings) == 1
    world.sites["a"] = [OLD, NEW, NEW]
    world.run()
    world.run()
    assert world.sent == ["Data Analyst Graduate"]


def test_seed_flag_never_sends(world):
    world.sites["a"] = [OLD]
    world.run()
    world.sites["a"] = [OLD, NEW]
    world.run(seed=True)
    world.run()
    assert world.sent == []


def test_source_that_first_works_later_is_baselined_silently(world):
    world.sites.update(a=[OLD], b=FetchError("down"))
    world.run()
    world.sites["b"] = [OLD, NEW]
    world.run()
    assert world.sent == []
    world.sites["b"] = [OLD, NEW, ("Bursary", "https://x.test/3")]
    world.run()
    assert world.sent == ["Bursary"]


def test_irrelevant_posting_is_remembered_but_not_sent(world):
    world.sites["a"] = []
    world.run()
    world.sites["a"] = [("Branch Manager", "https://x.test/9")]
    world.run()
    assert world.sent == [] and len(State.load(world.path).postings) == 1


def test_one_bad_source_does_not_stop_the_others(world):
    world.sites.update(a=[], bad=[], c=[])
    world.run()
    world.sites.update(a=[OLD], bad=RuntimeError("boom"), c=[NEW])
    assert world.run() == 0
    assert sorted(world.sent) == sorted([OLD[0], NEW[0]])


def test_hanging_source_is_abandoned(world):
    world.cfg["limits"]["source_deadline"] = 0.2
    world.sites.update(hang=lambda: time.sleep(5) or [], b=[OLD])
    started = time.monotonic()
    assert world.run() == 0
    assert time.monotonic() - started < 3
    assert State.load(world.path).sources["hang"]["failures"] == 1


def test_failed_email_is_retried_next_run(world):
    world.sites["a"] = []
    world.run()
    world.sites["a"] = [OLD]
    world.mail.fail = True
    assert world.run() == 1
    world.mail.fail = False
    assert world.run() == 0
    assert world.sent == [OLD[0]]


def test_failing_section_after_three_failures_and_reset(world):
    world.sites.update(a=[], b=FetchError("down"))
    for _ in range(3):
        world.run()
    assert world.mail.digests == []  # failures alone never send a digest
    world.sites["a"] = [OLD]
    world.run()
    assert "Page: https://example.test/jobs" in world.mail.digests[0][1][0]
    world.sites.update(a=[OLD, NEW], b=[])
    world.run()
    assert world.mail.digests[1][1] == []


def test_dry_run_changes_nothing(world):
    world.sites["a"] = [OLD]
    world.run(dry_run=True)
    assert not world.path.exists()
    world.run()
    before = world.path.read_bytes()
    world.sites["a"] = [OLD, NEW]
    world.run(dry_run=True)
    assert world.path.read_bytes() == before


def test_unchanged_run_leaves_the_state_file_identical(world):
    world.sites["a"] = [OLD]
    world.lines["a"] = ["hello"]
    world.run()
    before = world.path.read_bytes()
    world.now += timedelta(hours=6)
    world.run()
    assert world.path.read_bytes() == before


def test_weekly_heartbeat_once_from_monday(world):
    world.sites["a"] = [OLD]
    world.run()
    for hours in range(0, 24 * 14, 6):
        world.now = TUESDAY + timedelta(hours=hours)
        world.run()
    assert len(world.mail.heartbeats) == 2
    assert world.mail.heartbeats[0].checked == 1


def test_page_text_change_is_reported_once(world):
    world.sites["a"] = []
    world.lines["a"] = ["Careers", "Applications closed"]
    world.run()
    world.lines["a"] = ["Careers", "Applications are now open", "Opening hours 8-5"]
    world.mail.fail = True
    world.run()
    world.mail.fail = False
    world.run()
    world.run()
    posts = [p for batch, _ in world.mail.digests for p in batch]
    assert [p.snippet for p in posts] == ["Applications are now open"]


def test_page_line_that_repeats_a_posting_title_is_not_reported_twice(world):
    world.sites["a"], world.lines["a"] = [], ["Careers"]
    world.run()
    world.sites["a"], world.lines["a"] = [OLD], ["Careers", OLD[0]]
    world.run()
    assert world.sent == [OLD[0]]


def pdf_world(world, monkeypatch, reader):
    monkeypatch.setattr("fetchers.pdf.read_pdf", reader)
    world.sites["a"] = []
    world.run()


def test_pdf_text_decides_relevance(world, monkeypatch):
    texts = {"https://x.test/1.pdf": "Intern, software " * 9, "https://x.test/2.pdf": "Crane operator " * 9}
    pdf_world(world, monkeypatch, lambda url, ctx: texts[url])
    world.sites["a"] = [("Vacancy 1", "https://x.test/1.pdf"), ("Vacancy 2", "https://x.test/2.pdf")]
    world.run()
    world.run()
    assert world.sent == ["Vacancy 1"]


@pytest.mark.parametrize("reader", [lambda url, ctx: " 3 ", lambda url, ctx: (_ for _ in ()).throw(TooLarge("big"))])
def test_unreadable_pdf_is_sent_with_a_note(world, monkeypatch, reader):
    pdf_world(world, monkeypatch, reader)
    world.sites["a"] = [("Vacancy 1", "https://x.test/1.pdf"), ("Tender 5", "https://x.test/t.pdf")]
    world.run()
    world.run()
    assert world.sent == ["Vacancy 1"]
    assert "Open it" in world.mail.digests[0][0][0].note


def test_pdf_download_error_is_retried_then_sent(world, monkeypatch):
    calls = []
    pdf_world(world, monkeypatch, lambda url, ctx: calls.append(url) or (_ for _ in ()).throw(FetchError("x")))
    world.sites["a"] = [("Vacancy 1", "https://x.test/1.pdf")]
    world.run()
    world.run()
    assert world.sent == []
    world.run()
    world.run()
    assert world.sent == ["Vacancy 1"] and len(calls) == 3


def test_pdfs_over_the_cap_wait_for_the_next_run(world, monkeypatch):
    world.cfg["limits"]["max_pdfs_per_source"] = 2
    pdf_world(world, monkeypatch, lambda url, ctx: "software intern " * 9)
    world.sites["a"] = [(f"Vacancy {i}", f"https://x.test/{i}.pdf") for i in range(3)]
    world.run()
    assert len(world.sent) == 2
    world.run()
    assert sorted(world.sent) == ["Vacancy 0", "Vacancy 1", "Vacancy 2"]


def test_vanished_empty_notice_is_reported_once(world):
    world.meta["a"] = {"empty_notice": "no jobs available"}
    world.sites["a"], world.lines["a"] = [], ["Jobs", "There are currently No jobs available."]
    world.run()
    world.lines["a"] = ["Jobs"]
    world.run()
    world.run()
    assert len(world.sent) == 1 and "is gone" in world.mail.digests[0][0][0].snippet
