#!/usr/bin/env python3
"""Regression tests for live Foot OSC palette delivery and PTY isolation."""
import importlib.util
import os
from pathlib import Path
import pty
import re
import shutil
import subprocess
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "config/awtarchy/scripts/foot_theme_live.py"
spec = importlib.util.spec_from_file_location("awtarchy_foot_live", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

palette = module.read_palette(ROOT / "config/foot/foot.ini")
assert len(palette) == 18
assert palette["background"] == "1f1f1f"
payload = module.osc_palette(palette)
assert payload.count(b"\x1b]4;") == 16
assert b"\x1b]10;#e5e1d8\x1b\\" in payload
assert b"\x1b]11;#1f1f1f\x1b\\" in payload
assert b"\x1b]4;0;#000000\x1b\\" in payload
assert b"\x1b]4;15;#ffffff\x1b\\" in payload

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp) / "proc"
    root.mkdir()
    program = Path(temp) / "foot"
    program.write_bytes(b"\0")
    owner = os.getuid()
    master, slave = pty.openpty()
    tty = os.ttyname(slave)

    def process(pid, binary, child_ids=(), app_id=b"--app-id=example", signature=b"test-session", sway_sock=b""):
        item = root / str(pid)
        (item / "task" / str(pid)).mkdir(parents=True)
        (item / "fd").mkdir()
        (item / "exe").symlink_to(binary)
        (item / "status").write_text(f"Name:\tfixture\nUid:\t{owner}\t{owner}\t{owner}\t{owner}\n")
        (item / "cmdline").write_bytes(b"foot\0" + app_id + b"\0")
        (item / "environ").write_bytes(b"HYPRLAND_INSTANCE_SIGNATURE=" + signature + b"\0" + (b"SWAYSOCK=" + sway_sock + b"\0" if sway_sock else b""))
        (item / "task" / str(pid) / "children").write_text(
            " ".join(str(x) for x in child_ids)
        )
        return item

    try:
        current = process(100001, program, (100002,), sway_sock=b"/tmp/sway-current.sock")
        shell = process(100002, "/bin/sh")
        (shell / "fd" / "0").symlink_to(tty)
        # Non-Foot parents never gain permission to inject color codes.
        random_process = process(100003, "/bin/sh", (100004,))
        other_child = process(100004, "/bin/sh")
        (other_child / "fd" / "0").symlink_to("/dev/pts/9999999")
        # An isolated PolicyKit Foot request must never be recolored.
        auth = process(100005, program, (100006,), b"--app-id=awtarchy-polkit-agent")
        auth_child = process(100006, "/bin/sh")
        (auth_child / "fd" / "0").symlink_to(tty)
        # A terminal owned by another Hyprland session is not selected.
        other_session = process(100007, program, (100008,), signature=b"other-session", sway_sock=b"/tmp/sway-other.sock")
        other_session_child = process(100008, "/bin/sh")
        (other_session_child / "fd" / "0").symlink_to(tty)
        result = module.foot_ttys(
            proc_root=root,
            uid=owner,
            executables=(str(program),),
            session="test-session",
        )
        assert result == {tty}, result
        # Sway-specific recoloring must select only the exact live Sway socket.
        # Do not recolor another Sway/Hyprland/TTY session.
        another_master, another_slave = pty.openpty()
        try:
            other_tty = os.ttyname(another_slave)
            (other_session_child / "fd" / "0").unlink()
            (other_session_child / "fd" / "0").symlink_to(other_tty)
            assert module.foot_ttys(
                proc_root=root, uid=owner, executables=(str(program),),
                sway_session="/tmp/sway-current.sock") == {tty}
            assert module.foot_ttys(
                proc_root=root, uid=owner, executables=(str(program),),
                sway_session="/tmp/sway-other.sock") == {other_tty}
        finally:
            os.close(another_master)
            os.close(another_slave)
        # Check the actual PTY output path without requiring a Wayland server.
        with mock.patch.object(module, "foot_ttys", return_value={tty}) as discover, \
             mock.patch.dict(os.environ, {
                 "XDG_CURRENT_DESKTOP": "sway",
                 "SWAYSOCK": "/tmp/sway-current.sock",
                 "HYPRLAND_INSTANCE_SIGNATURE": "",
             }):
            assert module.broadcast(palette) == 1
            assert discover.call_args.kwargs["sway_session"] == "/tmp/sway-current.sock"
        received = os.read(master, 4096)
        assert received == payload, (received, payload)
    finally:
        os.close(master)
        os.close(slave)

# The historical Python path must dispatch to the single shared source
# without invoking any recoloring when passed an invalid argument list.
legacy = ROOT / "config/hypr/scripts/foot_theme_live.py"
assert "runpy.run_path" in legacy.read_text()
for backend in ("config/hypr/scripts/quickshell_theme_apply.sh",
                "compositors/sway/theme-apply.sh",
                "compositors/umbriel/theme-apply.sh"):
    body = (ROOT / backend).read_text()
    assert 'FOOT_LIVE_THEME="$CONFIG_HOME/awtarchy/scripts/foot_theme_live.py"' in body
    assert 'FOOT_LIVE_THEME="$CONFIG_HOME/hypr/scripts/foot_theme_live.py"' not in body
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
# Verify every previously required helper without freezing the inventory order.
required = set("""default_applications.py default_terminal.sh screenshot_sound.sh login_sound.sh foot_theme_live.py quickshell_theme_restore.sh quickshell_application_state.sh idle_inhibitor_global.sh obs_output_active.sh quickshell_volume.sh awtwall.sh cpu_temp.sh system_temperatures.sh memory_topology.sh quickshell_battery_care.sh quickshell_battery_health.sh""".split())
required.add("play_pause.sh")
for variable in ("helper", "shared_helper"):
    inventories = re.findall(r"(?m)^\s*for " + variable + r" in ([^;\n]+); do$", runtime)
    inventories = [entry for entry in inventories if "default_applications.py" in entry.split()]
    assert len(inventories) == 1, (variable, inventories)
    entries = inventories[0].split()
    assert len(entries) == len(set(entries)), (variable, entries)
    assert required <= set(entries), (variable, required - set(entries))
assert 'warn "PRESERVE customized legacy/shared helper:' in runtime

with tempfile.TemporaryDirectory(prefix="awtarchy-foot-compat-") as temp:
    config = Path(temp) / ".config"
    shared = config / "awtarchy/scripts"
    shared.mkdir(parents=True)
    target = shared / "foot_theme_live.py"
    shutil.copy2(SCRIPT, target)
    env = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=str(config))
    forwarded = subprocess.run(["python3", str(legacy)], env=env,
                               capture_output=True, text=True, timeout=10)
    assert forwarded.returncode == 2, forwarded.stderr
    assert "usage: foot_theme_live.py FOOT_INI" in forwarded.stderr
    target.unlink()
    missing = subprocess.run(["python3", str(legacy)], env=env,
                             capture_output=True, text=True, timeout=10)
    assert missing.returncode != 0
    assert "Missing or unsafe shared Foot theme helper" in missing.stderr

# Exercise preserve-mode updater classification with isolated stub functions.
# Customized prior/new shared files are never replaced automatically.
function = re.search(r"(?ms)^apply_plan\(\) \{\n.*?^\}", runtime)
assert function, "Missing Awtarchy updater apply-plan implementation"
with tempfile.TemporaryDirectory(prefix="awtarchy-foot-preserve-") as temp:
    plan = Path(temp) / "plan.tsv"
    harness = (
        "set -euo pipefail\n"
        "UPDATE_MODE=preserve; PRESERVED=(); FAILED=()\n"
        "validate_plan_row() { return 0; }\n"
        'install_live_file() { printf "installed:%s\\n" "$1"; }\n'
        'rollback_changes() { :; }\n'
        'warn() { :; }\n'
        + function.group() + "\n"
        'apply_plan "$1"\n'
        'printf "preserved:%s\\n" "${PRESERVED[@]}"\n'
    )
    for rel in (".config/hypr/scripts/foot_theme_live.py",
                ".config/awtarchy/scripts/foot_theme_live.py",
                ".config/hypr/scripts/default_terminal.sh",
                ".config/awtarchy/scripts/default_terminal.sh",
                ".config/hypr/scripts/play_pause.sh",
                ".config/awtarchy/scripts/play_pause.sh",
                ".config/awtarchy/scripts/login_sound.sh",
                ".config/hypr/scripts/quickshell_theme_restore.sh",
                ".config/awtarchy/scripts/quickshell_theme_restore.sh",
                ".config/awtarchy/scripts/quickshell_application_state.sh",
                ".config/awtarchy/scripts/idle_inhibitor_global.sh",
                ".config/awtarchy/scripts/obs_output_active.sh",
                ".config/awtarchy/scripts/quickshell_volume.sh",
                ".config/awtarchy/scripts/awtwall.sh"):
        for classification in ("USER", "LEGACY", "BOTH", "OUTDATED"):
            plan.write_text(
                "\t".join([classification, rel, "/mock/live", "/mock/target", "/mock/baseline"])
                + "\n"
            )
            output = subprocess.run(["bash", "-c", harness, "foot-test", str(plan)],
                                    capture_output=True, text=True, timeout=10)
            assert output.returncode == 0, (rel, classification, output.stderr)
            if classification == "OUTDATED":
                assert f"installed:{rel}" in output.stdout, (rel, output.stdout)
            else:
                assert f"preserved:{rel}" in output.stdout, (rel, output.stdout)
                assert "installed:" not in output.stdout, (rel, output.stdout)

print("PASS: Foot live OSC colors, PTY targeting, session and PolicyKit isolation")
