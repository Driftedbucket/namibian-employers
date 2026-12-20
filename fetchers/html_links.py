"""Links on one static HTML page. Covers most employer career pages.

Options in sources.yaml (all optional):
  content_selector: CSS of the part of the page to look at; an error if it matches nothing
  link_selector:    CSS of the links that are postings; matching nothing is fine
  link_pattern:     regex the absolute URL must contain (case-insensitive)
  exclude_pattern:  regex on the absolute URL or link text that drops a link
  page_text:        regex the page must contain, proof that it is the real page even without links
  title_prefix:     put in front of every title, e.g. "Bursary:"
  hash_text:        false for pages whose text changes all the time (default true)

Without link_selector and link_pattern, links that look like adverts are used.
"""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from bs4 import Tag

from fetchers import FetchContext
from fetchers._html import absolute, base_url, parse, text_of, visible_lines
from watcher.httpclient import FetchError
from watcher.models import Posting, Source, normalise_title, normalise_url

MAX_TITLE = 200
MAX_SNIPPET = 300
HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
# A link text made only of these words (and numbers) does not name a posting.
GENERIC = set(
    "a about advert advertisement and apply application attachment button click continue description details document "
    "download file for form full here icon image in info job kb learn link mb more new now online open opens our page "
    "pdf position post read reading requirements see tab the this to us vacancy view window".split()
)
ADVERT = re.compile(
    r"vacanc|career\W*advert|\bintern(s|ships?)?\b|\bgraduate|bursar|scholarship|\btrainee|\bjobs?\b", re.I
)
SOCIAL = re.compile(
    r"//([\w-]+\.)*((facebook|twitter|x|instagram|pinterest|youtube|whatsapp)\.com|wa\.me|t\.me"
    r"|linkedin\.com/(share|company|in\b))", re.I
)
CARD = re.compile(r"([\w-]+[-_])?(card|item|job|vacancy|posting)", re.I)


def fetch(source: Source, ctx: FetchContext) -> list[Posting]:
    options = source.options
    response = ctx.http.get(source.url)
    soup = parse(response)
    roots = [soup.body or soup]
    if (proof := options.get("page_text")) and not re.search(proof, text_of(soup), re.I):
        raise FetchError(f"page_text {proof!r} is not on {response.url}")
    if selector := options.get("content_selector"):
        roots = soup.select(selector)
        if not roots:
            raise FetchError(f"content_selector {selector!r} matches nothing on {response.url}")
    if options.get("hash_text", True):
        ctx.page_lines = list(dict.fromkeys(line for root in roots for line in visible_lines(root)))

    links, malformed = _select_links(roots, base_url(soup, response), response.url, options)

    url_of = {id(link): normalise_url(url) for link, url in links}
    best: dict[str, tuple[tuple[int, int], Posting]] = {}
    others: list[Posting] = []
    for link, url in links:
        card = _container(link, url_of)
        rank, title = _title(link, url, card)
        if not title:
            malformed += 1
            continue
        posting = Posting(source.id, title, url, _snippet(card, title))
        score = (rank, len(title))
        known = best.get(url_of[id(link)])
        if known and min(rank, known[0][0]) >= 3 and _different(title, known[1].title):
            others.append(posting)  # two adverts that share one application link
            continue
        if known:  # the same advert linked twice: keep the better title and any snippet
            if known[0] >= score:
                score, posting, spare = *known, posting
            else:
                spare = known[1]
            posting.snippet = posting.snippet or spare.snippet
        best[url_of[id(link)]] = (score, posting)

    if malformed and not best:
        raise FetchError(f"none of the {malformed} selected link(s) has a usable title and URL on {response.url}")
    postings = [posting for _, posting in best.values()] + others
    if prefix := str(options.get("title_prefix") or "").strip():
        for posting in postings:
            posting.title = f"{prefix} {posting.title}"
    return postings


def _different(a: str, b: str) -> bool:
    a, b = normalise_title(a), normalise_title(b)
    return a not in b and b not in a


def _select_links(roots: list[Tag], base: str, page_url: str, options: dict) -> tuple[list[tuple[Tag, str]], int]:
    """(link, absolute URL) of every posting link, and how many selected links had no usable URL."""
    selector, pattern, exclude = (options.get(k) for k in ("link_selector", "link_pattern", "exclude_pattern"))
    links: list[tuple[Tag, str]] = []
    malformed = 0
    for link in (link for root in roots for link in root.select(selector or "a[href]")):
        href = link.get("href") or ""
        if href.strip().lower().startswith(("mailto:", "tel:")):
            continue
        url = absolute(base, href)
        if not url:
            malformed += bool(selector)
            continue
        if pattern and not re.search(pattern, url, re.I):
            continue
        if exclude and (re.search(exclude, url, re.I) or re.search(exclude, text_of(link), re.I)):
            continue
        if not selector and not pattern and not _looks_like_advert(link, url, page_url):
            continue
        links.append((link, url))
    return links, malformed


def _looks_like_advert(link: Tag, url: str, page_url: str) -> bool:
    if normalise_url(url) == normalise_url(page_url) or SOCIAL.search(url):
        return False
    if link.find_parent("nav") or (link.find_parent(["header", "footer"]) and not link.find_parent(["article", "main"])):
        return False
    if _is_pdf(url):
        return True
    target, page = urlsplit(url), urlsplit(page_url)
    if (target.netloc, target.path.rstrip("/").lower()) == (page.netloc, page.path.rstrip("/").lower()):
        # Paging, filters, "print": the URL looks like an advert only because the page's own does.
        return bool(ADVERT.search(text_of(link)))
    if ADVERT.search(" ".join(_labels(link))):
        return True
    return bool(ADVERT.search(unquote(f"{target.path} {target.query}").replace("_", " ")))


def _is_pdf(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(".pdf")


def _is_generic(text: str) -> bool:
    if re.match(r"(https?://|www\.)\S+$", text.strip(), re.I):
        return True
    return all(word in GENERIC or word.isdigit() for word in normalise_title(text).split())


def _labels(link: Tag) -> list[str]:
    """Names the link gives itself, best first: text, image alt, title, aria-label."""
    images = [image.get("alt") for image in link.find_all("img")]
    labels = [text_of(link), *images, link.get("title"), link.get("aria-label")]
    return [" ".join(label.split()) for label in labels if label]


def _title(link: Tag, url: str, card: Tag | None) -> tuple[int, str]:
    """(quality, title); the title is "" if nothing usable was found."""
    text = text_of(link)
    candidates = [(4, text_of(heading)) for heading in link.find_all(HEADINGS)]
    candidates += [(3 if label == text and len(text) <= MAX_TITLE else 2, label) for label in _labels(link)]
    for rank, label in candidates:
        if not _is_generic(label):
            return rank, label[:MAX_TITLE].strip()
    if nearby := _nearby_title(link, card):
        return 1, nearby[:MAX_TITLE].strip()
    if _is_pdf(url):
        name = unquote(urlsplit(url).path).rsplit("/", 1)[-1][:-4]
        if name := " ".join(re.sub(r"[-_\s]+", " ", name).split()):
            return 0, name[:MAX_TITLE].strip()
    return 0, text[:MAX_TITLE].strip()


def _nearby_title(link: Tag, card: Tag | None) -> str:
    """Heading of the card, else the first cell of its table row or the text of its list item,
    else the closest heading before or around the link."""
    before = link.find_all_previous(HEADINGS)
    candidates = before
    if card:
        inside = card.find_all(HEADINGS)
        row = {"tr": card.find_all(["td", "th"]), "li": [card]}.get(card.name, [])
        candidates = [h for h in before if any(h is i for i in inside)] + inside + row + before
    for tag in candidates:
        own_text = " ".join(" ".join(s for s in tag.strings if not any(p is link for p in s.parents)).split())
        if not _is_generic(own_text):
            return own_text
    return ""


def _container(link: Tag, url_of: dict[int, str]) -> Tag | None:
    """Closest list item, table row, article, paragraph or card that belongs to this posting alone."""
    for parent in link.parents:
        is_card = parent.name == "div" and any(CARD.fullmatch(c) for c in parent.get("class") or [])
        if not is_card and parent.name not in ("li", "tr", "article", "p"):
            continue
        if any(url_of.get(id(a), url_of[id(link)]) != url_of[id(link)] for a in parent.find_all(True)):
            return None
        if parent.name == "p" and text_of(parent) == text_of(link) and _is_generic(text_of(link)):
            continue  # <p><a>Read more</a></p> inside a card
        return parent
    return None


def _snippet(card: Tag | None, title: str) -> str:
    if card is None:
        return ""
    text = " ".join(" ".join(visible_lines(card)).replace(title, "", 1).split())
    if _is_generic(text):
        return ""
    return text if len(text) <= MAX_SNIPPET else text[:MAX_SNIPPET - 3].rstrip() + "..."
