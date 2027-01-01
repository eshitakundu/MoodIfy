"""The Worker's database path, with a stand-in D1 that is as strict about empty values as the real one."""
import asyncio
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from moodify.local_db import SCHEMA
from moodify.store import Store


class FakeD1:
    def __init__(self, con):
        self.con = con

    def prepare(self, query):
        def bind(*args):
            assert None not in args, "D1 rejects undefined"

            async def run():
                return SimpleNamespace(results=self.con.execute(query, args).fetchall())
            return SimpleNamespace(all=run)
        return SimpleNamespace(bind=bind)


def test_store_runs_on_d1(monkeypatch):
    monkeypatch.setitem(sys.modules, "workers", SimpleNamespace(WorkerEntrypoint=object))
    from worker import d1_rows
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    store = Store(d1_rows(FakeD1(con)))

    async def use():
        saved = await store.add(mood="calm", note="Is this ok?", author="Asha", url="https://youtu.be/x", submitter="me")
        assert (saved.song, saved.url, saved.note) == (None, "https://youtu.be/x", "Is this ok?")
        assert [c.id for c in await store.all("calm")] == [c.id for c in await store.wall()] == [saved.id]
        assert await store.wall(before=saved.id) == [] and await store.submissions_since("me", 1) == 1
        assert await store.set_status(saved.id, "hidden") and not await store.set_status(999, "hidden")
        assert await store.all() == [] and len(await store.by_status("hidden")) == 1
    asyncio.run(use())


def test_worker_loads_without_sqlite():
    code = ("import sys, types; sys.modules['sqlite3'] = None; "
            "sys.modules['workers'] = types.SimpleNamespace(WorkerEntrypoint=object); "
            "import worker; worker.create_app(store=object())")
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1] / "src", check=True)
