"""Phase 5 tests: memory service, extraction parsing, dedupe/conflicts.

Run from backend/:  .venv/Scripts/python -m unittest discover -s tests -v
"""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.name}"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Memory, SessionPrefs
from app.memory.extract import (
    _parse_candidates,
    apply_candidates,
    auto_memory_enabled,
    extract_memories,
)
from app.memory.service import (
    contains_secret,
    format_memory_context,
    retrieve_memories,
    similarity,
)

engine = create_engine(f"sqlite:///{_tmp.name}")
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine)


def mem(session_id="s1", category="semantic", content="x", **kw):
    return Memory(session_id=session_id, category=category, content=content, **kw)


class FakeProvider:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    async def complete(self, *, model, api_key, messages):
        self.calls.append(messages)
        return self.reply


class TestService(unittest.TestCase):
    def test_similarity_and_secret(self):
        self.assertGreater(similarity("likes dark mode", "prefers dark mode"), 0.2)
        self.assertTrue(contains_secret("my api_key: sk-abc1234567890"))
        self.assertTrue(contains_secret("card 4111 1111 1111 1111"))
        self.assertFalse(contains_secret("likes tea"))

    def test_retrieve_ranking_and_isolation(self):
        with Session() as db:
            db.add_all(
                [
                    mem(content="User prefers dark mode everywhere", importance=0.9),
                    mem(content="User is allergic to shellfish", importance=0.8),
                    mem(session_id="other", content="dark mode preference"),
                    mem(content="old fact", status="superseded"),
                ]
            )
            db.commit()
            hits = retrieve_memories(db, "s1", "do I like dark mode?")
            self.assertTrue(hits)
            self.assertIn("dark mode", hits[0].content)
            self.assertTrue(all(h.category for h in hits))
            # unrelated query returns nothing
            self.assertEqual(retrieve_memories(db, "s1", "xyzzy quantum"), [])
            self.assertIn("memories", format_memory_context(hits))


class TestExtraction(unittest.TestCase):
    def test_parse_fenced_json(self):
        raw = '```json\n{"memories": [{"action":"add","content":"likes tea"}]}\n```'
        out = _parse_candidates(raw)
        self.assertEqual(len(out), 1)
        self.assertEqual(_parse_candidates("no json"), [])

    def test_extract_uses_provider_and_existing(self):
        async def go():
            provider = FakeProvider('{"memories": []}')
            await extract_memories(
                provider, "m", "k",
                [{"role": "user", "content": "hi"}],
                [mem(content="existing fact")],
            )
            prompt = provider.calls[0][0].content
            self.assertIn("existing fact", prompt)
            self.assertIn("hi", prompt)

        asyncio.run(go())


class TestApplyCandidates(unittest.TestCase):
    def setUp(self):
        self.db = Session()

    def tearDown(self):
        for t in ("memories", "session_prefs"):
            self.db.execute(__import__("sqlalchemy").text(f"DELETE FROM {t}"))
        self.db.commit()
        self.db.close()

    def test_add_and_dedupe(self):
        n = apply_candidates(
            self.db, "s1", "c1",
            [{"action": "add", "category": "profile", "content": "Prefers dark mode", "importance": 0.8, "confidence": 0.9, "source": "explicit"}],
        )
        self.assertEqual(n, 1)
        # near-duplicate updates instead of inserting
        n2 = apply_candidates(
            self.db, "s1", "c1",
            [{"action": "add", "category": "profile", "content": "Prefers dark mode always", "importance": 0.7, "confidence": 0.9, "source": "explicit"}],
        )
        self.assertEqual(n2, 1)
        rows = self.db.query(Memory).filter_by(session_id="s1").all()
        self.assertEqual(len(rows), 1)

    def test_update_by_id_and_supersede(self):
        m = mem(session_id="s1", content="Lives in Berlin")
        self.db.add(m)
        self.db.commit()
        mid = m.id

        apply_candidates(
            self.db, "s1", "c1",
            [{"action": "update", "id": mid, "content": "Lives in Lisbon", "category": "profile", "importance": 0.9, "confidence": 0.9, "source": "explicit"}],
        )
        self.db.refresh(m)
        self.assertEqual(m.content, "Lives in Lisbon")
        self.assertEqual(m.source, "explicit")

        apply_candidates(
            self.db, "s1", "c1",
            [{"action": "supersede", "id": mid, "content": "Moved to Porto", "category": "episodic", "importance": 0.8, "confidence": 0.9, "source": "explicit"}],
        )
        self.db.refresh(m)
        self.assertEqual(m.status, "superseded")
        active = self.db.query(Memory).filter_by(session_id="s1", status="active").all()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].content, "Moved to Porto")

    def test_secrets_and_bad_category_rejected_or_fixed(self):
        apply_candidates(
            self.db, "s1", "c1",
            [
                {"action": "add", "content": "my password: hunter2", "category": "profile"},
                {"action": "add", "content": "sk-abcdef1234567890xyz", "category": "profile"},
                {"action": "add", "content": "Has a dog named Rex", "category": "nonsense"},
            ],
        )
        rows = self.db.query(Memory).filter_by(session_id="s1").all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].category, "semantic")

    def test_session_isolation_on_update(self):
        m = mem(session_id="s1", content="fact")
        self.db.add(m)
        self.db.commit()
        # candidate referencing the id but for another session must not match
        apply_candidates(
            self.db, "s2", "c1",
            [{"action": "update", "id": m.id, "content": "hijacked", "category": "profile"}],
        )
        self.db.refresh(m)
        self.assertEqual(m.content, "fact")

    def test_auto_memory_pref_default_and_toggle(self):
        self.assertTrue(auto_memory_enabled(self.db, "s1"))
        self.db.add(SessionPrefs(session_id="s1", auto_memory=False))
        self.db.commit()
        self.assertFalse(auto_memory_enabled(self.db, "s1"))


if __name__ == "__main__":
    unittest.main()
