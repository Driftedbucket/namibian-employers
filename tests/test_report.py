from datetime import datetime, timezone

import pytest
from pypdf import PdfReader

import watch
from watcher.judge import Judgement
from watcher.models import Posting, Source
from watcher.report import Entry, ReportData, build_pdf, printable, split
from watcher.runner import Runner
from watcher.state import State

NOW = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
SOURCE = Source("s", "A & B <Bank>", "https://b.na/jobs", "html_links", sector="Banking")


def entry(title, score=50, closes="", url="https://b.na/1", **kw):
    posting = Posting("s", title, url, closes=closes, **kw)
    return Entry(SOURCE, posting, judgement=Judgement(score, "internship", ["fits <b>well"], ["far & away"], "full advert", "cv.pdf"))


def text_and_links(path):
    pages = PdfReader(path).pages
    links = [a.get_object()["/A"]["/URI"] for p in pages for a in p.get("/Annots") or [] if "/URI" in a.get_object().get("/A", {})]
    return " ".join(" ".join(p.extract_text() for p in pages).split()), links


def test_split_by_chance_and_date():
    entries = [entry("low", 3), entry("mid", 30), entry("top", 55), entry("closed", 55, "2026-12-19"),
               entry("today", 40, "2026-12-20"), entry("old", 55, posted="2025-03-01"),
               entry("old but open", 20, "2027-01-01", posted="2025-03-01")]
    main, unlikely, closed = ([e.posting.title for e in part] for part in split(ReportData(entries, NOW)))
    assert main == ["top", "today", "mid", "old but open"]
    assert unlikely == ["low"]
    assert sorted(closed) == ["closed", "old"]


def test_pdf_has_text_links_and_judgement(tmp_path):
    data = ReportData([entry("Dev <i>& intern \U0001f600", description="Build </b> things\nMinimum average: 60%", closes="2026-12-31")], NOW,
                      [(SOURCE, "new line")], [(SOURCE, "HTTP 500")], [], 2,
                      [Posting("s", "Cleaner", "https://b.na/2")], {"s": "B"})
    build_pdf(data, tmp_path / "new" / "r.pdf")
    text, links = text_and_links(tmp_path / "new" / "r.pdf")
    for part in ("Dev <i>& intern", "50%", "Build </b> things", "far & away", "cv.pdf", "Cleaner", "HTTP 500", "31 Dec 2026 (11 days)"):
        assert part in text
    assert {"https://b.na/1", "https://b.na/2", "https://b.na/jobs"} <= set(links)


def test_dangerous_links_are_not_clickable(tmp_path):
    build_pdf(ReportData([entry("Dev", url="javascript:alert(1)")], NOW), tmp_path / "r.pdf")
    assert not any(link.startswith("javascript") for link in text_and_links(tmp_path / "r.pdf")[1])


def test_empty_and_huge_reports(tmp_path):
    build_pdf(ReportData([], NOW), tmp_path / "a.pdf")
    assert "Nothing that matches" in text_and_links(tmp_path / "a.pdf")[0]
    long = entry("word " * 100, description="\n".join("must have a degree " * 60 for _ in range(50)))
    long.judgement.minus = ["reason " * 100] * 12
    build_pdf(ReportData([long], NOW), tmp_path / "b.pdf")


def test_printable():
    assert printable("\u2713 caf\u00e9 \u2013 \u0101") == "\u2022 caf\u00e9 \u2013 a"


@pytest.fixture
def runner(tmp_path, monkeypatch, cfg):
    """Runs one fake source in report mode and returns what was reported."""
    postings = [Posting("s", "Software Intern", "https://b.na/1", "Java"), Posting("s", "Cleaner", "https://b.na/2")]
    monkeypatch.setattr("watcher.runner.get_fetcher", lambda _: lambda source, ctx: [Posting(p.source_id, p.title, p.url, p.snippet) for p in postings])
    monkeypatch.setattr("watcher.runner.describe", lambda p, s, c: None)
    path, reports = tmp_path / "seen.json", []

    def run(report=reports.append, **kw):
        Runner([SOURCE], cfg, State.load(path), None, state_path=path, report=report, **kw).run()
        return reports[-1] if reports else None
    run.postings, run.path = postings, path
    return run


def test_every_run_reports_everything(runner):
    first = runner()
    assert first.first and [e.posting.title for e in first.entries] == ["Software Intern"]
    assert [p.title for p in first.others] == ["Cleaner"] and not first.entries[0].is_new
    runner.postings.append(Posting("s", "Data Intern", "https://b.na/3"))
    second = runner()
    assert not second.first and {e.posting.title: e.is_new for e in second.entries} == {"Software Intern": False, "Data Intern": True}


def test_nothing_is_seen_if_the_report_fails(runner):
    def fail(_):
        raise OSError("disk full")
    runner(report=fail)
    assert not runner.path.exists()


def test_open_pdf_does_not_lose_the_report(tmp_path, monkeypatch, capsys):
    calls = []

    def build(data, path):
        calls.append(path)
        if len(calls) == 1:
            raise PermissionError
    monkeypatch.setattr(watch, "build_pdf", build)
    watch.write_report(ReportData([], NOW), tmp_path / "r.pdf")
    assert calls[1].name == "r-120000.pdf" and "r-120000.pdf" in capsys.readouterr().out
