import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from services.categories import NAMES

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "database" / "crocodile.db"
WORDS = ROOT / "words.json"


@contextmanager
def connection(*, write=False):
    with closing(sqlite3.connect(DB, timeout=5)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db


def init_db():
    words = json.loads(WORDS.read_text(encoding="utf-8"))
    if not isinstance(words, list) or not words:
        raise ValueError("words.json должен содержать непустой список")
    for number, item in enumerate(words, 1):
        if not (isinstance(item, dict)
                and isinstance(item.get("word"), str)
                and 0 < len(item["word"].strip()) <= 190
                and type(item.get("category_id")) is int
                and item["category_id"] in NAMES
                and item.get("difficulty") in ("easy", "medium", "hard")):
            raise ValueError(f"Ошибка в words.json, запись {number}")

    DB.parent.mkdir(parents=True, exist_ok=True)
    with connection(write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL)""")
        db.executemany("INSERT OR IGNORE INTO categories(id, name) VALUES (?, ?)", NAMES.items())
        db.execute("""CREATE TABLE IF NOT EXISTS words (
            id INTEGER PRIMARY KEY, word TEXT NOT NULL,
            category_id INTEGER NOT NULL REFERENCES categories(id),
            difficulty TEXT NOT NULL)""")
        db.execute("""DELETE FROM words WHERE id NOT IN (
            SELECT MIN(id) FROM words GROUP BY word, category_id, difficulty)""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS unique_word
                      ON words(word, category_id, difficulty)""")
        db.executemany("""INSERT OR IGNORE INTO words(word, category_id, difficulty)
                          VALUES (?, ?, ?)""",
                       [(w["word"].strip(), w["category_id"], w["difficulty"]) for w in words])
        db.execute("""CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, word TEXT NOT NULL,
            telegram_id INTEGER, status TEXT NOT NULL DEFAULT 'waiting'
            CHECK(status IN ('waiting','playing','ended','cancelled')))""")
        # Старая версия использовала только последнюю запись каждого чата.
        db.execute("""UPDATE games SET status='cancelled'
                      WHERE status IN ('waiting','playing')
                      AND id NOT IN (SELECT MAX(id) FROM games GROUP BY chat_id)""")
        db.execute("""UPDATE games SET telegram_id=NULL WHERE status='waiting'""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS active_game
                      ON games(chat_id) WHERE status IN ('waiting','playing')""")
