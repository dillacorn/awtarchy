#!/usr/bin/env python3
"""Read and persist an Umbriel output scale without editing managed profiles."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import tomllib

HEADER = "# Awtarchy Quick Settings display scales; user-owned, not updater-managed.\n"
CONNECTOR = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
INCLUDE = "awtarchy/display-scales.toml"


def fail(message: str) -> None:
    raise ValueError(message)


def umbriel(*args: str) -> str:
    result = subprocess.run(["umbriel", *args], check=True, text=True,
                            capture_output=True, timeout=8)
    return result.stdout


def output_status(name: str) -> dict:
    data = json.loads(umbriel("outputs", "--json"))
    if isinstance(data, dict):
        data = data.get("ok", data.get("outputs"))
    if not isinstance(data, list):
        fail("Umbriel output inventory is invalid")
    for item in data:
        if not isinstance(item, dict) or item.get("name") != name:
            continue
        if item.get("enabled") is not True:
            fail("Display is disabled: " + name)
        scale = Decimal(str(item.get("scale", 0)))
        if not scale.is_finite() or scale <= 0:
            fail("Display has an invalid active scale")
        modes = item.get("modes") or []
        current = next((m for m in modes
                        if isinstance(m, dict) and m.get("current") is True), None)
        if current:
            width, height = int(current["width"]), int(current["height"])
        else:
            logical = item.get("logical_size") or {}
            width = round(Decimal(str(logical.get("width", 0))) * scale)
            height = round(Decimal(str(logical.get("height", 0))) * scale)
        if not (0 < width <= 32768 and 0 < height <= 32768):
            fail("Umbriel did not report usable physical monitor dimensions")
        return {"scale": float(scale), "width": width, "height": height}
    fail("Monitor is unavailable: " + name)


def decimal_scale(raw: str, width: int, height: int) -> Decimal:
    try:
        scale = Decimal(raw)
    except InvalidOperation:
        fail("Display scale is not a valid number")
    if not scale.is_finite() or not Decimal("1") <= scale <= Decimal("4"):
        fail("Display scale must be between 1 and 4")
    if any((Decimal(size) / scale) % 1 for size in (width, height)):
        fail("Display scale is incompatible with the monitor resolution")
    return scale


def safe_regular(path: Path, *, required: bool = False) -> None:
    if path.is_symlink() or (path.exists() and
                            (not path.is_file() or path.stat().st_uid != os.geteuid())):
        fail("Unsafe or unowned Umbriel configuration file: " + str(path))
    if required and not path.is_file():
        fail("Missing Umbriel configuration: " + str(path))


def render(scales: dict[str, Decimal]) -> str:
    return HEADER + "".join(
        f'\n[output.{json.dumps(name)}]\nscale = {value}\n'
        for name, value in sorted(scales.items())
    )


def load_scales(path: Path) -> dict[str, Decimal]:
    safe_regular(path)
    if not path.exists():
        return {}
    body = path.read_text(encoding="utf-8")
    data = tomllib.loads(body)
    scales = {}
    if set(data) != {"output"} or not isinstance(data["output"], dict):
        fail("Custom display-scale file is not Awtarchy-managed; preserving it")
    for name, fields in data["output"].items():
        if not CONNECTOR.fullmatch(name) or not isinstance(fields, dict) or set(fields) != {"scale"}:
            fail("Custom output settings detected; preserving display-scale file")
        if type(fields["scale"]) not in (int, float):
            fail("Invalid saved output scale")
        scales[name] = Decimal(str(fields["scale"]))
    if body != render(scales):
        fail("Display-scale file was manually edited; preserving it")
    return scales


def atomic_write(path: Path, body: str) -> None:
    staged = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".awtarchy-scale-", delete=False) as handle:
            staged = Path(handle.name)
            os.fchmod(handle.fileno(), 0o600)
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def set_scale(home: Path, name: str, raw: str) -> None:
    if os.geteuid() == 0:
        fail("Do not change display scale as root")
    if not CONNECTOR.fullmatch(name):
        fail("Unsafe output connector name")
    current = output_status(name)
    scale = decimal_scale(raw, current["width"], current["height"])
    config = home / ".config/umbriel/config.toml"
    override = home / ".config/umbriel/awtarchy/display-scales.toml"
    for directory in (home, home / ".config", config.parent, override.parent):
        if directory.is_symlink() or not directory.is_dir() or directory.stat().st_uid != os.geteuid():
            fail("Unsafe or unowned Umbriel configuration directory: " + str(directory))
    safe_regular(config, required=True)
    safe_regular(override)
    root = tomllib.loads(config.read_text(encoding="utf-8"))
    optional = root.get("include", {}).get("optional", {}).get("files", [])
    if not isinstance(optional, list) or INCLUDE not in optional:
        fail("Umbriel configuration does not include the Awtarchy scale override; preserving it")
    scales = load_scales(override)
    scales[name] = scale
    desired = render(scales)
    old = override.read_text(encoding="utf-8") if override.exists() else None
    if old == desired:
        umbriel("msg", "config-reload")
        return
    atomic_write(override, desired)
    try:
        umbriel("config", "validate")
        umbriel("msg", "config-reload")
        for _ in range(10):
            if abs(output_status(name)["scale"] - float(scale)) < 0.001:
                return
            time.sleep(0.2)
        fail("Umbriel did not apply the requested display scale")
    except (OSError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # Never replace an unexpected concurrent edit while restoring.
        if override.is_file() and not override.is_symlink() and override.read_text(encoding="utf-8") == desired:
            if old is None:
                override.unlink()
            else:
                atomic_write(override, old)
            try:
                umbriel("msg", "config-reload")
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                pass
        raise


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "status":
        print(json.dumps(output_status(sys.argv[2]), separators=(",", ":")))
    elif len(sys.argv) == 4 and sys.argv[1] == "set":
        set_scale(Path.home(), sys.argv[2], sys.argv[3])
        print(json.dumps(output_status(sys.argv[2]), separators=(",", ":")))
    else:
        fail("Usage: display-scale.py status MONITOR | set MONITOR SCALE")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError,
            tomllib.TOMLDecodeError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired) as exc:
        print("Umbriel display scale: " + str(exc), file=sys.stderr)
        sys.exit(1)
