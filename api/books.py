"""The 39 books of Tanach in the traditional Jewish order (Torah, Nevi'im, Ketuvim)."""

# (osis id in the source files, English name, Hebrew name, section)
BOOKS = [
    ("Gen", "Genesis", "בראשית", "Torah"),
    ("Exod", "Exodus", "שמות", "Torah"),
    ("Lev", "Leviticus", "ויקרא", "Torah"),
    ("Num", "Numbers", "במדבר", "Torah"),
    ("Deut", "Deuteronomy", "דברים", "Torah"),
    ("Josh", "Joshua", "יהושע", "Neviim"),
    ("Judg", "Judges", "שופטים", "Neviim"),
    ("1Sam", "1 Samuel", "שמואל א", "Neviim"),
    ("2Sam", "2 Samuel", "שמואל ב", "Neviim"),
    ("1Kgs", "1 Kings", "מלכים א", "Neviim"),
    ("2Kgs", "2 Kings", "מלכים ב", "Neviim"),
    ("Isa", "Isaiah", "ישעיהו", "Neviim"),
    ("Jer", "Jeremiah", "ירמיהו", "Neviim"),
    ("Ezek", "Ezekiel", "יחזקאל", "Neviim"),
    ("Hos", "Hosea", "הושע", "Neviim"),
    ("Joel", "Joel", "יואל", "Neviim"),
    ("Amos", "Amos", "עמוס", "Neviim"),
    ("Obad", "Obadiah", "עובדיה", "Neviim"),
    ("Jonah", "Jonah", "יונה", "Neviim"),
    ("Mic", "Micah", "מיכה", "Neviim"),
    ("Nah", "Nahum", "נחום", "Neviim"),
    ("Hab", "Habakkuk", "חבקוק", "Neviim"),
    ("Zeph", "Zephaniah", "צפניה", "Neviim"),
    ("Hag", "Haggai", "חגי", "Neviim"),
    ("Zech", "Zechariah", "זכריה", "Neviim"),
    ("Mal", "Malachi", "מלאכי", "Neviim"),
    ("Ps", "Psalms", "תהלים", "Ketuvim"),
    ("Prov", "Proverbs", "משלי", "Ketuvim"),
    ("Job", "Job", "איוב", "Ketuvim"),
    ("Song", "Song of Songs", "שיר השירים", "Ketuvim"),
    ("Ruth", "Ruth", "רות", "Ketuvim"),
    ("Lam", "Lamentations", "איכה", "Ketuvim"),
    ("Eccl", "Ecclesiastes", "קהלת", "Ketuvim"),
    ("Esth", "Esther", "אסתר", "Ketuvim"),
    ("Dan", "Daniel", "דניאל", "Ketuvim"),
    ("Ezra", "Ezra", "עזרא", "Ketuvim"),
    ("Neh", "Nehemiah", "נחמיה", "Ketuvim"),
    ("1Chr", "1 Chronicles", "דברי הימים א", "Ketuvim"),
    ("2Chr", "2 Chronicles", "דברי הימים ב", "Ketuvim"),
]

SECTIONS = ("Torah", "Neviim", "Ketuvim")

# Extra spellings people type, mapped to the English name.
ALIASES = {
    "bereshit": "Genesis", "bereishit": "Genesis", "gen": "Genesis",
    "shemot": "Exodus", "exod": "Exodus", "ex": "Exodus",
    "vayikra": "Leviticus", "lev": "Leviticus",
    "bamidbar": "Numbers", "num": "Numbers",
    "devarim": "Deuteronomy", "deut": "Deuteronomy", "dt": "Deuteronomy",
    "yehoshua": "Joshua", "josh": "Joshua", "shoftim": "Judges", "judg": "Judges",
    "1sam": "1 Samuel", "i samuel": "1 Samuel", "samuel 1": "1 Samuel", "shmuel a": "1 Samuel",
    "2sam": "2 Samuel", "ii samuel": "2 Samuel", "samuel 2": "2 Samuel", "shmuel b": "2 Samuel",
    "1kgs": "1 Kings", "i kings": "1 Kings", "kings 1": "1 Kings", "melachim a": "1 Kings",
    "2kgs": "2 Kings", "ii kings": "2 Kings", "kings 2": "2 Kings", "melachim b": "2 Kings",
    "isa": "Isaiah", "yeshayahu": "Isaiah", "jer": "Jeremiah", "yirmiyahu": "Jeremiah",
    "ezek": "Ezekiel", "yechezkel": "Ezekiel", "hos": "Hosea", "obad": "Obadiah",
    "mic": "Micah", "nah": "Nahum", "hab": "Habakkuk", "zeph": "Zephaniah",
    "hag": "Haggai", "zech": "Zechariah", "mal": "Malachi",
    "ps": "Psalms", "psalm": "Psalms", "tehillim": "Psalms", "prov": "Proverbs", "mishlei": "Proverbs",
    "iyov": "Job", "song": "Song of Songs", "song of solomon": "Song of Songs",
    "shir hashirim": "Song of Songs", "canticles": "Song of Songs", "lam": "Lamentations",
    "eicha": "Lamentations", "eccl": "Ecclesiastes", "kohelet": "Ecclesiastes", "qohelet": "Ecclesiastes",
    "esth": "Esther", "dan": "Daniel", "neh": "Nehemiah",
    "1chr": "1 Chronicles", "i chronicles": "1 Chronicles", "chronicles 1": "1 Chronicles",
    "2chr": "2 Chronicles", "ii chronicles": "2 Chronicles", "chronicles 2": "2 Chronicles",
    "תהילים": "Psalms", "ישעיה": "Isaiah", "ירמיה": "Jeremiah",
    "שמואל א׳": "1 Samuel", "שמואל ב׳": "2 Samuel", "מלכים א׳": "1 Kings", "מלכים ב׳": "2 Kings",
    "דברי הימים א׳": "1 Chronicles", "דברי הימים ב׳": "2 Chronicles",
}

BY_OSIS = {b[0]: b for b in BOOKS}
BY_NAME = {b[1]: b for b in BOOKS}
BOOK_ORDER = {b[1]: i + 1 for i, b in enumerate(BOOKS)}


def _norm(s: str) -> str:
    return " ".join(s.lower().replace(".", " ").replace("_", " ").split())


_LOOKUP = {}
for osis, en, he, _sec in BOOKS:
    for key in (osis, en, he):
        _LOOKUP[_norm(key)] = en
for k, v in ALIASES.items():
    _LOOKUP[_norm(k)] = v


def resolve_book(name: str) -> str | None:
    """Return the English book name for any accepted spelling, or None."""
    return _LOOKUP.get(_norm(name))
