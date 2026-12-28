"""Public identity and compatibility with existing profiles and clients."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from eco import PRODUCT_NAME, VERSION
from eco.api import create_app
from eco.context import CORE_RULES


class BrandingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.root / "data"
        self.enterContext(patch.dict(os.environ, ECO_DATA_DIR=str(self.data), ECO_KEY_DIR=str(self.root / "keys")))

    def test_cli_identity_without_initializing_storage(self):
        for option, expected in (("--version", f"Aveia {VERSION}"), ("--help", "Aveia personal assistant")):
            with self.subTest(option=option):
                result = subprocess.run(
                    [sys.executable, "-m", "eco", option], text=True, capture_output=True, timeout=15, check=True,
                )
                self.assertIn(expected, result.stdout)
                self.assertFalse(self.data.exists())

    def test_ui_api_and_original_request_header(self):
        app = create_app()
        self.assertEqual(PRODUCT_NAME, "Aveia")
        self.assertEqual(app.title, PRODUCT_NAME)
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 40000)) as client:
            page = client.get("/").raise_for_status().text
            self.assertIn("<title>Aveia 智能管家</title>", page)
            self.assertNotIn("ECO", page)
            self.assertEqual(client.get("/api/status", headers={"X-Aveia-Request": "1"}).status_code, 403)
            status = client.get("/api/status", headers={"X-ECO-Request": "1"}).raise_for_status().json()
            self.assertEqual(status["version"], VERSION)
            self.assertEqual(Path(status["data_directory"]), self.data.resolve())

    def test_new_default_and_saved_name_after_restart(self):
        core = create_app().state.core
        self.assertEqual(core.personality().name, PRODUCT_NAME)
        self.assertIn(PRODUCT_NAME, CORE_RULES)
        for name in ("ECO", "我的助手"):
            with self.subTest(name=name):
                core.store.set_setting("personality", {"name": name})
                self.assertEqual(create_app().state.core.personality().name, name)
