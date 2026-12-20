from datetime import date
from pathlib import Path

import pytest

from watcher.config import ConfigError
from watcher.judge import CEILING, Profile, judge, level_of
from watcher.matching import Matcher
from watcher.models import Posting, Source

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 20)
BANK = Source("b", "A Bank", "https://b.na", "html_links", sector="Banking")


@pytest.fixture
def run(cfg):
    profile = Profile.load(ROOT / "profile.example.yaml")
    matcher = Matcher(cfg)

    def call(title, description=""):
        return judge(Posting("b", title, "https://b.na/1", description=description, full_advert=True), BANK, profile, matcher, TODAY)
    return call


def test_order_is_plausible(run):
    scores = [run(t).score for t in ("Internship: Software Developer", "Internship: Accounting", "Senior Software Architect")]
    assert scores[0] > 3 * scores[1] and scores[0] > 3 * scores[2]


def test_never_promises_more_than_the_ceiling(run):
    assert run("Software Developer Internship", "Java Python SQL software " * 20).score <= CEILING


def test_unmet_requirements_lower_the_score_and_are_named(run):
    free = run("Software Internship", "Java")
    for text, word in (("Java. Academic average of 85% or higher", "85%"), ("Java. Age between 25 to 30", "Age limit"),
                       ("Java. 5 years experience", "5+ years")):
        judged = run("Software Internship", text)
        assert judged.score < free.score / 2
        assert any(word in reason for reason in judged.minus)


def test_undergraduate_bursary_is_marked_down(run):
    assert run("Undergraduate Bursary", "software").score < run("Bursary", "software").score


def test_levels():
    def level(title):
        return level_of(Posting("s", title, "https://x.na"))
    assert level("STEM Bursary") == "bursary"
    assert level("Graduate Intern X3") == "graduate programme"
    assert level("IT Intern") == "internship"
    assert level("Senior Developer") == "senior job"
    assert level("Developer") == "job"


def test_cv_is_suggested(run):
    assert run("Software Internship").cv == "cv-bank.pdf"


def test_profile_missing_or_broken(tmp_path):
    assert Profile.load(tmp_path / "none.yaml") is None
    broken = tmp_path / "p.yaml"
    for text in ("average: 70", "[", "average: x\nage: 1\ngraduation: 2027-01-01\nskills: [a]"):
        broken.write_text(text)
        with pytest.raises(ConfigError):
            Profile.load(broken)
