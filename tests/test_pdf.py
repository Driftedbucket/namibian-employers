"""All files in fixtures/pdf are synthetic, generated with pypdf; none is a real advert."""
import pytest
from pypdf import PageObject

from conftest import fixture_bytes
from fetchers import pdf
from watcher.httpclient import FetchError, TooLarge

URL = "https://example.test/advert.pdf"
TEXT = "SYNTHETIC ADVERT ICT Graduate Trainee Requirements Degree in computer science"


@pytest.fixture
def read(make_ctx):
    def _read(body, **limits):
        ctx = make_ctx({URL: body})
        ctx.limits = {**ctx.limits, **limits}
        return pdf.read_pdf(URL, ctx)
    return _read


def test_text_is_whitespace_normalised(read):
    assert read(fixture_bytes("pdf", "text.pdf")) == TEXT


def test_page_limit(read):
    assert read(fixture_bytes("pdf", "text.pdf"), max_pdf_pages=1) == "SYNTHETIC ADVERT ICT Graduate Trainee"


def test_length_cap(read, monkeypatch):
    monkeypatch.setattr(pdf, "MAX_CHARS", 9)
    assert read(fixture_bytes("pdf", "text.pdf")) == "SYNTHETIC"


def test_image_only_is_empty(read):
    assert read(fixture_bytes("pdf", "image_only.pdf")) == ""


def test_empty_password_is_read(read):
    assert read(fixture_bytes("pdf", "encrypted_empty_password.pdf")) == "SYNTHETIC ADVERT ICT Graduate Trainee"


@pytest.mark.parametrize("body", [
    fixture_bytes("pdf", "encrypted_secret.pdf"),
    "<!DOCTYPE html><title>Page not found</title>",
    b"",
    b"%PDF-1.7\nbroken",
    fixture_bytes("pdf", "text.pdf")[:300],
])
def test_unreadable_is_an_error(read, body):
    with pytest.raises(FetchError):
        read(body)


def test_size_limit_is_passed_on_and_too_large_escapes(make_ctx):
    ctx = make_ctx({})
    asked = []

    def get(url, *, max_bytes=None):
        asked.append(max_bytes)
        raise TooLarge("too big")

    ctx.http.get = get
    with pytest.raises(TooLarge):
        pdf.read_pdf(URL, ctx)
    assert asked == [ctx.limits["max_pdf_bytes"]]


def test_one_bad_page_does_not_lose_the_others(read, monkeypatch):
    real, calls = PageObject.extract_text, []

    def first_page_fails(page):
        calls.append(page)
        if len(calls) == 1:
            raise KeyError("/Font")
        return real(page)

    monkeypatch.setattr(PageObject, "extract_text", first_page_fails)
    assert read(fixture_bytes("pdf", "text.pdf")) == "Requirements Degree in computer science"


def test_no_readable_page_is_an_error_not_a_scan(read, monkeypatch):
    def fail(page):
        raise KeyError("/Font")

    monkeypatch.setattr(PageObject, "extract_text", fail)
    with pytest.raises(FetchError, match="no page could be read"):
        read(fixture_bytes("pdf", "text.pdf"))


def test_unencodable_characters_are_dropped(read, monkeypatch):
    monkeypatch.setattr(PageObject, "extract_text", lambda page: "I\0CT \ud800 intern")
    assert read(fixture_bytes("pdf", "text.pdf"), max_pdf_pages=1) == "ICT intern"


def test_source_is_one_posting_with_lines_for_change_detection(make_source, make_ctx):
    ctx = make_ctx({URL: fixture_bytes("pdf", "text.pdf")})
    posting, = pdf.fetch(make_source(type="pdf", name="Example Bursary", url=URL), ctx)
    assert (posting.title, posting.url) == ("Example Bursary", URL)
    assert ctx.page_lines == ["SYNTHETIC ADVERT", "ICT Graduate Trainee", "Requirements", "Degree in computer science"]


def test_source_without_text_is_an_error(make_source, make_ctx):
    with pytest.raises(FetchError, match="no readable text"):
        pdf.fetch(make_source(type="pdf", url=URL), make_ctx({URL: fixture_bytes("pdf", "image_only.pdf")}))
