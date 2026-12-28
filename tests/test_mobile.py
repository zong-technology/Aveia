"""Public shell, device boundaries and portable packaging contracts. No Cloud required."""

import hashlib
import os
import re
import struct
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from eco import PRODUCT_NAME
from eco.api import create_app
from eco.mobile import ROOT, TYPES


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.links = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and "name" in values:
            self.meta[values["name"]] = values["content"]
        if tag == "link":
            self.links[values["rel"]] = values["href"]


class MobileTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, ECO_KEY_DIR=str(directory / "keys")))
        self.app = create_app(directory / "data")
        self.client = self.enterContext(TestClient(
            self.app, base_url="http://127.0.0.1", client=("127.0.0.1", 1234),
        ))
        self.html = self.client.get("/mobile/").raise_for_status().text
        self.head = Head()
        self.head.feed(self.html)

    def test_iphone_head_and_desktop_entry(self):
        self.assertIn('href="/mobile/"', self.client.get("/").text)
        self.assertNotIn("ECO", self.html)
        self.assertEqual(self.head.meta["apple-mobile-web-app-title"], PRODUCT_NAME)
        self.assertEqual(self.head.meta["apple-mobile-web-app-capable"], "yes")
        self.assertEqual(self.head.meta["apple-mobile-web-app-status-bar-style"], "default")
        viewport = self.head.meta["viewport"]
        self.assertIn("width=device-width", viewport)
        self.assertIn("viewport-fit=cover", viewport)
        self.assertNotRegex(viewport, "maximum-scale|user-scalable")

    def test_manifest_scoped_identity_and_real_icons(self):
        self.assertEqual(self.head.links["manifest"], "/mobile/manifest.webmanifest")
        data = self.client.get(self.head.links["manifest"]).raise_for_status().json()
        self.assertEqual(data["name"], PRODUCT_NAME)
        self.assertEqual(data["short_name"], PRODUCT_NAME)
        for key in ("id", "scope", "start_url"):
            self.assertEqual(data[key], "/mobile/")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["theme_color"], self.head.meta["theme-color"])
        self.assertRegex(data["background_color"], "^#[0-9a-f]{6}$")
        self.assertEqual({item["sizes"] for item in data["icons"]}, {"192x192", "512x512"})
        self.assertIn(self.head.links["apple-touch-icon"], {item["src"] for item in data["icons"]})
        for item in data["icons"]:
            self.assertTrue(item["src"].startswith("/mobile/"))
            self.assertEqual(item["type"], "image/png")
            image = self.client.get(item["src"]).raise_for_status().content
            self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))
            width, height = struct.unpack(">II", image[16:24])
            self.assertEqual(f"{width}x{height}", item["sizes"])

    def test_static_allowlist_types_and_packaging(self):
        for name, expected in TYPES.items():
            response = self.client.get("/mobile/" + name).raise_for_status()
            self.assertEqual(response.headers["content-type"].split(";")[0], expected)
            self.assertEqual(response.headers["x-content-type-options"], "nosniff")
            self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
            self.assertIn("microphone=()", response.headers["permissions-policy"])
            self.assertNotIn("service-worker-allowed", response.headers)
            self.assertEqual(response.content, (ROOT / (name or "index.html")).read_bytes())
        self.assertIn('"eco/web/mobile"', (ROOT.parents[2] / "packaging/windows/eco.spec").read_text("utf-8"))

    def test_preview_does_not_open_desktop_api_or_register_a_root_worker(self):
        for path in ("/mobile/secret", "/mobile/api/status", "/sw.js", "/mobile/index.html"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/api/status").status_code, 403)
        self.assertEqual(self.client.post("/mobile/").status_code, 405)
        self.assertEqual(self.client.get("/mobile/", headers={"Host": "phone.example"}).status_code, 403)
        with TestClient(self.app, base_url="http://localhost", client=("192.0.2.2", 1234)) as remote:
            self.assertEqual(remote.get("/mobile/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/health", headers={"X-ECO-Request": "1"}).status_code, 404)

    def test_service_worker_scope_and_cache_version(self):
        script = self.client.get("/mobile/mobile.js").text
        self.assertIn('register("/mobile/sw.js", {scope: "/mobile/"', script)
        worker = self.client.get("/mobile/sw.js").text
        files = re.findall(r'"(/[^"]*)"', worker)
        self.assertCountEqual(files, ["/mobile/" + name for name in TYPES if name != "sw.js"])
        self.assertIn("cache.addAll(requests)", worker)
        for fragment in ('req.method !== "GET"', 'url.origin !== self.location.origin', 'url.search',
                         'has("Authorization")', '!FILES.includes(url.pathname)', 'key.startsWith(PREFIX)'):
            self.assertIn(fragment, worker)
        # Never let an unchanged cache-first worker pin an old release.
        digest = hashlib.sha256()
        for path in sorted(files):
            digest.update(self.client.get(path).raise_for_status().content.replace(b"\r\n", b"\n"))
        self.assertIn('PREFIX + "' + digest.hexdigest()[:16] + '"', worker)

    def test_mobile_controls_and_safe_areas(self):
        css = self.client.get("/mobile/mobile.css").text
        for side in ("top", "right", "bottom", "left"):
            self.assertIn(f"env(safe-area-inset-{side})", css)
        self.assertIn("@media (max-width: 360px)", css)
        self.assertIn("touch-action: manipulation", css)
        self.assertRegex(css, r"button, input, summary \{ min-height: 4[4-9]px")
        self.assertIn("max(16px, 1rem)", css)

    def test_cloud_only_data_flow(self):
        js = self.client.get("/mobile/mobile.js").text
        for fragment in ('!window.isSecureContext', 'location.protocol !== "https:"', 'mode: "same-origin"',
                         'redirect: "error"', 'cache: "no-store"', 'credentials: "omit"', 'fetch("/api/v1/"',
                         '"devices/pair/approve"', '"visibilitychange"', '"offline"', '"online"'):
            self.assertIn(fragment, js)
        self.assertNotRegex(js, r"localStorage|sessionStorage|indexedDB|innerHTML|X-ECO-Request|WebSocket")
