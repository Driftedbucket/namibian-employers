# Recon: energy-transport-mining

All requests: 2026-12-20, plain GET, UA `namibia-job-watcher/1.0`, redirects followed, TLS verified (no certificate problems).
"Stable" = visible text was identical in two fetches minutes apart; stability over days is unverified.
Selector counts were checked with BeautifulSoup/lxml on the captured pages. The main options were then run through the uncommitted `fetchers/html_links.py` and `fetchers/aggregator.py` in the working tree, offline on the captured pages; the posting counts below come from those runs.

## NamPower
NamPower has its own recruitment portal (SAP SuccessFactors career site). The registry's "email" portal type is out of date.

### Recruitment portal
- status: works (empty today)
- tested, all 200 without redirect: https://recruitment.nampower.com.na/ , `/viewalljobs/`, `/search/`, `/go/Bursary/9848357/`, `/go/All-Nampower-Open-jobs/9842057/`, `/go/All-Nampower-Open-roles/9841957/`. robots.txt: 200, these paths are allowed; `/services/`, `/talentcommunity/`, `/applybutton/` and others are disallowed. `/sitemap.xml`: 200, zero URLs.
- what is there: no postings. `/go/` pages say "There are currently no open positions matching this category or location."
- trap: `/viewalljobs/` says "Results 1 - 3 of 3", but the 3 are category links, not jobs. Do not watch that page as a job list.
- data shape: `#noresults` = 1 on each of the three `/go/` pages. `#content` = 1. `tr.data-row` and `a.jobTitle-link` = 0 (no jobs to show). Stable.
- recommendation: enable two `html_links` sources with `content_selector: '#content'` and `link_pattern: '/job/'` (pattern unverified, 0 links today): `https://recruitment.nampower.com.na/go/Bursary/9848357/` and `https://recruitment.nampower.com.na/go/All-Nampower-Open-jobs/9842057/`. The text-change check is the safety net if the pattern is wrong.
- could not verify: markup and href format of a live posting; difference between "Open jobs" and "Open roles"; whether internships are posted here.

### Bursary information page
- status: works (information only)
- tested: https://www.nampower.com.na/CSI/Bursaries -> 200. robots.txt: 200, allowed.
- what is there: static text. "Bursary applications are advertised in October of every year." and "Vocational Training Bursary applications are advertised in January - February of every year." Fields named include data science and information technology.
- data shape: `main` = 1, `#NamPower-Bursary-Programmes` = 1, `#Vocational-Bursary-Scheme` = 1. Stable.
- recommendation: optional `html_links`, `content_selector: main`, `link_pattern: '/Media/Document/'` (run result: 2 links, the two bursary brochures). Lower priority than the portal.
- privacy: the page names enquiry contacts with phone numbers; keep them out of fixtures.

## Namport
- status: works
- tested: https://www.namport.com.na/careers/28/ -> 200. robots.txt: 200, `/careers/` allowed, `Crawl-delay: 5`.
- what is there: static table, 1 posting: "MARINE PILOT (UNRESTRICTED)", deadline 30-Apr-2027, href `careers/456/`.
- data shape: `#content_div table tbody tr` = 1 row; title `td:nth-of-type(1)`, deadline `td:nth-of-type(2)`, link `a[href]` (text is only "view").
- trap 1: the page has `<base href="https://www.namport.com.na/">`. The right URL is https://www.namport.com.na/careers/456/ (200, full advert). Resolved against the page URL it becomes `/careers/28/careers/456/`, which also returns 200 but serves the list page again. `html_links` honours `<base>`; `aggregator` (as of this run) does not and produced the wrong URL.
- trap 2: column 3 is "Days Left" (131), so the text changes every day.
- recommendation: enable `html_links`, `content_selector: '#content_div'`, `link_pattern: '/careers/\d+/'`. Run result: 1 posting, right title and right URL. The "Days Left" line changes daily; it is a bare number, so set `hash_text: false` if it causes noise. Do not use `aggregator` until it handles `<base>`.
- could not verify: whether the April internship adverts appeared in this table or only as PDF/social posts; markup with zero postings.

## TransNamib
- status: works (listing is HTML, adverts are PDF)
- tested: https://www.transnamib.com.na/career/ -> 200. robots.txt: 200, allowed.
- what is there: 2 postings: "MANAGER PROPERTY DEVELOPMENT" -> https://www.transnamib.com.na/wp-content/uploads/2026/10/Manager-Property-Development-TN2026-VacancyAd_.pdf and "MANAGER CORPORATE COMMUNICATIONS" -> https://www.transnamib.com.na/wp-content/uploads/2026/10/Manager-Corporate-Comms-TN2026-VacancyAd_.pdf . First PDF: HEAD 200, 2.7 MB; not downloaded, so text extraction is untested.
- data shape: `.entry-content .vc_row` = 3 (first is empty, skip rows without a link); title `h4`, link `a[href$=".pdf"]`. Both link texts are "CLICK TO SEE POSITION". Stable.
- recommendation: enable `html_links`, `content_selector: .entry-content`, `link_pattern: '/wp-content/uploads/.*\.pdf$'`. Run result: 2 postings, titles taken correctly from the headings.
- could not verify: whether WIL/internship adverts are posted here; no closing dates on the page.

## NAMCOR
### e-Recruitment portal
- status: works (empty today)
- tested: https://namcor.mcidirecthire.com/external/currentopportunities -> 200. Linked from the namcor.com.na home page. robots.txt: 404 (no restrictions).
- what is there: "There are currently no jobs available. Upload your CV to our database and we will contact you if a suitable role becomes available."
- data shape: `#submitCVContainer` = 1 and holds that text. No `main`, `table` or `form`. Stable text; the "UPLOAD CV" href carries a long token, so do not hash hrefs.
- recommendation: enable `html_links` for text changes over the whole page, no `content_selector` (the container used when jobs exist is unknown), `exclude_pattern: 'SubmitCV|/SelfService/'`.
- could not verify: markup or href format of a live posting; whether jobs would be rendered by JavaScript.

### Graduate Development Programme
- status: works (sparse)
- tested: https://www.namcor.com.na/ngdp/ -> 200. robots.txt: 200, allowed.
- what is there: "Graduate Development Programme 2027 - 2029", linking to the portal above, which lists nothing. No dates or open/closed text.
- data shape: `#section-1774ec5` = 1 (generated id, may change). Stable.
- recommendation: enable `html_links`, text changes only, `content_selector: .fw-page-builder-content`.
- could not verify: whether the 2027 - 2029 intake is open, closed or upcoming.

## Meatco
- status: works (empty today)
- tested: https://www.meatco.com.na/index/vacancies -> 200. `/robots.txt` returns 200 with an HTML page, so there are no robots rules.
- what is there: "No current vacancies."
- data shape: `section.about-style1-area` = 1 and holds that text. Stable.
- recommendation: enable `html_links`, `url: https://www.meatco.com.na/index/vacancies`, `content_selector: section.about-style1-area`, no `link_pattern`.
- could not verify: markup with postings (the selector may not cover them); whether interns are advertised here. The registry only saw Meatco interns through NUST CEU, so keep that source.

## Debmarine Namibia
- status: works (empty today)
- tested: https://debmarine.com/opportunities/vacancies and https://debmarine.com/opportunities/bursaries -> 200. www.debmarine.com redirects to debmarine.com. robots.txt: 200, nothing disallowed.
- what is there: vacancies: "There are currently no vacancies available. Please revisit this page regularly for upcoming vacancies."; applications go through SmartRecruiters. Bursaries: "While there is currently no bursary opportunities open for applications...".
- https://careers.smartrecruiters.com/AngloAmericanDeBeersGroup/debmarine-namibia -> 200, "No job postings are currently available." Agrees with the API result of 0.
- data shape: `section.body` = 1 on both pages. Stable. `main` also contains a news feed and would cause false alerts.
- recommendation: keep `smartrecruiters` as the main source; enable `html_links` on both pages, `content_selector: section.body`, no `link_pattern`.
- could not verify: where WIL internships are posted (seen through NUST CEU).

## Namdeb
- status: works (empty today)
- tested: https://namdeb.com/opportunities/vacancies/ and https://namdeb.com/opportunities/tertiary/ (bursaries) -> 200. robots.txt: 200, allowed.
- what is there: vacancies: "There are currently no vacancies. Check back regularly for updates", applications through SmartRecruiters. Bursaries: "There are currently no opportunities available, please check back later."
- https://careers.smartrecruiters.com/AngloAmericanDeBeersGroup/namdeb -> 200, "No job postings are currently available."
- dead link: the bursary page points to https://namdebcareers.ci.hr/ , which redirects to the vendor home page https://www.ci.hr/ . Do not watch it.
- data shape: `.wpb-content-wrapper` = 1 on both pages and excludes header and footer. Stable.
- recommendation: enable `html_links` on both pages, `content_selector: .wpb-content-wrapper`, no `link_pattern`.
- could not verify: whether bursaries are posted on this page or only on SmartRecruiters and social media.

## Rossing Uranium
- status: works (best source in this group)
- tested: https://www.rossing.com/careers/ -> 200 after redirect to https://www.rossing.com/our-people/careers/ . The first request of the day, to the home page, failed with a connection reset; every later request (7) succeeded. robots.txt: 200, allowed.
- what is there: 9 postings in static HTML, 5 of them graduate posts. Examples: "Graduate Geology" -> https://career2.successfactors.eu/sfcareer/jobreqcareer?jobId=2705&company=rssinguran ; "Graduate Electrical Engineer" -> same URL with `jobId=2707`; "Graduate Human Resources" -> `jobId=2709`; "Engineer Reliability (C5)" -> `jobId=2710`. None is an IT post.
- data shape: `#careers` = 1; `#careers a[href*="jobreqcareer"]` = 9, link text is the job title. Stable.
- recommendation: enable `html_links`, `url: https://www.rossing.com/our-people/careers/`, `content_selector: '#careers'`, `link_selector: 'a[href*="jobreqcareer"]'`. Run result: 9 postings with right titles.
- do not fetch the job links: career2.successfactors.eu/robots.txt disallows everything except `/login`. I requested one job page (2705) in the same batch as that robots.txt, before reading it, and did not repeat it. It said "This job cannot be viewed at the moment. It has either been deleted or is no longer available for application."
- could not verify: whether the other 8 are still open (the list may be stale); closing dates are not on the page; bursaries are not mentioned as a listing.

## Dundee Precious Metals Tsumeb (now Sinomine Tsumeb Smelter)
- status: no-careers-page
- ownership: press reports say the sale to Sinomine Resource Group closed in 2024, that copper smelting was paused in June 2025, and that job cuts followed (from search results; articles not opened): https://www.miningweekly.com/article/dundee-sells-namibia-smelter-for-49m-2024-03-07 , https://www.mining.com/web/sinomine-halts-namibia-copper-smelter-citing-concentrate-shortage/ , https://allafrica.com/stories/202507030522.html
- tested: https://www.sinomine.na/ -> 200, WordPress placeholder "Sorry, we're doing some work on the site". https://en.sinomine.cn/ -> 200, parent company; its branch page https://en.sinomine.cn/fzjg/181.html -> 500. Former owner: https://dpmmetals.com/careers/ -> 200, no link mentioning Tsumeb, Namibia or vacancies.
- recommendation: disable; rename the registry entry to Sinomine Tsumeb Smelter and recheck sinomine.na by hand now and then.
- could not verify: that sinomine.na belongs to the smelter (inferred from an email domain in a search result); whether it offers bursaries or internships now.
