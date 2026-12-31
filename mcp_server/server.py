"""Tanach Gematria MCP server (Streamable HTTP).

It never touches the database: every tool calls the REST API over HTTP.
Every request must carry `Authorization: Bearer <API_KEY>`.

Run:  uvicorn server:app --host 0.0.0.0 --port 8000
Env:  API_URL (the REST API base URL), API_KEY (required)
"""
from __future__ import annotations

import hmac
import os
from typing import Annotated, Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8001").rstrip("/")
API_KEY = os.environ["API_KEY"]  # required; no default

INSTRUCTIONS = """\
Gematria over the whole Hebrew Bible (Tanach, Westminster Leningrad Codex). The index holds every
verse and every 1-5 word sequence in it, with standard gematria (א=1 … ת=400) and three other methods.

How to use it:
- Gematria of a word or name, and what in Tanach shares its value -> gematria_lookup.
- Only the number (no search), letter-by-letter breakdown, other methods -> calculate_gematria.
- "Do X and Y have the same gematria?" -> compare_gematria.
- A verse by reference, or a whole chapter -> get_verse / get_chapter.
- A person's "pasuk for their name" (verse that starts with the name's first letter and ends with its
  last) -> find_name_verse.
- Where a word or phrase appears -> search_text. Hidden "Torah codes" -> find_torah_codes.
- What is notable about a number -> number_profile.
All Hebrew input may include vowels; they are ignored. Names in English must be written in Hebrew
letters first (Moshe -> משה, David -> דוד). Cite matches by their `source.ref`.
"""

mcp = MCPServer(name="tanach-gematria", title="Tanach Gematria", instructions=INSTRUCTIONS,
                version="1.0.0")

_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url=API_URL, headers={"Authorization": f"Bearer {API_KEY}"},
                                    timeout=httpx.Timeout(90.0, connect=60.0))
    return _client


async def call_api(path: str, params: dict[str, Any] | list[tuple[str, Any]]) -> dict:
    if isinstance(params, dict):
        params = {k: v for k, v in params.items() if v is not None}
    r = await client().get(path, params=params)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ToolError(f"API error {r.status_code}: {detail}")
    return r.json()


RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

Method = Annotated[Literal["standard", "gadol", "katan", "siduri"], Field(
    description="Counting method. standard (default): א=1…ת=400, finals as regular letters. "
                "gadol: finals ך500 ם600 ן700 ף800 ץ900. katan: each letter reduced to one digit. "
                "siduri: alphabet position 1-22.")]
Book = Annotated[str | None, Field(description="Limit to one book, English or Hebrew name, e.g. 'Genesis', "
                                               "'Psalms', 'תהלים'.")]
Section = Annotated[Literal["Torah", "Neviim", "Ketuvim"] | None, Field(
    description="Limit to one part of Tanach.")]


@mcp.tool(annotations=RO, structured_output=False)
async def gematria_lookup(
    query: Annotated[str, Field(description="A number (e.g. '26'), a Hebrew word ('שלום') or a name / phrase "
                                            "of several Hebrew words ('משה בן עמרם').")],
    method: Method = "standard",
    kind: Annotated[Literal["any", "word", "phrase", "verse"], Field(
        description="Only single words, only 2-5 word phrases, only whole verses, or any (default).")] = "any",
    book: Book = None,
    section: Section = None,
    min_words: Annotated[int | None, Field(ge=1, description="Minimum words in a match.")] = None,
    max_words: Annotated[int | None, Field(ge=1, description="Maximum words in a match.")] = None,
    limit: Annotated[int, Field(ge=1, le=100, description="How many matches (default 20).")] = 20,
    offset: Annotated[int, Field(ge=0, description="Skip this many matches, for paging.")] = 0,
) -> dict:
    """Main tool. Gives the gematria of a Hebrew word or name and the top matches in Tanach with the same
    value; or, given a number, the top matches for that number.

    Returns: `gematria` (for text input: value, all methods, letter-by-letter breakdown, Hebrew numeral),
    `value`, `total_matching_texts`, and `matches`, each with `text` (Hebrew letters), `text_vocalized`
    (with vowels), `kind`, `occurrences` (times that exact text occurs in Tanach), `source` (book, chapter,
    verse, `ref` like 'Genesis 3:1' and `ref_he`) and `more_sources`. Matches are distinct texts ranked by
    occurrences, then fewer words, then earliest in Tanach; the query's own text is left out.

    Use it for "what is the gematria of X", "what equals 358", "what words share my name's value".
    Use kind='verse' for whole verses with that total."""
    return await call_api("/v1/lookup", {"q": query, "method": method, "kind": kind, "book": book,
                                         "section": section, "min_words": min_words, "max_words": max_words,
                                         "limit": limit, "offset": offset})


@mcp.tool(annotations=RO, structured_output=False)
async def calculate_gematria(
    text: Annotated[str, Field(description="Hebrew word/phrase/name, or a number to write as a Hebrew numeral.")],
) -> dict:
    """Computes the gematria of Hebrew text without searching Tanach: the value under every method
    (standard, gadol, katan, siduri, atbash), the kolel variants, the per-word and per-letter breakdown,
    the atbash-transformed text, the Hebrew numeral of the value and whether it is prime. Given a number,
    returns it as a Hebrew numeral (e.g. 5787 -> ה׳תשפ״ז). Use when only the calculation or an explanation of
    how the number was reached is wanted; it is faster than gematria_lookup."""
    return await call_api("/v1/gematria", {"q": text})


@mcp.tool(annotations=RO, structured_output=False)
async def compare_gematria(
    terms: Annotated[list[str], Field(min_length=2, max_length=10,
                                      description="2-10 Hebrew words or names (or numbers) to compare.")],
) -> dict:
    """Compares several words or names: each one's value under every method, which of them are equal under
    which method (`equal_under`), whether all are equal in standard gematria, and the difference and sum of
    their standard values. Use for "is X equal to Y in gematria?" or "how do these names compare?"."""
    return await call_api("/v1/compare", [("terms", t) for t in terms])


@mcp.tool(annotations=RO, structured_output=False)
async def get_verse(
    reference: Annotated[str, Field(description="Verse reference such as 'Genesis 1:1', 'Gen 1:1', 'Psalms 23:1' "
                                                "or Hebrew 'בראשית א:א'.")],
) -> dict:
    """Returns one verse: its Hebrew text (with cantillation, with vowels only, and letters only), its total
    gematria under each method, each word with its value, and other verses whose total is the same.
    Use when the user names a verse, or to show the full context of a match's source."""
    return await call_api("/v1/verse", {"ref": reference})


@mcp.tool(annotations=RO, structured_output=False)
async def get_chapter(
    book: Annotated[str, Field(description="Book name, English or Hebrew.")],
    chapter: Annotated[int, Field(ge=1, description="Chapter number.")],
) -> dict:
    """Returns every verse of a chapter with its vocalized text and gematria, plus the chapter's total.
    Use to scan a chapter's verse values or read a passage in Hebrew."""
    return await call_api("/v1/chapter", {"book": book, "chapter": chapter})


@mcp.tool(annotations=RO, structured_output=False)
async def find_name_verse(
    name: Annotated[str, Field(description="A Hebrew first name, or several names separated by spaces "
                                           "(each is handled separately), e.g. 'בנימין' or 'שרה רבקה'.")],
    book: Book = None,
    section: Section = None,
    limit: Annotated[int, Field(ge=1, le=100, description="Verses per name (default 20).")] = 20,
) -> dict:
    """Finds the traditional "verse for a name" (pasuk l'shmo): verses that begin with the first letter of the
    name and end with its last letter, which many people say at the end of the Amidah. Verses that also contain
    the name itself come first, then verses whose gematria equals the name's. Returns, per name, the count of
    qualifying verses and the verses with source and vocalized text. Use when someone asks for the verse for
    their (or a child's) name."""
    return await call_api("/v1/name-verse", {"name": name, "book": book, "section": section, "limit": limit})


@mcp.tool(annotations=RO, structured_output=False)
async def search_text(
    text: Annotated[str, Field(description="Hebrew word or phrase to find (vowels ignored).")],
    mode: Annotated[Literal["exact", "substring"], Field(
        description="exact (default): whole words/phrase. substring: anywhere inside words, e.g. a root.")] = "exact",
    book: Book = None,
    section: Section = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> dict:
    """Finds where a Hebrew word or phrase occurs in Tanach: the total number of occurrences, its gematria,
    and each occurrence's source with the full vocalized verse. Use for "where does X appear?", "how many times
    is X in the Torah?", or to check a phrase's context."""
    return await call_api("/v1/search", {"text": text, "mode": mode, "book": book, "section": section,
                                         "limit": limit, "offset": offset})


@mcp.tool(annotations=RO, structured_output=False)
async def number_profile(
    value: Annotated[int, Field(ge=1, description="The number.")],
    method: Method = "standard",
) -> dict:
    """Describes a number: its Hebrew numeral, whether it is prime, its digit sum, how many words, phrases and
    verses in Tanach have this value (by kind and by Torah/Neviim/Ketuvim), the most common words with this
    value, and the first verses whose total is exactly this number. Use for "what is significant about 613?"
    or to give context for a value."""
    return await call_api(f"/v1/value/{value}", {"method": method})


@mcp.tool(annotations=RO, structured_output=False)
async def find_torah_codes(
    term: Annotated[str, Field(description="Hebrew word to look for, at least 3 letters.")],
    min_skip: Annotated[int, Field(ge=1, description="Smallest letter skip (default 2).")] = 2,
    max_skip: Annotated[int, Field(ge=1, description="Largest letter skip (default 500).")] = 500,
    scope: Annotated[str, Field(description="'Torah' (default), 'Tanach', 'Neviim', 'Ketuvim', or a book name.")]
    = "Torah",
    limit: Annotated[int, Field(ge=1, le=100)] = 50,
) -> dict:
    """Searches for equidistant letter sequences ("Torah codes"): the term spelled by letters at a fixed skip,
    forwards or backwards (negative skip), in the letters of the text with spaces removed and final letters as
    regular letters. Returns how many were found and the hits with the smallest skips first, each with its skip,
    starting and ending verse and span. Famous example: תורה at skip 50 from Genesis 1:1. Use when the user asks
    about Torah codes or hidden words. Short terms produce many chance hits; say so when reporting."""
    return await call_api("/v1/els", {"term": term, "min_skip": min_skip, "max_skip": max_skip,
                                      "scope": scope, "limit": limit})


@mcp.tool(annotations=RO, structured_output=False)
async def list_books() -> dict:
    """Lists the 39 books of Tanach in order with Hebrew names, section (Torah/Neviim/Ketuvim), and chapter and
    verse counts. Use to check a book's name or whether a chapter exists."""
    return await call_api("/v1/books", {})


@mcp.tool(annotations=RO, structured_output=False)
async def about_index() -> dict:
    """Describes the index itself: the source text, the number of rows by kind and length, the ranking rule
    used by gematria_lookup, and the letter values of every gematria method. Use when the user asks how results
    are computed or ranked, or what a method means."""
    stats = await call_api("/v1/stats", {})
    stats["methods"] = await call_api("/v1/methods", {})
    return stats


class BearerAuth:
    """ASGI middleware: every HTTP request needs `Authorization: Bearer <API_KEY>`."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
            scheme, _, token = headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode(), API_KEY.encode()):
                body = b'{"error":"unauthorized","detail":"Send the header Authorization: Bearer <key>."}'
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"www-authenticate", b"Bearer"),
                                        (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.inner(scope, receive, send)


app = BearerAuth(mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True,
                                         json_response=True, host="0.0.0.0"))
