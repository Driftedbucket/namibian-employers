"""Builds and sends notifications. Building is pure; sending is separate."""
from __future__ import annotations

import html
import os
import re
import smtplib
import ssl
import time
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any, Callable, Mapping

import requests

from .models import Posting, Source

ISSUE_LABEL = "listing"
HEALTH_LABEL = "watcher-health"


class NotifyError(Exception):
    """Delivery failed. `delivered` lists the posting keys that did get out.
    Messages must never contain credentials or addresses: Actions logs may be public."""

    def __init__(self, message: str, delivered: set[str] | None = None):
        super().__init__(message)
        self.delivered = delivered or set()


@dataclass
class Item:
    source: Source
    posting: Posting
    financial: bool = False


@dataclass
class Health:
    """Summary for the failing section and the weekly heartbeat."""

    checked: int = 0
    ok: int = 0
    total_seen: int = 0
    new_this_week: int = 0
    failing: list[str] = field(default_factory=list)   # failed >= threshold runs in a row
    unstable: list[str] = field(default_factory=list)  # failed less often than that
    empty: list[str] = field(default_factory=list)     # used to list postings, now lists none


# -- building ----------------------------------------------------------------
_FIT = {"high": 0, "medium": 1, "low": 2}


def clean(text: str, limit: int = 300) -> str:
    """One printable line, shortened."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def _limit(posting: Posting) -> int:
    return 1500 if posting.kind == "page-change" else 300


def redact(text: str) -> str:
    """Without email addresses and phone numbers: issues may be public."""
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "[email]", text)
    return re.sub(r"(?<![\w/])\+?\(?\d[\d ()-]{7,}\d", "[number]", text)


def safe_url(url: str) -> str:
    """The URL if it is http(s), with characters that could break out of a link encoded."""
    url = "".join(c for c in url.strip() if c.isprintable())
    for char in ' <>"':
        url = url.replace(char, f"%{ord(char):02X}")
    return url if url.lower().startswith(("http://", "https://")) else ""


def rank(items: list[Item]) -> list[Item]:
    """Financial employers first, then best fit, kept together by employer."""
    return sorted(items, key=lambda i: (not i.source.financial, _FIT.get(i.source.fit, 1),
                                        i.source.name.casefold(), i.source.id,
                                        not i.financial, i.posting.title.casefold()))


def _groups(items: list[Item]) -> list[tuple[Source, list[Item]]]:
    groups: dict[str, tuple[Source, list[Item]]] = {}
    for item in rank(items):
        groups.setdefault(item.source.id, (item.source, []))[1].append(item)
    return list(groups.values())


def build_digest(items: list[Item], failing: list[str]) -> tuple[str, str, str]:
    """(subject, plain text, html)"""
    groups = _groups(items)
    names = ", ".join(source.name for source, _ in groups[:3]) + (" and others" if len(groups) > 3 else "")
    subject = clean(f"{len(items)} new listing{'s' if len(items) != 1 else ''}: {names}", 150)
    text: list[str] = []
    page: list[str] = []
    for source, members in groups:
        text += [source.name.upper(), ""]
        page.append(f"<h3>{html.escape(source.name)}</h3><ul>")
        for item in members:
            p, url = item.posting, safe_url(item.posting.url)
            title, snippet, note = clean(p.title, 200), clean(p.snippet, _limit(p)), clean(p.note)
            text += [f"* {title}", f"  {url}"]
            text += [f"  {line}" for line in (snippet, note) if line]
            text += [f"  Source: {source.id}", ""]
            page.append(
                f'<li style="margin-bottom:12px"><a href="{html.escape(url)}"><b>{html.escape(title)}</b></a>'
                + (f"<br>{html.escape(snippet)}" if snippet else "")
                + (f"<br><i>{html.escape(note)}</i>" if note else "")
                + f"<br><small>Source: {html.escape(source.id)}</small></li>"
            )
        page.append("</ul>")
    if failing:
        text += ["SOURCES FAILING (check these by hand)", ""] + [f"* {line}" for line in failing]
        page.append("<h3>Sources failing (check these by hand)</h3><ul>"
                    + "".join(f"<li>{html.escape(line)}</li>" for line in failing) + "</ul>")
    return subject, "\n".join(text) + "\n", "".join(page)


def build_heartbeat(health: Health) -> tuple[str, str]:
    subject = f"Job watcher weekly check: {health.ok}/{health.checked} sources OK"
    lines = [
        "The job watcher is running.",
        "",
        f"Sources checked: {health.checked} ({health.ok} OK)",
        f"Postings seen in total: {health.total_seen}",
        f"First seen in the last 7 days: {health.new_this_week} (relevant or not)",
    ]
    for heading, entries in (
        ("Sources failing", health.failing),
        ("Failed on the latest run or two, or only partly read", health.unstable),
        ("Used to list postings, now lists none (page may have changed)", health.empty),
    ):
        if entries:
            lines += ["", f"{heading}:"] + [f"* {e}" for e in entries]
    if not health.failing:
        lines += ["", "No source has failed 3 runs in a row."]
    return subject, "\n".join(lines) + "\n"


def _md(text: str) -> str:
    """Neutralise markdown, HTML and @mentions coming from scraped pages."""
    return re.sub(r"([\\`*_{}\[\]()<>#|~!])", r"\\\1", text).replace("@", "@\u200b")


def build_issue(item: Item) -> tuple[str, str]:
    p = item.posting
    title = clean(f"{item.source.name}: {p.title}", 200).replace("@", "@\u200b")
    lines = [f"**{_md(clean(p.title, 200))}**", "", f"<{safe_url(p.url)}>", ""]
    for part in (p.snippet, p.note):
        if part:
            lines += [_md(redact(clean(part, _limit(p)))), ""]
    lines += [f"Source: `{item.source.id}`", "", f"<!-- posting:{p.key} -->"]
    return title, "\n".join(lines)


# -- sending -----------------------------------------------------------------
def _require(env: Mapping[str, str], *names: str) -> None:
    missing = [n for n in names if not (env.get(n) or "").strip()]
    if missing:
        raise NotifyError(f"missing setting(s): {', '.join(missing)}")


class SmtpNotifier:
    def __init__(self, env: Mapping[str, str]):
        self.env = env

    def _send(self, subject: str, text: str, page: str | None = None) -> None:
        _require(self.env, "SMTP_USER", "SMTP_PASS", "NOTIFY_TO")
        user = self.env["SMTP_USER"].strip()
        accepted = False
        try:
            message = EmailMessage()
            message["Subject"] = subject
            message["From"] = user
            message["To"] = self.env["NOTIFY_TO"].strip()
            message.set_content(text)
            if page:
                message.add_alternative(page, subtype="html")
            host = self.env.get("SMTP_HOST") or "smtp.gmail.com"
            port = int(self.env.get("SMTP_PORT") or 465)
            with smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context()) as smtp:
                # Google shows app passwords in groups of four; the spaces are not part of it.
                smtp.login(user, "".join(self.env["SMTP_PASS"].split()))
                smtp.send_message(message)
                accepted = True
        except (smtplib.SMTPException, OSError, ValueError) as exc:
            if accepted:  # only saying goodbye failed
                return
            code = getattr(exc, "smtp_code", "")
            raise NotifyError(f"email not sent: {type(exc).__name__} {code}".strip()) from None

    def send_digest(self, items: list[Item], failing: list[str]) -> set[str]:
        self._send(*build_digest(items, failing))
        return {i.posting.key for i in items}

    def send_heartbeat(self, health: Health) -> None:
        self._send(*build_heartbeat(health))


class IssuesNotifier:
    def __init__(self, env: Mapping[str, str], session: Any = None, pause: float = 1.0):
        self.env = env
        self.session = session or requests.Session()
        self.pause = pause

    def _call(self, method: str, path: str, ok: tuple[int, ...] = (200, 201), **kwargs: Any) -> Any:
        _require(self.env, "GITHUB_TOKEN", "GITHUB_REPOSITORY")
        base = self.env.get("GITHUB_API_URL") or "https://api.github.com"
        try:
            r = self.session.request(
                method, f"{base}/repos/{self.env['GITHUB_REPOSITORY']}{path}", timeout=30,
                headers={"Authorization": f"Bearer {self.env['GITHUB_TOKEN']}",
                         "Accept": "application/vnd.github+json"}, **kwargs)
            if r.status_code not in ok:
                raise NotifyError(f"GitHub API {method} {path}: HTTP {r.status_code}")
            return r.json()
        except (requests.RequestException, ValueError) as exc:
            raise NotifyError(f"GitHub API {method} {path}: {type(exc).__name__}") from None

    def _open_keys(self) -> set[str]:
        keys: set[str] = set()
        for page in range(1, 21):
            issues = self._call("GET", "/issues", params={"state": "open", "labels": ISSUE_LABEL,
                                                          "per_page": 100, "page": page})
            for issue in issues:
                keys.update(re.findall(r"<!-- posting:([0-9a-f]+) -->", issue.get("body") or ""))
            if len(issues) < 100:
                break
        return keys

    def send_digest(self, items: list[Item], failing: list[str]) -> set[str]:
        # `failing` is reported by the heartbeat in this mode: one issue is one posting.
        delivered: set[str] = set()
        try:
            self._call("POST", "/labels", ok=(201, 422), json={"name": ISSUE_LABEL, "color": "0e8a16"})
            existing = self._open_keys()
            for item in rank(items):
                if item.posting.key not in existing:
                    title, body = build_issue(item)
                    self._call("POST", "/issues", json={"title": title, "body": body, "labels": [ISSUE_LABEL]})
                    existing.add(item.posting.key)
                    time.sleep(self.pause)  # GitHub throttles bursts of new issues
                delivered.add(item.posting.key)
        except NotifyError as exc:
            raise NotifyError(str(exc), delivered) from None
        return delivered

    def send_heartbeat(self, health: Health) -> None:
        subject, text = build_heartbeat(health)
        issue = self._call("POST", "/issues", json={"title": subject, "body": text, "labels": [HEALTH_LABEL]})
        try:  # the notification is out; close it so heartbeats do not pile up
            self._call("PATCH", f"/issues/{issue['number']}", json={"state": "closed"})
        except NotifyError:
            pass


class DryRunNotifier:
    def __init__(self, out: Callable[[str], None] = print):
        self.out = out

    def send_digest(self, items: list[Item], failing: list[str]) -> set[str]:
        subject, text, _ = build_digest(items, failing)
        self.out(f"--- WOULD SEND ---\nSubject: {subject}\n\n{text}--- END ---")
        return {i.posting.key for i in items}

    def send_heartbeat(self, health: Health) -> None:
        subject, text = build_heartbeat(health)
        self.out(f"--- WOULD SEND HEARTBEAT ---\nSubject: {subject}\n\n{text}--- END ---")


MODES = ("pdf", "smtp", "issues")


def notify_mode(env: Mapping[str, str] = os.environ, override: str | None = None) -> str:
    mode = (override or env.get("NOTIFY_MODE") or "pdf").strip().lower()
    if mode not in MODES:
        raise ValueError(f"NOTIFY_MODE must be one of: {', '.join(MODES)}")
    return mode


def make_notifier(mode: str, env: Mapping[str, str] = os.environ, dry_run: bool = False,
                  out: Callable[[str], None] = print) -> Any:
    """None in pdf mode: the runner then writes a report instead of sending messages."""
    if mode == "pdf":
        return None
    if dry_run:
        return DryRunNotifier(out)
    return SmtpNotifier(env) if mode == "smtp" else IssuesNotifier(env)
