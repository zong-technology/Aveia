"""Unpack and start a locally built, trusted Linux archive without host Python."""
import hashlib
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

from eco import PRODUCT_NAME, VERSION


@contextmanager
def serve(executable, directory, env):
    output = directory / "server.log"
    with output.open("wb") as log:
        process = subprocess.Popen(
            [executable, "--no-browser"], cwd=directory, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and process.poll() is None:
                match = re.search(r"^Aveia: (http://127\.0\.0\.1:\d+/)", output.read_text(), re.MULTILINE)
                if match:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError(output.read_text() or "No listener reported")
            print("Started", match[1])
            with httpx.Client(base_url=match[1], trust_env=False) as client:
                yield client
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def smoke(archive: Path):
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    assert Path(f"{archive}.sha256").read_text().strip() == f"{digest}  {archive.name}"
    print(f"SHA256 OK {digest}  {archive.name}")
    with tempfile.TemporaryDirectory(prefix="Aveia smoke ") as directory:
        root = Path(directory)
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(root, filter="data")
        bundle = root / PRODUCT_NAME
        executable = bundle / PRODUCT_NAME
        assert (bundle / "licenses" / "components.txt").is_file()
        assert not any(p.name.startswith(".env") or p.suffix in {".sqlite3", ".key", ".log"} for p in bundle.rglob("*"))
        data = root / "data"
        env = {
            "HOME": directory, "PATH": "", "PYTHONTZPATH": "", "ECO_PORT": "0",
            "ECO_DATA_DIR": str(data), "ECO_KEY_DIR": str(root / "keys"),
        }
        for option, expected in (("--help", "usage: Aveia"), ("--version", f"Aveia {VERSION}")):
            output = subprocess.check_output([executable, option], cwd=root, env=env, text=True, timeout=20)
            print(output.strip())
            assert expected in output and not data.exists()
        headers = {"X-ECO-Request": "1"}
        with serve(executable, root, env) as client:
            assert "<title>Aveia 智能管家</title>" in client.get("/").raise_for_status().text
            assert "Aveia 待办提醒" in client.get("/assets/app.js").raise_for_status().text
            manifest = client.get("/mobile/manifest.webmanifest").raise_for_status().json()
            assert manifest["name"] == PRODUCT_NAME and manifest["start_url"] == "/mobile/"
            for path in ("/mobile/", "/mobile/mobile.css", "/mobile/mobile.js", "/mobile/sw.js",
                         *(icon["src"] for icon in manifest["icons"])):
                assert client.get(path).raise_for_status().content
            print("Mobile PWA preview, manifest, worker and icons OK")
            assert client.get("/api/status").status_code == 403
            status = client.get("/api/status", headers=headers).raise_for_status().json()
            assert status["status"] == "ready" and status["version"] == VERSION
            assert Path(status["data_directory"]) == data.resolve()
            print("UI assets, local request boundary, version and isolated data directory OK")
            task = client.post("/api/tasks", headers=headers, json={
                "title": "便携版验收", "remind_at": "2035-05-01T09:00:00Z",
                "reminder_repeat": "daily", "reminder_timezone": "America/New_York",
            }).raise_for_status().json()
            assert task["next_reminder_at"]
        with serve(executable, root, env) as client:
            tasks = client.get("/api/tasks", headers=headers).raise_for_status().json()["items"]
            assert [item["id"] for item in tasks] == [task["id"]]
        print("Portable smoke passed (bundled tzdata, SQLite persistence across restart, no provider).")


if __name__ == "__main__":
    smoke(Path(sys.argv[1]))
