#!/usr/bin/env python3
"""Offline Umbriel display-scale status, persistence and rollback regressions."""
from contextlib import nullcontext
from decimal import Decimal
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compositors/umbriel/display-scale.py"
spec = importlib.util.spec_from_file_location("umbriel_display_scale", SCRIPT)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

native = (ROOT / "compositors/umbriel/native-config.toml").read_text()
assert '[include.optional]' in native
assert '"awtarchy/display-scales.toml"' in native
renderer = (ROOT / "compositors/umbriel/render-quickshell.py").read_text()
assert 'source.name == "DisplayScaleSettings.qml"' in renderer
assert "/umbriel/awtarchy/display-scale.py" in renderer
sync = (ROOT / "compositors/umbriel/sync.py").read_text()
assert '"display-scale.py"' in sync

with tempfile.TemporaryDirectory(prefix="umbriel-scale-") as temp:
    home = Path(temp) / "home"
    managed = home / ".config/umbriel/awtarchy"
    managed.mkdir(parents=True)
    config = home / ".config/umbriel/config.toml"
    override = managed / "display-scales.toml"
    config.write_text(native, encoding="utf-8")
    expected_owner = os.geteuid()
    if expected_owner == 0:
        expected_owner = 1000
        for path in (home, home / ".config", config.parent, managed, config):
            os.chown(path, expected_owner, expected_owner)

    live = {"DP-1": 1.0, "DP-2": 1.0}
    fault = {"validate": False, "reload": False, "ignore": False}
    resolutions = {"DP-1": (1920, 1080), "DP-2": (2560, 1440)}

    def fake_umbriel(*args):
        if args == ("outputs", "--json"):
            return json.dumps({"ok": [
                {"name": name, "enabled": True, "scale": live[name],
                 "modes": [{"width": width, "height": height, "current": True}],
                 "logical_size": {"width": round(width / live[name]),
                                  "height": round(height / live[name])}}
                for name, (width, height) in resolutions.items()
            ]})
        if args == ("config", "validate"):
            if fault["validate"]:
                raise subprocess.CalledProcessError(1, ["umbriel", *args])
            return ""
        if args == ("msg", "config-reload"):
            if fault["reload"]:
                raise subprocess.CalledProcessError(1, ["umbriel", *args])
            if not fault["ignore"]:
                values = helper.load_scales(override) if override.exists() else {}
                for name in live:
                    live[name] = float(values.get(name, Decimal("1")))
            return ""
        raise AssertionError("Unexpected Umbriel command: " + str(args))

    patch_uid = patch.object(helper.os, "geteuid", return_value=expected_owner)
    with patch_uid, patch.object(helper, "umbriel", side_effect=fake_umbriel):
        assert helper.output_status("DP-1") == {
            "scale": 1.0, "width": 1920, "height": 1080
        }
        try:
            helper.output_status("unplugged")
        except ValueError:
            pass
        else:
            raise AssertionError("Unknown output accepted")

        helper.set_scale(home, "DP-1", "1.25")
        assert live["DP-1"] == 1.25
        assert helper.load_scales(override) == {"DP-1": Decimal("1.25")}
        assert "[output.\"DP-1\"]" in override.read_text()

        helper.set_scale(home, "DP-2", "2.0")
        assert live == {"DP-1": 1.25, "DP-2": 2.0}
        assert helper.load_scales(override) == {
            "DP-1": Decimal("1.25"), "DP-2": Decimal("2")
        }

        helper.set_scale(home, "DP-1", "1.00")
        assert live["DP-1"] == 1.0
        assert helper.load_scales(override)["DP-1"] == Decimal("1")
        # The canonical format remains writable after a normalized numeric edit.
        helper.set_scale(home, "DP-1", "1.25")
        before = override.read_bytes()

        for scale in ("0.8", "4.1", "nan", "nope", "1.4"):
            try:
                helper.set_scale(home, "DP-1", scale)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid scale accepted: " + scale)
            assert override.read_bytes() == before
            assert live["DP-1"] == 1.25

        fault["validate"] = True
        try:
            helper.set_scale(home, "DP-2", "1.25")
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Invalid Umbriel config accepted")
        fault["validate"] = False
        assert override.read_bytes() == before
        assert live["DP-2"] == 2.0

        fault["reload"] = True
        try:
            helper.set_scale(home, "DP-2", "1.25")
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Umbriel reload failure accepted")
        fault["reload"] = False
        assert override.read_bytes() == before

        # No write if native config does not explicitly include this override.
        config.write_text('[include]\nfiles = ["awtarchy/config.toml"]\n')
        try:
            helper.set_scale(home, "DP-1", "1.5")
        except ValueError as error:
            assert "does not include" in str(error)
        else:
            raise AssertionError("Changed an untracked Umbriel configuration")
        assert override.read_bytes() == before
        config.write_text(native)

        # An unexpected personal file is never rewritten.
        override.write_text('[output."DP-1"]\nscale = 1.5\n# personalized\n')
        try:
            helper.set_scale(home, "DP-1", "1.5")
        except ValueError as error:
            assert "preserving" in str(error)
        else:
            raise AssertionError("Overwrote personalized scale configuration")
        assert "# personalized" in override.read_text()

print("PASS: Umbriel display scale preserves unrelated config and rolls back failed changes")
