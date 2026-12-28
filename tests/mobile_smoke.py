"""Optional Linux integration with a local Aveia Cloud checkout and disposable NSS trust."""

import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend.auth import create_user
from backend.common import Config
from backend.main import create_app as create_gateway
from eco.api import create_app
from eco.mobile import TYPES, router
from tests.browser_smoke import serve


def certificate(root):
    key, cert = root / "tls.key", root / "tls.crt"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
        "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
        "-keyout", key, "-out", cert,
    ], check=True, stderr=subprocess.DEVNULL)
    db = root / ".pki/nssdb"
    db.mkdir(parents=True)
    subprocess.run(["certutil", "-N", "--empty-password", "-d", f"sql:{db}"], check=True)
    subprocess.run(["certutil", "-A", "-n", "test", "-t", "C,,", "-d", f"sql:{db}", "-i", cert], check=True)
    return key, cert


@contextmanager
def gateway(root, key, cert):
    config = Config(data_dir=root / "gateway", storage_mode="remote", database_url=None, queue_enabled=False)
    app = create_gateway(config)
    app.include_router(router)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(
            app, log_level="error", proxy_headers=False, access_log=False, ws="websockets-sansio",
            ssl_keyfile=str(key), ssl_certfile=str(cert),
        ))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started
            password = secrets.token_urlsafe(20)
            create_user(config, "mobile-test", password, "member")
            yield address, password
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def check_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("button:visible, input:visible, summary:visible").evaluate_all(
        "nodes => nodes.every(n => n.offsetHeight >= 44 && n.offsetWidth >= 44)"
    )


def exercise(browser, address, password, root, cert, shots):
    origin = f"https://{address}"
    context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = context.new_page()
    errors, writes = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda r: writes.append(r.method + " " + r.url) if r.method != "GET" else None)
    page.goto(origin + "/api/v1/health")
    page.evaluate("Promise.all([caches.open('eco-mobile-shell-old'), caches.open('eco-shell-other')])")
    page.goto(origin + "/mobile/")
    expect(page.locator("#login")).to_be_visible()
    expect(page.locator("#shell")).to_contain_text("离线仅保留")
    page.wait_for_function("navigator.serviceWorker.controller?.scriptURL.endsWith('/mobile/sw.js')")
    keys = page.evaluate("caches.keys()")
    assert "eco-mobile-shell-old" not in keys and "eco-shell-other" in keys
    page.evaluate("caches.delete('eco-shell-other')")
    check_layout(page)
    page.screenshot(path=shots / "login-390.png")
    print("PASS TLS login screen, worker controlling /mobile/ at 390px", flush=True)

    def login():
        page.fill("#username", "mobile-test")
        page.fill("#password", password)
        page.tap("#login button")
        expect(page.locator("#controls")).to_be_visible()

    login()
    expect(page.locator("#summary")).to_have_text("家庭节点未连接")
    page.fill("#code", "ABCDEF12")
    page.tap("#pair button")
    expect(page.locator("#review")).to_be_visible()
    check_layout(page)
    page.screenshot(path=shots / "confirm-example-390.png")
    page.tap("#cancel")
    assert len(writes) == 1
    page.tap("#pair button")
    context.set_offline(True)
    expect(page.locator("#review")).to_be_hidden()
    expect(page.locator("#controls")).to_be_hidden()
    expect(page.locator("#code")).to_have_value("")
    context.set_offline(False)
    expect(page.locator("#controls")).to_be_visible()
    assert len(writes) == 1
    print("PASS cancel and offline while reviewing, reconnect reads only", flush=True)

    env = dict(os.environ, HOME_NODE_URL=f"wss://{address}/ws/v1/home-node", HOME_NODE_NAME="书房 · 家庭节点",
               HOME_NODE_TOKEN_FILE=str(root / "private/token"), HOME_NODE_CA_FILE=str(cert),
               ECO_DATA_DIR=str(root / "node"), DATABASE_URL="", NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
    command = [sys.executable, "-m", "home_node"]
    record = subprocess.check_output([*command, "--pair"], env=env, timeout=10)
    code = re.search(rb"[0-9A-F]{8}", record).group().decode()
    page.fill("#code", code.lower())
    page.tap("#pair button")
    page.tap("#confirm")
    expect(page.locator("#devices")).to_contain_text("已配对")
    expect(page.locator("#summary")).to_have_text("家庭节点未连接")
    page.fill("#code", code)
    page.tap("#pair button")
    page.tap("#confirm")
    expect(page.locator("#notice")).to_contain_text("已使用")
    page.tap("#logout")
    expect(page.locator("#login")).to_be_visible()
    expect(page.locator("#devices li")).to_have_count(0)
    login()
    print("PASS CLI --pair, approval, replay rejected, real sign-out and sign-in", flush=True)

    node = subprocess.Popen([*command, "--once"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=origin + "/api/v1/", verify=ssl.create_default_context(cafile=cert),
                          trust_env=False) as client:
            auth = client.post("auth", json={"username": "mobile-test", "password": password}).raise_for_status()
            client.headers["Authorization"] = "Bearer " + auth.json()["access_token"]
            deadline = time.monotonic() + 8
            while not client.get("home-node/status").raise_for_status().json()["online"]:
                assert node.poll() is None and time.monotonic() < deadline
                time.sleep(0.1)
            assert client.get("eco/tasks").raise_for_status().json()["items"] == []
            page.tap("#refresh")
            expect(page.locator("#summary")).to_have_text("家庭节点在线")
            expect(page.locator("#devices")).to_contain_text("书房")
            check_layout(page)
            page.screenshot(path=shots / "connected-390.png")
            page.set_viewport_size({"width": 320, "height": 568})
            check_layout(page)
            page.set_viewport_size({"width": 844, "height": 390})
            check_layout(page)
            page.set_viewport_size({"width": 390, "height": 844})
            page.tap("#devices button")
            page.tap("#confirm")
            expect(page.locator("#devices")).to_contain_text("已吊销")
            expect(page.locator("#summary")).to_have_text("家庭节点未连接")
            node.wait(timeout=15)
            assert not client.get("home-node/status").raise_for_status().json()["online"]
            assert client.get("eco/tasks").status_code == 503
            assert client.post("auth/logout").raise_for_status().json()["revoked"]
            print("PASS WSS node, independent empty task list, 320/390/844, revoke -> disconnected (503)", flush=True)
    finally:
        if node.poll() is None:
            node.terminate()
            node.wait(timeout=8)

    # Simulate a lost response *after* the real gateway accepts an approval.
    def drop_receipt(route):
        assert route.fetch().status == 200
        route.abort()

    page.route("**/api/v1/devices/pair/approve", drop_receipt, times=1)
    with httpx.Client(base_url=origin, verify=ssl.create_default_context(cafile=cert), trust_env=False) as client:
        registration = client.post("/api/v1/devices/pair", json={"name": "测试终端", "kind": "device"})
        second_code = registration.raise_for_status().json()["code"]
    before = len(writes)
    page.fill("#code", second_code)
    page.tap("#pair button")
    page.tap("#confirm")
    expect(page.locator("#notice")).to_contain_text("不会自动重发")
    expect(page.locator("#devices")).to_contain_text("测试终端", timeout=8000)
    assert len(writes) == before + 1
    print("PASS injected receipt loss after approval: automatic read-back, one POST", flush=True)
    page.route("**/api/v1/devices", lambda route: route.fulfill(status=401, json={"code": "UNAUTHORIZED"}), times=1)
    page.tap("#refresh")
    expect(page.locator("#notice")).to_contain_text("会话已失效")
    expect(page.locator("#session")).to_be_hidden()
    expect(page.locator("#devices li")).to_have_count(0)
    page.tap("#retry")
    login()
    print("PASS injected 401 clears session and device list, then re-authentication", flush=True)
    context.set_offline(True)
    page.reload()
    expect(page.locator("#reason")).to_have_text("当前离线")
    expect(page.locator("#session")).to_be_hidden()
    check_layout(page)
    page.screenshot(path=shots / "offline-390.png")
    paths = page.evaluate("""async () => {
      const keys = await caches.keys();
      if (keys.length !== 1 || !keys[0].startsWith("eco-mobile-shell-")) throw Error("unexpected cache");
      return (await (await caches.open(keys[0])).keys()).map(r => new URL(r.url).pathname).sort();
    }""")
    assert paths == sorted("/mobile/" + name for name in TYPES if name != "sw.js")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    for path, options in (("/api/v1/devices", {}), ("/mobile/?q=1", {}),
                          ("/mobile/mobile.js", {"headers": {"Authorization": "Bearer synthetic"}}),
                          ("/mobile/", {"method": "POST"})):
        assert page.evaluate("([url,opts]) => fetch(url,opts).then(()=>false,()=>true)", [path, options])
    context.set_offline(False)
    expect(page.locator("#login")).to_be_visible()
    assert not errors, errors
    print("PASS offline reload, no session, no query/auth/POST/API fallback, online -> login. Cache:", paths)
    context.close()


def main():
    shots = Path(os.environ.get("ECO_SCREENSHOTS", "artifacts"))
    shots.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        key, cert = certificate(root)
        run_browser(root, key, cert, shots)


def run_browser(root, key, cert, shots):
    # The network fault test uses Playwright's own HTTPS client in addition to Chromium.
    with patch.dict(os.environ, NODE_EXTRA_CA_CERTS=str(cert)), sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("ECO_CHROMIUM") or shutil.which("chromium"),
            env=dict(os.environ, HOME=str(root), XDG_CONFIG_HOME=str(root / "config"), XDG_DATA_HOME=str(root / "data")),
        )
        print("Chromium", browser.version, "Linux touch viewport, no iOS device", flush=True)
        with serve(create_app(root / "desktop")) as preview:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.goto(preview + "/mobile/")
            expect(page.locator("#login")).to_be_hidden()
            expect(page.locator("#reason")).to_contain_text("安全")
            assert not page.evaluate("navigator.serviceWorker.getRegistrations().then(xs => xs.length)")
            check_layout(page)
            page.screenshot(path=shots / "preview-390.png")
            page.close()
            print("PASS HTTP preview blocks sign-in and worker", flush=True)
        with gateway(root, key, cert) as (address, password):
            try:
                exercise(browser, address, password, root, cert, shots)
            finally:
                browser.close()


if __name__ == "__main__":
    main()
