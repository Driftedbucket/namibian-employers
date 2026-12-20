from datetime import date

import pytest

from watcher.models import Posting
from watcher.state import State, StateError


def key(title="Intern", url="https://x.test/a", source="s"):
    return Posting(source, title, url).key


def test_hash_ignores_cosmetic_differences():
    assert key("Software  Intern") == key(" software intern! ")
    assert key(url="https://X.test/a/") == key(url="https://x.test/a?utm_source=mail#top")


def test_hash_keeps_real_differences():
    assert len({key(), key(source="t"), key("Other"), key(url="https://x.test/b"),
                key(url="https://x.test/a?id=1"), key(url="https://x.test/a?id=2")}) == 6


def test_hash_is_stable_across_releases():
    # If this fails, every stored hash is void and the next run would re-send everything.
    assert key() == "e2674193c9bde4562e838497"


def test_state_round_trip(tmp_path):
    path = tmp_path / "seen.json"
    state = State()
    state.mark_seen("k", "2027-01-01T00:00:00+00:00")
    state.mark_seen("k", "2028-01-01T00:00:00+00:00")
    state.record_failure("s", "boom")
    state.save(path)
    loaded = State.load(path)
    assert loaded.postings == {"k": "2027-01-01T00:00:00+00:00"}
    assert loaded.sources["s"]["failures"] == 1


@pytest.mark.parametrize("content", ["", "{", "[]", '{"postings": []}', '{"postings": {}, "sources": {"a": 1}}'])
def test_damaged_state_is_an_error_not_a_first_run(tmp_path, content):
    path = tmp_path / "seen.json"
    path.write_text(content)
    with pytest.raises(StateError):
        State.load(path)


def test_rotating_lines_are_remembered_for_a_month():
    state = State()
    state.record_page("s", ["a", "b"], date(2027, 1, 1))
    state.record_page("s", ["a"], date(2027, 1, 2))
    assert state.new_lines("s", ["a", "b", "c"]) == ["c"]
    state.record_page("s", ["a"], date(2027, 3, 1))
    assert state.new_lines("s", ["b"]) == ["b"]
