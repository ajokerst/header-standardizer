"""Optional: ask the STANDS4 service (abbreviations.com) for abbreviations of words that have none yet.

Nothing here runs unless you use --suggest or click "Suggest online...". Only single words are sent, never
whole headers, file names or data, and only after you agree. Nothing is applied until you pick it.

Documentation of the service: https://www.abbreviations.com/abbr_api.php
Credentials come from the environment variables STANDS4_UID and STANDS4_TOKEN. Never put them in a file.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .core import clean, _compile
from .files import BUILT_IN, FileProblem, load_abbreviations

API_URL = "https://www.stands4.com/services/v2/abbr.php"
SERVICE = "stands4.com (abbreviations.com)"
DAILY_LIMIT = 100  # lookups per day with a free account; one word is one lookup
SHOWN = 6


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The address holds the token, so it must not travel to another site."""

    def redirect_request(self, *_args, **_kwargs):
        return None


def credentials() -> tuple[str, str]:
    uid, token = os.environ.get("STANDS4_UID", "").strip(), os.environ.get("STANDS4_TOKEN", "").strip()
    if not uid or not token:
        raise FileProblem("Set the environment variables STANDS4_UID and STANDS4_TOKEN first, then start the tool again. "
                          "You get both with a free account at abbreviations.com/api.php.")
    return uid, token


def words_to_look_up(headers: list[str], abbreviations: dict[str, str], split_camel: bool = False) -> list[str]:
    """Words of four or more letters that no abbreviation covers, in the order they appear."""
    pattern, table = _compile(abbreviations)
    # WHSE is already short, also when the built-in list is switched off.
    short = {part for value in [*table.values(), *map(clean, load_abbreviations(BUILT_IN).values())] for part in value.split("_")}
    kept = {clean(word) for word, value in abbreviations.items() if not clean(value)}  # "leave this word alone"
    found = {}
    for header in headers:
        name = clean(header or "", split_camel)
        if pattern:
            name = pattern.sub("", name)
        for word in name.split("_"):
            if len(word) > 3 and word.isalpha() and word not in short and word not in kept:
                found[word] = True
    return list(found)


def _ask(word: str) -> dict:
    uid, token = credentials()
    # searchtype r = reverse: from the full word to its abbreviations. sortby p = most popular first.
    query = urllib.parse.urlencode({"uid": uid, "tokenid": token, "term": word.lower(), "searchtype": "r", "sortby": "p", "format": "json"})
    request = urllib.request.Request(f"{API_URL}?{query}", headers={"User-Agent": "header-standardizer"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=30) as response:
            answer = json.load(response)
    # The web address holds the token, so no message may include it, or the text of the original error.
    except urllib.error.HTTPError as exc:
        raise FileProblem(f"{SERVICE} answered with error {exc.code} for '{word}'.") from None
    except ValueError:
        raise FileProblem(f"{SERVICE} sent an answer for '{word}' that could not be read.") from None
    except OSError:
        raise FileProblem(f"Could not reach {SERVICE}. Check your internet connection.") from None
    if isinstance(answer, dict) and answer.get("error"):
        message = str(answer["error"]).replace(token, "***").replace(uid, "***")[:200]
        raise FileProblem(f"{SERVICE} refused the lookup: {message}")
    return answer


def _entries(answer) -> list[dict]:
    """The results as a list. One result can come as a single object, and none as something empty."""
    results = answer.get("results") if isinstance(answer, dict) else None
    result = results.get("result") if isinstance(results, dict) else results
    return [r for r in (result if isinstance(result, list) else [result]) if isinstance(r, dict)]


def _looks_like(short: str, word: str) -> bool:
    """WHSE is made of letters of WAREHOUSE, in order, from the first letter on."""
    letters = iter(word)
    return short[:1] == word[:1] and all(ch in letters for ch in short)


def options_for(word: str, answer) -> list[str]:
    """Abbreviations that mean exactly this word, with the ones that look like it first."""
    found = {}
    same = {word, word[:-1] if word.endswith("S") else word + "S"}
    for entry in _entries(answer):
        short = re.sub(r"[^A-Z0-9]", "", str(entry.get("term") or "").upper())
        if clean(str(entry.get("definition") or "")) in same and 2 <= len(short) < len(word):
            found[short] = True
    return sorted(found, key=lambda short: not _looks_like(short, word))[:SHOWN]


def suggest(words: list[str], progress=None, pause: float = 0.3) -> tuple[dict[str, list[str]], str]:
    """({"WAREHOUSE": ["WHSE", "WH"]}, problem). When a lookup fails, it stops and keeps what it has."""
    result = {}
    for i, word in enumerate(words[:DAILY_LIMIT]):
        if progress:
            progress(i, word)
        try:
            options = options_for(word, _ask(word))
        except FileProblem as exc:
            return result, str(exc)
        if options:
            result[word] = options
        if i + 1 < len(words[:DAILY_LIMIT]):
            time.sleep(pause)  # be gentle with the service
    return result, ""
