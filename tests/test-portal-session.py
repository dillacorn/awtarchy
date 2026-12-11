#!/usr/bin/env python3
"""Offline portal startup policy; no actual systemctl, logind or PipeWire."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("portal_session", ROOT / "compositors/portal_session.py")
portal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portal)


class PortalTest(unittest.TestCase):
    def setUp(self):
        self.env = dict(XDG_CURRENT_DESKTOP="umbriel", XDG_SESSION_TYPE="wayland",
                        WAYLAND_DISPLAY="wayland-0", XDG_SESSION_ID="c1")
        self.expected = {k: self.env[k] for k in portal.KEYS}
        self.manager = self.expected.copy()
        self.backend = portal.BACKENDS["umbriel"]
        self.pids = {portal.FRONTEND: 12, self.backend: 0}
        self.processes = {12: dict(self.expected, XDG_CURRENT_DESKTOP="sway")}
        self.calls = []
        self.sessions = "c1 1000 user seat0 tty1\n"
        self.nodes = []
        for name, mock in (("run", self.run_command), ("main_pid", self.pid),
                           ("process_environment", self.process_environment)):
            handle = patch.object(portal, name, side_effect=mock)
            handle.start()
            self.addCleanup(handle.stop)
        handle = patch.object(portal.os, "getuid", return_value=1000)
        handle.start()
        self.addCleanup(handle.stop)

    def pid(self, unit):
        return self.pids[unit]

    def process_environment(self, pid):
        return self.processes[pid]

    def run_command(self, *args):
        if args == ("systemctl", "--user", "show-environment"):
            return "\n".join(k + "=" + v for k, v in self.manager.items())
        if args[:2] == ("loginctl", "list-sessions"):
            return self.sessions
        if args[:2] == ("loginctl", "show-session"):
            return "State=active\nClass=user\n"
        if args == ("pw-dump",):
            return json.dumps(self.nodes)
        if args[:3] == ("systemctl", "--user", "try-restart"):
            unit = args[3]
            self.calls.append(unit)
            self.pids[unit] += 100
            self.processes[self.pids[unit]] = self.expected.copy()
            return ""
        raise AssertionError(args)

    def test_reported_frontend_recovery(self):
        portal.reconcile(self.env)
        self.assertEqual(self.calls, [portal.FRONTEND])
        portal.reconcile(self.env)
        self.assertEqual(self.calls, [portal.FRONTEND])

    def test_sway_backend_then_frontend(self):
        self.env["XDG_CURRENT_DESKTOP"] = "sway"
        self.expected["XDG_CURRENT_DESKTOP"] = "sway"
        self.manager = self.expected.copy()
        self.processes[12] = self.expected.copy()
        backend = portal.BACKENDS["sway"]
        self.pids[backend] = 13
        self.processes[13] = dict(self.expected, WAYLAND_DISPLAY="wayland-1")
        portal.reconcile(self.env)
        self.assertEqual(self.calls, [backend, portal.FRONTEND])

    def test_no_activation(self):
        self.pids[portal.FRONTEND] = 0
        portal.reconcile(self.env)
        self.assertEqual(self.calls, [])

    def test_import_not_effective(self):
        self.manager["XDG_CURRENT_DESKTOP"] = "Hyprland"
        with self.assertRaises(ValueError):
            portal.reconcile(self.env)
        self.assertEqual(self.calls, [])

    def test_other_login(self):
        self.sessions += "c2 1000 user seat0 tty2\n"
        with self.assertRaises(ValueError):
            portal.reconcile(self.env)
        self.assertEqual(self.calls, [])

    def test_paused_capture(self):
        self.nodes = [{"type": "PipeWire:Interface:Node",
                       "info": {"state": "suspended", "props": {
                           "node.name": "xdpw-stream-0"}}}]
        with self.assertRaises(ValueError):
            portal.reconcile(self.env)
        self.assertEqual(self.calls, [])

    def test_unknown_capture(self):
        self.nodes = {}
        with self.assertRaises(ValueError):
            portal.reconcile(self.env)
        self.assertEqual(self.calls, [])

    def test_capture_starts_between_restarts(self):
        self.pids[self.backend] = 13
        self.processes[13] = dict(self.expected, WAYLAND_DISPLAY="wayland-1")
        idle = iter((True, True, False))
        with patch.object(portal, "capture_idle", side_effect=lambda: next(idle)):
            with self.assertRaises(ValueError):
                portal.reconcile(self.env)
        self.assertEqual(self.calls, [self.backend])

    def test_healthy_native_backend_not_restarted(self):
        self.pids[self.backend] = 13
        self.processes[13] = self.expected.copy()
        portal.reconcile(self.env)
        self.assertEqual(self.calls, [portal.FRONTEND])

    def test_installation_wiring(self):
        for compositor in ("sway", "umbriel"):
            source = ROOT / "compositors" / compositor
            session = (source / "session.sh").read_text()
            script_var = "trial" if compositor == "sway" else "scripts"
            invocation = f'python3 "${script_var}/portal_session.py"'
            self.assertIn(invocation + " || true", session)
            self.assertLess(session.index("dbus-update-activation-environment"),
                            session.index(invocation))
            self.assertIn("portal_session.py", (source / "sync.py").read_text())
        self.assertIn("portal_session.py", (ROOT / "compositors/sway/setup.sh").read_text())

    def test_hyprland_unchanged(self):
        self.env["XDG_CURRENT_DESKTOP"] = "Hyprland"
        portal.reconcile(self.env)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
