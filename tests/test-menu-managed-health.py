#!/usr/bin/env python3
"""Offline regression for conservative bare-menu recovery of missing stock files."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "local/bin/awtarchy"
source = LAUNCHER.read_text(encoding="utf-8")
marker = 'menu_managed_file_health() {'
assert source.count(marker) == 1
start = source.index(marker)
end = source.index('\nPY\n}', start) + len('\nPY')
body = source[start:end]
match = re.search(r"python3 - \"\$TARGET_HOME\" \"\$STATE_HOME\" \"\$hyprland_installed\" \"\$sway_installed\" \"\$umbriel_installed\" <<'PY'\n(.*?)\nPY$", body, re.S)
assert match, "health code must remain a single isolated Python function"
health = match.group(1)
compile(health, str(LAUNCHER) + ":menu_managed_file_health", "exec")
assert source.count('        menu_managed_file_health\n') == 1
assert source.index('        menu_managed_file_health\n') > source.index('    "")\n')
assert source.index('        menu_managed_file_health\n') < source.index('      maintenance_menu\n')
# No health check on read-only command paths (help/version/status).
assert source.index('        menu_managed_file_health\n') > source.index('    check-update)\n')
assert 'sudo' not in health and 'subprocess' not in health
assert 'os.link(name, target, follow_symlinks=False)' in health
assert '".config/awtarchy/scripts/awtwall.sh"' in health
assert '".config/awtarchy/scripts/login_sound.sh"' in health
assert '".config/awtarchy/scripts/default_terminal.sh"' in health
assert '".config/awtarchy/scripts/quickshell_wireguard.sh"' in health

with tempfile.TemporaryDirectory(prefix="awtarchy-menu-health-") as d:
    home = Path(d) / "home"
    home.mkdir()
    state = home / ".local/state"
    baseline = state / "awtarchy/baseline"
    backup = baseline / "home"
    backup.mkdir(parents=True)
    live = home / ".config/awtarchy/scripts"
    live.mkdir(parents=True)
    stock = backup / ".config/awtarchy/scripts"
    stock.mkdir(parents=True)
    name = "quickshell_volume.sh"
    rel = ".config/awtarchy/scripts/" + name
    original = b"#!/usr/bin/env bash\nprintf '%s\\n' stock\n"
    (stock / name).write_bytes(original)
    (stock / name).chmod(0o755)
    (baseline / "manifest.paths").write_text(rel + "\n")
    target = live / name
    # The new shared Awtwall backend is part of the same verified managed
    # baseline and must be recovered without modifying the native adapters.
    awtwall_rel = ".config/awtarchy/scripts/awtwall.sh"
    awtwall_source = stock / "awtwall.sh"
    awtwall_original = b"#!/usr/bin/env bash\nprintf 'stock awtwall\\n'\n"
    awtwall_source.write_bytes(awtwall_original)
    awtwall_source.chmod(0o755)
    (baseline / "manifest.paths").write_text(rel + "\n" + awtwall_rel + "\n")
    awtwall_target = live / "awtwall.sh"
    # A missing shared login-sound implementation has the same restricted
    # stock recovery path as the existing sound and wallpaper adapters.
    login_rel = ".config/awtarchy/scripts/login_sound.sh"
    login_source = stock / "login_sound.sh"
    login_original = b"#!/usr/bin/env bash\nprintf 'stock login sound\\n'\n"
    login_source.write_bytes(login_original)
    login_source.chmod(0o755)
    (baseline / "manifest.paths").write_text(
        rel + "\n" + awtwall_rel + "\n" + login_rel + "\n")
    login_target = live / "login_sound.sh"
    # Shared helper entrypoints are recoverable on single- or multi-compositor
    # installs, but only if the installed release previously tracked them.
    helper_stock = {
        "default_terminal.sh": b"#!/usr/bin/env bash\nprintf 'stock terminal\n'\n",
        "quickshell_wireguard.sh": b"#!/usr/bin/env bash\nprintf 'stock VPN\n'\n",
    }
    for helper_name, stock_body in helper_stock.items():
        stock_helper = stock / helper_name
        stock_helper.write_bytes(stock_body)
        stock_helper.chmod(0o755)
    (baseline / "manifest.paths").write_text(
        "\n".join([rel, awtwall_rel, login_rel] +
                  [".config/awtarchy/scripts/" + name for name in helper_stock]) + "\n")

    def run(candidate_home=home, candidate_state=state, hyprland=0, sway=0, umbriel=0, code=health):
        return subprocess.run(
            [sys.executable, "-", str(candidate_home), str(candidate_state),
             str(hyprland), str(sway), str(umbriel)],
            input=code, text=True, capture_output=True, timeout=8,
        )

    result = run()
    assert result.returncode == 0, result.stderr
    assert target.read_bytes() == original
    assert awtwall_target.read_bytes() == awtwall_original
    for helper_name, stock_body in helper_stock.items():
        helper = live / helper_name
        assert helper.read_bytes() == stock_body, helper_name
        assert stat.S_IMODE(helper.stat().st_mode) == 0o755
    assert not login_target.exists(), "Hyprland-only startup must not require a Sway/Umbriel login backend"
    assert stat.S_IMODE(awtwall_target.stat().st_mode) == 0o755
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert "restored missing managed file" in result.stdout
    assert not list(live.glob(".awtarchy-health-*"))
    mtime = target.stat().st_mtime_ns
    helper_mtimes = {
        name: (live / name).stat().st_mtime_ns for name in helper_stock
    }
    assert run().returncode == 0
    assert target.stat().st_mtime_ns == mtime, "healthy menu must never write"
    for name, original_time in helper_mtimes.items():
        assert (live / name).stat().st_mtime_ns == original_time, name

    # Modified live files, including a symlink, are never replaced.
    custom = b"#!/usr/bin/env bash\nprintf 'custom\\n'\n"
    target.write_bytes(custom)
    assert run().returncode == 0
    assert target.read_bytes() == custom
    target.unlink()
    external = home / "outside-user-file"
    external.write_bytes(custom)
    target.symlink_to(external)
    assert run().returncode == 0
    assert target.is_symlink() and external.read_bytes() == custom
    target.unlink()

    # Personalized or linked shared helpers must never be overwritten.
    target.write_bytes(custom)
    for helper_name, stock_body in helper_stock.items():
        helper = live / helper_name
        helper.write_bytes(custom)
        assert run().returncode == 0
        assert helper.read_bytes() == custom, helper_name
        helper.unlink()
        helper.symlink_to(external)
        assert run().returncode == 0
        assert helper.is_symlink() and external.read_bytes() == custom
        helper.unlink()
        assert run().returncode == 0
        assert helper.read_bytes() == stock_body, helper_name

    # A linked stock source cannot be used to recreate a missing helper,
    # even when the release manifest still authorizes that installed path.
    vpn_stock = stock / "quickshell_wireguard.sh"
    vpn_live = live / "quickshell_wireguard.sh"
    vpn_live.unlink()
    vpn_stock.unlink()
    vpn_stock.symlink_to(external)
    untrusted = run()
    assert untrusted.returncode == 0, untrusted.stderr
    assert not vpn_live.exists()
    assert ("cannot verify stock backup: .config/awtarchy/scripts/"
            "quickshell_wireguard.sh") in untrusted.stdout
    vpn_stock.unlink()
    vpn_stock.write_bytes(helper_stock["quickshell_wireguard.sh"])
    vpn_stock.chmod(0o755)
    assert run().returncode == 0
    assert vpn_live.read_bytes() == helper_stock["quickshell_wireguard.sh"]
    target.unlink()

    # If a stock file was not recorded in the installed release manifest,
    # an otherwise plausible baseline file may not be copied into live config.
    # Missing newly supported helpers must not be adopted from untracked stock.
    terminal_live = live / "default_terminal.sh"
    terminal_live.unlink()
    (baseline / "manifest.paths").write_text("")
    result = run()
    assert result.returncode == 0
    assert not target.exists() and not terminal_live.exists()
    assert "missing unverified file" in result.stdout
    (baseline / "manifest.paths").write_text(rel + "\n")

    # A linked baseline or linked destination parent is never followed.
    original_manifest = baseline / "manifest.paths"
    original_manifest.unlink()
    original_manifest.symlink_to(external)
    assert run().returncode == 0 and not target.exists()
    original_manifest.unlink()
    original_manifest.write_text(rel + "\n")
    live.rename(home / ".config/awtarchy/scripts-real")
    live.symlink_to(home / ".config/awtarchy/scripts-real")
    result = run()
    assert result.returncode == 0 and not target.exists()
    live.unlink()
    (home / ".config/awtarchy/scripts-real").rename(live)

    # A preexisting untracked/user-owned target directory is preserved.
    target.mkdir()
    assert run().returncode == 0 and target.is_dir()
    target.rmdir()

    # Unusual externally mounted state homes are not automatically touched.
    other_state = Path(d) / "elsewhere"
    other_state.mkdir()
    assert run(candidate_state=other_state).returncode == 0
    assert not target.exists()

    # No verified previous stock baseline means no silent repair or adoption.
    original_manifest.unlink()
    assert run().returncode == 0 and not target.exists()


    # Optional compositor recovery needs three independent proofs:
    # installed package, an existing tracked Awtarchy-native profile marker,
    # and missing stock bytes in the previously recorded home baseline.
    hypr_marker = ".config/hypr/hyprland.lua"
    hypr_shell = ".config/hypr/scripts/quickshell.sh"
    sway_audio = ".config/sway/awtarchy/assets/awtarchy-login.mp3"
    umbriel_audio = ".config/umbriel/awtarchy/assets/awtarchy-login.mp3"
    sway_marker = ".config/sway/awtarchy/config/config"
    sway_session = ".config/sway/awtarchy/scripts/session.sh"
    umbriel_marker = ".config/umbriel/awtarchy/config/config.toml"
    umbriel_session = ".config/umbriel/awtarchy/scripts/session.sh"
    optional = (hypr_marker, hypr_shell, sway_marker, sway_session,
                sway_audio, umbriel_marker, umbriel_session, umbriel_audio)
    for name in optional:
        backed = backup / name
        backed.parent.mkdir(parents=True, exist_ok=True)
        backed.write_bytes(("# stock " + name + "\n").encode())
        backed.chmod(0o755 if name.endswith(".sh") else 0o644)
        live_marker = home / name
        live_marker.parent.mkdir(parents=True, exist_ok=True)
    (home / hypr_marker).write_bytes((backup / hypr_marker).read_bytes())
    (home / sway_marker).write_bytes((backup / sway_marker).read_bytes())
    (home / umbriel_marker).write_bytes((backup / umbriel_marker).read_bytes())
    (baseline / "manifest.paths").write_text(
        "\n".join(optional + (login_rel,)) + "\n")
    # Mock the root-owned native session descriptor read-only. TTY
    # installations do not require Ly or session-file modification.
    hypr_desktop = home / "fake-hyprland.desktop"
    hypr_probe = health.replace(
        'Path("/usr/share/wayland-sessions/hyprland.desktop")',
        "Path(" + repr(str(hypr_desktop)) + ")")
    assert hypr_probe != health
    absent_hypr = run(hyprland=1, code=hypr_probe)
    assert absent_hypr.returncode == 0, absent_hypr.stderr
    assert "Hyprland package login session entry missing or unsafe" in absent_hypr.stdout
    hypr_desktop.write_text("[Desktop Entry]\\nName=Hyprland\\n")
    healthy_hypr = run(hyprland=1, code=hypr_probe)
    assert "Hyprland package login session entry missing" not in healthy_hypr.stdout
    hypr_desktop.unlink()
    uninstalled_hypr = run(code=hypr_probe)
    assert "Hyprland package login session entry missing" not in uninstalled_hypr.stdout
    # The simulated installed compositor legitimately restored its managed
    # shell above. Reset this isolated fixture before testing fresh recovery.
    assert (home / hypr_shell).read_bytes() == (backup / hypr_shell).read_bytes()
    (home / hypr_shell).unlink()
    assert run().returncode == 0
    assert not (home / hypr_shell).exists()
    assert run(hyprland=1).returncode == 0
    assert (home / hypr_shell).read_bytes() == (backup / hypr_shell).read_bytes()
    (home / hypr_shell).unlink()
    assert not (home / sway_session).exists()
    assert not (home / umbriel_session).exists()
    assert run(sway=1).returncode == 0
    assert (home / sway_session).read_bytes() == (backup / sway_session).read_bytes()
    assert login_target.read_bytes() == login_original
    assert stat.S_IMODE(login_target.stat().st_mode) == 0o755
    assert (home / sway_audio).read_bytes() == (backup / sway_audio).read_bytes()
    assert stat.S_IMODE((home / sway_session).stat().st_mode) == 0o755
    assert not (home / umbriel_session).exists()
    assert run(umbriel=1).returncode == 0
    assert (home / umbriel_session).read_bytes() == (backup / umbriel_session).read_bytes()
    assert (home / umbriel_audio).read_bytes() == (backup / umbriel_audio).read_bytes()

    # A compositor-specific baseline has hashes, not a recovery copy.
    # If the core stock snapshot is missing, surface an actionable warning
    # without treating an arbitrary checkout as trusted repair material.
    sway_baseline = state / "awtarchy/sway-managed-baseline.json"
    umbriel_baseline = state / "awtarchy/umbriel-managed-baseline.json"
    sway_baseline.write_text(json.dumps({
        sway_session: hashlib.sha256((backup / sway_session).read_bytes()).hexdigest()
    }))
    umbriel_baseline.write_text(json.dumps({"version": 1, "hashes": {
        umbriel_session: hashlib.sha256((backup / umbriel_session).read_bytes()).hexdigest()
    }}))
    # Missing package session entries are diagnosed without requiring Ly
    # or writing under /usr/share; simulate those locations in a sandbox.
    sway_desktop = home / "fake-sway.desktop"
    umbriel_desktop = home / "fake-umbriel.desktop"
    session_probe = health.replace(
        'Path("/usr/share/wayland-sessions/sway.desktop")',
        "Path(" + repr(str(sway_desktop)) + ")").replace(
        'Path("/usr/share/wayland-sessions/umbriel.desktop")',
        "Path(" + repr(str(umbriel_desktop)) + ")")
    assert session_probe != health
    probed = run(sway=1, umbriel=1, code=session_probe)
    assert probed.returncode == 0, probed.stderr
    assert "Sway package login session entry missing or unsafe" in probed.stdout
    assert "Umbriel package login session entry missing or unsafe" in probed.stdout
    sway_desktop.write_text("[Desktop Entry]\nName=Sway\n")
    umbriel_desktop.write_text("[Desktop Entry]\nName=Umbriel\n")
    clean = run(sway=1, umbriel=1, code=session_probe)
    assert "package login session entry missing or unsafe" not in clean.stdout
    sway_desktop.unlink()
    umbriel_desktop.unlink()
    absent = run(code=session_probe)
    assert "package login session entry missing or unsafe" not in absent.stdout

    (home / sway_session).unlink()
    (home / umbriel_session).unlink()
    (backup / sway_session).unlink()
    (backup / umbriel_session).unlink()
    warnings = run(sway=1, umbriel=1)
    assert warnings.returncode == 0, warnings.stderr
    assert "Sway has missing tracked session files" in warnings.stdout
    assert "Umbriel has missing tracked session files" in warnings.stdout
    assert not (home / sway_session).exists()
    assert not (home / umbriel_session).exists()
    # Even if the core backup manifest is absent, an independently tracked
    # optional session should be diagnosed, but never rebuilt from guesses.
    (baseline / "manifest.paths").unlink()
    warnings = run(sway=1, umbriel=1)
    assert "Sway has missing tracked session files" in warnings.stdout
    assert "Umbriel has missing tracked session files" in warnings.stdout
    assert not (home / sway_session).exists()
    assert not (home / umbriel_session).exists()
    (baseline / "manifest.paths").write_text("\n".join(optional) + "\n")
    # Malformed or linked baseline files cannot authorize a repair or warning.
    sway_baseline.write_text("{bad")
    umbriel_baseline.unlink()
    umbriel_baseline.symlink_to(external)
    warnings = run(sway=1, umbriel=1)
    assert "Sway has missing tracked" not in warnings.stdout
    assert "Umbriel has missing tracked" not in warnings.stdout
    umbriel_baseline.unlink()
    sway_baseline.unlink()
    (backup / sway_session).write_bytes(("# stock " + sway_session + "\n").encode())
    (backup / sway_session).chmod(0o755)
    (backup / umbriel_session).write_bytes(("# stock " + umbriel_session + "\n").encode())
    (backup / umbriel_session).chmod(0o755)
    assert run(sway=1, umbriel=1).returncode == 0
    assert (home / sway_session).exists() and (home / umbriel_session).exists()

    # Existing customized session code and linked files must survive.
    (home / sway_session).write_text("custom session\n")
    (home / umbriel_session).unlink()
    (home / umbriel_session).symlink_to(external)
    assert run(sway=1, umbriel=1).returncode == 0
    assert (home / sway_session).read_text() == "custom session\n"
    assert (home / umbriel_session).is_symlink()
    (home / umbriel_session).unlink()

    # A stale package or an orphaned file alone must not create a profile.
    (home / hypr_marker).unlink()
    (home / sway_marker).unlink()
    (home / umbriel_marker).unlink()
    (home / sway_session).unlink()
    (home / sway_audio).unlink()
    (home / umbriel_audio).unlink()
    assert run(hyprland=1, sway=1, umbriel=1).returncode == 0
    assert not (home / hypr_shell).exists()
    assert not (home / sway_session).exists()
    assert not (home / umbriel_session).exists()
    assert not (home / sway_audio).exists()
    assert not (home / umbriel_audio).exists()


# Native compositor baselines normally contain hashes but no stock file bytes.
# After an initial successful install/update, snapshots fill that recovery gap.
spec = importlib.util.spec_from_file_location(
    "awtarchy_menu_stock", ROOT / "compositors/menu_stock.py")
stock_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stock_module)
sway_sync = (ROOT / "compositors/sway/sync.py").read_text()
umbriel_sync = (ROOT / "compositors/umbriel/sync.py").read_text()
assert sway_sync.count('snapshot_menu_stock(home, "sway",') == 2
assert umbriel_sync.count('snapshot_menu_stock(home, "umbriel",') == 1

with tempfile.TemporaryDirectory(prefix="awtarchy-native-stock-") as directory:
    home = Path(directory) / "home"
    state = home / ".local/state"
    native_state = state / "awtarchy"
    native_state.mkdir(parents=True)
    for label, comp, stem in (
            ("Sway", "sway", ".config/sway/awtarchy"),
            ("Umbriel", "umbriel", ".config/umbriel/awtarchy")):
        if comp == "sway":
            cfg = stem + "/config/config"
            shell = ".config/quickshell/awtarchy-sway/shell.qml"
        else:
            cfg = stem + "/config/config.toml"
            shell = ".config/quickshell/awtarchy-umbriel/shell.qml"
        session = stem + "/scripts/session.sh"
        stock = b"#!/bin/sh\nprintf 'trusted stock\\n'\n"
        for rel, content in ((cfg, b"# Awtarchy native config\n"),
                             (session, stock), (shell, b"// Awtarchy shell\n")):
            target = home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        hashes = {
            rel: hashlib.sha256((home / rel).read_bytes()).hexdigest()
            for rel in (cfg, session, shell)
        }
        baseline_file = native_state / (comp + "-managed-baseline.json")
        baseline_file.write_text(json.dumps(
            hashes if comp == "sway" else {"version": 1, "hashes": hashes}))
        stock_module.snapshot_menu_stock(home, comp, hashes)
        # The generic updater backup can be older than a compositor's native
        # imported layout / managed baseline. It must never win that conflict.
        generic = native_state / "baseline"
        generic_home = generic / "home"
        stale = generic_home / session
        stale.parent.mkdir(parents=True, exist_ok=True)
        stale.write_bytes(b"stale generic session\n")
        stale.chmod(0o755)
        (generic / "manifest.paths").write_text(cfg + "\n" + session + "\n")
        cache = native_state / (comp + "-menu-stock")
        saved = cache / (hashes[session] + ".stock")
        assert saved.read_bytes() == stock
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600
        (home / session).unlink()

        def check(package):
            flags = [0, int(package and comp == "sway"),
                     int(package and comp == "umbriel")]
            return subprocess.run(
                [sys.executable, "-", str(home), str(state), *map(str, flags)],
                input=health, text=True, capture_output=True, timeout=8)

        assert check(False).returncode == 0 and not (home / session).exists()
        result = check(True)
        assert result.returncode == 0, result.stderr
        assert (home / session).read_bytes() == stock
        assert stat.S_IMODE((home / session).stat().st_mode) == 0o755
        assert "shared stock mismatch; preserving native state: " + session in result.stdout
        assert "restored missing managed file: " + session in result.stdout
        original_mtime = (home / session).stat().st_mtime_ns
        assert check(True).returncode == 0
        assert (home / session).stat().st_mtime_ns == original_mtime

        # Existing user files are never overwritten, even when different.
        (home / session).write_bytes(b"personal edit\n")
        assert check(True).returncode == 0
        assert (home / session).read_bytes() == b"personal edit\n"
        (home / session).unlink()
        saved.write_bytes(b"corrupt cache\n")
        result = check(True)
        assert "has missing tracked session files" in result.stdout
        assert not (home / session).exists()
        saved.unlink()
        outside = home / "outside-file"
        outside.write_bytes(stock)
        saved.symlink_to(outside)
        assert check(True).returncode == 0
        assert not (home / session).exists()
        saved.unlink()

        # Restock the fixture from a real installed managed leaf; a missing
        # source must not be fabricated by the snapshot helper itself.
        (home / session).write_bytes(stock)
        stock_module.snapshot_menu_stock(home, comp, hashes)
        (home / session).unlink()
        assert saved.read_bytes() == stock
        # The checksum cache is not authority without surviving stock
        # from the same installed Awtarchy compositor profile.
        (home / cfg).write_bytes(b"personal config\n")
        (home / shell).write_bytes(b"personal shell\n")
        assert check(True).returncode == 0
        assert not (home / session).exists()

        # Reset only isolated fixtures before the next compositor.
        baseline_file.unlink()
        for rel in (cfg, shell):
            (home / rel).unlink()


# A successful native compositor install records the package's user-owned
# login include and TTY command too. Simulate interrupted launches that lost
# either file after the managed checksum and stock snapshot were committed.
# A package alone must never make the menu reconstruct a removed profile.
with tempfile.TemporaryDirectory(prefix="awtarchy-native-entry-health-") as directory:
    home = Path(directory) / "home"
    state = home / ".local/state"
    records = state / "awtarchy"
    records.mkdir(parents=True)
    for comp in ("sway", "umbriel"):
        if comp == "sway":
            native = ".config/sway/config"
            tty = ".local/bin/sway"
            cfg = ".config/sway/awtarchy/config/config"
            session = ".config/sway/awtarchy/scripts/session.sh"
            shell = ".config/quickshell/awtarchy-sway/shell.qml"
        else:
            native = ".config/umbriel/config.toml"
            tty = ".local/bin/umbriel"
            cfg = ".config/umbriel/awtarchy/config/config.toml"
            session = ".config/umbriel/awtarchy/scripts/session.sh"
            shell = ".config/quickshell/awtarchy-umbriel/shell.qml"
        paths = (native, tty, cfg, session, shell)
        original = {
            rel: ("# verified Awtarchy stock " + rel + "\n").encode()
            for rel in paths
        }
        for rel, content in original.items():
            file = home / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
            file.chmod(0o755 if rel.endswith(".sh") or rel == tty else 0o644)
        hashes = {
            rel: hashlib.sha256(content).hexdigest()
            for rel, content in original.items()
        }
        manifest = records / (comp + "-managed-baseline.json")
        manifest.write_text(json.dumps(
            hashes if comp == "sway" else {"version": 1, "hashes": hashes}))
        stock_module.snapshot_menu_stock(home, comp, hashes)
        for rel in (native, tty):
            snapshot = records / (comp + "-menu-stock") / (hashes[rel] + ".stock")
            assert snapshot.read_bytes() == original[rel], rel
            assert stat.S_IMODE(snapshot.stat().st_mode) == 0o600

        def native_check(package=True):
            flags = [0, int(package and comp == "sway"),
                     int(package and comp == "umbriel")]
            return subprocess.run(
                [sys.executable, "-", str(home), str(state), *map(str, flags)],
                input=health, text=True, capture_output=True, timeout=8,
            )

        for rel in (native, tty):
            (home / rel).unlink()
        assert native_check(False).returncode == 0
        assert all(not (home / rel).exists() for rel in (native, tty))
        repaired = native_check()
        assert repaired.returncode == 0, repaired.stderr
        assert all((home / rel).read_bytes() == original[rel]
                   for rel in (native, tty)), repaired.stdout
        assert stat.S_IMODE((home / tty).stat().st_mode) == 0o755
        assert stat.S_IMODE((home / native).stat().st_mode) == 0o644
        mtimes = {rel: (home / rel).stat().st_mtime_ns for rel in paths}
        healthy = native_check()
        assert healthy.returncode == 0, healthy.stderr
        assert all((home / rel).stat().st_mtime_ns == mtimes[rel]
                   for rel in paths), "Healthy native launch changed managed files"
        assert "restored missing" not in healthy.stdout

        # Preserved edits and broken/linked files are not touched.
        (home / native).write_bytes(b"personal session entry\n")
        target = home / tty
        target.unlink()
        external = home / (comp + "-custom-launcher")
        external.write_bytes(b"personal executable\n")
        target.symlink_to(external)
        assert native_check().returncode == 0
        assert (home / native).read_bytes() == b"personal session entry\n"
        assert target.is_symlink() and external.read_bytes() == b"personal executable\n"
        target.unlink()

        # A detached leftover shell is insufficient proof of an active native
        # profile. Do not resurrect both its config and launcher from cache.
        for rel in (native, cfg, session):
            (home / rel).unlink()
        detached = native_check()
        assert detached.returncode == 0, detached.stderr
        assert all(not (home / rel).exists()
                   for rel in (native, cfg, session, tty))
        assert "has missing tracked session files" in detached.stdout
        # All remaining verified snapshots are insufficient until a native
        # config or session launcher survives as unchanged Awtarchy stock.
        (home / cfg).write_bytes(original[cfg])
        restored = native_check()
        assert restored.returncode == 0, restored.stderr
        assert (home / native).read_bytes() == original[native]
        assert (home / tty).read_bytes() == original[tty]
        assert (home / session).read_bytes() == original[session]

        # Corrupt records fail closed with a specific recovery explanation.
        (home / native).unlink()
        manifest.write_text("{corrupt")
        invalid = native_check()
        assert invalid.returncode == 0, invalid.stderr
        assert "unreadable managed baseline" in invalid.stdout
        assert not (home / native).exists()
        manifest.unlink()
        manifest.symlink_to(external)
        invalid = native_check()
        assert invalid.returncode == 0, invalid.stderr
        assert "unsafe managed baseline" in invalid.stdout
        assert not (home / native).exists()
        manifest.unlink()
        # A managed-looking namespace after an interrupted install, with
        # no surviving trusted baseline, is report-only. User-owned files
        # and installed package state are not evidence enough to reconstruct.
        untracked = native_check()
        assert untracked.returncode == 0, untracked.stderr
        assert "no trusted baseline; automatic repair skipped" in untracked.stdout
        assert not (home / native).exists()
        absent_package = native_check(False)
        assert "no trusted baseline" not in absent_package.stdout
        assert not (home / native).exists()
        for rel in (cfg, session, shell, tty):
            (home / rel).unlink()

# Exercise the real selector under mocked pacman status, without starting
# the installed maintenance CLI, opening a TTY, or applying any operations.
menu_start = source.index("compositor_menu() {")
menu_end = source.index("\n}\n\ncompositor_offer_once() {", menu_start) + len("\n}")
selector = source[menu_start:menu_end]
probe = selector + r'''
pacman() {
    [[ "$1" == -Qq ]] || return 1
    case " $MENU_PACKAGES " in
      *" $2 "*) return 0 ;;
    esac
    return 1
}
single_select_menu() {
    printf 'TITLE:%s\n' "$1" >>"$MENU_TRACE"
    shift 2
    for option in "$@"; do
        printf 'OPTION:%s\n' "$option" >>"$MENU_TRACE"
    done
    printf '%s\n' "$(( $# - 1 ))"
}
run_compositor_manager() {
    printf 'UNEXPECTED WRITE\n' >&2
    return 99
}
compositor_menu
'''
with tempfile.TemporaryDirectory(prefix="awtarchy-package-status-") as d:
    trace = Path(d) / "menu.txt"
    fixtures = [
        ("", "Not installed", {"Install Hyprland", "Install Sway", "Install Umbriel"}),
        ("hyprland", "Installed", {"Install Sway", "Install Umbriel"}),
        ("hyprland-git", "Installed (hyprland-git)",
         {"Install Sway", "Install Umbriel"}),
        ("sway", "Not installed", {"Install Hyprland", "Install Umbriel"}),
        ("umbriel", "Not installed", {"Install Hyprland", "Install Sway"}),
        ("hyprland sway", "Installed", {"Remove Hyprland", "Remove Sway",
                                       "Install Umbriel"}),
        ("sway umbriel", "Not installed", {"Install Hyprland", "Remove Umbriel"}),
        ("hyprland umbriel", "Installed", {"Install Sway", "Remove Umbriel"}),
    ]
    for packages, hypr_state, expected_options in fixtures:
        trace.write_text("")
        env = dict(os.environ, MENU_PACKAGES=packages, MENU_TRACE=str(trace))
        result = subprocess.run(["bash", "-c", probe], env=env,
                                capture_output=True, text=True, timeout=8)
        assert result.returncode == 0, (packages, result.stderr)
        lines = trace.read_text().splitlines()
        options = {line[len("OPTION:"):] for line in lines
                   if line.startswith("OPTION:")}
        assert expected_options.issubset(options), (packages, options)
        assert "Back" in options
        assert not any("Repair " in option for option in options)
        assert "Hyprland: " + hypr_state in trace.read_text(), packages
        if "hyprland-git" in packages:
            assert "Install Hyprland" not in options
            assert "Remove Hyprland" not in options
        assert "UNEXPECTED WRITE" not in result.stderr



print("PASS: menu health only restores verified missing stock files, never custom state")
