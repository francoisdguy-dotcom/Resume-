# Sources

Every source this system uses, what permits its use, and when that was last checked.

**Verify before designing around a source, not after.** A source that cannot be reached,
or whose terms forbid automated access, is not a source — and discovering that after
building an adapter wastes the build. The eFinancialCareers entry below is the cautionary
case: it is the single most relevant board for his sector, it is on the proxy allowlist,
and it still cannot be used.

Verification date on every entry: **15 December 2026.**

---

## Two independent constraints

A source must clear both. They are unrelated, and clearing one says nothing about the other.

1. **Reachability.** Outbound HTTPS goes through an agent proxy enforcing a host
   allowlist. A host not on it returns 403/407 and cannot be reached. Probing for
   alternative hosts is not a workaround; a refusal is final.
2. **Terms and robots.** Reachable is not the same as permitted. Check `robots.txt` and
   whether the site's terms allow programmatic access. A bot check, login wall, paywall,
   or rate limit is the site saying no.

---

## In use

### Workable search API — primary source

```
GET https://jobs.workable.com/api/v1/jobs?query=<terms>&location=<place>
```

Unauthenticated cross-employer search. Returns full descriptions and a
`requirementsSection`, which is where the hard gates live. Paginates by `nextPageToken`.

**Permitted.** `jobs.workable.com/robots.txt` carries
`Content-Signal: search=yes, ai-input=yes, ai-train=no` and disallows the HTML search
pages (`/search`, `/search*?*`) but not `/api/`. We read the API and do not train on it.

**Coverage, as measured.** London: 89 hits for `real estate credit`, 37 for
`development finance`, 23 for `credit risk`. New York: 118 for `real estate credit`.
US coverage is stronger than UK. Employers surfaced include BlackRock, Nomura, Fasanara,
and Hayfin — his sector, not an approximation of it.

**Known limitation.** No seniority or experience field. Seniority is inferred from title
and description text, which is why a seniority mismatch is flagged rather than dropped.

### Workable employer boards — watchlist

```
GET https://apply.workable.com/api/v1/widget/accounts/<tenant>
```

A single employer's board. Confirmed live on `lendinvest`. Returns `404` for a tenant
that does not exist and `429` under repeated probing, so do not enumerate tenants —
add one only when it is known to be correct.

### Teamtailor feeds — watchlist

```
GET https://<tenant>.teamtailor.com/jobs.json
```

JSON Feed 1.1, published for machine consumption. The cleanest employer-board route —
no HTML parsing. Confirmed on `savillsgraduates` (currently zero items; graduate schemes
are seasonal, so an empty feed is normal rather than broken).

### Employer boards on hiring systems — watchlist (added 15 Dec 2026)

Four hiring systems publish each employer's open jobs through a public, documented
JSON API meant for exactly this: Greenhouse (`boards-api.greenhouse.io`), Lever
(`api.lever.co`), Ashby (`api.ashbyhq.com`) and SmartRecruiters
(`api.smartrecruiters.com`). He approved the four hosts on 15 Dec 2026. One request
returns a whole board; SmartRecruiters needs one more per posting for the full text, so
only titles matching `limits.employer_title_filter` are opened.

The employers in `watchlist` were found by asking each service which of ~390 property
and finance names it knows. Most big property firms are **not** on these four systems;
the ones kept have UK or US property or lending roles. Code: `scripts/jobsources/ats.py`.
Tests: `python3 scripts/test_ats.py`.

**Finance firms (15 Dec 2026, after he widened the search).** A second pass asked the
same four services about ~190 private equity, asset management, private credit,
infrastructure, banking and ratings names. Kept: General Atlantic (Greenhouse),
Pemberton Asset Management (Ashby; the board's own text confirms the firm) and Partners
Group (SmartRecruiters). Dropped: Artemis, Antares, Quilter, Netwealth and Wealthsimple
on Ashby are unrelated firms sharing the name; Evelyn Partners lists client admin and
financial planning only. Lever knew none of the names. Greenhouse answered four names
and then returned `429` three times, so the pass stopped asking it: the rest of the
Greenhouse list (Advent, Hg and onward) was not checked. That is a refusal for the day,
not something to work around; a later pass may ask again at a slower pace.

### Reed.co.uk API — dormant until a key is supplied

```
GET https://www.reed.co.uk/api/1.0/search?keywords=&locationName=
Authorization: Basic base64(<key>:)
```

Officially licensed jobseeker API; keys are free from
<https://www.reed.co.uk/developers>. `robots.txt` permits all bots except
`/linkclicked.html`.

**Status.** Returns `401` with no key and with a dummy key, which confirms the host is
reachable and the auth scheme correct. Set `REED_API_KEY` or write the key to
`jobs/.reed_key` (gitignored). Until then the adapter reports itself dormant once per run
and the pipeline continues.

**Note.** Reed's search payload truncates descriptions; `fetch_full_descriptions=True`
pulls the complete record per posting at the cost of one extra request each.

### HTML boards — generic adapter

No API, so `scripts/jobsources/htmlboard.py` handles them with three discovery
strategies. Adding one is normally a config entry under `boards:` in `jobs/config.yml`.

| Board | Host | Strategy | Verified | Notes |
|---|---|---|---|---|
| Shawbrook | `careers.shawbrook.co.uk` | `jsonld_itemlist` | Working | Publishes a complete schema.org `ItemList` of every vacancy. Detail pages carry **no** `JobPosting` JSON-LD, so descriptions come from text extraction. Specialist property and SME lender — directly relevant. |
| Selby Jennings | `www.selbyjennings.com` | `sitemap` | **Disabled** | Six job sitemaps and the discovery step works — 65 relevant titles matched. But every detail fetch returns `429`: 0 of 6 retrieved in a measured run. The host refuses automated detail access, so the board costs a minute per run and returns nothing. Disabled in config rather than left to fail quietly. |
| StudentJob | `www.studentjob.co.uk` | `sitemap` | Working, low quality | 5,069 openings, but heavily survey spam. The `title_exclude` filter carries real weight here. |
| Legal & General | `careers.legalandgeneral.com` | `links` | Partial | Root page exposes only ~9 `/job/` links; the real search is paginated. Yields some postings, not comprehensive coverage. |
| Citi | `jobs.citi.com` | `links` | Partial | `/job/<city>/<title>/<id>` pattern. Heavily international, so the exclude filter matters. |
| TargetJobs | `targetjobs.co.uk` | `sitemap` | Working (15 Dec 2026) | `robots.txt` is `Allow: /`. The sitemap it advertises 404s, but `/sitemap-index.xml` works and lists ~12,800 job pages. Each job page carries `JobPosting` JSON-LD. The sitemap keeps closed jobs: a closed page reads "Expired / Applications closed: dd/mm/yyyy" and an open one "Apply by: dd/mm/yyyy", so closed pages are dropped and remembered in `jobs/skip_urls.txt`. Carries the 2027 graduate schemes of JLL, Savills, Knight Frank, Cushman & Wakefield, Montagu Evans and others. **Terms read 15 Dec 2026** (`www.groupgti.com/terms/students`): clause 4.1 grants "a non-exclusive licence to access and use the content in any of GTI's Sites for your personal purposes" and forbids reproducing or distributing it "for commercial purposes"; clause 6.2 forbids interfering with or disrupting the sites. Nothing forbids automated reading. This use is one person's own job search, on a page only he can open, at 40 pages a day. Until 15 Dec the board was pointed at the homepage and matched section pages, not jobs, which is why it found nothing. |
| Cushman & Wakefield | `careers.cushmanwakefield.com` | `sitemap` | Working (15 Dec 2026) | `robots.txt` is `Allow: /` and names the sitemap (~2,100 job pages, worldwide). Job pages carry `JobPosting` JSON-LD with the country, written with the plus sign as an entity (`application/ld&#x2B;json`). Jobs outside the UK and US are dropped and remembered. |

### Selby Jennings — rate-limited to uselessness

Worth separating from the table because it is the one case that looked viable and
was not. Sitemap discovery works and the titles are genuinely relevant (a finance
recruiter carrying real estate debt roles). Detail pages return `429` on every
request, with backoff, from the first one. A board that yields titles but no
descriptions cannot be screened, so it is disabled.

This is also what prompted two fixes worth keeping: a ceiling on per-host backoff
(it doubled indefinitely and was then applied before every later request to that
host, stalling a whole run) and a per-board wall-clock budget, so one hostile host
cannot consume the run.

---

## Checked and rejected

### eFinancialCareers — blocked, and it matters

The obvious source for real estate finance and credit roles. **On the allowlist. Still
unusable.**

`robots.txt` disallows `/search` for generic agents but publishes two job sitemaps, which
would have been a clean, sanctioned route. Both return **HTTP 405 with an AWS WAF
"Human Verification" captcha page** — the site blocks automated access to its own
published sitemap.

A bot check is a refusal. There is no legitimate route round it, and this should be
stated plainly rather than quietly substituted. If eFC coverage matters, the realistic
answer is that he searches it himself in a browser and pastes a posting into
`/tailor-cv` directly, which the skill still supports.

### Indeed — prohibited

`uk.indeed.com` is reachable, but `robots.txt` disallows `/jobs/GB/` (and every other
country path) for all generic agents, and Indeed's terms prohibit automated access.
Out on both counts.

### LinkedIn — prohibited

`www.linkedin.com` is reachable. Scraping it breaches its terms of service. Not used,
whatever is technically possible.

### The Inroad — terms forbid it

`www.the-inroad.com` lists several hundred UK and US property roles and its
`robots.txt` allows the listing path. Its Terms say: "You agree not to: Attempt to
scrape, reverse-engineer, or extract data from the platform." That is a refusal, so it
is not used. He can browse it himself and paste a link.

### Trackr — terms forbid it (checked 15 Dec 2026)

`the-trackr.com` is where he keeps his finance interests (asset management, real
estate, private credit, infrastructure, corporate and private banking, credit ratings;
UK and New York). Its terms, clause 11.3(a), forbid users to "scrape, crawl, harvest,
copy or extract Platform content or data by automated or systematic means without our
written permission", and 11.3(g) forbids automated applications. That is a refusal, so
it is not used, and both its hosts were taken off the allowlist again. Trackr lists
employers' own vacancies, so the same employers are reached on their own boards
instead. He can still paste any Trackr link onto his page and press Apply.

### Workday (JLL, LaSalle) — refused on 15 Dec 2026

`jll.wd1.myworkdayjobs.com` answered one search, then returned `429 Too Many Requests`
to every request, including a single one made much later. The adapter is written and
tested (`ats.workday`) and the two entries sit in `watchlist.workday` with
`enabled: false`. JLL's graduate roles reach the list through TargetJobs. Knight Frank,
Cushman & Wakefield and Lloyds are on Workday hosts that are not on the allowlist.

### More sites checked on 15 Dec 2026 (hosts he approved that day)

- `findajob.dwp.gov.uk` (the government's Find a Job) — `robots.txt` timed out and the
  search page returned its "Something went wrong" error page with a block reference.
  A refusal; not used.
- `higherin.com` — `robots.txt` allows job pages and its terms say nothing against
  automated reading, but the job list is drawn by script from `/ajax/` and `/api/`
  (both disallowed) and the job sitemap lives on `cdn-production.higherin.com`, which is
  not on the allowlist. Usable only if that one host is added. It mostly repeats
  TargetJobs.
- `jobs.greystar.com` — `robots.txt` disallows only `/search-jobs/`; the sitemap lists
  about 500 job pages with `JobPosting` JSON-LD. On the day there was no investment,
  analyst or graduate role in the UK or US, and its terms are on `www.greystar.com`
  (not on the allowlist), so it is not added. Worth another look in the spring; the
  board reader would need to take the title from the third-from-last part of the URL.

### Other employer sites tried on 15 Dec 2026

- `careers.cbre.com` — `202` bot challenge on every page.
- `www.colliers.com`, `www.lendinvest.com/careers`, `www.jobs.service.gov.uk` — `403`.
- `www.totaljobs.com` — timed out.
- `jefferies.tal.net` — `robots.txt` disallows this kind of agent.
- `knightfrankearlycareers.com` — reachable, but its jobs list and feed were empty.

### Unreachable hosts

These do not resolve through the proxy (`502` on CONNECT) despite appearing on the
allowlist, so the names are presumably stale:

- `careers.jobs.blackstone.com`
- `careers.oaknorth.com`
- `careers.togethermoney.com`

### Blocked by CDN

Return `403` to this agent on `robots.txt` itself, so nothing can be read:

- `www.brightnetwork.co.uk`
- `www.cbre.co.uk`
- `jobs.natwestgroup.com`
- `jobs.garp.org`

### Needs authentication

- `app.joinhandshake.com` — requires a university login. Out of scope for an unattended run.

---

## Politeness

- Default delay 1.5s per host, doubling to a 5s floor after any `429` or `503`.
- A `403` or `407` from the proxy is a policy denial and is **never** retried.
- Titles are filtered before any detail page is fetched, so a board with thousands of
  postings costs a handful of requests.
- User agent is honest and generic: `cv-job-finder/1.0`. It does not impersonate a browser
  or a named crawler whose permissions it does not hold.
