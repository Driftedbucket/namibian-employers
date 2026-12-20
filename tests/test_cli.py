"""The real configuration files, and the command line."""
import logging

import pytest

import watch
from conftest import ROOT
from fetchers import get_fetcher
from watcher.config import load_sources


def test_every_configured_source_is_valid():
    for source in load_sources(ROOT / "sources.yaml"):
        assert callable(get_fetcher(source.type)), source.id
        assert source.url.startswith("https://") and source.fit in ("high", "medium", "low"), source.id
        assert source.enabled or source.note, f"{source.id} is disabled without a reason"
        if "extra_ca" in source.options:
            assert (ROOT / source.options["extra_ca"]).is_file()


@pytest.mark.parametrize("text", ["::error::x", "a\n  ::stop-commands::x", "a ##[error]x"])
def test_scraped_text_cannot_command_github_actions(text):
    for line in watch.inert(text).splitlines():
        assert not line.lstrip().startswith("::") and "##[" not in line


def test_unknown_source_and_damaged_state_are_usage_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(logging, "basicConfig", lambda **k: None)
    state = tmp_path / "seen.json"
    assert watch.main(["--dry-run", "--source", "nope", "--state-file", str(state)]) == 2
    state.write_text("{")
    assert watch.main(["--dry-run", "--state-file", str(state)]) == 2
    monkeypatch.setenv("NOTIFY_MODE", "pigeon")
    assert watch.main(["--state-file", str(tmp_path / "other.json")]) == 2
