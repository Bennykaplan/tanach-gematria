"""Smoke test for a running MCP server, speaking raw JSON-RPC over Streamable HTTP.

python tests/smoke_mcp.py [MCP_URL]      (default http://127.0.0.1:8002/mcp)
"""
import json
import os
import sys

import httpx

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8002/mcp"
BASE_H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
          "MCP-Protocol-Version": "2025-06-18"}
H = {**BASE_H, "Authorization": f"Bearer {os.environ['API_KEY']}"}
fails = 0


def check(name, cond, info=""):
    global fails
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    fails += not cond


def rpc(method, params=None, headers=H, id_=1):
    r = httpx.post(URL, headers=headers, timeout=180,
                   json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})
    if r.status_code != 200:
        return r.status_code, r.text
    text = r.text
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        text = [ln[5:] for ln in text.splitlines() if ln.startswith("data:")][-1]
    return 200, json.loads(text)


init = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "1"}}
for hdrs, label in ((BASE_H, "no key"), ({**BASE_H, "Authorization": "Bearer wrong"}, "wrong key")):
    s, _ = rpc("initialize", init, headers=hdrs)
    check(f"rejects {label}", s == 401, s)
check("rejects GET without key", httpx.get(URL, timeout=60).status_code == 401)

s, d = rpc("initialize", init)
check("initialize", s == 200 and d["result"]["serverInfo"]["name"] == "tanach-gematria", str(d)[:200])
s, d = rpc("tools/list")
tools = {t["name"]: t for t in d["result"]["tools"]} if s == 200 else {}
check("tools/list", len(tools) >= 10, ", ".join(tools))
for name, t in tools.items():
    print(f"   - {name}: {t['description'].splitlines()[0][:110]}")


def call(name, args):
    s, d = rpc("tools/call", {"name": name, "arguments": args})
    if s != 200 or "result" not in d:
        return None, str(d)[:300]
    res = d["result"]
    body = res["content"][0]["text"]
    return (None if res.get("isError") else json.loads(body)), body[:300]


d, raw = call("gematria_lookup", {"query": "שלום", "limit": 3})
check("gematria_lookup word", d and d["gematria"]["value"] == 376 and len(d["matches"]) == 3,
      d and [(m["text"], m["source"]["ref"]) for m in d["matches"]])
d, raw = call("gematria_lookup", {"query": "26"})
check("gematria_lookup number", d and len(d["matches"]) == 20)
d, raw = call("calculate_gematria", {"text": "ישראל"})
check("calculate_gematria", d and d["value"] == 541)
d, raw = call("compare_gematria", {"terms": ["יין", "סוד"]})
check("compare_gematria", d and d["all_equal_standard"])
d, raw = call("get_verse", {"reference": "Deuteronomy 6:4"})
check("get_verse", d and d["value"] == 1118, d and d["value"])
d, raw = call("get_chapter", {"book": "Psalms", "chapter": 23})
check("get_chapter", d and d["verse_count"] == 6)
d, raw = call("find_name_verse", {"name": "דוד", "limit": 2})
check("find_name_verse", d and d["names"][0]["total_verses"] > 0)
d, raw = call("search_text", {"text": "שמע ישראל"})
check("search_text", d and d["total_occurrences"] >= 1, d and d["total_occurrences"])
d, raw = call("number_profile", {"value": 613})
check("number_profile", d and d["hebrew_numeral"] == "תרי״ג")
d, raw = call("find_torah_codes", {"term": "תורה", "min_skip": 50, "max_skip": 50})
check("find_torah_codes", d and any(h["start"] == "Genesis 1:1" for h in d["hits"]))
d, raw = call("list_books", {})
check("list_books", d and len(d["books"]) == 39)
d, raw = call("about_index", {})
check("about_index", d and d["total_rows"] > 900_000)
d, raw = call("gematria_lookup", {"query": "Moshe"})
check("bad input surfaces as tool error", d is None and "Hebrew" in raw, raw[:120])

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
