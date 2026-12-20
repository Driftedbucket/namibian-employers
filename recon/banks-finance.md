# Recon: banks-finance

All checks 2026-12-20, plain HTTP, UA `namibia-job-watcher/1.0`, no TLS errors seen. Selectors were run with bs4/lxml on
the captured pages. "Stable" means two fetches minutes apart gave identical visible text; behaviour over days is not verified.
YAML option names for `aggregator` and `workday` are proposals (those fetchers did not exist in the repo when this was written).

Open now and relevant (from the live sources below):
- Bank of Namibia: 14 internships incl. Software Developer, Cybersecurity, Information Technology, IT/Data Science; close 15 January 2027.
- Standard Bank Namibia: "STEM" (STEM Academy: cyber, software dev, data science, systems and networking), released 2026-12-11; no closing date in the API text.
- SanlamAllianz bursary (courses include "Business Computing and IT"); closes 19 January 2027.
- Capricorn Asset Management Young Talent Development Programme; apply by 15 January 2027.

## Standard Bank Namibia
- status: works (SmartRecruiters; the registry URL is only the bank home page)
- tested: `https://www.standardbank.com.na/` 200 -> `/namibia/personal`, careers link goes to `https://www.standardbank.com/sbg/standard-bank-group/careers` (200, no static Namibian list). `https://api.smartrecruiters.com/v1/companies/StandardBankGroup/postings?country=na&limit=100` 200 JSON. Company id came from search results and was confirmed by the API reply. api.smartrecruiters.com/robots.txt: `User-agent: *` `Disallow: /` (only LinkedInBot allowed); same situation as the existing De Beers source, which sets `robots: false`.
- what is there: `totalFound` 4, all `location.country` = `na`:
  - "STEM" -> https://jobs.smartrecruiters.com/StandardBankGroup/744000166654227-stem (200)
  - "Manager, Platinum Banking " id 744000165964914
  - "Consultant, Universal Customer (Rosh Pinah)" id 744000165959370
  - "Analytics & Insights Manager" id 744000165912909
- data shape: `content[]` with `id`, `name`, `location.{city,country,fullLocation}`, `releasedDate`, `ref`. Detail at `/postings/<id>` has `postingUrl`, `applyUrl`, `jobAd.sections.*.text`.
- NOTE: the title is just "STEM"; "internship/software/data" appear only in the detail text ("3-6 months STEM Academy ... Cyber Security, Software Development, Data Science, Systems & Networking ... 3rd or 4th year ... 75% or higher"). A title-only keyword filter misses it: add `stem` as a keyword or fetch details.
- recommendation: enable
  ```yaml
  type: smartrecruiters
  url: https://jobs.smartrecruiters.com/StandardBankGroup
  company: StandardBankGroup
  country: na
  robots: false
  ```
- could not verify: whether every Namibian programme is posted there. Past PDF adverts under /static_file/Namibia/Personal/pdfs/ were seen in search results only; no index page for them found.

## FNB Namibia / FirstRand
- status: works (Workday JSON)
- tested: `https://www.fnbnamibia.com.na/fnb-careers/index.html` 200, "Register now!" links to `https://firstrand.wd3.myworkdayjobs.com/FRB`. fnbnamibia robots.txt: 404.
- host `firstrand.wd3.myworkdayjobs.com`, tenant `firstrand`, site `FRB`. robots.txt 200: Allow /FRB/ and /UnbrandedExtCareers/, Disallow /refreshFacet/; /wday/cxs/ is not mentioned (so not disallowed).
- endpoint: `POST https://firstrand.wd3.myworkdayjobs.com/wday/cxs/firstrand/FRB/jobs`, JSON headers, no cookie or token needed. Body as briefed -> 200, `total` 80 (all countries), 20 postings.
- limit to Namibia (confirmed): `"appliedFacets":{"locationCountry":["db69d446446c11de98360015c5e6daf6"]}` -> 200, `total` 6, all Namibian. The facet sits nested: `facets[]` item `facetParameter: locationMainGroup` -> `values[]` item `facetParameter: locationCountry` -> value "Namibia". City facet `primaryLocation`: Windhoek `6450b01b9917101d4b5dbae17b240000`, Oshikango `e318170c65ef1001d8f76f47c2300000`.
- `searchText: "Namibia"` -> total 7, including a false positive (Johannesburg, RMB). Use the facet.
- response shape: `{total, jobPostings[], facets[], userAuthenticated}`; posting = `{title, externalPath, bulletFields}`, bulletFields = [city, country, req id, (contract type), (franchise)], variable length. There is NO `postedOn` or `locationsText` in this tenant's list; do not require them.
- public URL = `https://firstrand.wd3.myworkdayjobs.com/FRB` + `externalPath` (confirmed 200, and equal to the API's own `externalUrl`).
- detail = `GET https://firstrand.wd3.myworkdayjobs.com/wday/cxs/firstrand/FRB` + `externalPath` -> `jobPostingInfo` with `jobDescription` (HTML), `startDate`, `endDate`, `country`, `externalUrl`. `postedOn` ("Posted 5 Days Ago") and `timeLeftToApply` change daily: never hash them.
- pagination gotchas (confirmed): `limit` 50 -> HTTP 400 (20 works; the exact maximum was not probed). With `offset` 20 the reply has `total: 0` and empty `facets` but 20 postings: read `total` from the first page only.
- current Namibian postings: "Contractor" /job/Windhoek/Contractor_R56098; "Fraud Investigator" /job/Windhoek/Fraud-Investigator_R56100; "Branch Manager" /job/Oshikango/Branch-Manager_R56119; "Information Security Specialist" /job/Windhoek/Information-Security-Specialist_R56066; "Commercial Sales Broker-1" R55920; "Senior Business and Commercial Credit Manager" R55851. No intern/graduate role now.
- recommendation: enable
  ```yaml
  type: workday
  url: https://firstrand.wd3.myworkdayjobs.com/FRB
  host: firstrand.wd3.myworkdayjobs.com
  tenant: firstrand
  site: FRB
  facets: {locationCountry: [db69d446446c11de98360015c5e6daf6]}
  ```
- captures: fr_all.json, fr_all_p2.json, fr_namibia.json, fr_search_namibia.json, fr_limit50.json (the 400), fr_detail.json, fr_public.html, fr_robots.txt
- could not verify: whether the graduate programme (FirstJob) is posted on FRB; behaviour of the facet when Namibia has 0 postings; whether GitHub Actions IPs get the same access (another Workday tenant, Old Mutual, challenged us). The second site `UnbrandedExtCareers` was not queried.

## Nedbank Namibia
- status: works (SuccessFactors search, static HTML); the registry URL is dead
- tested: registry URL `/group/careers/graduates-and-bursaries.html` 404. `/group/careers/banking-jobs.html` 200 links "Browse jobs" to jobs.nedbank.co.za. `https://jobs.nedbank.co.za/search/?q=&locationsearch=Namibia` 200 (`locationsearch=Windhoek` gives the same 4). robots.txt: /search/ and /job/ not disallowed.
- what is there: "Results 1 - 4 of 4": "Multi-Skilled Consultant (Grove Mall Branch)" /job/Windhoek-Multi-Skilled-Consultant-%28Grove-Mall-Branch%29/1448594833/; "Head: Planning Analysis & Business Partnering" /job/.../1467604333/; "Senior Financial Officer" /job/.../1467185733/; "Multi-skilled Consultant: Maerua Mall" /job/.../1449777333/
- data shape: `tr.data-row` 4; `span.jobTitle.hidden-phone a.jobTitle-link` 4 (plain `a.jobTitle-link` gives 8, each job twice); `.jobLocation` "Windhoek, NA"; `.jobDate`. Row text stable.
- The careers pages (young-professional-jobs, it-analysis-and-project-jobs) are marketing text with no vacancies or application links.
- recommendation: enable
  ```yaml
  type: html_links
  url: https://jobs.nedbank.co.za/search/?q=&locationsearch=Namibia
  link_selector: span.jobTitle.hidden-phone a.jobTitle-link
  ```
  Use links only. If text hashing cannot be turned off, set `content_selector: span.jobTitle.hidden-phone` (4 matches).
- could not verify: paging parameter (only 4 results); whether the internship/bursary programmes are posted there (search results mention e-mail applications to learninganddevelopment@nedbank.com.na; that page is now 404).

## Bank Windhoek / Capricorn Group
- status: works (the visible search page is JS, but its list endpoint returns static HTML by GET)
- tested: `https://careers.bankwindhoek.com.na/` and `https://careers.capricorn.com.na/` 200; `?controller=Page&name=jobsearch` 200 but with no jobs in the HTML. Endpoint read from the site's list.js and confirmed: `https://careers.capricorn.com.na/?controller=Listings&method=get&entity=listings&wrap=false&batch=1&batchsize=100` 200. robots.txt on both: returns the HTML home page (no rules).
- what is there: Capricorn 10 postings, Bank Windhoek 5; the Bank Windhoek 5 are all in the Capricorn 10 with the same listing ids. Examples: "Young Talent Development Programme - Capricorn Asset Management" ?controller=Listings&method=view&listingid=0f8b2fef-0d58-47d4-a4dc-4a6b5d6d706e; "Service Desk Agent (SP3) - IT Service Management" ...listingid=8c0a664c-df09-42b2-97fa-4d93d56ddaa3; "Feature Analyst: Senior (SP7) - IT: Enterprise Services Platform" ...listingid=7693357c-2232-4d02-97f0-b5c1a3d0eb57.
- data shape: `.view-data-row` 10; `h5.mb-1 a` 10 (title and link); row text holds reference, "Apply by:", location, brand. `data-recordcount="10"` on `.list-items-container`. hrefs are relative (`?controller=...`) and resolve against the host root; detail page confirmed 200. Response byte-identical on refetch.
- recommendation: enable Capricorn only (superset; enabling both duplicates alerts)
  ```yaml
  type: aggregator   # or html_links with link_selector: h5.mb-1 a
  url: https://careers.capricorn.com.na/?controller=Listings&method=get&entity=listings&wrap=false&batch=1&batchsize=100
  item: .view-data-row
  title: h5.mb-1 a
  link: h5.mb-1 a
  snippet: p    # 1 per row; it omits the "Apply by" date, which is in the rest of the row text
  ```
- could not verify: that the Bank Windhoek list is always a subset; batch=2 paging. pnet.co.za mirror not tested (not needed).

## Bank of Namibia
- status: works. Three separate feeds.
- robots: www.bon.com.na/robots.txt 404; services.bon.com.na/robots.txt 404.
- Vacancies: `https://www.bon.com.na/Vacancies.aspx` 200 but the list is loaded by JS. Two usable sources behind it:
  1. `https://services.bon.com.na/recruitment/` 200, static HTML with 14 cards (best: has closing dates)
  2. `https://services.bon.com.na/nieis-web-scraper/getjobs` 200 JSON array of `{title, url}`, 14 items, byte-identical on refetch. This is the one the page calls.
  - (`.../bonwebsiteapi/documents/VacancyListing`, also referenced by the page, returns an iisnode error with HTTP 200: broken, do not use.)
- postings: "Internship: Software Developer" /recruitment/Application/Application/7d8288bb-a7f1-495c-5014-08df5b56f02e?area=Recruitment (200, "Closing Date: 15 January 2027"); "Internship: Cybersecurity" .../35752324-e460-4e15-5011-08df5b56f02e; "Internship: It; Data Science/Statistics; Accounting/Forensic Accounting/Auditing" .../62948118-ea56-44f1-5012-08df5b56f02e; "Internship: Information Technology".
- data shape: `.customCard-design` 14, `h5.card-title` 14, `a.card-link` 14 (its text is only "View Details & Apply"; the outer card `a` has the same href, so plain link extraction sees 28). Page text stable.
- recommendation: enable
  ```yaml
  type: aggregator
  url: https://services.bon.com.na/recruitment/
  item: .customCard-design
  title: h5.card-title
  link: a.card-link
  snippet: .card-body
  ```
- GAP: `https://www.bon.com.na/Knowledgehub/Graduate-Accelerated-Program-(GAP)-Applications.aspx` 200, static text for the closed cycle ("Closing Date: 22 October 2025"). `#mainContentWrapper` 1 match, stable. Enable as change detection:
  ```yaml
  type: html_links
  url: https://www.bon.com.na/Knowledgehub/Graduate-Accelerated-Program-(GAP)-Applications.aspx
  content_selector: "#mainContentWrapper"
  ```
- Undergraduate bursary: the page is an Angular app (needs JS), but its content file is static JSON: `https://services.bon.com.na/undergraduate-bursaries/assets/home-page-content.json` 200, `closing.closingDate` "2026-10-30T00:00:00Z" (closed), `fields.items` include Artificial Intelligence, Management Information Systems, Digital Forensics. Postgraduate: same at `/postgraduate-external/assets/home-page-content.json` 200 (Data Science, AI/ML, Cybersecurity); its app text says closing 17 November 2026, passed. Recommendation: watch both for changes (needs a JSON/text hash; does the fetcher accept application/json?). `https://www.bon.com.na/About-Us/Opportunities.aspx` is only a link hub.
- could not verify: empty-state text of the recruitment page. The site shows "There are currently no vacancies being advertised" on Vacancies.aspx when getjobs is empty or fails.

## Development Bank of Namibia
- status: blocked by robots.txt (the list itself is static HTML)
- tested: `https://www.dbn.com.na/` 200, menu links Vacancies -> `https://dbn.erecruit.co/candidateapp/?Source=DBN%20Website` and Graduate Programme -> `https://dbn.graduate.erecruit.co/candidateapp/?Source=DBN%20Website` (each 200 -> `/candidateapp/jobs/browse`). `https://www.dbn.com.na/vacancies/` is 404 although the home page links it. www.dbn.com.na robots allows normal pages. Both erecruit.co hosts: `User-agent: *` `Disallow: /`. (Each page was loaded once, in the same run that first fetched robots.txt; not requested again.)
- what was there: no postings. All category counts 0: "Technology and Information (0)"; graduate site "Internships (0)", "Youth Programme (0)".
- recommendation: manual-only (robots disallows automated access). Check the two links by hand.
- could not verify: what a posting looks like.

## NAMFISA
- status: works, currently empty
- tested: registry URL `/graduate/` 404; `https://www.namfisa.com.na/` 200 (DNS failed once, then worked), "Careers" links to `https://namfisajobs.mcidirecthire.com/`. `https://namfisajobs.mcidirecthire.com/Vacancy` 200. robots.txt on that host 404; www.namfisa.com.na robots allows all but /wp-admin/.
- what is there: no vacancies; `#vacancyResultsContainer_0` is empty, location/department filters have only "All". Job types offered: "Graduate", "Internship".
- data shape: postings are injected by JS from `GET /Vacancy/Vacancies` (params PageNumber, GroupID, EncryptedGroupName, ...). `/Vacancy/Vacancies?PageNumber=1&GroupID=0` returned 200 with an empty body, consistent with zero vacancies but not proof that the call is complete. Page text stable.
- recommendation: enable as change detection, low confidence
  ```yaml
  type: html_links
  url: https://namfisajobs.mcidirecthire.com/Vacancy
  ```
  The filter dropdowns may change when a vacancy appears (unverified). If the NamRA recon (same platform) confirms the parameters of `/Vacancy/Vacancies`, reuse that here.
- could not verify: posting markup and link format; whether EncryptedGroupName is required.

## Old Mutual Namibia
- status: vacancies blocked; bursary page works
- tested: `https://www.oldmutual.com.na/careers/` 200 links to `https://oldmutual.wd3.myworkdayjobs.com/Old_Mutual_Careers`; `https://www.oldmutual.com.na/vacancies` redirects there -> 429, Cloudflare "Security Check - Enable JavaScript and cookies to continue". The host's robots.txt gave the same 429. Not pursued further. www.oldmutual.com.na/robots.txt returns an HTML page (no rules).
- what is there: `https://www.oldmutual.com.na/careers/bursaries` 200, static text, no closing date ("Apply for our bursaries today!"; Mathematics, Statistics, Actuarial Science).
- data shape: `section#blt7412dba5f7af5024` 1 match (CMS-generated id, may change); whole-page text stable (63 lines).
- recommendation: Workday disabled (bot protection); optional low-priority `type: html_links`, `url: https://www.oldmutual.com.na/careers/bursaries`, no content_selector.
- could not verify: the cxs JSON endpoint for tenant `oldmutual`, site `Old_Mutual_Careers` (not tried, because the host challenged us); Namibian postings.

## Sanlam Namibia (now SanlamAllianz Namibia)
- status: works at a new domain; the registry URL is dead
- tested: `https://www.sanlam.com/namibia/about/careers` and the old sanlam.co.za Namibia pages redirect to the South African home page `https://www.sanlamonline.co.za` (200, no Namibian content). `https://sanlamallianz.com.na/careeropportunities` 200 and `https://sanlamallianz.com.na/bursary` 200. robots.txt: `Disallow:` (allows all).
- vacancies: static table: "Administration Specialist" https://careers.sanlamcloud.co.za/job/Administration-Specialist/34839-en_GB/ (22 December 2026); "Branch Consultant: Grootfontein" https://careers.sanlamcloud.co.za/job/Branch-Consultant-Grootfontein/34948-en_GB/ (31 December 2026).
- data shape: `.sanlam-content table tr:has(a[href*="careers.sanlamcloud.co.za"])` 2 rows; title in the first `td`, expiry in the last. Link text is the bare URL, so html_links would give URL titles; use aggregator. Older links used `/job-invite/<id>/`; the selector covers both.
- bursary: "Applications close: 19 January 2027"; NUST/UNAM/IUM, second to final year, 65%+. `.bursary-page` 1 match. Both pages' text stable.
- recommendation: enable two sources
  ```yaml
  - type: aggregator
    url: https://sanlamallianz.com.na/careeropportunities
    item: '.sanlam-content table tr:has(a[href*="careers.sanlamcloud.co.za"])'
    title: td:first-child
    link: a
    snippet: td:last-child
  - type: html_links
    url: https://sanlamallianz.com.na/bursary
    content_selector: .bursary-page
  ```
- could not verify: internship adverts; careers.sanlamcloud.co.za itself (not loaded).

## Momentum Metropolitan Namibia
- status: blocked by robots.txt
- tested: `https://www.momentum.com.na/` -> `https://www.momentummetropolitan.com.na` 200; `/careers/` 200, static, "To see all vacancies please follow the below link" -> `https://momentummetropolitan-africa.erecruit.co/candidateapp/Jobs/Browse`, whose host redirects to momentumgroupltd-africa.erecruit.co: robots `User-agent: *` `Disallow: /`. The list was not loaded. www.momentummetropolitan.com.na robots.txt 404.
- recommendation: manual-only. The careers page itself has no postings, so watching it adds nothing.
- could not verify: any posting.

## Allan Gray Namibia
- status: blocked
- tested: `https://www.allangray.com.na/` 200 (first request, no careers link in the HTML); then `/contact-us/`, `/careers/` and `https://www.allangray.co.za/careers/` all returned 200 with a "Radware Page" bot challenge. A 200 status hides the block. robots.txt does not disallow careers pages.
- recommendation: disable (bot protection); manual-only: https://www.allangray.co.za/careers/
- could not verify: whether a Namibian careers page or GAP intake exists (`/careers/` was a guess; the challenge hides whether it exists).

## PwC Namibia
- status: blocked
- tested: `https://www.pwc.com/na/careers`, `/na/en/careers.html`, `/na/en/careers/experienced-professionals/current-vacancies.html`: all 403 "Access Denied" (AkamaiGHost). robots.txt 200, does not disallow /na/.
- recommendation: disable (blocked); manual-only: https://www.pwc.com/na/en/careers.html
- could not verify: page content, bursary PDFs, the online application portal.

## Trustco Group
- status: email-only
- tested: `https://tgh.na/` -> `https://www.tgh.na/` 200; `https://www.tgh.na/careers/` 200. robots.txt: Crawl-delay 10, /careers/ allowed.
- what is there: no list: "submit their applications for vacancies, as advertised in the media from time to time"; CVs to hr@tgh.na. No PDF links on the page.
- data shape: `article#post-8 .entry-content` 1 match, stable. The page footer lists dated "Recent Posts" (SENS announcements) that would cause false alerts without the selector.
- recommendation: manual-only; optional low-priority `type: html_links`, `url: https://www.tgh.na/careers/`, `content_selector: "article#post-8 .entry-content"`.
- could not verify: whether the MICT internship programme still exists.
