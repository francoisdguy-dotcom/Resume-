"""Source adapters for the job finder.

Every adapter returns (list[Posting], list[str]) - postings and warnings. A source
that fails returns warnings and an empty list; it never raises into the pipeline,
because one dead board must not stop the run.
"""

from .fetch import Fetcher, FetchError
from .posting import Posting, html_to_text, slugify

__all__ = ["Fetcher", "FetchError", "Posting", "html_to_text", "slugify"]
