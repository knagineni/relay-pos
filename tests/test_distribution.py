"""Keep user data out of the portable source package."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from shutil import copyfile
from zipfile import ZipFile

from relay.local_data import database_path
from scripts.package import ROOT, build, sources


class Distribution(unittest.TestCase):
    def test_local_databases(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            filename = "relay.sqlite3"
            legacy = Path(filename)
            legacy.touch()
            self.assertEqual(database_path(filename), legacy)
            current = Path(".relay/data") / filename
            current.parent.mkdir(parents=True, exist_ok=True)
            current.touch()
            self.assertEqual(database_path(filename), current)
            self.assertEqual(database_path("other.db").parent, current.parent)

    def test_archive_is_reproducible_and_excludes_local_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for relative in sources(ROOT):
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / relative, target)
            for local in (
                ".relay/demo/staff.json",
                ".env",
                "relay.sqlite3",
                "relay/local.db",
                "ui/relay.js",
                "ui/node_modules/example/index.ts",
                "relay/__pycache__/x.pyc",
                "test-results/results.json",
                ".venv/example.py",
            ):
                path = root / local
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("private fixture")
            archive = build(root)
            with ZipFile(archive) as package:
                for name in package.namelist():
                    self.assertTrue(name.startswith("relay-pos/"))
                    self.assertNotEqual(package.read(name), b"private fixture")
                for name in (
                    "requirements/core.txt",
                    "ui/tsconfig.json",
                    "tests/playwright.config.ts",
                    "relay/knowledge/policies.json",
                    "deploy/Caddyfile",
                ):
                    self.assertIn("relay-pos/" + name, package.namelist())
                for script in ("mac.command", "enterprise.command", "open-codex.command"):
                    mode = package.getinfo("relay-pos/" + script).external_attr >> 16
                    self.assertTrue(mode & 0o111)
            first = archive.read_bytes()
            self.assertEqual(build(root).read_bytes(), first)
