#!/usr/bin/env python3
"""Persist wdisplays changes as Umbriel-only, user-owned output overrides."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

HEADER = "# Awtarchy Umbriel display settings saved from wdisplays. User-owned.\n"
INCLUDE = "awtarchy/config/display-settings.toml"
CONNECTOR = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
TRANSFORMS = ("normal", "90", "180", "270", "flipped", "flipped-90",
              "flipped-180", "flipped-270")
FIELDS = ("enabled", "mode", "position", "scale", "transform", "vrr")


def command(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True,
                          timeout=10).stdout


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def snapshot() -> dict[str, dict]:
    raw = json.loads(command("umbriel", "outputs", "--json"))
    if isinstance(raw, dict):
        raw = raw.get("ok", raw.get("outputs"))
    require(isinstance(raw, list) and 0 < len(raw) <= 32,
            "Invalid Umbriel output inventory")
    result = {}
    for item in raw:
        require(isinstance(item, dict), "Invalid output record")
        name = item.get("name")
        require(isinstance(name, str) and CONNECTOR.fullmatch(name) is not None
                and name not in result, "Unsupported or duplicate monitor name")
        enabled = item.get("enabled")
        require(type(enabled) is bool, "Unknown monitor enabled state")
        state = {"enabled": enabled}
        if enabled:
            modes = item.get("modes")
            require(isinstance(modes, list), "Missing monitor modes")
            current = [m for m in modes if isinstance(m, dict) and m.get("current") is True]
            require(len(current) == 1, "Missing current monitor mode")
            mode = current[0]
            width, height, mhz = mode.get("width"), mode.get("height"), mode.get("refresh_mhz")
            require(all(type(n) is int for n in (width, height, mhz)) and
                    320 <= width <= 32768 and 200 <= height <= 32768 and
                    20000 <= mhz <= 1000000, "Invalid active monitor mode")
            hz = format((Decimal(mhz) / 1000).normalize(), "f")
            state["mode"] = f"{width}x{height}@{hz}"
            position = item.get("position")
            if isinstance(position, dict):
                position = [position.get("x"), position.get("y")]
            require(isinstance(position, list) and len(position) == 2 and
                    all(type(n) is int and abs(n) <= 100000 for n in position),
                    "Invalid monitor position")
            state["position"] = position
            try:
                scale = Decimal(str(item.get("scale")))
            except InvalidOperation:
                raise ValueError("Invalid monitor scale") from None
            require(scale.is_finite() and Decimal("0.25") <= scale <= 4,
                    "Invalid monitor scale")
            state["scale"] = float(scale)
            transform = item.get("transform")
            if type(transform) is int and 0 <= transform < len(TRANSFORMS):
                transform = TRANSFORMS[transform]
            require(transform in TRANSFORMS, "Unknown monitor transform")
            state["transform"] = transform
            if type(item.get("adaptive_sync")) is bool:
                state["vrr"] = "always" if item["adaptive_sync"] else "disabled"
        result[name] = state
    require(any(entry["enabled"] for entry in result.values()),
            "No enabled output; refusing to save an unusable layout")
    return result


def differences(before: dict, after: dict) -> dict[str, dict]:
    require(before.keys() == after.keys(),
            "Monitor connection changed while editing; no settings saved")
    result = {}
    for name in before:
        old, new = before[name], after[name]
        if old["enabled"] is False and new["enabled"] is True:
            change = dict(new)
        elif new["enabled"] is False:
            change = {"enabled": False} if old["enabled"] else {}
        else:
            change = {key: val for key, val in new.items() if old.get(key) != val}
        if change:
            result[name] = change
    return result


def value_text(field: str, value) -> str:
    if field == "enabled":
        require(type(value) is bool, "Invalid enabled value")
        return "true" if value else "false"
    if field == "position":
        require(type(value) is list and len(value) == 2 and
                all(type(n) is int for n in value), "Invalid position")
        return json.dumps(value)
    if field == "scale":
        require(type(value) in (int, float) and 0.25 <= value <= 4,
                "Invalid scale")
        return format(Decimal(str(value)), "f")
    require(type(value) is str, "Invalid display setting")
    if field == "transform":
        require(value in TRANSFORMS, "Invalid transform")
    if field == "vrr":
        require(value in ("always", "disabled"), "Invalid VRR policy")
    if field == "mode":
        require(re.fullmatch(r"\d{3,5}x\d{3,5}@\d+(?:\.\d+)?", value) is not None,
                "Invalid mode")
    return json.dumps(value)


def render(outputs: dict[str, dict]) -> str:
    lines = [HEADER.rstrip("\n")]
    for name in sorted(outputs):
        require(CONNECTOR.fullmatch(name) is not None, "Invalid saved connector")
        lines.extend(("", f"[output.{json.dumps(name)}]"))
        for field in FIELDS:
            if field in outputs[name]:
                lines.append(f"{field} = {value_text(field, outputs[name][field])}")
    return "\n".join(lines) + "\n"


def regular(path: Path, *, required=False) -> None:
    require(not path.is_symlink() and
            (not path.exists() or (path.is_file() and
              path.stat().st_uid == os.geteuid() and path.stat().st_size <= 262144)),
            "Unsafe or unowned Umbriel file: " + str(path))
    if required:
        require(path.is_file(), "Missing Umbriel file: " + str(path))


def read_saved(path: Path) -> dict[str, dict]:
    regular(path)
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    values = tomllib.loads(text)
    outputs = values.get("output")
    require(set(values) == {"output"} and isinstance(outputs, dict),
            "Custom display settings detected; preserving file")
    require(all(isinstance(fields, dict) and fields and
                set(fields).issubset(FIELDS) for fields in outputs.values()),
            "Unknown fields in saved displays; preserving file")
    require(text == render(outputs), "Customized display settings file; preserving it")
    return outputs


def write_atomic(path: Path, text: str) -> None:
    staged = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".awtarchy-display-", delete=False) as handle:
            staged = Path(handle.name)
            os.fchmod(handle.fileno(), 0o600)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def persist(home: Path, before: dict, after: dict) -> bool:
    changed = differences(before, after)
    if not changed:
        return False
    require(os.geteuid() != 0, "Do not modify displays as root")
    directory = home / ".config/umbriel/awtarchy/config"
    root = home / ".config/umbriel/config.toml"
    for path in (home, home / ".config", root.parent, directory.parent, directory):
        require(not path.is_symlink() and path.is_dir() and
                path.stat().st_uid == os.geteuid(),
                "Unsafe Umbriel configuration directory: " + str(path))
    regular(root, required=True)
    config = tomllib.loads(root.read_text(encoding="utf-8"))
    optional = config.get("include", {}).get("optional", {}).get("files", [])
    require(isinstance(optional, list) and INCLUDE in optional,
            "Umbriel configuration lacks the display-settings include; update Awtarchy")
    target = directory / "display-settings.toml"
    lock = directory / ".display-settings.lock"
    regular(lock)
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "rb+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        regular(target)
        saved = read_saved(target)
        old = target.read_text(encoding="utf-8") if target.exists() else None
        for name, fields in changed.items():
            saved.setdefault(name, {}).update(fields)
        desired = render(saved)
        if desired == old:
            return False
        write_atomic(target, desired)
        try:
            command("umbriel", "config", "validate")
            command("umbriel", "msg", "config-reload")
            # Confirm the newly persisted values were accepted by Umbriel.
            active = snapshot()
            for name, fields in changed.items():
                require(name in active and all(active[name].get(k) == v
                           for k, v in fields.items()),
                        "Umbriel did not retain the saved monitor settings")
        except (OSError, ValueError, subprocess.CalledProcessError,
                subprocess.TimeoutExpired):
            if target.is_file() and not target.is_symlink() and target.read_text() == desired:
                if old is None:
                    target.unlink()
                else:
                    write_atomic(target, old)
                try:
                    command("umbriel", "msg", "config-reload")
                except (OSError, subprocess.CalledProcessError,
                        subprocess.TimeoutExpired):
                    pass
            raise
    return True


def scale_status(name: str, outputs: dict | None = None) -> dict:
    """Return Quickshell's current per-connector scale and pixel dimensions."""
    require(isinstance(name, str) and CONNECTOR.fullmatch(name) is not None,
            "Invalid monitor name")
    states = snapshot() if outputs is None else outputs
    current = states.get(name)
    require(isinstance(current, dict) and current.get("enabled") is True,
            "Monitor is unavailable or disabled: " + name)
    mode = current.get("mode")
    match = re.fullmatch(r"([0-9]+)x([0-9]+)@[0-9]+(?:\.[0-9]+)?", mode or "")
    require(match is not None, "Invalid active monitor mode")
    return {"scale": current["scale"], "width": int(match.group(1)),
            "height": int(match.group(2))}


def scale_value(raw: str, width: int, height: int) -> float:
    """Mirror the Quickshell whole-logical-pixel policy; never guess a mode."""
    try:
        scale = Decimal(raw)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid display scale") from None
    require(scale.is_finite() and Decimal("1") <= scale <= Decimal("4"),
            "Display scale must be between 1 and 4")
    require(all((Decimal(size) / scale) % 1 == 0 for size in (width, height)),
            "Display scale is incompatible with the monitor resolution")
    return float(scale)


def set_scale(home: Path, name: str, raw: str) -> dict:
    """Use the existing wdisplays persistence/rollback owner, not another file."""
    before = snapshot()
    current = scale_status(name, before)
    new_scale = scale_value(raw, current["width"], current["height"])
    after = {connector: dict(state) for connector, state in before.items()}
    after[name]["scale"] = new_scale
    persist(home, before, after)
    return scale_status(name)


def main() -> None:
    require(os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() == "umbriel" and
            bool(os.environ.get("WAYLAND_DISPLAY")), "An active Umbriel session is required")
    if len(sys.argv) == 3 and sys.argv[1] == "status":
        print(json.dumps(scale_status(sys.argv[2]), separators=(",", ":")))
        return
    if len(sys.argv) == 4 and sys.argv[1] == "set":
        print(json.dumps(set_scale(Path.home(), sys.argv[2], sys.argv[3]),
                         separators=(",", ":")))
        return
    require(len(sys.argv) == 2 and sys.argv[1] in ("run", "save"),
            "Usage: display-settings.py run | save | status MONITOR | set MONITOR SCALE")
    before = snapshot() if sys.argv[1] == "run" else None
    if before is not None:
        # The GUI is the editor. Its live changes become durable only on a
        # successful close; an editor crash must never silently save a draft.
        subprocess.run(["wdisplays"], check=True)
    after = snapshot()
    if before is None:
        # Explicit save is for importing the entire current live layout.
        before = {name: {"enabled": False} for name in after}
    if persist(Path.home(), before, after):
        print("Saved Umbriel display settings")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, UnicodeError, KeyError, TypeError,
            json.JSONDecodeError, tomllib.TOMLDecodeError,
            subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print("Awtarchy Umbriel displays: " + str(error), file=sys.stderr)
        if shutil.which("notify-send"):
            try:
                subprocess.run(["notify-send", "Awtarchy Umbriel displays",
                                "Display settings could not be saved; check the session log"],
                               check=False, timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass
        raise SystemExit(1) from None
