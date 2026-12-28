"""Build a Linux onedir archive with the same entry point and assets as Windows."""
import hashlib
import platform
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_DIR = ROOT / "packaging" / "windows"


def linux_notices(bundle: Path) -> None:
    """Include distro notices for shared libraries on Debian/Ubuntu builders."""
    libraries = sorted((bundle / "_internal").glob("lib*.so*"))
    if not libraries or not shutil.which("dpkg-query"):
        print("Check native runtime notices manually on this distribution.", file=sys.stderr)
        return
    packages = subprocess.run(
        ["dpkg-query", "-S", *(f"*/{lib.name}" for lib in libraries)],
        capture_output=True, text=True, check=False,
    )
    notices = bundle / "licenses" / "linux"
    notices.mkdir()
    for line in packages.stdout.splitlines():
        package = line.partition(":")[0]
        if " " in package:  # Ignore dpkg diversion records.
            continue
        source = Path("/usr/share/doc") / package / "copyright"
        if source.is_file():
            shutil.copyfile(source, notices / f"{package}.txt")
    if packages.returncode:
        print(packages.stderr, file=sys.stderr)
    for license_name in ("Apache-2.0", "GPL-2", "GPL-3", "LGPL-2.1", "LGPL-3"):
        source = Path("/usr/share/common-licenses") / license_name
        if source.is_file():
            shutil.copyfile(source, notices / f"{license_name}.txt")


def portable_member(info: tarfile.TarInfo) -> tarfile.TarInfo:
    # Do not publish the build account or inherit its group and setgid bits.
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mode = 0o755 if info.isdir() or info.mode & 0o111 else 0o644
    return info


def main() -> None:
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12):
        raise SystemExit("Build the Linux portable archive on Linux with Python 3.12.")
    metadata = runpy.run_path(str(ROOT / "eco" / "__init__.py"))
    name, version = metadata["PRODUCT_NAME"], metadata["VERSION"]
    release = ROOT / "dist" / "release"
    release.mkdir(parents=True, exist_ok=True)
    filename = f"{name}-{version}-linux-{platform.machine()}.tar.gz"
    with tempfile.TemporaryDirectory(dir=release) as temporary:
        stage = Path(temporary)
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--clean", "--workpath", stage / "build",
            "--distpath", stage, SPEC_DIR / "eco.spec",
        ], cwd=ROOT, check=True)
        bundle = stage / name
        subprocess.run([
            sys.executable, SPEC_DIR / "collect_notices.py", ROOT / "requirements.txt", bundle / "licenses",
        ], check=True)
        linux_notices(bundle)
        archive = stage / filename
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(bundle, arcname=name, filter=portable_member)
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        checksum = stage / f"{filename}.sha256"
        checksum.write_text(f"{digest}  {filename}\n", encoding="ascii")
        archive.replace(release / filename)
        checksum.replace(release / checksum.name)
    print(f"Built {release / filename}\nSHA256 {digest}")


if __name__ == "__main__":
    main()
