#!/usr/bin/env python3
"""Exercise crash recovery, conflicting edits and shared compositor locking."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compositors"))
from update_transaction import ComponentTransaction, durable_replace, digest


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="awtarchy-transaction-test-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.target = self.home / ".config/awtarchy/scripts/test.sh"
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"stock A")
        self.target.chmod(0o755)
        self.new = self.target.with_name("new.sh")
        self.state = self.home / ".local/state/awtarchy"
        self.state.mkdir(parents=True)
        self.journal = self.state / "compositor-transaction"

    def crash(self, component):
        # Kill the subprocess after real durable replacements, without
        # executing Python exception handlers or transaction cleanup.
        script = """
import os, sys
from pathlib import Path
from update_transaction import ComponentTransaction, durable_replace
home, component = Path(sys.argv[1]), sys.argv[2]
target = home / ".config/awtarchy/scripts/test.sh"
baseline = home / ".local/state/awtarchy" / (component + "-managed-baseline.json")
with ComponentTransaction(home, component, True) as tx:
    tx.write(target, b"stock B", durable_replace, 0o755)
    tx.write(target.with_name("new.sh"), b"new", durable_replace, after_mode=0o600)
    tx.write(baseline, b"baseline B", durable_replace, after_mode=0o600)
    os._exit(73)
"""
        baseline = self.state / (component + "-managed-baseline.json")
        baseline.write_bytes(b"baseline A")
        env = dict(os.environ, PYTHONPATH=str(ROOT / "compositors"))
        run = subprocess.run([sys.executable, "-c", script, str(self.home), component],
                             env=env, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 73, run.stderr)
        self.assertEqual(self.target.read_bytes(), b"stock B")
        self.assertEqual(baseline.read_bytes(), b"baseline B")
        self.assertTrue(self.new.exists())
        self.assertTrue(self.journal.is_dir())
        return baseline

    def test_abrupt_interruption_restores_original_files_and_baseline(self):
        for component in ("sway", "umbriel"):
            with self.subTest(component=component):
                baseline = self.crash(component)
                with self.assertRaisesRegex(ValueError, "requires apply"):
                    with ComponentTransaction(self.home, component, False):
                        self.fail("Preview must not mutate an interrupted transaction")
                with ComponentTransaction(self.home, component, True) as tx:
                    self.assertEqual(self.target.read_bytes(), b"stock A")
                    self.assertEqual(self.target.stat().st_mode & 0o777, 0o755)
                    self.assertEqual(baseline.read_bytes(), b"baseline A")
                    self.assertFalse(self.new.exists())
                    self.assertFalse(self.journal.exists())
                    tx.write(self.target, b"stock C", durable_replace, 0o755)
                    tx.commit()
                self.assertEqual(self.target.read_bytes(), b"stock C")
                self.assertFalse(self.journal.exists())
                self.target.write_bytes(b"stock A")

    def test_newer_edit_prevents_any_rollback(self):
        baseline = self.crash("umbriel")
        self.target.write_bytes(b"newer personal edit")
        with self.assertRaisesRegex(ValueError, "conflicts with a newer edit"):
            with ComponentTransaction(self.home, "umbriel", True):
                self.fail("Conflict must block apply")
        self.assertEqual(self.target.read_bytes(), b"newer personal edit")
        self.assertEqual(baseline.read_bytes(), b"baseline B")
        self.assertEqual(self.new.read_bytes(), b"new")
        self.assertTrue(self.journal.exists())

    def test_permission_only_edit_prevents_rollback(self):
        baseline = self.crash("umbriel")
        self.target.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "conflicts with a newer edit"):
            with ComponentTransaction(self.home, "umbriel", True):
                self.fail("A new permission change must block automatic rollback")
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.target.read_bytes(), b"stock B")
        self.assertEqual(baseline.read_bytes(), b"baseline B")
        self.assertTrue(self.journal.exists())

    def test_shared_lock_and_foreign_journal(self):
        with ComponentTransaction(self.home, "sway", True):
            with self.assertRaisesRegex(ValueError, "in progress"):
                with ComponentTransaction(self.home, "umbriel", True):
                    self.fail("Concurrent staging must not run")
        self.crash("sway")
        with self.assertRaisesRegex(ValueError, "Another compositor has an interrupted"):
            with ComponentTransaction(self.home, "umbriel", True):
                self.fail("Foreign journal must not be overwritten")
        self.assertEqual(self.target.read_bytes(), b"stock B")
        with ComponentTransaction(self.home, "sway", True):
            self.assertEqual(self.target.read_bytes(), b"stock A")
        with ComponentTransaction(self.home, "umbriel", True):
            pass

    def test_ordinary_error_rolls_back_and_preserves_original_exception(self):
        def failing_writer(path, body):
            durable_replace(path, body)
            raise OSError("simulated error after replacement")
        with self.assertRaisesRegex(OSError, "simulated error"):
            with ComponentTransaction(self.home, "sway", True) as tx:
                tx.write(self.target, b"stock B", durable_replace, 0o755)
                tx.write(self.new, b"new file", failing_writer, after_mode=0o600)
        self.assertEqual(self.target.read_bytes(), b"stock A")
        self.assertFalse(self.new.exists())
        self.assertFalse(self.journal.exists())

    def test_unexpected_edit_and_symlink_never_written(self):
        outside = self.home / "personal"
        outside.write_bytes(b"private")
        self.new.symlink_to(outside)
        with ComponentTransaction(self.home, "sway", True) as tx:
            with self.assertRaisesRegex(ValueError, "changed during update"):
                tx.write(self.target, b"B", durable_replace, expected=digest(b"wrong"),
                         check_expected=True)
            with self.assertRaisesRegex(ValueError, "Unsafe transaction file"):
                tx.write(self.new, b"B", durable_replace)
            tx.commit()
        self.assertEqual(outside.read_bytes(), b"private")
        self.assertEqual(self.target.read_bytes(), b"stock A")
        self.assertFalse(self.journal.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
