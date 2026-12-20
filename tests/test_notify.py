import smtplib
import types

import pytest

from watcher.models import Posting
from watcher.notify import (Health, IssuesNotifier, Item, NotifyError, SmtpNotifier, build_digest,
                            build_heartbeat, build_issue, make_notifier, notify_mode)

ENV = {"SMTP_USER": "me@x.test", "SMTP_PASS": "abcd efgh", "NOTIFY_TO": "you@x.test"}


def item(make_source, title="Intern", url="https://x.test/1", sid="s", **kw):
    return Item(make_source(sid, **kw), Posting(sid, title, url, "A snippet"))


def test_digest_lists_financial_sources_first(make_source):
    items = [item(make_source, "Mine intern", sid="mine", name="Mine", fit="high"),
             item(make_source, "Bank intern", sid="bank", name="Bank", fit="low", financial=True)]
    subject, text, page = build_digest(items, ["Foo: 3 run(s)"])
    assert subject == "2 new listings: Bank, Mine"
    assert text.index("Bank intern") < text.index("Mine intern")
    assert all(s in text for s in ("https://x.test/1", "A snippet", "Source: bank", "SOURCES FAILING"))
    assert "FAILING" not in build_digest(items, [])[1]


def test_scraped_content_cannot_inject(make_source):
    evil = item(make_source, '<script>x</script>\nBcc: a@b.c', 'javascript:alert(1)')
    subject, _, page = build_digest([evil], [])
    assert "<script>" not in page and "javascript:" not in page and "\n" not in subject
    title, body = build_issue(item(make_source, "ping @someone <!-- posting:abc --> [x](http://e)"))
    assert "@someone" not in title + body and "<!-- posting:abc" not in body


class FakeSmtp:
    sent, error = [], None

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False

    def login(self, user, password):
        if FakeSmtp.error:
            raise FakeSmtp.error
        self.password = password

    def send_message(self, message):
        FakeSmtp.sent.append((self.password, message))


@pytest.fixture
def smtp(monkeypatch):
    FakeSmtp.sent, FakeSmtp.error = [], None
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSmtp)
    return FakeSmtp


def test_smtp_sends_one_message(smtp, make_source):
    it = item(make_source)
    assert SmtpNotifier(ENV).send_digest([it], []) == {it.posting.key}
    (password, message), = smtp.sent
    assert password == "abcdefgh" and message["To"] == "you@x.test" and message.is_multipart()


def test_smtp_error_does_not_leak(smtp, make_source):
    smtp.error = smtplib.SMTPAuthenticationError(535, b"bad me@x.test abcdefgh")
    with pytest.raises(NotifyError) as exc:
        SmtpNotifier(ENV).send_digest([item(make_source)], [])
    assert str(exc.value) == "email not sent: SMTPAuthenticationError 535"
    assert exc.value.__suppress_context__


def test_missing_settings_are_named(make_source):
    with pytest.raises(NotifyError, match="SMTP_PASS"):
        SmtpNotifier({**ENV, "SMTP_PASS": ""}).send_digest([item(make_source)], [])


class FakeGitHub:
    def __init__(self, existing=(), fail_after=None):
        self.existing, self.created, self.fail_after = list(existing), [], fail_after

    def request(self, method, url, **kw):
        def reply(code, data): return types.SimpleNamespace(status_code=code, json=lambda: data)
        if url.endswith("/labels"):
            return reply(422, {})
        if method == "GET":
            return reply(200, self.existing)
        if method == "PATCH":
            return reply(200, {})
        if self.fail_after is not None and len(self.created) >= self.fail_after:
            return reply(403, {})
        self.created.append(kw["json"])
        return reply(201, {"number": 1})


GH = {"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "o/r"}


def test_issues_skip_open_duplicates(make_source):
    a, b = item(make_source, "A"), item(make_source, "B")
    gh = FakeGitHub(existing=[{"body": build_issue(a)[1]}, {"body": None}])
    assert IssuesNotifier(GH, gh, 0).send_digest([a, b], []) == {a.posting.key, b.posting.key}
    assert [i["title"] for i in gh.created] == ["S: B"] and gh.created[0]["labels"] == ["listing"]


def test_issues_partial_failure_reports_what_was_delivered(make_source):
    a, b = item(make_source, "A"), item(make_source, "B")
    with pytest.raises(NotifyError) as exc:
        IssuesNotifier(GH, FakeGitHub(fail_after=1), 0).send_digest([a, b], [])
    assert exc.value.delivered == {a.posting.key}


def test_heartbeat_text():
    subject, text = build_heartbeat(Health(checked=5, ok=4, total_seen=9, failing=["X: 3"]))
    assert "4/5" in subject and "* X: 3" in text and "9" in text


def test_notify_mode():
    assert isinstance(make_notifier("smtp", ENV), SmtpNotifier)
    assert isinstance(make_notifier(notify_mode({"NOTIFY_MODE": "Issues"}), GH), IssuesNotifier)
    assert notify_mode({}) == notify_mode({"NOTIFY_MODE": ""}) == "pdf"
    assert notify_mode({"NOTIFY_MODE": "issues"}, "smtp") == "smtp"
    with pytest.raises(ValueError):
        notify_mode({"NOTIFY_MODE": "sms"})


def test_public_issues_do_not_show_contact_details(make_source):
    it = item(make_source)
    it.posting.snippet = "Contact Jo at jo.doe@corp.com.na or +264 61 123 4567 before 15 January 2027"
    body = build_issue(it)[1]
    assert "corp.com" not in body and "123 4567" not in body and "15 January 2027" in body
