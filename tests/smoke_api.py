"""Smoke test for a running API.  python tests/smoke_api.py [BASE_URL]"""
import json
import os
import sys

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001").rstrip("/")
H = {"Authorization": f"Bearer {os.environ['API_KEY']}"}
c = httpx.Client(base_url=BASE, headers=H, timeout=120)
fails = 0


def check(name, cond, info=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    fails += not cond


def get(path, **params):
    r = c.get(path, params=params)
    return r.status_code, (r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text)


# auth
for hdrs, label in (({}, "no header"), ({"Authorization": "Bearer wrong"}, "wrong key"),
                    ({"Authorization": os.environ["API_KEY"]}, "no Bearer scheme"), ({"X-API-Key": os.environ["API_KEY"]}, "other header")):
    r = httpx.get(BASE + "/v1/lookup", params={"q": "26"}, headers=hdrs, timeout=60)
    check(f"rejects {label}", r.status_code == 401, r.status_code)
check("rejects /docs without key", httpx.get(BASE + "/docs", timeout=60).status_code == 401)

s, d = get("/v1/lookup", q="מָשִׁיחַ")
check("word lookup", s == 200 and d["gematria"]["value"] == 358 and len(d["matches"]) == 20,
      f"{d['query']} -> {d['gematria']['value']}")
check("matches carry text and source", all(m["text"] and m["source"]["ref"] for m in d["matches"]))
check("query text excluded", all(m["text"] != "משיח" for m in d["matches"]))
s, d = get("/v1/lookup", q="2701", kind="verse")
check("number lookup finds Genesis 1:1", s == 200 and d["matches"][0]["source"]["ref"] == "Genesis 1:1")
s, d = get("/v1/lookup", q="משה בן עמרם")
check("name lookup", s == 200 and d["gematria"]["value"] == 747 and d["query"]["type"] == "name")
s, d = get("/v1/lookup", q="Moshe")
check("non-Hebrew rejected with 400", s == 400, d)
s, d = get("/v1/lookup", q="אהבה", section="Torah", kind="verse", limit=3)
check("filters", s == 200 and all(m["source"]["section"] == "Torah" for m in d["matches"]))
s, d = get("/v1/lookup", q="אהבה", method="katan", limit=3)
check("other method", s == 200 and d["method"] == "katan" and d["value"] == 13)

s, d = get("/v1/gematria", q="בְּרֵאשִׁית")
check("calculate", s == 200 and d["value"] == 913 and d["methods"]["siduri"] == 76, d.get("methods"))
s, d = get("/v1/gematria", q="5787")
check("hebrew numeral", s == 200 and d["hebrew_numeral"] == "ה׳תשפ״ז", d)
s, d = c.get("/v1/compare", params=[("terms", "משיח"), ("terms", "נחש"), ("terms", "יין")]).status_code, None
r = c.get("/v1/compare", params=[("terms", "משיח"), ("terms", "נחש")]).json()
check("compare", r["all_equal_standard"] is True)
s, d = get("/v1/verse", ref="בראשית א:א")
check("verse by Hebrew ref", s == 200 and d["value"] == 2701 and len(d["words"]) == 7)
s, d = get("/v1/verse", ref="Gen 1:1")
check("verse by short ref", s == 200 and d["source"]["ref"] == "Genesis 1:1")
s, d = get("/v1/verse", ref="Genesis 99:1")
check("missing verse 404", s == 404)
s, d = get("/v1/chapter", book="Ruth", chapter=1)
check("chapter", s == 200 and d["verse_count"] == 22)
s, d = get("/v1/name-verse", name="בנימין", limit=3)
v = d["names"][0]["verses"][0]["text_vocalized"] if s == 200 else ""
check("name verse", s == 200 and d["names"][0]["total_verses"] > 0, v)
s, d = get("/v1/search", text="ואהבת לרעך כמוך")
check("phrase search", s == 200 and d["total_occurrences"] >= 1 and
      d["occurrences"][0]["source"]["ref"] == "Leviticus 19:18", d.get("total_occurrences"))
s, d = get("/v1/search", text="ירושלם", limit=2)
check("word search", s == 200 and d["total_occurrences"] > 300, d.get("total_occurrences"))
s, d = get("/v1/value/26")
check("value profile", s == 200 and d["hebrew_numeral"] == "כ״ו", d.get("most_common_words", [])[:1])
s, d = get("/v1/els", term="תורה", min_skip=50, max_skip=50, limit=50)
check("ELS finds the Torah at skip 50 from Genesis 1:1",
      s == 200 and any(h["skip"] == 50 and h["start"] == "Genesis 1:1" for h in d["hits"]),
      json.dumps(d.get("hits", [])[:2], ensure_ascii=False))
s, d = get("/v1/books")
check("books", s == 200 and len(d["books"]) == 39)
s, d = get("/v1/stats")
check("stats", s == 200 and d["total_rows"] > 900_000, d.get("total_rows"))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
