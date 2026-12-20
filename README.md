# Namibian job watcher

Reads the career pages of Namibian employers and writes a **PDF of everything that is open now**: internships, graduate
programmes, bursaries and software/data/IT jobs. Each one comes with its description, requirements, closing date,
links and an estimate of how likely you are to get an interview. Email about new postings is optional.

## Make the report

Needs Python 3.12 or newer.

```
python -m venv .venv
.venv\Scripts\activate          # Linux and macOS: source .venv/bin/activate
pip install -r requirements.txt
python watch.py
```

This takes 5 to 10 minutes, because it waits between requests. The PDF is written to `reports/opportunities-<date>.pdf`:

1. An overview table, best chances first, with links to the details.
2. The details of each opportunity.
3. Openings that are unlikely to fit, and the main obstacle.
4. All other openings on the same pages.
5. Adverts that are closed or probably out of date.
6. Sources that could not be read, and those you have to check yourself.

**NEW** marks what was not there at the previous report. Local reports remember that in `reports/seen.json`.

| Flag | Effect |
|---|---|
| `--output <file>` | Write the PDF somewhere else. |
| `--source <id>` | Read one source, even a disabled one. |
| `--dry-run` | Print the result. Writes and sends nothing. |
| `--notify smtp` | Email what is new instead of making a PDF. `issues` and `pdf` also work. |
| `--seed` | Record everything as seen without reporting it. |
| `--verbose` | More detail, including tracebacks of failures. |

## Interview chances

Copy `profile.example.yaml` to `profile.yaml` and fill it in from your CV. Without it the report has no chances.

The score is a **rule of thumb, not a statistic**. It starts from the kind of opening (an internship starts higher than a
job), goes up for a computing field, skills you have and relevant projects, and goes down for a minimum average, age
limit or years of experience you do not meet. It stops at 60%, because an advert cannot show how many others apply.
The report lists the reasons, so you can disagree. The rules are in `watcher/judge.py`.

`profile.yaml`, `*_cv/` and `reports/` are in `.gitignore`. Keep them there if your repository is public.

## Run it on GitHub

The workflow runs every 6 hours. By default it makes the same PDF without interview chances, because your profile is not
in the repository. Download it from *Actions > Watch job listings > (a run) > Artifacts*. In a public repository anyone
signed in to GitHub can do that. Start a run yourself with `gh workflow run watch.yml`.

### Email instead (optional)

1. Turn on 2-Step Verification for the Gmail account that will send the mail, then create an app password at
   <https://myaccount.google.com/apppasswords>. Your normal Gmail password will not work.
2. Add the secrets. Each command asks for the value, so it does not end up in your shell history:

   ```
   gh secret set NOTIFY_MODE   # smtp
   gh secret set SMTP_USER     # the Gmail address that sends
   gh secret set SMTP_PASS     # the 16-character app password
   gh secret set NOTIFY_TO     # where the alerts go
   ```

| `NOTIFY_MODE` | What happens |
|---|---|
| `pdf` | The default: a PDF of everything that is open. |
| `smtp` | One email per run with what is new, grouped by employer. Sources that failed 3 runs in a row are listed at the end. |
| `issues` | One GitHub issue per new posting, labelled `listing`. Issues in a public repository are public; email addresses and phone numbers are removed from the text. |

With `smtp` and `issues`, **the first run sends nothing**: it records what is online in `seen.json`, and later runs report
only what is new. Nothing new means no message. Once a week, on the first run from Monday on, a short heartbeat reports
the number of sources checked and failing. If it stops arriving, the watcher has stopped.

## Run the tests

`pip install -r requirements-dev.txt`, then `python -m pytest`. They never use the network.

## Choose what counts as relevant

Edit `config.yaml`. The rules, in order:

1. A `tech` word in the title always counts, even next to an excluded word ("ICT, HR and Marketing interns").
2. Otherwise an `exclude` word in the title rejects the posting. The exception is a mixed advert such as
   "Bursaries: Nursing, Engineering, Science": it counts if its text has two different `tech` words.
3. Otherwise any `include` word in the title or snippet counts.
4. Otherwise, for PDF adverts, the text of the PDF needs two different `include` words.

Excluded words are only looked for in titles, because nearly every advert ends with "send your CV to Human Resources".
PDFs that cannot be read in full, such as scans, are sent with a note so you can check them yourself.

Changing the keywords affects new postings only. Postings already in `seen.json` are not looked at again.

## Add a source

1. Add an entry to `sources.yaml`:

   ```yaml
   - id: example-bank            # never change it later: it is part of the "seen" key
     name: Example Bank
     url: https://example.com/careers
     type: html_links
     financial: true             # puts it first in the email and among equals in the PDF
     fit: high                   # high, medium or low
     content_selector: main      # optional: the part of the page to watch
     link_selector: main a.job   # optional: which links are adverts
     page_text: Example Bank     # optional: proof that this is the real page, not a block page
   ```
2. Try it: `python watch.py --dry-run --source example-bank`.
3. Commit. Its first successful run records what is there without sending it.

| Type | For |
|---|---|
| `html_links` | A page with links to adverts or PDFs. Also reports new text such as "applications now open". |
| `aggregator` | HTML lists of cards or table rows, with or without pages. |
| `json_list` | Any JSON endpoint that returns a list of jobs. |
| `json_text` | A page whose text comes from one JSON file. |
| `smartrecruiters`, `workday` | Companies on those platforms. |
| `pdf` | One PDF that is replaced in place. |

The options of each type are explained at the top of `fetchers/<type>.py`. Two options work for every type:
`empty_notice` (report when a "no vacancies" text disappears) and `extra_ca` (a missing intermediate certificate).

## Sources

Checked on 2026-12-20. "List was empty" means the page works but showed no vacancies that day, so how a real advert
looks there is not confirmed. New text on those pages is still reported.

| ID | Source | Type | Status |
|---|---|---|---|
| `bank-of-namibia` | [Bank of Namibia](https://services.bon.com.na/recruitment/) | `aggregator` | working |
| `bon-gap` | [Bank of Namibia (Graduate Accelerated Programme)](https://www.bon.com.na/Knowledgehub/Graduate-Accelerated-Program-%28GAP%29-Applications.aspx) | `html_links` | working |
| `bon-bursary-undergraduate` | [Bank of Namibia (undergraduate bursary)](https://services.bon.com.na/undergraduate-bursaries/) | `json_text` | working |
| `bon-bursary-postgraduate` | [Bank of Namibia (postgraduate bursary)](https://services.bon.com.na/postgraduate-external/) | `json_text` | working |
| `standard-bank` | [Standard Bank Namibia](https://jobs.smartrecruiters.com/StandardBankGroup) | `smartrecruiters` | working |
| `fnb-namibia` | [FNB Namibia (FirstRand)](https://firstrand.wd3.myworkdayjobs.com/FRB) | `workday` | working |
| `nedbank` | [Nedbank Namibia](https://jobs.nedbank.co.za/search/?q=&locationsearch=Namibia) | `html_links` | working |
| `capricorn` | [Bank Windhoek / Capricorn Group](https://careers.capricorn.com.na/) | `aggregator` | working |
| `pnet-capricorn` | [Capricorn Group (on PNet)](https://www.pnet.co.za/cmp/en/Capricorn-6022/jobs) | `aggregator` | working |
| `sanlam-allianz` | [SanlamAllianz Namibia](https://sanlamallianz.com.na/careeropportunities) | `aggregator` | working |
| `sanlam-allianz-bursary` | [SanlamAllianz Namibia (bursary)](https://sanlamallianz.com.na/bursary) | `html_links` | working |
| `old-mutual-bursaries` | [Old Mutual Namibia (bursaries)](https://www.oldmutual.com.na/careers/bursaries) | `html_links` | working |
| `namfisa` | [NAMFISA](https://namfisajobs.mcidirecthire.com/Vacancy) | `aggregator` | working, list was empty |
| `old-mutual-vacancies` | [Old Mutual Namibia (vacancies)](https://www.oldmutual.com.na/careers/) | `html_links` | manual-only |
| `development-bank` | [Development Bank of Namibia](https://dbn.erecruit.co/candidateapp/) | `html_links` | manual-only |
| `momentum-metropolitan` | [Momentum Metropolitan Namibia](https://www.momentum.com.na/) | `html_links` | manual-only |
| `allan-gray` | [Allan Gray Namibia](https://www.allangray.com.na/) | `html_links` | manual-only |
| `pwc` | [PwC Namibia](https://www.pwc.com/na/careers) | `html_links` | manual-only |
| `mtc-bursary` | [MTC (bursary)](https://pravaone.io/mtc-bursary/) | `html_links` | working |
| `mtc-bursary-page` | [MTC (bursary page on mtc.com.na)](https://www.mtc.com.na/corporate/bursaries) | `html_links` | working |
| `national-internship-programme` | [National Internship Programme (MTC)](https://nationalinternship.mtc.com.na/internships) | `json_list` | working |
| `telecom-namibia` | [Telecom Namibia (recruitment portal)](https://training.telecom.na/recruitment/) | `html_links` | working, list was empty |
| `telecom-namibia-adverts` | [Telecom Namibia (PDF adverts)](https://telecom.na/vacancies) | `html_links` | working |
| `paratus` | [Paratus Namibia](https://jobs-na.paratus.africa/jobs) | `html_links` | working |
| `altus-ict` | [Altus ICT / Loop Technologies](https://www.careers-page.com/altusict) | `json_list` | working |
| `wce` | [WCE (Windhoek Consulting Engineers)](https://www.careers-page.com/wce-com) | `json_list` | working |
| `ssc-jobs` | [Social Security Commission (jobs)](https://sscjobs.mcidirecthire.com/Vacancy) | `aggregator` | working |
| `ssc-development-fund` | [SSC Development Fund (bursaries)](https://www.ssc.org.na/df/bursaries) | `html_links` | working |
| `namra` | [NamRA](https://namra.mcidirecthire.com/External/CurrentOpportunities) | `html_links` | working, list was empty |
| `parliament` | [Parliament](https://www.parliament.na/vacancies/) | `html_links` | working, list was empty |
| `parliament-adverts` | [Parliament (PDF adverts)](https://www.parliament.na/job-openings/) | `html_links` | working |
| `nsfaf-scholarships` | [NSFAF (scholarships)](https://www.nsfaf.na/scholarships/) | `html_links` | working |
| `nsfaf-vacancies` | [NSFAF (vacancies)](https://www.nsfaf.na/vacancies/) | `html_links` | working, list was empty |
| `swakopmund` | [Municipality of Swakopmund](https://swakopmun.com/index/vacancy) | `aggregator` | working |
| `swakopmund-portal` | [Municipality of Swakopmund (e-recruitment)](https://careers.swakopmun.com/) | `html_links` | working, list was empty |
| `ongwediva` | [Ongwediva Town Council](https://ongwediva.com.na/vacancies/) | `aggregator` | working |
| `mict` | [Ministry of ICT](https://mict.gov.na/vacancies) | `html_links` | manual-only |
| `nampower-bursaries` | [NamPower (bursaries)](https://recruitment.nampower.com.na/go/Bursary/9848357/) | `html_links` | working, list was empty |
| `nampower-jobs` | [NamPower (jobs)](https://recruitment.nampower.com.na/go/All-Nampower-Open-jobs/9842057/) | `html_links` | working, list was empty |
| `namport` | [Namport](https://www.namport.com.na/careers/28/) | `html_links` | working |
| `transnamib` | [TransNamib](https://www.transnamib.com.na/career/) | `html_links` | working |
| `namcor` | [NAMCOR](https://namcor.mcidirecthire.com/external/currentopportunities) | `html_links` | working, list was empty |
| `namcor-graduate-programme` | [NAMCOR (graduate programme)](https://www.namcor.com.na/ngdp/) | `html_links` | working |
| `meatco` | [Meatco](https://www.meatco.com.na/index/vacancies) | `html_links` | working, list was empty |
| `debeers-smartrecruiters` | [Debmarine Namibia / Namdeb (De Beers)](https://jobs.smartrecruiters.com/AngloAmericanDeBeersGroup) | `smartrecruiters` | working |
| `debmarine-vacancies` | [Debmarine Namibia (vacancies)](https://debmarine.com/opportunities/vacancies) | `html_links` | working, list was empty |
| `debmarine-bursaries` | [Debmarine Namibia (bursaries)](https://debmarine.com/opportunities/bursaries) | `html_links` | working, list was empty |
| `namdeb-vacancies` | [Namdeb (vacancies)](https://namdeb.com/opportunities/vacancies/) | `html_links` | working, list was empty |
| `namdeb-bursaries` | [Namdeb (tertiary bursaries)](https://namdeb.com/opportunities/tertiary/) | `html_links` | working, list was empty |
| `rossing` | [Rossing Uranium](https://www.rossing.com/our-people/careers/) | `html_links` | working |
| `pnet-namibia` | [PNet (all of Namibia)](https://www.pnet.co.za/results/in-namibia) | `aggregator` | working |
| `jobportunities` | [JobPortunities](https://jobportunities.net/Pages/Search-Jobs/) | `json_list` | working |
| `nust-ceu` | [NUST Cooperative Education Unit](https://ceu.nust.na/node) | `aggregator` | needs selector (site offline) |
| `the-namibian` | [The Namibian](https://www.namibian.com.na/vacancies-and-tenders/) | `html_links` | manual-only |
| `renata` | [Renata](https://hirenata.com) | `html_links` | needs selector (site offline) |

### Manual / aggregator-only

These have no page that can be watched. Check them by hand now and then.

| Employer | Why |
|---|---|
| Trustco Group | Takes applications by email only: hr@tgh.na |
| Government ministries and agencies | No single portal found; the central sites block bots |
| Municipality of Usakos | No website found |
| Adoremedia Technologies | Only ever seen on the NUST CEU page |
| Dundee Precious Metals Tsumeb | Smelter sold; the new owner has no careers page |

Sources marked `manual-only` in the table above also need a visit, most of all the **Development Bank of Namibia**
([jobs](https://dbn.erecruit.co/candidateapp/), [graduates](https://dbn.graduate.erecruit.co/candidateapp/)) and the
[Ministry of ICT](https://mict.gov.na/vacancies).

## Known limitations

- **NUST CEU is offline.** It was the best single source of WIL adverts, and the server now shows another NUST site.
  Run `python watch.py --dry-run --source nust-ceu` now and then; when it is back, confirm its `item_selector`
  and set `enabled: true`.
- Scanned PDFs are not read (no OCR). They are sent with a note instead.
- Pages that need JavaScript are not supported. No enabled source needs it, so Playwright is not included.
- If an employer advertises again with the same title and link, it counts as already seen. New text on the page is
  still reported for `html_links` sources.
- **FNB (Workday) is unreliable.** Its server often answers "too many requests" (HTTP 429), even to a single request.
  When a run does get through, it picks up everything posted since the last successful one. Look at
  [the site](https://firstrand.wd3.myworkdayjobs.com/FRB) yourself now and then, above all around the graduate
  programme (the last one closed on 8 July 2026).
- **Some sites do not answer GitHub's servers**, although they work from a connection in Namibia. Two test runs on
  2026-12-20 reached 37 and 40 of the 46 enabled sources. Failed both times: `old-mutual-bursaries`,
  `national-internship-programme`, `paratus`, `parliament`, `parliament-adverts` (and FNB, above). Failed once:
  `pnet-capricorn`, `pnet-namibia`, `ssc-development-fund`. A source that keeps failing appears under "sources
  failing". To check one from home, run `python watch.py --dry-run --seed --source <id>`.
- Scanned PDFs are not read (no OCR). They are sent with a note instead.
- Pages that need JavaScript are not supported. No enabled source needs it, so Playwright is not included.
- If an employer advertises again with the same title and link, it counts as already seen. New text on the page is
  still reported for `html_links` sources.
- **FNB (Workday) is unreliable.** Its server often answers "too many requests" (HTTP 429), even to a single request.
  When a run does get through, it picks up everything posted since the last successful one. Look at
  [the site](https://firstrand.wd3.myworkdayjobs.com/FRB) yourself now and then, above all around the graduate
  programme (the last one closed on 8 July 2026).
- **Some sites do not answer GitHub's servers**, although they work from a connection in Namibia. In the first test on
  2026-12-20 these failed: `pnet-capricorn`, `pnet-namibia`, `old-mutual-bursaries`, `national-internship-programme`,
  `paratus`, `ssc-development-fund`, `parliament`, `parliament-adverts`. If they keep failing they appear under "sources
  failing". To check them from home, run `python watch.py --dry-run --seed --source <id>`.
- Some lists stay empty after a redesign instead of failing. The heartbeat lists sources that used to have postings
  and now have none.
- GitHub may start scheduled runs late or skip one. It also pauses schedules in repositories without activity for
  60 days; the weekly heartbeat commit normally prevents that.
- `certs/thawte-tls-rsa-ca-g1.pem` expires on 2 November 2027. MTC's servers do not send it themselves.
- This repository is public, so `seen.json` is too. It holds hashes, dates and error messages, no advert text.

## How it works

`watch.py` runs every source in turn, each in its own thread with a time limit, so one broken or hanging site cannot
stop the others. `watcher/` holds the shared parts (matching, state, notifications) and `fetchers/` one module per
type. A posting is only marked as seen after its message was delivered; if sending fails, the next run tries again.
`recon/` has the notes on how each site was checked. `namibia_employers.json` is the original seed list and is not
read by the watcher.
