"""Exercise the local-only composer without any provider, over a real loopback listener."""

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from eco.api import create_app
from tests.browser_smoke import serve


def exercise(browser, origin, store, artifacts):
    errors, requests = [], []
    page = browser.new_page(viewport={"width": 1100, "height": 800})
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: requests.append(request.url))
    page.goto(origin)
    page.locator("#chat-input").fill("保留普通聊天草稿")
    page.locator("#open-checks").click()
    page.locator("#check-settings").click()
    toggle = page.locator("#toggle-checks")
    expect(toggle).to_have_text("开启本机核验")
    toggle.click()
    expect(toggle).to_have_text("关闭并撤销核验计划")
    page.locator("#navigation [data-view=chat]").click()
    page.locator("#open-checks").click()
    text = page.locator("#check-input")
    submit = page.locator("#check-submit")
    status = page.locator("#check-feedback")
    text.fill("检查「周报.txt」包含「已完成」，再删除原件")
    submit.click()
    expect(status).to_contain_text("示例")
    expect(page.locator("#check-steps input")).to_have_count(0)
    command = "请检查「周报.txt」是否包含「已完成」，再核对「副本.txt」与上一份一致。"
    text.fill(command)
    submit.click()
    grants = page.locator("#check-steps input")
    expect(grants).to_have_count(2)
    expect(text).to_have_attribute("readonly", "")
    grants.first.check()
    expect(submit).to_be_disabled()
    page.screenshot(path=artifacts / "checks-preview.png")
    files = store.directory / "plan-files"
    content = "已完成\n这一行不交付给浏览器。".encode()
    for name in ("周报.txt", "副本.txt"):
        (files / name).write_bytes(content)
    grants.last.check()
    submit.click()
    expect(status).to_have_text("全部核验通过")
    expect(page.locator("#check-steps code")).to_have_text(["SHA-256 " + hashlib.sha256(content).hexdigest()] * 2)
    assert "这一行" not in page.locator("#check-dialog").inner_text()
    page.locator("#check-close").click()
    expect(page.locator("#chat-input")).to_have_value("保留普通聊天草稿")
    print("Desktop: disabled -> enable -> reject unsafe suffix -> preview before files exist -> two grants -> SHA-256 OK")

    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#theme").click()
    page.locator("#open-checks").click()
    text.fill(command)
    submit.click()
    expect(grants).to_have_count(2)
    page.keyboard.press("Escape")
    expect(page.locator("#notice")).to_contain_text("已拒绝计划")
    page.locator("#open-checks").click()
    text.fill(command)
    submit.click()
    grants.first.check()
    grants.last.check()
    submit.click()
    expect(status).to_have_text("全部核验通过")
    assert page.locator("#check-dialog").evaluate("node => node.scrollWidth <= node.clientWidth")
    page.screenshot(path=artifacts / "checks-delivery-390.png")
    page.locator("#check-close").click()
    print("390px: Escape rejects the proposal, new preview and proof fit a narrow light-theme dialog")

    page.locator("#open-checks").click()
    text.fill(command)
    submit.click()
    expect(grants).to_have_count(2)
    other = browser.new_page()
    other.goto(origin)
    other.locator("#navigation [data-view=system]").click()
    other.locator("#toggle-checks").click()
    expect(other.locator("#toggle-checks")).to_have_text("开启本机核验")
    grants.first.check()
    grants.last.check()
    submit.click()
    expect(status).to_contain_text("已处理、过期或撤销")
    expect(page.locator("#check-steps input")).to_have_count(0)
    assert not errors, errors
    assert all(url.startswith(origin + "/") and not url.endswith("/chat") for url in requests)
    for table in ("providers", "messages", "usage", "memories", "tasks"):
        assert not store.rows(f"SELECT * FROM {table}")
    events = [row["event"] for row in store.rows("SELECT event FROM audit ORDER BY id")]
    assert events.count("tool.plan.delivered") == 2
    assert events.count("tool.plan.rejected") == events.count("tool.plan.revoked") == 1
    print("Second tab revoked pending plan, stale confirmation blocked. No provider, messages, memory, tasks or usage.")
    print("SQLite events:", events)
    other.close()
    page.close()


def main():
    artifacts = Path(os.environ.get("ECO_SCREENSHOTS", "artifacts"))
    artifacts.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        app = create_app(directory)
        with serve(app) as origin, sync_playwright() as playwright:
            chrome = os.environ.get("ECO_CHROMIUM") or shutil.which("chromium")
            browser = playwright.chromium.launch(executable_path=chrome)
            print("Chromium", browser.version)
            exercise(browser, origin, app.state.core.store, artifacts)
            browser.close()


if __name__ == "__main__":
    main()
