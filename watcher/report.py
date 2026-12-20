"""The PDF report: everything that is open now, best chances first."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .details import requirement_lines
from .judge import Judgement
from .models import Posting, Source
from .notify import clean, safe_url

INK, MUTED, LINE = colors.HexColor("#1c2733"), colors.HexColor("#5b6b7b"), colors.HexColor("#d5dce3")
ACCENT, PANEL = colors.HexColor("#0b5394"), colors.HexColor("#f4f7fa")
VERDICT = {"Strong": colors.HexColor("#1b7f3b"), "Fair": colors.HexColor("#b26a00"),
           "Long shot": colors.HexColor("#a4461f"), "Unlikely": colors.HexColor("#7a7f85")}
WIDTH = A4[0] - 32 * mm
MAX_TEXT = 900
OLD_AFTER = 180  # days; an advert without a closing date that was posted earlier is probably over


def _style(name: str, size: float, **kw) -> ParagraphStyle:
    kw.setdefault("textColor", INK)
    return ParagraphStyle(name, fontName=kw.pop("font", "Helvetica"), fontSize=size, leading=size * 1.35, **kw)


TITLE = _style("title", 20, font="Helvetica-Bold")
H2 = _style("h2", 13, font="Helvetica-Bold", textColor=ACCENT, spaceBefore=10, spaceAfter=5)
NAME = _style("name", 11, font="Helvetica-Bold")
BODY = _style("body", 8.8)
SMALL = _style("small", 7.8, textColor=MUTED)
CELL = _style("cell", 8.3)
HEAD = _style("head", 8, font="Helvetica-Bold", textColor=colors.white)
SCORE = _style("score", 15, font="Helvetica-Bold", alignment=TA_CENTER, textColor=colors.white)
SCORE_NOTE = _style("scorenote", 7.5, alignment=TA_CENTER, textColor=colors.white)


@dataclass
class Entry:
    source: Source
    posting: Posting
    is_new: bool = False
    judgement: Judgement | None = None

    @property
    def closes(self) -> date | None:
        return date.fromisoformat(self.posting.closes) if self.posting.closes else None

    def is_over(self, today: date) -> bool:
        if self.closes:
            return self.closes < today
        return bool(self.posting.posted) and (today - date.fromisoformat(self.posting.posted)).days > OLD_AFTER


@dataclass
class ReportData:
    entries: list[Entry]
    now: datetime
    page_changes: list[tuple[Source, str]] = field(default_factory=list)
    failed: list[tuple[Source, str]] = field(default_factory=list)
    manual: list[Source] = field(default_factory=list)
    checked: int = 0
    others: list[Posting] = field(default_factory=list)  # openings that do not match the keywords
    names: dict[str, str] = field(default_factory=dict)  # source id -> employer
    first: bool = False                                  # there is no earlier report to compare with


def split(data: ReportData) -> tuple[list[Entry], list[Entry], list[Entry]]:
    """(worth a card, unlikely, closed), each in reading order."""
    today = data.now.date()
    far = date.max

    def order(e: Entry):
        return (-(e.judgement.score if e.judgement else 0), not e.source.financial, e.closes or far,
                e.source.name.casefold(), e.posting.title.casefold())

    entries = sorted(data.entries, key=order)
    closed = [e for e in entries if e.is_over(today)]
    live = [e for e in entries if not e.is_over(today)]
    return ([e for e in live if not e.judgement or e.judgement.score >= 10],
            [e for e in live if e.judgement and e.judgement.score < 10], closed)


def build_pdf(data: ReportData, path: Path) -> None:
    main, unlikely, closed = split(data)
    today = data.now.date()
    judged = any(e.judgement for e in data.entries)
    story: list = [
        Paragraph("Open opportunities", TITLE), Spacer(1, 3 * mm),
        Paragraph(f"{data.now:%A %d %B %Y, %H:%M} &nbsp;|&nbsp; {len(main) + len(unlikely)} open, "
                  f"{'first report' if data.first else f'{sum(e.is_new for e in main + unlikely)} new since the last report'}"
                  f" &nbsp;|&nbsp; "
                  f"{data.checked - len(data.failed)} of {data.checked} sources read", SMALL),
        Spacer(1, 3 * mm),
    ]
    soon = [e for e in main if e.closes and (e.closes - today).days <= 14]
    if soon:
        soon.sort(key=lambda e: e.closes)
        text = "; ".join(f"<b>{_x(e.posting.title, 70)}</b> ({_x(e.source.name, 40)}), {_days(e.closes, today)}" for e in soon[:6])
        story += [_panel(f"<b>Closing within two weeks:</b> {text}"), Spacer(1, 3 * mm)]
    if judged:
        story += [Paragraph(
            "The interview chance is a rule of thumb, calculated from the text of the advert and your profile. It is not based on "
            "statistics about these employers, and it cannot see how many others apply. Use it to decide where to start, not "
            "whether to apply. Requirements are read automatically: check them in the advert.", SMALL)]
    if main:
        story += [Paragraph("Overview", H2), _overview(main, today, judged), PageBreak(), Paragraph("Details", H2)]
        for number, entry in enumerate(main, start=1):
            story += _card(number, entry, today)
    if unlikely:
        story += [Paragraph("Open, but unlikely to fit", H2), _short_table(unlikely, today, reasons=True)]
    if data.page_changes:
        story.append(Paragraph("Pages that changed since the last report", H2))
        story += [Paragraph(f"{_link(s.url, s.name)}: {_x(text, 500)}", BODY) for s, text in data.page_changes]
    if not main:
        story.append(Paragraph("Nothing that matches your profile is open right now.", BODY))
    if data.others:
        story += [Paragraph("Other openings, outside your keywords", H2),
                  Paragraph("Everything else on the pages that were read. Not judged.", SMALL), Spacer(1, 2 * mm),
                  _others(data)]
    if closed:
        story += [Paragraph("Still online, but closed or probably out of date", H2),
                  Paragraph("Useful for knowing when they usually open. 'Posted' means that no closing date was found and the "
                            "advert is more than six months old.", SMALL), Spacer(1, 2 * mm), _short_table(closed, today)]
    if data.failed or data.manual:
        story.append(Paragraph("Check these yourself", H2))
        rows = [(s, f"Could not be read this time: {error}") for s, error in data.failed]
        rows += [(s, s.note) for s in data.manual]
        story.append(_table(["Source", "Why"], [[Paragraph(_link(s.url, s.name), CELL), Paragraph(_x(why, 220), CELL)]
                                                for s, why in rows], [55 * mm, WIDTH - 55 * mm]))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    SimpleDocTemplate(str(tmp), pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
                      title=f"Open opportunities, {today:%d %B %Y}", author="Namibian job watcher").build(
        story, onFirstPage=_footer, onLaterPages=_footer)
    tmp.replace(path)


# -- parts -------------------------------------------------------------------
def _overview(entries: list[Entry], today: date, judged: bool) -> Table:
    head = ["#", "Opportunity", "Employer", "Closes"] + (["Interview chance"] if judged else [])
    widths = [8 * mm, 0, 42 * mm, 34 * mm] + ([29 * mm] if judged else [])
    widths[1] = WIDTH - sum(widths)
    rows, marks = [], []
    for n, e in enumerate(entries, start=1):
        new = ' <font color="#1b7f3b"><b>NEW</b></font>' if e.is_new else ""
        row = [Paragraph(str(n), CELL),
               Paragraph(f'<a href="#card{n}" color="#0b5394">{_x(e.posting.title, 110)}</a>{new}', CELL),
               Paragraph(_x(e.source.name, 60), CELL), Paragraph(_days(e.closes, today), CELL)]
        if judged:
            row.append(Paragraph(f"<b>{e.judgement.label}</b> {e.judgement.verdict}" if e.judgement else "", CELL))
            if e.judgement:
                marks.append(("LINEBEFORE", (4, n), (4, n), 3, VERDICT[e.judgement.verdict]))
        rows.append(row)
    return _table(head, rows, widths, marks)


def _card(number: int, entry: Entry, today: date) -> list:
    p, j, url = entry.posting, entry.judgement, safe_url(entry.posting.url)
    new = ' <font color="#1b7f3b" size="8">NEW</font>' if entry.is_new else ""
    left = [Paragraph(f'<a name="card{number}"/>{number}. {_link(url, p.title, 200)}{new}', NAME),
            Paragraph(f"<b>{_x(entry.source.name)}</b> &nbsp;|&nbsp; {_x(entry.source.sector)} &nbsp;|&nbsp; "
                      f"{'Closes ' + _days(entry.closes, today) if entry.closes else 'Closing date not stated'}", SMALL)]
    head = [left]
    style = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (0, 0), PANEL),
             ("LEFTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]
    widths = [WIDTH]
    if j:
        head.append([Paragraph(j.label.replace("under ", "&lt;"), SCORE), Paragraph(j.verdict, SCORE_NOTE)])
        style.append(("BACKGROUND", (1, 0), (1, 0), VERDICT[j.verdict]))
        widths = [WIDTH - 26 * mm, 26 * mm]
    parts: list = [Table([head], widths, style=TableStyle(style)), Spacer(1, 1.5 * mm)]

    body: list = []
    if text := _summary(p.description, p.title):
        body.append(Paragraph(_x(text, MAX_TEXT), BODY))
    if p.note:
        body.append(Paragraph(f"<i>{_x(p.note)}</i>", BODY))
    if needs := requirement_lines(p.description):
        body.append(Paragraph("<b>Requirements found</b>", BODY))
        body += [Paragraph(_x(line, 220), BODY, bulletText="\u2022") for line in needs]
    if j:
        judgement = [f"<b>Judgement</b> ({_x(j.level)}, based on {j.basis})"]
        judgement += [f'<font color="#1b7f3b"><b>+</b></font> {_x(r, 220)}' for r in j.plus]
        judgement += [f'<font color="#b3261e"><b>\u2013</b></font> {_x(r, 220)}' for r in j.minus]
        if j.cv:
            judgement.append(f"CV to start from: <b>{_x(j.cv)}</b>")
        body += [Spacer(1, 1.5 * mm), _panel("<br/>".join(judgement))]
    body.append(Paragraph(f'{_link(url, "Open the advert")} &nbsp;|&nbsp; {_link(entry.source.url, "All openings at this source")}', BODY))
    return [KeepTogether(parts + body), Spacer(1, 6 * mm)]


def _others(data: ReportData) -> Table:
    rows = sorted(data.others, key=lambda p: (data.names.get(p.source_id, "").casefold(), p.title.casefold()))
    return _table(["Opening", "Employer"], [[Paragraph(_link(safe_url(p.url), p.title, 130), CELL),
                                             Paragraph(_x(data.names.get(p.source_id, p.source_id), 60), CELL)] for p in rows],
                  [WIDTH - 60 * mm, 60 * mm])


def _short_table(entries: list[Entry], today: date, reasons: bool = False) -> Table:
    rows = [[Paragraph(_link(safe_url(e.posting.url), e.posting.title, 110), CELL), Paragraph(_x(e.source.name, 50), CELL),
             Paragraph(_days(e.closes, today) if e.closes or not e.is_over(today)
                       else f"posted {date.fromisoformat(e.posting.posted):%b %Y}", CELL)]
            + ([Paragraph(_x("; ".join(e.judgement.minus[:2]), 180), CELL)] if reasons else []) for e in entries]
    widths = [0, 40 * mm, 34 * mm] + ([48 * mm] if reasons else [])
    widths[0] = WIDTH - sum(widths)
    return _table(["Opportunity", "Employer", "Closes"] + (["Main obstacles"] if reasons else []), rows, widths)


def _table(head: list[str], rows: list, widths: list[float], extra: list = ()) -> Table:
    return Table([[Paragraph(h, HEAD) for h in head], *rows], widths, repeatRows=1, style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PANEL]), ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), *extra]))


def _panel(markup: str) -> Table:
    return Table([[Paragraph(markup, BODY)]], [WIDTH], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PANEL), ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(16 * mm, 9 * mm, "Namibian job watcher")
    canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc.page}")
    canvas.restoreState()


# -- text --------------------------------------------------------------------
def printable(text: str) -> str:
    """Only characters the built-in PDF fonts have."""
    text = unicodedata.normalize("NFKC", (text or "").replace("\u2026", "\x00")).replace("\x00", "\u2026")
    out = []
    for char in text:
        try:
            char.encode("cp1252")
            out.append(char)
        except UnicodeEncodeError:
            base = unicodedata.normalize("NFD", char)[0]
            out.append(base if base.isascii() else "\u2022" if unicodedata.category(char) in ("So", "Co") else "?")
    return "".join(out)


def _x(text: str, limit: int = 300) -> str:
    return escape(printable(clean(text, limit)))


def _link(url: str, text: str, limit: int = 120) -> str:
    url = safe_url(url)
    return f"<a href={quoteattr(url)} color=\"#0b5394\"><u>{_x(text, limit)}</u></a>" if url else _x(text, limit)


def _days(closes: date | None, today: date) -> str:
    if not closes:
        return "not stated"
    left = (closes - today).days
    when = f"{closes.day} {closes:%b %Y}"
    return when if left < 0 else f"{when} ({'today' if not left else 'tomorrow' if left == 1 else f'{left} days'})"


def _summary(description: str, title: str) -> str:
    """The advert as running text: lines without end punctuation are joined with semicolons."""
    out, single = "", False
    for line in description.splitlines():
        line = line.strip(" \u2022\u00b7*")
        if not line or re.sub(r"\W", "", line).casefold() == re.sub(r"\W", "", title).casefold():
            continue
        together = out and (out[-1] in ".:;,!?/&-(" or line[0].islower() or (" " not in line and single))
        out += line if not out else (" " if together else "; ") + line
        single = " " not in line
        if len(out) > MAX_TEXT:
            break
    return out
