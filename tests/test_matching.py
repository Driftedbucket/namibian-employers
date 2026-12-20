import pytest

from watcher.matching import KeywordSet, Matcher
from watcher.models import Posting


def post(title, snippet="", pdf="", kind="listing"):
    return Posting("s", title, "https://x.test/1", snippet, pdf_text=pdf, kind=kind)


@pytest.mark.parametrize("title", [
    "Software Developer Intern", "Graduate Programme 2027", "Bursaries for 2027", "ICT Officer",
    "IT Technician", "Cybersecurity Analyst", "Cyber-security trainee", "WIL opportunities",
    "BACK END ENGINEER", "Machine-Learning Engineer", "Internships", "Data Scientist",
])
def test_relevant_titles(cfg, title):
    assert Matcher(cfg).is_relevant(post(title))


@pytest.mark.parametrize("title", [
    "Internal Auditor", "International Trade Officer", "Submit it now", "Branch Manager",
    "Marketing Intern", "HR Graduate Trainee", "Maintenance Planner", "Tender: supply of chairs",
    "Wilderness Guide", "Database Wizardry Candidate",
])
def test_irrelevant_titles(cfg, title):
    assert not Matcher(cfg).is_relevant(post(title))


def test_tech_in_title_beats_exclude(cfg):
    assert Matcher(cfg).is_relevant(post("Interns: Marketing, HR and ICT"))


def test_exclude_is_not_applied_to_the_body(cfg):
    assert Matcher(cfg).is_relevant(post("Vacancy 12/2027", "Software developer. Send CV to Human Resources"))


def test_pdf_text_needs_two_distinct_keywords(cfg):
    matcher = Matcher(cfg)
    assert not matcher.is_relevant(post("Vacancy", pdf="Our systems and systems"))
    assert matcher.is_relevant(post("Vacancy", pdf="Intern wanted: software"))


def test_page_change_signal(cfg):
    matcher = Matcher(cfg)
    assert matcher.is_relevant(post("", "Applications are now open", kind="page-change"))
    assert not matcher.is_relevant(post("", "Branch opening hours", kind="page-change"))


def test_keyword_special_characters_are_literal():
    assert KeywordSet(["C++", "node.js"]).found("C++ and node.js") == ["C++", "node.js"]
    assert not KeywordSet(["node.js"]).found("nodexjs")
