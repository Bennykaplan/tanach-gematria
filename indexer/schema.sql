-- Tanach gematria index. Everything lives in its own schema.
DROP SCHEMA IF EXISTS gematria CASCADE;
CREATE SCHEMA gematria;

CREATE TABLE gematria.books (
    book_order  smallint PRIMARY KEY,      -- 1 = Genesis ... 39 = 2 Chronicles
    name        text NOT NULL UNIQUE,      -- English name, e.g. "Genesis"
    name_he     text NOT NULL,             -- Hebrew name, e.g. "בראשית"
    section     text NOT NULL,             -- Torah | Neviim | Ketuvim
    chapters    smallint NOT NULL,
    verses      int NOT NULL
);

-- One row per verse, in canonical order.
CREATE TABLE gematria.verses (
    id              int PRIMARY KEY,       -- canonical position, 1 = Genesis 1:1
    book            text NOT NULL,
    book_order      smallint NOT NULL,
    chapter         smallint NOT NULL,
    verse           smallint NOT NULL,
    text_pointed    text NOT NULL,         -- with vowels and cantillation, as in the source
    text_vocalized  text NOT NULL,         -- with vowels, no cantillation
    text_plain      text NOT NULL,         -- letters only, words separated by single spaces
    words_vocalized text[] NOT NULL,       -- one element per word; a trailing ־ marks a maqaf
    word_count      smallint NOT NULL,
    letter_count    smallint NOT NULL,
    standard        int NOT NULL,
    gadol           int NOT NULL,
    katan           int NOT NULL,
    siduri          int NOT NULL,
    UNIQUE (book_order, chapter, verse)
);

-- The index: every verse, and every 1..N-word sequence inside each verse.
CREATE TABLE gematria.entries (
    id          int PRIMARY KEY,
    kind        text NOT NULL,             -- 'word' (n=1), 'phrase' (n=2..N) or 'verse' (whole verse)
    n_words     smallint NOT NULL,
    text        text NOT NULL,             -- Hebrew letters only, words separated by single spaces
    standard    int NOT NULL,              -- the gematria (mispar hechrechi)
    gadol       int NOT NULL,
    katan       int NOT NULL,
    siduri      int NOT NULL,
    book        text NOT NULL,             -- source: book, chapter, verse
    chapter     smallint NOT NULL,
    verse       smallint NOT NULL,
    verse_id    int NOT NULL,              -- -> verses.id
    word_start  smallint NOT NULL          -- 0-based position of the first word in the verse
);
