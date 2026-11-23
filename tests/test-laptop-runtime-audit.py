#!/usr/bin/env python3
"""Isolated no-write, redaction, and incomplete-evidence contract."""
import importlib.util
import json
from pathlib import Path
import tempfile
from unittest import mock

script = Path(__file__).with_name("laptop-runtime-audit.py")
spec = importlib.util.spec_from_file_location("awtarchy_laptop_probe", script)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def write(home, name, text):
    target = home / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def snapshot(home):
    return {str(path.relative_to(home)): path.read_bytes()
            for path in home.rglob("*") if path.is_file() and not path.is_symlink()}


with tempfile.TemporaryDirectory(prefix="awtarchy-laptop-audit-") as temp:
    home = Path(temp) / "home"
    config = home / ".config"
    config.mkdir(parents=True)
    write(home, ".config/umbriel/config.toml",
          '[include]\nfiles = ["awtarchy/config/config.toml"]\n')
    write(home, ".config/umbriel/awtarchy/config/config.toml", "[keybinds]\n")
    write(home, ".config/sway/config", "include awtarchy/config/config\n")
    write(home, ".config/sway/awtarchy/config/config",
          "include ../../workspaces\n")
    write(home, ".config/sway/outputs", "")
    write(home, ".config/sway/workspaces", "")
    write(home, ".config/umbriel/awtarchy/config/display.toml", "")
    for comp in ("sway", "umbriel"):
        for section in ("config", "scripts", "assets"):
            (config / comp / "awtarchy" / section).mkdir(parents=True, exist_ok=True)
        write(home, f".local/state/awtarchy/{comp}-managed-baseline.json", "{}")
    for name in probe.SHARED:
        write(home, ".config/awtarchy/scripts/" + name, "#!/bin/sh\n")
    write(home, ".config/awtarchy/scripts/private-user-file",
          "NEVER_PUBLISH_SECRET")
    secret = write(home, "private-target", "NEVER_PUBLISH_SECRET")
    (config / "awtarchy/scripts/linked-file").symlink_to(secret)

    def mocked_query(argv):
        if argv[:4] == ["umbriel", "config", "validate", "-c"]:
            return True, "{}"
        key = tuple(argv)
        if key == ("umbriel", "config", "get", "window_rule", "--json"):
            return True, json.dumps({"value": [{
                "match": {"app_id": probe.APP_ID}, "block_capture": True
            }]})
        if key == ("umbriel", "color", "--json"):
            return True, '{"ok":[]}'
        if key == ("umbriel", "outputs", "--json"):
            return True, '{"ok":[{"name":"LVDS-1"}]}'
        if key == ("umbriel", "windows", "--json"):
            return True, json.dumps({"ok": [
                {"app_id": "com.obsproject.Studio", "workspace": "LVDS-1:10",
                 "title": "NEVER_PUBLISH_SECRET"},
                {"app_id": "dev.noctalia.UmbrielSharePicker",
                 "workspace": "LVDS-1:1", "floating": True,
                 "title": "NEVER_PUBLISH_SECRET"},
                {"app_id": "unrelated", "title": "NEVER_PUBLISH_SECRET"}
            ]})
        if key[0] == "systemctl":
            return False, ""
        raise AssertionError("Unexpected command: " + repr(argv))

    env = {"XDG_CONFIG_HOME": str(config), "XDG_CURRENT_DESKTOP": "umbriel",
           "WAYLAND_DISPLAY": "wayland-1", "TOKEN": "NEVER_PUBLISH_SECRET"}
    before = snapshot(home)
    with mock.patch.object(probe.shutil, "which", return_value="/usr/bin/umbriel"), \
         mock.patch.object(probe, "query", side_effect=mocked_query), \
         mock.patch.object(probe.subprocess, "run", return_value=mock.Mock(
             returncode=0, stdout="a" * 40 + "\n")):
        result = probe.report(home, env, Path(temp))
    assert snapshot(home) == before, "Probe altered a personal file"
    assert result["source_sha"] == "a" * 40
    for issue in ("347", "348", "349", "352", "354", "355", "383", "386", "397"):
        assert result["checks"][issue]["status"] == "observed", issue
    assert result["checks"]["397"]["windows"] == [
        {"role": "obs", "workspace": "10", "floating": False,
         "active": False, "has_parent": False},
        {"role": "picker", "workspace": "1", "floating": True,
         "active": False, "has_parent": False},
    ]
    raw = json.dumps(result)
    assert "NEVER_PUBLISH_SECRET" not in raw
    assert str(home) not in raw
    assert "LVDS-1" not in raw
    assert probe.content(config / "awtarchy/scripts/linked-file") is None

    with mock.patch.object(probe.shutil, "which", return_value=None), \
         mock.patch.object(probe.subprocess, "run", side_effect=OSError):
        absent = probe.report(home, {"XDG_CURRENT_DESKTOP": "umbriel"}, Path(temp))
    for issue in ("383", "386", "397"):
        assert absent["checks"][issue]["status"] == "not-tested"

try:
    probe.query(["pacman", "-Syu", "--noconfirm"])
except ValueError:
    pass
else:
    raise AssertionError("Mutating package commands must be refused")

assert probe.workspace("LVDS-1:10") == "10"
assert probe.workspace("some private title") == "unknown"
print("PASS: laptop evidence probe is read-only, sanitized and inconclusive when offline")
