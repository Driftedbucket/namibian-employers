import pytest

from fetchers import json_text
from watcher.httpclient import FetchError

URL = "https://x.test/content.json"


def test_text_becomes_page_lines(make_source, make_ctx):
    ctx = make_ctx({URL: {"title": "Apply  now", "items": ["AI", "AI"], "closing": {"date": "2027-10-30"}, "n": 3}})
    assert json_text.fetch(make_source(api_url=URL), ctx) == []
    assert ctx.page_lines == ["Apply now", "AI", "date: 2027-10-30"]


@pytest.mark.parametrize("body", [{}, "<html></html>"])
def test_no_text_is_an_error(make_source, make_ctx, body):
    with pytest.raises(FetchError):
        json_text.fetch(make_source(api_url=URL), make_ctx({URL: body}))
