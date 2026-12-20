#!/usr/bin/env python3
"""Checks Namibian career portals and reports new, relevant postings."""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

from watcher.config import ConfigError, load_config, load_sources
from watcher.notify import make_notifier
from watcher.runner import Runner
from watcher.state import State, StateError

ROOT = Path(__file__).resolve().parent


def inert(text: str) -> str:
    """Scraped text must not be read as a command by GitHub Actions (::error::, ##[group])."""
    text = re.sub(r"(?m)^(\s*):(?=:)", r"\1: ", text)
    return text.replace("##[", "## [")


class InertFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return inert(super().format(record))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print what would be sent, change nothing")
    parser.add_argument("--seed", action="store_true", help="record everything as seen without sending")
    parser.add_argument("--source", metavar="ID", help="run one source only, even if disabled")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--sources-file", type=Path, default=ROOT / "sources.yaml")
    parser.add_argument("--config-file", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--state-file", type=Path, default=ROOT / "seen.json")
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
        cfg = load_config(args.config_file)
        sources = load_sources(args.sources_file)
        state = State.load(args.state_file)
        notifier = make_notifier(dry_run=args.dry_run, out=lambda text: print(inert(text)))
    except (ConfigError, StateError, ValueError) as exc:
        logging.error("%s", exc)
        return 2

    if args.source:
        sources = [s for s in sources if s.id == args.source]
        if not sources:
            logging.error("no source with id %r in %s", args.source, args.sources_file)
            return 2
    else:
        sources = [s for s in sources if s.enabled]

    return Runner(sources, cfg, state, notifier, state_path=args.state_file, seed=args.seed,
                  dry_run=args.dry_run, full_run=not args.source, out=lambda text: print(inert(text))).run()


if __name__ == "__main__":
    sys.exit(main())
