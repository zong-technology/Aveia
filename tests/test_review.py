"""Regression checks with synthetic records and a separate, disposable key store."""

import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

from eco.memory import Memory, MemoryEngine, candidate, terms
from eco.security import Vault
from eco.store import Store


class ReviewTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.keys = root / "keys"
        self.data = root / "data"
        self.data.mkdir()
        self.enterContext(patch.dict(os.environ, ECO_KEY_DIR=str(self.keys)))

    def test_standalone_vault_reopens_and_separates_directories(self):
        ciphertext = Vault(self.data).encrypt("synthetic")
        self.assertEqual(Vault(self.data).decrypt(ciphertext), "synthetic")
        with self.assertRaises(ValueError):
            Vault(self.data.parent / "another").decrypt(ciphertext)

    def test_failed_migration_preserves_original_database_key(self):
        key = Fernet.generate_key()
        old = self.data / "credentials.key"
        old.write_bytes(key)
        db = sqlite3.connect(self.data / "eco.sqlite3")
        try:
            with db:
                db.execute("CREATE TABLE providers (id TEXT PRIMARY KEY, config TEXT, secret BLOB)")
                db.execute("INSERT INTO providers VALUES ('model', '{}', ?)", (Fernet(key).encrypt(b"synthetic"),))
        finally:
            db.close()
        with patch.object(Store, "_write_setting", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                Store(self.data)
        self.assertEqual(old.read_bytes(), key)
        self.assertEqual(Store(self.data).provider("model")[1], "synthetic")
        self.assertFalse(old.exists())

    def test_conflicting_legacy_key_is_never_deleted(self):
        store = Store(self.data)
        store.save_provider("model", {}, "synthetic", False)
        old = self.data / "credentials.key"
        legacy = Fernet.generate_key()
        old.write_bytes(legacy)
        with self.assertRaises(RuntimeError):
            Store(self.data)
        self.assertEqual(old.read_bytes(), legacy)

    def test_invalid_legacy_key_is_preserved(self):
        old = self.data / "credentials.key"
        old.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            Store(self.data)
        self.assertEqual(old.read_bytes(), b"invalid")

    def test_migrate_and_reopen(self):
        old = self.data / "credentials.key"
        old.write_bytes(Fernet.generate_key())
        store = Store(self.data)
        store.save_provider("model", {}, "synthetic", False)
        self.assertFalse(old.exists())
        self.assertEqual(Store(self.data).provider("model")[1], "synthetic")
        with patch.dict(os.environ, ECO_KEY_DIR=str(self.keys.parent / "empty")):
            with self.assertRaises(RuntimeError):
                Store(self.data)

    def test_nested_key_directory_rejected(self):
        with patch.dict(os.environ, ECO_KEY_DIR=str(self.data / "keys")):
            with self.assertRaises(ValueError):
                Store(self.data)

    @unittest.skipIf(os.name == "nt", "Unix key format")
    def test_v6_path_slot_migration(self):
        slot = hashlib.sha256(str(self.data.resolve()).encode()).hexdigest()[:16]
        path = self.keys / slot / "credentials.key"
        path.parent.mkdir(parents=True)
        key = Fernet.generate_key()
        path.write_bytes(key)
        store = Store(self.data)
        store.save_provider("model", {}, "synthetic", False)
        encrypted = store.rows("SELECT secret FROM providers")[0]["secret"]
        self.assertEqual(Fernet(key).decrypt(encrypted), b"synthetic")
        self.assertFalse(path.exists())
        migrated = self.keys / store.setting("key_slot") / "credentials.key"
        self.assertEqual(migrated.stat().st_mode & 0o777, 0o600)
        self.assertEqual(migrated.parent.stat().st_mode & 0o777, 0o700)

    def test_sensitive_memory_never_automatically_saved_or_matched(self):
        engine = MemoryEngine(Store(self.data))
        for item in ("电话13800000000请联系", "Ｂｅａｒｅｒ abcdefghijkl", "ｔｏｋｅｎ：xyz",
                     "ＡＰＩ＿ＫＥＹ＝synthetic", "电话 138-0000-0000"):
            with self.subTest(item=item):
                text = "orchid " + item
                record, _ = engine.save(Memory(kind="episode", content=text))
                self.assertEqual(record["sensitivity"], "private")
                self.assertIsNone(candidate("记住 " + text))
        self.assertEqual(engine.related("orchid"), [])

    def test_index_backfill_and_snapshot_across_old_page_boundary(self):
        store = Store(self.data)
        with store.connect() as db:
            db.executemany(
                "INSERT INTO memories VALUES (?, 'fact', ?, 'manual', '', '', 3, 1, 'normal', 1, ?, NULL)",
                ((str(i), text, text) for i in range(1002)
                 for text in [f"{'orchid' if i in (0, 502) else 'misc'} {i:04}"]),
            )
        engine = MemoryEngine(store)
        read = store.rows

        def insert_after_read(sql, args=()):
            page = read(sql, args)
            if "OFFSET" in sql and args[-1] == 0:
                engine.save(Memory(kind="fact", content="unrelated"))
            return page

        with patch.object(store, "rows", insert_after_read), patch("eco.memory.terms", wraps=terms) as split:
            self.assertEqual([m["id"] for m in engine.related("orchid")], ["502", "0"])
            self.assertLessEqual(split.call_count, 3)
        self.assertEqual(MemoryEngine(Store(self.data)).related("orchid", 1)[0]["id"], "502")

    def test_index_tracks_replacement_privacy_toggle_edits_and_deletion(self):
        store = Store(self.data)
        engine = MemoryEngine(store)
        original, _ = engine.save(Memory(kind="fact", content="我的花是兰花"))
        replacement, _ = engine.save(Memory(kind="fact", content="我的花是茉莉", replace_conflict=True))
        self.assertEqual(original["id"], replacement["id"])
        self.assertEqual(engine.related("兰花"), [])
        self.assertEqual(engine.related("茉莉"), [replacement])
        for options in ({"active": False}, {"sensitivity": "private"}, {}):
            changed, _ = engine.save(Memory(kind="fact", content="ＯＲＣＨＩＤ", **options), original["id"])
            self.assertEqual(engine.related("茉莉"), [])
            self.assertEqual(engine.related("orchid"), [] if options else [changed])
            postings = store.rows("SELECT term FROM memory_terms WHERE memory_id=?", (original["id"],))
            self.assertEqual(postings, [] if options else [{"term": "orchid"}])
        engine.delete(original["id"])
        self.assertEqual(store.rows("SELECT * FROM memory_terms"), [])

    def test_index_matches_reference_ranking(self):
        store = Store(self.data)
        engine = MemoryEngine(store)
        for i, text in enumerate(("orchid", "ＯＲＣＨＩＤ 茉莉", "兰花茉莉", "兰花茉莉 tea",
                                  "兰花茶", "orchid tea", "tea", "tea orchid", "茉莉茶", "茉莉")):
            engine.save(Memory(kind="episode", content=text, importance=i % 3 + 1, confidence=i % 2))
        rows = store.rows(f"SELECT {engine.fields} FROM memories ORDER BY updated_at DESC, rowid DESC")
        for query in ("兰花茉莉茶", "orchid 茉莉", "orchid tea", "what can you do", " ".join(map(str, range(2000)))):
            query_terms = terms(query)
            ranked = []
            for item in rows:
                words = terms(item["content"])
                score = sum(1 if len(t) == 2 and not t.isascii() else 2 for t in words & query_terms)
                if score:
                    ranked.append((score, -len(words), item["importance"], item["confidence"], item))
            ranked.sort(key=lambda rank: rank[:-1], reverse=True)
            self.assertEqual(engine.related(query), [item[-1] for item in ranked[:5]])

    def test_index_failure_rolls_back_memory_edit(self):
        store = Store(self.data)
        engine = MemoryEngine(store)
        row, _ = engine.save(Memory(kind="episode", content="orchid"))
        with patch.object(engine, "_index", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                engine.save(Memory(kind="episode", content="lotus"), row["id"])
        self.assertEqual(engine.related("orchid"), [row])
        self.assertEqual(engine.related("lotus"), [])

    def test_stale_labels_and_false_positives_in_index_are_rechecked(self):
        store = Store(self.data)
        engine = MemoryEngine(store)
        row, _ = engine.save(Memory(kind="episode", content="orchid"))
        with store.connect() as db:
            db.execute("UPDATE memories SET content='orchid Bearer synthetic' WHERE id=?", (row["id"],))
        self.assertEqual(engine.related("orchid"), [])
