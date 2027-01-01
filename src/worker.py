"""Cloudflare Python Worker entry point.

The page in web/ is served by Workers Assets; /api/* runs the same FastAPI app as
local development, with capsules in D1 instead of SQLite. The table and the 50
starter capsules come from migrations/ (`wrangler d1 migrations apply`).
Secrets: OPENROUTER_API_KEY, MOODIFY_ADMIN_TOKEN, MOODIFY_SALT (`wrangler secret put`).
"""
import os
import re

from workers import WorkerEntrypoint

from moodify.app import create_app
from moodify.store import Store

SETTINGS = ("OPENROUTER_API_KEY", "MOODIFY_MODEL", "MOODIFY_ADMIN_TOKEN", "MOODIFY_SALT", "MOODIFY_REQUIRE_MODERATION")


def d1_rows(db):
    async def rows(query, *args):
        # Python None reaches D1 as undefined, which it rejects, so empty fields are written as SQL null.
        values = iter(args)
        query = re.sub(r"\?", lambda _: "null" if next(values) is None else "?", query)
        result = await db.prepare(query).bind(*(value for value in args if value is not None)).all()
        return [dict(row) for row in result.results]

    return rows


_app = None


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        import asgi

        global _app
        if _app is None:
            for name in SETTINGS:
                value = getattr(self.env, name, None)
                if value:
                    os.environ[name] = str(value)
            _app = create_app(store=Store(d1_rows(self.env.DB)))
        return await asgi.fetch(_app, request, self.env)
