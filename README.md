# Tanach Gematria

Gematria over the whole Hebrew Bible: a searchable index, a REST API over it, and a remote MCP server that lets Claude use it. Built for MCON 368.

- **MCP server (Streamable HTTP):** https://tanach-gematria-mcp-h9h5.onrender.com/mcp
- **REST API:** https://tanach-gematria-api-niep.onrender.com

Both need the class key on every request, as `Authorization: Bearer <key>`. Anything else gets a 401. The key is a server setting (`API_KEY`) and is not in this repo. Both run on Render's free plan, so the first request after a quiet spell can take a minute.

## Source text

The **Westminster Leningrad Codex 4.20**, from the [Open Scriptures Hebrew Bible](https://github.com/openscriptures/morphhb) project. Where the written and read forms differ, the written form (ketiv) is used.

## What's in the index

| | |
| --- | --- |
| Verses | 23,213 |
| Words | 305,507 |
| Indexed rows (every verse, and every sequence of 1 to 5 words within a verse) | 1,318,779 |

Each row keeps its Hebrew text, its gematria and its source (book, chapter, verse). Words joined by a maqaf (־) count as two words. Vowels and cantillation marks are removed before counting. The default is standard gematria: א = 1 through ת = 400, with final letters counted as their regular letters.

## Ranking rule

A lookup returns exact value matches, with identical Hebrew text grouped into one result. They are ranked by:

1. how many times that text occurs in Tanach, most first
2. fewer words first
3. earliest first occurrence, in the order of the books

The text you searched for is left out unless the API is called with `include_self=true`. The top 20 are returned by default, and more by paging.

## MCP tools

| Tool | What it does |
| --- | --- |
| `gematria_lookup` | The main one: the value of a word or name, and the top matches in Tanach. Also takes a number. |
| `calculate_gematria` | Works out a value by every method, letter by letter, without searching. Also writes numbers as Hebrew numerals. |
| `compare_gematria` | Compares 2 to 10 words or names, and says which are equal and by which method. |
| `get_verse` | One verse with its text, its value, each word's value, and other verses with the same total. |
| `get_chapter` | Every verse of a chapter with its value, plus the chapter's total. |
| `find_name_verse` | Verses that begin and end with the first and last letters of a name. |
| `search_text` | Where a Hebrew word or phrase appears, and how many times. |
| `number_profile` | What is notable about a number: numeral, prime or not, and how it appears in Tanach. |
| `find_torah_codes` | Words spelled out at equal letter skips. |
| `list_books` | The 39 books with their chapter and verse counts. |
| `about_index` | The source text, row counts, ranking rule and letter values. |

## What I added (Part 4)

- **Longer phrases:** 4- and 5-word sequences, beyond the required 1 to 3, to find matches for full names and larger numbers.
- **Four more ways to count:** gadol, katan, siduri and atbash, for people who use methods other than the standard one.
- **Filters:** by book, by section (Torah, Neviim, Ketuvim), by words, phrases or whole verses, and by length, to narrow a long list of matches.
- **Letter-by-letter breakdown and Hebrew numerals:** to see how a value was reached, or to write a year such as 5787.
- **Comparing words and names:** to check a claimed match, or compare the names in a family.
- **Verse for a name:** the pasuk many people say at the end of the Amidah. Verses that contain the name itself come first.
- **Text search:** to see where a word or phrase appears and read it in context.
- **Verse and chapter reading:** by English or Hebrew reference, for study or to check a match's source.
- **Number profiles:** background on a number for a dvar Torah or a birthday.
- **Torah codes:** for curiosity. Short words turn up many times by chance, and the tool tells Claude to say so.

## How it's built

| Folder | What's in it |
| --- | --- |
| `indexer/` | Reads the source text, computes every value and loads Postgres. |
| `api/` | The REST API (FastAPI). It is the only part that touches the database. |
| `mcp_server/` | The MCP server. Every tool calls the REST API over HTTP. |
| `tests/` | Smoke tests for the API and the MCP server. |

`render.yaml` describes the two web services. The index is loaded into Postgres by the `build-index` workflow in GitHub Actions.
