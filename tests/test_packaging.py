"""Packaging contracts that can be checked without installing Windows software."""
import configparser
import unittest
from pathlib import Path

from eco import PRODUCT_NAME, VERSION

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = ROOT / "packaging" / "windows"


class PackagingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.iss = (WINDOWS / "eco.iss").read_text(encoding="utf-8")
        cls.build = (WINDOWS / "build.ps1").read_text(encoding="utf-8")
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(cls.iss.split("[Languages]")[0])
        cls.setup = parser["Setup"]

    def test_installer_name_matches_bundle_shortcut_and_output(self):
        self.assertEqual(self.setup["AppName"], PRODUCT_NAME)
        self.assertEqual(self.setup["VersionInfoProductName"], PRODUCT_NAME)
        self.assertEqual(self.setup["OutputBaseFilename"], f"{PRODUCT_NAME}-Setup")
        self.assertIn(f"$installer = '{PRODUCT_NAME}-Setup.exe'", self.build)
        self.assertIn(f"$bundle = Join-Path $dist '{PRODUCT_NAME}'", self.build)
        self.assertIn(f'name="{PRODUCT_NAME}"', (WINDOWS / "eco.spec").read_text(encoding="utf-8"))
        self.assertIn(r'Name: "{autoprograms}\Aveia"; Filename: "{app}\Aveia.exe"', self.iss)
        self.assertIn('Description: "{cm:LaunchProgram,Aveia}"', self.iss)

    def test_windows_wheel_lock_covers_runtime_and_build_pins(self):
        locked = set()
        for line in (WINDOWS / "requirements.lock").read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            self.assertRegex(line, r"^[a-z0-9-]+==[0-9.]+ --hash=sha256:[0-9a-f]{64}$")
            locked.add(line.split()[0])
        for filename in ("requirements.txt", "requirements-build.txt"):
            for pin in (ROOT / filename).read_text(encoding="utf-8").splitlines():
                if pin and not pin.startswith("#"):
                    self.assertIn(pin, locked)

    def test_windows_version_and_checksum(self):
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+(?:-[a-z][a-z0-9-]*(?:\.\d+)?)?$")
        self.assertIn("from eco import VERSION", self.build)
        self.assertIn("/DEcoVersion=$version", self.build)
        for field in ("AppVersion", "VersionInfoTextVersion", "VersionInfoProductTextVersion"):
            self.assertEqual(self.setup[field], "{#EcoVersion}")
        self.assertIn("Get-FileHash -Algorithm SHA256", self.build)
        self.assertIn('"$hash  $installer"', self.build)
        self.assertIn("SHA256SUMS.txt", self.build)

    def test_per_user_upgrade_identity_and_storage(self):
        self.assertEqual(self.setup["AppId"], "{{59A5BA7B-F670-43B9-85A0-76D59D68C3DF}")
        self.assertEqual(self.setup["PrivilegesRequired"], "lowest")
        self.assertEqual(self.setup["UsePreviousAppDir"], "yes")
        self.assertEqual(self.setup["DefaultDirName"], r"{localappdata}\Programs\Aveia")
        self.assertNotIn("[UninstallDelete]", self.iss)
        self.assertNotIn(r"{localappdata}\ECO", self.iss)
        self.assertIn("Check: LegacyShortcut", self.iss)
        self.assertIn("Check: LegacyLauncher", self.iss)
