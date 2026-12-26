"""Use only disposable sibling paths and synthetic secrets."""

import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

from eco.__main__ import BackgroundFormatter, instance_lock
from eco.security import Vault
from eco.store import Store


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.keys = self.root / "keys"
        self.data = self.root / "data"
        self.enterContext(patch.dict(os.environ, ECO_KEY_DIR=str(self.keys)))

    def test_backup_roots_are_disjoint_before_any_write(self):
        for path in (self.keys, self.keys / "data", self.root, self.keys / ".." / "keys" / "data"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    Store(path)
                with self.assertRaises(ValueError), instance_lock(path):
                    self.fail("overlapping roots accepted")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_slot_traversal_is_rejected_on_restore(self):
        store = Store(self.data)
        original = store.setting("key_slot")
        for slot in ("../outside", "/outside", "a" * 31 + "/", "b" * 32 + "\n", None):
            with self.subTest(slot=slot):
                store.set_setting("key_slot", slot)
                with self.assertRaises(ValueError):
                    Store(self.data)
        self.assertEqual(list(self.keys.iterdir()), [self.keys / original])

    @unittest.skipIf(os.name == "nt", "Symlink creation may require Windows developer mode")
    def test_redirects_and_hardlinks_are_refused_before_writing(self):
        store = Store(self.data)
        key = self.keys / store.setting("key_slot") / "credentials.key"
        outside = self.root / "outside"
        outside.hardlink_to(key)
        with self.assertRaises(ValueError):
            Store(self.data)
        outside.unlink()
        key.rename(outside)
        key.symlink_to(outside)
        with self.assertRaises(ValueError):
            Store(self.data)
        other = self.root / "other"
        other.mkdir()
        database = other / "eco.sqlite3"
        database.symlink_to(self.root / "new-db")
        with self.assertRaises(ValueError):
            Store(other)
        self.assertFalse((self.root / "new-db").exists())
        linked = self.root / "linked"
        linked.symlink_to(self.keys, target_is_directory=True)
        with patch.dict(os.environ, ECO_KEY_DIR=str(linked)), self.assertRaises(ValueError):
            Vault(other)

    def test_dpapi_protect_and_readback_failure_preserve_legacy_file(self):
        self.data.mkdir()
        old = self.data / "credentials.key"
        legacy = Fernet.generate_key()
        old.write_bytes(legacy)
        with patch("eco.security.sys.platform", "win32"):
            for effects in ([OSError()], [b"protected", OSError()], [b"protected", b"wrong"]):
                with self.subTest(effects=effects), patch("eco.security._dpapi", side_effect=effects):
                    with self.assertRaises((OSError, RuntimeError)):
                        Store(self.data)
                    self.assertEqual(old.read_bytes(), legacy)
                    self.assertEqual(list(self.keys.rglob("credentials.key*")), [])
            with patch("eco.security._dpapi", side_effect=[b"protected", legacy]):
                store = Store(self.data)
                store.save_provider("test", {}, "synthetic", False)
            self.assertFalse(old.exists())
            path = self.keys / store.setting("key_slot") / "credentials.key.dpapi"
            with patch("eco.security._dpapi", side_effect=OSError()), self.assertRaises(OSError):
                Store(self.data)
            self.assertEqual(path.read_bytes(), b"protected")
            self.assertFalse(path.with_suffix("").exists())
            with patch("eco.security._dpapi", return_value=legacy):
                self.assertEqual(Store(self.data).provider("test")[1], "synthetic")

    def test_background_logs_drop_arbitrary_messages_and_tracebacks(self):
        formatter = BackgroundFormatter()
        with self.assertLogs("eco.synthetic", level="WARNING") as records:
            try:
                raise RuntimeError("Bearer synthetic-secret")
            except RuntimeError:
                logging.getLogger("eco.synthetic").exception("API_KEY=%s\n用户正文", "synthetic")
                logging.getLogger("eco.synthetic").exception("Shutting down")
        output = "\n".join(formatter.format(record) for record in records.records)
        self.assertIn("诊断详情已隐藏", output)
        self.assertIn("Shutting down", output)
        for value in ("synthetic", "用户正文", "API_KEY", "Traceback"):
            self.assertNotIn(value, output)
