"""Estimates how likely an interview is, from the advert and a private profile.

This is a rule of thumb, not a statistic: nobody has data on how often these
employers invite whom. It applies the same rules to every advert and always says why.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from .config import ConfigError
from .details import facts
from .matching import KeywordSet, Matcher
from .models import Posting, Source

BASE = {"internship": 35, "graduate programme": 30, "bursary": 25, "job": 20, "senior job": 4}
CEILING = 60  # nobody can promise more than this from an advert and a CV
CORE = KeywordSet(["software", "developer", "programmer", "backend", "back-end", "full stack", "programming"])
SENIOR = re.compile(r"\b(senior|snr|manager|head|lead|principal|architect|chief|director|executive|supervisor|coordinator"
                    r"|specialist|superintendent)\b", re.I)
OTHER_FIELD = re.compile(
    r"\b(account\w*|audit\w*|financ\w*|econom\w*|legal|law|communications?|marketing|human resources?|chef|electrical|mechanical"
    r"|civil|geolog\w*|survey\w*|metallurg\w*|mining|nurs\w*|medical|fire ?fight\w*|emergency|procurement|statistics|actuarial"
    r"|joinery|welding|plumbing|agricultur\w*|tourism|hospitality|media|technical and vocational)\b", re.I)

NAMES_FIELDS = re.compile(r"\b(bachelor|degree|diploma|stud(y|ies)) (of|in)\b|\bfields? of study", re.I)


@dataclass
class Profile:
    average: int
    age: int
    graduation: date
    experience_years: float
    skills: KeywordSet
    strengths: list[dict[str, Any]] = field(default_factory=list)
    cvs: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "Profile | None":
        """None if there is no profile: the report is then made without judgements."""
        if not path.exists():
            return None
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            graduation = data["graduation"]
            return cls(int(data["average"]), int(data["age"]),
                       graduation if isinstance(graduation, date) else date.fromisoformat(str(graduation)),
                       float(data.get("experience_years") or 0), KeywordSet(data["skills"]),
                       data.get("strengths") or [], data.get("cvs") or [])
        except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"{path.name} is not usable: {type(exc).__name__} {exc}") from exc


@dataclass
class Judgement:
    score: int
    level: str
    plus: list[str]
    minus: list[str]
    basis: str
    cv: str = ""

    @property
    def verdict(self) -> str:
        for floor, name in ((50, "Strong"), (30, "Fair"), (10, "Long shot")):
            if self.score >= floor:
                return name
        return "Unlikely"

    @property
    def label(self) -> str:
        return f"{self.score}%" if self.score >= 10 else "under 10%"


def level_of(posting: Posting) -> str:
    title = posting.title
    if re.search(r"\b(bursar\w*|scholarships?)\b", title, re.I):
        return "bursary"
    if re.search(r"\bgraduate intern", title, re.I):
        return "graduate programme"
    if re.search(r"\b(intern(ship)?s?|WIL|work[- ]integrated|attachment)\b", title, re.I):
        return "internship"
    if re.search(r"\b(graduates?|trainee\w*|talent|apprentice\w*|learnership)\b", title, re.I):
        return "graduate programme"
    if SENIOR.search(title):
        return "senior job"
    if re.search(r"\b(3rd|third|4th|fourth|final)\b[^.]{0,20}\byear\b|\binternship\b", posting.description[:3000], re.I):
        return "internship"
    return "job"


def judge(posting: Posting, source: Source, profile: Profile, matcher: Matcher, today: date) -> Judgement:
    text = f"{posting.title}\n{posting.snippet}\n{posting.description}"
    level = level_of(posting)
    if source.options.get("level"):
        level = source.options["level"]
    score: float = BASE[level]
    plus: list[str] = []
    minus: list[str] = []

    # Field
    tech_title, tech_text = matcher.tech.found(posting.title), matcher.tech.found(text)
    if CORE.found(posting.title):
        score += 15
        plus.append("Software development is your degree and your strongest area")
    elif tech_title:
        score += 8
        plus.append("Computing role, in line with your degree")
    elif OTHER_FIELD.search(posting.title):
        score *= 0.2
        minus.append("The title points to a field other than computing")
    elif tech_text:
        plus.append(f"The text mentions {', '.join(tech_text[:3])}")
    elif level == "bursary" and len(posting.description) > 300 and not NAMES_FIELDS.search(posting.description):
        score *= 0.8
        minus.append("It does not say which fields it covers")
    else:
        score *= 0.5
        minus.append("No computing field is mentioned")

    skills = profile.skills.found(text)
    if skills:
        score += min(15, 3 * len(skills))
        plus.append(f"Your skills it asks for: {', '.join(skills[:6])}")
    for strength in profile.strengths:
        if KeywordSet(strength["when"]).found(f"{source.name} {source.sector} {posting.title}") and tech_text:
            score += 5
            plus.append(strength["text"])

    # Requirements
    need = facts(text)
    if need.min_average > profile.average:
        score *= 0.35 if need.min_average - profile.average <= 3 else 0.15
        minus.append(f"Asks for an average of {need.min_average}%; yours is {profile.average}%")
    elif need.min_average:
        score += 5
        plus.append(f"You meet the {need.min_average}% average")
    if need.age_min and profile.age < need.age_min or need.age_max and profile.age > need.age_max:
        score *= 0.5 if profile.age == need.age_min - 1 else 0.15
        limits = f"{need.age_min}-{need.age_max}" if need.age_min else f"at most {need.age_max}"
        minus.append(f"Age limit {limits}; you are {profile.age}")
    if need.years > profile.experience_years:
        factor = 0.6 if need.years == 1 else 0.3 if need.years == 2 else 0.12
        score *= factor if level != "senior job" else 0.4
        minus.append(f"Asks for {need.years}+ years of experience; you have about {profile.experience_years:g}")
    elif level == "senior job":
        score *= 0.4
        minus.append("The title suggests a senior or specialist post")
    if need.school_leavers:
        score *= 0.2
        minus.append("Meant for school leavers")
    if level in ("job", "graduate programme") and today < profile.graduation:
        score *= 0.85
        minus.append(f"You only graduate in {profile.graduation:%B %Y}; say when you can start")
    if level == "internship" and today < profile.graduation:
        score *= 0.9
        minus.append(f"Internships may need you to be enrolled; you graduate in {profile.graduation:%B %Y}")
    if level == "bursary":
        undergraduate = re.search(r"under-?graduate", posting.title, re.I) or (
            not need.postgraduate and re.search(r"under-?graduate", text, re.I))
        if undergraduate:
            score *= 0.4
            minus.append(f"For undergraduate study, which you finish in {profile.graduation:%B %Y}")
        elif need.postgraduate:
            plus.append("Covers postgraduate study, which would fit after you graduate")
        elif today < profile.graduation:
            score *= 0.7
            minus.append(f"You graduate in {profile.graduation:%B %Y}; check that it covers further study")
    if need.citizens_only:
        minus.append("Namibian citizens only: check that you qualify")

    basis = "full advert" if posting.full_advert and len(posting.description) > 300 else \
        "short text" if len(posting.description) > 60 else "title only"
    if basis == "title only":
        minus.append("Little text to judge by; open the advert")
    cv = next((c["file"] for c in profile.cvs
               if not c.get("for") or KeywordSet(c["for"]).found(f"{source.name} {source.sector} {posting.title}")), "")
    rounded = int(5 * round(min(max(score, 1), CEILING) / 5)) if score >= 10 else max(1, round(score))
    return Judgement(rounded, level, plus, minus, basis, cv)
