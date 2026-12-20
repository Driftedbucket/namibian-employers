# Recon: telecom-it

All requests: 2026-12-20, plain GET, UA `namibia-job-watcher/1.0`, redirects followed, TLS verified (no TLS problems on any host).
"Stable" = visible text (or JSON body) was identical in two fetches minutes apart; stability over days is unverified.

## MTC
MTC has four separate places; the registry had none.

### MTC Bursary 2027 (open now)
- status: works
- tested: https://pravaone.io/mtc-bursary/ -> 200, no redirect. robots.txt: 200, only `/wp/wp-admin/` disallowed. Linked from the mtc.com.na home page.
- what is there: static HTML, one programme page. Quote: "Online bursary applications are now open. The deadline for all applications is 28 January 2027 at midnight, Namibia time." Apply link: https://platform.pravaone.io/applicant/bursaries/mtc-bursary-2027 (behind a session check).
- data shape: `main` = 1 match and holds the text. Stable.
- recommendation: enable `html_links`, `url: https://pravaone.io/mtc-bursary/`, `content_selector: main`, `link_pattern: '/applicant/bursaries/'` (1 link in page: text "Apply now", so the title alone says nothing)
- could not verify: whether the same URL is reused for the 2028 call.

### MTC bursary page on mtc.com.na
- status: works, but stale
- tested: https://www.mtc.com.na/corporate/bursaries -> 200. https://www.mtc.com.na/careers -> 404. robots.txt: 404 (no restrictions).
- what is there: static "MTC Bursaries for 2026" text, still the previous cycle; form `https://www.mtc.com.na/uploads/downloads/bursary/mtc_bursary_application_form_2026.pdf`.
- data shape: `a[href*="/uploads/downloads/bursary/"]` = 2 matches (same PDF twice, texts "download here" / "Download"). `section` = 2 matches, first empty, second holds the text. No `main` or `#content`. Stable.
- recommendation: enable `html_links`, `url: https://www.mtc.com.na/corporate/bursaries`, `content_selector: section`, `link_pattern: '/uploads/downloads/bursary/'`. Second to the PravaOne page.

### National Internship Programme (NNIP, run by MTC)
- status: needs-js for the page; the JSON endpoint behind it works
- tested: https://nationalinternship.mtc.com.na/ -> 200, empty Angular shell (`/robots.txt` returns the same shell, so no robots rules). https://apinationalinternship.mtc.com.na/availableInternships/getAllOpenAvailableInternships -> first try timed out after 25 s with 0 bytes, then 200 in 0.23 s and 0.24 s. API `/robots.txt` -> 404.
- what is there: 24 open internships from many employers. The app's unguarded `/internships` route calls this endpoint with its auth flag off; no login was used. Examples: id 1162 "Information Communication Technology" (Business and Intellectual Property Authority, closes 2027-01-08); id 1119 "Geoinformation Technology" (Ministry of Industries Mines and Energy, closes 2026-12-31); id 1176 " Finance & Admin Intern : Accounting, Finance,Business Administration or related fields".
- data shape: `{"message", "openAvailableInternship": [...]}`; item keys used: `id`, `internship_name`, `company_name`, `town_city`, `number_of_positions`, `date_posted`, `closing_date`, `pdf_file`. Stable.
- privacy: items also carry names, phone numbers and emails (`contact_*`, `supervisor_*`, `company_email`, `registration_number`). Keep only the keys above; never store the raw body in state or fixtures (repo is pushed to GitHub).
- matching: titles are often bare fields of study. "Information Communication Technology" matches no current include word in config.yaml ("ICT" and "information technology" do not match it) and has no "intern" in it. Prefix titles with "Internship: " or treat all items as programme, then filter by field.
- recommendation: enable with a JSON fetcher: list path `openAvailableInternship`, id `id`, title `internship_name`, employer `company_name`, location `town_city`, closing `closing_date`; item link https://nationalinternship.mtc.com.na/internships. Needs a retry.
- could not verify: direct PDF links (the app downloads via POST, not tried); the other API endpoints were not called.

### MTC vacancies (JobPortunities)
- status: works (JSON), but no MTC jobs now
- tested: MTC's "Vacancies" link https://jobportunities.net/jobs_search.aspx -> 404. Current page https://jobportunities.net/Pages/Search-Jobs/ -> 200, list loaded by JS from https://jobportunities.net/api/jobs (200, JSON, up to 4.2 s). robots.txt: `User-agent: *` Allow `/`, with `Content-Signal: search=yes,ai-train=no,use=reference`; many named AI bots are disallowed, this UA is not.
- what is there: 15 vacancies from 9 Namibian employers, none from MTC; `search=MTC` -> totalCount 0. Example: jobId 3017 "Advisor - Municipal Digitalization & Smart City – Lüderitz" (GIZ Namibia).
- data shape: `{"items", "totalCount", "totalPages", "page", "pageSize"}`; item `jobId`, `title`, `employer`, `country`, `region`, `town`, `categories`, `closingDate`, `creationDate`. `search=` filters (GIZ -> 3); `q=` is ignored. `applicantCount` is likely volatile: do not hash it. `detailsUrl` was 404 on the one tried; use `https://jobportunities.net/Pages/Search-Jobs/Details/?jobId=<jobId>` (200, JS page).
- recommendation: enable with a JSON fetcher as a small aggregator: `https://jobportunities.net/api/jobs?country=Namibia&page=1&pageSize=50`, list path `items`, id `jobId`.
- could not verify: that MTC still posts there; `employer` filter value for MTC.

## Telecom Namibia
### Careers portal
- status: works, empty now
- tested: https://training.telecom.na/ -> 200. https://training.telecom.na/recruitment/ ("All vacancies") -> 200, identical apart from the CSRF token. robots.txt: 404.
- what is there: server-rendered; "No vacancies available" / "Check back soon or contact our recruitment team for updates."
- data shape: `#vacancies` = 1, `#vacancies h3` = 1 ("No vacancies available"), `#vacancies a[href]` = 0. The CSRF token is in an attribute, not visible text. Stable.
- recommendation: enable `html_links`, `url: https://training.telecom.na/recruitment/`, `content_selector: '#vacancies'`, `link_selector: '#vacancies a[href]'`
- could not verify: markup and links of a real posting, so link extraction is a guess; text-change detection is the dependable part.

### Corporate vacancies page
- status: works (PDF adverts)
- tested: https://telecom.na/vacancies -> 200. robots.txt: 200, Joomla default; neither `/vacancies` nor `/images/` is disallowed.
- what is there: 1 advert, "CHIEF FINANCE OFFICER" -> `/images/company/vacancies/CFO_-_A5_ADVERT.pdf` (200, text extractable), "CLOSING DATE: 25 September 2026", so expired adverts stay up.
- data shape: `a[href*="/images/company/vacancies/"]` = 1; `[itemprop=articleBody]` = 1. Stable.
- recommendation: enable `html_links`, `url: https://telecom.na/vacancies`, `link_pattern: '/images/company/vacancies/'`, `content_selector: '[itemprop=articleBody]'`

### https://telecom.na/careers
- 200, static description of career areas (page 5, `?start=4`, lists graduate programmes in general terms). No postings.
- recommendation: disable (not a listing)

## Paratus Namibia
- status: works, but the registry URL is the wrong page
- tested: https://paratus.africa/namibia/vacancy/ -> 200, 880 KB, says "There are no new positions available at the moment." Its own menu links to https://jobs-na.paratus.africa/jobs -> 200, which has jobs. robots.txt: both hosts 200, nothing disallowed. `/jobs/feed` -> 404.
- what is there: Odoo portal, server-rendered, 3 jobs: "Senior System Analyst / Feature Analyst" `/jobs/senior-system-analyst-feature-analyst-2`; "Creditors Clerk" `/jobs/creditors-clerk-36`; "Senior Sales Executive" `/jobs/senior-sales-executive-38`.
- data shape: `#jobs_grid a[href]` = 3; title `a[href^="/jobs/"] h3` = 3; `.o_job_infos` = 3. The link text is title + summary + due date, so take the `h3` if possible. Stable.
- recommendation: enable `html_links`, `url: https://jobs-na.paratus.africa/jobs`, `link_selector: '#jobs_grid a[href]'`, `content_selector: '#jobs_grid'`. Or `aggregator`: item `#jobs_grid a[href]`, title `h3`. Disable the old URL.
- could not verify: pagination with more jobs; the empty-list markup.

## Loop Technologies (board `altusict`) and WCE (board `wce-com`)
- status: works (public JSON)
- tested: https://www.careers-page.com/altusict and https://www.careers-page.com/wce-com -> 200. `https://www.careers-page.com/api/v1.0/c/<slug>/jobs/?page_size=50&page=1` -> 200 JSON for both. Unknown slug -> 404 `{"detail":"No ClientPortalSettings matches the given query."}`. robots.txt: 404.
- what is there:
  - `altusict` is the board of ALTUS ICT, not a Loop board. 1 job: "Senior ICT Infrastructure Engineer" `/altusict/job/RY64594R`. The Loop "Software Development Intern" advert (`/altusict/job/L9W6VWV6`, seen in search results) is now 404.
  - `wce-com` (Windhoek Consulting Engineers): 1 job, "Graduate Training Programme 2027" `/wce-com/job/RY98W5WR`. Its text says closing date 23 October 2026, so it is expired but still listed. Engineering fields only.
- static HTML or JSON: both. The server puts the jobs in the HTML inside a Vue `<template>`; the page's script calls the JSON endpoint only for search and paging. `html_links` will not work well: BeautifulSoup (lxml and html.parser) returns empty `get_text()` for those links, and CSS `select('a[href*="/job/"]')` returns 0 although `find_all` finds 2 per board.
- data shape: `{"count", "next", "previous", "results": [...]}`; item `id`, `hash`, `position_name`, `description` (HTML), `country`, `state`, `city`, `location_display`. No date fields. Job URL: `https://www.careers-page.com/<slug>/job/<hash>`. `altusict` body stable (`wce-com` fetched once).
- recommendation: enable both with one JSON fetcher; only the slug differs. Follow `next` while it is not null.
- could not verify: paging (both have 1 job); that Loop still hires through this board.
