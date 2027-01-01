"""Capsule storage: every query, whichever database runs it.

A capsule is either a starter (song + artist, no link) or a community capsule
(a link, with a title found from the link or typed by the person). Every capsule
has a moderation status; only "visible" ones are matched or shown on the wall.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, computed_field

from .links import search_link

STATUSES = ("visible", "held", "hidden", "crisis")

COLUMNS = ("song, artist, url, site, thumbnail, mood, note, author, source, "
           "status, moderation, submitter, created_at, color")
# Shell colours a sharer can pick for their cassette.
CASSETTE_COLORS = ("smoke", "clear", "black", "mint", "lilac", "sky", "amber", "rose")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Capsule(BaseModel):
    """What the public API returns. Moderation details and submitter stay private."""
    id: int
    song: str | None
    artist: str | None
    url: str | None
    site: str | None
    thumbnail: str | None
    mood: str
    note: str
    author: str
    source: str
    created_at: str
    color: str | None = None

    @computed_field
    @property
    def title(self) -> str:
        return self.song or self.site or "A shared song"

    @computed_field
    @property
    def listen_url(self) -> str:
        return self.url or search_link(self.song or "", self.artist or "")


class StoredCapsule(Capsule):
    status: str
    moderation: str


# Runs one SQL statement and returns its rows. SQLite locally (local_db.py), D1 on Cloudflare (worker.py).
Rows = Callable[..., Awaitable[list[dict[str, Any]]]]


class Store:
    def __init__(self, rows: Rows):
        self._rows = rows

    # ---- reads ----
    async def all(self, mood: str | None = None) -> list[Capsule]:
        """Visible capsules, used for matching and channels."""
        query, args = "select * from capsules where status = 'visible'", ()
        if mood:
            query, args = query + " and mood = ?", (mood,)
        return [Capsule(**row) for row in await self._rows(query + " order by id", *args)]

    async def wall(self, before: int | None = None, limit: int = 20) -> list[Capsule]:
        """Community messages for the public wall, newest first."""
        query, args = "select * from capsules where status = 'visible' and source = 'community'", ()
        if before:
            query, args = query + " and id < ?", (before,)
        return [Capsule(**row) for row in await self._rows(query + " order by id desc limit ?", *args, limit)]

    async def by_status(self, status: str) -> list[StoredCapsule]:
        rows = await self._rows("select * from capsules where status = ? order by id desc", status)
        return [StoredCapsule(**row) for row in rows]

    async def submissions_since(self, submitter: str, hours: float) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
        rows = await self._rows("select count(*) as n from capsules where submitter = ? and created_at >= ?",
                                submitter, cutoff)
        return rows[0]["n"]

    # ---- writes ----
    async def add(self, *, mood: str, note: str, author: str, song: str | None = None, artist: str | None = None,
                  url: str | None = None, site: str | None = None, thumbnail: str | None = None,
                  status: str = "visible", moderation: str = "", submitter: str = "",
                  color: str | None = None) -> StoredCapsule:
        rows = await self._rows(
            f"insert into capsules ({COLUMNS}) values (?, ?, ?, ?, ?, ?, ?, ?, 'community', ?, ?, ?, ?, ?) returning *",
            song, artist, url, site, thumbnail, mood, note, author, status, moderation, submitter, now(), color)
        return StoredCapsule(**rows[0])

    async def set_status(self, capsule_id: int, status: str) -> bool:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        return bool(await self._rows("update capsules set status = ? where id = ? returning id", status, capsule_id))
