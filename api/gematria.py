"""Hebrew gematria: text normalization, several counting methods, Hebrew numerals.

The indexer and the API both import this module, so the database and the
API's answers always agree on how a value is computed.
"""
from __future__ import annotations

import re
import unicodedata

LETTERS = "אבגדהוזחטיכלמנסעפצקרשת"  # the 22 letters, in order
FINALS = {"ך": "כ", "ם": "מ", "ן": "נ", "ף": "פ", "ץ": "צ"}
ALL_LETTERS = set(LETTERS) | set(FINALS)

# Standard value of each regular letter: 1-9, 10-90, 100-400.
_STANDARD = {}
for i, ch in enumerate(LETTERS):
    if i < 9:
        _STANDARD[ch] = i + 1
    elif i < 18:
        _STANDARD[ch] = (i - 8) * 10
    else:
        _STANDARD[ch] = (i - 17) * 100
for f, reg in FINALS.items():
    _STANDARD[f] = _STANDARD[reg]

# Mispar gadol: the five final letters count 500-900.
_GADOL = dict(_STANDARD)
_GADOL.update({"ך": 500, "ם": 600, "ן": 700, "ף": 800, "ץ": 900})

# Mispar katan: drop the zeros (י=1, ק=1, ת=4).
_KATAN = {ch: int(str(v).rstrip("0")) for ch, v in _STANDARD.items()}

# Mispar siduri: the letter's place in the alphabet (1-22); finals as regular.
_SIDURI = {ch: LETTERS.index(FINALS.get(ch, ch)) + 1 for ch in ALL_LETTERS}

# Atbash: א<->ת, ב<->ש, ... then counted with standard values.
_ATBASH_MAP = {ch: LETTERS[21 - LETTERS.index(FINALS.get(ch, ch))] for ch in ALL_LETTERS}
_ATBASH = {ch: _STANDARD[_ATBASH_MAP[ch]] for ch in ALL_LETTERS}

METHODS = {
    "standard": "Mispar hechrechi: א=1 … ת=400, final letters as their regular letters (the default).",
    "gadol": "Mispar gadol: like standard, but final letters ך=500 ם=600 ן=700 ף=800 ץ=900.",
    "katan": "Mispar katan: each letter reduced to one digit (י=1, כ=2 … ק=1, ת=4).",
    "siduri": "Mispar siduri (ordinal): each letter's place in the alphabet, א=1 … ת=22.",
    "atbash": "Atbash: each letter swapped with its mirror (א↔ת, ב↔ש …), then counted with standard values.",
}
TABLES = {"standard": _STANDARD, "gadol": _GADOL, "katan": _KATAN, "siduri": _SIDURI, "atbash": _ATBASH}
# Methods that have their own indexed column in the database.
INDEXED_METHODS = ("standard", "gadol", "katan", "siduri")

_HEBREW_LETTER_RE = re.compile(r"[\u05D0-\u05EA]")
_NON_LETTER_RE = re.compile(r"[^\u05D0-\u05EA]+")


def strip_marks(text: str) -> str:
    """Remove niqqud and cantillation (Unicode combining marks) and other symbols.

    Keeps Hebrew letters and turns maqaf, hyphens, punctuation and spaces into
    single spaces, so "עַל־הָאָרֶץ" becomes "על הארץ" (two words).
    """
    # NFKD also decomposes presentation forms such as U+FB2A (shin with dot).
    text = unicodedata.normalize("NFKD", text)
    # Drop vowels/cantillation (combining marks) and invisible format characters
    # first, so they never split a word.
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Mn", "Cf"))
    return _NON_LETTER_RE.sub(" ", text).strip()


def words(text: str) -> list[str]:
    s = strip_marks(text)
    return s.split() if s else []


def has_hebrew(text: str) -> bool:
    return bool(_HEBREW_LETTER_RE.search(unicodedata.normalize("NFKD", text)))


def value(text: str, method: str = "standard") -> int:
    table = TABLES[method]
    return sum(table.get(ch, 0) for ch in strip_marks(text))


def all_values(text: str) -> dict[str, int]:
    plain = strip_marks(text)
    return {m: sum(t.get(ch, 0) for ch in plain) for m, t in TABLES.items()}


def atbash_text(text: str) -> str:
    return "".join(_ATBASH_MAP.get(ch, ch) for ch in strip_marks(text))


def breakdown(text: str) -> list[dict]:
    """Per-word, per-letter values under the standard method."""
    out = []
    for w in words(text):
        out.append({
            "word": w,
            "value": sum(_STANDARD[c] for c in w),
            "letters": [{"letter": c, "value": _STANDARD[c]} for c in w],
        })
    return out


_ONES = ["", "א", "ב", "ג", "ד", "ה", "ו", "ז", "ח", "ט"]
_TENS = ["", "י", "כ", "ל", "מ", "נ", "ס", "ע", "פ", "צ"]
_HUNDREDS = ["", "ק", "ר", "ש", "ת", "תק", "תר", "תש", "תת", "תתק"]


def _numeral_under_1000(n: int) -> str:
    h, rest = divmod(n, 100)
    t, o = divmod(rest, 10)
    s = _HUNDREDS[h]
    if rest == 15:
        s += "טו"  # avoid spelling the divine name
    elif rest == 16:
        s += "טז"
    else:
        s += _TENS[t] + _ONES[o]
    return s


def hebrew_numeral(n: int) -> str:
    """Write a positive integer as a Hebrew numeral, e.g. 26 -> כ״ו, 5787 -> ה׳תשפ״ז."""
    if n <= 0:
        return ""
    thousands, rest = divmod(n, 1000)
    parts = []
    if thousands:
        parts.append(_numeral_under_1000(thousands) + "׳")
    if rest:
        s = _numeral_under_1000(rest)
        s = s[:-1] + "״" + s[-1] if len(s) > 1 else s + "׳"
        parts.append(s)
    return "".join(parts)


def is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    i = 3
    while i * i <= n:
        if n % i == 0:
            return False
        i += 2
    return True
