"""The local SQLite database. Seeds the starter capsules, adding new ones as the set grows.

On Cloudflare the same queries run on D1, which gets its table and starters from migrations/.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .store import Rows, now

SEED_FILE = Path(__file__).resolve().parents[2] / "seeds" / "starter_capsules.json"
STARTER_AUTHOR = "MoodIfy starter set"

SCHEMA = """
create table if not exists capsules (
    id integer primary key autoincrement,
    song text,
    artist text,
    url text,
    site text,
    thumbnail text,
    mood text not null,
    note text not null,
    author text not null,
    source text not null check (source in ('starter', 'community')),
    status text not null default 'visible' check (status in ('visible', 'held', 'hidden', 'crisis')),
    moderation text not null default '',
    submitter text not null default '',
    color text,
    created_at text not null
)
"""


def connect(path: str | Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


def migrate(con: sqlite3.Connection) -> None:
    """Upgrade a v1 table (song/artist required, no status) by copying it into v2."""
    columns = {row["name"] for row in con.execute("pragma table_info(capsules)")}
    if "status" in columns and "color" not in columns:
        con.execute("alter table capsules add column color text")
    if not columns or "status" in columns:
        return
    con.execute("alter table capsules rename to capsules_v1")
    con.execute(SCHEMA)
    con.execute("insert into capsules (id, song, artist, mood, note, author, source, created_at) "
                "select id, song, artist, mood, note, author, source, created_at from capsules_v1")
    con.execute("drop table capsules_v1")


def seed(con: sqlite3.Connection) -> None:
    """Add any starter capsules this database doesn't have yet, so new seeds reach old databases."""
    starters = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    have = {(row["song"], row["artist"]) for row in
            con.execute("select song, artist from capsules where source = 'starter'")}
    con.executemany(
        "insert into capsules (song, artist, mood, note, author, source, created_at) "
        "values (?, ?, ?, ?, ?, 'starter', ?)",
        [(c["song"], c["artist"], c["mood"], c["note"], STARTER_AUTHOR, now())
         for c in starters if (c["song"], c["artist"]) not in have],
    )


def open_db(path: str | Path) -> Rows:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as con:
        migrate(con)
        con.execute(SCHEMA)
        seed(con)

    async def rows(query: str, *args: Any) -> list[dict[str, Any]]:
        with connect(path) as con:
            return [dict(row) for row in con.execute(query, args)]

    return rows
