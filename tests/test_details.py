import logging

import pytest

from fetchers import FetchContext
from watcher.details import closing_date, describe, facts, posted_date, requirement_lines
from watcher.httpclient import FetchError
from watcher.models import Posting, Source


@pytest.mark.parametrize("text, expected", [
    ("Closing date: 7th August, 2026", "2026-08-07"),
    ("Apply by:\n24 December 2026", "2026-12-24"),
    ("DEADLINE is January 5, 2027", "2027-01-05"),
    ("Closing: 2027-01-08", "2027-01-08"),
    ("apply before 15/01/2027", "2027-01-15"),
    ("Internship Period: 01 October 2026 until 30 September 2027. Closing date: 7 August 2026", "2026-08-07"),
    ("Internship from 1 October 2026 until 30 September 2027", ""),
    ("Closing date: 45 January 2027", ""),
    ("", ""),
])
def test_closing_date(text, expected):
    assert closing_date(text) == expected


@pytest.mark.parametrize("text, years", [
    ("0\u20133 years\u2019 experience in an IT environment", 0),
    ("5\u20117 years' experience in data mining", 5),
    ("Minimum 10 years\u2019 experience in a technical IT role, of which 5 years\u2019 experience", 10),
    ("RELEVANT EXPERIENCE\n0\u20133 years\u2019 experience in an IT centre", 0),
    ("Experience:\n5-7 years' experience in data", 5),
    ("2+ years of relevant experience", 2),
    ("In 3rd or 4th year of study", 0),
])
def test_years_of_experience(text, years):
    assert facts(text).years == years


def test_other_facts():
    found = facts("Namibian citizen\nAge between 22 to 30\nIn 3rd year\nAcademic average of 75% or higher")
    assert (found.min_average, found.age_min, found.age_max, found.citizens_only) == (75, 22, 30, True)
    assert facts("25\nyears\nor\nyounger").age_max == 25
    assert facts("items: 65% and above academic average").min_average == 65


def test_requirements_join_a_label_and_its_value():
    assert requirement_lines("Minimum Qualification:\nDegree in IT\nMinimum requirements\nQualifications:") == ["Minimum Qualification: Degree in IT"]


def test_posted_date():
    assert posted_date(Posting("s", "IT Intern", "https://x.na/wp-content/uploads/2025/03/a.pdf")) == "2025-03-01"
    assert posted_date(Posting("s", "Scheme 2025", "https://x.na/a")) == "2025-12-31"
    assert posted_date(Posting("s", "Intern", "https://x.na/a")) == ""


class Page:
    def __init__(self, html="", data=None, error=None):
        self.html, self.data, self.error, self.urls = html, data, error, []

    def get(self, url, **kwargs):
        self.urls.append(url)
        if self.error:
            raise FetchError(self.error)
        data, html = self.data, self.html

        class Response:
            text, content, headers, status_code = html, html.encode(), {"Content-Type": "text/html"}, 200
            encoding = apparent_encoding = "utf-8"

            def json(self):
                return data
        response = Response()
        response.url = url
        return response


def make(http, type_="html_links", **options):
    source = Source("s", "S", "https://x.na/jobs", type_, options=options)
    return source, FetchContext(http=http, limits={}, log=logging.getLogger("test"))


def test_describe_smartrecruiters():
    http = Page(data={"jobAd": {"sections": {"companyDescription": {"text": "About us"},
                                             "jobDescription": {"text": "<p>Write Java</p>"}}}})
    posting = Posting("s", "Dev", "https://jobs.smartrecruiters.com/Co/123")
    describe(posting, *make(http, "smartrecruiters", company="Co"))
    assert posting.description == "Write Java" and posting.full_advert
    assert http.urls == ["https://api.smartrecruiters.com/v1/companies/Co/postings/123"]


def test_describe_failure_falls_back_to_the_snippet():
    posting = Posting("s", "Dev", "https://x.na/jobs/1", "Closing date: 3 May 2027")
    describe(posting, *make(Page(error="HTTP 500")))
    assert (posting.description, posting.full_advert, posting.closes) == ("Closing date: 3 May 2027", False, "2027-05-03")
