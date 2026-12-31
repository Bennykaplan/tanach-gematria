"""Build the Tanach gematria index and load it into Postgres.

Usage:
    python indexer/build_index.py --wlc path/to/morphhb/wlc [--max-words 5] [--db URL]

Without --db it only parses and prints counts. With --db it (re)creates the
`gematria` schema and loads every row with COPY.

Source: Westminster Leningrad Codex 4.20 as published by the Open Scriptures
Hebrew Bible project (https://github.com/openscriptures/morphhb).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
from books import BOOKS  # noqa: E402
import gematria as g  # noqa: E402

NS = "{http://www.bibletechnologies.net/2003/OSIS/namespace}"
CANTILLATION = re.compile(r"[\u0591-\u05AF\u05BD]")  # accents and meteg


def vocalized(word: str) -> str:
    return CANTILLATION.sub("", unicodedata.normalize("NFC", word))


def parse_verses(wlc_dir: Path):
    """Yield one dict per verse in canonical order."""
    vid = 0
    for order, (osis, en, he, section) in enumerate(BOOKS, start=1):
        tree = etree.parse(str(wlc_dir / f"{osis}.xml"))
        for v in tree.iter(NS + "verse"):
            _book, ch, vs = v.get("osisID").split(".")
            pointed_words: list[str] = []  # each with trailing ־ when a maqaf follows
            for child in v:
                tag = child.tag.replace(NS, "")
                if tag == "w":
                    # Ketiv (the written text) is used; qere readings sit in <note> and are skipped.
                    pointed_words.append("".join(child.itertext()).replace("/", ""))
                elif tag == "seg" and child.get("type") == "x-maqqef" and pointed_words:
                    pointed_words[-1] += "־"
                # x-sof-pasuq, x-paseq, x-pe, x-samekh, x-reversednun and notes are not text.
            plain_words = []
            voc_words = []
            for w in pointed_words:
                p = g.strip_marks(w).replace(" ", "")
                if not p:
                    continue
                plain_words.append(p)
                voc_words.append(vocalized(w))
            vid += 1
            yield {
                "id": vid, "book": en, "book_order": order, "chapter": int(ch), "verse": int(vs),
                "pointed": join_words([unicodedata.normalize("NFC", w) for w in pointed_words]) + "׃",
                "vocalized": join_words(voc_words) + "׃",
                "plain_words": plain_words, "voc_words": voc_words,
            }


def join_words(ws: list[str]) -> str:
    out = ""
    for w in ws:
        out += w if (not out or out.endswith("־")) else " " + w
    return out


def values(text: str) -> tuple[int, int, int, int]:
    return (g.value(text, "standard"), g.value(text, "gadol"),
            g.value(text, "katan"), g.value(text, "siduri"))


def pg_array(items: list[str]) -> str:
    return "{" + ",".join('"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"' for s in items) + "}"


def build(wlc_dir: Path, max_words: int):
    verses, entries, books = [], [], {}
    eid = 0
    for v in parse_verses(wlc_dir):
        pw = v["plain_words"]
        plain = " ".join(pw)
        st, ga, ka, si = values(plain)
        verses.append((v["id"], v["book"], v["book_order"], v["chapter"], v["verse"], v["pointed"],
                       v["vocalized"], plain, pg_array(v["voc_words"]), len(pw),
                       len(plain.replace(" ", "")), st, ga, ka, si))
        b = books.setdefault(v["book_order"], {"chapters": set(), "verses": 0})
        b["chapters"].add(v["chapter"])
        b["verses"] += 1
        src = (v["book"], v["chapter"], v["verse"], v["id"])
        eid += 1
        entries.append((eid, "verse", len(pw), plain, st, ga, ka, si, *src, 0))
        for n in range(1, max_words + 1):
            for start in range(0, len(pw) - n + 1):
                t = " ".join(pw[start:start + n])
                eid += 1
                entries.append((eid, "word" if n == 1 else "phrase", n, t, *values(t), *src, start))
    book_rows = [(o, en, he, sec, len(books[o]["chapters"]), books[o]["verses"])
                 for o, (_osis, en, he, sec) in enumerate(BOOKS, start=1)]
    return book_rows, verses, entries


INDEXES = """
CREATE INDEX entries_standard_idx ON gematria.entries (standard);
CREATE INDEX entries_gadol_idx    ON gematria.entries (gadol);
CREATE INDEX entries_katan_idx    ON gematria.entries (katan);
CREATE INDEX entries_siduri_idx   ON gematria.entries (siduri);
CREATE INDEX entries_text_idx     ON gematria.entries (text);
CREATE INDEX verses_standard_idx  ON gematria.verses (standard);
ANALYZE gematria.books; ANALYZE gematria.verses; ANALYZE gematria.entries;
"""


def load(db_url: str, book_rows, verses, entries):
    import psycopg
    schema = (Path(__file__).parent / "schema.sql").read_text()
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(schema)
        with conn.cursor() as cur:
            for table, cols, rows in (
                ("books", "book_order,name,name_he,section,chapters,verses", book_rows),
                ("verses", "id,book,book_order,chapter,verse,text_pointed,text_vocalized,text_plain,"
                           "words_vocalized,word_count,letter_count,standard,gadol,katan,siduri", verses),
                ("entries", "id,kind,n_words,text,standard,gadol,katan,siduri,book,chapter,verse,"
                            "verse_id,word_start", entries),
            ):
                t0 = time.time()
                with cur.copy(f"COPY gematria.{table} ({cols}) FROM STDIN") as cp:
                    for r in rows:
                        cp.write_row(r)
                print(f"loaded {len(rows):>9,} rows into gematria.{table} in {time.time() - t0:.0f}s")
        t0 = time.time()
        conn.execute(INDEXES)
        print(f"built indexes in {time.time() - t0:.0f}s")
        size = conn.execute("SELECT pg_size_pretty(sum(pg_total_relation_size(c.oid))) FROM pg_class c "
                            "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'gematria' "
                            "AND c.relkind = 'r'").fetchone()[0]
        print(f"schema size: {size}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wlc", required=True, type=Path)
    ap.add_argument("--max-words", type=int, default=5)
    ap.add_argument("--db", default=os.environ.get("DATABASE_URL"))
    a = ap.parse_args()
    book_rows, verses, entries = build(a.wlc, a.max_words)
    from collections import Counter
    c = Counter((e[1], e[2]) if e[1] != "verse" else ("verse", "-") for e in entries)
    print(f"verses: {len(verses):,}  words: {sum(v[9] for v in verses):,}  entries: {len(entries):,}")
    for k in sorted(c, key=str):
        print(f"  {k}: {c[k]:,}")
    if a.db:
        load(a.db, book_rows, verses, entries)


if __name__ == "__main__":
    main()
