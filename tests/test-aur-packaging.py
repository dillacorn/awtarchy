#!/usr/bin/env python3
"""Hermetic standalone CLI and source-recipe contracts (native package lifecycle is separate)."""
import contextlib
import hashlib
import fcntl
import os
import pty
import pwd
import select
import signal
import struct
import termios
import time
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packaging/aur"))


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


app = load("standalone", "packaging/aur/standalone.py")
prepare = load("prepare", "packaging/aur/prepare-preview.py")
release = load("prepare_release", "packaging/aur/prepare-release.py")
export_menu = load("export_menu", "packaging/aur/export-menu.py")


def run_package_pty(executable, args, env, timeout=10, quit_after=None):
    """Run an installed/staged package in a fresh controlling terminal.

    Allocate the terminal before dropping privileges, so a restricted CI
    devpts mount does not require an unprivileged user to allocate a PTY.
    The child executes only as the target desktop user.
    """
    nobody = pwd.getpwnam("nobody") if os.getuid() == 0 else None
    pid, fd = pty.fork()
    if pid == 0:
        try:
            if quit_after is not None:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 110, 0, 0))
            if nobody:
                # The new slave belongs to this isolated test, not a host
                # terminal. Give the child permission to reopen /dev/tty.
                os.fchown(0, nobody.pw_uid, nobody.pw_gid)
                os.fchmod(0, 0o600)
                os.setgroups([])
                os.setgid(nobody.pw_gid)
                os.setuid(nobody.pw_uid)
            if os.geteuid() == 0:
                raise RuntimeError("refusing to run package as root")
            os.execve(str(executable), [str(executable), *args], env)
        except Exception as error:
            print(f"PTY child setup failed: {error}", file=sys.stderr, flush=True)
            os._exit(125)
    output = bytearray()
    status = None
    eof = False
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not eof and select.select([fd], [], [], 0.1)[0]:
                try:
                    chunk = os.read(fd, 65536)
                except OSError:
                    chunk = b""
                eof = not chunk
                output.extend(chunk)
                if quit_after is not None and quit_after in output:
                    os.write(fd, b"q")
                    quit_after = None
                if len(output) > 1024 * 1024:
                    raise RuntimeError("package terminal output exceeded limit")
            if status is None:
                result, child_status = os.waitpid(pid, os.WNOHANG)
                if result:
                    status = child_status
            if status is not None and eof:
                return os.waitstatus_to_exitcode(status), bytes(output)
            if eof:
                time.sleep(0.02)
        raise RuntimeError(f"package terminal timed out: {bytes(output)!r}")
    finally:
        if status is None:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
        os.close(fd)


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        self.stdout = io.StringIO()
        self.output = contextlib.redirect_stdout(self.stdout)
        self.err = contextlib.redirect_stderr(io.StringIO())
        self.output.__enter__()
        self.err.__enter__()
        self.addCleanup(self.output.__exit__, None, None, None)
        self.addCleanup(self.err.__exit__, None, None, None)

    def test_package_update_never_runs_overlay(self):
        with patch.object(app, "run") as run:
            for command in ("update", "self-update"):
                self.assertEqual(app.main([command]), 2)
            run.assert_not_called()

    def test_overlay_discovery_is_read_only(self):
        with patch.object(app.os, "geteuid", return_value=1000), patch.object(app, "run") as run:
            self.assertEqual(app.main(["overlay"]), 0)
            run.assert_not_called()
            self.assertIn("https://github.com/dillacorn/awtarchy/blob/main/INSTALL.md",
                          self.stdout.getvalue())

    def test_keyboard_interrupt_defers_protected_install(self):
        with patch.object(app.sys.stdin, "isatty", return_value=True), patch.object(app, "scanner_available", return_value=True), patch.object(app, "vaur", side_effect=[0, 130]), patch.object(app, "scanner") as scanner:
            self.assertEqual(app.security("install", ["smtty"]), 130)
            scanner.assert_not_called()
        with patch.object(app.subprocess, "run", side_effect=KeyboardInterrupt):
            self.assertEqual(app.run(["fixture"]), 130)

    def test_root_rejected(self):
        with patch.object(app.os, "geteuid", return_value=0), patch.object(app, "security") as security:
            self.assertEqual(app.main(["aur-security", "enable"]), 2)
            security.assert_not_called()

    def test_no_scanner_or_noninteractive_install(self):
        with patch.object(app.sys.stdin, "isatty", return_value=False), patch.object(app, "vaur") as vaur, patch.object(app, "scanner") as scan:
            self.assertEqual(app.security("install", ["smtty"]), 2)
            vaur.assert_not_called()
            scan.assert_not_called()
        with patch.object(app.sys.stdin, "isatty", return_value=True), patch.object(app, "scanner_available", return_value=False), patch.object(app, "vaur") as vaur, patch.object(app, "scanner") as scan:
            self.assertEqual(app.security("install", ["smtty"]), 1)
            vaur.assert_not_called()
            scan.assert_not_called()

    def test_protected_install_order_and_failures(self):
        with patch.object(app.sys.stdin, "isatty", return_value=True), patch.object(app, "scanner_available", return_value=True):
            for denied in ("offer-existing", "gate", None):
                calls = []
                def vaur(*args):
                    calls.append(("vaur", *args))
                    return int(args[0] == denied)
                def scan(*args):
                    calls.append(("scanner", *args))
                    return 0
                with patch.object(app, "vaur", side_effect=vaur), patch.object(app, "scanner", side_effect=scan):
                    ret = app.security("install", ["smtty", "awtwall", "smtty"])
                expected = [("vaur", "offer-existing")]
                if denied != "offer-existing":
                    expected.append(("vaur", "gate", "smtty", "awtwall"))
                if denied is None:
                    expected.append(("scanner", "install", "smtty", "awtwall"))
                self.assertEqual(calls, expected)
                self.assertEqual(ret, int(denied is not None))

    def test_invalid_names_and_arguments(self):
        with patch.object(app, "vaur") as vaur, patch.object(app, "scanner") as scan:
            for action, names in (("install", ["--noconfirm"]), ("report", ["../bad"]),
                                  ("check", ["foo", "bar"]), ("disable", ["smtty"]),
                                  ("install", []), ("report", [f"p{i}" for i in range(129)])):
                self.assertEqual(app.security(action, names), 2)
            vaur.assert_not_called()
            scan.assert_not_called()

    def test_actions_delegate_to_shared_tools(self):
        with patch.object(app, "vaur", return_value=0) as vaur, patch.object(app, "scanner", return_value=0) as scan:
            for action in ("enable", "disable"):
                self.assertEqual(app.security(action), 0)
                vaur.assert_called_with(action)
            self.assertEqual(app.security("report", ["smtty"]), 0)
            vaur.assert_called_with("report", "smtty")
            self.assertEqual(app.security("check", ["smtty"]), 0)
            scan.assert_called_with("check", "smtty")
            self.assertEqual(app.security("audit"), 0)
            scan.assert_called_with("system", "--rescan")

    def test_desktop_status_is_read_only_and_sanitizes_session(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            fixture = home / "os-release"
            fixture.write_text('ID=arch\nPRETTY_NAME="Test Arch"\nEVIL=$(touch should-not-exist)\n')
            self.assertEqual(app.os_release(fixture), {"ID": "arch", "PRETTY_NAME": "Test Arch"})
            with patch.object(app.Path, "home", return_value=home), patch.dict(app.os.environ, {
                    "XDG_CURRENT_DESKTOP": "Hyprland\x1b[31m", "XDG_SESSION_TYPE": "wayland",
                    "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
                    "XDG_STATE_HOME": str(home / ".local/state")}, clear=True), patch.object(
                    app.os, "geteuid", return_value=1000), patch.object(app, "run") as run:
                before = sorted(home.rglob("*"))
                self.assertEqual(app.main(["desktop", "status"]), 0)
                self.assertEqual(sorted(home.rglob("*")), before)
                run.assert_not_called()
                self.assertIn("Session (reported): Hyprland?[31m", self.stdout.getvalue())
                self.assertIn("Isolated sessions are not available yet.", self.stdout.getvalue())
                self.assertIn("No managed overlay records found.", self.stdout.getvalue())
                self.assertTrue(self.stdout.getvalue().startswith("Desktop Manager\n"))

    def test_overlay_detection_rejects_partial_or_symlinked_records(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            launcher = home / ".local/bin/awtarchy"
            runtime = home / ".local/share/awtarchy/awtarchy-runtime.sh"
            marker = home / ".local/state/awtarchy/config-version"
            for path in (launcher, runtime, marker):
                path.parent.mkdir(parents=True)
            launcher.write_text("#!/usr/bin/bash\n# Installed Awtarchy maintenance command and self-updater.\n")
            launcher.chmod(0o755)
            runtime.write_text("# Internal Awtarchy install and maintenance runtime.\n")
            with patch.object(app.Path, "home", return_value=home), patch.dict(app.os.environ, {}, clear=True):
                self.assertEqual(app.overlay_state(), "partial")
                self.assertIn("not verified", app.overlay_evidence())
                marker.write_text("revision=" + "a" * 40 + "\n")
                self.assertEqual(app.overlay_state(), "managed")
                self.assertIn("Managed overlay records found", app.overlay_evidence())
                marker.unlink()
                marker.symlink_to(runtime)
                self.assertEqual(app.overlay_state(), "partial")
                self.assertIn("not verified", app.overlay_evidence())
                marker.unlink()
                os.mkfifo(marker)
                self.assertEqual(app.overlay_state(), "partial")
                self.assertIn("not verified", app.overlay_evidence())

    def test_handoff_is_interactive_and_command_scoped(self):
        with patch.object(app.os, "geteuid", return_value=1000), patch.object(
                app, "overlay_state", return_value="managed"), patch.object(
                app, "overlay_launcher", return_value=Path("/verified/home/.local/bin/awtarchy")), patch.object(
                app, "interactive_terminal", return_value=True), patch.object(
                app, "run", return_value=37) as run, patch.object(
                app, "menu", return_value=19) as menu, patch.dict(app.os.environ, {"PATH": "/untrusted"}, clear=True):
            self.assertEqual(app.main([]), 37)
            run.assert_called_once_with(
                ["/usr/bin/bash", "/verified/home/.local/bin/awtarchy"],
                env={"PATH": "/untrusted", app.HANDOFF_ENV: "1"})
            run.reset_mock()
            self.assertEqual(app.main(["desktop"]), 37)
            run.assert_called_once_with(
                ["/usr/bin/bash", "/verified/home/.local/bin/awtarchy", "compositor"],
                env={"PATH": "/untrusted", app.HANDOFF_ENV: "1"})
            run.reset_mock()
            menu.assert_not_called()
            self.assertEqual(app.main(["package-menu"]), 19)
            menu.assert_called_once_with()
            with patch.object(app, "security", return_value=0) as security:
                self.assertEqual(app.main(["aur-security", "report", "smtty"]), 0)
                security.assert_called_once_with("report", ["smtty"])
            with patch.object(app, "desktop_status", return_value=0) as status:
                self.assertEqual(app.main(["desktop", "status"]), 0)
                status.assert_called_once_with()
            self.assertEqual(app.main(["version"]), 0)
            self.assertEqual(app.main(["self-update"]), 2)
            self.assertEqual(app.main(["update"]), 2)
            self.assertEqual(app.main(["overlay"]), 0)
            self.assertEqual(app.main(["desktop", "--overlay-state"]), 0)
            with patch.object(app, "interactive_terminal", return_value=False):
                self.assertEqual(app.main([]), 19)
                self.assertEqual(app.main(["desktop"]), 19)
            with patch.dict(app.os.environ, {app.HANDOFF_ENV: "1"}):
                self.assertEqual(app.main([]), 19)
                self.assertEqual(app.main(["desktop"]), 19)
            with patch.object(app, "overlay_state", return_value="partial"):
                self.assertEqual(app.main([]), 19)
            with patch.object(app.os, "geteuid", return_value=0):
                self.assertEqual(app.main([]), 2)
                self.assertEqual(app.main(["desktop"]), 2)
            run.assert_not_called()

    def test_handoff_rejects_unsafe_records(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            launcher = home / ".local/bin/awtarchy"
            runtime = home / ".local/share/awtarchy/awtarchy-runtime.sh"
            marker = home / ".local/state/awtarchy/config-version"
            for path in (launcher, runtime, marker):
                path.parent.mkdir(parents=True)
            launcher.write_text("#!/bin/bash\n# Installed Awtarchy maintenance command and self-updater.\n")
            launcher.chmod(0o755)
            runtime.write_text("# Internal Awtarchy install and maintenance runtime.\n")
            marker.write_text("revision=" + "a" * 40 + "\n")
            with patch.object(app.Path, "home", return_value=home), patch.dict(app.os.environ, {}, clear=True):
                self.assertEqual(app.overlay_state(), "managed")
                for path in (launcher, runtime, marker, launcher.parent, runtime.parent, marker.parent):
                    original_mode = path.stat().st_mode & 0o777
                    path.chmod(original_mode | 0o020)
                    self.assertEqual(app.overlay_state(), "partial", str(path))
                    path.chmod(original_mode)
                launcher.chmod(0o644)
                self.assertEqual(app.overlay_state(), "partial")
                launcher.chmod(0o755)
                for path in (launcher, runtime, marker):
                    saved = path.with_name(path.name + ".saved")
                    path.rename(saved)
                    path.symlink_to(saved)
                    self.assertEqual(app.overlay_state(), "partial", str(path))
                    path.unlink()
                    saved.rename(path)
                bin_dir = launcher.parent
                saved = bin_dir.with_name("bin-real")
                bin_dir.rename(saved)
                bin_dir.symlink_to(saved, target_is_directory=True)
                self.assertEqual(app.overlay_state(), "partial")
                bin_dir.unlink()
                saved.rename(bin_dir)
                self.assertEqual(app.overlay_state(), "managed")

    def test_shared_helper_uses_installed_path_not_env(self):
        with tempfile.TemporaryDirectory() as directory:
            helper = Path(directory) / "awtarchy-vaur.py"
            helper.write_text("# fixture\n")
            with patch.object(app, "VAUR_HELPER", helper), patch.object(app, "run", return_value=0) as run:
                self.assertEqual(app.vaur("report", "smtty"), 0)
                run.assert_called_once_with(["/usr/bin/python3", "-I", str(helper), "report", "smtty"])


class ManagementShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (ROOT / "local/bin/awtarchy").read_text()
        cls.shell = source.split("# BEGIN STANDALONE MENU SHORTCUT\n", 1)[1].split(
            "\n# END STANDALONE MENU SHORTCUT", 1)[0]
        code = cls.shell.split("<<'PY_MANAGEMENT_SHORTCUT'\n", 1)[1].split("\nPY_MANAGEMENT_SHORTCUT\n", 1)[0]
        cls.helper = {"__name__": "fixture"}
        exec(compile(code, "management_menu_title", "exec"), cls.helper)

    def test_released_umbriel_ipc_get(self):
        launch = "spawn ~/.local/bin/awtarchy launch"
        responses = [None, {"value": {"Super+Shift+A": {"action": launch}}, "override": False},
                     {"value": "Alt", "override": False}, None]
        with patch.dict(self.helper, {"query": unittest.mock.Mock(side_effect=responses)}) as namespace:
            self.assertEqual(self.helper["detect"]("/home/test"), "SUPER+SHIFT+A")
            cli = "/usr/bin/umbriel"
            self.assertEqual(namespace["query"].call_args_list, [
                unittest.mock.call(cli, "submap", "--json"),
                unittest.mock.call(cli, "config", "get", "keybinds", "--json"),
                unittest.mock.call(cli, "config", "get", "general.mod_key", "--json"),
                unittest.mock.call(cli, "submap", "--json")])

    def test_active_umbriel_mode_and_custom_binding(self):
        launch = "spawn ~/.local/bin/awtarchy launch"
        bindings = {
            "Super+Shift+A": {"action": launch, "repeat": False},
            "submap[noalt],Super+Shift+A": launch,
            "submap[vm],Super+Alt+Shift+A": launch,
            "submap[custom],Mod+Shift+Q": "spawn foot --app-id=awtarchy awtarchy-aur",
            "submap[release],Win+F7": {"release": "spawn foot -e /usr/bin/awtarchy-aur"},
        }
        find = self.helper["find_shortcut"]
        for mode, expected in [(None, "SUPER+SHIFT+A"), ("noalt", "SUPER+SHIFT+A"),
                               ("vm", "SUPER+ALT+SHIFT+A"), ("custom", "ALT+SHIFT+Q"),
                               ("release", "SUPER+F7"), ("unbound", None)]:
            with self.subTest(mode=mode):
                self.assertEqual(find(bindings, mode, "Alt", "/home/test"), expected)
        self.assertEqual(find(bindings, "custom", "Super", "/home/test"), "SUPER+SHIFT+Q")

    def test_direct_and_terminal_wrapped_launch_commands(self):
        launch = self.helper["launches_management"]
        for command in ("awtarchy", "awtarchy launch", "awtarchy-aur",
                        "awtarchy-aur package-menu", "foot awtarchy-aur",
                        "foot -e awtarchy", "foot --app-id awtarchy awtarchy-aur",
                        "kitty awtarchy-aur", "alacritty -e awtarchy-aur",
                        "wezterm start -- awtarchy-aur", "gtk-launch awtarchy-aur.desktop",
                        "/usr/bin/awtarchy-aur", "${HOME}/.local/bin/awtarchy launch",
                        '"$HOME/.local/bin/awtarchy" launch', "/home/test/.local/bin/awtarchy launch"):
            with self.subTest(command=command):
                self.assertTrue(launch(command, "/home/test"))
        for command in ("echo awtarchy", "awtarchy version", "awtarchy launch --autostart",
                        "awtarchy-aur aur-security report smtty", "awtarchy-aur launch",
                        "sh -c 'awtarchy launch'", "foot --title awtarchy",
                        "awtarchy-aur; unrelated", "awtarchy-aur &", "awtarchy-aur $(cmd)",
                        "awtarchy-aur | cat", "foot --unknown awtarchy-aur",
                        "/some/wrapper/awtarchy", "alacritty awtarchy-aur"):
            with self.subTest(command=command):
                self.assertFalse(launch(command, "/home/test"))

    def test_no_hint_for_unverified_or_ambiguous_binding(self):
        launch = "spawn ~/.local/bin/awtarchy launch"
        find = self.helper["find_shortcut"]
        cases = [
            {},
            {"Super+Shift+A": "spawn foot"},
            {"Super+Shift+A": launch + "; unrelated"},
            {"Super+Shift+A": "spawn echo awtarchy"},
            {"Super+Shift+A": launch, "shift+logo+a": "spawn foot"},
            {"submap[vm],Super+Shift+A": launch},
            {"Super+Shift+A": {"action": ["spawn", "awtarchy"]}},
        ]
        for bindings in cases:
            with self.subTest(bindings=bindings):
                self.assertIsNone(find(bindings, None, "Alt", "/home/test"))
        self.assertIsNone(find({"Mod+A": launch}, None, "unknown", "/home/test"))
        self.assertEqual(find({"Super+Shift+A": launch, "Alt+F7": "spawn awtarchy-aur"},
                              None, "Alt", "/home/test"), "ALT+F7 / SUPER+SHIFT+A")

    def test_ipc_failure_and_mode_change_hide_hint(self):
        launch = "spawn ~/.local/bin/awtarchy launch"
        bindings = {"value": {"Super+Shift+A": launch}, "override": False}
        mod = {"value": "Super", "override": False}
        detect = self.helper["detect"]
        for responses, expected in [
            ([None, bindings, mod, None], "SUPER+SHIFT+A"),
            ([None, bindings, mod, "vm"], None),
            ([None, {}, mod, None], None),
            ([None, {"value": []}, mod, None], None),
            ([subprocess.TimeoutExpired("umbriel", 0.75)], None),
            ([FileNotFoundError()], None),
            ([ValueError("malformed JSON")], None),
        ]:
            with self.subTest(responses=responses), patch.dict(self.helper, {"query": unittest.mock.Mock(side_effect=responses)}):
                self.assertEqual(detect("/home/test"), expected)

    def test_hyprland_live_exec_and_submap(self):
        base = {"submap": "", "modmask": 65, "key": "A", "keycode": 0, "mouse": False,
                "dispatcher": "exec", "arg": "foot awtarchy-aur"}
        opaque = {**base, "key": "Q", "dispatcher": "lua", "arg": "", "description": "awtarchy"}
        vm = {**base, "submap": "vm", "modmask": 73}
        find = self.helper["find_hyprland_shortcut"]
        self.assertEqual(find([base, opaque, vm], "default", "/home/test"), "SUPER+SHIFT+A")
        self.assertEqual(find([base, opaque, vm], "vm", "/home/test"), "SUPER+ALT+SHIFT+A")
        self.assertIsNone(find([opaque], "default", "/home/test"))
        self.assertIsNone(find([base, {**base, "arg": "foot"}], "default", "/home/test"))
        with patch.dict(self.helper, {"query": unittest.mock.Mock(side_effect=["default", [base], "default"])}):
            self.assertEqual(self.helper["detect"]("/home/test", "Hyprland"), "SUPER+SHIFT+A")
        with patch.dict(self.helper, {"query": unittest.mock.Mock(side_effect=["default", [base], "vm"])}):
            self.assertIsNone(self.helper["detect"]("/home/test", "Hyprland"))

    def test_query_uses_bounded_read_only_ipc(self):
        with patch.object(self.helper["subprocess"], "run") as mock_run:
            mock_run.return_value.stdout = "null"
            self.assertIsNone(self.helper["query"]("/usr/bin/umbriel", "submap", "--json"))
            mock_run.assert_called_once_with(("/usr/bin/umbriel", "submap", "--json"),
                                             capture_output=True, text=True, timeout=0.75,
                                             check=True)

    def test_plain_heading_outside_verified_desktop(self):
        for desktop in ("", "sway", "KDE", "umbriel:hyprland"):
            env = {**os.environ, "XDG_CURRENT_DESKTOP": desktop, "DESKTOP_SESSION": ""}
            title = subprocess.check_output(["bash", "-uc", self.shell +
                '\nmanagement_menu_title /home/test'], env=env, text=True)
            self.assertEqual(title, "Awtarchy Management")

    @unittest.skipUnless(os.environ.get("AWTARCHY_TEST_NATIVE_SHORTCUT") == "1",
                         "native Arch IPC/installed package test only")
    def test_native_umbriel_cli_and_both_menu_entrypoints(self):
        # Use the genuine installed CLI over a private fixture socket. Its
        # requests and JSON decoding must match the released server protocol.
        # No host session, compositor initialization, GPU, or real user config.
        import json
        import socketserver
        import threading

        requests = []
        state = {"bindings": {"Super+Shift+A": {"action": "spawn ~/.local/bin/awtarchy launch"}},
                 "mode": None, "mod": "Alt"}

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(2)
                request = json.loads(self.rfile.readline(65536))
                command = request["cmd"]
                args = request.get("args", [])
                requests.append((command, args))
                if command == "submap" and not args:
                    reply = {"ok": state["mode"]}
                elif command == "config-get" and args == ["keybinds"]:
                    reply = {"ok": {"value": state["bindings"], "override": False}}
                elif command == "config-get" and args == ["general.mod_key"]:
                    reply = {"ok": {"value": state["mod"], "override": False}}
                else:
                    reply = {"err": "unexpected fixture request"}
                self.wfile.write((json.dumps(reply) + "\n").encode())

        with tempfile.TemporaryDirectory(prefix="awt-shortcut-") as directory:
            root = Path(directory)
            root.chmod(0o755)
            home = root / "managed-home"
            package_home = root / "package-home"
            package_home.mkdir(mode=0o700)
            candidate = home / ".local/bin/awtarchy"
            candidate.parent.mkdir(parents=True, mode=0o755)
            candidate.write_bytes((ROOT / "local/bin/awtarchy").read_bytes())
            candidate.chmod(0o755)
            if os.getuid() == 0:
                nobody = pwd.getpwnam("nobody")
                for path in (home, *home.rglob("*"), package_home):
                    os.chown(path, nobody.pw_uid, nobody.pw_gid)
            socket = root / "umbriel.sock"
            with socketserver.UnixStreamServer(str(socket), Handler) as server:
                socket.chmod(0o666)
                thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05},
                                          daemon=True)
                thread.start()
                try:
                    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "TERM": "xterm",
                           "LC_ALL": "C", "XDG_CURRENT_DESKTOP": "umbriel",
                           "UMBRIEL_SOCKET": str(socket), "AWTARCHY_LOGIN_MENU": "1",
                           "AWTARCHY_SKIP_UPDATE_CHECK": "1"}
                    status, output = run_package_pty(candidate, [], env, quit_after=b"q/Esc: back")
                    self.assertEqual(status, 0, output)
                    self.assertIn(b"Awtarchy Management (SUPER+SHIFT+A)", output)
                    state["bindings"] = {"submap[custom],Mod+F7": "spawn foot --app-id awtarchy awtarchy-aur"}
                    state["mode"] = "custom"
                    commands = (candidate, Path("/usr/bin/awtarchy-aur"), Path("/usr/bin/awtarchy"))
                    for executable in commands:
                        test_env = env if executable == candidate else {**env, "HOME": str(package_home)}
                        status, output = run_package_pty(executable, [], test_env, quit_after=b"q/Esc: back")
                        self.assertEqual(status, 0, output)
                        self.assertIn(b"Awtarchy Management (ALT+F7)", output)
                    self.assertIn(("config-get", ["keybinds"]), requests)
                    self.assertIn(("config-get", ["general.mod_key"]), requests)
                finally:
                    server.shutdown()
                    thread.join(timeout=3)


class RecipeTests(unittest.TestCase):
    def test_catalog_and_export_contract(self):
        source = (ROOT / "local/bin/awtarchy").read_text()
        exported = export_menu.export(source)
        self.assertNotIn("main \"$@\"", exported)
        self.assertNotIn("self_update_safely", exported)
        self.assertNotIn("run_runtime", exported)
        self.assertNotIn("compositor_menu()", exported)
        self.assertIn("management_menu_title() {", exported)
        self.assertIn('title="$(management_menu_title "$HOME")$detail"',
                      (ROOT / "packaging/aur/menu.sh").read_text())
        result = subprocess.check_output(
            ["bash", "-c", exported + '\nmaintenance_menu_labels source login'], text=True).splitlines()
        self.assertEqual(result, [
            "Refresh Awtarchy updater from main", "Update configs (choose preserve or clean-slate)",
            "Reset configs (clean-slate managed files)", "Reconcile packages (install current / remove replaced)",
            "NVIDIA driver recovery / rollback", "Review config changes without applying",
            "Microphone noise suppression", "Sunshine autostart", "Clean Awtarchy backup files",
            "Version information", "Desktop Manager", "AI Management", "GPU thermal management",
            "Kernel Management", "Libinput / Maccel Manager", "source", "login", "AUR Security", "Exit",
        ])
        self.assertIn('mapfile -t labels < <(maintenance_menu_labels', source)
        with self.assertRaises(ValueError):
            export_menu.export(source.replace("# END STANDALONE MENU CATALOG", "# missing"))
        with self.assertRaises(ValueError):
            export_menu.export(source + "\n# BEGIN STANDALONE MENU CATALOG\n")

    def exercise_menu(self, executable, fixture_home, overlay="partial", *, package_menu=False, recursive=False):
        # Real controlling terminal: exercise shared renderer and restricted
        # action routing, without modifying the invoking user's actual home.
        fixture_home.mkdir()
        (fixture_home / ".config").mkdir()
        (fixture_home / ".config/personal").write_text("keep me\n")
        if overlay != "absent":
            (fixture_home / ".local/bin").mkdir(parents=True)
            trap = fixture_home / ".local/bin/awtarchy"
            trap.write_text("#!/bin/sh\n# Installed Awtarchy maintenance command and self-updater.\ntouch \"$HOME/unexpected-managed-launch\"\n")
            if recursive:
                trap.write_text("#!/usr/bin/bash\n# Installed Awtarchy maintenance command and self-updater.\n"
                                '[[ "$AWTARCHY_PACKAGE_HANDOFF" == 1 ]] || exit 42\n'
                                '"$AWTARCHY_TEST_PACKAGE"\n')
            trap.chmod(0o755)
            if overlay == "managed":
                runtime = fixture_home / ".local/share/awtarchy/awtarchy-runtime.sh"
                runtime.parent.mkdir(parents=True)
                runtime.write_text("# Internal Awtarchy install and maintenance runtime.\n")
                config = fixture_home / ".local/state/awtarchy/config-version"
                config.parent.mkdir(parents=True)
                config.write_text("revision=" + "a" * 40 + "\n")
        if os.getuid() == 0:
            nobody = pwd.getpwnam("nobody")
            for path in (fixture_home, *fixture_home.rglob("*")):
                os.chown(path, nobody.pw_uid, nobody.pw_gid)
        before = {str(p.relative_to(fixture_home)): p.read_bytes() for p in fixture_home.rglob("*") if p.is_file()}
        pid, fd = pty.fork()
        if pid == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 45, 110, 0, 0))
            if os.getuid() == 0:
                os.setgroups([])
                os.setgid(nobody.pw_gid)
                os.setuid(nobody.pw_uid)
            os.execve(str(executable), [str(executable), *(["package-menu"] if package_menu else [])], {
                "HOME": str(fixture_home), "PATH": "/usr/bin:/bin", "TERM": "xterm",
                "LC_ALL": "C", "NO_COLOR": "1", "XDG_CURRENT_DESKTOP": "Fixture",
                "AWTARCHY_TEST_PACKAGE": str(executable),
            })
        finished = False
        try:
            pending = bytearray()
            def expect(marker):
                needle = marker.encode()
                deadline = time.monotonic() + 10
                while needle not in pending and time.monotonic() < deadline:
                    if select.select([fd], [], [], max(0, deadline - time.monotonic()))[0]:
                        try:
                            chunk = os.read(fd, 65536)
                        except OSError:
                            break
                        if not chunk:
                            break
                        pending.extend(chunk)
                if needle not in pending:
                    self.fail(f"missing {marker!r} in terminal output: {bytes(pending)!r}")
                end = pending.index(needle) + len(needle)
                data = bytes(pending[:end])
                del pending[:end]
                return data
            frame = expect("q/Esc: back")
            self.assertIn(b"Awtarchy Management\r\n", frame)
            self.assertNotIn(b"Awtarchy Management \xe2\x80\x94", frame)
            if overlay == "managed":
                self.assertNotIn(b"Existing Awtarchy installation detected.", frame)
                self.assertNotIn(b"[setup required]", frame)
                self.assertIn(b"[managed overlay only]", frame)
                guidance = "Open your existing awtarchy command"
            elif overlay == "partial":
                self.assertIn(b"Managed desktop not verified.", frame)
                self.assertNotIn(b"[setup required]", frame)
                self.assertIn(b"[managed overlay only]", frame)
                guidance = "See Desktop Manager for installation status."
            else:
                self.assertIn(b"Desktop configuration is not managed by this app.", frame)
                self.assertIn(b"[setup required]", frame)
                guidance = "See Desktop Manager for setup information."
            os.write(fd, b"2\r")
            expect("Nothing was changed. " + guidance)
            expect("Press any key to continue...")
            os.write(fd, b"x")
            expect("q/Esc: back")
            os.write(fd, b"11\r")
            desktop_frame = expect("View desktop and compatibility status") + expect("q/Esc: back")
            self.assertIn(b"Desktop Manager\r\n", desktop_frame)
            self.assertIn(b"View desktop and compatibility status", desktop_frame)
            os.write(fd, b"1\r")
            status = expect("No desktop configuration, packages or services were changed.")
            self.assertIn(b"Desktop Manager\r\n", status)
            expect("Press any key to continue...")
            os.write(fd, b"x")
            expect("q/Esc: back")
            os.write(fd, b"q")
            expect("q/Esc: back")
            os.write(fd, b"18\r")
            expect("View a VAUR package report")
            expect("q/Esc: back")
            os.write(fd, b"q")
            expect("q/Esc: back")
            os.write(fd, b"19\r")
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                result, status = os.waitpid(pid, os.WNOHANG)
                if result:
                    finished = True
                    self.assertEqual(os.waitstatus_to_exitcode(status), 0)
                    break
                time.sleep(0.05)
            self.assertTrue(finished, "menu did not quit")
        finally:
            if not finished:
                try:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
                except ProcessLookupError:
                    pass
            os.close(fd)
        after = {str(p.relative_to(fixture_home)): p.read_bytes() for p in fixture_home.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def exercise_handoff(self, executable, fixture_home, args=(), *, expected="managed main"):
        # Run the staged package and a harmless managed launcher as the same
        # desktop user, attached to a real PTY. The fixture path is independent
        # of PATH resolution and never invokes the real overlay.
        launcher = fixture_home / ".local/bin/awtarchy"
        env = {"HOME": str(fixture_home), "PATH": "/usr/bin:/bin",
               "TERM": "xterm", "LC_ALL": "C", "AWTARCHY_TEST_PACKAGE": str(executable)}
        body = ('[[ "$AWTARCHY_PACKAGE_HANDOFF" == 1 ]] || exit 42\n'
                'if (($# == 0)); then printf "managed main\\n"; '
                'elif [[ "$*" == compositor ]]; then printf "managed compositor\\n"; else exit 43; fi\n')
        launcher.write_text("#!/usr/bin/bash\n# Installed Awtarchy maintenance command and self-updater.\n" + body + "exit 37\n")
        launcher.chmod(0o755)
        code, output = run_package_pty(executable, args, env)
        self.assertEqual(code, 37, output)
        self.assertIn(expected.encode(), output)
        self.assertNotIn(b"Existing Awtarchy installation detected.", output)

    def write_release_fixture(self, archive, *, version="4.8.6", missing=None,
                              modified=None, extra=None):
        with tarfile.open(archive, "w:gz") as tar:
            for name in prepare.FILES:
                if name == missing:
                    continue
                data = (ROOT / name).read_bytes()
                if name == modified:
                    data += b"changed"
                entry = tarfile.TarInfo(f"awtarchy-{version}/{name}")
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
            if extra is not None:
                tar.addfile(extra)
        return hashlib.sha256(archive.read_bytes()).hexdigest()

    def test_release_recipe_public_tag_and_exact_source(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)
            archive = d / "fixture.tar.gz"
            checksum = self.write_release_fixture(archive)
            recipe = release.prepare(d / "release", "4.8.6", archive, checksum)
            text = recipe.read_text()
            self.assertIn("pkgver=4.8.6", text)
            self.assertIn("https://github.com/dillacorn/awtarchy/archive/refs/tags/v$pkgver.tar.gz", text)
            self.assertIn(checksum, text)
            self.assertNotIn("SKIP", text)
            self.assertNotIn("@SOURCE@", text)
            self.assertNotIn("install=", text)
            self.assertEqual({f.name for f in recipe.parent.iterdir()}, {"PKGBUILD"})
            subprocess.run(["bash", "-n", str(recipe)], check=True)
            with self.assertRaises(FileExistsError):
                release.prepare(d / "release", "4.8.6", archive, checksum)

    def test_release_rejects_mismatch_unsafe_or_incomplete_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)
            archive = d / "fixture.tar.gz"
            checksum = self.write_release_fixture(archive)
            for version, digest in (("0.0.0.dev1", checksum), ("v4.8.6", checksum),
                                    ("4.8.6; bad", checksum), ("4.8.7", checksum),
                                    ("4.8.6", "0" * 64)):
                with self.assertRaises(ValueError):
                    release.prepare(d / "out", version, archive, digest)
                self.assertFalse((d / "out").exists())
            for kwargs in ({"missing": prepare.FILES[0]}, {"modified": prepare.FILES[0]}):
                checksum = self.write_release_fixture(archive, **kwargs)
                with self.assertRaises(ValueError):
                    release.prepare(d / "out", "4.8.6", archive, checksum)
                self.assertFalse((d / "out").exists())
            for extra in (tarfile.TarInfo("awtarchy-4.8.6/../escape"),
                          tarfile.TarInfo("awtarchy-4.8.6/" + prepare.FILES[0])):
                checksum = self.write_release_fixture(archive, extra=extra)
                with self.assertRaises(ValueError):
                    release.prepare(d / "out", "4.8.6", archive, checksum)
                self.assertFalse((d / "out").exists())
            link = tarfile.TarInfo("awtarchy-4.8.6/unsafe-link")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            checksum = self.write_release_fixture(archive, extra=link)
            with self.assertRaises(ValueError):
                release.prepare(d / "out", "4.8.6", archive, checksum)
            self.assertFalse((d / "out").exists())

    def test_versioned_source_is_reproducible_and_exact(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Path(directory)
            archives = [prepare.prepare(d / name, "0.0.0.dev1") for name in ("first", "second")]
            self.assertEqual(archives[0].read_bytes(), archives[1].read_bytes())
            recipe = (archives[0].parent / "PKGBUILD").read_text()
            self.assertIn(hashlib.sha256(archives[0].read_bytes()).hexdigest(), recipe)
            self.assertNotIn("@VERSION@", recipe)
            self.assertNotIn("SKIP", recipe)
            self.assertNotIn("sudo ", recipe)
            self.assertNotIn("install=", recipe)
            self.assertNotIn("/home/", recipe)
            self.assertNotIn("/usr/local/", recipe)
            self.assertNotIn("awtarchy-install.sh", recipe)
            subprocess.run(["bash", "-n", str(archives[0].parent / "PKGBUILD")], check=True)
            with tarfile.open(archives[0], "r:gz") as tar:
                prefix = "awtarchy-0.0.0.dev1/"
                self.assertEqual(set(tar.getnames()), {prefix + s for s in prepare.FILES})
                for name in prepare.FILES:
                    member = tar.getmember(prefix + name)
                    self.assertTrue(member.isfile())
                    self.assertEqual(tar.extractfile(member).read(), (ROOT / name).read_bytes())
            # Exercise the actual PKGBUILD package() against a disposable
            # staging root, even on a host without makepkg/pacman.
            source_root = d / "src"
            source_root.mkdir()
            with tarfile.open(archives[0], "r:gz") as tar:
                for relative in prepare.FILES:
                    entry = prefix + relative
                    destination = source_root / entry
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(tar.extractfile(entry).read())
            package_root = d / "pkg"
            package_root.mkdir()
            subprocess.run(["bash", "-ec", 'source "$1"; srcdir="$2"; pkgdir="$3"; package',
                            "bash", str(archives[0].parent / "PKGBUILD"),
                            str(source_root), str(package_root)], check=True)
            expected = {
                "usr/bin/awtarchy", "usr/bin/awtarchy-aur",
                "usr/lib/awtarchy/standalone.py", "usr/lib/awtarchy/awtarchy-vaur.py",
                "usr/lib/awtarchy/standalone-version",
                "usr/lib/awtarchy/menu.sh", "usr/lib/awtarchy/menu-ui.sh",
                "usr/share/licenses/awtarchy/LICENSE", "usr/share/doc/awtarchy/AUR_PACKAGING.md",
                "usr/share/applications/awtarchy-aur.desktop",
            }
            self.assertEqual({str(p.relative_to(package_root)) for p in package_root.rglob("*")
                              if p.is_file() or p.is_symlink()}, expected)
            self.assertEqual((package_root / "usr/bin/awtarchy").readlink(), Path("awtarchy-aur"))
            self.assertEqual((package_root / "usr/bin/awtarchy-aur").resolve(),
                             package_root / "usr/lib/awtarchy/standalone.py")
            desktop = (package_root / "usr/share/applications/awtarchy-aur.desktop").read_text()
            self.assertIn("Name=Awtarchy (AUR)\n", desktop)
            self.assertIn("Exec=/usr/bin/awtarchy-aur\n", desktop)
            self.assertNotIn("awtarchy-standalone", desktop)
            for command in ("awtarchy", "awtarchy-aur"):
                launched = subprocess.check_output([str(package_root / "usr/bin" / command), "--version"],
                                                   text=True).strip()
                self.assertEqual(launched, "Awtarchy 0.0.0.dev1-1")
            # Let an unprivileged child traverse the disposable staging root.
            d.chmod(0o755)
            subprocess.run(["bash", "-n", str(package_root / "usr/lib/awtarchy/menu-ui.sh")], check=True)
            self.exercise_menu(package_root / "usr/bin/awtarchy", d / "desktop-home")
            self.exercise_menu(package_root / "usr/bin/awtarchy-aur", d / "explicit-aur-home",
                               "managed", package_menu=True)
            self.exercise_handoff(package_root / "usr/bin/awtarchy-aur", d / "explicit-aur-home")
            self.exercise_handoff(package_root / "usr/bin/awtarchy", d / "explicit-aur-home")
            self.exercise_handoff(package_root / "usr/bin/awtarchy-aur", d / "explicit-aur-home",
                                  ("desktop",), expected="managed compositor")
            self.exercise_menu(package_root / "usr/bin/awtarchy-aur", d / "recursive-home",
                               "managed", recursive=True)
            self.exercise_menu(package_root / "usr/bin/awtarchy", d / "clean-home", "absent")
            # With the overlay first on PATH, the explicit package alias
            # still resolves to the package; explicit version remains package-owned.
            home = d / "explicit-aur-home"
            env = {"HOME": str(home), "PATH": f"{home / '.local/bin'}:{package_root / 'usr/bin'}:/usr/bin:/bin"}
            found = subprocess.check_output(["/usr/bin/bash", "-c",
                                             "command -v awtarchy; command -v awtarchy-aur"],
                                            env=env, text=True).splitlines()
            self.assertEqual(found, [str(home / ".local/bin/awtarchy"),
                                     str(package_root / "usr/bin/awtarchy-aur")])
            self.assertEqual(subprocess.check_output(["awtarchy-aur", "--version"],
                                                     env=env, text=True).strip(),
                             "Awtarchy 0.0.0.dev1-1")
            self.assertFalse((home / "unexpected-managed-launch").exists())
            with self.assertRaises(FileExistsError):
                prepare.prepare(d / "first", "0.0.0.dev1")
            with self.assertRaises(ValueError):
                prepare.prepare(d / "release", "4.8.6")
            self.assertFalse((d / "release").exists())
            with self.assertRaises(ValueError):
                prepare.prepare(d / "injected", "0.0.0.dev1; touch bad")


if __name__ == "__main__":
    unittest.main()
