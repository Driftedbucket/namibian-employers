"""Reads the full advert behind a posting, and the hard facts in it."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from bs4 import BeautifulSoup

from fetchers import FetchContext
from fetchers._html import parse, visible_lines

from .httpclient import FetchError
from .models import Posting, Source, normalise_title

MAX_DESCRIPTION = 12_000
_WIDGETS = "#comments, #respond, .comments-area, [class*=post-nav], [class*=navigation]"
_CHROME = ("nav", "header", "footer", "aside", "button", "select")
_NOISE = re.compile(
    r"(skip to (main )?content|apply( now)?|login & apply|log-?in|sign in|share( this)?( job)?|please wait\W*|back"
    r"|start apply with \w+|home|menu|search|print|download|view details & apply|join talent community|section-\w+)$", re.I)
_END = re.compile(r"(leave a reply|similar|related|other|more) (jobs|vacancies|positions|posts)\b|share this (job|post)", re.I)


# -- description -------------------------------------------------------------
def describe(posting: Posting, source: Source, ctx: FetchContext) -> None:
    """Fills posting.description, from the advert itself if it can be read and
    from the list otherwise. Never raises FetchError: a title is better than nothing."""
    text = posting.pdf_text
    if not text and not posting.description and source.options.get("details", True):
        try:
            text = _read(posting, source, ctx)
        except FetchError as exc:
            ctx.log.info("no details for %s: %s", posting.url, exc)
    if text:
        posting.description, posting.full_advert = text[:MAX_DESCRIPTION], True
    posting.description = posting.description or posting.snippet
    posting.closes = posting.closes or closing_date(posting.description) or closing_date(posting.snippet)
    posting.posted = posting.posted or posted_date(posting)


def _read(posting: Posting, source: Source, ctx: FetchContext) -> str:
    if source.type == "smartrecruiters":
        job_id = posting.url.rsplit("/", 1)[-1]
        data = ctx.http.get(
            f"https://api.smartrecruiters.com/v1/companies/{source.options['company']}/postings/{job_id}").json()
        sections = ((data.get("jobAd") or {}).get("sections") or {}) if isinstance(data, dict) else {}
        wanted = ("jobDescription", "qualifications", "additionalInformation")
        return "\n".join(html_text((sections.get(name) or {}).get("text") or "") for name in wanted).strip()
    if source.type == "workday":
        o = source.options
        path = posting.url.split(f"/{o['site']}", 1)[-1]
        data = ctx.http.get(f"https://{o['host']}/wday/cxs/{o['tenant']}/{o['site']}{path}",
                            headers={"Accept": "application/json"}).json()
        info = data.get("jobPostingInfo") if isinstance(data, dict) else None
        return html_text((info or {}).get("jobDescription") or "")
    if source.type == "json_list" or "ref=" in posting.url or posting.url == source.url:
        return ""  # the list already has all there is, or the advert has no page of its own
    return _main_text(parse(ctx.http.get(posting.url)), posting.title)


def html_text(markup: str) -> str:
    return "\n".join(visible_lines(BeautifulSoup(markup, "lxml")))


def _main_text(soup: BeautifulSoup, title: str) -> str:
    for tag in [*soup(_CHROME), *soup.select(_WIDGETS)]:
        if not tag.decomposed and tag.name not in ("html", "body", "main"):
            tag.decompose()
    root = max(soup.select("main, [role=main]"), key=lambda t: len(t.get_text()), default=None)
    if root is None or len(root.get_text(strip=True)) < 200:
        root = soup.body or soup
    lines = visible_lines(root)
    wanted = normalise_title(title)
    if "[featured_image]" in lines:  # WordPress Download Manager: file data, then the text
        posted = [line for line in lines[:lines.index("[featured_image]")] if any_date(line)][:1]
        lines = posted + (lines[lines.index("Last Updated") + 1:] if "Last Updated" in lines else [])
    starts = [n for n, line in enumerate(lines) if normalise_title(line) == wanted]
    if starts and starts[0] > 1:
        lines = lines[starts[0] + 1:]
    kept = []
    for line in lines:
        if _END.match(line):
            break
        if not _NOISE.match(line):
            kept.append(line)
    return "\n".join(kept)


# -- dates -------------------------------------------------------------------
_MONTHS = {m: n for n, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
_DATE = re.compile(
    r"(?P<d>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(?P<y>20\d\d)"
    r"|(?P<mon2>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<y2>20\d\d)"
    r"|(?P<y3>20\d\d)[-/.](?P<m3>\d{1,2})[-/.](?P<d3>\d{1,2})"
    r"|(?P<d4>\d{1,2})[-/.](?P<m4>\d{1,2})[-/.](?P<y4>20\d\d)", re.I)
_CLOSING = (
    re.compile(r"clos(?:ing|es?|ed)\b|deadline|apply by|applications? (?:are )?due|due date", re.I),
    re.compile(r"no later than|not later than|on or before|\bbefore\b", re.I),  # only if there is nothing clearer
)


def closing_date(text: str) -> str:
    """The ISO date that follows a word such as "closing" or "deadline", or ""."""
    for words in _CLOSING:
        for word in words.finditer(text or ""):
            if match := _DATE.search(text, word.end(), word.end() + 90):
                if found := _iso(match):
                    return found
    return ""


def posted_date(posting: Posting) -> str:
    """From the upload folder of WordPress, a date that opens the text, or a year in the title."""
    if match := re.search(r"/uploads/(20\d\d)/(0[1-9]|1[0-2])/", posting.url):
        return f"{match[1]}-{match[2]}-01"
    first_line = posting.description.split("\n", 1)[0]
    if len(first_line) < 25 and (found := any_date(first_line)):
        return found
    years = re.findall(r"\b20[2-4]\d\b", posting.title)
    return f"{max(years)}-12-31" if years else ""


def any_date(text: str) -> str:
    match = _DATE.search(text or "")
    return _iso(match) if match else ""


def _iso(match: re.Match) -> str:
    g = match.groupdict()
    year = g["y"] or g["y2"] or g["y3"] or g["y4"]
    month = _MONTHS[(g["mon"] or g["mon2"]).lower()] if (g["mon"] or g["mon2"]) else int(g["m3"] or g["m4"])
    day = g["d"] or g["d2"] or g["d3"] or g["d4"]
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return ""


# -- requirements ------------------------------------------------------------
@dataclass
class Facts:
    min_average: int = 0
    age_min: int = 0
    age_max: int = 0
    years: int = 0  # of work experience
    citizens_only: bool = False
    school_leavers: bool = False
    postgraduate: bool = False


_AVERAGE = re.compile(
    r"(?:average|aggregate|academic|minimum of|at least|marks?)\W+(?:[\w']+\W+){0,6}?(\d{2})\s?%"
    r"|(\d{2})\s?%\W+(?:[\w']+\W+){0,5}?(?:average|aggregate|marks?)", re.I)
_YEARS = re.compile(
    r"(?<![-\u2010-\u2015\d])(\d{1,2})\)?\s*(?:(?:[-\u2010-\u2015]|to)\s*\d{1,2}\)?)?\s*\+?\s*years?['\u2019]?\W+(?:[\w'/&-]+\W+){0,6}?experience"
    r"|experience\W+(?:\w+\W+){0,4}?(?<![-\u2010-\u2015\d])(\d{1,2})\)?\s*(?:(?:[-\u2010-\u2015]|to)\s*\d{1,2}\)?)?"
    r"\s*\+?\s*years?\b", re.I)
_AGE_RANGE = re.compile(r"\bage[ds]?\W+(?:[a-z]+\W+){0,3}?(\d{2})\W+(?:and|to|years|-|\u2013)?\W*(?:and|to)?\W*(\d{2})\b"
                        r"|\bbetween\W+(\d{2})\W+(?:and|to|-|\u2013)\W+(\d{2})\W+years\b(?! (?:of )?experience)", re.I)
_AGE_MAX = re.compile(r"(?:not older than|not be older than|under the age of|below the age of|maximum age(?: of|:)?)\W+(\d{2})"
                      r"|\b(\d{2})\W+years?\W+(?:of age\W+)?or younger", re.I)


def facts(text: str) -> Facts:
    text = " ".join(text.split())
    found = Facts()
    averages = [int(a or b) for a, b in _AVERAGE.findall(text)]
    found.min_average = min((a for a in averages if 50 <= a <= 95), default=0)
    years = [int(a or b) for a, b in _YEARS.findall(text)]
    found.years = max((y for y in years if 1 <= y <= 15), default=0)
    if match := _AGE_RANGE.search(text):
        low, high = (int(g) for g in match.groups() if g)
        if 15 <= low < high <= 60:
            found.age_min, found.age_max = low, high
    if not found.age_max and (match := _AGE_MAX.search(text)):
        found.age_max = int(match[1] or match[2])
    found.citizens_only = bool(re.search(r"namibian\W+(?:citizen|national)|citizenship|citizens? of namibia", text, re.I))
    found.school_leavers = bool(re.search(r"school[- ]leavers?|grade 12 learners?", text, re.I)) and not re.search(
        r"any year of study|3rd|third|final[- ]year|degree", text, re.I)
    found.postgraduate = bool(re.search(r"\b(?:master'?\u2019?s|phd|doctora\w+|honours|post-?graduate)\b", text, re.I))
    return found


_REQUIREMENT = re.compile(
    r"\bminimum\b|\baverage\b|\d\s?%|\byears?\b.*\bexperience|\bexperience\b.*\byears?\b|\bdegree\b|\bdiploma\b|\bbachelor"
    r"|\bcitizen|\bage\b|\bqualification|\byear of study|\bfinal[- ]year|\bmust (?:be|have)\b|\bproficien|\bNQF\b", re.I)


_HEADING = re.compile(r"(minimum |key |relevant )?(requirements?|qualifications?|experience)( and experience)?$", re.I)


def requirement_lines(text: str, limit: int = 5) -> list[str]:
    """Sentences of the advert that state a requirement."""
    text = re.sub(r":[ \t]*\n", ": ", text)  # a label and its value
    parts = (p.strip(" -\u2022\u00b7*;") for line in text.splitlines() for p in re.split(r"(?<=[.;])\s+", line))
    wanted = [p for p in parts if 12 <= len(p) and not p.endswith(":") and not _HEADING.match(p) and _REQUIREMENT.search(p)]
    return [p if len(p) <= 220 else p[:219].rstrip() + "\u2026" for p in dict.fromkeys(wanted)][:limit]
