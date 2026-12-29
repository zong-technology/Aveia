"""Check unsigned packaging layout. Architecture is checked separately by lipo."""
from pathlib import Path
import sys
from zipfile import ZipFile

def verify(path):
    root = Path(__file__).resolve().parents[1] / "AveiaApp"
    prefix = "Payload/Aveia.app/"
    expected = {"Info.plist": (root / "Info.plist").read_bytes(),
                "AppIcon-512.png": (root / "AppIcon-512.png").read_bytes(),
                "PkgInfo": b"APPL????"}
    with ZipFile(path) as ipa:
        names = [i.filename for i in ipa.infolist() if not i.is_dir()]
        if sorted(names) != sorted(prefix + name for name in [*expected, "Aveia"]):
            raise ValueError("Unexpected IPA inventory")
        for name, data in expected.items():
            if ipa.read(prefix + name) != data:
                raise ValueError(name)
        if ipa.read(prefix + "Aveia")[:4] != bytes.fromhex("cffaedfe"):
            raise ValueError("Expected little-endian 64-bit Mach-O")

if __name__ == "__main__":
    verify(sys.argv[1])
