import hashlib
import os
import re
import stat
import sys
from ipaddress import ip_address
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def _key_store_dir() -> Path:
    """Key material lives outside the credential data directory."""
    override = os.environ.get("ECO_KEY_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        return base / "ECO-Keys"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "ECO" / "keys"


def _linked(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def private_file(path: Path) -> Path:
    """Reject redirects, special files and hard links before opening local state."""
    if _linked(path):
        raise ValueError("本地文件不可使用链接")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("本地文件必须是独立的普通文件")
    return path


def key_directory(directory: Path) -> Path:
    configured = _key_store_dir().expanduser()
    root = configured.resolve()
    data = directory.resolve()
    # A redirect inside a backup tree can make its resolved target look independent.
    raw_root = Path(os.path.abspath(configured))
    raw_data = Path(os.path.abspath(directory))
    if (_linked(configured) or root.is_relative_to(data) or data.is_relative_to(root)
            or raw_root.is_relative_to(raw_data) or raw_data.is_relative_to(raw_root)):
        raise ValueError("数据目录与密钥目录必须相互独立")
    return root


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows DPAPI (CurrentUser) via crypt32; only called on win32."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    func = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    # CRYPTPROTECT_UI_FORBIDDEN, current user scope. Never downgrade to plaintext.
    if not func(ctypes.byref(blob_in), None, None, None, None, 1, ctypes.byref(blob_out)):
        raise OSError("DPAPI operation failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _redirected_legacy_key(path: Path) -> bool:
    # All candidate paths are derived from already resolved roots. An ancestor
    # such as the old Windows ECO/keys directory can itself be a junction.
    return _linked(path) or _linked(path.parent) or path.parent.resolve() != path.parent


def _read_key(path):
    raw = private_file(path).read_bytes()
    return _dpapi(raw, False) if path.suffix == ".dpapi" else raw


def _store_key(path, key):
    stored = _dpapi(key, True) if path.suffix == ".dpapi" else key
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(stored)
            stream.flush()
            os.fsync(stream.fileno())
        if _read_key(path) != key:
            raise RuntimeError("密钥迁移校验失败，旧密钥已保留")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


class Vault:
    """Keep only an opaque key identifier in the portable database."""

    def __init__(self, directory: Path, *, slot=None, ciphertexts=(), migrate=True):
        directory = directory.resolve()
        root = key_directory(directory)
        name = "credentials.key.dpapi" if sys.platform == "win32" else "credentials.key"
        sources = [directory / "credentials.key"]
        standalone = slot is None
        if migrate:
            # Accept pre-release v6 path-based keys once, before assigning a stable ID.
            digest = hashlib.sha256(str(directory).encode()).hexdigest()
            old = digest[:16]
            if standalone:
                slot = digest[:32]
            sources.extend([root / old / name, directory.parent / f".eco-keys-{old}" / name])
            if sys.platform == "win32" and not os.environ.get("ECO_KEY_DIR"):
                sources.append(root.parent / "ECO" / "keys" / old / name)
        if not isinstance(slot, str) or not re.fullmatch("[a-f0-9]{32}", slot):
            raise ValueError("密钥标识无效")
        self.slot = slot
        folder = root / slot
        path = folder / name
        if _linked(folder) or folder.resolve().parent != root:
            raise ValueError("密钥子目录不可使用链接")
        private_file(path)
        key = _read_key(path) if path.exists() else None
        self._migrated = []
        for source in sources:
            if _redirected_legacy_key(source):
                raise ValueError("旧密钥路径不可使用链接")
            if not source.exists():
                continue
            # Once the database has a slot, only its independent key can establish trust.
            # A leftover matching legacy copy may still need post-commit cleanup.
            if not migrate and key is None:
                raise RuntimeError("缺少原密钥，请恢复独立密钥备份")
            previous = _read_key(source)
            if key is not None and key != previous:
                raise RuntimeError("本地密钥冲突，已保留原文件")
            key = previous
            self._migrated.append((source, previous))
        if key is None:
            if ciphertexts:
                raise RuntimeError("缺少原密钥，请恢复独立密钥备份")
            key = Fernet.generate_key()
        self.cipher = Fernet(key)
        for ciphertext in ciphertexts:
            self.decrypt(ciphertext)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            folder.chmod(0o700)
        if not path.exists():
            _store_key(path, key)
        elif _read_key(path) != key:
            raise RuntimeError("密钥在初始化期间发生变化")
        if os.name != "nt":
            path.chmod(0o600)
        if standalone:
            self.finish_migration()

    def finish_migration(self):
        # The database must durably reference the verified key before cleanup.
        for path, expected in self._migrated:
            if not _redirected_legacy_key(path) and path.exists() and _read_key(path) == expected:
                path.unlink(missing_ok=True)
        self._migrated.clear()

    def encrypt(self, secret: str) -> bytes:
        return self.cipher.encrypt(secret.encode())

    def decrypt(self, ciphertext: bytes | None) -> str:
        try:
            return self.cipher.decrypt(ciphertext).decode() if ciphertext else ""
        except InvalidToken:
            raise ValueError("密钥无法解密，请重新保存模型密钥") from None


def browser_allowed(host: str, origin: str | None, marker: str | None) -> bool:
    hostname = host.partition(":")[0]
    return (
        hostname in {"localhost", "127.0.0.1"}
        and marker == "1"
        and (origin is None or origin == f"http://{host}")
    )


def is_loopback(client: tuple[str, int] | None) -> bool:
    if not client:
        return False
    try:
        return ip_address(client[0]).is_loopback
    except ValueError:
        return False
