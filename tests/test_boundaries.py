"""Use only disposable sibling paths and synthetic secrets."""

import hashlib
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

    def test_missing_stable_key_does_not_import_plaintext_from_data_backup(self):
        self.data.mkdir()
        legacy = self.data / "credentials.key"
        key = Fernet.generate_key()
        legacy.write_bytes(key)
        store = Store(self.data)
        store.save_provider("model", {}, "synthetic", False)
        self.assertFalse(legacy.exists())
        legacy.write_bytes(key)
        empty = self.root / "empty"
        with patch.dict(os.environ, ECO_KEY_DIR=str(empty)), self.assertRaises(RuntimeError):
            Store(self.data)
        self.assertEqual(legacy.read_bytes(), key)
        self.assertFalse(empty.exists())
        self.assertEqual(Store(self.data).provider("model")[1], "synthetic")
        self.assertFalse(legacy.exists())

    @unittest.skipIf(os.name == "nt", "Symlink creation may require Windows developer mode")
    def test_key_path_cannot_escape_data_through_intermediate_link(self):
        self.data.mkdir()
        alias = self.data / "redirect"
        alias.symlink_to(self.root, target_is_directory=True)
        with patch.dict(os.environ, ECO_KEY_DIR=str(alias / "keys")):
            with self.assertRaises(ValueError):
                Store(self.data)
            with self.assertRaises(ValueError), instance_lock(self.data):
                self.fail("redirected key root accepted")
        self.assertFalse(self.keys.exists())
        self.assertEqual(list(self.data.iterdir()), [alias])

    def test_background_log_never_persists_dynamic_class_or_level_names(self):
        record = logging.LogRecord("eco", logging.ERROR, "", 0,
                                   "chat processing failed (%s)", ("SyntheticSecretError",), None)
        record.levelname = "ERROR\nBearer synthetic-token"
        output = BackgroundFormatter().format(record)
        self.assertNotIn("SyntheticSecret", output)
        self.assertNotIn("synthetic-token", output)
        self.assertEqual(len(output.splitlines()), 1)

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

    @unittest.skipIf(os.name == "nt", "Synthetic Windows path on a Unix symlink fixture")
    def test_windows_legacy_key_lookup_rejects_redirected_ancestor(self):
        self.data = self.root / "ECO"
        self.data.mkdir()
        old = hashlib.sha256(str(self.data.resolve()).encode()).hexdigest()[:16]
        other = self.root / "other"
        source = other / old / "credentials.key.dpapi"
        source.parent.mkdir(parents=True)
        source.write_bytes(b"synthetic")
        (self.data / "keys").symlink_to(other, target_is_directory=True)
        key = Fernet.generate_key()
        with (patch.dict(os.environ, ECO_KEY_DIR="", LOCALAPPDATA=str(self.root)),
              patch("eco.security.sys.platform", "win32"),
              patch("eco.security._dpapi", side_effect=[key, b"protected", key, key]) as dpapi):
            with self.assertRaises(ValueError):
                Store(self.data)
            dpapi.assert_not_called()
        self.assertEqual(source.read_bytes(), b"synthetic")
        self.assertFalse((self.root / "ECO-Keys").exists())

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
