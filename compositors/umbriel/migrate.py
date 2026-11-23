#!/usr/bin/env python3
"""Build an initial Umbriel display-only profile from verified monitor state.

No Lua or shell is evaluated. Never translate keybindings, window rules,
input settings, or appearance from another compositor.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import tomllib
from decimal import Decimal, InvalidOperation

CONNECTOR = re.compile(r"[A-Za-z0-9_.-]{1,48}\Z")
MODE = re.compile(r"(\d{3,5})x(\d{3,5})@(\d+(?:\.\d+)?)\Z")
POSITION = re.compile(r"(-?\d+)x(-?\d+)\Z")
TRANSFORMS = ("normal", "90", "180", "270", "flipped",
              "flipped-90", "flipped-180", "flipped-270")
GLOBAL_WORKSPACE_NAMES = [str(number) for number in range(1, 11)]

def safe_read(path: Path, limit: int = 1024 * 1024) -> str | None:
    if (path.is_symlink() or not path.is_file()
            or path.stat().st_size > limit or path.stat().st_uid != os.geteuid()):
        return None
    return path.read_text(encoding="utf-8")


def connected_outputs() -> set[str]:
    """Prefer the active Umbriel connector inventory, else Linux DRM."""
    if os.environ.get("XDG_CURRENT_DESKTOP", "").lower() == "umbriel":
        try:
            response = subprocess.run(["umbriel", "outputs", "--json"],
                                      text=True, capture_output=True,
                                      check=True, timeout=5)
            data = json.loads(response.stdout)
            if isinstance(data, dict):
                data = data.get("ok", data.get("outputs"))
            if isinstance(data, list):
                names = {item["name"] for item in data if
                         isinstance(item, dict) and isinstance(item.get("name"), str)
                         and CONNECTOR.fullmatch(item["name"])}
                if names:
                    return names
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError,
                subprocess.TimeoutExpired):
            pass
    names = set()
    for status in Path("/sys/class/drm").glob("card*-*/status"):
        match = re.fullmatch(r"card\d+-(.+)", status.parent.name)
        if match and CONNECTOR.fullmatch(match.group(1)):
            try:
                if status.read_text(encoding="ascii").strip() == "connected":
                    names.add(match.group(1))
            except OSError:
                continue
    return names


def output(name: str, mode: str, position: str, scale: str,
           vrr: str = "0", transform: str = "normal") -> dict | None:
    match = MODE.fullmatch(mode)
    pos = POSITION.fullmatch(position)
    if not name or not CONNECTOR.fullmatch(name) or not match or not pos:
        return None
    try:
        hz, factor = Decimal(match.group(3)), Decimal(scale)
    except InvalidOperation:
        return None
    if not (20 <= hz <= 1000 and Decimal("0.25") <= factor <= 4
            and 320 <= int(match.group(1)) <= 20000
            and 200 <= int(match.group(2)) <= 20000):
        return None
    if transform not in TRANSFORMS:
        return None
    if vrr not in ("0", "1", "2"):
        return None
    result = {"mode": mode, "position": [int(pos.group(1)),
              int(pos.group(2))], "scale": float(factor)}
    if transform != "normal":
        result["transform"] = transform
    if vrr == "1":
        result["vrr"] = "always"
    elif vrr == "2":
        result["vrr"] = "fullscreen"
    return result


def saved_hyprmoncfg_outputs(home: Path, connected: set[str]) -> dict[str, dict]:
    """Use a saved hyprmoncfg profile only when it matches unambiguously.

    Canonical hyprmoncfg profiles are JSON, not the generated live Lua.
    Never choose between divergent saved profiles or guess connector names.
    """
    directory = home / ".config/hyprmoncfg/profiles"
    if (not connected or directory.is_symlink() or not directory.is_dir()
            or directory.stat().st_uid != os.geteuid()):
        return {}
    possibilities = {}
    for path in sorted(directory.glob("*.json"))[:65]:
        text = safe_read(path, 262144)
        if text is None:
            continue
        try:
            profile = json.loads(text)
        except ValueError:
            continue
        if not isinstance(profile, dict):
            continue
        entries = profile.get("outputs")
        if not isinstance(entries, list) or not 0 < len(entries) <= 32:
            continue
        results, names = {}, set()
        valid = True
        for value in entries:
            if not isinstance(value, dict):
                valid = False
                break
            name = value.get("name")
            enabled = value.get("enabled")
            if (not isinstance(name, str) or not CONNECTOR.fullmatch(name)
                    or name in names or type(enabled) is not bool):
                valid = False
                break
            names.add(name)
            if name not in connected:
                continue
            if not enabled:
                # A source compositor's disabled-output policy is not a
                # portable display attribute. Umbriel starts this physically
                # connected output from its own safe defaults instead.
                continue
            x, y = value.get("x"), value.get("y")
            if type(x) is not int or type(y) is not int:
                valid = False
                break
            if value.get("rotation_auto") or value.get("mirror"):
                valid = False
                break
            mode = value.get("mode", "")
            if not isinstance(mode, str) or not MODE.fullmatch(mode):
                width, height, hz = (value.get("width"), value.get("height"),
                                     value.get("refresh"))
                if (type(width) is not int or type(height) is not int
                        or type(hz) not in (int, float)):
                    valid = False
                    break
                mode = f"{width}x{height}@{hz}"
            scale = value.get("scale")
            if type(scale) not in (int, float):
                valid = False
                break
            rotation = value.get("transform", 0)
            if type(rotation) is not int or not 0 <= rotation < len(TRANSFORMS):
                valid = False
                break
            vrr = value.get("vrr", 0)
            settings = output(name, mode, f"{x}x{y}", str(scale),
                              str(vrr) if vrr in (0, 1, 2) else "0",
                              TRANSFORMS[rotation])
            if settings is None:
                valid = False
                break
            results[name] = settings
        if not valid or names != connected or not results:
            continue
        signature = json.dumps(results, sort_keys=True, separators=(",", ":"))
        possibilities[signature] = results
    # Two profiles with the same outputs but different layouts are ambiguous.
    return next(iter(possibilities.values())) if len(possibilities) == 1 else {}


def hypr_outputs(home: Path, connected: set[str]) -> dict[str, dict]:
    # hyprmoncfg's generated active Lua is more authoritative than the
    # Awtarchy root wildcard and sample Virtual-1 entries.
    configs = (home / ".config/hypr/hyprmoncfg-monitors.lua",
               home / ".config/hypr/hyprland.lua")
    for path in configs:
        text = safe_read(path)
        if text is None:
            continue
        result = {}
        seen = set()
        for line in text.splitlines():
            if line.lstrip().startswith("--"):
                continue
            match = re.fullmatch(r'\s*hl\.monitor\(\{(.*?)\}\)\s*(?:--.*)?', line)
            if not match:
                continue
            fields = {}
            data = match.group(1).strip().rstrip(",").strip()
            pattern = re.compile(
                r"""\s*(output|mode|position|scale|vrr|transform)\s*=\s*("[^"]*"|'[^']*'|-?\d+(?:\.\d+)?)\s*(?:,|$)"""
            )
            at = 0
            while at < len(data):
                item = pattern.match(data, at)
                if item is None or item.group(1) in fields:
                    fields = {}
                    break
                value = item.group(2)
                fields[item.group(1)] = value[1:-1] if value[0] in ("'", '"') else value
                at = item.end()
            name = fields.get("output", "")
            if name not in connected:
                continue
            if name in seen:
                # Conflicting or duplicate literal rules are ambiguous.
                # Do not select a last-wins mode or fall back to stale data.
                return {}
            seen.add(name)
            rotate = fields.get("transform", "0")
            transform = (TRANSFORMS[int(rotate)]
                         if rotate.isdecimal() and int(rotate) < len(TRANSFORMS)
                         else "normal")
            settings = output(name, fields.get("mode", ""), fields.get("position", ""),
                              fields.get("scale", ""), fields.get("vrr", "0"), transform)
            if settings:
                result[name] = settings
        if result:
            return result
    return saved_hyprmoncfg_outputs(home, connected)


def sway_outputs(home: Path, connected: set[str]) -> dict[str, dict]:
    """Read Sway's current nwg-displays blocks before legacy trial values.

    nwg-displays writes Sway-specific saved output blocks to the native
    awtarchy/config/outputs include. Preserve older generic and trial
    output paths only when newer saved state is absent or valid.
    Older Awtarchy imports sometimes used single-line output commands.
    Parse both as data, never run Sway directives or inherit keybindings.
    """
    paths = [
        home / ".config/sway/awtarchy-trial/config",
        home / ".config/sway/awtarchy-trial/outputs",
        home / ".config/sway/outputs",
        home / ".config/sway/awtarchy/config/outputs",
    ]
    name_pattern = r"[A-Za-z0-9_.-]+"
    mode_pattern = r"(\d{3,5}x\d{3,5}@\d+(?:\.\d+)?)Hz"
    header = re.compile(r'\s*output\s+"(' + name_pattern + r')"\s*\{\s*')
    output_name = re.compile(
        r'\s*output\s+(?:"([^"]+)"|(' + name_pattern + r'))(?:\s|$)')
    inline = re.compile(
        r'\s*output\s+(' + name_pattern + r')\s+mode\s+' +
        mode_pattern +
        r'\s+(?:position|pos)\s+(-?\d+)\s+(-?\d+)\s+scale\s+(\d+(?:\.\d+)?)\s*')
    sync = re.compile(
        r'\s*output\s+(' + name_pattern + r')\s+adaptive_sync\s+(on|off)\s*')
    rotate = re.compile(
        r'\s*output\s+(' + name_pattern + r')\s+transform\s+([A-Za-z0-9_-]+)\s*')
    disabled = re.compile(
        r'\s*output\s+(?:"(' + name_pattern + r')"|(' +
        name_pattern + r'))\s+disable\s*')
    values: dict[str, dict] = {}
    for index, path in enumerate(paths):
        text = safe_read(path)
        if text is None:
            # Never import old values when a newer output file is linked,
            # unowned or inaccessible. The Umbriel native defaults are safer.
            if index >= 2 and (path.exists() or path.is_symlink()):
                return {}
            continue
        parsed: dict[str, dict] = {}
        adaptive: dict[str, bool] = {}
        rotations: dict[str, str] = {}
        seen: set[str] = set()
        invalid: set[str] = set()
        disabled_names: set[str] = set()
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i]
            i += 1
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            start = header.fullmatch(line)
            if start:
                name = start.group(1)
                fields: dict[str, str] = {}
                broken = False
                closed = False
                while i < len(lines):
                    entry = lines[i].strip()
                    i += 1
                    if entry == "}":
                        closed = True
                        break
                    if not entry or entry.startswith("#"):
                        continue
                    key, _, value = entry.partition(" ")
                    if key in ("mode", "pos", "position", "scale",
                               "transform", "adaptive_sync"):
                        if key in fields and fields[key] != value.strip():
                            broken = True
                        fields[key] = value.strip()
                    # scale_filter/dpms and unknown directives are not
                    # portable output properties; ignore as data.
                if name not in connected:
                    continue
                seen.add(name)
                pos = fields.get("pos", fields.get("position", ""))
                position = re.fullmatch(r"(-?\d+)\s+(-?\d+)", pos)
                mode_text = fields.get("mode", "")
                mode_match = re.fullmatch(
                    r"(?:--custom\s+)?" + mode_pattern, mode_text)
                scale = fields.get("scale", "")
                transform = fields.get("transform", "normal")
                value = (output(name, mode_match.group(1),
                                position.group(1) + "x" + position.group(2),
                                scale, "0", transform)
                         if mode_match and position and scale else None)
                if not closed or broken or value is None:
                    invalid.add(name)
                    continue
                if name in parsed and parsed[name] != value:
                    invalid.add(name)
                    continue
                adaptive_text = fields.get("adaptive_sync")
                if adaptive_text is not None:
                    if adaptive_text not in ("on", "off"):
                        invalid.add(name)
                        continue
                    adaptive[name] = adaptive_text == "on"
                parsed[name] = value
                continue
            match = output_name.match(line)
            if not match:
                continue
            name = match.group(1) or match.group(2)
            if name not in connected:
                continue
            seen.add(name)
            if disabled.fullmatch(line):
                # A disabled Sway connector does not disable Umbriel.
                # Also prevent stale lower-priority modes from leaking in.
                disabled_names.add(name)
                if name in parsed:
                    invalid.add(name)
                continue
            m = inline.fullmatch(line)
            if m:
                value = output(name, m.group(2),
                               m.group(3) + "x" + m.group(4), m.group(5))
                if value is None or (name in parsed and parsed[name] != value):
                    invalid.add(name)
                elif name not in invalid:
                    parsed[name] = value
                continue
            v = sync.fullmatch(line)
            if v:
                adaptive[name] = v.group(2) == "on"
                continue
            rotate_match = rotate.fullmatch(line)
            if rotate_match and rotate_match.group(2) in TRANSFORMS:
                rotations[name] = rotate_match.group(2)
                continue
            invalid.add(name)
        for name in seen:
            if name in invalid or name in disabled_names:
                values.pop(name, None)
                continue
            if name in parsed:
                # Native Sway modes override stale trial settings, including
                # obsolete adaptive_sync values and transforms.
                values[name] = parsed[name]
            if name in adaptive and name in values:
                if adaptive[name]:
                    values[name]["vrr"] = "always"
                else:
                    values[name].pop("vrr", None)
            if name in rotations and name in values:
                if rotations[name] != "normal":
                    values[name]["transform"] = rotations[name]
                else:
                    values[name].pop("transform", None)
    return values

def select_source(home: Path, choice: str = "auto") -> tuple[str, str]:
    if choice not in ("auto", "hyprland", "sway"):
        raise ValueError("Unknown migration source")
    if choice != "auto":
        return choice, "explicit user choice"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if desktop.startswith("hyprland"):
        return "hyprland", "current Hyprland session"
    if desktop.startswith("sway"):
        return "sway", "current Sway session"
    # The first Umbriel install may have no last-session marker. Do not
    # guess which existing compositor's saved layout the user intended.
    marker = home / ".local/state/awtarchy/last-compositor"
    value = safe_read(marker, 100)
    if value and value.strip().lower() in ("hyprland", "sway"):
        return value.strip().lower(), "recorded last used compositor"
    has_hyprland = safe_read(home / ".config/hypr/hyprland.lua") is not None
    has_sway = (
        safe_read(home / ".config/sway/awtarchy/config/config") is not None or
        safe_read(home / ".config/sway/awtarchy-trial/config") is not None
    )
    if has_hyprland and has_sway:
        return "none", "multiple source compositors; last use unknown"
    if has_hyprland:
        return "hyprland", "only saved supported source config"
    if has_sway:
        return "sway", "only saved supported source config"
    return "none", "no known source configuration"


def live_umbriel_output_features(connected: set[str]) -> tuple[dict[str, float], set[str]]:
    """Read verified physical-output scaling and supported VRR from Umbriel.

    adaptive_sync is null when unsupported/unknown; false is a supported
    monitor whose VRR is presently inactive. Do not infer capabilities from
    another compositor's saved profile or enable unsupported hardware.
    """
    if os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel":
        return {}, set()
    try:
        response = subprocess.run(["umbriel", "outputs", "--json"], check=True,
                                  capture_output=True, text=True, timeout=5)
        data = json.loads(response.stdout)
        if isinstance(data, dict):
            data = data.get("ok", data.get("outputs"))
        if not isinstance(data, list):
            return {}, set()
        scales: dict[str, float] = {}
        vrr_capable: set[str] = set()
        for output in data:
            if (not isinstance(output, dict) or output.get("enabled") is not True
                    or output.get("name") not in connected):
                continue
            name, value = output["name"], output.get("scale")
            if type(value) in (int, float):
                value = float(value)
                if math.isfinite(value) and 0.25 <= value <= 4:
                    scales[name] = value
            if type(output.get("adaptive_sync")) is bool:
                vrr_capable.add(name)
        return scales, vrr_capable
    except (OSError, ValueError, json.JSONDecodeError,
            subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return {}, set()


def workspace_home_output(home: Path, connected: set[str]) -> str:
    """Pin globally numbered workspaces to one initial connector.

    The choice survives compositor focus changes and whole-workspace transfers.
    An explicit override is saved by Awtarchy's checksum-managed staging.
    """
    preference = os.environ.get("AWTARCHY_UMBRIEL_WORKSPACE_HOME")
    if preference is not None:
        if not CONNECTOR.fullmatch(preference) or preference not in connected:
            raise ValueError("Invalid or disconnected workspace home output")
        return preference
    saved = safe_read(home / ".config/umbriel/awtarchy/workspace-home", 128)
    if saved is None:
        # One-time supported migration: retain the recorded workspace home.
        saved = safe_read(home / ".config/umbriel/awtarchy-trial/workspace-home", 128)
    if saved is not None:
        preference = saved.strip()
        if not CONNECTOR.fullmatch(preference):
            raise ValueError("Invalid saved workspace home connector")
        return preference
    return sorted(connected)[0] if connected else ""


def migrate(home: Path, source: str = "auto",
            connected: set[str] | None = None) -> tuple[bytes, dict]:
    selected, reason = select_source(home, source)
    names = connected_outputs() if connected is None else connected
    if selected == "hyprland":
        displays = hypr_outputs(home, names)
    elif selected == "sway":
        displays = sway_outputs(home, names)
    else:
        displays = {}
    # The saved source may describe a profile not presently active. Do not
    # propagate its fractional scale into a new Umbriel session unverified.
    # When running Umbriel, the current physical output state takes priority,
    # including wdisplays scale corrections the user has just made.
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold()
    active_source = (selected == "hyprland" and desktop.startswith("hyprland")
                     or selected == "sway" and desktop.startswith("sway"))
    live_scales, vrr_capable = live_umbriel_output_features(names)
    # Only the native Umbriel profile chooses the initial workspace home.
    # Another compositor's disabled-output and workspace policies never do.
    home_output = workspace_home_output(home, names)
    lines = ["# Generated by Awtarchy from the saved " + selected + " profile.",
             "# Global workspaces 1-10 are persistent named identities, not output-local positions.",
             "# Only the chosen workspace home owns them initially; other outputs stay dynamic.",
             "# A transferred workspace keeps its name, so Alt+1 follows workspace 1 across displays.",
             "# Running Umbriel scale overrides saved profiles; otherwise 1.0 is the fallback.",
             "# Personal configurations are preserved by the managed-checksum staging process.",
             ""]
    for name in sorted(names):
        settings = dict(displays.get(name, {}))
        # Never import a disabled output from Hyprland or Sway; source
        # mode/geometry/transform are useful only for enabled connectors.
        settings.pop("enabled", None)
        # DPI is a compositor-specific preference. Hyprland's 1.25 scale
        # must not silently become Umbriel's 1.25 on the next fresh login.
        # A scale queried from a *running Umbriel* session is authoritative
        # for live staging; otherwise start at native 1.0, independently of
        # the selected Hyprland/Sway source display profile.
        settings["scale"] = live_scales.get(name, 1.0)
        # Source VRR preferences cannot prove that this Umbriel instance
        # supports adaptive sync. Keep them only when Umbriel reports a
        # supported physical output; otherwise leave VRR at native default.
        if name not in vrr_capable:
            settings.pop("vrr", None)
        settings["workspaces"] = (GLOBAL_WORKSPACE_NAMES.copy()
                                  if name == home_output else "dynamic")
        # Output opt-in alone does not force tearing: only clients that request
        # it (or match a game rule) may use asynchronous fullscreen flips.
        settings["tearing"] = True
        # Upstream already enables scanout by default; express the Awtarchy
        # latency policy explicitly without disabling the safety fallbacks.
        settings["direct_scanout"] = True
        # Enable low-stutter gaming only where Umbriel reports real adaptive
        # sync support. Preserve explicit "always"/"fullscreen_any" policies.
        if name in vrr_capable and "vrr" not in settings:
            settings["vrr"] = "fullscreen"
        lines.append("[output." + json.dumps(name) + "]")
        for field, value in settings.items():
            lines.append(field + " = " + json.dumps(value, ensure_ascii=True))
        lines.append("")
    result = ("\n".join(lines) + "\n").encode()
    tomllib.loads(result.decode("utf-8"))
    return result, {"source": selected, "selection": reason,
                    "outputs": len(displays), "keybinds": 0,
                    "live_scales": live_scales,
                    "vrr_capable": sorted(vrr_capable),
                    "workspace_home": home_output,
                    "connected_outputs": sorted(names)}


if __name__ == "__main__":
    import argparse
    import sys
    p = argparse.ArgumentParser()
    p.add_argument("--source", choices=["auto", "hyprland", "sway"], default="auto")
    p.add_argument("--show", action="store_true")
    args = p.parse_args()
    try:
        body, info = migrate(Path.home(), args.source)
        print("Migration source: " + info["source"] + " (" + info["selection"] + ")")
        print("Connected: " + ", ".join(info["connected_outputs"]))
        print("Translated: " + str(info["outputs"]) + " display outputs only")
        if args.show:
            print(body.decode())
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as e:
        print("Umbriel migration: " + str(e), file=sys.stderr)
        sys.exit(1)
