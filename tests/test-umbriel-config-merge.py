#!/usr/bin/env python3
"""Direct edits, historical repair, conflicts and repeated Umbriel updates."""
from pathlib import Path
import hashlib
import json
import os
import sys
import tempfile
import tomllib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "compositors/umbriel"
sys.path.insert(0, str(SOURCE))
import sync
from config_merge import merge_config, stock_path

historical = next(p.read_bytes() for p in (SOURCE / "config-history").glob("*.toml")
                  if b'[layout]\nmode = "dwindle"\ngap = 6\n' in p.read_bytes()
                  and b'"Super+D" = "spawn bash ~/.config/umbriel/awtarchy/ipc.sh launcher toggle"' in p.read_bytes()
                  and b"awtarchy-umbriel-quickshell" not in p.read_bytes())
local = historical.replace(b"[layout]\n", b'[output.DP-1]\nmode = "2560x1440@165.080"\n\n\n[layout]\n', 1).replace(b"gap = 6\n", b"gap = 1\n", 1)
assert hashlib.sha256(local).hexdigest() == "5e3fcaf7762cad8fa3822e6a4df27b0dedb9692949f012cd48fb16ccb65fff82"
stock = (SOURCE / "config.toml").read_bytes()

# New native edge-resize default, preserving a pre-existing explicit opt-out.
edge_default = (b"[input]\n"
                b"# Resize tiled windows at movable edges without holding a modifier.\n"
                b"tiled_edge_resize = true\n\n")
assert tomllib.loads(stock.decode())["input"]["tiled_edge_resize"] is True
previous_edge_stock = stock.replace(edge_default, b"", 1)
assert previous_edge_stock != stock
for explicit in (False, True):
    with tempfile.TemporaryDirectory() as temp:
        state = Path(temp)
        stock_path(state, previous_edge_stock).write_bytes(previous_edge_stock)
        personal = previous_edge_stock.replace(
            b"[input.mouse]\n", b"[input]\ntiled_edge_resize = " +
            str(explicit).lower().encode() + b" # personal edge policy\n\n[input.mouse]\n", 1)
        personal = personal.replace(b"gap = 6\n", b"gap = 12\n", 1)
        updated, _ = merge_config(ROOT, state, hashlib.sha256(previous_edge_stock).hexdigest(),
                                  personal, stock)
        parsed = tomllib.loads(updated.decode())
        assert parsed["input"]["tiled_edge_resize"] is explicit
        assert parsed["layout"]["gap"] == 12
        assert b"# personal edge policy" in updated

# The immediately preceding stable-package profile can still be merged when
# the user changed an unrelated preference and the saved stock is absent.
previous_pip_stock = (SOURCE / "config-history/e199df380c3a88ad701e85ee6d0665d37b06d926c0dd6c20555f7c561eab3be7.toml").read_bytes()
assert hashlib.sha256(previous_pip_stock).hexdigest() == "e199df380c3a88ad701e85ee6d0665d37b06d926c0dd6c20555f7c561eab3be7"
with tempfile.TemporaryDirectory() as temp:
    personal = previous_pip_stock.replace(b"gap = 6\n", b"gap = 12\n", 1)
    merged, _ = merge_config(ROOT, Path(temp), hashlib.sha256(previous_pip_stock).hexdigest(), personal, stock)
    cfg = tomllib.loads(merged.decode())
    assert cfg["layout"]["gap"] == 12
    assert cfg["keybinds"]["Super+Equal"] == "zoom-in"
    assert any(rule.get("default_pinned") is True for rule in cfg["window_rule"])

# The exact immediately preceding Git-package profile remains a trusted
# merge ancestor, including for independent direct edits during cutover.
legacy_stock = (SOURCE / "config-history" / "d1ce0b2296734512c87cc831783ad8446bc3898711c51d7b4158cfb379086a28.toml").read_bytes()
assert hashlib.sha256(legacy_stock).hexdigest() == "d1ce0b2296734512c87cc831783ad8446bc3898711c51d7b4158cfb379086a28"
with tempfile.TemporaryDirectory() as temp:
    personal = legacy_stock.replace(b"gap = 6\n", b"gap = 12\n", 1) + b"\n# personal migration comment\n"
    merged, _ = merge_config(ROOT, Path(temp), hashlib.sha256(legacy_stock).hexdigest(), personal, stock)
    assert tomllib.loads(merged.decode())["layout"]["gap"] == 12
    assert b"# personal migration comment" in merged
    assert b"workspace-switch --name " not in merged
    assert tomllib.loads(merged.decode())["keybinds"]["Super+1"] == "workspace-switch 1 --create"


# Migrate both historical Qalc commands: the original non-autocalculating
# invocation and the later Hyprland-dependent wrapper. Native Umbriel must
# not need Hyprland files. Preserve unrelated user edits in both migrations.
qalc_new = b"spawn foot --app-id awtarchy-qalc --title Qalc qalc -s 'autocalc on'"
qalc_legacy = (
    b"spawn foot --app-id awtarchy-qalc qalc",
    b"spawn foot --app-id awtarchy-qalc --title Qalc bash ~/.config/hypr/scripts/qalc-terminal.sh",
)
qalc_keys = {"Alt+Shift+C", "Super+Shift+C", "submap[noalt],Super+Shift+C",
             "submap[vm],Super+Alt+C"}

def assert_qalc_bindings(data):
    bindings = tomllib.loads(data.decode())["keybinds"]
    assert {key for key, action in bindings.items() if action == qalc_new.decode()} == qalc_keys
    assert b"qalc-terminal.sh" not in data

assert_qalc_bindings(stock)
assert stock.count(qalc_new) == 4
for qalc_old in qalc_legacy:
    qalc_previous = stock.replace(qalc_new, qalc_old)
    with tempfile.TemporaryDirectory() as temp:
        state = Path(temp)
        stock_path(state, qalc_previous).write_bytes(qalc_previous)
        personal = qalc_previous.replace(b"gap = 6\n", b"gap = 12\n", 1)
        updated, _ = merge_config(ROOT, state, hashlib.sha256(qalc_previous).hexdigest(),
                                  personal, stock)
        assert_qalc_bindings(updated)
        assert updated.count(qalc_new) == 4 and qalc_old not in updated
        assert tomllib.loads(updated.decode())["layout"]["gap"] == 12


# Direct modifier edits on the immediate previous stock must migrate without
# losing unrelated personal settings or subsequent mode-specific edits.
previous_modifier_stock = (SOURCE / "config-history" / "50ec3e8146218028ab90519b01e04db258c5e0b786be76ef6f25e49e5475deb8.toml").read_bytes()
with tempfile.TemporaryDirectory() as temp:
    state = Path(temp)
    personal = previous_modifier_stock.replace(b'mod_key = "Super"\n',
                                              b'mod_key = "Ctrl" # my modifier\n', 1)
    personal = personal.replace(b"gap = 6\n", b"gap = 12\n", 1)
    migrated, _ = merge_config(ROOT, state, hashlib.sha256(previous_modifier_stock).hexdigest(),
                               personal, stock)
    assert tomllib.loads(migrated.decode())["general"]["mod_key"] == "Ctrl"
    assert b'# my modifier # Awtarchy default mode' in migrated
    assert b'# mod_key = "Super" # Awtarchy alternate modes' in migrated
    assert tomllib.loads(migrated.decode())["layout"]["gap"] == 12
    switched = migrated.replace(b'mod_key = "Ctrl" # my modifier # Awtarchy default mode',
                                b'# mod_key = "Ctrl" # my modifier # Awtarchy default mode')
    switched = switched.replace(b'# mod_key = "Super" # Awtarchy alternate modes',
                                  b'mod_key = "Super" # Awtarchy alternate modes')
    stock_path(state, stock).write_bytes(stock)
    next_stock = stock.replace(b"drag_opacity = 1.0\n", b"drag_opacity = 0.9\n", 1)
    updated, _ = merge_config(ROOT, state, hashlib.sha256(stock).hexdigest(),
                              switched, next_stock)
    assert b'# mod_key = "Ctrl" # my modifier # Awtarchy default mode' in updated
    assert tomllib.loads(updated.decode())["general"]["mod_key"] == "Super"
    assert tomllib.loads(updated.decode())["appearance"]["drag_opacity"] == 0.9


# Picker rule must merge into the immediate previous stock without losing
# a personal layout setting, including updates from the testing candidate.
picker_previous = (SOURCE / "config-history" / "99cd520e22fcde5ede4b973cae0605deabf330beb3d641f5a0b20bce964e0d94.toml").read_bytes()
assert hashlib.sha256(picker_previous).hexdigest() == "99cd520e22fcde5ede4b973cae0605deabf330beb3d641f5a0b20bce964e0d94"
with tempfile.TemporaryDirectory() as temp:
    personal = picker_previous.replace(b"gap = 6\n", b"gap = 12\n", 1)
    assert personal != picker_previous
    merged, _ = merge_config(ROOT, Path(temp), hashlib.sha256(picker_previous).hexdigest(),
                             personal, stock)
    cfg = tomllib.loads(merged.decode())
    assert cfg["layout"]["gap"] == 12
    picker = [rule for rule in cfg["window_rule"]
              if rule.get("match", {}).get("title") == "^Choose (login|lock|unlock) sound$"]
    assert len(picker) == 1 and picker[0]["default_floating"] is True

# The rc.2 config must accept the narrowly scoped screenshot exception while
# preserving unrelated local layout preferences.
with tempfile.TemporaryDirectory() as temp:
    rc2 = (SOURCE / "config-history" / "3c690548f3b8292cfdd4b102069cbda6bec0083655f53a34e29f41231f60b72a.toml").read_bytes()
    personal = rc2.replace(b"gap = 6\n", b"gap = 12\n", 1)
    merged, _ = merge_config(ROOT, Path(temp), hashlib.sha256(rc2).hexdigest(), personal, stock)
    cfg = tomllib.loads(merged.decode())
    assert cfg["layout"]["gap"] == 12
    rule = next(r for r in cfg["window_rule"]
                if r.get("match", {}).get("title") == "^Awtarchy Theme Manager$")
    assert rule["match"]["app_id"] == "^awtarchy-umbriel-quickshell$"
    assert rule["block_capture"] is False

# A user updating from the previous stock with unrelated personal settings
# must receive the silent move changes without losing those settings.
previous = (SOURCE / "config-history" / "507a77719baf610b56bb0852ee4e3e1a7f18c8d035ea4f87304c1ee153fb1cc3.toml").read_bytes()
assert hashlib.sha256(previous).hexdigest() == "507a77719baf610b56bb0852ee4e3e1a7f18c8d035ea4f87304c1ee153fb1cc3"
with tempfile.TemporaryDirectory() as temp:
    personal = previous.replace(b"gap = 6\n", b"gap = 12\n", 1)
    assert personal != previous
    updated, _ = merge_config(ROOT, Path(temp), hashlib.sha256(previous).hexdigest(),
                              personal, stock)
    parsed = tomllib.loads(updated.decode())
    assert parsed["layout"]["gap"] == 12
    assert parsed["keybinds"]["Super+Shift+1"] == "window-move-to-workspace-silent 1 --create"

with tempfile.TemporaryDirectory() as tmp:
    state = Path(tmp)
    merged, reason = merge_config(ROOT, state, None, local, stock)
    assert reason == "recovered historical baseline"
    cfg = tomllib.loads(merged.decode())
    assert cfg["layout"]["gap"] == 1
    assert cfg["output"]["DP-1"]["mode"] == "2560x1440@165.080"
    assert cfg["input"]["keyboard"]["numlock_toggle"] is False
    assert cfg["environment"]["QT_QPA_PLATFORMTHEME"] == "qt5ct:qt6ct"
    assert cfg["environment"]["QT6CT_PLATFORM_PLUGIN"] == "qt6ct"
    assert cfg["keybinds"]["Super+F"] == "window-toggle-floating"
    assert "/awtarchy/scripts/ipc.sh" in cfg["keybinds"]["Super+D"]
    assert any(r.get("title_bar") == "off" and r.get("match", {}).get("app_id") ==
               "^awtarchy-umbriel-quickshell$" for r in cfg["window_rule"])
    stock_path(state, stock).write_bytes(stock)
    edited = merged.replace(b"gap = 1\n", b"gap = 2\n", 1) + b"\n# personal comment\n"
    target = stock.replace(b"drag_opacity = 1.0\n", b"drag_opacity = 0.9\n", 1)
    again, reason = merge_config(ROOT, state, hashlib.sha256(stock).hexdigest(), edited, target)
    cfg = tomllib.loads(again.decode())
    assert cfg["layout"]["gap"] == 2
    assert cfg["appearance"]["drag_opacity"] == 0.9
    assert b"# personal comment" in again
    for bad, upstream, recorded in (
        (edited, stock.replace(b"gap = 6\n", b"gap = 4\n", 1), hashlib.sha256(stock).hexdigest()),
        (b"[unknown]\nfoo = true\n", stock, None),
        (edited, target, "0"*64),
    ):
        try:
            merge_config(ROOT, state, recorded, bad, upstream)
        except ValueError:
            pass
        else:
            raise AssertionError("Unsafe merge accepted")

with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp) / "home"
    home.mkdir()
    with patch.object(sync.os, "geteuid", return_value=1000) if os.geteuid() == 0 else patch.object(sync.os, "geteuid", wraps=os.geteuid):
        sync.reconcile(ROOT, home, "apply")
        primary = home / ".config/umbriel/awtarchy/config/config.toml"
        state = home / ".local/state/awtarchy"
        manifest = state / "umbriel-managed-baseline.json"
        data = json.loads(manifest.read_text())
        key = str(primary.relative_to(home))
        data["hashes"].pop(key)
        data.pop("config_base_sha256")
        manifest.write_text(json.dumps(data))
        primary.write_bytes(local)
        display = primary.parent / "display.toml"
        display.write_text('[output."DP-1"]\nscale = 1.0\n')
        before = manifest.read_bytes()
        sync.reconcile(ROOT, home, "preview")
        assert primary.read_bytes() == local and manifest.read_bytes() == before
        sync.reconcile(ROOT, home, "apply")
        assert primary.read_bytes() == merged
        assert any(p.read_bytes() == local for p in primary.parent.glob("config.toml.backup-*"))
        record = json.loads(manifest.read_text())
        assert key not in record["hashes"], "Personal file must not be stock-repair authority"
        assert record["config_base_sha256"] == hashlib.sha256(stock).hexdigest()
        assert stock_path(state, stock).read_bytes() == stock
        assert display.read_text() == '[output."DP-1"]\nscale = 1.0\n'
        sync.reconcile(ROOT, home, "apply")
        assert primary.read_bytes() == merged
        # The next immutable release updates untouched defaults while
        # preserving both migrated preferences and new direct edits.
        edited = merged.replace(b"gap = 1\n", b"gap = 2\n", 1) + b"\n# personal comment\n"
        primary.write_bytes(edited)
        original_desired = sync.desired_files

        def newer_release(repo, target_home, stage, *, native_validation=True):
            files = original_desired(repo, target_home, stage, native_validation=native_validation)
            files[primary] = files[primary].replace(
                b"drag_opacity = 1.0\n", b"drag_opacity = 0.9\n", 1)
            return files

        # Fail after the manifest rename, when both the merged personal
        # config and the new stock baseline have already reached disk.
        old_manifest = manifest.read_bytes()
        real_write = sync.atomic_write
        def fail_after_manifest(path, body, backup):
            real_write(path, body, backup)
            if path == manifest:
                raise OSError("injected Umbriel manifest failure")
        with patch.object(sync, "desired_files", side_effect=newer_release), \
             patch.object(sync, "atomic_write", side_effect=fail_after_manifest):
            try:
                sync.reconcile(ROOT, home, "apply")
            except OSError as error:
                assert "injected Umbriel manifest failure" in str(error)
            else:
                raise AssertionError("Injected Umbriel write failure reported success")
        assert primary.read_bytes() == edited
        assert manifest.read_bytes() == old_manifest
        assert display.read_text() == '[output."DP-1"]\nscale = 1.0\n'
        assert not (state / "compositor-transaction").exists()

        with patch.object(sync, "desired_files", side_effect=newer_release):
            sync.reconcile(ROOT, home, "apply")
            result = primary.read_bytes()
            config = tomllib.loads(result.decode())
            assert config["layout"]["gap"] == 2
            assert config["output"]["DP-1"]["mode"] == "2560x1440@165.080"
            assert config["appearance"]["drag_opacity"] == 0.9
            assert b"# personal comment" in result
            record = json.loads(manifest.read_text())
            assert key not in record["hashes"]
            assert record["config_base_sha256"] == hashlib.sha256(target).hexdigest()
            assert stock_path(state, target).read_bytes() == target
            sync.reconcile(ROOT, home, "apply")
            assert primary.read_bytes() == result
            assert json.loads(manifest.read_text()) == record
        # Fail before any shell staging if the ancestor is unknown.
        data = json.loads(manifest.read_text())
        data["config_base_sha256"] = "0"*64
        manifest.write_text(json.dumps(data))
        manager = home / ".config/umbriel/awtarchy/scripts/quickshell.sh"
        manager.unlink()
        try:
            sync.reconcile(ROOT, home, "apply")
        except ValueError:
            pass
        else:
            raise AssertionError("Unknown ancestor did not block update")
        assert not manager.exists() and primary.read_bytes() == result

        # Clean reset bypasses the unknown merge ancestor, but never backups,
        # native validation, the transaction, or separately owned settings.
        primary.write_bytes(b"invalid local TOML\n")
        manager.write_bytes(b"# personal manager\n")
        qml = home / ".config/quickshell/awtarchy-umbriel/Bar.qml"
        qml.write_bytes(b"// personal bar\n")
        optional = primary.parent / "display-settings.toml"
        optional.write_text("# independently saved display overrides\n")
        unknown = primary.parent / "my-personal.toml"
        unknown.write_text("# personal file\n")
        before = {p: p.read_bytes() for p in
                  (primary, manager, qml, display, optional, unknown, manifest)}
        sync.reconcile(ROOT, home, "preview", reset_managed=True)
        assert all(p.read_bytes() == data for p, data in before.items())
        with patch.object(sync, "atomic_write", side_effect=fail_after_manifest):
            try:
                sync.reconcile(ROOT, home, "apply", reset_managed=True)
            except OSError as error:
                assert "injected Umbriel manifest failure" in str(error)
            else:
                raise AssertionError("Injected reset failure reported success")
        assert all(p.read_bytes() == data for p, data in before.items())
        assert not (state / "compositor-transaction").exists()
        sync.reconcile(ROOT, home, "apply", reset_managed=True)
        with tempfile.TemporaryDirectory() as stage:
            expected = sync.desired_files(ROOT, home, Path(stage))
        for p in (primary, manager, qml):
            assert p.read_bytes() == expected[p]
            assert any(b.read_bytes() == before[p] for b in p.parent.glob(p.name + ".backup-*"))
        for p in (display, optional, unknown):
            assert p.read_bytes() == before[p]
        record = json.loads(manifest.read_text())
        assert record["hashes"][key] == hashlib.sha256(stock).hexdigest()
        assert record["config_base_sha256"] == hashlib.sha256(stock).hexdigest()
        assert (state / "umbriel-config-update-status").read_text() == "current\n"
        primary.write_bytes(stock + b"\n# post-reset personal setting\n")
        sync.reconcile(ROOT, home, "apply")
        assert b"# post-reset personal setting" in primary.read_bytes()
        qml.unlink()
        qml.symlink_to(unknown)
        local_after = primary.read_bytes()
        try:
            sync.reconcile(ROOT, home, "apply", reset_managed=True)
        except ValueError:
            pass
        else:
            raise AssertionError("Linked reset target accepted")
        assert qml.is_symlink() and primary.read_bytes() == local_after

print("PASS: historical Umbriel recovery, direct edits, backups, stock snapshots, conflicts and repeated updates")
