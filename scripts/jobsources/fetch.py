"""Polite HTTP fetching for the job finder.

Everything outbound goes through the session's HTTPS proxy, which enforces a host
allowlist. A refusal from the proxy is final: we surface it and move on rather
than retrying, because retrying a policy denial is pointless and rude.

Rate limiting is per-host and deliberately conservative. Several sources here are
sitting behind CDNs that will start returning 429 if pushed; Selby Jennings does
so after a handful of requests.
"""

from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

# Honest, generic, and contactless. We do not claim to be a browser we are not,
# and we do not impersonate a named crawler whose permissions we do not hold.
USER_AGENT = "Mozilla/5.0 (compatible; cv-job-finder/1.0; +personal job search agent)"

DEFAULT_TIMEOUT = 30


class FetchError(RuntimeError):
    """A fetch that failed in a way the caller should report, not retry."""

    def __init__(self, url: str, status: int | None, detail: str):
        self.url = url
        self.status = status
        self.detail = detail
        super().__init__(f"{url}: {detail}")


@dataclass
class Fetcher:
    """Rate-limited fetcher with per-host backoff."""

    delay_seconds: float = 1.5
    timeout: int = DEFAULT_TIMEOUT
    max_retries: int = 2
    # Ceiling on per-host backoff. Without one the delay doubles indefinitely and
    # is then applied before every later request to that host, so a board that
    # 429s on each fetch stalls the whole run for many minutes.
    max_delay_seconds: float = 15.0
    # A whole run may take this long and no longer. Past it every fetch fails
    # fast with a clear reason, so a throttling board costs the run that one
    # source instead of the morning. None means no limit.
    budget_seconds: float | None = None
    _started: float = field(default_factory=time.monotonic)
    _last_hit: dict[str, float] = field(default_factory=dict)
    # Hosts that have told us to slow down. Once a host 429s we double its delay.
    _host_delay: dict[str, float] = field(default_factory=dict)

    def _host(self, url: str) -> str:
        return urllib.parse.urlsplit(url).netloc.lower()

    def _wait(self, host: str) -> None:
        delay = self._host_delay.get(host, self.delay_seconds)
        last = self._last_hit.get(host)
        if last is not None:
            elapsed = time.monotonic() - last
            if elapsed < delay:
                time.sleep(delay - elapsed)
        self._last_hit[host] = time.monotonic()

    def get(self, url: str, headers: dict[str, str] | None = None, body: bytes | None = None) -> str:
        """Fetch a URL as text. Raises FetchError on anything unrecoverable.

        With `body` the request is a POST - used only for search endpoints that
        take their query as JSON (Workday). It is still a read.
        """
        host = self._host(url)
        attempt = 0
        while True:
            if self.budget_seconds is not None and time.monotonic() - self._started > self.budget_seconds:
                raise FetchError(url, None, "skipped: the run's time budget was used up")
            self._wait(host)
            req = urllib.request.Request(url, method="GET" if body is None else "POST", data=body)
            req.add_header("User-Agent", USER_AGENT)
            req.add_header("Accept-Encoding", "gzip")
            for key, value in (headers or {}).items():
                req.add_header(key, value)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        raw = gzip.decompress(raw)
                    charset = resp.headers.get_content_charset() or "utf-8"
                    return raw.decode(charset, errors="replace")
            except urllib.error.HTTPError as exc:
                # 429 and 503 mean "slow down", and are worth one backed-off retry.
                if exc.code in (429, 503) and attempt < self.max_retries:
                    self._host_delay[host] = min(
                        max(self._host_delay.get(host, self.delay_seconds) * 2, 5.0),
                        self.max_delay_seconds,
                    )
                    attempt += 1
                    time.sleep(self._host_delay[host])
                    continue
                # 403/407 from the proxy is a policy denial. Never retry one.
                raise FetchError(url, exc.code, f"HTTP {exc.code} {exc.reason}") from exc
            except urllib.error.URLError as exc:
                raise FetchError(url, None, f"unreachable: {exc.reason}") from exc
            except TimeoutError as exc:
                raise FetchError(url, None, "timed out") from exc

    def post_json(self, url: str, payload: Any) -> Any:
        """POST a JSON query and read the JSON answer."""
        text = self.get(url, headers={"Content-Type": "application/json", "Accept": "application/json"},
                        body=json.dumps(payload).encode("utf-8"))
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise FetchError(url, None, f"response was not JSON: {exc}") from exc

    def get_json(self, url: str, headers: dict[str, str] | None = None) -> Any:
        body = self.get(url, headers=headers)
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise FetchError(url, None, f"response was not JSON: {exc}") from exc
