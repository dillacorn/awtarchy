#!/usr/bin/env python3
import fcntl
import importlib.util
import os
from pathlib import Path
import pty
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
TUI_PATH = ROOT / "config/hypr/scripts/awtarchy-polkit-agent/tui.py"
MODULE_NAME = "awtarchy_polkit_tui"

spec = importlib.util.spec_from_file_location(MODULE_NAME, TUI_PATH)
if spec is None or spec.loader is None:
    raise SystemExit("could not load terminal TUI module")
module = importlib.util.module_from_spec(spec)
sys.modules[MODULE_NAME] = module
spec.loader.exec_module(module)


def test_sgr_mouse_press_release() -> None:
    press = module.parse_sgr_mouse(b"\x1b[<0;43;16M")
    release = module.parse_sgr_mouse(b"\x1b[<0;43;16m")

    assert press == (0, 43, 16, False), press
    assert release == (0, 43, 16, True), release


def test_sgr_mouse_rejects_invalid_input() -> None:
    assert module.parse_sgr_mouse(b"not-mouse") is None
    assert module.parse_sgr_mouse(b"\x1b[<0;43M") is None
    assert module.parse_sgr_mouse(b"\x1b[<x;43;16M") is None


def test_input_parser_keeps_split_sgr_event() -> None:
    parser = module.InputParser()
    assert parser.feed(b"\x1b[<0;43") == []
    events = parser.feed(b";16M")
    assert len(events) == 1
    event = events[0]
    assert event.kind == "mouse"
    assert event.mouse == (0, 43, 16, False)


def test_input_parser_keyboard_controls() -> None:
    parser = module.InputParser()
    events = parser.feed(b"\t\r\x1b[Z\x7f")
    assert [event.kind for event in events] == ["tab", "enter", "backtab", "backspace"]


def test_input_parser_password_text() -> None:
    parser = module.InputParser()
    events = parser.feed(b"abc123")
    assert [event.kind for event in events] == ["text"] * 6
    assert b"".join(event.data for event in events) == b"abc123"


def _make_state_only_ui() -> module.TerminalUI:
    ui = module.TerminalUI.__new__(module.TerminalUI)
    ui.visible = False
    ui.password_row = 0
    ui._response = bytearray()
    return ui


def test_sanitize_display_text_strips_terminal_control_sequences() -> None:
    sanitize = module.sanitize_display_text
    assert sanitize("plain text") == "plain text"
    assert sanitize("unicode: äöü 日本語 emoji: 🎉") == "unicode: äöü 日本語 emoji: 🎉"
    # Stripping the ESC introducer (and BEL terminator) makes the sequence
    # inert: any printable residue renders as literal text, never as an
    # escape. The security invariant is "no control/format characters".
    assert sanitize("\x1b[2Jscreen\x1b[1;1H") == "[2Jscreen[1;1H"
    assert sanitize("\x1b]52;c;clipboard-payload\x07done") == "]52;c;clipboard-payloaddone"
    assert sanitize("\x00abc\x7f") == "abc"
    assert sanitize("\u202eoverride\u202c") == "override"
    assert sanitize("\u200bzwsp\u00adshy") == "zwspshy"
    assert sanitize("") == ""

    hostile = "\x1b[2J\x1b]52;c;x\x07\u202e\u200b\x00\x1f\x7f\x9b"
    cleaned = sanitize(hostile)
    assert all(
        unicodedata.category(char) not in module._STRIP_DISPLAY_CATEGORIES
        for char in cleaned
    )
    assert "\x1b" not in cleaned and "\x07" not in cleaned


def test_setters_strip_backend_control_characters() -> None:
    ui = _make_state_only_ui()
    ui.set_status("ok\x1b[2Jstatus")
    assert ui.status == "ok[2Jstatus"
    assert "\x1b" not in ui.status
    ui.set_error("fail\x1b]52;c;x\x07")
    assert ui.status == "fail]52;c;x"
    assert "\x1b" not in ui.status and "\x07" not in ui.status
    ui.set_prompt("Pass\x1b[1;1Hword:", False)
    assert "\x1b" not in ui.prompt

    # Fully control-character strings reduce to the safe defaults.
    ui.set_status("\x00\x1b\x7f")
    assert ui.status == ""
    ui.set_error("\x00\x1b")
    assert ui.status == "Authentication failed."
    ui.set_prompt("\x1b", False)
    assert ui.prompt == "Password:"


def test_show_request_sanitizes_backend_strings_and_preserves_identity_order() -> None:
    ui = _make_state_only_ui()
    ui._present_window = lambda: None
    ui._enter_raw = lambda: None
    ui.render = lambda: None
    ui.show_request(
        action_id="org\x1b[2J.evil",
        message="Msg\x1b]52;c;payload\x07",
        vendor="Vend\x1b[1;1Hor",
        description="Desc\u202e",
        identities=["user\x00one", "", "user\u200btwo"],
        identity_index=5,
    )
    assert ui.action_id == "org[2J.evil"
    assert ui.message == "Msg]52;c;payload"
    assert ui.vendor == "Vend[1;1Hor"
    assert ui.description == "Desc"
    for stored in (ui.action_id, ui.message, ui.vendor, ui.description, *ui.identities):
        assert "\x1b" not in stored and "\x07" not in stored and "\u202e" not in stored
    # Identity list length/order must stay aligned with the backend index.
    assert ui.identities == ["userone", "", "usertwo"]
    assert ui.identity_index == 2


def _fake_systemd_cat(directory: Path, capture: Path) -> Path:
    """Capturable stand-in for systemd-cat: appends stdin to `capture`."""
    fake = directory / "systemd-cat"
    fake.write_text(f'#!/usr/bin/env bash\ncat >> "{capture}"\n', encoding="utf-8")
    fake.chmod(0o755)
    return fake


def _write_tui_wrapper(directory: Path, *, patch_placement: bool,
                       journal_cat: Path | None) -> Path:
    """Run the real tui.py main() with narrow test doubles.

    Placement needs a live compositor and the journal helper needs a real
    journal sink; neither is what the #85 signal/raw-mode contract is
    about, so both are stubbed while the terminal handling stays real.
    """
    wrapper = directory / "tui-wrapper.py"
    lines = [
        "import importlib.util, sys",
        f"spec = importlib.util.spec_from_file_location('tui', {str(TUI_PATH)!r})",
        "module = importlib.util.module_from_spec(spec)",
        "sys.modules['tui'] = module",
        "spec.loader.exec_module(module)",
    ]
    if patch_placement:
        lines.append("module.TerminalUI._present_window = lambda self: None")
    if journal_cat is not None:
        lines.append(f"module.SYSTEMD_CAT = {str(journal_cat)!r}")
    lines.append("raise SystemExit(module.main())")
    wrapper.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return wrapper


def test_journal_message_delivers_without_value_error() -> None:
    # #85/#81: subprocess.run rejects input= together with stdin=, so the
    # journal helper raised ValueError inside the error handler itself and
    # every frontend failure tracebacked into the auth buffer. The helper
    # must deliver the message over stdin and never raise.
    with tempfile.TemporaryDirectory(prefix="awtarchy-polkit-tui-") as temporary:
        root = Path(temporary)
        capture = root / "journal-capture"
        fake = _fake_systemd_cat(root, capture)
        original = module.SYSTEMD_CAT
        module.SYSTEMD_CAT = str(fake)
        try:
            module.journal_message("err", "probe message")
        finally:
            module.SYSTEMD_CAT = original
        assert capture.read_text(encoding="utf-8") == "probe message\n"


def test_frontend_failure_path_exits_cleanly_without_traceback() -> None:
    # The error path must journal the failure, exit 78, and keep the
    # authentication buffer free of Python tracebacks.
    with tempfile.TemporaryDirectory(prefix="awtarchy-polkit-tui-") as temporary:
        root = Path(temporary)
        capture = root / "journal-capture"
        fake = _fake_systemd_cat(root, capture)
        wrapper = _write_tui_wrapper(root, patch_placement=False,
                                     journal_cat=fake)
        result = subprocess.run(
            [sys.executable, str(wrapper), "--ipc-fd", "2"],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 78, (result.returncode, result.stderr)
        assert "Traceback" not in result.stderr, result.stderr
        assert capture.exists(), "failure path must journal the error"
        assert "transient frontend failed" in capture.read_text(encoding="utf-8")


def test_ctrl_c_takes_graceful_cancel_path() -> None:
    # #85: with ISIG left enabled in raw mode, Ctrl+C generated SIGINT
    # instead of reaching the parser's 0x03 -> escape -> cancel path: an
    # uncaught KeyboardInterrupt traceback hit the auth buffer and the
    # window died abruptly. The byte must now cancel gracefully, exit
    # cleanly, and leave the terminal buffer traceback-free.
    with tempfile.TemporaryDirectory(prefix="awtarchy-polkit-tui-") as temporary:
        root = Path(temporary)
        capture = root / "journal-capture"
        fake = _fake_systemd_cat(root, capture)
        wrapper = _write_tui_wrapper(root, patch_placement=True,
                                     journal_cat=fake)
        master, slave = pty.openpty()
        # The renderer refuses to draw the request UI below 64x20 cells.
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
        backend_fd, frontend_sock = socket.socketpair(socket.AF_UNIX,
                                                      socket.SOCK_SEQPACKET)
        # The real launcher inherits the socket with pass_fds; here the raw
        # fd must survive fork+execve, so release ownership and clear CLOEXEC.
        frontend_fileno = frontend_sock.detach()
        fd_flags = fcntl.fcntl(frontend_fileno, fcntl.F_GETFD)
        fcntl.fcntl(frontend_fileno, fcntl.F_SETFD,
                    fd_flags & ~fcntl.FD_CLOEXEC)
        child_env = {**os.environ, "TERM": "xterm-256color"}
        pid = os.fork()
        if pid == 0:
            os.close(backend_fd.fileno())
            os.close(master)
            try:
                os.setsid()
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
                os.dup2(slave, 0)
                os.dup2(slave, 1)
                os.dup2(slave, 2)
                if slave > 2:
                    os.close(slave)
                os.execve(sys.executable,
                          [sys.executable, str(wrapper),
                           "--ipc-fd", str(frontend_fileno)],
                          child_env)
            except BaseException:
                os._exit(127)
        os.close(frontend_fileno)
        os.close(slave)
        backend_fd.setblocking(False)
        try:
            module.send_packet(backend_fd, {
                "type": "show-request",
                "action_id": "org.freedesktop.test",
                "message": "Test authentication",
                "vendor": "Test",
                "description": "Test",
                "identities": ["tester"],
                "identity_index": 0,
            })
            output = b""
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and b"Password:" not in output:
                ready, _, _ = select.select([master], [], [], 0.2)
                if not ready:
                    continue
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                output += chunk
            assert b"Password:" in output, (
                "frontend never rendered the request",
                output[-400:],
                capture.read_text(encoding="utf-8") if capture.exists() else "",
            )
            os.write(master, b"\x03")
            cancel = None
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and cancel is None:
                ready, _, _ = select.select([backend_fd], [], [], 0.2)
                if not ready:
                    continue
                try:
                    packet = module.recv_packet(backend_fd)
                except (EOFError, OSError):
                    break
                if packet.get("type") == "cancel":
                    cancel = packet
            assert cancel is not None, (
                "Ctrl+C must reach the parser and cancel gracefully",
                output[-400:],
            )
            # The backend closes the request after cancelling.
            module.send_packet(backend_fd, {"type": "close"})
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], 0.2)
                if not ready:
                    continue
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                output += chunk
            status = None
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                reaped, status = os.waitpid(pid, os.WNOHANG)
                if reaped:
                    break
                time.sleep(0.05)
            if status is None:
                os.kill(pid, signal.SIGKILL)
                _reaped, status = os.waitpid(pid, 0)
            assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0, (
                "frontend must exit cleanly after cancel",
                status,
                capture.read_text(encoding="utf-8") if capture.exists() else "",
            )
            assert b"Traceback" not in output
            assert b"KeyboardInterrupt" not in output
            assert not capture.exists(), (
                "graceful cancel must not take the failure/journal path",
                capture.read_text(encoding="utf-8") if capture.exists() else "",
            )
        finally:
            backend_fd.close()
            try:
                os.close(master)
            except OSError:
                pass
            try:
                reaped, _status = os.waitpid(pid, os.WNOHANG)
                if reaped == 0:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
            except (ChildProcessError, ProcessLookupError):
                pass


if __name__ == "__main__":
    test_sgr_mouse_press_release()
    test_sgr_mouse_rejects_invalid_input()
    test_input_parser_keeps_split_sgr_event()
    test_input_parser_keyboard_controls()
    test_input_parser_password_text()
    test_sanitize_display_text_strips_terminal_control_sequences()
    test_setters_strip_backend_control_characters()
    test_show_request_sanitizes_backend_strings_and_preserves_identity_order()
    test_journal_message_delivers_without_value_error()
    test_frontend_failure_path_exits_cleanly_without_traceback()
    test_ctrl_c_takes_graceful_cancel_path()
    print("terminal Polkit TUI parser tests passed")
