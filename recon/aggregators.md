# Recon: aggregators

Tested 2026-12-20 from a home connection on Windows (not from a GitHub Actions runner), User-Agent `namibia-job-watcher/1.0`.

## NUST Cooperative Education Unit (WIL ads)
- status: dead at the moment (server misconfiguration; may come back)
- tested:
  - `https://ceu.nust.na/node?page=0` to `page=4`, `/rss.xml`, `/robots.txt`: all fail TLS verification, no HTTP response. The server presents a valid Let's Encrypt certificate for the wrong host: CN and only SAN `dsmlai.nust.na`, issued 2026-11-25, expires 2027-02-23. DNS: `ceu.nust.na` is an alias of `websrv01.nust.na`, 196.216.167.98.
  - `http://ceu.nust.na/`: port 80 connection times out (21 s).
  - Diagnostic only, certificate verification turned OFF (5 public GETs, no credentials): `/node?page=0` -> 301 to `/node/?page=0` -> 403; `/index.php/node?page=0` -> 404; `/` -> 200 but it is the 2022 "International Conference on Data Science, Machine Learning and Artificial Intelligence" (DSMLAI) site; `/robots.txt` -> 200, a Drupal default (that of the DSMLAI site, not CEU).
- what is there: no CEU content is served over HTTPS at that name. `www.nust.na` (200) still links "Internships" and "CE" to `https://ceu.nust.na`, so no new address was found. `https://www.nust.na/taxonomy/term/367` ("Cooperative Education") lists one news article, no adverts.
- data shape: NOT CONFIRMED. No CEU page was retrieved, so there are no item/title/link/snippet selectors.
- recommendation: disable (type `aggregator` later). Do NOT set `verify_tls: false`: it would reach the wrong website, and watching `/` would look healthy while reading a conference page. Recheck in a browser; contact for the unit seen in search snippets: ceu@nust.na.
- could not verify: selectors, order of items, date of the newest advert, whether the listing has the ad text, robots.txt of the real CEU site. From the search engine index only (not loaded, dates unknown): `/node?page=N` existed to at least page 39; result titles such as "Work Integrated Learning (WIL) Internship Opportunity"; some adverts are PDFs, e.g. `/sites/default/files/2025-01/Work%20Integrated%20Learning%20Opportunity-NCRST.pdf`.
- knock-on: these registry employers have only a ceu.nust.na portal and lose coverage: Development Bank of Namibia, Adoremedia, TransNamib, NAMCOR, Meatco, Municipalities.

## The Namibian vacancies
- status: blocked (by robots.txt policy)
- tested: `https://www.namibian.com.na/vacancies-and-tenders/` -> 200, one GET. robots.txt: named crawlers only, then `User-agent: *` / `Disallow: /`, with the comment that others are "refused at the server". Python `RobotFileParser` returns False for the watcher on this page and on Job Finder. The page was fetched in the same batch as robots.txt, before the rule was read; no further requests were made.
- what is there: static HTML, 8 notices (4 vacancies, 4 tenders). Titles are only "Vacancy" / "Tenders"; the advert is a JPG scan. Newest vacancy: "Vacancy", Wednesday 5 August 2026, `https://www.namibian.com.na/notice/vacancy/`; then 16 July 2026, `/notice/vacancy-2/`.
- data shape (confirmed on the capture): `li.nam-notices__item` (8), `a.nam-notices__link`, `.nam-notices__label`, `.nam-notices__date`. The page header has today's date (volatile).
- recommendation: manual-only. robots.txt disallows it, and it would be useless anyway: no employer or job title in text, over four months stale.
- could not verify: Job Finder, `https://www.namibian.com.na/category/business/job-finder/` (linked in the menu, not fetched because of robots.txt); notice detail pages.

## PNet (Capricorn mirror)
- status: works
- tested: `https://www.pnet.co.za/cmp/en/Capricorn-6022/jobs` -> 200, no redirect, 627 KB, TLS fine. robots.txt: allowed (checked with `RobotFileParser`).
- what is there: static HTML, 1 posting ("Page 1 of 1"): "Credit Officer (RB4- RB6)- Ondangwa Branch", `https://www.pnet.co.za/jobs--Credit-Officer-RB4-RB6-Ondangwa-Branch-Ondangwa-Capricorn--4320501-inline.html`, "1 week ago".
- data shape (confirmed): item `article[data-at="job-item"]` (1); title and link `a[data-at="job-item-title"]` (1; absolute href ending in a numeric id); snippet `[data-at="jobcard-content"]` (present twice per card, use the first); `[data-at="job-item-location"]`, `[data-at="job-item-timeago"]`. "1 week ago", counters and the filter panel are volatile: do not hash page text.
- recommendation: enable, `html_links`, `link_selector: 'article[data-at="job-item"] a[data-at="job-item-title"]'`, no text hashing.
- could not verify: the page with zero postings; pagination.

## Renata (hirenata.com)
- status: dead (origin down during the test)
- tested: `https://hirenata.com/` (twice, minutes apart), `/robots.txt`, `https://www.hirenata.com/` -> all Cloudflare HTTP 522 (origin did not answer).
- what is there: nothing retrieved. Search index shows job pages such as `https://hirenata.com/jobs/9f221e80-603c-4c2e-b2f8-ff309b1cf12c` ("HR Administrator (Namibia)"); not loaded.
- data shape: unverified.
- recommendation: disable; recheck later.
- could not verify: everything, including whether FNB Namibia postings are there, robots.txt, and whether the outage is temporary.

## careers-page.com
- status: no-careers-page (no listing across companies)
- tested: `https://www.careers-page.com` -> 200, 2.9 KB Manatal landing page whose only page links go to manatal.com. `/robots.txt` -> 404. `https://www.careers-page.com/altusict` -> 200.
- what is there: the home page links to no Namibia-wide or cross-company listing, only per-company boards at `/<company>`. The altusict board says "1 Open Position", but the raw HTML contains no link with `/job/`, so the list itself seems to be loaded by JavaScript.
- data shape: no job selector in the static HTML of altusict; XHR endpoint not investigated.
- recommendation: disable as an aggregator; handle `/altusict` and `/wce-com` as employer sources.
- could not verify: `/wce-com`; the XHR endpoint.

# Suggestions (NOT in the registry)

## PNet, all of Namibia (best candidate)
- status: works. `https://www.pnet.co.za/results/in-namibia` -> 200, 1.1 MB, robots.txt allows.
- 25 cards on page 1, 14 on page 2 (`?page=2`, "Page 2 of 2"). Heading says 10 results for Namibia; the rest is remote/South African filler. Examples: "Graduate Intern X3, Windhoek Namibia" (Santam, 2 days ago, `https://www.pnet.co.za/jobs--Graduate-Intern-X3-Windhoek-Namibia-Windhoek-Santam-Insurance-Head-Office--4322753-inline.html`), "PROCUREMENT CO-ORDINATOR" (Santam, Windhoek).
- Same selectors as the Capricorn page (25 of 25 and 14 of 14 matched). `link_pattern: 'Namibia|Windhoek'` on the href keeps 8 of 25 on page 1 and 0 of 14 on page 2, so one GET of page 1 is enough today.
- Limits: not sorted by date; jobs whose slug names only another town are missed. The Capricorn Ondangwa posting is not in this list, so keep both pages.
- recommendation: enable, `html_links`, the link_selector above plus that link_pattern.

## Careers24, Namibia (second choice)
- status: works. `https://www.careers24.com/jobs/lc-namibia/` -> 200, robots.txt allows.
- 10 cards, newest first, but 9 are remote South African jobs. The one Namibian: "Service Centre Administrator (Fixed Term Contract)", posted 18 Dec 2026, `/jobs/adverts/2404584-service-centre-administrator-fixed-term-contract-namibia/?jobindex=4`.
- Confirmed: `.job-card` (10), `.job-card-head a[href*="/jobs/adverts/"]` (10). `link_pattern: '-namibia/'` keeps 1. The `?jobindex=N` part changes with position: strip it or postings will be reported as new repeatedly.
- could not verify: pagination; whether Namibian jobs in named towns get another slug.

## Rejected
- jobvacanciesinnamibia.com: works and has RSS, but newest item is 2026-03-09 and recent posts are mostly Canada/US/Germany articles, not Namibian adverts.
- unjobs.org/countries/namibia: robots.txt disallows all other agents. Not fetched.
- iagora.com: only robots.txt fetched; search results say employer names need registration. Not assessed.
- Guessed names jobsinnamibia.com, namibiajobs.com.na, jobs.com.na, myjob.com.na do not resolve; jobsnamibia.com fails the TLS handshake.
