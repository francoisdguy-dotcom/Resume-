#!/usr/bin/env python3
"""Is this apply link alive? Run it on every link before it goes on his page.

    python3 scripts/check_link.py '<url>' [more urls]

Prints one line per link and exits 1 if any is DEAD or NOT-THE-FORM:

  OK           the page loads and shows no sign of being gone
  DEAD         the address does not resolve, times out, returns 4xx/5xx, or the page
               says the job is gone ("not found", "no longer available", "position filled")
  NOT-THE-FORM a job board's login wall or a careers landing page, not the job itself:
               find the posting on the employer's own site instead

Why (his rule, 17 Dec 2026): two Doing cards sent him to "page not found". A TargetJobs
listing outlived the job, and its Apply led to a login and then to a dead employer address.
A link only goes on the page once it is checked, and the check is the employer's own site.

OK is not proof: a page built by JavaScript (Workable, Workday, Oracle) can load empty and still
be gone. For those, also open the link in a browser and press its Apply button.
"""
import re
import sys
import urllib.error
import urllib.request

GONE = re.compile(
    r"page (?:was )?not found|404 not found|job (?:is )?(?:no longer|not) (?:available|active|open)|"
    r"(?:position|vacancy|role|job) (?:has been|is) (?:filled|closed|removed|expired)|no longer accepting|"
    r"this (?:job|position|vacancy|posting) (?:has )?(?:expired|closed|is no longer)|"
    r"applications? (?:are |is )?(?:now )?closed|job not found|we couldn.t find",
    re.I)
LOGIN_WALLS = ("targetjobs.co.uk/login", "/login", "/signin", "/sign-in", "/account/login")
LANDING = re.compile(r"/careers/?$|/jobs/?$|/vacancies/?$|/sites/[^/]+/?$", re.I)


def check(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) job-agent link check"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            final = r.geturl()
            body = r.read(400_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 429 or e.code == 403:
            return "OK", f"{e.code} (site blocks scripts; open it in the browser to be sure)"
        return "DEAD", f"HTTP {e.code}"
    except Exception as e:  # DNS failure, timeout, TLS
        return "DEAD", f"does not load ({type(e).__name__}: {str(e)[:80]})"
    low = final.lower()
    if any(w in low for w in LOGIN_WALLS):
        return "NOT-THE-FORM", f"lands on a login page: {final}"
    text = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", body, flags=re.S | re.I)
    m = GONE.search(text)
    if m:
        return "DEAD", f"page says '{m.group(0)}'"
    if LANDING.search(final.split("?")[0]):
        return "NOT-THE-FORM", f"a careers landing page, not the job: {final}"
    return "OK", final


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    bad = 0
    for url in argv:
        verdict, why = check(url)
        bad += verdict != "OK"
        print(f"{verdict:12} {url}  ->  {why}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
