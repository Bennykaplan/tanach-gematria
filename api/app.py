"""Tanach Gematria REST API.

Every request must carry `Authorization: Bearer <API_KEY>`; all
others get 401. Run with:  uvicorn app:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import bisect
import hmac
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import gematria as g
from books import BOOK_ORDER, BOOKS, BY_NAME, SECTIONS, resolve_book

API_KEY = os.environ["API_KEY"]  # required; no default
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost:54329/tanach")
MAX_LIMIT = 100

RANKING_RULE = (
    "Exact value matches, grouped by identical Hebrew text. Ranked by (1) how many times that text "
    "occurs in Tanach, most first; (2) fewer words first; (3) earliest first occurrence in canonical "
    "order (Genesis 1:1 first). The query's own text is left out unless include_self=true."
)

pool = ConnectionPool(
    DATABASE_URL, min_size=1, max_size=int(os.environ.get("DB_POOL_SIZE", "5")), open=False,
    # prepare_threshold=None: works behind PgBouncer/Supabase transaction poolers.
    kwargs={"prepare_threshold": None, "row_factory": dict_row, "autocommit": True},
)

@asynccontextmanager
async def lifespan(_app):
    pool.open(wait=False)
    yield
    pool.close()


app = FastAPI(
    lifespan=lifespan,
    title="Tanach Gematria API",
    version="1.0.0",
    description="Gematria index of every verse and every 1-5 word sequence in Tanach (WLC). "
                "Send `Authorization: Bearer <API_KEY>` with every request.",
)


@app.middleware("http")
async def require_bearer(request: Request, call_next):
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode(), API_KEY.encode()):
        return JSONResponse({"error": "unauthorized",
                             "detail": "Send the header 'Authorization: Bearer <key>'."},
                            status_code=401, headers={"WWW-Authenticate": "Bearer"})
    return await call_next(request)


def q(sql: str, params=()) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchall()


# ---------------------------------------------------------------- helpers

METHOD_COL = {m: m for m in g.INDEXED_METHODS}
Method = Literal["standard", "gadol", "katan", "siduri"]
Kind = Literal["any", "word", "phrase", "verse"]
BOOK_HE = {b[1]: b[2] for b in BOOKS}
BOOK_SECTION = {b[1]: b[3] for b in BOOKS}


def plain_numeral(n: int) -> str:
    return g.hebrew_numeral(n).replace("׳", "").replace("״", "")


def source(book: str, chapter: int, verse: int) -> dict:
    return {
        "book": book, "book_he": BOOK_HE[book], "section": BOOK_SECTION[book],
        "chapter": chapter, "verse": verse,
        "ref": f"{book} {chapter}:{verse}",
        "ref_he": f"{BOOK_HE[book]} {plain_numeral(chapter)}:{plain_numeral(verse)}",
    }


def join_vocalized(ws: list[str]) -> str:
    out = ""
    for w in ws:
        out += w if (not out or out.endswith("־")) else " " + w
    return out.rstrip("־")


def classify(raw: str) -> tuple[str, int | None, str]:
    """Return (type, number, plain_text). type is number | word | name."""
    s = raw.strip()
    digits = s.replace(",", "").replace(" ", "")
    if re.fullmatch(r"\d{1,7}", digits):
        return "number", int(digits), ""
    if not g.has_hebrew(s):
        raise HTTPException(400, "Input must be a number or Hebrew text (letters א-ת, vowels allowed). "
                                 "Transliterate names into Hebrew first, e.g. 'Moshe' -> משה.")
    ws = g.words(s)
    return ("word" if len(ws) == 1 else "name"), None, " ".join(ws)


def describe_text(plain: str) -> dict:
    vals = g.all_values(plain)
    ws = plain.split()
    return {
        "text": plain, "words": len(ws), "letters": len(plain.replace(" ", "")),
        "value": vals["standard"], "hebrew_numeral": g.hebrew_numeral(vals["standard"]),
        "methods": vals,
        "variants": {"kolel": vals["standard"] + 1, "with_word_count": vals["standard"] + len(ws)},
        "atbash_text": g.atbash_text(plain),
        "breakdown": g.breakdown(plain),
    }


def book_filter(book: str | None, section: str | None) -> list[str] | None:
    names = None
    if book:
        en = resolve_book(book)
        if not en:
            raise HTTPException(400, f"Unknown book '{book}'. See /v1/books for names.")
        names = [en]
    if section:
        sec = {"torah": "Torah", "neviim": "Neviim", "nevi'im": "Neviim", "prophets": "Neviim",
               "ketuvim": "Ketuvim", "writings": "Ketuvim"}.get(section.lower())
        if not sec:
            raise HTTPException(400, f"section must be one of {', '.join(SECTIONS)}")
        in_sec = [b[1] for b in BOOKS if b[3] == sec]
        names = in_sec if names is None else [n for n in names if n in in_sec]
    return names


def find_matches(value: int, method: str = "standard", kind: str = "any", books: list[str] | None = None,
                 min_words: int | None = None, max_words: int | None = None, exclude_text: str | None = None,
                 limit: int = 20, offset: int = 0, sources_per_match: int = 3) -> dict:
    col = METHOD_COL[method]
    where, params = [f"{col} = %s"], [value]
    if kind != "any":
        where.append("kind = %s")
        params.append(kind)
    if books:
        where.append("book = ANY(%s)")
        params.append(books)
    if min_words:
        where.append("n_words >= %s")
        params.append(min_words)
    if max_words:
        where.append("n_words <= %s")
        params.append(max_words)
    if exclude_text:
        where.append("text <> %s")
        params.append(exclude_text)
    w = " AND ".join(where)
    sql = f"""
        WITH grouped AS (
            SELECT text, min(n_words) AS n_words,
                   count(DISTINCT verse_id::bigint * 1000 + word_start) AS occurrences,
                   min(verse_id::bigint * 1000 + word_start) AS first_pos,
                   bool_or(kind = 'verse') AS is_full_verse
            FROM gematria.entries WHERE {w} GROUP BY text
        ), ranked AS (
            SELECT *, count(*) OVER () AS total_texts, sum(occurrences) OVER () AS total_occ
            FROM grouped ORDER BY occurrences DESC, n_words ASC, first_pos ASC
            LIMIT %s OFFSET %s
        )
        SELECT r.*, s.srcs FROM ranked r
        CROSS JOIN LATERAL (
            SELECT json_agg(json_build_object('book', e.book, 'chapter', e.chapter, 'verse', e.verse,
                     'vocalized', CASE WHEN e.kind = 'verse' THEN v.text_vocalized
                                   ELSE array_to_string(v.words_vocalized[e.word_start + 1 :
                                        e.word_start + e.n_words], '|') END)
                     ORDER BY e.verse_id, e.word_start) AS srcs
            FROM (SELECT DISTINCT ON (verse_id, word_start) * FROM gematria.entries
                  WHERE text = r.text AND {w}
                  ORDER BY verse_id, word_start, (kind = 'verse') DESC LIMIT %s) e
            JOIN gematria.verses v ON v.id = e.verse_id
        ) s
        ORDER BY r.occurrences DESC, r.n_words ASC, r.first_pos ASC
    """
    rows = q(sql, [*params, limit, offset, *params, sources_per_match])
    matches = []
    for i, r in enumerate(rows):
        srcs = r["srcs"] or []
        first = srcs[0] if srcs else None
        voc = first["vocalized"] if first else ""
        voc = join_vocalized(voc.split("|"))
        matches.append({
            "rank": offset + i + 1,
            "text": r["text"],
            "text_vocalized": voc,
            "kind": "verse" if (r["is_full_verse"] and (kind == "verse" or r["n_words"] > 5))
                    else ("word" if r["n_words"] == 1 else "phrase"),
            "n_words": r["n_words"],
            "is_full_verse": r["is_full_verse"],
            "value": value,
            "occurrences": r["occurrences"],
            "source": source(first["book"], first["chapter"], first["verse"]) if first else None,
            "more_sources": [source(s["book"], s["chapter"], s["verse"])["ref"] for s in srcs[1:]],
        })
    return {
        "method": method, "value": value,
        "total_matching_texts": rows[0]["total_texts"] if rows else 0,
        "total_occurrences": int(rows[0]["total_occ"]) if rows else 0,
        "returned": len(matches), "offset": offset,
        "ranking": RANKING_RULE,
        "matches": matches,
    }


def check_limit(limit: int) -> int:
    if not 1 <= limit <= MAX_LIMIT:
        raise HTTPException(400, f"limit must be 1-{MAX_LIMIT}")
    return limit


# ---------------------------------------------------------------- core endpoint

@app.get("/v1/lookup", summary="Gematria + top matches for a number, word or name")
def lookup(
    q_: str = Query(..., alias="q", description="A number (e.g. 26), a Hebrew word (שלום) or a name (משה בן עמרם)."),
    method: Method = "standard",
    kind: Kind = "any",
    book: str | None = None,
    section: str | None = Query(None, description="Torah | Neviim | Ketuvim"),
    min_words: int | None = Query(None, ge=1),
    max_words: int | None = Query(None, ge=1),
    include_self: bool = False,
    limit: int = 20,
    offset: int = Query(0, ge=0),
):
    typ, number, plain = classify(q_)
    result = {"query": {"input": q_, "type": typ}}
    if typ == "number":
        value = number
        result["query"]["hebrew_numeral"] = g.hebrew_numeral(value)
    else:
        info = describe_text(plain)
        value = info["methods"][method]
        result["query"]["normalized"] = plain
        result["gematria"] = info
    result.update(find_matches(value, method, kind, book_filter(book, section), min_words, max_words,
                               None if include_self or typ == "number" else plain,
                               check_limit(limit), offset))
    return result


# ---------------------------------------------------------------- Part 4 endpoints

@app.get("/v1/gematria", summary="Compute gematria (all methods, letter breakdown) without searching")
def calculate(q_: str = Query(..., alias="q")):
    typ, number, plain = classify(q_)
    if typ == "number":
        return {"input": q_, "type": "number", "value": number, "hebrew_numeral": g.hebrew_numeral(number),
                "is_prime": g.is_prime(number)}
    info = describe_text(plain)
    info.update({"input": q_, "type": typ, "is_prime": g.is_prime(info["value"])})
    return info


@app.get("/v1/compare", summary="Compare the gematria of several words or names")
def compare(terms: list[str] = Query(..., description="2-10 Hebrew words/names; repeat the parameter or use '|'")):
    items = [t for raw in terms for t in raw.split("|") if t.strip()]
    if not 2 <= len(items) <= 10:
        raise HTTPException(400, "Give 2-10 terms.")
    rows = []
    for t in items:
        typ, number, plain = classify(t)
        if typ == "number":
            rows.append({"input": t, "text": None, "methods": {m: number for m in g.METHODS}})
        else:
            rows.append({"input": t, "text": plain, "methods": g.all_values(plain)})
    equal = {}
    for m in g.METHODS:
        groups: dict[int, list[str]] = {}
        for r in rows:
            groups.setdefault(r["methods"][m], []).append(r["input"])
        equal[m] = [{"value": v, "terms": ts} for v, ts in groups.items() if len(ts) > 1]
    std = [r["methods"]["standard"] for r in rows]
    return {"terms": rows, "equal_under": equal,
            "all_equal_standard": len(set(std)) == 1,
            "standard_difference": max(std) - min(std), "standard_sum": sum(std)}


_REF_RE = re.compile(r"^\s*(.+?)\s+([0-9\u05D0-\u05EA׳״'\"]+)\s*[:.,\s]\s*([0-9\u05D0-\u05EA׳״'\"]+)\s*$")


def _num(tok: str) -> int:
    tok = tok.strip("׳״'\"")
    return int(tok) if tok.isdigit() else g.value(tok)


def parse_ref(ref: str) -> tuple[str, int, int]:
    m = _REF_RE.match(ref)
    if not m:
        raise HTTPException(400, "Reference must look like 'Genesis 1:1' or 'בראשית א:א'.")
    en = resolve_book(m.group(1))
    if not en:
        raise HTTPException(400, f"Unknown book '{m.group(1)}'. See /v1/books.")
    return en, _num(m.group(2)), _num(m.group(3))


def verse_payload(r: dict, with_words=True) -> dict:
    out = {
        "source": source(r["book"], r["chapter"], r["verse"]),
        "text_pointed": r["text_pointed"], "text_vocalized": r["text_vocalized"], "text": r["text_plain"],
        "word_count": r["word_count"], "letter_count": r["letter_count"],
        "value": r["standard"], "hebrew_numeral": g.hebrew_numeral(r["standard"]),
        "methods": {"standard": r["standard"], "gadol": r["gadol"], "katan": r["katan"], "siduri": r["siduri"]},
    }
    if with_words:
        out["words"] = [{"word": w, "vocalized": vw.rstrip("־"), "value": g.value(w)}
                        for w, vw in zip(r["text_plain"].split(), r["words_vocalized"])]
    return out


@app.get("/v1/verse", summary="A verse with its text, gematria and per-word values")
def get_verse(ref: str | None = Query(None, description="e.g. 'Genesis 1:1', 'Gen 1:1', 'בראשית א:א'"),
              book: str | None = None, chapter: int | None = None, verse: int | None = None,
              same_value_limit: int = 10):
    if ref:
        en, chapter, verse = parse_ref(ref)
    elif book and chapter and verse:
        en = resolve_book(book)
        if not en:
            raise HTTPException(400, f"Unknown book '{book}'.")
    else:
        raise HTTPException(400, "Give ref, or book + chapter + verse.")
    rows = q("SELECT * FROM gematria.verses WHERE book_order = %s AND chapter = %s AND verse = %s",
             (BOOK_ORDER[en], chapter, verse))
    if not rows:
        raise HTTPException(404, f"{en} {chapter}:{verse} does not exist in this text.")
    r = rows[0]
    out = verse_payload(r)
    same = q("SELECT * FROM gematria.verses WHERE standard = %s AND id <> %s ORDER BY id LIMIT %s",
             (r["standard"], r["id"], check_limit(same_value_limit)))
    out["verses_with_same_value"] = [
        {"source": source(s["book"], s["chapter"], s["verse"]), "text_vocalized": s["text_vocalized"]}
        for s in same]
    return out


@app.get("/v1/chapter", summary="Every verse of a chapter with its gematria")
def get_chapter(book: str, chapter: int):
    en = resolve_book(book)
    if not en:
        raise HTTPException(400, f"Unknown book '{book}'.")
    rows = q("SELECT * FROM gematria.verses WHERE book_order = %s AND chapter = %s ORDER BY verse",
             (BOOK_ORDER[en], chapter))
    if not rows:
        raise HTTPException(404, f"{en} has no chapter {chapter}.")
    return {"book": en, "book_he": BOOK_HE[en], "chapter": chapter, "verse_count": len(rows),
            "chapter_total": sum(r["standard"] for r in rows),
            "verses": [{"verse": r["verse"], "value": r["standard"], "text_vocalized": r["text_vocalized"]}
                       for r in rows]}


FINAL_TO_REG = str.maketrans("ךםןףץ", "כמנפצ")


@app.get("/v1/name-verse", summary="Verses for a name: begin with its first letter and end with its last")
def name_verse(name: str, limit: int = 20, book: str | None = None, section: str | None = None):
    """The custom of saying a verse for one's name at the end of the Amidah."""
    _typ, _n, plain = classify(name)
    if not plain:
        raise HTTPException(400, "Give a Hebrew name.")
    limit = check_limit(limit)
    books = book_filter(book, section)
    results = []
    bf, bp = (" AND book = ANY(%s)", [books]) if books else ("", [])
    for word in plain.split():
        first, last = word[0], word[-1].translate(FINAL_TO_REG)
        cond = ("text_plain LIKE %s AND translate(right(text_plain, 1), 'ךםןףץ', 'כמנפצ') = %s" + bf)
        cparams = [first + "%", last, *bp]
        rows = q(f"""SELECT *, (' ' || text_plain || ' ') LIKE %s AS contains_name
                     FROM gematria.verses WHERE {cond}
                     ORDER BY contains_name DESC, (standard = %s) DESC, id LIMIT %s""",
                 [f"% {word} %", *cparams, g.value(word), limit])
        total = q(f"SELECT count(*) AS c FROM gematria.verses WHERE {cond}", cparams)[0]["c"]
        results.append({
            "name": word, "first_letter": first, "last_letter": word[-1], "value": g.value(word),
            "total_verses": total,
            "verses": [{"source": source(r["book"], r["chapter"], r["verse"]),
                        "text_vocalized": r["text_vocalized"], "value": r["standard"],
                        "contains_name": r["contains_name"],
                        "same_value_as_name": r["standard"] == g.value(word)} for r in rows],
        })
    return {"input": name, "custom": "A verse that begins with the first letter of the name and ends with its "
                                    "last letter, said at the end of the Amidah. Verses that also contain the "
                                    "name come first.",
            "names": results}


@app.get("/v1/search", summary="Find where a Hebrew word or phrase occurs in Tanach")
def search(text: str, mode: Literal["exact", "substring"] = "exact", book: str | None = None,
           section: str | None = None, limit: int = 20, offset: int = Query(0, ge=0)):
    _typ, _n, plain = classify(text)
    if not plain:
        raise HTTPException(400, "Give Hebrew text.")
    limit = check_limit(limit)
    books = book_filter(book, section)
    n = len(plain.split())
    bf, bp = (" AND book = ANY(%s)", [books]) if books else ("", [])
    if mode == "exact" and n <= 5:
        rows = q(f"""SELECT DISTINCT ON (verse_id, word_start) book, chapter, verse, verse_id, word_start
                     FROM gematria.entries WHERE text = %s AND kind <> 'verse' {bf}
                     ORDER BY verse_id, word_start LIMIT %s OFFSET %s""", [plain, *bp, limit, offset])
        total = q(f"SELECT count(*) AS c FROM gematria.entries WHERE text = %s AND kind <> 'verse' {bf}",
                  [plain, *bp])[0]["c"]
        ids = [r["verse_id"] for r in rows]
    else:
        pat = f"% {plain} %" if mode == "exact" else f"%{plain}%"
        total = q(f"SELECT count(*) AS c FROM gematria.verses WHERE (' ' || text_plain || ' ') LIKE %s {bf}",
                  [pat, *bp])[0]["c"]
        rows = q(f"""SELECT id AS verse_id, book, chapter, verse FROM gematria.verses
                     WHERE (' ' || text_plain || ' ') LIKE %s {bf} ORDER BY id LIMIT %s OFFSET %s""",
                 [pat, *bp, limit, offset])
        ids = [r["verse_id"] for r in rows]
    vt = {r["id"]: r["text_vocalized"] for r in q(
        "SELECT id, text_vocalized FROM gematria.verses WHERE id = ANY(%s)", [ids])} if ids else {}
    return {"text": plain, "mode": mode, "value": g.value(plain), "total_occurrences": total,
            "returned": len(rows), "offset": offset,
            "occurrences": [{"source": source(r["book"], r["chapter"], r["verse"]),
                             "verse_vocalized": vt.get(r["verse_id"])} for r in rows]}


@app.get("/v1/value/{value}", summary="Profile of a number: numeral, primality, how it appears in Tanach")
def value_profile(value: int, method: Method = "standard"):
    if not 1 <= value <= 9_999_999:
        raise HTTPException(400, "value must be 1-9,999,999")
    col = METHOD_COL[method]
    by_kind = q(f"""SELECT kind, count(*) AS rows, count(DISTINCT text) AS texts
                    FROM gematria.entries WHERE {col} = %s GROUP BY kind""", [value])
    by_section = q(f"""SELECT b.section, count(*) AS rows FROM gematria.entries e
                       JOIN gematria.books b ON b.name = e.book WHERE e.{col} = %s
                       GROUP BY b.section""", [value])
    top_words = find_matches(value, method, "word", limit=5, sources_per_match=1)["matches"]
    verses = q(f"SELECT * FROM gematria.verses WHERE {col} = %s ORDER BY id LIMIT 5", [value])
    return {
        "value": value, "method": method, "hebrew_numeral": g.hebrew_numeral(value),
        "is_prime": g.is_prime(value),
        "digit_sum": sum(int(c) for c in str(value)),
        "counts_by_kind": {r["kind"]: {"rows": r["rows"], "distinct_texts": r["texts"]} for r in by_kind},
        "rows_by_section": {r["section"]: r["rows"] for r in by_section},
        "most_common_words": [{"text": m["text"], "text_vocalized": m["text_vocalized"],
                               "occurrences": m["occurrences"], "source": m["source"]["ref"]} for m in top_words],
        "verses_with_this_total": [{"source": source(r["book"], r["chapter"], r["verse"]),
                                    "text_vocalized": r["text_vocalized"]} for r in verses],
    }


# ---------------------------------------------------------------- equidistant letter sequences

_letters_lock = threading.Lock()
_letters: dict | None = None


def _load_letters() -> dict:
    global _letters
    with _letters_lock:
        if _letters is None:
            rows = q("SELECT id, book, chapter, verse, text_plain FROM gematria.verses ORDER BY id")
            parts, starts, refs, book_span = [], [], [], {}
            pos = 0
            for r in rows:
                s = r["text_plain"].replace(" ", "").translate(FINAL_TO_REG)
                starts.append(pos)
                refs.append((r["book"], r["chapter"], r["verse"]))
                span = book_span.setdefault(r["book"], [pos, pos])
                pos += len(s)
                span[1] = pos
                parts.append(s)
            _letters = {"text": "".join(parts), "starts": starts, "refs": refs, "book_span": book_span}
    return _letters


def _ref_at(L: dict, pos: int) -> tuple:
    return L["refs"][bisect.bisect_right(L["starts"], pos) - 1]


@app.get("/v1/els", summary="Equidistant letter sequence (Torah code) search")
def els(term: str, min_skip: int = Query(2, ge=1), max_skip: int = Query(500, ge=1),
        scope: str = Query("Torah", description="Torah (default), Tanach, a section, or a book name"),
        limit: int = 50):
    _typ, _n, plain = classify(term)
    t = plain.replace(" ", "").translate(FINAL_TO_REG)
    if len(t) < 3:
        raise HTTPException(400, "term needs at least 3 letters.")
    if max_skip < min_skip:
        raise HTTPException(400, "max_skip must be >= min_skip.")
    limit = check_limit(limit)
    L = _load_letters()
    if scope.lower() == "tanach":
        lo, hi = 0, len(L["text"])
    else:
        books = book_filter(None, scope) if scope.lower() in ("torah", "neviim", "ketuvim", "prophets",
                                                              "writings", "nevi'im") else book_filter(scope, None)
        spans = [L["book_span"][b] for b in books]
        lo, hi = min(s[0] for s in spans), max(s[1] for s in spans)
    text = L["text"][lo:hi]
    work = (max_skip - min_skip + 1) * len(text)
    if work > 400_000_000:
        raise HTTPException(400, f"Search too large ({len(text):,} letters x {max_skip - min_skip + 1} skips). "
                                 "Narrow the skip range or the scope.")
    t0 = time.time()
    raw, total, cap = [], 0, 5000
    rev = t[::-1]
    patterns = ((t, 1), (rev, -1)) if rev != t else ((t, 1),)
    d = min_skip
    for d in range(min_skip, max_skip + 1):
        for r in range(d):
            s = text[r::d]
            for pattern, sign in patterns:
                i = s.find(pattern)
                while i != -1:
                    total += 1
                    if len(raw) < cap:
                        first = lo + r + i * d
                        raw.append((d, first if sign == 1 else first + (len(t) - 1) * d, sign))
                    i = s.find(pattern, i + 1)
        if total >= cap:
            break
    raw.sort(key=lambda h: (h[0], h[1]))
    hits = []
    for d_, start, sign in raw[:limit]:
        end = start + sign * (len(t) - 1) * d_
        hits.append({"skip": d_ * sign, "start_letter_index": start,
                     "start": source(*_ref_at(L, start))["ref"], "end": source(*_ref_at(L, end))["ref"],
                     "span_letters": (len(t) - 1) * d_ + 1})
    return {"term": plain, "normalized_letters": t, "scope": scope, "letters_searched": len(text),
            "skip_range": [min_skip, max_skip], "found": total, "returned": len(hits),
            "searched_until_skip": d, "stopped_early": total >= cap, "seconds": round(time.time() - t0, 2),
            "note": "Final letters are treated as regular letters. Negative skip = read backwards. "
                    "Hits are listed by smallest skip first.",
            "hits": hits}


# ---------------------------------------------------------------- reference data

@app.get("/v1/books", summary="The 39 books with chapter and verse counts")
def books():
    return {"books": q("SELECT book_order AS order, name, name_he, section, chapters, verses "
                       "FROM gematria.books ORDER BY book_order")}


@app.get("/v1/methods", summary="The gematria methods supported")
def methods():
    return {"methods": g.METHODS, "searchable_methods": list(g.INDEXED_METHODS),
            "letter_values": {m: {ch: t[ch] for ch in g.LETTERS} for m, t in g.TABLES.items()},
            "final_letters_gadol": {f: g.TABLES["gadol"][f] for f in g.FINALS}}


_stats_cache: dict | None = None


@app.get("/v1/stats", summary="Index statistics and source text")
def stats():
    global _stats_cache
    if _stats_cache is None:
        rows = q("SELECT kind, n_words, count(*) AS c FROM gematria.entries GROUP BY kind, n_words ORDER BY 1, 2")
        total = sum(r["c"] for r in rows)
        _stats_cache = {
            "source": "Westminster Leningrad Codex 4.20 (ketiv), via the Open Scriptures Hebrew Bible "
                      "(github.com/openscriptures/morphhb)",
            "total_rows": total,
            "rows": [{"kind": r["kind"], "n_words": r["n_words"] if r["kind"] != "verse" else None,
                      "count": r["c"]} for r in rows if r["kind"] != "verse"]
                    + [{"kind": "verse", "count": sum(r["c"] for r in rows if r["kind"] == "verse")}],
            "verses": q("SELECT count(*) AS c FROM gematria.verses")[0]["c"],
            "ranking": RANKING_RULE,
        }
    return _stats_cache


@app.get("/", summary="API index")
def root():
    return {"name": "Tanach Gematria API", "docs": "/docs", "openapi": "/openapi.json",
            "endpoints": sorted({r.path for r in app.routes if r.path.startswith("/v1")})}


@app.exception_handler(HTTPException)
async def http_error(_request: Request, exc: HTTPException):
    return JSONResponse({"error": "bad_request" if exc.status_code == 400 else "not_found"
                         if exc.status_code == 404 else "error", "detail": exc.detail},
                        status_code=exc.status_code)
