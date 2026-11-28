#!/usr/bin/env python3
"""Sway-only persistent scale and event-driven new-window floating preferences."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time

sys.path.append(str(Path(__file__).resolve().parent.parent))
from cursor_common import atomic_replace, snapshot

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
PROFILE = CONFIG / "sway/awtarchy/config"
OUTPUTS = PROFILE / "outputs"
PREFERENCE = PROFILE / "floating-mode"
HEADER = struct.Struct("=6sII")
WINDOW_EVENT = 0x80000003
SCALE_TOLERANCE = 1 / 120 + 0.000001


def active():
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "sway"
            or not os.environ.get("SWAYSOCK") or not os.environ.get("WAYLAND_DISPLAY")):
        raise ValueError("Active Sway Wayland session required")
    if (not PROFILE.is_dir() or PROFILE.resolve() != PROFILE.absolute()
            or PROFILE.stat().st_uid != os.getuid()):
        raise ValueError("Unsafe or missing private Sway profile")


@contextmanager
def locked():
    path = PROFILE / ".native-settings.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("Unsafe Sway settings lock")
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def ipc(kind, *args):
    result = subprocess.run(["swaymsg", "-r", "-t", kind, *args],
                            capture_output=True, text=True, timeout=5)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Sway IPC request failed")
    return json.loads(result.stdout)


def native_command(command):
    reply = ipc("command", command)
    if (not isinstance(reply, list) or not reply
            or any(not isinstance(item, dict) or item.get("success") is not True
                   for item in reply)):
        raise RuntimeError("Sway rejected " + command)


def outputs():
    data = ipc("get_outputs")
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise ValueError("Malformed Sway output inventory")
    return data


def selected_output(name, inventory=None):
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name):
        raise ValueError("Invalid output connector")
    items = outputs() if inventory is None else inventory
    matches = [item for item in items if item.get("name") == name and item.get("active") is True]
    if len(matches) != 1:
        raise ValueError("Selected Sway output is no longer active")
    return matches[0]


def output_status(item):
    value = item.get("scale")
    mode = item.get("current_mode") or {}
    if (type(value) not in (int, float) or not math.isfinite(value) or value <= 0
            or type(mode.get("width")) is not int or type(mode.get("height")) is not int
            or mode["width"] <= 0 or mode["height"] <= 0):
        raise ValueError("Live Sway output scale or mode is unavailable")
    return {"monitor": item["name"], "scale": value,
            "width": mode["width"], "height": mode["height"]}


def identity(item):
    return " ".join(str(item.get(field) or "Unknown") for field in ("make", "model", "serial"))


def target_identity(item):
    return (item["name"], identity(item))


def profile_files():
    """Only persist through the effective managed output include.

    Unknown native wrappers or extra include chains retain their own policy;
    their owners can continue using the native display editor.
    """
    version = ipc("get_version")
    if not isinstance(version, dict) or not version.get("loaded_config_file_name"):
        raise ValueError("Cannot identify the live Sway configuration")
    root = Path(version["loaded_config_file_name"])
    private = PROFILE / "config"
    wrapper = CONFIG / "sway/config"
    legacy = CONFIG / "sway/awtarchy-trial/config"
    if root not in (private, wrapper, legacy):
        raise ValueError("Unmanaged Sway configuration; use nwg-displays")
    main, _ = snapshot(private)
    workspace, _ = snapshot(CONFIG / "sway/workspaces")
    if main is None:
        raise ValueError("Private Sway configuration missing")
    source = main.decode("utf-8")
    lines = source.splitlines()
    includes = [(i, line.strip()) for i, line in enumerate(lines)
                if not line.lstrip().startswith("#")
                and re.search(r"(?:^|[;, \t])include(?:[ \t]|$)", line)]
    if [line for _, line in includes] != ["include outputs", "include ../../workspaces"]:
        raise ValueError("Custom Sway include chain; use nwg-displays")
    after = "\n".join(lines[includes[0][0] + 1:])
    if re.search(r"(?m)^[ \t]*(?:output\b[^\n]*\bscale\b|scale[ \t]+)", after):
        raise ValueError("Custom scale directive follows the saved output include")
    if workspace is not None:
        for line in workspace.decode("utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith(("#", "workspace ")):
                raise ValueError("Custom Sway workspace include; use nwg-displays")
    wrapper_body = None
    if root == legacy:
        if legacy.parent.is_symlink() or snapshot(legacy)[0] != b"# Awtarchy legacy session compatibility entrypoint. Original retained in backup.\ninclude ../awtarchy/config/config\n":
            raise ValueError("Legacy Sway session has not been safely migrated")
    if root == wrapper:
        wrapper_body, _ = snapshot(wrapper)
        if wrapper_body is None:
            raise ValueError("Sway entrypoint missing")
        rules = [line.strip() for line in wrapper_body.decode("utf-8").splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
        if rules != ["include awtarchy/config/config"]:
            raise ValueError("Custom Sway entrypoint; use nwg-displays")
    return main, workspace or b"", wrapper_body


def scale_selector(item, inventory, main, existing):
    # A hardware identifier takes precedence over a connector on startup.
    # Use it only when unique. Never select an ambiguous monitor by make/model.
    identifier = identity(item)
    if not re.fullmatch(r"[A-Za-z0-9 ._:/()+&-]{1,127}", identifier):
        raise ValueError("Unsupported output identity; use nwg-displays")
    if sum(identity(other) == identifier for other in inventory) == 1:
        return identifier
    if identifier.encode() in main or identifier.encode() in existing:
        raise ValueError("Ambiguous saved monitor identity; use nwg-displays")
    return item["name"]


def scale_text(value):
    return format(value, ".9g")


def scale_candidate(before, selector, value):
    """Replace only this helper's exact marked scale directive, not layout."""
    text = before.decode("utf-8")
    if "\0" in text:
        raise ValueError("Unsupported output file syntax")
    # nwg-displays emits top-level output commands or balanced output blocks.
    # Never append into a continuation, nested block or custom include chain.
    block = False
    for line in text.splitlines():
        if line.rstrip().endswith("\\"):
            raise ValueError("Continued output directive; use nwg-displays")
        words = shlex.split(line, comments=True)
        if not words:
            continue
        if block:
            if words == ["}"]:
                block = False
            elif any(word in ("{", "}") for word in words):
                raise ValueError("Unexpected nested output block")
        elif words[0] != "output" or len(words) < 3:
            raise ValueError("Custom output file syntax; use nwg-displays")
        elif words[-1] == "{" and len(words) == 3:
            block = True
        elif any(word in ("{", "}") for word in words):
            raise ValueError("Unsupported output block syntax")
    if block:
        raise ValueError("Unclosed Sway output block")
    key = hashlib.sha256(selector.encode()).hexdigest()
    marker = "# Awtarchy Quick Settings scale " + key
    pattern = (r"(?m)^" + re.escape(marker) + r"\noutput "
               + re.escape(json.dumps(selector)) + r" scale [0-9]+(?:\.[0-9]+)?\n")
    hits = list(re.finditer(pattern, text))
    if text.count(marker) != len(hits) or len(hits) > 1:
        raise ValueError("Ambiguous Awtarchy scale override; use nwg-displays")
    if hits:
        text = text[:hits[0].start()] + text[hits[0].end():]
    if text and not text.endswith("\n"):
        text += "\n"
    return (text + marker + "\noutput " + json.dumps(selector)
            + " scale " + scale_text(value) + "\n").encode()


def validate_profile(files, candidate):
    main, workspace, wrapper = files
    with tempfile.TemporaryDirectory(prefix="awtarchy-sway-scale-") as directory:
        sway = Path(directory) / "sway"
        private = sway / "awtarchy/config"
        private.mkdir(parents=True)
        (private / "config").write_bytes(main)
        (private / "outputs").write_bytes(candidate)
        (sway / "workspaces").write_bytes(workspace)
        root = private / "config"
        if wrapper is not None:
            root = sway / "config"
            root.write_bytes(wrapper)
        result = subprocess.run(["sway", "-C", "-c", str(root)],
                                capture_output=True, text=True, timeout=20)
        if result.returncode:
            raise RuntimeError("Sway rejected the proposed saved scale: " + result.stderr.strip())


def verified_scale(item, requested):
    for attempt in range(5):
        live = selected_output(item["name"])
        if target_identity(live) != target_identity(item):
            raise RuntimeError("Output identity changed during scale update")
        actual = output_status(live)
        if abs(actual["scale"] - requested) <= SCALE_TOLERANCE:
            return actual
        if attempt < 4:
            time.sleep(0.05)
    raise RuntimeError("Sway did not confirm the requested output scale")


def set_scale(name, raw):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,8})?", raw):
        raise ValueError("Expected a decimal display scale")
    value = float(raw)
    if not 1 <= value <= 4:
        raise ValueError("Display scale must be between 1 and 4")
    with locked():
        inventory = outputs()
        item = selected_output(name, inventory)
        previous = output_status(item)["scale"]
        files = profile_files()
        before, mode = snapshot(OUTPUTS)
        if before is None:
            raise ValueError("Saved Sway outputs file missing; use nwg-displays")
        selector = scale_selector(item, inventory, files[0], before)
        candidate = scale_candidate(before, selector, value)
        validate_profile(files, candidate)
        if snapshot(OUTPUTS)[0] != before or profile_files() != files:
            raise RuntimeError("Sway profile changed concurrently; retry")
        current = selected_output(name)
        if target_identity(current) != target_identity(item) or abs(output_status(current)["scale"] - previous) > 0.000001:
            raise RuntimeError("Live Sway output changed concurrently; retry")
        attempted = False
        try:
            attempted = True
            native_command("output " + name + " scale " + scale_text(value))
            actual = verified_scale(item, value)
            confirmed = scale_candidate(before, selector, actual["scale"])
            if confirmed != candidate:
                validate_profile(files, confirmed)
            if profile_files() != files:
                raise RuntimeError("Sway profile changed during scale update")
            if confirmed != before:
                atomic_replace(OUTPUTS, before, confirmed, mode)
            elif snapshot(OUTPUTS)[0] != before:
                raise RuntimeError("Sway outputs changed concurrently; retry")
            return actual
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            if attempted:
                try:
                    live = selected_output(name)
                    if target_identity(live) != target_identity(item):
                        raise RuntimeError("Output identity changed; refusing rollback")
                    current = output_status(live)["scale"]
                    if abs(current - previous) > 0.000001:
                        # Do not overwrite a competing, unrelated scale change.
                        if abs(current - value) > SCALE_TOLERANCE:
                            raise RuntimeError("Unexpected live scale; refusing rollback")
                        native_command("output " + name + " scale " + scale_text(previous))
                        verified_scale(item, previous)
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                    print("Sway scale rollback: " + str(error), file=sys.stderr)
            raise


def floating_enabled():
    body, _ = snapshot(PREFERENCE)
    if body is None or body == b"disabled\n":
        return False
    if body == b"enabled\n":
        return True
    raise ValueError("Invalid Sway floating preference")


def set_floating(value):
    if value not in ("on", "off"):
        raise ValueError("Expected on or off")
    with locked():
        before, mode = snapshot(PREFERENCE)
        floating_enabled()  # Refuse to overwrite an unknown preference.
        after = b"enabled\n" if value == "on" else b"disabled\n"
        if before != after:
            atomic_replace(PREFERENCE, before, after, mode)
    return value == "on"


def find_window(tree, wanted, floating=False, excluded=False):
    if not isinstance(tree, dict):
        raise ValueError("Malformed Sway tree")
    # Sway serializes every workspace with fullscreen_mode=1. Only actual
    # containers carry window fullscreen state; keep scratchpad exclusion.
    excluded = (excluded or tree.get("name") == "__i3_scratch"
                or (tree.get("type") in ("con", "floating_con")
                    and bool(tree.get("fullscreen_mode"))))
    if tree.get("id") == wanted and tree.get("type") in ("con", "floating_con"):
        view = (type(tree.get("pid")) is int or type(tree.get("window")) is int
                or isinstance(tree.get("app_id"), str))
        if view:
            return floating or tree.get("type") == "floating_con", excluded
    for key in ("nodes", "floating_nodes"):
        children = tree.get(key, [])
        if not isinstance(children, list):
            raise ValueError("Malformed Sway tree children")
        for child in children:
            result = find_window(child, wanted, floating or key == "floating_nodes", excluded)
            if result is not None:
                return result
    return None


def float_new(event):
    if not isinstance(event, dict) or event.get("change") != "new":
        return
    container = event.get("container")
    wanted = container.get("id") if isinstance(container, dict) else None
    if type(wanted) is not int or not 0 < wanted < 2**63:
        return
    with locked():
        if not floating_enabled():
            return
        current = find_window(ipc("get_tree"), wanted)
        if current is None or any(current):
            return
        native_command("[con_id=" + str(wanted) + "] floating enable")
        result = find_window(ipc("get_tree"), wanted)
        if result is not None and not result[0]:
            raise RuntimeError("Sway did not confirm floating for new window " + str(wanted))


def read_exact(connection, length):
    data = bytearray()
    while len(data) < length:
        piece = connection.recv(length - len(data))
        if not piece:
            raise EOFError("Sway window event connection closed")
        data.extend(piece)
    return bytes(data)


def read_frame(connection):
    magic, length, kind = HEADER.unpack(read_exact(connection, HEADER.size))
    if magic != b"i3-ipc" or length > 16 * 1024 * 1024:
        raise ValueError("Malformed Sway IPC frame")
    return kind, json.loads(read_exact(connection, length))


def watch_floating():
    # This single blocking, session-scoped subscription exists only while
    # enabled. No polling, no existing-window traversal on startup.
    if not floating_enabled():
        raise ValueError("Floating preference is disabled")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(5)
        connection.connect(os.environ["SWAYSOCK"])
        request = b'["window"]'
        connection.sendall(HEADER.pack(b"i3-ipc", len(request), 2) + request)
        kind, reply = read_frame(connection)
        if kind != 2 or not isinstance(reply, dict) or reply.get("success") is not True:
            raise RuntimeError("Sway window subscription rejected")
        connection.settimeout(None)
        print("READY", flush=True)
        while True:
            kind, event = read_frame(connection)
            if kind != WINDOW_EVENT:
                continue
            try:
                float_new(event)
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                print("ERROR " + str(error).replace("\n", " "), flush=True)


def main(args):
    active()
    if len(args) == 3 and args[:2] == ["scale", "status"]:
        print(json.dumps(output_status(selected_output(args[2]))))
    elif len(args) == 4 and args[:2] == ["scale", "set"]:
        print(json.dumps(set_scale(args[2], args[3])))
    elif args == ["floating", "status"]:
        print("enabled" if floating_enabled() else "disabled")
    elif len(args) == 3 and args[:2] == ["floating", "set"]:
        print("enabled" if set_floating(args[2]) else "disabled")
    elif args == ["floating", "watch"]:
        watch_floating()
    else:
        raise ValueError("Usage: native-settings.py scale status|set OUTPUT [SCALE] or floating status|set|watch [on|off]")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, EOFError, RuntimeError, ValueError, KeyError, TypeError,
            subprocess.TimeoutExpired) as error:
        print("Sway Quick Settings: " + str(error), file=sys.stderr)
        sys.exit(1)
