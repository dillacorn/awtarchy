#!/usr/bin/env python3
"""Offline contracts for the development CI scope selector."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import subprocess

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("scope", ROOT / ".forgejo/ci/select-validation.py")
scope = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope)


class ScopeTests(unittest.TestCase):
    def test_source(self):
        self.assertEqual(scope.classify(["local/share/awtarchy/awtarchy-source.py",
                                         "tests/test-private-update-source.py", "README.md"]), "source")
        self.assertEqual(scope.classify([".forgejo/workflows/validate-private-source.yml"]), "source")

    def test_compositors(self):
        self.assertEqual(scope.classify(["compositors/sway/setup.sh", "tests/test-sway-sync.py"]), "sway")
        self.assertEqual(scope.classify(["compositors/umbriel/session.sh"]), "umbriel")

    def test_full_fallback(self):
        self.assertEqual(scope.classify(["compositors/sway/setup.sh", "compositors/umbriel/session.sh"]), "full")
        self.assertEqual(scope.classify(["unknown-file"]), "full")
        self.assertEqual(scope.classify(["awtarchy-install.sh"]), "full")
        self.assertEqual(scope.select("a" * 40, True), "full")
        self.assertEqual(scope.select("0" * 40, False), "full")
        self.assertEqual(scope.select("", False), "full")
        with patch.object(scope.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "git")):
            self.assertEqual(scope.select("a" * 40, False), "full")

    def test_changed_file_diff(self):
        with patch.object(scope.subprocess, "run"), patch.object(
                scope.subprocess, "check_output", return_value=b"README.md\0local/bin/awtarchy\0"):
            self.assertEqual(scope.select("a" * 40, False), "source")


if __name__ == "__main__":
    unittest.main()
