#!/usr/bin/env python3
"""Transient terminal frontend for Awtarchy's PolicyKit authentication agent."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
import re
import selectors
import socket
import subprocess
import termios
import textwrap
import time
import unicodedata
from typing import Callable, Optional

APP_ID = "awtarchy-polkit-agent"
WINDOW_WIDTH = 900
WINDOW_HEIGHT = 520
HYPRCTL = "/usr/bin/hyprctl"
SWAYMSG = "/usr/bin/swaymsg"
UMBRIEL = "/usr/bin/umbriel"
SYSTEMD_CAT = "/usr/bin/systemd-cat"
MAX_PACKET_BYTES = 65536
SPINNER_INTERVAL = 0.09

ESC = b"\x1b"
ALT_ENTER = b"\x1b[?1049h\x1b[2J\x1b[H\x1b[?25l"
ALT_LEAVE = b"\x1b[?25h\x1b[0m\x1b[?1049l"
MOUSE_ENABLE = b"\x1b[?1000h\x1b[?1006h"
MOUSE_DISABLE = b"\x1b[?1000l\x1b[?1006l"
NORMAL_CLEAR = b"\x1b[3J\x1b[2J\x1b[H"
SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

C_RESET = "\x1b[0m"
C_BOLD = "\x1b[1m"
C_DIM = "\x1b[2m"
C_ACCENT = "\x1b[1;35m"
C_GREEN = "\x1b[1;32m"
C_RED = "\x1b[1;31m"
C_YELLOW = "\x1b[1;33m"
C_REVERSE = "\x1b[7m"

_SGR_MOUSE = re.compile(rb"^\x1b\[<(\d+);(\d+);(\d+)([Mm])$")
_SGR_MOUSE_PREFIX = re.compile(rb"^\x1b\[<[0-9;]*$")


class ProtocolError(RuntimeError):
    """Malformed or unsafe frontend/backend IPC packet."""


def spinner_text(index: int) -> str:
    return f"Authenticating {SPINNER_FRAMES[index % len(SPINNER_FRAMES)]}"


# Backend-provided strings (polkit messages, vendor/description metadata,
# identity labels, prompts, status text) must never carry terminal control or
# Unicode format characters into the authentication window: an injected CSI/
# OSC sequence could spoof prompts or write to the clipboard via OSC 52.
_STRIP_DISPLAY_CATEGORIES = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))


def sanitize_display_text(value: str) -> str:
    """Remove control, format, surrogate, private-use and unassigned
    characters (plus line/paragraph separators) from display text."""
    if not value:
        return ""
    return "".join(
        char for char in value
        if unicodedata.category(char) not in _STRIP_DISPLAY_CATEGORIES
    )


def send_packet(sock: socket.socket, payload: dict) -> None:
    """Send one bounded JSON object over an AF_UNIX SOCK_SEQPACKET socket."""
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
        raise ProtocolError("IPC packet must be a typed object")
    try:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ProtocolError("IPC packet is not JSON serializable") from exc
    if not data or len(data) > MAX_PACKET_BYTES:
        raise ProtocolError("IPC packet exceeds maximum size")
    sent = sock.send(data)
    if sent != len(data):
        raise ProtocolError("IPC packet was not sent atomically")


def recv_packet(sock: socket.socket) -> dict:
    """Receive one bounded JSON object from an AF_UNIX SOCK_SEQPACKET socket."""
    data, _ancillary, flags, _address = sock.recvmsg(MAX_PACKET_BYTES)
    if not data:
        raise EOFError("IPC peer closed")
    if flags & socket.MSG_TRUNC:
        raise ProtocolError("IPC packet exceeds maximum size")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError("IPC packet is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
        raise ProtocolError("IPC packet must be a typed object")
    return payload


def journal_message(priority: str, message: str) -> None:
    """Write non-secret transient-frontend diagnostics to the user journal."""
    try:
        subprocess.run(
            [SYSTEMD_CAT, "--identifier=awtarchy-polkit-agent-tui", f"--priority={priority}"],
            input=f"{message}\n",
            text=True,
            # No stdin=DEVNULL here: passing both it and input= makes
            # subprocess.run raise ValueError, which the guard below does
            # not catch and would print a traceback into the auth buffer.
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"},
            timeout=2.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass


@dataclass(frozen=True)
class InputEvent:
    kind: str
    data: bytes = b""
    mouse: Optional[tuple[int, int, int, bool]] = None


def parse_sgr_mouse(data: bytes) -> Optional[tuple[int, int, int, bool]]:
    """Parse xterm SGR mouse input as (button, x, y, release)."""
    match = _SGR_MOUSE.fullmatch(data)
    if match is None:
        return None
    button = int(match.group(1))
    x = int(match.group(2))
    y = int(match.group(3))
    release = match.group(4) == b"m"
    return button, x, y, release


class InputParser:
    """Incremental parser for keyboard and xterm SGR mouse input."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[InputEvent]:
        if data:
            self._buffer.extend(data)
        events: list[InputEvent] = []

        while self._buffer:
            buf = bytes(self._buffer)

            if buf.startswith(b"\x1b[<"):
                end = None
                for index, value in enumerate(self._buffer):
                    if index >= 3 and value in (ord("M"), ord("m")):
                        end = index + 1
                        break
                if end is None:
                    if _SGR_MOUSE_PREFIX.match(buf):
                        break
                    del self._buffer[0]
                    events.append(InputEvent("escape"))
                    continue
                sequence = bytes(self._buffer[:end])
                parsed = parse_sgr_mouse(sequence)
                if parsed is not None:
                    del self._buffer[:end]
                    events.append(InputEvent("mouse", mouse=parsed))
                    continue
                del self._buffer[0]
                events.append(InputEvent("escape"))
                continue

            known = (
                (b"\x1b[Z", "backtab"),
                (b"\x1b[A", "up"),
                (b"\x1b[B", "down"),
                (b"\x1b[C", "right"),
                (b"\x1b[D", "left"),
            )
            matched = False
            for sequence, kind in known:
                if buf.startswith(sequence):
                    del self._buffer[: len(sequence)]
                    events.append(InputEvent(kind))
                    matched = True
                    break
                if sequence.startswith(buf):
                    return events
            if matched:
                continue

            first = self._buffer[0]
            if first == 0x1B:
                if len(self._buffer) == 1:
                    break
                del self._buffer[0]
                events.append(InputEvent("escape"))
            elif first == 0x09:
                del self._buffer[0]
                events.append(InputEvent("tab"))
            elif first in (0x0A, 0x0D):
                del self._buffer[0]
                events.append(InputEvent("enter"))
            elif first in (0x08, 0x7F):
                del self._buffer[0]
                events.append(InputEvent("backspace"))
            elif first in (0x03, 0x04):
                del self._buffer[0]
                events.append(InputEvent("escape"))
            else:
                del self._buffer[0]
                events.append(InputEvent("text", data=bytes((first,))))

        return events

    def flush_escape(self) -> list[InputEvent]:
        if self._buffer == bytearray(b"\x1b"):
            self._buffer.clear()
            return [InputEvent("escape")]
        return []


class TerminalUI:
    """Terminal authentication UI plus exact-window compositor control."""

    def __init__(
        self,
        on_submit: Callable[[str], None],
        on_cancel: Callable[[], None],
        on_identity_cycle: Callable[[int], None],
    ) -> None:
        self.on_submit = on_submit
        self.on_cancel = on_cancel
        self.on_identity_cycle = on_identity_cycle
        self.tty_fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
        self._saved_termios = termios.tcgetattr(self.tty_fd)
        self.parser = InputParser()
        self.visible = False
        self.raw_active = False
        self.focus = 0
        self.details_expanded = False
        self.action_id = ""
        self.message = "Authentication is required."
        self.vendor = "Unavailable"
        self.description = "Unavailable"
        self.identities: list[str] = []
        self.identity_index = 0
        self.prompt = "Password:"
        self.echo_on = False
        self.status = ""
        self.status_error = False
        self.authenticating = False
        self.spinner_index = 0
        self._response = bytearray()
        self.password_row = 0
        self.status_row = 0
        self.details_row = 0
        self.identity_row = 0
        self.button_row = 0
        self.cancel_x1 = self.cancel_x2 = 0
        self.auth_x1 = self.auth_x2 = 0
        self._last_workspace = "1"

    def close(self) -> None:
        try:
            self.hide()
        finally:
            try:
                termios.tcsetattr(self.tty_fd, termios.TCSANOW, self._saved_termios)
            except termios.error:
                pass
            os.close(self.tty_fd)

    def _write(self, data: bytes | str) -> None:
        payload = data.encode("utf-8", "replace") if isinstance(data, str) else data
        os.write(self.tty_fd, payload)

    def _enter_raw(self) -> None:
        if self.raw_active:
            return
        attrs = termios.tcgetattr(self.tty_fd)
        # Clear ISIG alongside ECHO/ICANON: the input parser maps Ctrl+C
        # (0x03) to the graceful escape/cancel path, but with ISIG on the
        # line discipline delivers SIGINT instead of the byte, raising an
        # uncaught KeyboardInterrupt and printing a traceback into the
        # authentication buffer. Clearing ISIG also disables Ctrl+Z and
        # Ctrl+\ for this dedicated transient window, which is intended:
        # stray keys must not suspend or kill the authentication frontend.
        # The saved termios is restored on close.
        attrs[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG)
        attrs[6][termios.VMIN] = 1
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.tty_fd, termios.TCSANOW, attrs)
        self._write(ALT_ENTER + MOUSE_ENABLE)
        self.raw_active = True

    def _leave_raw(self) -> None:
        if not self.raw_active:
            return
        self._write(MOUSE_DISABLE + ALT_LEAVE + NORMAL_CLEAR)
        termios.tcsetattr(self.tty_fd, termios.TCSANOW, self._saved_termios)
        self.raw_active = False

    def _hypr(self, *args: str, capture: bool = False) -> str:
        result = subprocess.run(
            [HYPRCTL, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            timeout=2.0,
        )
        if result.returncode != 0:
            raise RuntimeError(f"hyprctl failed: {' '.join(args)}")
        return result.stdout if capture else ""

    def _window(self) -> Optional[dict]:
        try:
            clients = json.loads(self._hypr("-j", "clients", capture=True))
        except (RuntimeError, json.JSONDecodeError):
            return None
        matches = []
        for client in clients if isinstance(clients, list) else []:
            if not isinstance(client, dict) or not client.get("mapped", True):
                continue
            identities = {
                str(client.get("class") or ""),
                str(client.get("initialClass") or ""),
                str(client.get("title") or ""),
                str(client.get("initialTitle") or ""),
            }
            if APP_ID not in identities:
                continue
            address = str(client.get("address") or "")
            if re.fullmatch(r"0x[0-9a-fA-F]+", address):
                matches.append(client)
        if not matches:
            return None
        matches.sort(key=lambda item: int(item.get("focusHistoryID", 999999)))
        return matches[0]

    def _wait_for_window(self) -> None:
        for _ in range(50):
            if self._window() is not None:
                return
            time.sleep(0.04)
        raise RuntimeError("Awtarchy PolicyKit terminal window did not appear")

    def _active_workspace(self) -> str:
        try:
            payload = json.loads(self._hypr("-j", "activeworkspace", capture=True))
        except (RuntimeError, json.JSONDecodeError):
            return self._last_workspace
        name = str(payload.get("name") or "") if isinstance(payload, dict) else ""
        if name and not name.startswith("special:"):
            self._last_workspace = name
        return self._last_workspace

    @staticmethod
    def _lua_string(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\r", "\\r")
        )

    def _move_window(self, workspace: str, focus: bool) -> None:
        client = self._window()
        if client is None:
            raise RuntimeError("Awtarchy PolicyKit terminal window not found")
        address = str(client["address"])
        selector = self._lua_string(f"address:{address}")
        workspace_value = self._lua_string(workspace)
        commands = [
            f'local w="{selector}"',
            f'local workspace="{workspace_value}"',
            'hl.dispatch(hl.dsp.window.move({ workspace = workspace, follow = false, window = w }))',
        ]
        if focus:
            commands.extend(
                [
                    'hl.dispatch(hl.dsp.window.float({ action = "enable", window = w }))',
                    f'hl.dispatch(hl.dsp.window.resize({{ x = {WINDOW_WIDTH}, y = {WINDOW_HEIGHT}, relative = false, window = w }}))',
                    'hl.dispatch(hl.dsp.window.center({ window = w }))',
                    'hl.dispatch(hl.dsp.focus({ window = w }))',
                ]
            )
        self._hypr("eval", "; ".join(commands))

    @staticmethod
    def _native_json(binary: str, *args: str):
        result = subprocess.run(
            [binary, *args], stdin=subprocess.DEVNULL, capture_output=True,
            text=True, check=True, timeout=2.0,
        )
        return json.loads(result.stdout)

    @staticmethod
    def _sway_matches(tree: dict) -> list[int]:
        pending = [tree]
        matches = []
        while pending:
            node = pending.pop()
            if not isinstance(node, dict):
                continue
            if node.get("app_id") == APP_ID:
                identity = node.get("id")
                if type(identity) is int and identity > 0:
                    matches.append(identity)
            pending.extend(node.get("nodes") or [])
            pending.extend(node.get("floating_nodes") or [])
        return matches

    @staticmethod
    def _umbriel_matches(rows: list) -> list[dict]:
        if not isinstance(rows, list):
            raise RuntimeError("invalid Umbriel window list")
        return [row for row in rows if isinstance(row, dict)
                and row.get("app_id") == APP_ID
                and isinstance(row.get("id"), str)
                and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", row["id"])]

    def _present_native_window(self, desktop: str) -> None:
        # Never act on an arbitrary focused client or an ambiguous app identity.
        for _ in range(50):
            if desktop == "sway":
                matches = self._sway_matches(self._native_json(SWAYMSG, "-r", "-t", "get_tree"))
            elif desktop == "umbriel":
                matches = self._umbriel_matches(self._native_json(UMBRIEL, "windows", "--json"))
            else:
                raise RuntimeError("unsupported authentication compositor")
            if len(matches) > 1:
                raise RuntimeError("ambiguous authentication window identity")
            if matches:
                break
            time.sleep(0.04)
        else:
            raise RuntimeError("Awtarchy PolicyKit terminal window did not appear")

        if desktop == "sway":
            selector = f"[con_id={matches[0]}]"
            for command in ("floating enable", f"resize set {WINDOW_WIDTH} px {WINDOW_HEIGHT} px",
                            "move position center", "focus"):
                reply = self._native_json(SWAYMSG, "-r", f"{selector} {command}")
                if not isinstance(reply, list) or not reply or not all(
                        isinstance(item, dict) and item.get("success") is True for item in reply):
                    raise RuntimeError("Sway rejected authentication window placement")
        else:
            row = matches[0]
            identity = row["id"]
            if row.get("floating") is not True:
                # The managed native rule should already float this window.
                # If it is absent, refuse to resize or focus an unverified tile.
                raise RuntimeError("Umbriel authentication window is not floating")
            for args in (("window-move-to", "center", "0", "0", "--window", identity),
                         ("window-focus", identity)):
                subprocess.run([UMBRIEL, "msg", *args], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               check=True, timeout=2.0)

    def _present_window(self) -> None:
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "Hyprland").casefold()
        if desktop == "hyprland":
            self._wait_for_window()
            workspace = self._active_workspace()
            self._move_window(workspace, focus=True)
        else:
            self._present_native_window(desktop)

    def show_request(
        self,
        *,
        action_id: str,
        message: str,
        vendor: str,
        description: str,
        identities: list[str],
        identity_index: int,
    ) -> None:
        self.clear_secret()
        self.action_id = sanitize_display_text(action_id)
        self.message = sanitize_display_text(message) or "Authentication is required."
        self.vendor = sanitize_display_text(vendor) or "Unavailable"
        self.description = sanitize_display_text(description) or "Unavailable"
        self.identities = [sanitize_display_text(item) for item in identities]
        self.identity_index = max(0, min(identity_index, max(0, len(self.identities) - 1)))
        self.prompt = "Password:"
        self.echo_on = False
        self.status = ""
        self.status_error = False
        self.authenticating = False
        self.spinner_index = 0
        self.focus = 0
        self.details_expanded = False
        self._present_window()
        self._enter_raw()
        self.visible = True
        self.render()

    def hide(self) -> None:
        self.clear_secret()
        self.authenticating = False
        self.spinner_index = 0
        self.visible = False
        self._leave_raw()

    def set_prompt(self, prompt: str, echo_on: bool) -> None:
        self.clear_secret()
        self.prompt = sanitize_display_text(prompt or "Password:").strip() or "Password:"
        self.echo_on = bool(echo_on)
        if not self.authenticating:
            self.status = ""
            self.status_error = False
        self.focus = 0
        if self.visible:
            self.render()

    def set_status(self, message: str) -> None:
        self.authenticating = False
        self.spinner_index = 0
        self.status = sanitize_display_text(message)
        self.status_error = False
        if self.visible:
            self.render()

    def set_error(self, message: str) -> None:
        self.clear_secret()
        self.authenticating = False
        self.spinner_index = 0
        self.status = sanitize_display_text(message) or "Authentication failed."
        self.status_error = True
        self.focus = 0
        if self.visible:
            self.render()

    def set_authenticating(self, active: bool) -> None:
        active = bool(active)
        if active:
            self.clear_secret()
            self.authenticating = True
            self.spinner_index = 0
            self.status = spinner_text(0)
            self.status_error = False
            self.focus = 2
        else:
            self.authenticating = False
            self.spinner_index = 0
            if self.status.startswith("Authenticating "):
                self.status = ""
                self.status_error = False
        if self.visible:
            self.render()

    def advance_spinner(self) -> None:
        if not self.authenticating:
            return
        self.spinner_index = (self.spinner_index + 1) % len(SPINNER_FRAMES)
        self.status = spinner_text(self.spinner_index)
        if self.visible:
            self.render_status_only()

    def set_identity_index(self, index: int) -> None:
        if not self.identities:
            self.identity_index = 0
            return
        self.identity_index = index % len(self.identities)
        if self.visible:
            self.render()

    def clear_secret(self) -> None:
        for index in range(len(self._response)):
            self._response[index] = 0
        self._response.clear()
        if self.visible and self.password_row:
            self.render_password_field_only()

    def _columns_lines(self) -> tuple[int, int]:
        try:
            size = os.get_terminal_size(self.tty_fd)
            return size.columns, size.lines
        except OSError:
            return 100, 28

    def _goto(self, row: int, column: int) -> None:
        self._write(f"\x1b[{row};{column}H")

    def _print_at(self, row: int, column: int, text: str) -> None:
        self._goto(row, column)
        self._write(text)

    def _focus(self, index: int, text: str, color: str) -> str:
        if self.focus == index:
            return f"{C_REVERSE}{color}{text}{C_RESET}"
        return f"{color}{text}{C_RESET}"

    def _field_text(self, columns: int) -> str:
        width = 40
        if columns < 72:
            width = 28
        elif columns > 100:
            width = 46
        if self.echo_on:
            shown = bytes(self._response[-width:]).decode("utf-8", "replace")
            shown = shown[-width:]
        else:
            shown = "•" * min(len(self._response), width)
        content = shown + (" " * max(0, width - len(shown)))
        if self.focus == 0:
            return f"{C_REVERSE}[{content}]{C_RESET}"
        return f"[{content}]"

    def render_password_field_only(self) -> None:
        if not self.visible or self.password_row <= 0:
            return
        columns, _ = self._columns_lines()
        label = self.prompt if self.prompt.endswith(":") else f"{self.prompt}:"
        self._print_at(self.password_row, 3, " " * max(1, columns - 4))
        self._print_at(self.password_row, 3, f"{label:<10} {self._field_text(columns)}")

    def render_status_only(self) -> None:
        if not self.visible or self.status_row <= 0:
            return
        columns, _ = self._columns_lines()
        left = 3
        self._print_at(self.status_row, left, " " * max(1, columns - left - 1))
        if self.status:
            color = C_RED if self.status_error else C_YELLOW
            self._print_at(self.status_row, left, f"{color}{self.status}{C_RESET}"[: max(1, columns - left)])

    def render(self) -> None:
        if not self.visible:
            return
        columns, lines = self._columns_lines()
        self._write(b"\x1b[H\x1b[2J")
        if columns < 64 or lines < 20:
            self._print_at(2, 2, f"{C_YELLOW}{C_BOLD}Authentication window is below the minimum terminal cell size.{C_RESET}")
            self._print_at(4, 2, f"Awtarchy will keep the window at {WINDOW_WIDTH}x{WINDOW_HEIGHT}.")
            self._print_at(6, 2, "Esc cancels authentication.")
            return

        left = 3
        row = 2
        self._print_at(row, left, f"{C_ACCENT}{C_BOLD}Authentication Required{C_RESET}")
        row += 2

        wrapped = textwrap.wrap(self.message, width=max(40, columns - 6)) or ["Authentication is required."]
        for line in wrapped[:3]:
            self._print_at(row, left, line)
            row += 1
        row += 1

        self.password_row = row
        label = self.prompt if self.prompt.endswith(":") else f"{self.prompt}:"
        self._print_at(row, left, f"{label:<10} {self._field_text(columns)}")
        row += 2

        self.details_row = row
        marker = "▼ Details:" if self.details_expanded else "▶ Details:"
        self._print_at(row, left, self._focus(1, marker, C_ACCENT))
        row += 1
        self.identity_row = 0

        if self.details_expanded:
            details = [
                ("Action:", self.action_id or "Unavailable"),
                ("Vendor:", self.vendor or "Unavailable"),
                ("Description:", self.description or "Unavailable"),
                ("Identity:", self.identities[self.identity_index] if self.identities else "Unavailable"),
            ]
            for label_text, value in details:
                if label_text == "Identity:":
                    self.identity_row = row
                    if len(self.identities) > 1:
                        value = f"{value}   (Left/Right to change)"
                self._print_at(row, left + 2, f"{C_DIM}{label_text:<13}{C_RESET}{value}"[: max(1, columns - left - 2)])
                row += 1
            row += 1
        else:
            row += 1

        cancel = "[ Cancel ]"
        authenticate = "[ Authenticate ]"
        gap = 6
        total = len(cancel) + gap + len(authenticate)
        start = max(left, (columns - total) // 2 + 1)
        self.button_row = row
        self.cancel_x1 = start
        self.cancel_x2 = start + len(cancel) - 1
        self.auth_x1 = self.cancel_x2 + gap + 1
        self.auth_x2 = self.auth_x1 + len(authenticate) - 1
        self._print_at(row, self.cancel_x1, self._focus(2, cancel, C_RED))
        self._print_at(row, self.auth_x1, self._focus(3, authenticate, C_GREEN))
        row += 2

        self.status_row = row
        if self.status:
            color = C_RED if self.status_error else C_YELLOW
            self._print_at(row, left, f"{color}{self.status}{C_RESET}"[: max(1, columns - left)])
        row += 2
        hint = "Tab/Shift+Tab: move   Enter: activate   Mouse: click   Esc: cancel"
        self._print_at(row, left, f"{C_DIM}{hint}{C_RESET}")

    def read_input(self) -> list[InputEvent]:
        try:
            data = os.read(self.tty_fd, 4096)
        except BlockingIOError:
            return []
        return self.parser.feed(data)

    def flush_pending_input(self) -> None:
        for event in self.parser.flush_escape():
            self.handle_event(event)

    def _submit(self) -> None:
        if self.authenticating:
            return
        if not self._response:
            self.status = "Password not entered."
            self.status_error = False
            self.render()
            return
        raw = bytes(self._response)
        try:
            response = raw.decode("utf-8")
        except UnicodeDecodeError:
            self.set_error("Input is not valid UTF-8.")
            return
        self.clear_secret()
        self.set_authenticating(True)
        self.on_submit(response)
        response = ""

    def handle_event(self, event: InputEvent) -> None:
        if not self.visible:
            return
        if self.authenticating:
            if event.kind == "escape":
                self.on_cancel()
                return
            if event.kind == "mouse" and event.mouse is not None:
                button, x, y, release = event.mouse
                if not release and button == 0 and y == self.button_row and self.cancel_x1 <= x <= self.cancel_x2:
                    self.on_cancel()
            return
        if event.kind == "escape":
            self.on_cancel()
            return
        if event.kind == "tab":
            self.focus = (self.focus + 1) % 4
            self.render()
            return
        if event.kind == "backtab":
            self.focus = (self.focus - 1) % 4
            self.render()
            return
        if event.kind in ("left", "right") and self.focus == 1 and len(self.identities) > 1:
            delta = -1 if event.kind == "left" else 1
            self.on_identity_cycle(delta)
            return
        if event.kind == "backspace" and self.focus == 0:
            if self._response:
                self._response[-1] = 0
                self._response.pop()
                self.render_password_field_only()
            return
        if event.kind == "enter":
            if self.focus == 1:
                self.details_expanded = not self.details_expanded
                self.render()
            elif self.focus == 2:
                self.on_cancel()
            else:
                self._submit()
            return
        if event.kind == "text":
            if self.focus == 0:
                if len(self._response) < 512:
                    self._response.extend(event.data)
                    self.render_password_field_only()
            elif event.data == b" ":
                if self.focus == 1:
                    self.details_expanded = not self.details_expanded
                    self.render()
                elif self.focus == 2:
                    self.on_cancel()
                elif self.focus == 3:
                    self._submit()
            return
        if event.kind != "mouse" or event.mouse is None:
            return
        button, x, y, release = event.mouse
        if release or button != 0:
            return
        if y == self.password_row:
            self.focus = 0
            self.render()
        elif y == self.details_row:
            self.focus = 1
            self.details_expanded = not self.details_expanded
            self.render()
        elif self.identity_row and y == self.identity_row and len(self.identities) > 1:
            self.focus = 1
            self.on_identity_cycle(1)
        elif y == self.button_row and self.cancel_x1 <= x <= self.cancel_x2:
            self.focus = 2
            self.on_cancel()
        elif y == self.button_row and self.auth_x1 <= x <= self.auth_x2:
            self.focus = 3
            self._submit()


def _string(value: object, fallback: str = "") -> str:
    return value if isinstance(value, str) else fallback


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def run_frontend(ipc_fd: int) -> int:
    """Run one short-lived authentication frontend over an inherited socket FD."""
    if ipc_fd < 3:
        raise ProtocolError("invalid inherited IPC descriptor")

    ipc = socket.socket(fileno=ipc_fd)
    if ipc.family != socket.AF_UNIX or ipc.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_SEQPACKET:
        ipc.close()
        raise ProtocolError("inherited IPC descriptor is not an AF_UNIX SOCK_SEQPACKET socket")
    ipc.set_inheritable(False)
    ipc.setblocking(False)

    def frontend_send(payload: dict) -> None:
        send_packet(ipc, payload)

    ui = TerminalUI(
        on_submit=lambda response: frontend_send({"type": "submit", "response": response}),
        on_cancel=lambda: frontend_send({"type": "cancel"}),
        on_identity_cycle=lambda delta: frontend_send({"type": "identity-cycle", "delta": delta}),
    )
    selector = selectors.DefaultSelector()
    selector.register(ipc, selectors.EVENT_READ, "ipc")
    selector.register(ui.tty_fd, selectors.EVENT_READ, "tty")
    next_spinner = time.monotonic() + SPINNER_INTERVAL
    next_escape_flush = time.monotonic() + 0.045

    try:
        while True:
            now = time.monotonic()
            timeout = max(0.0, min(next_spinner, next_escape_flush) - now)
            for key, _mask in selector.select(timeout):
                if key.data == "tty":
                    if ui.visible:
                        for event in ui.read_input():
                            ui.handle_event(event)
                    continue

                while True:
                    try:
                        packet = recv_packet(ipc)
                    except BlockingIOError:
                        break
                    except EOFError:
                        return 0

                    packet_type = packet["type"]
                    if packet_type == "show-request":
                        identities = _string_list(packet.get("identities"))
                        index = packet.get("identity_index", 0)
                        if not isinstance(index, int):
                            raise ProtocolError("invalid identity index")
                        ui.show_request(
                            action_id=_string(packet.get("action_id")),
                            message=_string(packet.get("message"), "Authentication is required."),
                            vendor=_string(packet.get("vendor"), "Unavailable"),
                            description=_string(packet.get("description"), "Unavailable"),
                            identities=identities,
                            identity_index=index,
                        )
                        frontend_send({"type": "ready"})
                    elif packet_type == "prompt":
                        echo_on = packet.get("echo_on", False)
                        if not isinstance(echo_on, bool):
                            raise ProtocolError("invalid prompt echo mode")
                        ui.set_prompt(_string(packet.get("prompt"), "Password:"), echo_on)
                    elif packet_type == "status":
                        ui.set_status(_string(packet.get("message")))
                    elif packet_type == "error":
                        ui.set_error(_string(packet.get("message"), "Authentication failed."))
                    elif packet_type == "identity-index":
                        index = packet.get("index")
                        if not isinstance(index, int):
                            raise ProtocolError("invalid identity index")
                        ui.set_identity_index(index)
                    elif packet_type == "close":
                        return 0
                    else:
                        raise ProtocolError("unsupported backend packet type")

            now = time.monotonic()
            if now >= next_escape_flush:
                if ui.visible:
                    ui.flush_pending_input()
                next_escape_flush = now + 0.045
            if now >= next_spinner:
                if ui.authenticating:
                    ui.advance_spinner()
                next_spinner = now + SPINNER_INTERVAL
    finally:
        selector.close()
        ui.close()
        ipc.close()


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--ipc-fd", required=True, type=int)
    args = parser.parse_args()
    try:
        return run_frontend(args.ipc_fd)
    except KeyboardInterrupt:
        # ISIG is cleared in raw mode, so an interrupt can only arrive from
        # outside the terminal. Never surface a traceback in the
        # authentication buffer; the backend cancels the pending request
        # when the frontend exits.
        journal_message("err", "transient frontend interrupted; cancelling request")
        return 78
    except Exception as exc:
        journal_message("err", f"transient frontend failed: {type(exc).__name__}: {exc}")
        return 78


if __name__ == "__main__":
    raise SystemExit(main())
