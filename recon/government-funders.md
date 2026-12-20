# Government and funders

Tested 2026-12-20 from a home connection with User-Agent `namibia-job-watcher/1.0` (curl, then Python requests).
Not tested from GitHub Actions. Two fetches a few minutes apart gave identical visible text on every page marked
"stable"; changes over days were not observed. Selector counts are from the live pages.

## Ministry of ICT (MICT)
- status: blocked
- tested: https://mict.gov.na/vacancies and https://mwt.gov.na/web/mict/vacancies: HTTP 468 with a ~15 kB SafeLine (web application firewall) page, no vacancy content. robots.txt on both hosts returns the same 468 page, so it could not be read. TLS: curl (Windows store) accepts the certificates, Python requests/certifi fails with CERTIFICATE_VERIFY_FAILED (unable to get local issuer certificate).
- what is there: not visible to a plain HTTP client. A search result titled "CURRENT VACANCIES OPPERTUNITIES: BOARD VACANCIES" shows that mict.gov.na/vacancies exists.
- data shape: unverified
- recommendation: manual-only (bot protection; not to be bypassed, and turning TLS checks off would still leave the 468)
- could not verify: current postings; whether other networks get through

## NamRA (revenue agency)
- status: works (empty today)
- tested: https://namra.mcidirecthire.com/External/CurrentOpportunities: 200 (the spelling with a space, `Current%20Opportunities`, also ends there). robots.txt: 404, so no rules.
- what is there: static HTML, 0 jobs: "There are currently no jobs available. Upload your CV to our database and we will contact you if a suitable role becomes available."
- data shape: `#submitCVContainer` (1), `.SubmitCVNotice` (1). Stable. The page script submits `#ExternalJobSearchForm` by AJAX into `#JobSearchResultsContainer`; neither element is in the page while there are no jobs. When jobs exist the list may therefore load by XHR and not be in the static HTML. The notice should then change or vanish, but that is an inference.
- other channel: https://www.namra.org.na/announcements/ is a Vue app (static HTML has no articles; data comes from POST requests to components/front/announcements/api.php): needs-js. Advert PDFs under /documents/cms/uploaded/ open normally (16 June 2026 intern advert: 200, has a text layer), but no static index of them was found.
- recommendation: enable as a weak change detector: `type: html_links`, url above, `content_selector: "body"`. Do not limit it to `#submitCVContainer`, which may vanish when jobs appear. Re-check the page when NamRA next advertises.
- could not verify: markup, endpoint and links of a non-empty list

## Parliament
- status: works
- tested: https://www.parliament.na/vacancies/ 200; https://www.parliament.na/job-openings/ 200; https://www.parliament.na/opportunities/ 200; robots.txt allows all three. TLS fine.
- what is there: /vacancies/ (in the site menu) says "No Vacancies available". /job-openings/ (found through the WordPress search API) holds a static table of old adverts from January-March 2025:
  - "IT Intern Vacancy" https://www.parliament.na/wp-content/uploads/2025/03/IT-Intern-Vacancy.pdf (PDF gives only 41 characters of text: effectively a scan)
  - "Intern Vacancy Media" https://www.parliament.na/wp-content/uploads/2025/03/Intern-Vacancy-Media-1.pdf
  - "See Job Description and Requirements" https://www.parliament.na/wp-content/uploads/2025/01/Advert-E-Parliament-Coordinator-potrait3.pdf
- data shape: /vacancies/ `#content` (1). /job-openings/ `#content a[href$=".pdf"]` (4), `#content table tr` (6). Stable.
- JSON: https://www.parliament.na/wp-json/wp/v2/media?search=intern&per_page=10&_fields=id,date,title,source_url works (200), but is noisy: "intern" also matches "International" and "Internal". `search=vacanc` returned 3 items, all March 2025.
- recommendation: enable both, `type: html_links`: /vacancies/ with `content_selector: "#content"`, `link_selector: "#content a"`; /job-openings/ with `content_selector: "#content"`, `link_selector: '#content a[href$=".pdf"]'`
- could not verify: the January 2026 advert in the registry (not on either page). A search result shows an August 2025 advert PDF on this site that is also on neither page, so adverts are sometimes uploaded without being listed and would be missed.

## Social Security Commission: jobs
- status: works (best source in this group)
- tested: https://sscjobs.mcidirecthire.com/Vacancy (linked as "Careers" from ssc.org.na) 200, but the list is loaded by XHR. The XHR is a plain GET, https://sscjobs.mcidirecthire.com/Vacancy/Vacancies?PageNumber=1&GroupID=0: 200, HTML fragment, no login or token. PageNumber=2 returns an empty body. robots.txt: 404.
- what is there: 8 postings, for example "Regional Compliance Officer Eenhana (Paterson Job Grade C5)", "Regional Compliance Officer Walvis Bay (Paterson Job Grade C5)", "Chief Dealer (Paterson Job Grade D3)". None is IT.
- data shape: `.job-card` (8), title `strong.job-title` (1 per card), date and place `small.text-muted`. There is no `a[href]` in the cards: detail links are only in `data-url` attributes (https://sscjobs.mcidirecthire.com/Vacancy/ViewDetails?parameters=<encrypted>), 5 different ones per job (one per share button). The two captures were byte-identical. The meaning of the date (posted or closing) is not labelled.
- recommendation: enable: `type: html_links`, url = the GET endpoint, `content_selector: ".job-card"`. It reports new text lines, not links; https://sscjobs.mcidirecthire.com/Vacancy is the page for a person to open.
- could not verify: page size when there are more jobs; what the endpoint returns with none (the site script treats an empty body as "No Vacancies Found", so empty should not count as a failure); whether the encrypted links stay the same over time

## Social Security Commission Development Fund: bursaries
- status: works
- tested: https://www.ssc.org.na/df/bursaries 200 (~700 kB); https://df.ssc.org.na/ 200; robots.txt on both allows. TLS fine.
- what is there: /df/bursaries has two PDFs, still the 2026 cycle:
  - "Call for 2026 applications" /downloads/documents/df/call-for-2026-bursary-applications.pdf (has a text layer)
  - "2026 Bursary Application Guidelines" /downloads/documents/df/2026-bursary-application-guidelines.pdf
  df.ssc.org.na is the application portal: Bursary, Internship, Employment and Training schemes, each with "Register / Apply". It shows no dates and no open/closed state.
- data shape: `a[href*="/downloads/documents/df/"]` (2), `main` (1). Stable.
- recommendation: enable: `type: html_links`, url https://www.ssc.org.na/df/bursaries, `link_selector: 'a[href*="/downloads/documents/df/"]'`, `content_selector: "main"`. Skip df.ssc.org.na (no call information).
- could not verify: any 2027 call; whether a new call gets a new file name (if a file is overwritten, only the link text could reveal it)

## NSFAF
- status: works
- tested: https://www.nsfaf.na/vacancies/ 200; https://www.nsfaf.na/scholarships/ 200; robots.txt allows both. /wp-json/wp/v2/posts returns an empty list.
- what is there: vacancies: "Currently, there are no available positions. Please revisit soon for any updates." Scholarships: a static list, page 1 of 2, mostly foreign government awards, for example "2026 Commonwealth Scholarships" https://www.nsfaf.na/download/2026-commonwealth-scholarships/ and "Japan Scholarship 2026" https://www.nsfaf.na/download/japan-scholarship-2026/. The home page links "2026 Online Application Apply Now".
- data shape: vacancies `#primary` (1). Scholarships `h3.package-title a` (17, clean hrefs). Volatile: the "Download" links carry a `refresh=` token that differed between fetches, so never collect those.
- recommendation: enable /vacancies/ (`type: html_links`, `content_selector: "#primary"`, `link_selector: "#primary a"`). /scholarships/ is optional (`link_selector: "h3.package-title a"`): these are scholarships, not jobs, and every one matches the word "scholarship".
- could not verify: markup of a non-empty vacancy list; the date of the 2027 funding call

## Government OMAs (single portal)
- status: blocked / no single working portal found
- tested: https://opm.gov.na/, https://opm.gov.na/vacancies, https://psc.gov.na/, https://mheti.gov.na/vacancies: HTTP 468, same firewall page. https://www.opm.gov.na/ and https://www.psc.gov.na/: certificate does not match the host name.
- what is there: according to search results (not loaded), vacancies are published in circulars from the Office of the Prime Minister (PSM Circulars), as PDFs on various ministry sites.
- one ministry site that does work: https://www.meft.gov.na/vacancies/ (Environment) 200, robots.txt 404, static table `table#dataTableOpen` (1), currently "There are currently no available employment opportunities/vacancies available." It has a "Days Left" column, so text hashing would raise daily false alerts once a vacancy is listed.
- recommendation: manual-only for the OMAs. MEFT optional and low value: `type: html_links`, `link_selector: "table#dataTableOpen a"` (0 matches today, so unverified).
- could not verify: whether OPM or PSC has a vacancy page behind the firewall

## Municipality of Swakopmund
- status: works
- tested: https://swakopmun.com/index/vacancy 200; https://careers.swakopmun.com/ 200, robots.txt allows. swakopmun.com/robots.txt returns an HTML page with 200, so it has no rules.
- what is there: main site: 1 posting, "10X FIRE FIGHTER INTERNSHIP & 4X EMERGENCY CARE PRACTITIONER - BASIC INTERNSHIP", https://swakopmun.com/uploads/files/sj71nkby0_m94e5.pdf (text layer; the page gives the closing date as "7th August, 2027"). careers.swakopmun.com: "No More records Found". It announces that from 1 February 2027 applications are accepted only online, so postings may move there.
- data shape: `section#services .card` (1 posting), `section#services .card a.tp-btn` (its "View vacancy" link), `section#services` (1). careers: `#jobList` (1), `#jobList a` (0). Further careers results load by POST with a token. Stable.
- recommendation: enable both, `type: html_links`: /index/vacancy with `link_selector: "section#services .card a.tp-btn"`, `content_selector: "section#services"`; careers.swakopmun.com with `link_selector: "#jobList a"`, `content_selector: "#jobList"`
- could not verify: markup of a job card on careers.swakopmun.com

## Ongwediva Town Council
- status: works
- tested: https://ongwediva.com.na/vacancies/ 200; robots.txt allows. TLS fine.
- what is there: a static table with 2 rows, both past their closing dates: "Technical Services Officer" https://ongwediva.com.na/wp-content/uploads/2026/11/TSO-New-Era-21-Oct-2026.pdf and "Chief Executive Officer" https://ongwediva.com.na/wp-content/uploads/2026/10/Vacancy-details_CEO_October-November-2026-to-be-placed-on-Website.pdf. The council has advertised a 24-month ICT Graduate Trainee programme before (PDF of November 2025, still online).
- data shape: `table.document-library-table tbody tr` (2), `table.document-library-table a.dll-download-button` (2). Every link text is "Download"; the title is in the row. Stable. PDFs have a text layer.
- recommendation: enable: `type: html_links`, `link_selector: "table.document-library-table a.dll-download-button"`, `content_selector: "table.document-library-table"`
- could not verify: whether the table paginates when long

## Municipality of Usakos
- status: no-careers-page
- tested: guessed hosts www.usakosmunicipality.org.na, usakos.org.na, www.usakos.com.na: none resolves. Two web searches found no official site.
- recommendation: disable (covered only by the NUST CEU aggregator)
- could not verify: that no site exists at all
