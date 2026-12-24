"""The naming rules. Nothing in this file reads or writes files."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Symbols that carry meaning become words. Quotes and brackets are dropped.
# Everything else that is not a letter, digit or underscore becomes an underscore.
SYMBOL_WORDS = {"#": "NUM", "%": "PCT", "@": "AT"}
DROPPED = "*()[]{}:?'\"\u2018\u2019\u201c\u201d"

MAX_SQL_NAME = 128  # SQL Server limit


@dataclass
class Options:
    case: str = "upper"          # "upper" or "lower"
    split_camel: bool = False    # customerName -> CUSTOMER_NAME
    max_length: int = MAX_SQL_NAME
    abbreviations: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if self.case not in ("upper", "lower"):
            raise ValueError("case must be 'upper' or 'lower'")
        if not 8 <= self.max_length <= MAX_SQL_NAME:
            raise ValueError(f"max_length must be between 8 and {MAX_SQL_NAME}")


def clean(text: str, split_camel: bool = False) -> str:
    """Replace symbols and spaces, without applying abbreviations. Returns upper case."""
    text = unicodedata.normalize("NFKC", str(text)).replace("\ufeff", "")
    if split_camel:
        text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", text)
    out = []
    for ch in text:
        if ch in SYMBOL_WORDS:
            out.append(f"_{SYMBOL_WORDS[ch]}_")
        elif ch in DROPPED:
            continue
        elif ch.isalnum() or ch == "_":
            out.append(ch)
        elif unicodedata.category(ch) in ("Mn", "Mc"):
            out.append(ch)  # combining marks belong to the letter before them
        else:
            out.append("_")
    return re.sub(r"_{2,}", "_", "".join(out)).strip("_").upper()


def _plural(word: str) -> str:
    if re.search(r"[^AEIOU_]Y$", word):
        return word[:-1] + "IES"
    return word + ("ES" if re.search(r"(?:S|X|Z|CH|SH)$", word) else "S")


def _compile(abbreviations: dict[str, str]):
    """One pattern for all words, longest first, so a replacement is never replaced again.

    Later entries win. An entry with no abbreviation cancels an earlier one for the same word.
    """
    table = {}
    kept = set()  # words that must stay as they are, so they get no plural either
    for word, short in abbreviations.items():
        key, value = clean(word), clean(short)
        if not key:
            continue
        table.pop(key, None)
        kept.discard(key)
        if value and key != value:
            table[key] = value
        else:
            kept.add(key)
    for key in list(table):
        many = _plural(key)
        if many not in kept:
            table.setdefault(many, table[key])
    if not table:
        return None, table
    words = "|".join(re.escape(w) for w in sorted(table, key=len, reverse=True))
    # Whole words only. An underscore counts as a separator, which \b does not allow for.
    return re.compile(rf"(?<![^_])(?:{words})(?![^_])"), table


def standardize(headers: list[str], options: Options | None = None) -> list[str]:
    """Return one clean, unique name per header, in the same order."""
    options = options or Options()
    pattern, table = _compile(options.abbreviations)
    names = []
    for position, header in enumerate(headers, 1):
        name = clean("" if header is None else header, options.split_camel)
        if pattern:
            name = pattern.sub(lambda m: table[m.group(0)], name)
        names.append(name or f"COLUMN_{position}")
    if options.case == "lower":  # first, because a few letters get longer in lower case
        names = [n.lower() for n in names]
    return make_unique(names, options.max_length)


def make_unique(names: list[str], max_length: int = MAX_SQL_NAME) -> list[str]:
    """Add _2, _3 and so on to repeats, never producing a name that is already taken."""
    names = [n[:max_length].rstrip("_") or n[:max_length] for n in names]
    reserved = {n.upper() for n in names}
    used: set[str] = set()
    result = []
    for name in names:
        candidate, n = name, 2
        while candidate.upper() in used or (n > 2 and candidate.upper() in reserved):
            suffix = f"_{n}"
            candidate = name[: max_length - len(suffix)] + suffix
            n += 1
        used.add(candidate.upper())
        result.append(candidate)
    return result


def find_problems(names: list[str]) -> list[str]:
    """Reasons a list of (possibly hand-edited) names can't be saved. Empty when all is well."""
    problems, seen = [], {}
    for position, name in enumerate(names, 1):
        if not name.strip():
            problems.append(f"Column {position} has no name.")
            continue
        if len(name) > MAX_SQL_NAME:
            problems.append(f"Column {position} is longer than {MAX_SQL_NAME} characters.")
        key = name.upper()
        if key in seen:
            problems.append(f"Columns {seen[key]} and {position} are both named {name}.")
        else:
            seen[key] = position
    return problems
