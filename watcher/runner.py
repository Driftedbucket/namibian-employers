"""Runs every source in isolation, decides what is new, notifies, saves state."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

from fetchers import FetchContext, get_fetcher
from fetchers import pdf as pdf_fetcher

from .httpclient import FetchError, HttpClient, TooLarge
from .details import describe
from .judge import Profile, judge
from .matching import Matcher
from .models import Posting, Source, normalise_title, normalise_url, utcnow
from .notify import Health, Item, NotifyError
from .report import Entry, ReportData
from .state import State, line_hash

log = logging.getLogger("watcher")
NAMIBIA = timezone(timedelta(hours=2))
PDF_DEADLINE = 60   # seconds for one PDF
PDF_BUDGET = 180    # seconds for all PDFs of one source
PDF_ATTEMPTS = 3
NOTICE_QUIET_DAYS = 7  # a "no vacancies" notice that flickers alerts once a week at most
SKIPPED = "not checked, the run took too long"
MIN_PDF_TEXT = 100  # characters; scans often contain a few stray ones
DETAIL_DEADLINE = 50   # seconds for the text of one advert
DETAIL_BUDGET = 240    # seconds for all adverts of one source
T = TypeVar("T")


def call_with_deadline(fn: Callable[[], T], seconds: float) -> T:
    """Run fn in a daemon thread so that a hang can be abandoned."""
    box: dict[str, Any] = {}

    def target() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the caller
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(seconds)
    if "value" in box:
        return box["value"]
    if "error" in box:
        raise box["error"]
    raise FetchError(f"gave up after {seconds:g}s")


@dataclass
class Outcome:
    """What one source contributed to this run."""

    source: Source
    to_send: list[Item] = field(default_factory=list)
    to_mark: list[str] = field(default_factory=list)  # seen, nothing to send
    page_lines: list[str] | None = None
    page_change_key: str | None = None  # page text is stored only once this is delivered
    notice_gone: bool = False
    pdf_attempts: dict[str, int] = field(default_factory=dict)
    others: list[Posting] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)  # for the report: everything relevant that is online


class Runner:
    def __init__(self, sources: list[Source], cfg: dict[str, Any], state: State, notifier: Any, *,
                 state_path: Path, seed: bool = False, dry_run: bool = False, full_run: bool = True,
                 now: datetime | None = None, http_factory: Callable[..., Any] = HttpClient,
                 out: Callable[[str], None] = print, report: Callable[[ReportData], None] | None = None,
                 profile: Profile | None = None, manual: list[Source] | None = None):
        # With `report`, every run reports everything that is open. Otherwise only new postings are sent.
        self.report, self.profile, self.manual = report, profile, manual or []
        self.sources, self.cfg, self.state, self.notifier = sources, cfg, state, notifier
        self.state_path, self.seed, self.dry_run, self.full_run = state_path, seed, dry_run, full_run
        self.now = now or utcnow()
        self.today: date = self.now.astimezone(NAMIBIA).date()
        self.http_factory, self.out = http_factory, out
        self.limits = cfg["limits"]
        self.matcher = Matcher(cfg)
        self.ok: list[Source] = []
        self.failed: list[Source] = []

    # -- whole run ---------------------------------------------------------
    def run(self) -> int:
        started = time.monotonic()
        self.first_report = not any(s.get("baselined") for s in self.state.sources.values())
        outcomes: list[Outcome] = []
        # Sources that the last run had no time for go first.
        queue = sorted(self.sources, key=lambda s: self.state.sources.get(s.id, {}).get("last_error") != SKIPPED)
        for index, source in enumerate(queue):
            if time.monotonic() - started > self.limits["run_deadline"]:
                log.warning("%s: %s", source.id, SKIPPED)
                self.state.record_failure(source.id, SKIPPED)
                self.failed.append(source)
                continue
            if index:
                time.sleep(self.limits["delay_between_sources"])
            try:
                outcomes.append(self._run_source(source))
                self.ok.append(source)
            except Exception as exc:  # noqa: BLE001 - one source must never stop the run
                message = str(exc) if isinstance(exc, FetchError) else f"{type(exc).__name__}: {exc}"
                message = " ".join(message.split())
                count = self.state.record_failure(source.id, message)
                self.failed.append(source)
                log.warning("%s: FAILED (%d in a row): %s", source.id, count, message)
                log.debug("details", exc_info=True)

        items = [item for outcome in outcomes for item in outcome.to_send]
        if self.report and not self.seed:
            heartbeat_ok = True  # the report itself shows the state of the sources
            if not self._report(outcomes):
                return 1  # nothing is marked as seen
            delivered, sent_ok = {item.posting.key for item in items}, True
        else:
            delivered, sent_ok = self._notify(items)
        self._commit(outcomes, delivered)
        if not self.report:
            heartbeat_ok = self._heartbeat()
        if self.dry_run:
            self.out("Dry run: nothing sent, seen.json not changed.")
        else:
            self.state.save(self.state_path)
        log.info("%d source(s) ok, %d failed, %d new relevant posting(s)",
                 len(self.ok), len(self.failed), len(items))
        if self.failed and not self.ok:
            log.error("every source failed")
            return 1
        return 0 if sent_ok and heartbeat_ok else 1

    # -- one source --------------------------------------------------------
    def _run_source(self, source: Source) -> Outcome:
        ctx = FetchContext(
            http=self.http_factory(self.limits, robots=source.options.get("robots", True) is not False,
                                   extra_ca=source.options.get("extra_ca")),
            limits=self.limits,
        )
        fetch = get_fetcher(source.type)
        found = call_with_deadline(lambda: fetch(source, ctx), self.limits["source_deadline"])
        if any(not p.title.strip() or not p.url for p in found):
            raise FetchError("fetcher returned a posting without title or URL")
        unique: dict[str, Posting] = {}
        for p in found:
            unique.setdefault(p.key, p)
        postings = list(unique.values())

        baseline = self.seed or not self.state.is_baselined(source.id)
        fresh = [p for p in postings if not self.state.is_seen(p.key)]
        outcome = Outcome(source, page_lines=ctx.page_lines)
        if self.report and not self.seed:
            outcome.entries = self._entries(source, postings, ctx, set() if baseline else {p.key for p in fresh})
            listed = {e.posting.key for e in outcome.entries}
            if not source.options.get("page_title"):
                outcome.others = [p for p in postings if p.key not in listed]
            outcome.to_mark = [p.key for p in fresh]
            if not baseline:
                self._page_change(source, postings, outcome)
        elif baseline:
            outcome.to_mark = [p.key for p in fresh]
            self._report_baseline(source, fresh)
        else:
            self._sort_fresh(source, fresh, ctx, outcome)
            self._page_change(source, postings, outcome)
        self.state.record_success(source.id, len(postings), ctx.warnings)
        self.state.source(source.id)["baselined"] = True
        log.info("%s: %d posting(s), %d new, %d to send%s", source.id, len(postings), len(fresh),
                 len(outcome.to_send), " (baseline, not sent)" if baseline else "")
        return outcome

    def _report_baseline(self, source: Source, fresh: list[Posting]) -> None:
        if not self.dry_run:
            return
        matches = [p for p in fresh if self.matcher.is_relevant(p)]
        self.out(f"[{source.id}] baseline: {len(fresh)} posting(s) would be recorded without sending, "
                 f"{len(matches)} match the keywords")
        for p in matches:
            self.out(f"    {' '.join(p.title.split())[:120]}  <{p.url}>")

    def _entries(self, source: Source, postings: list[Posting], ctx: FetchContext, new: set[str]) -> list[Entry]:
        """Everything relevant on the source, with its full text and a judgement."""
        started, pdfs, found = time.monotonic(), 0, []
        if source.options.get("page_title") and ctx.page_lines:
            # The page itself is the advert, for example a bursary page with a form.
            page = Posting(source.id, source.options["page_title"], source.url, full_advert=True,
                           description="\n".join(ctx.page_lines))
            postings, new = [page], set()
        for p in postings:
            relevant = bool(p.description) or self.matcher.is_relevant(p)
            if p.url.split("?")[0].lower().endswith(".pdf") and (relevant or self.matcher.needs_pdf(p)):
                if pdfs < self.limits["max_pdfs_per_source"]:
                    pdfs += 1
                    problem, _ = self._read_pdf(p, ctx)
                    relevant = relevant or self.matcher.is_relevant(p)
                    if problem:
                        p.note = f"{problem} Open it to see whether it is relevant."
                        relevant = relevant or not self.matcher.excluded_by_title(p)
                else:
                    p.note, relevant = "This PDF was not read: the source has too many.", True
            if not relevant:
                continue
            if time.monotonic() - started < DETAIL_BUDGET:
                try:
                    call_with_deadline(lambda p=p: describe(p, source, ctx), DETAIL_DEADLINE)
                except Exception as exc:  # noqa: BLE001 - the title and link are still useful
                    log.info("%s: no details for %s (%s)", source.id, p.url, exc)
            p.description = p.description or p.snippet
            verdict = judge(p, source, self.profile, self.matcher, self.today) if self.profile else None
            found.append(Entry(source, p, p.key in new, verdict))
        return found

    def _report(self, outcomes: list[Outcome]) -> bool:
        if not self.ok:
            log.error("no source could be read, so no report is written")
            return False
        changes = [(i.source, i.posting.snippet) for o in outcomes for i in o.to_send if i.posting.kind == "page-change"]
        failed = [(s, self.state.sources.get(s.id, {}).get("last_error", "")) for s in self.failed]
        data = ReportData([e for o in outcomes for e in o.entries], self.now.astimezone(NAMIBIA), changes, failed,
                          self.manual, len(self.ok) + len(self.failed), [p for o in outcomes for p in o.others],
                          {o.source.id: o.source.name for o in outcomes}, self.first_report)
        try:
            self.report(data)
            return True
        except Exception as exc:  # noqa: BLE001
            log.error("the report could not be written: %s: %s", type(exc).__name__, exc)
            log.debug("details", exc_info=True)
            return False

    def _sort_fresh(self, source: Source, fresh: list[Posting], ctx: FetchContext, outcome: Outcome) -> None:
        record = self.state.source(source.id)
        started, pdfs = time.monotonic(), 0
        for p in fresh:
            relevant = self.matcher.is_relevant(p)
            is_pdf = normalise_url(p.url).split("?")[0].lower().endswith(".pdf")
            if is_pdf and (relevant or self.matcher.needs_pdf(p)):
                if pdfs < self.limits["max_pdfs_per_source"] and time.monotonic() - started < PDF_BUDGET:
                    pdfs += 1
                    problem, retryable = self._read_pdf(p, ctx)
                    attempts = record.get("pdf_retry", {}).get(p.key, 0) + 1
                    relevant = relevant or self.matcher.is_relevant(p)
                    if problem and not relevant:
                        if retryable:
                            outcome.pdf_attempts[p.key] = attempts
                            if attempts < PDF_ATTEMPTS:
                                continue  # not marked as seen, so the next run tries again
                        if self.cfg.get("notify_unreadable_pdfs", True) and not self.matcher.excluded_by_title(p):
                            relevant = True
                            p.note = f"{problem} Open it to see whether it is relevant."
                    p.snippet = p.snippet or p.pdf_text[:300]
                elif not relevant:
                    log.info("%s: PDF left for the next run: %s", source.id, p.url)
                    continue
            if relevant:
                outcome.to_send.append(Item(source, p, source.financial or self.matcher.is_financial(p)))
            else:
                outcome.to_mark.append(p.key)

    @staticmethod
    def _read_pdf(p: Posting, ctx: FetchContext) -> tuple[str, bool]:
        """Fills p.pdf_text. Returns (problem or "", whether trying again may help)."""
        ctx.pdf_incomplete = False
        try:
            p.pdf_text = call_with_deadline(lambda: pdf_fetcher.read_pdf(p.url, ctx), PDF_DEADLINE)
        except TooLarge:
            return "The PDF is too large to check.", False
        except Exception as exc:  # noqa: BLE001
            log.info("PDF unreadable: %s (%s: %s)", p.url, type(exc).__name__, exc)
            return "The PDF could not be read.", True
        if len(p.pdf_text.strip()) < MIN_PDF_TEXT:
            return "The PDF has little or no readable text (probably a scan).", False
        if ctx.pdf_incomplete:
            return "Only part of the PDF could be read.", False
        return "", False

    def _page_change(self, source: Source, postings: list[Posting], outcome: Outcome) -> None:
        """Report new text on the page, unless it only repeats a listed posting."""
        if outcome.page_lines is None or "page_hash" not in self.state.source(source.id):
            return
        titles = [f" {normalise_title(p.title)} " for p in postings]
        hits = []
        for line in self.state.new_lines(source.id, outcome.page_lines):
            if any(f" {normalise_title(line)} " in title for title in titles):
                continue
            if self.matcher.is_relevant(Posting(source.id, "", source.url, line, kind="page-change")):
                hits.append(line)
        hits.sort(key=lambda line: not self.matcher.tech.found(line))
        if self._notice_gone(source, outcome.page_lines):
            outcome.notice_gone = True
            hits.insert(0, f'The notice "{source.options["empty_notice"]}" is gone')
        if not hits:
            return
        shown = [line[:200] for line in hits[:6]]
        if len(hits) > len(shown):
            shown.append(f"and {len(hits) - len(shown)} more line(s)")
        digest = line_hash("\n".join(sorted(hits)) + self.today.isoformat())
        change = Posting(source.id, f"Page text changed [{digest}]", source.url,
                         " / ".join(shown), kind="page-change")
        outcome.to_send.append(Item(source, change, source.financial))
        outcome.page_change_key = change.key

    def _notice_gone(self, source: Source, lines: list[str]) -> bool:
        record = self.state.source(source.id)
        if self._notice_shown(source, lines) is not False or not record.get("notice"):
            return False
        last = record.get("notice_alert")
        return not last or (self.today - date.fromisoformat(last)).days >= NOTICE_QUIET_DAYS

    @staticmethod
    def _notice_shown(source: Source, lines: list[str]) -> bool | None:
        """Is the configured "no vacancies" text on the page? Some portals load their
        list with JavaScript, so its disappearance is the only visible sign of a job."""
        notice = source.options.get("empty_notice")
        return notice.casefold() in " ".join(lines).casefold() if notice else None

    # -- after all sources -------------------------------------------------
    def _notify(self, items: list[Item]) -> tuple[set[str], bool]:
        if not items:
            log.info("nothing new, nothing to send")
            return set(), True
        try:
            return self.notifier.send_digest(items, self.health().failing), True
        except NotifyError as exc:
            log.error("notification failed, will retry next run: %s", exc)
            return exc.delivered, False
        except Exception as exc:  # noqa: BLE001 - the state must still be saved
            log.error("notification failed, will retry next run: %s", type(exc).__name__)
            return set(), False

    def _commit(self, outcomes: list[Outcome], delivered: set[str]) -> None:
        for outcome in outcomes:
            try:
                self._commit_one(outcome, delivered)
            except Exception as exc:  # noqa: BLE001 - what the others delivered must be recorded
                log.error("%s: cannot record the result: %s", outcome.source.id, type(exc).__name__)

    def _commit_one(self, outcome: Outcome, delivered: set[str]) -> None:
        stamp = self.now.isoformat()
        record = self.state.source(outcome.source.id)
        sent = [i.posting.key for i in outcome.to_send if i.posting.key in delivered]
        for key in outcome.to_mark + sent:
            if key != outcome.page_change_key:  # page changes live in the page record
                self.state.mark_seen(key, stamp)
        # Attempts count until the advert is dealt with, also if the email failed.
        record.pop("pdf_retry", None)
        if attempts := {k: n for k, n in outcome.pdf_attempts.items() if not self.state.is_seen(k)}:
            record["pdf_retry"] = attempts
        change_pending = outcome.page_change_key and outcome.page_change_key not in delivered
        if outcome.page_lines is not None and not change_pending:
            self.state.record_page(outcome.source.id, outcome.page_lines, self.today)
            shown = self._notice_shown(outcome.source, outcome.page_lines)
            if shown is not None:
                record["notice"] = shown
            if outcome.notice_gone:
                record["notice_alert"] = self.today.isoformat()

    def health(self) -> Health:
        health = Health(checked=len(self.ok) + len(self.failed), ok=len(self.ok),
                        total_seen=len(self.state.postings))
        week_ago = self.now - timedelta(days=7)
        health.new_this_week = sum(datetime.fromisoformat(s) >= week_ago for s in self.state.postings.values())
        for source in self.sources:
            rec = self.state.sources.get(source.id, {})
            failures = rec.get("failures", 0)
            if failures:
                line = (f"{source.name} ({source.id}): {failures} run(s) in a row. "
                        f"{rec.get('last_error', '')}. Page: {source.url}")
                (health.failing if failures >= self.limits["failure_threshold"] else health.unstable).append(line)
            elif rec.get("warning"):
                health.unstable.append(f"{source.name} ({source.id}): {rec['warning']}. Page: {source.url}")
            elif rec.get("empty_runs", 0) >= 3:
                health.empty.append(f"{source.name} ({source.id}) {source.url}")
        return health

    def _heartbeat(self) -> bool:
        """Once a week, on the first run from Monday on (GitHub may skip a run)."""
        if not self.full_run:
            return True
        last = self.state.last_heartbeat
        if last is None or self.seed:
            self.state.last_heartbeat = self.today.isoformat()  # a first run stays silent
            return True
        if date.fromisoformat(last) >= self.today - timedelta(days=self.today.weekday()):
            return True
        try:
            self.notifier.send_heartbeat(self.health())
        except NotifyError as exc:
            log.error("heartbeat failed, will retry next run: %s", exc)
            return False
        except Exception as exc:  # noqa: BLE001 - the state must still be saved
            log.error("heartbeat failed, will retry next run: %s", type(exc).__name__)
            return False
        self.state.last_heartbeat = self.today.isoformat()
        return True
