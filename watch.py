#!/usr/bin/env python3
"""Checks Namibian career portals for internships, graduate programmes, bursaries and IT jobs.

By default it writes a PDF with everything that is open now. With --notify smtp or
--notify issues it sends only what is new instead.
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from pathlib import Path

from watcher.config import ConfigError, load_config, load_sources
from watcher.judge import Profile
from watcher.models import utcnow
from watcher.notify import MODES, make_notifier, notify_mode
from watcher.report import ReportData, build_pdf, split
from watcher.runner import NAMIBIA, Runner
from watcher.state import State, StateError

ROOT = Path(__file__).resolve().parent


def inert(text: str) -> str:
    """Scraped text must not be read as a command by GitHub Actions (::error::, ##[group])."""
    text = re.sub(r"(?m)^(\s*):(?=:)", r"\1: ", text)
    return text.replace("##[", "## [")


class InertFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return inert(super().format(record))


def write_report(data: ReportData, path: Path) -> None:
    try:
        build_pdf(data, path)
    except PermissionError:  # the last report is still open in a PDF viewer (Windows)
        path = path.with_stem(f"{path.stem}-{data.now:%H%M%S}")
        build_pdf(data, path)
    print(f"Report: {path.resolve()}")


def print_report(data: ReportData) -> None:
    main, unlikely, closed = split(data)
    for entry in main + unlikely:
        chance = f"{entry.judgement.label:>9}  " if entry.judgement else ""
        print(inert(f"{chance}{entry.posting.closes or 'no date':10}  {entry.source.name}: "
                    f"{' '.join(entry.posting.title.split())[:100]}"))
    print(f"{len(main) + len(unlikely)} open, {len(closed)} closed or out of date, {len(data.others)} outside the keywords")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--notify", choices=MODES, help="pdf (default), smtp or issues; overrides NOTIFY_MODE")
    parser.add_argument("--output", type=Path, metavar="FILE", help="where to write the PDF (default: reports/)")
    parser.add_argument("--dry-run", action="store_true", help="print the result, write and send nothing")
    parser.add_argument("--seed", action="store_true", help="record everything as seen without sending")
    parser.add_argument("--source", metavar="ID", help="run one source only, even if disabled")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--sources-file", type=Path, default=ROOT / "sources.yaml")
    parser.add_argument("--config-file", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--profile", type=Path, default=ROOT / "profile.yaml", help="for the interview chances")
    parser.add_argument("--state-file", type=Path, help="default: seen.json, or reports/seen.json for local PDF runs")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    handler = logging.StreamHandler()
    handler.setFormatter(InertFormatter("%(levelname)-7s %(message)s"))
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, handlers=[handler])
    logging.getLogger("urllib3").setLevel(logging.INFO)
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)

    try:
        mode = notify_mode(override=args.notify)
        if not args.state_file:
            # seen.json belongs to the scheduled runs on GitHub, which commit it.
            local = mode == "pdf" and os.environ.get("GITHUB_ACTIONS") != "true"
            args.state_file = ROOT / "reports" / "seen.json" if local else ROOT / "seen.json"
        cfg = load_config(args.config_file)
        sources = load_sources(args.sources_file)
        state = State.load(args.state_file)
        notifier = make_notifier(mode, dry_run=args.dry_run, out=lambda text: print(inert(text)))
        profile = Profile.load(args.profile) if mode == "pdf" else None
    except (ConfigError, StateError, ValueError) as exc:
        logging.error("%s", exc)
        return 2

    report = None
    if mode == "pdf" and args.dry_run:
        report = print_report
    elif mode == "pdf":
        path = args.output or ROOT / "reports" / (
            f"opportunities-{utcnow().astimezone(NAMIBIA):%Y-%m-%d}{'-' + args.source if args.source else ''}.pdf")
        report = lambda data: write_report(data, path)  # noqa: E731
        if not profile:
            logging.info("no %s, so the report has no interview chances", args.profile.name)

    manual = [s for s in sources if not s.enabled]
    if args.source:
        manual = []
        sources = [s for s in sources if s.id == args.source]
        if not sources:
            logging.error("no source with id %r in %s", args.source, args.sources_file)
            return 2
    else:
        sources = [s for s in sources if s.enabled]

    return Runner(sources, cfg, state, notifier, state_path=args.state_file, seed=args.seed,
                  dry_run=args.dry_run, full_run=not args.source, out=lambda text: print(inert(text)),
                  report=report, profile=profile, manual=manual).run()


if __name__ == "__main__":
    sys.exit(main())
