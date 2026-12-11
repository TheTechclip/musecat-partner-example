"""Initialization must not change deployed credentials or depend on env line order."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class InitTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "scripts").mkdir()
        shutil.copy2(
            Path(__file__).parents[1] / "scripts/init-env.py",
            self.root / "scripts/init-env.py",
        )

    def run_init(self):
        return subprocess.run(
            [sys.executable, str(self.root / "scripts/init-env.py")],
            capture_output=True,
            text=True,
        )

    def test_generation_preserves_secrets_and_is_idempotent(self):
        shutil.copy2(Path(__file__).parents[1] / ".env.example", self.root / ".env.example")
        with open(self.root / ".env.example", "a") as example:
            example.write("MUSECAT_CLIENT_SECRET=existing-secret\n")
        self.assertEqual(self.run_init().returncode, 0)
        first = (self.root / ".env").read_text()
        values = dict(line.split("=", 1) for line in first.splitlines() if "=" in line and not line.startswith("#"))
        self.assertRegex(values["MUSECAT_CLIENT_ID"], r"^example_[0-9a-f]{8}$")
        self.assertGreaterEqual(len(values["SESSION_SECRET"]), 32)
        self.assertTrue(values["DATA_KEY"])
        self.assertEqual(values["MUSECAT_CLIENT_SECRET"], "existing-secret")
        self.assertEqual((self.root / ".env").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.run_init().returncode, 0)
        self.assertEqual((self.root / ".env").read_text(), first)

    def test_missing_keys_are_added(self):
        (self.root / ".env").write_text("PARTNER_ORIGIN=http://localhost:8088\n")
        self.assertEqual(self.run_init().returncode, 0)
        text = (self.root / ".env").read_text()
        for key in ("MUSECAT_CLIENT_ID=example_", "MUSECAT_SCOPES=openid", "SESSION_SECRET=", "DATA_KEY="):
            self.assertIn(key, text)

    def test_retired_layout_is_not_rewritten(self):
        legacy = "PARTNER_ID=example_old\nMUSECAT_CLIENT_SECRET=old-a-secret\n"
        (self.root / ".env").write_text(legacy)
        result = self.run_init()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("retired", result.stderr)
        self.assertEqual((self.root / ".env").read_text(), legacy)
