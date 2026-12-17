#!/usr/bin/env python3
"""Prevent Sway update regressions that omit newly required generated QML.

This stages a complete, isolated fake home and real renderer output. It does
not modify the developer's actual Sway, Hyprland, or Quickshell files.
"""
import hashlib
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / "compositors/sway/sync.py"
sys.path.insert(0, str(SYNC.parent))
import sync as sway_sync

def digest(data):
    return hashlib.sha256(data).hexdigest()

with tempfile.TemporaryDirectory(prefix="sway-update-test-") as tmp:
    base = Path(tmp)
    home = base / "home"
    home.mkdir()
    state = home / ".local/state/awtarchy"
    state.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="sway-render-test-") as stage:
        desired = sway_sync.expected_files(ROOT, home, Path(stage))

    # Confirm the generated native theme manager retains the named
    # surface used by both menus and the compositor-specific Escape route.
    picker = desired[home / ".config/quickshell/awtarchy-sway/ThemePicker.qml"].decode()
    assert 'FloatingWindow {\n        id: pickerWindow' in picker
    assert 'id: pickerSurface\n            Keys.onEscapePressed: root.close()' in picker
    assert 'id: appColorsMenu' in picker and 'parent: pickerSurface' in picker
    assert 'id: themeWallpaperMenu' in picker
    assert 'id: gridViewport' in picker

    desktop_tools = home / ".config/sway/awtarchy/scripts/desktop-tools.py"
    assert desired[desktop_tools] == (ROOT / "compositors/desktop-tools.py").read_bytes()

    # Screenshot audio is required by Sway capture and Sound Settings.
    # This must be present in the updater inventory, not just setup.sh.
    screenshot_helper = home / ".config/sway/awtarchy/scripts/screenshot_sound.sh"
    assert screenshot_helper in desired, "Sway update omitted screenshot_sound.sh"
    assert desired[screenshot_helper] == (
        ROOT / "config/hypr/scripts/screenshot_sound.sh"
    ).read_bytes()

    shared_restore = home / ".config/awtarchy/scripts/quickshell_theme_restore.sh"
    assert shared_restore in desired
    assert desired[shared_restore] == (ROOT / "config/awtarchy/scripts/quickshell_theme_restore.sh").read_bytes()
    shared_foot = home / ".config/awtarchy/scripts/foot_theme_live.py"
    assert shared_foot in desired
    assert desired[shared_foot] == (ROOT / "config/awtarchy/scripts/foot_theme_live.py").read_bytes()
    shared_sound = home / ".config/awtarchy/scripts/screenshot_sound.sh"
    assert shared_sound in desired
    assert desired[shared_sound] == (ROOT / "config/awtarchy/scripts/screenshot_sound.sh").read_bytes()
    terminal_helper = home / ".config/awtarchy/scripts/default_terminal.sh"
    assert terminal_helper in desired
    assert desired[terminal_helper] == (ROOT / "config/awtarchy/scripts/default_terminal.sh").read_bytes()
    shared_path = home / ".config/awtarchy/scripts/default_applications.py"
    assert shared_path in desired
    assert desired[shared_path] == (
        ROOT / "config/awtarchy/scripts/default_applications.py").read_bytes()
    assert home / ".config/sway/awtarchy/config/outputs" in desired
    assert home / ".config/sway/workspaces" in desired
    tty = home / ".local/bin/sway"
    native = home / ".config/sway/config"
    assert native in desired
    assert desired[native] == (ROOT / "compositors/sway/native-config").read_bytes()
    assert tty in desired
    assert desired[tty] == (ROOT / "compositors/sway/tty-launch.sh").read_bytes()
    # The source stub must remain separate from the user's saved output data.
    assert desired[home / ".config/sway/awtarchy/config/outputs"].startswith(b"#")
    assert desired[home / ".config/sway/workspaces"].startswith(b"#")
    manager_path = home / ".local/share/awtarchy/awtarchy-compositor-manager.sh"
    assert manager_path in desired
    missing = home / ".config/quickshell/awtarchy-sway/SwayFlyoutWindow.qml"
    assert missing in desired, "Sway renderer must provide a layer-shell popup module"
    baseline = {}
    for path, contents in desired.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if path == missing:
            continue
        path.write_bytes(contents)
        if path == tty:
            # Real setup.sh uses install -m 0755, not a bare write.
            path.chmod(0o755)
        baseline[str(path.relative_to(home))] = digest(contents)
    manifest = state / "sway-managed-baseline.json"
    # Simulate an existing v4.2.0 Sway installation with no TTY shim and
    # no ~/.local/bin directory. The updater must create the command safely.
    tty.unlink()
    tty.parent.rmdir()
    baseline.pop(str(tty.relative_to(home)))
    manifest.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")

    def run(mode, reset=False):
        output = io.StringIO()
        # CI runs its Arch container as root. The real updater must reject
        # root, so emulate only the current uid while exercising its real
        # main() implementation against an isolated temporary home.
        with patch.dict(os.environ, {"HOME": str(home)}), \
             patch.object(sway_sync.os, "geteuid", return_value=1000), \
             patch.object(sys, "argv", [str(SYNC), mode, "--repo", str(ROOT)] +
                          (["--reset-managed"] if reset else [])), \
             redirect_stdout(output):
            sway_sync.main()
        return output.getvalue()

    report = run("review")
    assert "WOULD INSTALL: .config/quickshell/awtarchy-sway/SwayFlyoutWindow.qml" in report, report
    assert not missing.exists()
    assert "WOULD INSTALL: .local/bin/sway" in report
    assert not tty.parent.exists()
    applied = run("apply")
    assert "INSTALL: .config/quickshell/awtarchy-sway/SwayFlyoutWindow.qml" in applied, applied
    assert "INSTALL: .local/bin/sway" in applied, applied
    assert missing.read_bytes() == desired[missing]
    assert tty.read_bytes() == desired[tty]
    assert tty.stat().st_mode & 0o111, "New Sway TTY command must be executable"
    updated = json.loads(manifest.read_text())
    assert updated[str(tty.relative_to(home))] == digest(desired[tty])
    # Repair missing files only when the baseline proves they were installed
    # as Sway-managed assets. Regression: missing wallpaper and sched-ext
    # helpers used to stay broken after an otherwise successful update.
    recovery = tuple(sorted(sway_sync.MISSING_STOCK_RECOVERY_KEYS))
    for key in recovery:
        path = home / key
        assert path.exists() and key in updated, key
        path.unlink()
    review = run("review")
    for key in recovery:
        assert "WOULD RESTAGE: " + key in review, (key, review)
        assert not (home / key).exists(), "Review must be read-only"
    report = run("apply")
    for key in recovery:
        assert "RESTAGE: " + key in report, (key, report)
        path = home / key
        assert path.read_bytes() == desired[path]
        assert json.loads(manifest.read_text())[key] == digest(desired[path])
    # A deliberately customized helper remains personal and must not be
    # replaced even when the old baseline still identifies its path.
    personalized = home / recovery[0]
    personalized.write_bytes(b"#!/usr/bin/env bash\necho personal\n")
    assert "PRESERVE modified file" in run("apply")
    assert personalized.read_bytes() == b"#!/usr/bin/env bash\necho personal\n"
    # An older installed baseline may not yet know these four helpers. The
    # Sway-private path and current setup manifest prove their managed role,
    # so a missing required file is safely staged and becomes tracked.
    untracked_key = recovery[1]
    untracked = home / untracked_key
    untracked.unlink()
    untracked_baseline = json.loads(manifest.read_text())
    untracked_baseline.pop(untracked_key)
    manifest.write_text(json.dumps(untracked_baseline, indent=2) + "\n")
    review = run("review")
    assert "WOULD RESTAGE: " + untracked_key in review
    assert not untracked.exists()
    assert "RESTAGE: " + untracked_key in run("apply")
    assert untracked.read_bytes() == desired[untracked]
    assert json.loads(manifest.read_text())[untracked_key] == digest(desired[untracked])
    # #349: A missing source-listed helper in a verified private Sway tree
    # is known stock, not an unknown user file. Restage it without adopting
    # a preexisting customized or linked file.
    untracked = home / ".config/sway/awtarchy/scripts/quicksettings.py"
    untracked_key = str(untracked.relative_to(home))
    untracked.unlink()
    untracked_baseline = json.loads(manifest.read_text())
    untracked_baseline.pop(untracked_key)
    manifest.write_text(json.dumps(untracked_baseline, indent=2) + "\n")
    assert "WOULD INSTALL: " + untracked_key in run("review")
    assert not untracked.exists()
    assert "INSTALL: " + untracked_key in run("apply")
    assert untracked.read_bytes() == desired[untracked]
    assert json.loads(manifest.read_text())[untracked_key] == digest(desired[untracked])
    # Isolate the remainder of the existing baseline-recording tests from
    # the deliberately personalized helper used in this regression.
    personalized.write_bytes(desired[personalized])
    # Native Sway entrypoint customizations are always preserved.
    native.write_text("# personal Sway config\\nset $mod Mod4\\n")
    assert "PRESERVE modified file: .config/sway/config" in run("review")
    run("apply")
    assert native.read_text() == "# personal Sway config\\nset $mod Mod4\\n"
    # Saved Sway outputs/workspaces belong to the user after customization.
    custom_outputs = home / ".config/sway/awtarchy/config/outputs"
    custom_workspaces = home / ".config/sway/workspaces"
    custom_outputs.write_text(
        "output DP-1 mode 1920x1080@400.002Hz position 0 1080 scale 1\n")
    custom_workspaces.write_text("workspace 1 output DP-1\n")
    assert "PRESERVE modified file" in run("review")
    run("apply")
    assert custom_outputs.read_text().startswith("output DP-1 mode 1920")
    assert custom_workspaces.read_text() == "workspace 1 output DP-1\n"
    key = str(missing.relative_to(home))
    assert updated[key] == digest(desired[missing])


    # Explicit clean reset changes only the private source-listed files;
    # preserve custom native entrypoint, separate outputs and workspaces.
    primary = home / ".config/sway/awtarchy/config/config"
    qml = missing
    unknown = primary.parent / "my-personal.conf"
    unknown.write_bytes(b"# independent user file\n")
    primary.write_bytes(desired[primary] + b"\n# personal config\n")
    qml.write_bytes(b"// personal QML\n")
    personalized.write_bytes(b"# personal script\n")
    # The normal manifest already records most stock hashes; force an actual
    # manifest replacement by simulating a previously untracked private file.
    reset_baseline = json.loads(manifest.read_text())
    reset_baseline.pop(str(qml.relative_to(home)))
    manifest.write_text(json.dumps(reset_baseline, indent=2) + "\n")
    before_reset = {p: p.read_bytes() for p in
                    (primary, qml, personalized, native, custom_outputs,
                     custom_workspaces, unknown, manifest)}
    with patch.object(sway_sync, "validate_sway_config") as check:
        assert "WOULD RESET: " in run("review", reset=True)
        check.assert_called_once_with(primary, desired[primary])
        assert all(p.read_bytes() == data for p, data in before_reset.items())
        real_write = sway_sync.atomic_replace
        def reject_reset_manifest(path, body):
            real_write(path, body)
            if path == manifest:
                raise OSError("injected reset manifest failure")
        with patch.object(sway_sync, "atomic_replace", side_effect=reject_reset_manifest):
            try:
                run("apply", reset=True)
            except OSError as error:
                assert "injected reset manifest failure" in str(error)
            else:
                raise AssertionError("Failed Sway reset reported success")
        assert all(p.read_bytes() == data for p, data in before_reset.items())
        assert not (state / "compositor-transaction").exists()
        assert "RESET: " in run("apply", reset=True)
    for p in (primary, qml, personalized):
        assert p.read_bytes() == desired[p]
        assert any(b.read_bytes() == before_reset[p] for b in p.parent.glob(p.name + ".backup-*"))
    for p in (native, custom_outputs, custom_workspaces, unknown):
        assert p.read_bytes() == before_reset[p]
    primary.write_bytes(desired[primary] + b"\n# new personal config\n")
    run("apply")
    assert primary.read_bytes().endswith(b"# new personal config\n")
    primary.write_bytes(desired[primary])

    # First-time Hyprmoncfg workspace import must not prevent the initial
    # baseline from being recorded or make a personal layout managed.
    old_baseline = manifest.read_text()
    tty.write_bytes(b"#!/usr/bin/env bash\necho custom sway launcher\n")
    custom_workspaces.write_text("workspace 2 output DP-3\n")
    manifest.unlink()
    run("record")
    imported_baseline = json.loads(manifest.read_text())
    assert ".config/sway/workspaces" not in imported_baseline
    assert ".local/bin/sway" not in imported_baseline
    assert ".config/sway/awtarchy/config/outputs" not in imported_baseline
    assert custom_workspaces.read_text() == "workspace 2 output DP-3\n"
    assert tty.read_bytes().startswith(b"#!/usr/bin/env bash\necho custom")
    assert "PRESERVE modified file" in run("review")
    assert "PRESERVE modified file" in run("apply")
    assert custom_workspaces.read_text() == "workspace 2 output DP-3\n"

    # A user-defined sway symlink is preserved, never followed or adopted.
    tty.unlink()
    custom_entry = home / "personal-sway-entry"
    custom_entry.write_bytes(b"#!/usr/bin/env bash\necho personal\n")
    tty.symlink_to(custom_entry)
    manifest.unlink()
    run("record")
    assert ".local/bin/sway" not in json.loads(manifest.read_text())
    assert "PRESERVE custom Sway command symlink" in run("review")
    assert "PRESERVE custom Sway command symlink" in run("apply")
    assert tty.is_symlink() and tty.resolve() == custom_entry
    assert custom_entry.read_bytes() == b"#!/usr/bin/env bash\necho personal\n"
    tty.unlink()
    tty.write_bytes(b"#!/usr/bin/env bash\necho custom sway launcher\n")
    manifest.write_text(old_baseline)

    # A personal workspace/output file can deliberately contain exactly the
    # stock stub. Do not acquire ownership just because the bytes match.
    display_paths = (custom_outputs, custom_workspaces)
    original_display = {path: path.read_bytes() for path in display_paths}
    before_display_manifest = manifest.read_bytes()
    display_baseline = json.loads(before_display_manifest)
    for path in display_paths:
        display_baseline.pop(str(path.relative_to(home)), None)
        path.write_bytes(desired[path])
    manifest.write_text(json.dumps(display_baseline) + "\n")
    report = run("review")
    for path in display_paths:
        assert "PRESERVE user-owned Sway display/workspace file: " + str(path.relative_to(home)) in report
    run("apply")
    display_future = dict(desired)
    for path in display_paths:
        assert str(path.relative_to(home)) not in json.loads(manifest.read_text())
        display_future[path] = desired[path] + b"\n# new stock stub\n"
    with patch.object(sway_sync, "expected_files", return_value=display_future):
        run("apply")
    for path in display_paths:
        assert path.read_bytes() == desired[path]
        assert str(path.relative_to(home)) not in json.loads(manifest.read_text())
        path.write_bytes(original_display[path])
    manifest.write_bytes(before_display_manifest)

    # Exercise the stale manifest sequence on an actual shared helper, not
    # just generated Sway-only QML. Simulate another compositor installing
    # exact stock B, then later a user change, then a return to old stock.
    shared_key = str(shared_path.relative_to(home))
    before_shared_manifest = manifest.read_bytes()
    shared_base = json.loads(before_shared_manifest)
    shared_base[shared_key] = digest(b"stock A")
    manifest.write_text(json.dumps(shared_base) + "\n")
    shared_stamp = shared_path.stat().st_mtime_ns
    assert "ADOPT: " + shared_key in run("apply")
    assert shared_path.stat().st_mtime_ns == shared_stamp
    shared_future = dict(desired)
    shared_future[shared_path] = desired[shared_path] + b"\n# verified stock C\n"
    with patch.object(sway_sync, "expected_files", return_value=shared_future):
        assert "UPDATE: " + shared_key in run("apply")
        assert shared_path.read_bytes() == shared_future[shared_path]
        personal_shared = shared_future[shared_path] + b"# personal preference\n"
        shared_path.write_bytes(personal_shared)
        assert "PRESERVE modified file: " + shared_key in run("apply")
        assert shared_path.read_bytes() == personal_shared
    assert "PRESERVE modified file: " + shared_key in run("apply")
    assert shared_path.read_bytes() == personal_shared
    shared_path.write_bytes(desired[shared_path])
    manifest.write_bytes(before_shared_manifest)

    # Manually installed exact source from an earlier broken updater must be
    # adopted into the baseline without rewriting the user's copy.
    updated.pop(key)
    manifest.write_text(json.dumps(updated, indent=2) + "\n")
    stamp = missing.stat().st_mtime_ns
    assert "WOULD ADOPT: " + key in run("review")
    assert "ADOPT: " + key in run("apply")
    assert missing.stat().st_mtime_ns == stamp
    assert json.loads(manifest.read_text())[key] == digest(desired[missing])

    # Shared files may have already been updated to the verified stock by
    # another compositor. Reconcile an existing stale hash without a write,
    # then accept the next stock version instead of freezing the file.
    stale = json.loads(manifest.read_text())
    stale[key] = digest(b"previous stock A")
    manifest.write_text(json.dumps(stale, indent=2) + "\n")
    stamp = missing.stat().st_mtime_ns
    assert "WOULD ADOPT: " + key in run("review")
    assert json.loads(manifest.read_text())[key] == stale[key]
    assert "ADOPT: " + key in run("apply")
    assert missing.stat().st_mtime_ns == stamp
    assert json.loads(manifest.read_text())[key] == digest(desired[missing])
    future = dict(desired)
    future[missing] = desired[missing] + b"\n// next verified stock C\n"
    with patch.object(sway_sync, "expected_files", return_value=future):
        assert "UPDATE: " + key in run("apply")
    assert missing.read_bytes() == future[missing]
    assert json.loads(manifest.read_text())[key] == digest(future[missing])
    assert "UPDATE: " + key in run("apply")
    assert missing.read_bytes() == desired[missing]

    # Live activation can fail after the transaction is committed. On retry
    # with identical stock, the original pending keys still need activation.
    activation_marker = state / "sway-activation-pending.json"
    with patch.object(sway_sync, "expected_files", return_value=future), \
         patch.object(sway_sync, "activate_in_running_sway", side_effect=ValueError("injected reload failure")):
        try:
            run("apply")
        except ValueError as error:
            assert "injected reload failure" in str(error)
        else:
            raise AssertionError("Failed Sway reload reported success")
    assert missing.read_bytes() == future[missing]
    assert json.loads(manifest.read_text())[key] == digest(future[missing])
    assert key in json.loads(activation_marker.read_text())
    assert not (state / "compositor-transaction").exists()
    with patch.object(sway_sync, "expected_files", return_value=future), \
         patch.object(sway_sync, "activate_in_running_sway") as retry:
        assert "still require activation" in run("apply")
        assert key in retry.call_args.args[2]
    assert not activation_marker.exists()
    assert "UPDATE: " + key in run("apply")
    assert missing.read_bytes() == desired[missing]

    # Force the real sync to fail immediately after replacing its manifest.
    # Both the QML and the previous manifest must be restored, not just one.
    before = manifest.read_bytes()
    real_replace = sway_sync.atomic_replace
    def fail_after_manifest(path, body):
        real_replace(path, body)
        if path == manifest:
            raise OSError("injected manifest failure")
    with patch.object(sway_sync, "expected_files", return_value=future), \
         patch.object(sway_sync, "atomic_replace", side_effect=fail_after_manifest):
        try:
            run("apply")
        except OSError as error:
            assert "injected manifest failure" in str(error)
        else:
            raise AssertionError("Injected Sway write failure reported success")
    assert manifest.read_bytes() == before
    assert missing.read_bytes() == desired[missing]
    assert not (state / "compositor-transaction").exists()

    # Simulate a personal edit between initial scan and the generic write.
    real_sha = sway_sync.sha
    personal = b"// concurrent personal edit\n"
    def edit_during_planning(body):
        if body == future[missing]:
            missing.write_bytes(personal)
        return real_sha(body)
    before = manifest.read_bytes()
    with patch.object(sway_sync, "expected_files", return_value=future), \
         patch.object(sway_sync, "sha", side_effect=edit_during_planning):
        try:
            run("apply")
        except ValueError as error:
            assert "changed during update" in str(error), error
        else:
            raise AssertionError("Concurrent personal edit was not detected")
    assert missing.read_bytes() == personal
    assert manifest.read_bytes() == before
    missing.write_bytes(desired[missing])

    # Reproduce the user's manual recovery: an old QML component exists, but
    # the baseline never recorded it. Only recognized stock bytes may upgrade.
    legacy = b"// original hand-installed Sway layer-shell QML\n"
    installed = json.loads(manifest.read_text())
    installed.pop(key)
    manifest.write_text(json.dumps(installed, indent=2) + "\n")
    missing.write_bytes(legacy)
    original_hashes = sway_sync.LEGACY_MANUAL_INSTALL_HASHES
    with patch.object(sway_sync, "LEGACY_MANUAL_INSTALL_HASHES",
                      {key: frozenset({digest(legacy)})}):
        assert "recognized old manual Sway hotfix" in run("review")
        assert "recognized old manual Sway hotfix" in run("apply")
    assert missing.read_bytes() == desired[missing]
    assert any(
        path.read_bytes() == legacy
        for path in missing.parent.glob("SwayFlyoutWindow.qml.backup-*")
    ), "Manually installed stock QML must be backed up before replacement"
    assert json.loads(manifest.read_text())[key] == digest(desired[missing])
    assert key in original_hashes
    assert len(next(iter(original_hashes[key]))) == 64

    # If the user edits their managed QML, the updater must never overwrite.
    missing.write_bytes(b"// personal Sway QML modification\n")
    report = run("apply")
    assert "PRESERVE modified file: " + key in report, report
    assert missing.read_bytes() == b"// personal Sway QML modification\n"

    # The old installed menu source is registered only by its exact known Git
    # stock blob ID. A customized one must always be preserved.
    legacy_manager = b"#!/usr/bin/env bash\n# old stock Sway manager\n"
    current_baseline = json.loads(manifest.read_text())
    manager_key = str(manager_path.relative_to(home))
    current_baseline.pop(manager_key, None)
    manifest.write_text(json.dumps(current_baseline, indent=2) + "\n")
    manager_path.write_bytes(legacy_manager)
    with patch.object(sway_sync, "LEGACY_MANAGER_GIT_BLOBS",
                      frozenset({sway_sync.git_blob_sha1(legacy_manager)})):
        assert "recognized original trial manager" in run("review")
        assert "recognized original trial manager" in run("apply")
    assert manager_path.read_bytes() == desired[manager_path]
    assert any(path.read_bytes() == legacy_manager
               for path in manager_path.parent.glob(
                   "awtarchy-compositor-manager.sh.backup-*"))
    assert json.loads(manifest.read_text())[manager_key] == digest(
        desired[manager_path])

    custom = b"#!/usr/bin/env bash\n# user customization\n"
    current_baseline = json.loads(manifest.read_text())
    current_baseline.pop(manager_key)
    manifest.write_text(json.dumps(current_baseline, indent=2) + "\n")
    manager_path.write_bytes(custom)
    report = run("apply")
    assert "PRESERVE modified file: " + manager_key in report
    assert manager_path.read_bytes() == custom

    # Do not restore a shared helper through a linked Awtarchy parent. This
    # tests the new screenshot source even when default_apps already exists.
    awtarchy = home / ".config/awtarchy"
    old_awtarchy = base / "saved-awtarchy-config"
    awtarchy.rename(old_awtarchy)
    external = base / "user-owned-external-awtarchy"
    (external / "scripts").mkdir(parents=True)
    (external / "scripts/default_applications.py").write_bytes(
        desired[home / ".config/awtarchy/scripts/default_applications.py"])
    awtarchy.symlink_to(external, target_is_directory=True)
    sound_on_external = external / "scripts/screenshot_sound.sh"
    assert not sound_on_external.exists()
    try:
        run("apply")
    except ValueError as error:
        assert "Unsafe shared Awtarchy directory" in str(error), str(error)
    else:
        raise AssertionError("Symlinked Awtarchy parent was accepted")
    assert not sound_on_external.exists()
    assert (old_awtarchy / "scripts/screenshot_sound.sh").exists()


# Real three-way merge with a verified historical installed ancestor, including
# an imported monitor block. A conflict or corrupted ancestor must fail closed.
with tempfile.TemporaryDirectory(prefix="sway-native-merge-") as tmp:
    state = Path(tmp)
    historical = ROOT / "compositors/sway/config-history/v4.5.1.conf"
    base = historical.read_bytes().replace(b"include ../workspaces", b"include ../../workspaces")
    base = base.replace(b"# AWTARCHY-SWAY-OUTPUTS-BEGIN\n",
                        b"# AWTARCHY-SWAY-OUTPUTS-BEGIN\noutput DP-3 scale 1.25\n")
    local = base.replace(b"gaps inner 6", b"gaps inner 12") + b"\n# personal note\n"
    target = base.replace(b"default_border pixel 1", b"default_border pixel 2")
    merged, stock = sway_sync.merge_config_update(ROOT, state, digest(base), local, target)
    assert b"gaps inner 12" in merged and b"default_border pixel 2" in merged
    assert b"output DP-3 scale 1.25" in merged and merged.endswith(b"# personal note\n")
    assert b"gaps inner 6" in stock and b"# personal note" not in stock
    assert not list(state.iterdir()), "review merge wrote state"
    sway_sync.save_config_stock(state, stock)
    newer = target.replace(b"pointer_accel 0", b"pointer_accel 0.1")
    merged_again, next_stock = sway_sync.merge_config_update(
        ROOT, state, digest(stock), merged, newer)
    assert b"gaps inner 12" in merged_again and b"pointer_accel 0.1" in merged_again
    assert b"gaps inner 6" in next_stock and b"# personal note" not in next_stock
    try:
        sway_sync.merge_config_update(ROOT, state, digest(stock), merged,
                                     target.replace(b"gaps inner 6", b"gaps inner 8"))
    except ValueError as error:
        assert "overlapping changes" in str(error)
    else:
        raise AssertionError("Conflicting personal Sway edit accepted")
    # Migration from the last stable config changes only untouched bindings.
    next_config = (ROOT / "compositors/sway/config").read_bytes().replace(
        b"include ../workspaces", b"include ../../workspaces")
    personal = local.replace(b"bindsym Mod1+p exec bash $trial/ipc.sh launcher toggle",
                             b"bindsym Mod1+z exec bash $trial/ipc.sh launcher toggle")
    result, ancestor = sway_sync.merge_config_update(ROOT, state, digest(base), personal, next_config)
    assert b"set $mouse Mod4\nfloating_modifier $mouse normal" in result
    assert b"bindsym $alt+Tab " in result and b"bindsym $super+d " in result
    assert b"bindsym Mod1+z " in result and b"bindsym $alt+p " not in result
    assert b"gaps inner 12" in result and b"gaps inner 6" in ancestor
    custom = personal.replace(b"set $alt Mod1", b"set $alt Mod3").replace(
        b"floating_modifier Mod4 normal", b"floating_modifier Mod1 normal")
    result, ancestor = sway_sync.merge_config_update(ROOT, state, digest(base), custom, next_config)
    assert b"set $alt Mod3" in result and b"floating_modifier Mod1 normal" in result
    assert b"set $alt Mod1" in ancestor and b"floating_modifier $mouse normal" in ancestor
    sway_sync.stock_snapshot(state, stock).write_bytes(b"corrupt ancestor")
    try:
        sway_sync.merge_config_update(ROOT, state, digest(stock), merged, newer)
    except ValueError as error:
        assert "checksum mismatch" in str(error)
    else:
        raise AssertionError("Corrupt Sway ancestor accepted")


# Upgrade a legacy flat Sway profile without discarding user monitor
# geometry or replacing an edited native helper. No user's live Sway is used.
with tempfile.TemporaryDirectory(prefix="sway-layout-upgrade-") as tmp:
    home = Path(tmp)
    legacy_root = home / ".config/sway/awtarchy-trial"
    legacy_root.mkdir(parents=True)
    new_config = home / ".config/sway/awtarchy/config/config"
    new_outputs = home / ".config/sway/awtarchy/config/outputs"
    new_helper = home / ".config/sway/awtarchy/scripts/awtwall.sh"
    old_source = (ROOT / "compositors/sway/config").read_bytes()
    assert old_source.count(b"set $trial $HOME/.config/sway/awtarchy/scripts") == 1
    old_content = old_source.replace(
        b"set $trial $HOME/.config/sway/awtarchy/scripts",
        b"set $trial $HOME/.config/sway/awtarchy-trial")
    legacy_config = legacy_root / "config"
    legacy_config.write_bytes(old_content)
    legacy_outputs = legacy_root / "outputs"
    saved_output = b"output DP-1 mode 1920x1080@240Hz pos 0 0 scale 1\n"
    legacy_outputs.write_bytes(saved_output)
    old_helper = legacy_root / "awtwall.sh"
    old_helper.write_bytes(b"#!/bin/sh\necho original\n")
    old_hash = digest(old_helper.read_bytes())
    old_helper.write_bytes(old_helper.read_bytes() + b"# personal helper\n")
    old_baseline = {
        str(legacy_config.relative_to(home)): digest(old_content),
        str(old_helper.relative_to(home)): old_hash,
    }
    with patch.object(sway_sync, "validate_sway_config") as validate:
        _, previous, migrated, owned = sway_sync.legacy_sway_migration(
            home, new_config, b"", old_baseline)
        assert owned and previous == old_content
        assert b"include ../../workspaces" in migrated
        assert b"set $trial $HOME/.config/sway/awtarchy/scripts" in migrated
        validate.assert_called_once()
        _, previous, migrated, owned = sway_sync.legacy_sway_migration(
            home, new_outputs, b"", old_baseline)
        assert migrated == saved_output and not owned
        _, previous, migrated, owned = sway_sync.legacy_sway_migration(
            home, new_helper, b"stock new helper", old_baseline)
        assert not owned and migrated.endswith(b"# personal helper\n")
    assert legacy_config.read_bytes() == old_content
    assert legacy_outputs.read_bytes() == saved_output
    assert old_helper.read_bytes().endswith(b"# personal helper\n")
    linked = home / "linked-external-helper"
    linked.write_text("do not touch")
    old_helper.unlink()
    old_helper.symlink_to(linked)
    try:
        sway_sync.legacy_sway_migration(home, new_helper, b"", old_baseline)
    except ValueError as error:
        assert "Unsafe previous Sway" in str(error)
    else:
        raise AssertionError("A linked legacy helper was accepted")
    assert linked.read_text() == "do not touch"


# Reproduce a user's Git-testing review of a prior flat Sway installation:
# the baseline tracks awtarchy-trial/config, while the new organized config
# does not exist yet. Review must remain read-only and apply must safely
# migrate the preserved display settings without changing the old file.
with tempfile.TemporaryDirectory(prefix="sway-old-profile-review-") as tmp:
    home = Path(tmp) / "home"
    home.mkdir()
    state = home / ".local/state/awtarchy"
    state.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="sway-old-profile-render-") as stage:
        desired = sway_sync.expected_files(ROOT, home, Path(stage))
    manifest = state / "sway-managed-baseline.json"
    baseline = {}
    current_config = home / ".config/sway/awtarchy/config/config"
    native_config = home / ".config/sway/config"
    old_path = home / ".config/sway/awtarchy-trial/config"
    old_path.parent.mkdir(parents=True)
    old_data = (ROOT / "compositors/sway/config").read_bytes().replace(
        b"set $trial $HOME/.config/sway/awtarchy/scripts",
        b"set $trial $HOME/.config/sway/awtarchy-trial"
    ).replace(
        b"# AWTARCHY-SWAY-OUTPUTS-BEGIN\n",
        b"# AWTARCHY-SWAY-OUTPUTS-BEGIN\n"
        b"output DP-3 mode 1920x1080@144Hz pos 0 0 scale 1\n"
    )
    assert old_data.count(b"output DP-3 mode") == 1
    old_path.write_bytes(old_data)
    for path, data in desired.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if path == current_config:
            continue
        if path == native_config:
            data = data.replace(
                b"include awtarchy/config/config",
                b"include awtarchy-trial/config"
            )
        path.write_bytes(data)
        baseline[str(path.relative_to(home))] = digest(data)
    baseline[str(old_path.relative_to(home))] = digest(old_data)
    manifest.write_text(json.dumps(baseline) + "\n")

    def review_old_profile(mode):
        output = io.StringIO()
        with (patch.dict(os.environ, {"HOME": str(home)}),
              patch.object(sway_sync.os, "geteuid", return_value=1000),
              patch.object(sys, "argv", [str(SYNC), mode, "--repo", str(ROOT)]),
              redirect_stdout(output)):
            sway_sync.main()
        return output.getvalue()

    before = manifest.read_bytes()
    with patch.object(sway_sync, "validate_sway_config") as check:
        report = review_old_profile("review")
        assert "WOULD MIGRATE: .config/sway/awtarchy/config/config" in report
        assert not current_config.exists()
        assert manifest.read_bytes() == before
        check.assert_called()
        report = review_old_profile("apply")
        assert "MIGRATE: .config/sway/awtarchy/config/config" in report
        check.assert_called()
    migrated = current_config.read_bytes()
    assert b"output DP-3 mode 1920x1080@144Hz" in migrated
    assert b"include ../../workspaces" in migrated
    assert b"set $trial $HOME/.config/sway/awtarchy/scripts" in migrated
    assert old_path.read_bytes() == old_data, "legacy display source was changed"
    assert native_config.read_bytes() == desired[native_config]
    assert json.loads(manifest.read_text())[
        str(current_config.relative_to(home))] == digest(migrated)

    # An interrupted install with no surviving legacy file cannot silently
    # create a default display profile or partly apply other Sway updates.
    current_config.unlink()
    old_path.unlink()
    before = manifest.read_bytes()
    report = review_old_profile("review")
    assert "MISSING: tracked Sway native config" in report
    assert not current_config.exists() and manifest.read_bytes() == before
    try:
        review_old_profile("apply")
    except ValueError as error:
        assert "Previously managed Sway config is missing" in str(error)
    else:
        raise AssertionError("Missing saved Sway config must block unsafe apply")
    assert not current_config.exists() and manifest.read_bytes() == before

# Hot activation must target exactly this Awtarchy Sway session. Mock the
# compositor and Quickshell commands; do not touch any real running session.
from types import SimpleNamespace

with tempfile.TemporaryDirectory(prefix="sway-live-reload-test-") as tmp:
    home = Path(tmp)
    manager = home / ".config/sway/awtarchy/scripts/quickshell.sh"
    manager.parent.mkdir(parents=True)
    manager.write_bytes(b"#!/bin/bash\n")
    expected = {manager: manager.read_bytes()}
    config_key = ".config/sway/awtarchy/config/config"
    shell_key = ".config/quickshell/awtarchy-sway/Bar.qml"
    active = dict(os.environ, XDG_CURRENT_DESKTOP="sway", SWAYSOCK="/tmp/sway.sock",
                  WAYLAND_DISPLAY="wayland-1")

    def response(argv, **kwargs):
        if argv[:3] == ["swaymsg", "-r", "-t"]:
            if argv[3] == "get_version":
                return SimpleNamespace(returncode=0, stdout=json.dumps({
                    "loaded_config_file_name": str(home / config_key)
                }), stderr="")
            if argv[3] == "command":
                assert argv[4] == "reload", argv
                return SimpleNamespace(returncode=0, stdout='[{"success":true}]', stderr="")
        if argv == ["bash", str(manager), "restart"]:
            assert kwargs["env"]["QUICKSHELL_CONFIG_NAME"] == "awtarchy-sway"
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError("Unexpected activation command: " + str(argv))

    with patch.dict(os.environ, active), patch.object(sway_sync.subprocess, "run",
                                                     side_effect=response) as proc:
        sway_sync.activate_in_running_sway(home, expected, {config_key, shell_key})
        assert proc.call_count == 3
        assert proc.call_args_list[1].args[0][-1] == "reload"

    with patch.dict(os.environ, active), patch.object(sway_sync.subprocess, "run",
                                                     side_effect=response) as proc:
        sway_sync.activate_in_running_sway(home, expected, {config_key})
        assert proc.call_count == 2  # no unnecessary shell restart

    def other_session(argv, **kwargs):
        assert argv[-1] == "get_version", argv
        return SimpleNamespace(returncode=0, stdout=json.dumps({
            "loaded_config_file_name": str(home / ".config/sway/config")
        }), stderr="")
    with patch.dict(os.environ, active), patch.object(sway_sync.subprocess, "run",
                                                     side_effect=other_session) as proc:
        sway_sync.activate_in_running_sway(home, expected, {config_key, shell_key})
        assert proc.call_count == 1  # foreign Sway compositor untouched

    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Hyprland"}), \
         patch.object(sway_sync.subprocess, "run") as proc:
        sway_sync.activate_in_running_sway(home, expected, {config_key, shell_key})
        proc.assert_not_called()

    # If a managed manager is user-modified, do not execute or terminate it.
    manager.write_bytes(b"#!/bin/bash\n# user customized\n")
    with patch.dict(os.environ, active), patch.object(sway_sync.subprocess, "run",
                                                     side_effect=response) as proc:
        sway_sync.activate_in_running_sway(home, expected, {shell_key})
        assert proc.call_count == 1

    # Sway session.sh update reimports the Qt6 theme and restarts only QS.
    session_key = ".config/sway/awtarchy/scripts/session.sh"
    manager.write_bytes(expected[manager])
    def qt_response(argv, **kwargs):
        if argv[-1] == "get_version":
            return response(argv, **kwargs)
        if argv[:2] == ["dbus-update-activation-environment", "--systemd"]:
            assert kwargs["env"]["QT_QPA_PLATFORMTHEME"] == "qt5ct:qt6ct"
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if argv[:3] == ["systemctl", "--user", "import-environment"]:
            assert kwargs["env"]["QT_QPA_PLATFORMTHEME"] == "qt5ct:qt6ct"
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if argv == ["bash", str(manager), "restart"]:
            assert kwargs["env"]["QT_QPA_PLATFORMTHEME"] == "qt5ct:qt6ct"
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError("Unexpected Sway Qt activation: " + str(argv))
    with patch.dict(os.environ, active), patch.object(sway_sync.subprocess, "run",
                                                     side_effect=qt_response) as qt:
        sway_sync.activate_in_running_sway(home, expected, {session_key})
        assert qt.call_count == 4

    # A failed reload is reported after writes, never disguised as success.
    manager.write_bytes(expected[manager])
    def rejected(argv, **kwargs):
        if argv[-1] == "get_version":
            return response(argv, **kwargs)
        return SimpleNamespace(returncode=2, stdout='[{"success":false}]', stderr="invalid")
    with patch.dict(os.environ, active), patch.object(sway_sync.subprocess, "run",
                                                     side_effect=rejected):
        try:
            sway_sync.activate_in_running_sway(home, expected, {config_key, shell_key})
        except ValueError as exc:
            assert "reload failed" in str(exc), exc
        else:
            raise AssertionError("Rejected live reload must not report success")


# A picker configuration update must refresh only idle xdpw backends, never
# kill active recording streams. No portal restart for a missing PipeWire probe.
from types import SimpleNamespace as Result

def portal_response(argv, **kwargs):
    if argv[:3] == ["systemctl", "--user", "is-active"]:
        return Result(returncode=0, stdout="", stderr="")
    if argv == ["pw-dump"]:
        return Result(returncode=0, stdout=json.dumps([]), stderr="")
    if argv[:3] == ["systemctl", "--user", "restart"]:
        return Result(returncode=0, stdout="", stderr="")
    raise AssertionError("Unexpected portal command: " + str(argv))

with patch.object(sway_sync.subprocess, "run", side_effect=portal_response) as run_portal:
    sway_sync.refresh_sway_portal_if_safe()
    assert run_portal.call_count == 3
    assert run_portal.call_args_list[-1].args[0] == [
        "systemctl", "--user", "restart", "xdg-desktop-portal-wlr.service"]

def portal_streaming(argv, **kwargs):
    if argv[:3] == ["systemctl", "--user", "is-active"]:
        return Result(returncode=0, stdout="", stderr="")
    if argv == ["pw-dump"]:
        return Result(returncode=0, stdout=json.dumps([
            {"type":"PipeWire:Interface:Node",
             "info":{"props":{"node.name":"xdpw-stream-abcdef"}}}]), stderr="")
    raise AssertionError("An active stream must never be restarted")

with patch.object(sway_sync.subprocess, "run", side_effect=portal_streaming) as run_portal:
    sway_sync.refresh_sway_portal_if_safe()
    assert run_portal.call_count == 2

def portal_unknown(argv, **kwargs):
    if argv[:3] == ["systemctl", "--user", "is-active"]:
        return Result(returncode=0, stdout="", stderr="")
    if argv == ["pw-dump"]:
        return Result(returncode=1, stdout="", stderr="missing")
    raise AssertionError("Unknown streaming status must never restart portal")

with patch.object(sway_sync.subprocess, "run", side_effect=portal_unknown) as run_portal:
    sway_sync.refresh_sway_portal_if_safe()
    assert run_portal.call_count == 2

print("PASS: live Sway session reload, shell-only restart and foreign-session protection")

print("PASS: missing generated Sway QML install, exact-file adoption, customized QML preservation")

# The previous native profile remains a trusted merge ancestor.
with tempfile.TemporaryDirectory(prefix="sway-pip-merge-") as tmp:
    state = Path(tmp)
    previous = (ROOT / "compositors/sway/config-history/81271e3b.conf").read_bytes().replace(
        b"include ../workspaces", b"include ../../workspaces")
    personal = previous.replace(b"gaps inner 6", b"gaps inner 12", 1)
    current = (ROOT / "compositors/sway/config").read_bytes().replace(
        b"include ../workspaces", b"include ../../workspaces")
    merged, _ = sway_sync.merge_config_update(ROOT, state, digest(previous), personal, current)
    assert b"gaps inner 12" in merged
    assert b"sticky enable, resize set 25 ppt 25 ppt, move position 73 ppt 70 ppt" in merged
