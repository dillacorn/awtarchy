#!/usr/bin/env python3
"""Exercise the live-preview journal, IPC ordering and updater dispatch."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "compositors"))
from update_transaction import ComponentTransaction, digest, durable_replace
from live_preview import LivePreview, UserRollback, RecoveryRequired
import live_preview


# Enter keeps; explicitly selecting 2, EOF and interruption still roll back.
for supplied, expected in (("\n", True), ("1\n", True), ("2\n", False),
                           ("", False), ("bad\n\n", True)):
    reader = io.StringIO(supplied)
    writer = io.StringIO()
    with patch("builtins.open", side_effect=[reader, writer]):
        assert live_preview.choose_keep() is expected
with patch("builtins.open", side_effect=KeyboardInterrupt):
    assert live_preview.choose_keep() is False


def test_component(component, decision, fail_ping=False, legacy_session=False):
    with tempfile.TemporaryDirectory(prefix="live-preview-") as tmp:
        home = Path(tmp)
        manager_key = f".config/{component}/awtarchy/scripts/quickshell.sh"
        manager = home / manager_key
        manager.parent.mkdir(parents=True)
        manager.write_bytes(b"stock A")
        manager.chmod(0o755)
        idle = manager.parent / "idle-manager.py"
        idle.write_bytes(b"idle A")
        native_key = f".config/{component}/config" + (".toml" if component == "umbriel" else "")
        native = home / native_key
        native.write_bytes(b"native stock")
        qml = home / f".config/quickshell/awtarchy-{component}/Bar.qml"
        qml.parent.mkdir(parents=True)
        qml.write_bytes(b"old bar")
        state = home / ".local/state/awtarchy"
        state.mkdir(parents=True)
        manifest = state / f"{component}-managed-baseline.json"
        baseline = {manager_key: digest(b"stock A"), native_key: digest(b"native stock")}
        baseline[str(idle.relative_to(home))] = digest(b"idle A")
        loaded = native
        legacy = home / live_preview.LEGACY_SWAY_KEY
        if legacy_session:
            assert component == "sway"
            legacy.parent.mkdir()
            legacy.write_bytes(b"original legacy")
            current = home / ".config/sway/awtarchy/config/config"
            current.parent.mkdir()
            current.write_bytes(b"current managed")
            baseline[live_preview.LEGACY_SWAY_KEY] = digest(legacy.read_bytes())
            baseline[str(current.relative_to(home))] = digest(current.read_bytes())
            loaded = legacy
            (legacy.parent / "outputs").write_bytes(b"personal layout")
            (current.parent / "outputs").write_bytes(b"different layout")
            try:
                live_preview.legacy_sway_preflight(home, baseline)
            except ValueError:
                pass
            else:
                raise AssertionError("Divergent legacy display state accepted")
            (current.parent / "outputs").write_bytes(b"personal layout")
        previous = json.dumps(baseline).encode()
        manifest.write_bytes(previous)
        journal = state / "compositor-transaction"
        actions = []
        candidate_pings = 0

        def ipc(argv, **kwargs):
            nonlocal candidate_pings
            assert kwargs["env"]["QUICKSHELL_CONFIG_NAME"] == f"awtarchy-{component}"
            if argv == ["swaymsg", "-r", "-t", "get_version"]:
                return json.dumps({"loaded_config_file_name": str(loaded)})
            if argv == ["swaymsg", "-r", "-t", "command", "reload"]:
                actions.append(("reload", qml.read_bytes()))
                return '[{"success":true}]'
            if argv == ["umbriel", "outputs", "--json"]:
                return "[]"
            if argv == ["umbriel", "config", "validate"]:
                return "config: ok"
            if argv == ["umbriel", "msg", "config-reload"]:
                actions.append(("reload", qml.read_bytes()))
                return ""
            if argv == ["python3", str(idle), "start"]:
                actions.append(("idle-start", idle.read_bytes()))
                return ""
            if argv[:2] == ["bash", str(manager)]:
                actions.append((argv[2], manager.read_bytes()))
                return ""
            if argv == ["qs", "-c", f"awtarchy-{component}", "ipc", "call", "control", "ping"]:
                actions.append(("ping", qml.read_bytes()))
                if qml.read_bytes() == b"new bar":
                    candidate_pings += 1
                    if fail_ping:
                        return "not ready"
                return "ok"
            raise AssertionError(argv)

        def confirm():
            assert journal.is_dir()
            if legacy_session:
                assert legacy.read_bytes() == live_preview.LEGACY_SWAY_BRIDGE
            assert manifest.read_bytes() == b"new baseline"
            expected = [("reload", b"new bar"), ("restart", b"stock B"), ("ping", b"new bar")]
            if component == "umbriel":
                expected.append(("idle-start", b"idle B"))
            assert actions[-len(expected):] == expected
            actions.append(("decision", decision))
            return decision

        env = dict(XDG_CURRENT_DESKTOP=component, WAYLAND_DISPLAY="wayland-test", SWAYSOCK="/tmp/test-sway")
        with patch.dict(os.environ, env), patch.object(live_preview, "run", side_effect=ipc), \
                patch.object(live_preview, "choose_keep", side_effect=confirm):
            try:
                with ComponentTransaction(home, component, True) as tx:
                    candidate = LivePreview(home, component, baseline, {manager: b"stock B", idle: b"idle B"})
                    tx.write(idle, b"idle B", lambda p, b: durable_replace(p, b, 0o644))
                    tx.write(manager, b"stock B", lambda p, b: durable_replace(p, b, 0o755))
                    tx.write(qml, b"new bar", lambda p, b: durable_replace(p, b, 0o644))
                    tx.write(manifest, b"new baseline", lambda p, b: durable_replace(p, b, 0o644))
                    if legacy_session:
                        assert candidate.legacy_original == b"original legacy"
                        tx.write(legacy, live_preview.LEGACY_SWAY_BRIDGE,
                                 lambda p, b: durable_replace(p, b, 0o644),
                                 expected=baseline[live_preview.LEGACY_SWAY_KEY],
                                 check_expected=True)
                    candidate.commit(tx)
            except UserRollback:
                assert not decision and not fail_ping
            except ValueError as error:
                assert fail_ping and "IPC readiness" in str(error)
            else:
                assert decision and not fail_ping
            assert not journal.exists()
            if decision and not fail_ping:
                assert qml.read_bytes() == b"new bar"
                assert manager.read_bytes() == b"stock B"
                assert manifest.read_bytes() == b"new baseline"
            else:
                assert qml.read_bytes() == b"old bar"
                assert manager.read_bytes() == b"stock A"
                assert manifest.read_bytes() == previous
                expected = [("reload", b"old bar"), ("restart", b"stock A"), ("ping", b"old bar")]
                if component == "umbriel":
                    expected.append(("idle-start", b"idle A"))
                assert actions[-len(expected):] == expected
            if legacy_session:
                assert legacy.read_bytes() == (live_preview.LEGACY_SWAY_BRIDGE
                    if decision and not fail_ping else b"original legacy")
                assert (legacy.parent / "outputs").read_bytes() == b"personal layout"
            assert candidate_pings == 1
            assert sum(action[0] == "decision" for action in actions) == (0 if fail_ping else 1)
        with patch.dict(os.environ, env), patch.object(live_preview, "run") as calls:
            manager.write_bytes(b"custom")
            try:
                LivePreview(home, component, baseline)
            except ValueError as error:
                assert "customized" in str(error)
            else:
                raise AssertionError("Custom manager accepted")
            calls.assert_not_called()


for component in ("sway", "umbriel"):
    test_component(component, True)
    test_component(component, False)
    test_component(component, False, fail_ping=True)

for keep, fail in ((True, False), (False, False), (False, True)):
    test_component("sway", keep, fail_ping=fail, legacy_session=True)

# Exercise the real shell dispatcher in isolation, including the rollback
# status and restored-shell action. The actual Python journal is tested above.
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
start = runtime.index("preview_active_component_update() {")
end = runtime.index("\n}\n", start) + 3
helper = runtime[start:end]
with tempfile.TemporaryDirectory(prefix="live-dispatch-") as tmp:
    root = Path(tmp)
    for name in ("sway", "umbriel"):
        source = root / "repo/compositors" / name
        source.mkdir(parents=True)
        (source / "sync.py").write_text('"--live-preview"\n')
    (root / "repo/compositors/live_preview.py").touch()
    home = root / "home"
    state = home / ".local/state/awtarchy"
    state.mkdir(parents=True)
    for component in ("sway", "umbriel"):
        (state / f"{component}-managed-baseline.json").touch()

    script = helper + """
set -eu
HOME_DIR="$1/home"
STATE_DIR="$HOME_DIR/.local/state/awtarchy"
XDG_CURRENT_DESKTOP="$2"
WAYLAND_DISPLAY=wayland-test
SWAYSOCK=/tmp/test-sway
ASSUME_YES=0
active_component_preview=''
active_component_preview_status=0
log() { :; }
warn() { :; }
pacman() { return 0; }
is_interactive() { return 0; }
rollback_changes() { printf 'primary rollback\\n'; }
run_target() {
    if [[ "$*" == *'/sync.py apply '* ]]; then
        printf 'candidate %s\\n' "$*"
        return "$3_STATUS"
    fi
    printf 'restore %s\\n' "$*"
}
"""
    # The fixture status is passed as a separate variable, not a command.
    script = script.replace('return "$3_STATUS"', 'return "$FIXTURE_STATUS"')
    script += """
FIXTURE_STATUS="$3"
rc=0
preview_active_component_update "$1/repo" --reset-managed || rc=$?
printf 'result %s %s %s\\n' "$rc" "$active_component_preview" "$active_component_preview_status"
"""
    for component in ("sway", "umbriel"):
        for code in (0, 20, 22, 23, 1):
            result = subprocess.run(["bash", "-c", script, "test", str(root), component, str(code)],
                                    text=True, capture_output=True, check=True, timeout=10)
            output = result.stdout
            assert f"/{component}/sync.py apply " in output, output
            assert "--reset-managed --live-preview confirm" in output, output
            if code in (0, 22):
                assert f"result 0 {component} {code}" in output, output
                assert "primary rollback" not in output
            elif code == 23:
                assert "result 1  0" in output and "primary rollback" not in output
            else:
                assert "primary rollback" in output and f"live_preview.py {component}" in output
                assert f"result {code}  0" in output, output

print("Live compositor preview, keep/rollback and dispatch regressions passed.")
