"""Locating a quoted piece of evidence in the document it was taken from."""

import re

from aatm_coding_benchmark.systems.base import Evidence


def find_span(text: str, quote: str) -> Evidence | None:
    """The first span of `text` that matches `quote`, or ``None``.

    Tries an exact match, then a case-insensitive match, then one that also allows
    any whitespace (line breaks, double spaces) between the quote's words. Models
    often reflow whitespace when they copy text.
    """
    quote = quote.strip()
    if not quote:
        return None
    start = text.find(quote)
    if start >= 0:
        return Evidence(begin=start, end=start + len(quote))
    words = quote.split()
    pattern = r"\s+".join(re.escape(word) for word in words)
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match:
        return Evidence(begin=match.start(), end=match.end())
    return None
