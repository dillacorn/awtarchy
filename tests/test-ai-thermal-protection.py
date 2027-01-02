#!/usr/bin/env python3
"""Offline GPU thermal protection regression (issue #72).

No real GPU sensors, services, fan writes, packages, sudoers changes or user
state are used. Every temperature, fan mode and RPM value comes from a
user-owned fixture tree outside the real /sys, selected through the guarded
AWTARCHY_THERMAL_HWMON_ROOT override. The embedded thermal program is
exercised exactly as the CLI invokes it (python3 -I -B reading the program
from stdin, with the state directory and launcher arguments): the program
exceeds the kernel's single-argument size limit, so it must never be passed
as an argv element.

The privileged fan helper has no fixture mode and reads no environment
variables, so its production entrypoint is exercised only as a non-root
subprocess that must fail closed (and must ignore hostile fixture variables).
Its real recovery logic is exercised in isolation by importing the extracted
helper module and calling its internal operations against the non-/sys fixture
trees with an explicit fixture recovery journal. It never runs as root here and
no real sudo authorization is touched. The monitor's privileged routing is
exercised through a PATH-intercepting fake sudo that dispatches to that same
imported module, so the exact argv shape and the journal-bound restore are
verified without privilege.

The fixtures encode the documented amdgpu pwm*_enable semantics used by the
implementation: 0 = fan control disabled, 1 = manual PWM, 2 = automatic.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "local/bin/awtarchy"
PYTHON = "/usr/bin/python3"
assert os.geteuid() != 0, "Run in the isolated non-root integration suite"


def extract_heredoc(tag):
    """Extract one embedded heredoc program from the CLI verbatim."""
    text = CLI.read_text(encoding="utf-8")
    marker = "  cat <<'%s'\n" % tag
    assert marker in text, "heredoc marker missing: " + tag
    start = text.index(marker) + len(marker)
    end = text.index("\n%s\n" % tag, start)
    source = text[start:end + 1]
    compile(source, tag, "exec")
    return source


SOURCE = extract_heredoc("AWTARCHY_THERMAL_PY")
HELPER_SOURCE = extract_heredoc("AWTARCHY_THERMAL_HELPER_PY")


def make_gpu(root, entry, driver, temps=None, fans=None, device_target=None):
    """Create one isolated hwmon fixture device."""
    directory = root / entry
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "name").write_text(driver + "\n")
    for index, sensor in (temps or {}).items():
        if sensor.get("input") is not None:
            (directory / ("temp%d_input" % index)).write_text("%d\n" % sensor["input"])
        if sensor.get("max") is not None:
            (directory / ("temp%d_max" % index)).write_text("%d\n" % sensor["max"])
        if sensor.get("crit") is not None:
            (directory / ("temp%d_crit" % index)).write_text("%d\n" % sensor["crit"])
        if sensor.get("label"):
            (directory / ("temp%d_label" % index)).write_text(sensor["label"] + "\n")
    for channel, fan in (fans or {}).items():
        if fan.get("pwm") is not None:
            (directory / ("pwm%d" % channel)).write_text("%d\n" % fan["pwm"])
        if fan.get("enable") is not None:
            (directory / ("pwm%d_enable" % channel)).write_text("%d\n" % fan["enable"])
        if fan.get("max") is not None:
            (directory / ("pwm%d_max" % channel)).write_text("%d\n" % fan["max"])
        if fan.get("rpm") is not None:
            (directory / ("fan%d_input" % channel)).write_text("%d\n" % fan["rpm"])
    if device_target is not None:
        os.symlink(device_target, directory / "device")
    return directory


def set_temp(gpu_directory, index, value):
    (gpu_directory / ("temp%d_input" % index)).write_text("%d\n" % value)


def set_fan(gpu_directory, channel, pwm, enable):
    (gpu_directory / ("pwm%d" % channel)).write_text("%d\n" % pwm)
    (gpu_directory / ("pwm%d_enable" % channel)).write_text("%d\n" % enable)


def read_fan(gpu_directory, channel):
    pwm = int((gpu_directory / ("pwm%d" % channel)).read_text())
    enable = int((gpu_directory / ("pwm%d_enable" % channel)).read_text())
    return pwm, enable


BACKEND_LAUNCHER = """#!/usr/bin/env python3
import json
import os

path = os.environ.get("THERMAL_BACKEND_FIXTURE", "")
fallback = {"ollama": "Unknown", "llama_cpp": "Unknown", "strata": "Unknown",
            "running": [], "error": "verified backend status unavailable"}
try:
    with open(path, encoding="utf-8") as stream:
        value = json.load(stream)
except (OSError, ValueError):
    value = fallback
if not isinstance(value, dict) or not isinstance(value.get("running"), list):
    value = fallback
print(json.dumps(value))
"""


def thermal(state_dir, launcher, *args, env=None, timeout=30):
    """Run one embedded thermal action exactly like the CLI does.

    The program is passed on stdin (like the installed command), because it
    exceeds the kernel's single-argument size limit for argv."""
    environment = os.environ.copy()
    environment.pop("AWTARCHY_THERMAL_HWMON_ROOT", None)
    if env:
        environment.update({str(key): str(value) for key, value in env.items()})
    return subprocess.run(
        [PYTHON, "-I", "-B", "-", str(state_dir), str(launcher), *args],
        input=SOURCE, env=environment, text=True, capture_output=True,
        timeout=timeout)


def start_monitor(state_dir, launcher, env=None, extra=()):
    environment = os.environ.copy()
    environment.pop("AWTARCHY_THERMAL_HWMON_ROOT", None)
    if env:
        environment.update({str(key): str(value) for key, value in env.items()})
    process = subprocess.Popen(
        [PYTHON, "-I", "-B", "-", str(state_dir), str(launcher), "monitor", *extra],
        env=environment, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    # The program is read from stdin before it executes; write it fully and
    # close the pipe so the monitor starts with the fixture environment.
    process.stdin.write(SOURCE)
    process.stdin.close()
    return process


def stop_monitor(process, timeout=15):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=timeout)
    return process


def read_state(state_dir):
    try:
        return json.loads((state_dir / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def intervention_channels(state_dir):
    snapshot = read_state(state_dir) or {}
    intervention = snapshot.get("intervention") or {}
    return [record for record in intervention.get("channels", []) if isinstance(record, dict)]


def fan_latch_confirmed(state_dir, gpu, channels):
    # A pending recovery intent is deliberately persisted before the fan
    # write. Check completed readback, not just the early active flag.
    records = intervention_channels(state_dir)
    try:
        return all(any(record.get("channel") == channel and record.get("status") == "latched"
                       and "cooling_verified" in record for record in records)
                   and read_fan(gpu, channel) == (255, 1)
                   for channel in channels)
    except (OSError, ValueError):
        return False


def wait_until(predicate, timeout=30, interval=0.2):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    return None


def dead_pid():
    for candidate in range(4_000_000, 3_000_000, -1):
        try:
            os.kill(candidate, 0)
        except ProcessLookupError:
            return candidate
        except PermissionError:
            continue
    raise AssertionError("no dead pid found")


def write_config(state_dir, enabled, gpus, policy=None):
    state_dir.mkdir(parents=True, exist_ok=True)
    data = {"schema": 1, "enabled": enabled, "gpus": list(gpus)}
    data["policy"] = policy or {"warn_offset": 15, "intervene_offset": 5,
                                "critical_margin": 5, "debounce_samples": 3,
                                "interval_seconds": 2}
    (state_dir / "thermal-protection.json").write_text(json.dumps(data))


def running_backends(*names):
    return {"ollama": "Running" if "ollama" in names else "Stopped",
            "llama_cpp": "Running" if "llama.cpp" in names else "Unavailable",
            "strata": "Serving" if "strata" in names else "Not serving",
            "running": list(names)}


def unknown_backends():
    # A classifier answer with no error key but every service unknown: the
    # monitor must treat it conservatively (no release, no new intervention).
    return {"ollama": "Unknown", "llama_cpp": "Unknown", "strata": "Unknown",
            "running": []}


def fake_sudo(directory, body):
    """Create a PATH-intercepting fake sudo that runs `body`."""
    bins = directory
    bins.mkdir(parents=True, exist_ok=True)
    sudo = bins / "sudo"
    sudo.write_text("#!/usr/bin/env bash\n" + body)
    sudo.chmod(0o755)
    return bins


def load_helper_module(directory, name="awtarchy_thermal_helper"):
    """Materialize the embedded helper source and import it as a module.

    The production helper has no fixture mode and reads no environment
    variables, so its real recovery logic is exercised in isolation through its
    internal operations (which take explicit fixture parameters) rather than
    through any production bypass. Importing the module never runs main().
    """
    import importlib.util
    helper = directory / "thermal-fan-helper.py"
    helper.write_text(HELPER_SOURCE)
    helper.chmod(0o755)
    spec = importlib.util.spec_from_file_location(name, helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return helper, module


DISPATCHER_SOURCE = """#!/usr/bin/env python3
# Test-only dispatcher: runs the real extracted helper module's internal
# operations against a fixture recovery journal and fixture authorization
# record. This simulation is isolated from the production privileged helper;
# it supplies fixture parameters explicitly and never runs as root.
import importlib.util
import json
import sys

helper_path, journal_dir, auth_dir, op, directory, channel, pci = sys.argv[1:8]
spec = importlib.util.spec_from_file_location("awtarchy_thermal_helper", helper_path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
try:
    chan = int(channel)
except (ValueError, TypeError):
    print(json.dumps({"ok": False, "error": "invalid fan channel"}))
    sys.exit(1)
if op == "write-max":
    result = mod.write_max(directory, chan, pci, journal_dir, auth_dir)
elif op == "restore":
    result = mod.restore_channel(directory, chan, pci, journal_dir, auth_dir)
elif op == "reset-released":
    result = mod.reset_released(journal_dir)
else:
    result = {"ok": False, "error": "invalid fan helper arguments"}
print(json.dumps(result))
sys.exit(0 if result.get("ok") else 1)
"""


def privileged_sudo(directory, base, helper, journal, auth, sudo_log):
    """Create a PATH-intercepting fake sudo for the privileged fan path.

    It strips sudo's own options, records the exact argv the monitor passed,
    emulates root's ability to write the user-owned fixture files, and runs the
    real helper module's internal operations (via the dispatcher) against the
    fixture recovery journal and authorization record. The privilege probe is
    answered without touching any fan. No real sudo or root is involved.
    """
    dispatcher = base / "helper-dispatcher.py"
    dispatcher.write_text(DISPATCHER_SOURCE)
    dispatcher.chmod(0o755)
    bins = directory
    bins.mkdir(parents=True, exist_ok=True)
    sudo = bins / "sudo"
    # After stripping sudo's own options (-n, --) the remaining argv is
    # exactly: <helper> <operation> <directory> <channel> <pci>
    sudo.write_text(
        "#!/usr/bin/env bash\n"
        "while [[ $# -gt 0 && \"$1\" == -* ]]; do shift; done\n"
        "printf '%%s\\n' \"$*\" >> \"%s\"\n"
        "op=\"$2\"; dir=\"$3\"; ch=\"$4\"; pci=\"$5\"\n"
        "if [[ $# -eq 3 && $op == write-max && $dir == awtarchy-probe ]]; then\n"
        "  # The staging/monitor probe uses a safely invalid argument shape;\n"
        "  # answer it without touching any fan, like the real helper does.\n"
        "  echo '{\"ok\": false, \"error\": \"invalid fan helper arguments\"}'\n"
        "  exit 1\n"
        "fi\n"
        "if [[ $op == write-max || $op == restore ]]; then\n"
        "  # Emulate root: the real helper runs as root and is not blocked by\n"
        "  # these user-owned fixture permissions.\n"
        "  chmod u+w \"$dir/pwm$ch\" \"$dir/pwm${ch}_enable\" 2>/dev/null || true\n"
        "fi\n"
        "python3 \"%s\" \"%s\" \"%s\" \"%s\" \"$op\" \"$dir\" \"$ch\" \"$pci\"\n"
        "rc=$?\n"
        "if [[ $op == write-max || $op == restore ]]; then\n"
        "  chmod u-w \"$dir/pwm$ch\" \"$dir/pwm${ch}_enable\" 2>/dev/null || true\n"
        "fi\n"
        "exit $rc\n" % (sudo_log, dispatcher, helper, journal, auth))
    sudo.chmod(0o755)
    return bins


def write_auth_record(directory, grants):
    """Materialize a fixture authorization record: {pci: [channels]}."""
    directory.mkdir(parents=True, exist_ok=True)
    authorized = [{"pci": pci, "channels": channels} for pci, channels in grants.items()]
    path = directory / "authorization.json"
    path.write_text(json.dumps({"schema": 1, "authorized": authorized}, sort_keys=True))
    return path


with tempfile.TemporaryDirectory() as temporary:
    base = Path(temporary)
    launcher_stub = base / "backend-launcher.py"
    launcher_stub.write_text(BACKEND_LAUNCHER)
    launcher_stub.chmod(0o755)

    def bash_function(name):
        lines = CLI.read_text(encoding="utf-8").splitlines(keepends=True)
        out = []
        inside = False
        for line in lines:
            if not inside and line.startswith(name + "() {"):
                inside = True
            if inside:
                out.append(line)
                if line.rstrip("\n") == "}":
                    break
        assert out, "bash function not found: " + name
        return "".join(out)

    # Probe the actual backend classifier with no host CLI/process discovery.
    # A missing optional CLI can release a latch, a failed probe cannot.
    backend_bin = base / "backend-bin"
    backend_bin.mkdir()
    for tool in ("mktemp", "rm", "cat", "python3", "timeout"):
        (backend_bin / tool).symlink_to(shutil.which(tool))
    proc_root = base / "proc"
    proc_root.mkdir()
    backend_script = (
        "have() { command -v \"$1\" >/dev/null 2>&1; }\n"
        "ai_local_service_state() { echo Stopped; }\n"
        "ai_llama_detect() { echo STOPPED; }\n"
        "ai_llama_state_from_row() { echo Stopped; }\n"
        + bash_function("ai_bar_strata_status") + bash_function("ai_thermal_backends")
        + "ai_thermal_backends\n")

    def probe_backends():
        proc = subprocess.run(
            ["/usr/bin/bash"], input=backend_script,
            env={"PATH": str(backend_bin), "AWTARCHY_THERMAL_PROC_ROOT": str(proc_root)},
            text=True, capture_output=True, timeout=10)
        assert proc.returncode == 0, proc.stderr
        return json.loads(proc.stdout)

    absent_strata = probe_backends()
    assert absent_strata["strata"] == "Not installed" and not absent_strata["running"], absent_strata
    strata_stub = backend_bin / "strata"
    strata_stub.write_text("#!/bin/sh\nfalse\n")
    strata_stub.chmod(0o755)
    failed_strata = probe_backends()
    assert failed_strata["strata"] == "Unknown" and not failed_strata["running"], failed_strata

    # Recover only the unique verified amdgpu channel after hwmon renumbering.
    # The old directory now belongs to a different GPU with the same PWM.
    moved_root = base / "moved"
    moved_state = moved_root / "state"
    moved_state.mkdir(parents=True)
    moved_env = {"AWTARCHY_THERMAL_HWMON_ROOT": moved_root}
    moved_pci = "0000:0a:00.0"
    moved_target = base / "pci" / moved_pci
    moved_target.mkdir(parents=True)
    held_fans = {1: {"pwm": 255, "enable": 1}}
    replaced = make_gpu(moved_root, "hwmon0", "amdgpu", fans=held_fans,
                        device_target=base / "pci" / "0000:0b:00.0")
    moved = make_gpu(moved_root, "hwmon2", "amdgpu", fans=held_fans,
                     device_target=moved_target)

    def restore_moved(pci=moved_pci, channel=1):
        record = {"pci": pci, "gpu_id": "hwmon0", "directory": str(replaced),
                  "channel": channel, "original_enable": 1, "original_pwm": 82,
                  "target_pwm": 255, "status": "latched"}
        (moved_state / "state.json").write_text(json.dumps({
            "intervention": {"active": True, "channels": [record]}}))
        proc = thermal(moved_state, launcher_stub, "restore-owned", env=moved_env)
        assert proc.returncode == 0, proc.stderr
        assert read_fan(replaced, 1) == (255, 1)
        return intervention_channels(moved_state)[0]["status"]

    assert restore_moved() == "restored"
    assert read_fan(moved, 1) == (82, 1)
    set_fan(moved, 1, 125, 1)
    assert restore_moved() == "external"
    assert read_fan(moved, 1) == (125, 1)
    set_fan(moved, 1, 255, 1)
    assert restore_moved(channel=2) == "unresolved"
    assert restore_moved(pci="malformed") == "unresolved"
    assert restore_moved(pci="0000:0c:00.0") == "unresolved"
    (moved / "name").write_text("nvidia\n")
    assert restore_moved() == "unresolved"
    (moved / "name").write_text("amdgpu\n")
    duplicate = make_gpu(moved_root, "hwmon3", "amdgpu", fans=held_fans,
                         device_target=moved_target)
    assert restore_moved() == "unresolved"
    assert read_fan(moved, 1) == read_fan(duplicate, 1) == (255, 1)

    # ------------------------------------------------------------------
    # Detection: amdgpu fan control with PCI/card identity, NVIDIA
    # monitoring-only, amdgpu without PWM files stays monitoring-only, and
    # non-GPU hwmon devices are ignored entirely.
    # ------------------------------------------------------------------
    detect_dir = base / "detect"
    hwmon = detect_dir / "hwmon"
    pci_card = base / "pci" / "card0" / "0000:03:00.0"
    pci_card.mkdir(parents=True)
    gpu_amd = make_gpu(hwmon, "hwmon0", "amdgpu",
                       temps={1: {"input": 62000, "crit": 100000, "max": 60000, "label": "edge"},
                              2: {"input": 74000, "crit": 110000}},
                       fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1250}},
                       device_target=pci_card)
    gpu_nvidia = make_gpu(hwmon, "hwmon1", "nvidia", temps={1: {"input": 55000}})
    make_gpu(hwmon, "hwmon2", "k10temp", temps={1: {"input": 41000}})
    make_gpu(hwmon, "hwmon3", "amdgpu", temps={1: {"input": 50000, "crit": 100000}})
    # Deterministic supervision queries: this suite must never depend on the
    # host's systemd/loginctl state for the awtarchy thermal unit, so a fixture
    # fake reports "no unit, nothing loaded, lingering on" for every action.
    fake_systemd = base / "fake-systemd"
    fake_systemd.mkdir()
    fake_systemctl = fake_systemd / "systemctl"
    fake_systemctl.write_text(
        '#!/usr/bin/env bash\n'
        'if [ "${1:-}" = "--user" ] && [ "${2:-}" = "is-active" ]; then\n'
        '  echo inactive\n'
        '  exit 3\n'
        'fi\n'
        'exit 0\n')
    fake_systemctl.chmod(0o755)
    fake_loginctl = fake_systemd / "loginctl"
    fake_loginctl.write_text('#!/usr/bin/env bash\necho yes\n')
    fake_loginctl.chmod(0o755)
    detect_env = {"AWTARCHY_THERMAL_HWMON_ROOT": hwmon,
                  "PATH": str(fake_systemd) + os.pathsep + os.environ.get("PATH", ""),
                  "XDG_CONFIG_HOME": str(base / "empty-config")}
    result = thermal(detect_dir / "state", launcher_stub, "detect", env=detect_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    detected = json.loads(result.stdout)
    gpus = {item["id"]: item for item in detected["gpus"]}
    assert set(gpus) == {"hwmon0", "hwmon1", "hwmon3"}, gpus
    assert gpus["hwmon0"]["support"] == "fan-control"
    assert gpus["hwmon0"]["driver"] == "amdgpu"
    assert gpus["hwmon0"]["pci"] == "0000:03:00.0"
    assert gpus["hwmon0"]["card"] == "card0"
    assert gpus["hwmon0"]["sensors"][0]["role"] == "edge"
    assert gpus["hwmon0"]["sensors"][0]["label"] == "edge"
    assert gpus["hwmon0"]["sensors"][1]["role"] == "junction"
    fan = gpus["hwmon0"]["fans"][0]
    assert fan["channel"] == 1 and fan["pwm"] == 87 and fan["enable"] == 2
    assert fan["pwm_max"] == 255 and fan["rpm"] == 1250 and fan["writable"] is True
    assert gpus["hwmon1"]["support"] == "monitoring-only"
    assert gpus["hwmon1"]["pci"] == "-" and gpus["hwmon1"]["card"] == "-"
    assert gpus["hwmon1"]["sensors"][0]["role"] == "gpu"
    # amdgpu without documented PWM files is honestly monitoring-only.
    assert gpus["hwmon3"]["support"] == "monitoring-only"
    assert gpus["hwmon3"]["fans"] == []

    # Read-only actions never create state or touch fixture files.
    for action in ("status", "summary", "bar"):
        result = thermal(detect_dir / "fresh", launcher_stub, action, env=detect_env)
        assert result.returncode == 0, (action, result.stderr)
    assert not (detect_dir / "fresh").exists()
    result = thermal(detect_dir / "fresh", launcher_stub, "monitor", env=detect_env)
    # No configuration at all is a visible setup fault under the persistent
    # unit lifecycle, not a silent no-op.
    assert result.returncode != 0 and "no thermal protection configuration found" in result.stderr
    assert not (detect_dir / "fresh").exists()
    bar = json.loads(thermal(detect_dir / "state", launcher_stub, "bar", env=detect_env).stdout)
    assert bar == {"enabled": False, "monitor_running": False,
                   "monitor_unit_state": "inactive", "monitor_persistence": "none",
                   "stale": False,
                   "intervention_active": False,
                   "workload_mode": "ai-only",
                   "manual_max": {"requested": False, "active": False, "gpus": []},
                   "warnings": [], "gpus": [
                       {"id": "hwmon0", "driver": "amdgpu", "support": "fan-control",
                        "hottest_temp": 74000, "fan_mode": "automatic", "fan_pwm": 87,
                        "fan_rpm": 1250, "latched": False, "sources": []},
                       {"id": "hwmon1", "driver": "nvidia", "support": "monitoring-only",
                        "hottest_temp": 55000, "fan_mode": "unknown", "fan_pwm": None,
                        "fan_rpm": None, "latched": False, "sources": []},
                       {"id": "hwmon3", "driver": "amdgpu", "support": "monitoring-only",
                        "hottest_temp": 50000, "fan_mode": "unknown", "fan_pwm": None,
                        "fan_rpm": None, "latched": False, "sources": []}],
                   "updated": None}, bar

    # PWM mode semantics in the status report: 0 is never labeled a working
    # mode, 1 is manual, 2 is automatic.
    mode_dir = base / "modes"
    make_gpu(mode_dir / "hwmon", "hwmon0", "amdgpu",
             temps={1: {"input": 50000, "crit": 100000}},
             fans={1: {"pwm": 100, "enable": 0, "max": 255, "rpm": 900},
                   2: {"pwm": 120, "enable": 1, "max": 255, "rpm": 950}})
    status = thermal(mode_dir / "state", launcher_stub, "status",
                     env={"AWTARCHY_THERMAL_HWMON_ROOT": mode_dir / "hwmon"}).stdout
    assert "fan 1: mode no control" in status, status
    assert "fan 2: mode manual" in status, status

    # ------------------------------------------------------------------
    # Policy validation: bounds, ordering, integers, unknown keys, and
    # fail-closed behavior for invalid stored configuration.
    # ------------------------------------------------------------------
    policy_dir = base / "policy"
    state = policy_dir / "state"
    result = thermal(state, launcher_stub, "policy", "show", env=detect_env)
    # The conservative hardware-relative defaults are visible in a fresh show.
    assert result.returncode == 0 and "warn_offset: 25" in result.stdout
    assert "intervene_offset: 15" in result.stdout and "critical_margin: 10" in result.stdout
    for key, value in (("warn_offset", "31"), ("warn_offset", "4"),
                       ("intervene_offset", "16"), ("debounce_samples", "1"),
                       ("interval_seconds", "61"), ("warn_offset", "abc"),
                       ("warn_offset", "1.5"), ("nope", "5")):
        result = thermal(state, launcher_stub, "policy", "set", key, value, env=detect_env)
        assert result.returncode != 0, (key, value, result.stdout)
    assert not (state / "thermal-protection.json").exists()
    # Ordering is validated against the merged policy: with the conservative
    # intervene default of 15, lowering warn_offset below it must fail until
    # intervene is lowered first.
    result = thermal(state, launcher_stub, "policy", "set", "warn_offset", "10",
                     env=detect_env)
    assert result.returncode != 0 and "warn_offset" in result.stderr
    result = thermal(state, launcher_stub, "policy", "set", "intervene_offset", "5",
                     env=detect_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = thermal(state, launcher_stub, "policy", "set", "warn_offset", "10",
                     env=detect_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = thermal(state, launcher_stub, "policy", "set", "intervene_offset", "10",
                     env=detect_env)
    assert result.returncode != 0 and "warn_offset" in result.stderr
    result = thermal(state, launcher_stub, "policy", "set", "warn_offset", "15",
                     env=detect_env)
    assert result.returncode == 0
    saved = json.loads((state / "thermal-protection.json").read_text())
    assert saved["policy"]["warn_offset"] == 15 and saved["enabled"] is False
    assert thermal(state, launcher_stub, "policy", "value", "intervene_offset",
                   env=detect_env).stdout.strip() == "5"
    # Invalid stored configuration fails closed everywhere.
    (state / "thermal-protection.json").write_text("{invalid json")
    result = thermal(state, launcher_stub, "status", env=detect_env)
    assert "Configuration: configuration unreadable or invalid" in result.stdout
    result = thermal(state, launcher_stub, "monitor", env=detect_env)
    assert result.returncode != 0
    bar = json.loads(thermal(state, launcher_stub, "bar", env=detect_env).stdout)
    assert any("invalid" in warning for warning in bar["warnings"])
    assert bar["enabled"] is False
    result = thermal(state, launcher_stub, "policy", "show", env=detect_env)
    assert result.returncode == 0  # show falls back to defaults without crashing

    # ------------------------------------------------------------------
    # Fixture-root guards: relative paths, the real /sys tree and missing
    # directories are rejected; only user-owned fixture trees are accepted.
    # ------------------------------------------------------------------
    for override in ("relative/path", "/sys/class/hwmon", str(base / "missing-dir")):
        result = thermal(state, launcher_stub, "detect",
                         env={"AWTARCHY_THERMAL_HWMON_ROOT": override})
        assert result.returncode != 0, override
    assert "Invalid thermal hwmon fixture root" in result.stderr

    # A symlinked state directory is refused instead of followed.
    real_state = base / "policy" / "real-state"
    real_state.mkdir(parents=True)
    link_state = base / "policy" / "link-state"
    link_state.symlink_to(real_state)
    result = thermal(link_state, launcher_stub, "enable", "--gpus", "hwmon0",
                     env=detect_env)
    assert result.returncode != 0 and "symlink" in result.stderr
    assert list(real_state.iterdir()) == []

    # ------------------------------------------------------------------
    # Threshold derivation: hardware crit limits win, max is the fallback,
    # and sensors without any reported limit never trigger intervention.
    # ------------------------------------------------------------------
    limit_dir = base / "limits"
    limit_hwmon = limit_dir / "hwmon"
    limit_gpu = make_gpu(limit_hwmon, "hwmon0", "amdgpu",
                         temps={1: {"input": 96000, "crit": 100000, "max": 99000},
                                2: {"input": 90000, "max": 95000},
                                3: {"input": 70000}},
                         fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    limit_env = {"AWTARCHY_THERMAL_HWMON_ROOT": limit_hwmon,
                 "THERMAL_BACKEND_FIXTURE": limit_dir / "backends.json"}
    (limit_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    limit_state = limit_dir / "state"
    live = thermal(limit_state, launcher_stub, "live", env=limit_env)
    assert live.returncode == 0 and "96.0 °C" in live.stdout and "1000 RPM" in live.stdout, live.stdout
    set_temp(limit_gpu, 1, 97000)
    updated = thermal(limit_state, launcher_stub, "live", env=limit_env)
    assert "97.0 °C" in updated.stdout and read_fan(limit_gpu, 1) == (87, 2)
    set_temp(limit_gpu, 1, 96000)

    write_config(limit_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 3, "interval_seconds": 2})
    result = thermal(limit_state, launcher_stub, "monitor", "--max-cycles", "1",
                     env=limit_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    rows = read_state(limit_state)["gpus"][0]["sensors"]
    derived = {row["role"]: row for row in rows}
    # Only sensors with a hardware limit produce threshold rows.
    assert set(derived) == {"edge", "junction"}, derived
    assert derived["edge"]["limit"] == 100000  # crit wins over max
    assert derived["edge"]["warn_at"] == 85000
    assert derived["edge"]["intervene_at"] == 95000
    assert derived["junction"]["limit"] == 95000  # max fallback
    assert derived["junction"]["warn_at"] == 80000
    assert derived["junction"]["intervene_at"] == 90000
    # No limits anywhere: no rows, no intervention, honest status.
    noremits_dir = base / "no-limits"
    make_gpu(noremits_dir / "hwmon", "hwmon0", "amdgpu",
             temps={1: {"input": 99000}},
             fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    noremits_state = noremits_dir / "state"
    write_config(noremits_state, True, ["hwmon0"])
    noremits_env = {"AWTARCHY_THERMAL_HWMON_ROOT": noremits_dir / "hwmon"}
    result = thermal(noremits_state, launcher_stub, "monitor", "--max-cycles", "2",
                     env=noremits_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    snapshot = read_state(noremits_state)
    assert snapshot["gpus"][0]["sensors"] == []
    assert snapshot["intervention"]["active"] is False
    assert snapshot["intervention"]["channels"] == []
    assert read_fan(limit_hwmon / "hwmon0", 1) == (87, 2)  # untouched
    status = thermal(noremits_state, launcher_stub, "status", env=noremits_env).stdout
    assert "hardware limit not reported" in status

    # ------------------------------------------------------------------
    # Debounce: two consecutive above-threshold samples are not enough
    # when debounce_samples is 3; the bounded monitor leaves the fan alone.
    # ------------------------------------------------------------------
    debounce_dir = base / "debounce"
    debounce_hwmon = debounce_dir / "hwmon"
    debounce_gpu = make_gpu(debounce_hwmon, "hwmon0", "amdgpu",
                            temps={1: {"input": 96000, "crit": 100000}},
                            fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    debounce_env = {"AWTARCHY_THERMAL_HWMON_ROOT": debounce_hwmon,
                    "THERMAL_BACKEND_FIXTURE": debounce_dir / "backends.json"}
    (debounce_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    debounce_state = debounce_dir / "state"
    write_config(debounce_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 3, "interval_seconds": 2})
    result = thermal(debounce_state, launcher_stub, "monitor", "--max-cycles", "2",
                     env=debounce_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert read_fan(debounce_gpu, 1) == (87, 2)
    snapshot = read_state(debounce_state)
    assert snapshot["intervention"]["active"] is False
    assert snapshot["backends"]["running"] == ["ollama"]

    # ------------------------------------------------------------------
    # Full intervention lifecycle, phase 1: debounce met, fans raised to
    # the documented maximum in manual mode (1, never 0) with independent
    # sysfs verification, per-identity/per-channel records persisted before
    # any write, RPM verification, rising-temperature honesty, external
    # ownership release, and no reacquisition during the same workload.
    # ------------------------------------------------------------------
    live_dir = base / "live"
    live_hwmon = live_dir / "hwmon"
    live_gpu = make_gpu(live_hwmon, "hwmon0", "amdgpu",
                        temps={1: {"input": 96000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    live_env = {"AWTARCHY_THERMAL_HWMON_ROOT": live_hwmon,
                "THERMAL_BACKEND_FIXTURE": live_dir / "backends.json"}
    (live_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    live_state = live_dir / "state"
    write_config(live_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(live_state, launcher_stub, env=live_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(live_state, live_gpu, (1,)))
        assert latched, "intervention did not latch"
        # Manual mode is 1; amdgpu 0 means fan control disabled.
        assert read_fan(live_gpu, 1) == (255, 1)
        snapshot = read_state(live_state)
        record = snapshot["intervention"]["channels"][0]
        assert record["original_pwm"] == 87 and record["original_enable"] == 2
        assert record["target_pwm"] == 255 and record["channel"] == 1
        assert record["gpu_id"] == "hwmon0" and record["pci"] == "-"
        assert record["status"] == "latched"
        # A working tachometer verifies actual cooling.
        assert record["rpm"] == 1000 and record["cooling_verified"] is True
        assert snapshot["backends"]["running"] == ["ollama"]
        assert any("documented maximum" in note for note in snapshot["notes"])
        assert (live_state / "monitor.pid").exists()

        # Temperatures still rising after intervention warn honestly.
        set_temp(live_gpu, 1, 98000)
        rising = wait_until(lambda: any("still rising" in warning
                                        for row in (read_state(live_state) or {}).get("gpus", [])
                                        for warning in row["warnings"]))
        assert rising, "rising-temperature warning missing"

        # External fan ownership (automatic mode, different PWM) releases the
        # channel without overwriting it.
        set_fan(live_gpu, 1, 200, 2)
        released = wait_until(lambda: any("external fan ownership" in note
                                          for note in (read_state(live_state) or {}).get("notes", [])))
        assert released, "external ownership note missing"
        assert read_fan(live_gpu, 1) == (200, 2)  # external value preserved
        snapshot = read_state(live_state)
        assert snapshot["intervention"]["active"] is False
        assert any(item["latched"] is False for item in snapshot["gpus"])
        released_record = [item for item in snapshot["intervention"]["channels"]
                           if item.get("status") == "external"]
        assert len(released_record) == 1 and released_record[0]["channel"] == 1
        external_map = snapshot.get("external_ownership") or {}
        assert external_map.get("hwmon0", {}).get("channels") == [1]

        # The same workload keeps running: the externally released channel is
        # not reacquired, no matter how many cycles pass while it stays hot.
        for _ in range(3):
            time.sleep(2.2)
        assert read_fan(live_gpu, 1) == (200, 2), "external channel was reacquired"
        snapshot = read_state(live_state)
        assert snapshot["intervention"]["active"] is False
        assert any("released all fan channels to external fan control" in note
                   for note in snapshot["notes"]), snapshot["notes"]
        raised = [note for note in snapshot["notes"] if "documented maximum" in note]
        assert len(raised) == 1, "intervention was repeated after external release: %s" % raised
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # Full intervention lifecycle, phase 2: verified backend stop releases
    # and restores; unavailable/unknown backend status holds the latch and
    # never claims a false release; SIGTERM restores owned settings.
    # ------------------------------------------------------------------
    live2_dir = base / "live2"
    live2_hwmon = live2_dir / "hwmon"
    live2_gpu = make_gpu(live2_hwmon, "hwmon0", "amdgpu",
                         temps={1: {"input": 96000, "crit": 100000}},
                         fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    live2_env = {"AWTARCHY_THERMAL_HWMON_ROOT": live2_hwmon,
                 "THERMAL_BACKEND_FIXTURE": live2_dir / "backends.json"}
    (live2_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    live2_state = live2_dir / "state"
    write_config(live2_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(live2_state, launcher_stub, env=live2_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(live2_state, live2_gpu, (1,)))
        assert latched, "phase-2 latch failed"
        assert read_fan(live2_gpu, 1) == (255, 1)

        # A failed Strata query alone keeps the latch. An absent CLI does not.
        (live2_dir / "backends.json").write_text(json.dumps(failed_strata))
        assert wait_until(lambda: (read_state(live2_state) or {}).get("backends") == failed_strata)
        assert read_fan(live2_gpu, 1) == (255, 1)
        (live2_dir / "backends.json").write_text(json.dumps(absent_strata))
        stopped = wait_until(lambda: any("workloads stopped" in note
                                         for note in (read_state(live2_state) or {}).get("notes", [])))
        assert stopped, "backend-stop release missing"
        # Automatic restore switches to firmware control (2) and writes no PWM,
        # so the pwm file keeps its inert intervened value; only the mode matters.
        assert read_fan(live2_gpu, 1) == (255, 2)
        assert not (read_state(live2_state) or {}).get("intervention", {}).get("active")

        # The backend runs again: the still-hot GPU re-latches after the
        # debounce window (intervention is only ever attempted with a
        # verified running backend, so the restart must precede the wait).
        (live2_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
        latched = wait_until(lambda: fan_latch_confirmed(live2_state, live2_gpu, (1,)))
        assert latched, "re-latch failed"
        assert read_fan(live2_gpu, 1) == (255, 1)

        # An unavailable backend inventory never claims a false release: the
        # latch is held and the status degrades honestly.
        (live2_dir / "backends.json").unlink()
        held = wait_until(lambda: any("unavailable or unknown" in warning
                                      for row in (read_state(live2_state) or {}).get("gpus", [])
                                      for warning in row["warnings"]), timeout=15)
        assert held, "unavailable-backend warning missing"
        assert (read_state(live2_state) or {}).get("intervention", {}).get("active") is True
        assert read_fan(live2_gpu, 1) == (255, 1)
    finally:
        stop_monitor(process)
    # Clean exit restored the owned settings and removed the pid file. The
    # second intervention recorded the then-current automatic state, so the
    # PWM file keeps its inert value and only the mode is restored.
    assert read_fan(live2_gpu, 1) == (255, 2)
    assert not (live2_state / "monitor.pid").exists()
    snapshot = read_state(live2_state)
    assert snapshot["intervention"]["active"] is False
    assert any("restored" in note for note in snapshot["intervention"]["notes"])

    # ------------------------------------------------------------------
    # Process-level workload evidence (issue #77): a backend launched
    # directly or over SSH leaves no verified service state, but its
    # process is positive evidence and must trigger intervention. Process
    # evidence alone never releases a latch while service states are
    # unknown; only a fully known, stopped state releases it.
    # ------------------------------------------------------------------
    proc_dir = base / "process-workload"
    proc_hwmon = proc_dir / "hwmon"
    proc_gpu = make_gpu(proc_hwmon, "hwmon0", "amdgpu",
                        temps={1: {"input": 96000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    proc_env = {"AWTARCHY_THERMAL_HWMON_ROOT": proc_hwmon,
                "THERMAL_BACKEND_FIXTURE": proc_dir / "backends.json"}
    proc_state = proc_dir / "state"
    write_config(proc_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    # Process-only evidence: every verified service is Unknown, but a
    # workload process is running (the SSH/direct-launch shape).
    (proc_dir / "backends.json").write_text(json.dumps(
        {"ollama": "Unknown", "llama_cpp": "Unknown", "strata": "Unknown",
         "running": [], "processes": ["llama-server"]}))
    process = start_monitor(proc_state, launcher_stub, env=proc_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(proc_state, proc_gpu, (1,)))
        assert latched, "process-only intervention failed to latch"
        assert read_fan(proc_gpu, 1) == (255, 1)
        snapshot = read_state(proc_state)
        assert any("workload detected as running process(es): llama-server" in note
                   for note in snapshot["notes"]), snapshot["notes"]

        # The process disappears but service states stay unknown: the latch
        # is held and reported honestly, never silently released on process
        # evidence alone.
        (proc_dir / "backends.json").write_text(json.dumps(
            {"ollama": "Unknown", "llama_cpp": "Unknown", "strata": "Unknown",
             "running": [], "processes": []}))
        held = wait_until(lambda: any("intervention remains latched" in warning
                                      for row in (read_state(proc_state) or {}).get("gpus", [])
                                      for warning in row["warnings"]), timeout=20)
        assert held, "held-latch warning missing"
        snapshot = read_state(proc_state)
        assert snapshot["intervention"]["active"] is True, snapshot
        assert read_fan(proc_gpu, 1) == (255, 1)

        # A fully known stopped state with no processes releases and restores.
        (proc_dir / "backends.json").write_text(json.dumps(running_backends()))
        stopped = wait_until(lambda: any("workloads stopped" in note
                                         for note in (read_state(proc_state) or {}).get("notes", [])),
                             timeout=20)
        assert stopped, "known-stop release missing"
        assert read_fan(proc_gpu, 1) == (255, 2)
        assert not (read_state(proc_state) or {}).get("intervention", {}).get("active")
    finally:
        stop_monitor(process)
    assert not (proc_state / "monitor.pid").exists()

    # ------------------------------------------------------------------
    # Monitoring-only GPU: warnings only, never a fan write, and no
    # privilege probe for unsupported hardware.
    # ------------------------------------------------------------------
    monitor_only_dir = base / "monitor-only"
    monitor_only_hwmon = monitor_only_dir / "hwmon"
    make_gpu(monitor_only_hwmon, "hwmon0", "nvidia",
             temps={1: {"input": 99000, "crit": 100000}})
    monitor_only_env = {"AWTARCHY_THERMAL_HWMON_ROOT": monitor_only_hwmon,
                        "THERMAL_BACKEND_FIXTURE": monitor_only_dir / "backends.json"}
    (monitor_only_dir / "backends.json").write_text(json.dumps(running_backends("strata")))
    monitor_only_state = monitor_only_dir / "state"
    write_config(monitor_only_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 2,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(monitor_only_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=monitor_only_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    snapshot = read_state(monitor_only_state)
    warnings = [warning for row in snapshot["gpus"] for warning in row["warnings"]]
    assert any("no verified fan-control interface" in warning for warning in warnings), warnings
    assert any("hardware limit" in warning and "stop the workload" in warning for warning in warnings), warnings
    assert snapshot["intervention"]["active"] is False
    assert snapshot["backends"]["running"] == ["strata"]

    # ------------------------------------------------------------------
    # Privileged fan helper: the production entrypoint is exercised as a
    # non-root subprocess that must fail closed and ignore hostile fixture
    # environment variables. Its real recovery logic is exercised in isolation
    # through internal operations against the non-/sys fixture trees with an
    # explicit fixture recovery journal. It never runs as root here.
    # ------------------------------------------------------------------
    helper_path, helper = load_helper_module(base)
    helper_hwmon = base / "helper-hwmon"
    helper_pci = base / "pci" / "card8" / "0000:03:00.0"
    helper_pci.mkdir(parents=True)
    helper_gpu = make_gpu(helper_hwmon, "hwmon0", "amdgpu",
                          temps={1: {"input": 50000, "crit": 100000}},
                          fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                          device_target=helper_pci)
    helper_journal = base / "helper-recovery-journal"
    helper_journal.mkdir()
    # The root-owned authorization boundary is fixture-backed here: it covers
    # exactly the GPUs and channels these tests explicitly operate on, like
    # the record installed by the enable decision.
    helper_auth = base / "helper-auth"
    write_auth_record(helper_auth, {"0000:03:00.0": [1], "0000:05:00.0": [1],
                                    "0000:07:00.0": [1]})
    helper_pci_id = "0000:03:00.0"

    def run_helper(*args, env=None):
        environment = os.environ.copy()
        if env:
            environment.update({str(key): str(value) for key, value in env.items()})
        return subprocess.run([str(helper_path), *args], env=environment,
                              text=True, capture_output=True, timeout=30)

    # The production entrypoint has no fixture mode and reads no environment
    # variables: hostile fixture variables are ignored, a forged legacy
    # argument vector is refused, and every operation fails closed for a
    # non-root caller without touching any fan or journal.
    hostile = {"AWTARCHY_THERMAL_FAN_HELPER_FIXTURE": "1",
               "AWTARCHY_THERMAL_HWMON_ROOT": str(base)}
    result = run_helper("restore", str(helper_gpu), "1", "87", "2", env=hostile)
    assert result.returncode != 0, (result.stdout, result.stderr)
    assert "invalid fan helper arguments" in result.stdout
    result = run_helper("write-max", str(helper_gpu), "1", env=hostile)
    assert result.returncode != 0 and "invalid fan helper arguments" in result.stdout
    result = run_helper("write-max", str(helper_gpu), "1", helper_pci_id, env=hostile)
    assert result.returncode != 0 and "root" in result.stdout
    result = run_helper("write-max", "/sys/class/hwmon/hwmon0", "1", helper_pci_id)
    assert result.returncode != 0 and "root" in result.stdout
    # The read-only pending journal query also requires root.
    result = run_helper("pending", env=hostile)
    assert result.returncode != 0 and "root" in result.stdout
    # The fixed release-state reset also requires root and never runs for a
    # non-root caller, even with hostile fixture variables present.
    result = run_helper("reset-released", env=hostile)
    assert result.returncode != 0 and "root" in result.stdout
    assert read_fan(helper_gpu, 1) == (87, 2)
    assert not (helper_journal / "recovery.json").exists()

    # write-max records the original settings in the recovery journal BEFORE
    # any fan write, then raises the channel in manual mode (1).
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(helper_journal),
                              str(helper_auth))
    assert result["ok"] is True and result["readback_enable"] == 1
    assert read_fan(helper_gpu, 1) == (255, 1)
    journal_data = json.loads((helper_journal / "recovery.json").read_text())
    entry = journal_data["entries"][0]
    assert entry["status"] == "owned" and entry["pci"] == helper_pci_id
    assert (entry["original_pwm"], entry["original_enable"]) == (87, 2)

    # restore re-applies only the journal's recorded settings for this exact
    # GPU and channel; automatic mode (2) switches to firmware control and
    # leaves PWM entirely under firmware control — no PWM write occurs — so
    # it is confirmed by mode alone, without an exact PWM readback.
    result = helper.restore_channel(str(helper_gpu), 1, helper_pci_id,
                                    str(helper_journal), str(helper_auth))
    assert result["ok"] is True and result["pwm_readback_required"] is False
    # The pwm file keeps its inert intervened value; firmware owns PWM now.
    assert read_fan(helper_gpu, 1) == (255, 2)
    journal_data = json.loads((helper_journal / "recovery.json").read_text())
    assert journal_data["entries"][0]["status"] == "restored"

    # An unrecorded target is refused: restore without a genuine journal entry
    # can never write, even for a verified amdgpu device inside the
    # authorization scope.
    result = helper.restore_channel(str(helper_gpu), 1, "0000:04:00.0",
                                    str(helper_journal), str(helper_auth))
    assert result["ok"] is False
    assert read_fan(helper_gpu, 1) == (255, 2)

    # A settled record is never restored twice.
    helper.write_max(str(helper_gpu), 1, helper_pci_id, str(helper_journal),
                     str(helper_auth))
    assert helper.restore_channel(str(helper_gpu), 1, helper_pci_id,
                                  str(helper_journal), str(helper_auth))["ok"] is True
    result = helper.restore_channel(str(helper_gpu), 1, helper_pci_id,
                                    str(helper_journal), str(helper_auth))
    assert result["ok"] is False and "already settled" in result["error"]
    assert read_fan(helper_gpu, 1) == (255, 2)

    # A missing pwmN_max falls back to the documented 255 maximum.
    nomax_pci = base / "pci" / "card1" / "0000:05:00.0"
    nomax_pci.mkdir(parents=True)
    nomax_gpu = make_gpu(helper_hwmon, "hwmon1", "amdgpu",
                         temps={1: {"input": 50000}},
                         fans={1: {"pwm": 10, "enable": 2}},
                         device_target=nomax_pci)
    result = helper.write_max(str(nomax_gpu), 1, "0000:05:00.0", str(helper_journal),
                              str(helper_auth))
    assert result["ok"] is True and result["target_pwm"] == 255
    assert read_fan(nomax_gpu, 1) == (255, 1)
    assert helper.restore_channel(str(nomax_gpu), 1, "0000:05:00.0",
                                  str(helper_journal), str(helper_auth))["ok"] is True

    # A channel recorded as disabled (0) is restored to enable=0 only.
    disabled_pci = base / "pci" / "card2" / "0000:07:00.0"
    disabled_pci.mkdir(parents=True)
    disabled_gpu = make_gpu(helper_hwmon, "hwmon3", "amdgpu",
                            temps={1: {"input": 50000}},
                            fans={1: {"pwm": 30, "enable": 0, "max": 255}},
                            device_target=disabled_pci)
    result = helper.write_max(str(disabled_gpu), 1, "0000:07:00.0", str(helper_journal),
                              str(helper_auth))
    assert result["ok"] is True and read_fan(disabled_gpu, 1) == (255, 1)
    result = helper.restore_channel(str(disabled_gpu), 1, "0000:07:00.0",
                                    str(helper_journal), str(helper_auth))
    assert result["ok"] is True
    assert read_fan(disabled_gpu, 1)[1] == 0

    # Validation rejects non-amdgpu targets, invalid channels and invalid PCI
    # identities in the isolated operations as well.
    other = make_gpu(helper_hwmon, "hwmon2", "nvidia", temps={1: {"input": 50000}},
                     fans={1: {"pwm": 10, "enable": 2, "max": 255}})
    result = helper.write_max(str(other), 1, "0000:06:00.0", str(helper_journal),
                              str(helper_auth))
    assert result["ok"] is False and "amdgpu" in result["error"]
    assert helper.write_max(str(helper_gpu), 0, helper_pci_id,
                            str(helper_journal), str(helper_auth))["ok"] is False
    assert helper.write_max(str(helper_gpu), 9, helper_pci_id,
                            str(helper_journal), str(helper_auth))["ok"] is False
    assert helper.write_max(str(helper_gpu), 1, "not-a-pci",
                            str(helper_journal), str(helper_auth))["ok"] is False
    assert helper.restore_channel(str(helper_gpu), 1, "not-a-pci",
                                  str(helper_journal), str(helper_auth))["ok"] is False

    # The hwmon directory number is not a stable identity: when the device
    # symlink is reassigned to a different PCI GPU, both write-max and restore
    # refuse instead of trusting the directory.
    reassigned = base / "pci" / "card9" / "0000:09:00.0"
    reassigned.mkdir(parents=True)
    os.unlink(helper_gpu / "device")
    os.symlink(reassigned, helper_gpu / "device")
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(helper_journal),
                              str(helper_auth))
    assert result["ok"] is False and "identity" in result["error"]
    result = helper.restore_channel(str(helper_gpu), 1, helper_pci_id,
                                    str(helper_journal), str(helper_auth))
    assert result["ok"] is False
    os.unlink(helper_gpu / "device")
    os.symlink(helper_pci, helper_gpu / "device")

    # A journal that cannot be written fails closed before any fan write.
    blocked_journal = base / "helper-blocked-journal"
    blocked_journal.mkdir()
    blocked_journal.chmod(0o555)
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(blocked_journal),
                              str(helper_auth))
    assert result["ok"] is False and "journal" in result["error"]
    assert read_fan(helper_gpu, 1) == (255, 2)
    blocked_journal.chmod(0o755)

    # A corrupt journal fails closed instead of guessing recovery values.
    corrupt_journal = base / "helper-corrupt-journal"
    corrupt_journal.mkdir()
    (corrupt_journal / "recovery.json").write_text("{not json")
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(corrupt_journal),
                              str(helper_auth))
    assert result["ok"] is False and "journal" in result["error"]
    assert read_fan(helper_gpu, 1) == (255, 2)

    # Journal trimming never discards a pending (owned) recovery record, even
    # when far more settled history exists than the retention limit.
    trim_journal = base / "helper-trim-journal"
    trim_journal.mkdir()
    entries = []
    for index in range(80):
        entries.append({"pci": "0000:%02x:00.0" % index, "channel": 1,
                        "directory": str(helper_gpu), "original_pwm": 50,
                        "original_enable": 2, "target_pwm": 255,
                        "status": "restored", "restored_at": index})
    entries.append({"pci": "0000:ff:00.0", "channel": 1, "directory": str(helper_gpu),
                    "original_pwm": 50, "original_enable": 2, "target_pwm": 255,
                    "status": "owned", "since": 1})
    helper.save_journal(str(trim_journal), entries)
    data = json.loads((trim_journal / "recovery.json").read_text())
    statuses = [item["status"] for item in data["entries"]]
    assert "owned" in statuses, data["entries"]
    assert sum(1 for item in data["entries"] if item["status"] == "restored") <= 64

    # ------------------------------------------------------------------
    # Round-3 regressions: original preservation across repeated
    # interventions, ownership checks, the root-owned authorization
    # boundary, journal serialization, and restore ordering.
    # ------------------------------------------------------------------
    import fcntl as test_fcntl

    def fresh_fixture(name, pci_id, pwm=87, enable=2):
        # The device symlink's final path component is the stable PCI
        # identity the helper resolves, so fixtures use valid addresses.
        pci = base / "pci" / name / pci_id
        pci.mkdir(parents=True)
        gpu = make_gpu(base / "helper-hwmon", "hwmon-%s" % name,
                       "amdgpu", temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": pwm, "enable": enable, "max": 255, "rpm": 1000}},
                       device_target=pci)
        journal = base / ("journal-" + name)
        journal.mkdir()
        return gpu, journal, pci_id

    # A repeated write-max for a channel that is still owned never overwrites
    # the recorded original settings with the intervened ones: the true
    # originals survive until recovery settles.
    rep_gpu, rep_journal, rep_pci = fresh_fixture("card-rep", "0000:10:00.0")
    rep_auth = base / "auth-rep"
    write_auth_record(rep_auth, {rep_pci: [1]})
    result = helper.write_max(str(rep_gpu), 1, rep_pci, str(rep_journal), str(rep_auth))
    assert result["ok"] is True
    assert read_fan(rep_gpu, 1) == (255, 1)
    # Intervene again while the channel is still owned.
    result = helper.write_max(str(rep_gpu), 1, rep_pci, str(rep_journal), str(rep_auth))
    assert result["ok"] is True
    entry = json.loads((rep_journal / "recovery.json").read_text())["entries"][0]
    assert (entry["original_pwm"], entry["original_enable"]) == (87, 2), entry
    assert entry["status"] == "owned"
    assert sum(1 for item in json.loads((rep_journal / "recovery.json").read_text())["entries"]
               if item["channel"] == 1) == 1, "pending records must not accumulate"
    result = helper.restore_channel(str(rep_gpu), 1, rep_pci, str(rep_journal), str(rep_auth))
    assert result["ok"] is True
    # The preserved original (87, 2) drove the restore, but automatic mode
    # leaves PWM to firmware, so the pwm file keeps its intervened value.
    assert read_fan(rep_gpu, 1) == (255, 2)

    # An invalid prior owned record fails closed instead of silently
    # re-journaling the intervened state as the original.
    bad_gpu, bad_journal, bad_pci = fresh_fixture("card-bad", "0000:11:00.0")
    bad_auth = base / "auth-bad"
    write_auth_record(bad_auth, {bad_pci: [1]})
    helper.write_max(str(bad_gpu), 1, bad_pci, str(bad_journal), str(bad_auth))
    data = json.loads((bad_journal / "recovery.json").read_text())
    data["entries"][0]["original_pwm"] = "87"  # corrupt: not an integer
    (bad_journal / "recovery.json").write_text(json.dumps(data))
    result = helper.write_max(str(bad_gpu), 1, bad_pci, str(bad_journal), str(bad_auth))
    assert result["ok"] is False and "invalid" in result["error"]
    assert read_fan(bad_gpu, 1) == (255, 1)

    # A partial write (manual mode entered, PWM write failed) leaves the
    # channel at its original PWM with an owned record. Restore recognises
    # this feature's own fingerprint and completes the restoration.
    part_gpu, part_journal, part_pci = fresh_fixture("card-part", "0000:12:00.0")
    part_auth = base / "auth-part"
    write_auth_record(part_auth, {part_pci: [1]})
    (part_gpu / "pwm1").chmod(0o444)
    result = helper.write_max(str(part_gpu), 1, part_pci, str(part_journal), str(part_auth))
    assert result["ok"] is False
    assert read_fan(part_gpu, 1) == (87, 1), "partial write must leave manual mode at the original PWM"
    entry = json.loads((part_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned" and entry["target_pwm"] == 255
    (part_gpu / "pwm1").chmod(0o644)
    result = helper.restore_channel(str(part_gpu), 1, part_pci, str(part_journal), str(part_auth))
    assert result["ok"] is True
    assert read_fan(part_gpu, 1) == (87, 2)

    # An external change on a partial-write fingerprint is released, never
    # overwritten: only this feature's exact fingerprint restores.
    ext2_gpu, ext2_journal, ext2_pci = fresh_fixture("card-ext2", "0000:13:00.0")
    ext2_auth = base / "auth-ext2"
    write_auth_record(ext2_auth, {ext2_pci: [1]})
    (ext2_gpu / "pwm1").chmod(0o444)
    assert helper.write_max(str(ext2_gpu), 1, ext2_pci, str(ext2_journal), str(ext2_auth))["ok"] is False
    (ext2_gpu / "pwm1").chmod(0o644)
    set_fan(ext2_gpu, 1, 200, 1)  # external manual control at a different PWM
    result = helper.restore_channel(str(ext2_gpu), 1, ext2_pci, str(ext2_journal), str(ext2_auth))
    assert result["ok"] is False and result.get("released") is True
    assert read_fan(ext2_gpu, 1) == (200, 1), "external change was overwritten"
    entry = json.loads((ext2_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "released"

    # External fan ownership on an owned channel: restore releases the record
    # without overwriting, fighting or re-acquiring the external change.
    ext_gpu, ext_journal, ext_pci = fresh_fixture("card-ext", "0000:14:00.0")
    ext_auth = base / "auth-ext"
    write_auth_record(ext_auth, {ext_pci: [1]})
    assert helper.write_max(str(ext_gpu), 1, ext_pci, str(ext_journal), str(ext_auth))["ok"] is True
    set_fan(ext_gpu, 1, 200, 2)  # external fan control takes the channel
    result = helper.restore_channel(str(ext_gpu), 1, ext_pci, str(ext_journal), str(ext_auth))
    assert result["ok"] is False and result.get("released") is True
    assert read_fan(ext_gpu, 1) == (200, 2), "external change was overwritten"
    entry = json.loads((ext_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "released"
    # The released channel is never restored again.
    result = helper.restore_channel(str(ext_gpu), 1, ext_pci, str(ext_journal), str(ext_auth))
    assert result["ok"] is False and "already settled" in result["error"]

    # Authorization boundary: a caller-supplied PCI identity alone is never
    # sufficient. Both write-max and restore fail closed without a
    # root-owned record covering the exact GPU and channel.
    noauth_journal = base / "helper-noauth-journal"
    noauth_journal.mkdir()
    empty_auth = base / "helper-empty-auth"
    empty_auth.mkdir()
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(noauth_journal),
                              str(empty_auth))
    assert result["ok"] is False and "authorization" in result["error"]
    assert not (noauth_journal / "recovery.json").exists()
    assert read_fan(helper_gpu, 1) == (255, 2)
    # A record covering a different GPU does not authorize this GPU.
    wrong_gpu_auth = base / "helper-wronggpu-auth"
    write_auth_record(wrong_gpu_auth, {"0000:99:00.0": [1]})
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(noauth_journal),
                              str(wrong_gpu_auth))
    assert result["ok"] is False and "authorization" in result["error"]
    # A record covering the GPU but not this channel does not authorize it.
    wrong_channel_auth = base / "helper-wrongchannel-auth"
    write_auth_record(wrong_channel_auth, {helper_pci_id: [2]})
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(noauth_journal),
                              str(wrong_channel_auth))
    assert result["ok"] is False and "authorization" in result["error"]
    assert read_fan(helper_gpu, 1) == (255, 2)
    # A corrupt authorization record fails closed instead of guessing scope.
    corrupt_auth = base / "helper-corrupt-auth"
    corrupt_auth.mkdir()
    (corrupt_auth / "authorization.json").write_text("{not json")
    result = helper.write_max(str(helper_gpu), 1, helper_pci_id, str(noauth_journal),
                              str(corrupt_auth))
    assert result["ok"] is False and "authorization" in result["error"]
    # Revocation after journaling: restore is refused even with a valid owned
    # record, and the record stays owned for a re-authorized retry.
    revoke_auth = base / "helper-revoke-auth"
    write_auth_record(revoke_auth, {helper_pci_id: [1]})
    revoke_journal = base / "helper-revoke-journal"
    revoke_journal.mkdir()
    assert helper.write_max(str(helper_gpu), 1, helper_pci_id, str(revoke_journal),
                            str(revoke_auth))["ok"] is True
    assert read_fan(helper_gpu, 1) == (255, 1)
    (revoke_auth / "authorization.json").unlink()
    result = helper.restore_channel(str(helper_gpu), 1, helper_pci_id, str(revoke_journal),
                                    str(revoke_auth))
    assert result["ok"] is False and "authorization" in result["error"]
    assert read_fan(helper_gpu, 1) == (255, 1)
    entry = json.loads((revoke_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned"
    write_auth_record(revoke_auth, {helper_pci_id: [1]})
    assert helper.restore_channel(str(helper_gpu), 1, helper_pci_id, str(revoke_journal),
                                  str(revoke_auth))["ok"] is True
    # Automatic restore: mode 2 only, PWM left to firmware (the pwm file keeps
    # the value recorded as original by this journal's write-max).
    assert read_fan(helper_gpu, 1) == (255, 2)

    # Journal serialization: while another privileged transaction holds the
    # journal lock, a second write fails closed without touching the fan.
    lock_gpu, lock_journal, lock_pci = fresh_fixture("card-lock", "0000:15:00.0")
    lock_auth = base / "auth-lock"
    write_auth_record(lock_auth, {lock_pci: [1]})
    handle = open(lock_journal / "journal.lock", "a+")
    test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_EX)
    try:
        result = helper.write_max(str(lock_gpu), 1, lock_pci, str(lock_journal),
                                  str(lock_auth), lock_timeout=0.2)
    finally:
        test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_UN)
        handle.close()
    assert result["ok"] is False and "busy" in result["error"]
    assert read_fan(lock_gpu, 1) == (87, 2)
    assert not (lock_journal / "recovery.json").exists()
    # The same transaction succeeds once the peer releases the lock.
    assert helper.write_max(str(lock_gpu), 1, lock_pci, str(lock_journal),
                            str(lock_auth))["ok"] is True
    assert helper.restore_channel(str(lock_gpu), 1, lock_pci, str(lock_journal),
                                  str(lock_auth))["ok"] is True

    # The authoritative pending query answers False when empty or settled,
    # True while an owned record exists, and None when the journal is
    # unreadable (fail closed).
    pending_journal = base / "helper-pending-journal"
    pending_journal.mkdir()
    pending_auth = base / "helper-pending-auth"
    write_auth_record(pending_auth, {helper_pci_id: [1]})
    assert helper.journal_pending(str(pending_journal)) is False
    assert helper.write_max(str(helper_gpu), 1, helper_pci_id, str(pending_journal),
                            str(pending_auth))["ok"] is True
    assert helper.journal_pending(str(pending_journal)) is True
    assert helper.restore_channel(str(helper_gpu), 1, helper_pci_id, str(pending_journal),
                                  str(pending_auth))["ok"] is True
    assert helper.journal_pending(str(pending_journal)) is False
    (pending_journal / "recovery.json").write_text("{not json")
    assert helper.journal_pending(str(pending_journal)) is None

    # Restore ordering: automatic mode switches to firmware control (2) and
    # leaves PWM entirely under firmware control. No PWM write may occur at
    # all, so PWM can never be reduced before (or instead of) firmware control.
    order_gpu, order_journal, order_pci = fresh_fixture("card-order", "0000:16:00.0")
    order_auth = base / "auth-order"
    write_auth_record(order_auth, {order_pci: [1]})
    assert helper.write_max(str(order_gpu), 1, order_pci, str(order_journal),
                            str(order_auth))["ok"] is True
    writes = []
    real_write_int = helper.write_int

    def recording_write_int(path, value):
        writes.append((os.path.basename(str(path)), value))
        return real_write_int(path, value)

    helper.write_int = recording_write_int
    try:
        result = helper.restore_channel(str(order_gpu), 1, order_pci, str(order_journal),
                                        str(order_auth))
    finally:
        helper.write_int = real_write_int
    assert result["ok"] is True
    # The only write is the mode switch to firmware control; PWM is never
    # written, so it stays entirely under firmware control.
    assert writes == [("pwm1_enable", 2)], writes
    assert read_fan(order_gpu, 1) == (255, 2)

    # ------------------------------------------------------------------
    # Privilege probe: with no authorized helper reachable, the monitor
    # degrades honestly to monitoring instead of claiming false protection.
    # ------------------------------------------------------------------
    fail_dir = base / "write-failure"
    fail_hwmon = fail_dir / "hwmon"
    fail_gpu = make_gpu(fail_hwmon, "hwmon0", "amdgpu",
                        temps={1: {"input": 96000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    (fail_gpu / "pwm1").chmod(0o444)
    (fail_gpu / "pwm1_enable").chmod(0o444)
    fail_bins = fake_sudo(fail_dir / "bin", "exit 1\n")
    fail_env = {"AWTARCHY_THERMAL_HWMON_ROOT": fail_hwmon,
                "THERMAL_BACKEND_FIXTURE": fail_dir / "backends.json",
                "PATH": str(fail_bins) + ":" + os.environ["PATH"]}
    (fail_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    fail_state = fail_dir / "state"
    write_config(fail_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(fail_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=fail_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    snapshot = read_state(fail_state)
    assert any("fan write privilege is unavailable" in note for note in snapshot["notes"]), snapshot["notes"]
    assert any("privilege is unavailable" in warning
               for row in snapshot["gpus"] for warning in row["warnings"])
    assert snapshot["intervention"]["active"] is False
    assert snapshot["intervention"]["channels"] == []
    assert int((fail_gpu / "pwm1").read_text()) == 87
    assert int((fail_gpu / "pwm1_enable").read_text()) == 2

    # ------------------------------------------------------------------
    # Privileged path through the helper: non-writable fan files route the
    # write through sudo -n to the root-owned helper. The PATH-intercepting
    # fake sudo emulates root's ability to write the user-owned fixture
    # files, dispatches to the real helper module's internal operations
    # against a fixture recovery journal, and records the exact argv the
    # monitor passed: only the operation, directory, channel and the stable
    # PCI identity — never caller-supplied PWM or control-mode values.
    # ------------------------------------------------------------------
    priv_dir = base / "privileged"
    priv_hwmon = priv_dir / "hwmon"
    priv_pci = priv_dir / "pci" / "card0" / "0000:03:00.0"
    priv_pci.mkdir(parents=True)
    priv_gpu = make_gpu(priv_hwmon, "hwmon0", "amdgpu",
                        temps={1: {"input": 96000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                        device_target=priv_pci)
    (priv_gpu / "pwm1").chmod(0o444)
    (priv_gpu / "pwm1_enable").chmod(0o444)
    priv_helper, _ = load_helper_module(priv_dir)
    priv_journal = priv_dir / "recovery-journal"
    priv_journal.mkdir()
    # Fixture authorization record for the explicitly selected GPU/channel,
    # mirroring the root-owned record installed by the enable decision.
    priv_auth = priv_dir / "auth"
    write_auth_record(priv_auth, {"0000:03:00.0": [1]})
    sudo_log = priv_dir / "sudo.log"
    priv_bins = priv_dir / "bin"
    privileged_sudo(priv_bins, priv_dir, priv_helper, priv_journal, priv_auth, sudo_log)
    priv_env = {"AWTARCHY_THERMAL_HWMON_ROOT": priv_hwmon,
                "THERMAL_BACKEND_FIXTURE": priv_dir / "backends.json",
                "PATH": str(priv_bins) + ":" + os.environ["PATH"],
                "AWTARCHY_THERMAL_FAN_HELPER": str(priv_helper)}
    (priv_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    priv_state = priv_dir / "state"
    write_config(priv_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(priv_state, launcher_stub, env=priv_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(priv_state, priv_gpu, (1,)))
        assert latched, "privileged-path latch failed"
        # The fixture files are read-only to the user, yet the helper wrote
        # them in manual mode at the documented maximum.
        assert read_fan(priv_gpu, 1) == (255, 1)
        log_lines = sudo_log.read_text().splitlines()
        fan_lines = [line for line in log_lines if "awtarchy-probe" not in line]
        # The helper never receives caller-supplied PWM or mode values: every
        # fan event is exactly <helper> <operation> <directory> <channel> <pci>.
        assert fan_lines and all(len(line.split()) == 5 for line in fan_lines), log_lines
        assert any(line == "%s write-max %s 1 0000:03:00.0" % (priv_helper, priv_gpu)
                   for line in fan_lines), log_lines
        # The recovery intent was journaled by the helper before the fan write.
        journal_data = json.loads((priv_journal / "recovery.json").read_text())
        assert any(item["status"] == "owned" and item["pci"] == "0000:03:00.0"
                   for item in journal_data["entries"]), journal_data["entries"]
        snapshot = read_state(priv_state)
        record = [item for item in snapshot["intervention"]["channels"]
                  if item.get("status") == "latched"]
        assert len(record) == 1 and record[0]["channel"] == 1
    finally:
        stop_monitor(process)
    # Exit restored the original settings through the same authorized path,
    # restoring only from the journal (no caller-supplied values), and settled
    # the journal record only after the restoration was verified. Automatic
    # mode leaves PWM to firmware, so the pwm file keeps its intervened value.
    assert read_fan(priv_gpu, 1) == (255, 2)
    log_lines = sudo_log.read_text().splitlines()
    fan_lines = [line for line in log_lines if "awtarchy-probe" not in line]
    assert any(line == "%s restore %s 1 0000:03:00.0" % (priv_helper, priv_gpu)
               for line in fan_lines), log_lines
    assert all(len(line.split()) == 5 for line in fan_lines), log_lines
    journal_data = json.loads((priv_journal / "recovery.json").read_text())
    assert any(item["status"] == "restored" and item["pci"] == "0000:03:00.0"
               for item in journal_data["entries"]), journal_data["entries"]
    channels = intervention_channels(priv_state)
    assert len(channels) == 1 and channels[0]["status"] == "restored", channels

    # A driver reload may change both numbering and access. The journal
    # is still authoritative even if the new sysfs files are now writable.
    process = start_monitor(priv_state, launcher_stub, env=priv_env)
    try:
        assert wait_until(lambda: fan_latch_confirmed(priv_state, priv_gpu, (1,)))
        priv_gpu = priv_gpu.rename(priv_hwmon / "hwmon9")
        (priv_gpu / "pwm1").chmod(0o644)
        (priv_gpu / "pwm1_enable").chmod(0o644)
    finally:
        stop_monitor(process)
    assert read_fan(priv_gpu, 1) == (255, 2)
    journal_data = json.loads((priv_journal / "recovery.json").read_text())
    assert journal_data["entries"][0]["status"] == "restored", journal_data
    assert "%s restore %s 1 0000:03:00.0" % (priv_helper, priv_gpu) in sudo_log.read_text()

    # A helper that reports success without changing the hardware fails the
    # independent sysfs readback verification instead of claiming protection.
    readback_dir = base / "readback-failure"
    readback_hwmon = readback_dir / "hwmon"
    readback_pci = readback_dir / "pci" / "card0" / "0000:03:00.0"
    readback_pci.mkdir(parents=True)
    readback_gpu = make_gpu(readback_hwmon, "hwmon0", "amdgpu",
                            temps={1: {"input": 96000, "crit": 100000}},
                            fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                            device_target=readback_pci)
    (readback_gpu / "pwm1").chmod(0o444)
    readback_bins = fake_sudo(readback_dir / "bin",
                              "printf '{\"ok\": true}\\n'\n")
    readback_env = {"AWTARCHY_THERMAL_HWMON_ROOT": readback_hwmon,
                    "THERMAL_BACKEND_FIXTURE": readback_dir / "backends.json",
                    "PATH": str(readback_bins) + ":" + os.environ["PATH"]}
    (readback_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    readback_state = readback_dir / "state"
    write_config(readback_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(readback_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=readback_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    snapshot = read_state(readback_state)
    assert any("readback did not confirm" in note for note in snapshot["notes"]), snapshot["notes"]
    assert snapshot["intervention"]["active"] is False
    assert int((readback_gpu / "pwm1").read_text()) == 87
    assert int((readback_gpu / "pwm1_enable").read_text()) == 2
    # The failed channel is preserved as an accurate non-actionable record.
    channels = intervention_channels(readback_state)
    assert len(channels) == 1 and channels[0]["status"] == "not-intervened"

    # ------------------------------------------------------------------
    # Crash safety: a killed monitor leaves a stale latch; the next monitor
    # restores the owned channels before taking over. Recovery records from
    # a dead session are preserved and retried, never dropped.
    # ------------------------------------------------------------------
    crash_dir = base / "crash"
    crash_hwmon = crash_dir / "hwmon"
    crash_gpu = make_gpu(crash_hwmon, "hwmon0", "amdgpu",
                         temps={1: {"input": 96000, "crit": 100000}},
                         fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    crash_env = {"AWTARCHY_THERMAL_HWMON_ROOT": crash_hwmon,
                 "THERMAL_BACKEND_FIXTURE": crash_dir / "backends.json"}
    (crash_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    crash_state = crash_dir / "state"
    write_config(crash_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(crash_state, launcher_stub, env=crash_env)
    try:
        latched = wait_until(lambda: (read_state(crash_state) or {}).get(
            "intervention", {}).get("active") is True)
        assert latched, "crash-test latch failed"
        assert read_fan(crash_gpu, 1) == (255, 1)
        process.kill()
        process.wait(timeout=10)
        # The killed monitor cannot restore; the fan stays latched and the
        # pid is dead.
        assert read_fan(crash_gpu, 1) == (255, 1)
        assert read_state(crash_state)["intervention"]["active"] is True
        # Recovery happens through the explicit owned-settings restore path.
        result = thermal(crash_state, launcher_stub, "restore-owned", env=crash_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        # Automatic restore: mode 2 only, PWM left to firmware control.
        assert read_fan(crash_gpu, 1) == (255, 2)
        snapshot = read_state(crash_state)
        assert snapshot["intervention"]["active"] is False
        assert any("restored" in note for note in snapshot["intervention"]["notes"])
        # A fresh monitor also recovers a stale latch recorded in state, even
        # in the pre-schema-2 record shape without status/pci fields.
        set_fan(crash_gpu, 1, 255, 1)
        stale = {"schema": 1, "monitor_pid": dead_pid(),
                 "intervention": {"active": True, "gpu": "hwmon0", "since": 1,
                                  "channels": [{"directory": str(crash_gpu), "channel": 1,
                                                "original_pwm": 87, "original_enable": 2,
                                                "target_pwm": 255}]}}
        (crash_state / "state.json").write_text(json.dumps(stale))
        result = thermal(crash_state, launcher_stub, "monitor", "--max-cycles", "1",
                         env=crash_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(crash_gpu, 1) == (255, 2)
        notes = (read_state(crash_state) or {}).get("notes", [])
        assert any("recovery was attempted" in note for note in notes), notes
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # Recovery preservation: a failed restoration keeps its record unresolved
    # in state (active stays honestly True) and the next restore attempt
    # retries it instead of dropping it.
    # ------------------------------------------------------------------
    recover_dir = base / "recovery-preserved"
    recover_hwmon = recover_dir / "hwmon"
    recover_gpu = make_gpu(recover_hwmon, "hwmon0", "amdgpu",
                           temps={1: {"input": 96000, "crit": 100000}},
                           fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    recover_bins = fake_sudo(recover_dir / "bin", "exit 1\n")
    recover_env = {"AWTARCHY_THERMAL_HWMON_ROOT": recover_hwmon,
                   "THERMAL_BACKEND_FIXTURE": recover_dir / "backends.json",
                   "PATH": str(recover_bins) + ":" + os.environ["PATH"]}
    (recover_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    recover_state = recover_dir / "state"
    write_config(recover_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(recover_state, launcher_stub, env=recover_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(recover_state, recover_gpu, (1,)))
        assert latched, "recovery-test latch failed"
        assert read_fan(recover_gpu, 1) == (255, 1)
        # Make restoration fail: the fan files become non-writable and the
        # only remaining path (sudo) is unavailable.
        (recover_gpu / "pwm1").chmod(0o444)
        (recover_gpu / "pwm1_enable").chmod(0o444)
        (recover_dir / "backends.json").write_text(json.dumps(running_backends()))
        pending = wait_until(lambda: any("recovery record was preserved" in note
                                         for note in (read_state(recover_state) or {}).get("notes", [])),
                             timeout=20)
        assert pending, "recovery-preservation note missing"
        channels = intervention_channels(recover_state)
        assert len(channels) == 1 and channels[0]["status"] == "unresolved", channels
        # active stays honestly True: the fan may still be held at maximum.
        assert (read_state(recover_state) or {}).get("intervention", {}).get("active") is True
        assert read_fan(recover_gpu, 1) == (255, 1)
    finally:
        stop_monitor(process)
    # The record survived in state after the monitor exited; a later restore
    # attempt retries and completes it.
    channels = intervention_channels(recover_state)
    assert len(channels) == 1 and channels[0]["status"] == "unresolved", channels
    (recover_gpu / "pwm1").chmod(0o644)
    (recover_gpu / "pwm1_enable").chmod(0o644)
    result = thermal(recover_state, launcher_stub, "restore-owned", env=recover_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    # Automatic restore: mode 2 only, PWM left to firmware control.
    assert read_fan(recover_gpu, 1) == (255, 2)
    channels = intervention_channels(recover_state)
    assert len(channels) == 1 and channels[0]["status"] == "restored", channels
    assert (read_state(recover_state) or {}).get("intervention", {}).get("active") is False

    # ------------------------------------------------------------------
    # Single instance and disable-while-running behavior.
    # ------------------------------------------------------------------
    single_dir = base / "single-instance"
    make_gpu(single_dir / "hwmon", "hwmon0", "amdgpu",
             temps={1: {"input": 50000, "crit": 100000}},
             fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    single_env = {"AWTARCHY_THERMAL_HWMON_ROOT": single_dir / "hwmon",
                  "THERMAL_BACKEND_FIXTURE": single_dir / "backends.json"}
    (single_dir / "backends.json").write_text(json.dumps(running_backends()))
    single_state = single_dir / "state"
    write_config(single_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 3, "interval_seconds": 2})
    process = start_monitor(single_state, launcher_stub, env=single_env)
    try:
        assert wait_until(lambda: (single_state / "monitor.pid").exists(), timeout=15)
        result = thermal(single_state, launcher_stub, "monitor", env=single_env)
        # A second instance exits cleanly (0) under the persistent unit
        # lifecycle so Restart=on-failure never loops against the running
        # monitor; the first instance keeps its pid file and ownership.
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert (single_state / "monitor.pid").exists()
        # Disabling while running stops the monitor at the next cycle and
        # records the reason without touching fans.
        thermal(single_state, launcher_stub, "disable-config", env=single_env)
        assert process.wait(timeout=15) == 0
        notes = (read_state(single_state) or {}).get("notes", [])
        assert any("disabled" in note for note in notes), notes
        assert read_fan(single_dir / "hwmon" / "hwmon0", 1) == (87, 2)
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # No verified backend means no intervention, even when hot: a remote or
    # ambiguous workload is never attributed to a local GPU. Unknown backend
    # status is equally conservative: no new fan write without verification.
    # ------------------------------------------------------------------
    idle_dir = base / "no-backend"
    idle_gpu = make_gpu(idle_dir / "hwmon", "hwmon0", "amdgpu",
                        temps={1: {"input": 99000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    idle_env = {"AWTARCHY_THERMAL_HWMON_ROOT": idle_dir / "hwmon",
                "THERMAL_BACKEND_FIXTURE": idle_dir / "backends.json"}
    (idle_dir / "backends.json").write_text(json.dumps(running_backends()))
    idle_state = idle_dir / "state"
    write_config(idle_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(idle_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=idle_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert read_fan(idle_gpu, 1) == (87, 2)
    assert (read_state(idle_state) or {}).get("intervention", {}).get("active") is False
    # Warnings still report the hot GPU honestly.
    warnings = [warning for row in read_state(idle_state)["gpus"]
                for warning in row["warnings"]]
    assert any("warning threshold" in warning for warning in warnings), warnings
    # Unknown status (no error key, everything Unknown): no new intervention.
    unknown_dir = base / "unknown-backend"
    unknown_gpu = make_gpu(unknown_dir / "hwmon", "hwmon0", "amdgpu",
                           temps={1: {"input": 99000, "crit": 100000}},
                           fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    unknown_env = {"AWTARCHY_THERMAL_HWMON_ROOT": unknown_dir / "hwmon",
                   "THERMAL_BACKEND_FIXTURE": unknown_dir / "backends.json"}
    (unknown_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    unknown_state = unknown_dir / "state"
    write_config(unknown_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(unknown_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=unknown_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert read_fan(unknown_gpu, 1) == (87, 2)
    assert (read_state(unknown_state) or {}).get("intervention", {}).get("active") is False

    # ------------------------------------------------------------------
    # Multiple simultaneous backends are all verified and reported.
    # ------------------------------------------------------------------
    multi_dir = base / "multi-backend"
    multi_gpu = make_gpu(multi_dir / "hwmon", "hwmon0", "amdgpu",
                         temps={1: {"input": 96000, "crit": 100000}},
                         fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    multi_env = {"AWTARCHY_THERMAL_HWMON_ROOT": multi_dir / "hwmon",
                 "THERMAL_BACKEND_FIXTURE": multi_dir / "backends.json"}
    (multi_dir / "backends.json").write_text(
        json.dumps(running_backends("ollama", "llama.cpp", "strata")))
    multi_state = multi_dir / "state"
    write_config(multi_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(multi_state, launcher_stub, "monitor", "--max-cycles", "2",
                     env=multi_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    snapshot = read_state(multi_state)
    assert sorted(snapshot["backends"]["running"]) == ["llama.cpp", "ollama", "strata"]
    assert any("documented maximum" in note for note in snapshot["notes"])
    # The bounded monitor's exit path restored the owned settings: automatic
    # mode only, PWM left under firmware control.
    channels = intervention_channels(multi_state)
    assert len(channels) == 1 and channels[0]["status"] == "restored", channels
    assert read_fan(multi_gpu, 1) == (255, 2)

    # ------------------------------------------------------------------
    # Per-channel independence: two fan channels of one GPU are tracked and
    # recovered independently. An external change releases only its channel;
    # the still-owned channel is restored separately.
    # ------------------------------------------------------------------
    chan_dir = base / "per-channel"
    chan_hwmon = chan_dir / "hwmon"
    chan_gpu = make_gpu(chan_hwmon, "hwmon0", "amdgpu",
                        temps={1: {"input": 96000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000},
                              2: {"pwm": 90, "enable": 2, "max": 255, "rpm": 1100}})
    chan_env = {"AWTARCHY_THERMAL_HWMON_ROOT": chan_hwmon,
                "THERMAL_BACKEND_FIXTURE": chan_dir / "backends.json"}
    (chan_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    chan_state = chan_dir / "state"
    write_config(chan_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(chan_state, launcher_stub, env=chan_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(chan_state, chan_gpu, (1, 2)))
        assert latched, "per-channel latch failed"
        assert read_fan(chan_gpu, 1) == (255, 1) and read_fan(chan_gpu, 2) == (255, 1)
        channels = intervention_channels(chan_state)
        assert len(channels) == 2
        assert {item["channel"] for item in channels} == {1, 2}
        assert all(item["status"] == "latched" for item in channels)

        # An external tool takes over channel 2 only.
        set_fan(chan_gpu, 2, 150, 2)
        released = wait_until(lambda: any("external fan ownership detected on hwmon0 fan 2"
                                          in note
                                          for note in (read_state(chan_state) or {}).get("notes", [])))
        assert released, "per-channel external note missing"
        # Channel 2 keeps the external value; channel 1 stays owned and latched.
        assert read_fan(chan_gpu, 2) == (150, 2)
        assert read_fan(chan_gpu, 1) == (255, 1)
        snapshot = read_state(chan_state)
        statuses = {item["channel"]: item["status"]
                    for item in snapshot["intervention"]["channels"]}
        assert statuses == {1: "latched", 2: "external"}, statuses
        assert snapshot["intervention"]["active"] is True  # channel 1 still held
        assert (snapshot.get("external_ownership") or {}).get("hwmon0", {}).get("channels") == [2]

        # Backend stop restores only the still-owned channel.
        (chan_dir / "backends.json").write_text(json.dumps(running_backends()))
        stopped = wait_until(lambda: any("workloads stopped" in note
                                         for note in (read_state(chan_state) or {}).get("notes", [])))
        assert stopped, "per-channel release missing"
        # Owned channel 1 restored to firmware control (mode 2, no PWM write);
        # external channel 2 value untouched.
        assert read_fan(chan_gpu, 1) == (255, 2)   # owned channel restored
        assert read_fan(chan_gpu, 2) == (150, 2)  # external value untouched
        statuses = {item["channel"]: item["status"]
                    for item in intervention_channels(chan_state)}
        assert statuses == {1: "restored", 2: "external"}, statuses
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # RPM verification: a latched fan with a 0 RPM or missing tachometer is
    # honestly reported as unverified cooling, distinctly from a verified one.
    # ------------------------------------------------------------------
    rpm0_dir = base / "rpm-zero"
    rpm0_gpu = make_gpu(rpm0_dir / "hwmon", "hwmon0", "amdgpu",
                        temps={1: {"input": 96000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 0}})
    rpm0_env = {"AWTARCHY_THERMAL_HWMON_ROOT": rpm0_dir / "hwmon",
                "THERMAL_BACKEND_FIXTURE": rpm0_dir / "backends.json"}
    (rpm0_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    rpm0_state = rpm0_dir / "state"
    write_config(rpm0_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(rpm0_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=rpm0_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    snapshot = read_state(rpm0_state)
    warnings = [warning for row in snapshot["gpus"] for warning in row["warnings"]]
    assert any("cooling is unverified" in warning and "0 RPM" in warning
               for warning in warnings), warnings
    channels = intervention_channels(rpm0_state)
    assert len(channels) == 1 and channels[0]["cooling_verified"] is False, channels

    missing_dir = base / "rpm-missing"
    make_gpu(missing_dir / "hwmon", "hwmon0", "amdgpu",
             temps={1: {"input": 96000, "crit": 100000}},
             fans={1: {"pwm": 87, "enable": 2, "max": 255}})
    missing_env = {"AWTARCHY_THERMAL_HWMON_ROOT": missing_dir / "hwmon",
                   "THERMAL_BACKEND_FIXTURE": missing_dir / "backends.json"}
    (missing_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    missing_state = missing_dir / "state"
    write_config(missing_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(missing_state, launcher_stub, "monitor", "--max-cycles", "3",
                     env=missing_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    warnings = [warning for row in read_state(missing_state)["gpus"]
                for warning in row["warnings"]]
    assert any("cooling is unverified" in warning and "no tachometer" in warning
               for warning in warnings), warnings

    # ------------------------------------------------------------------
    # Headless observability: critical warnings and lifecycle events reach
    # the monitor's stderr (captured by the transient systemd unit into the
    # user journal), not only the state file.
    # ------------------------------------------------------------------
    journal_dir = base / "journal"
    make_gpu(journal_dir / "hwmon", "hwmon0", "amdgpu",
             temps={1: {"input": 96000, "crit": 100000}},
             fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    journal_env = {"AWTARCHY_THERMAL_HWMON_ROOT": journal_dir / "hwmon",
                   "THERMAL_BACKEND_FIXTURE": journal_dir / "backends.json"}
    (journal_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    journal_state = journal_dir / "state"
    write_config(journal_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(journal_state, launcher_stub, "monitor", "--max-cycles", "2",
                     env=journal_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "awtarchy-thermal:" in result.stderr, result.stderr
    assert "CRITICAL" in result.stderr, result.stderr
    assert "documented maximum" in result.stderr, result.stderr
    # The critical warning is also persisted for status/flyout consumers.
    notes = (read_state(journal_state) or {}).get("notes", [])
    assert any("stop the workload" in note for note in notes), notes

    # ------------------------------------------------------------------
    # Multiple verified GPUs are tracked independently per PCI identity.
    # ------------------------------------------------------------------
    multi_gpu_dir = base / "multi-gpu"
    multi_gpu_hwmon = multi_gpu_dir / "hwmon"
    pci0 = multi_gpu_dir / "pci" / "card0" / "0000:03:00.0"
    pci1 = multi_gpu_dir / "pci" / "card1" / "0000:04:00.0"
    pci0.mkdir(parents=True)
    pci1.mkdir(parents=True)
    gpu_a = make_gpu(multi_gpu_hwmon, "hwmon0", "amdgpu",
                     temps={1: {"input": 96000, "crit": 100000}},
                     fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                     device_target=pci0)
    gpu_b = make_gpu(multi_gpu_hwmon, "hwmon1", "amdgpu",
                     temps={1: {"input": 96000, "crit": 100000}},
                     fans={1: {"pwm": 90, "enable": 2, "max": 255, "rpm": 1100}},
                     device_target=pci1)
    multi_gpu_env = {"AWTARCHY_THERMAL_HWMON_ROOT": multi_gpu_hwmon,
                     "THERMAL_BACKEND_FIXTURE": multi_gpu_dir / "backends.json"}
    (multi_gpu_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    multi_gpu_state = multi_gpu_dir / "state"
    write_config(multi_gpu_state, True, ["0000:03:00.0", "0000:04:00.0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(multi_gpu_state, launcher_stub, env=multi_gpu_env)
    try:
        both = wait_until(lambda: len([item for item in intervention_channels(multi_gpu_state)
                                       if item.get("status") == "latched"]) == 2)
        assert both, "both GPUs did not latch independently"
        assert read_fan(gpu_a, 1) == (255, 1) and read_fan(gpu_b, 1) == (255, 1)
        records = {item["pci"]: item for item in intervention_channels(multi_gpu_state)
                   if item.get("status") == "latched"}
        assert set(records) == {"0000:03:00.0", "0000:04:00.0"}, records
        assert records["0000:03:00.0"]["gpu_id"] == "hwmon0"
        assert records["0000:03:00.0"]["original_pwm"] == 87
        assert records["0000:04:00.0"]["gpu_id"] == "hwmon1"
        assert records["0000:04:00.0"]["original_pwm"] == 90
        # One GPU's external change must not disturb the other's latch.
        set_fan(gpu_b, 1, 160, 2)
        released = wait_until(lambda: any("external fan ownership detected on 0000:04:00.0"
                                          in note
                                          for note in (read_state(multi_gpu_state) or {}).get("notes", [])))
        assert released, "second-GPU external note missing"
        assert read_fan(gpu_a, 1) == (255, 1)
        assert read_fan(gpu_b, 1) == (160, 2)
    finally:
        stop_monitor(process)
    # Exit restored the still-owned channel of GPU A (firmware control, no PWM
    # write); GPU B kept its external value.
    assert read_fan(gpu_a, 1) == (255, 2)
    assert read_fan(gpu_b, 1) == (160, 2)

    # ------------------------------------------------------------------
    # Round-5 regressions: released channels are never re-acquired without an
    # explicit reset, unreadable fan state never releases a pending record,
    # privileged recovery settles only through the authoritative root journal,
    # and authorization changes are serialized with journal transactions.
    # ------------------------------------------------------------------

    # A channel released to external fan-control ownership is never re-acquired
    # by a repeated write-max: the release stays authoritative until the
    # explicit reset-released operation (run by an explicit re-enable) clears
    # it. The reset removes only settled released entries and never touches a
    # pending (owned) record or restored history.
    rel_gpu, rel_journal, rel_pci = fresh_fixture("card-rel", "0000:20:00.0")
    rel_auth = base / "auth-rel"
    write_auth_record(rel_auth, {rel_pci: [1]})
    assert helper.write_max(str(rel_gpu), 1, rel_pci, str(rel_journal),
                            str(rel_auth))["ok"] is True
    # External fan control takes the channel; restore releases the record.
    set_fan(rel_gpu, 1, 200, 2)
    result = helper.restore_channel(str(rel_gpu), 1, rel_pci, str(rel_journal),
                                    str(rel_auth))
    assert result["ok"] is False and result.get("released") is True
    # A repeated write-max must not re-acquire the released channel.
    result = helper.write_max(str(rel_gpu), 1, rel_pci, str(rel_journal),
                              str(rel_auth))
    assert result["ok"] is False and "released" in result["error"], result
    assert read_fan(rel_gpu, 1) == (200, 2), "released channel was overwritten"
    entry = json.loads((rel_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "released"
    # The explicit reset clears the settled release state ...
    result = helper.reset_released(str(rel_journal))
    assert result["ok"] is True and result["removed"] == 1
    assert json.loads((rel_journal / "recovery.json").read_text())["entries"] == []
    # ... and the channel may then be re-acquired normally.
    set_fan(rel_gpu, 1, 87, 2)
    assert helper.write_max(str(rel_gpu), 1, rel_pci, str(rel_journal),
                            str(rel_auth))["ok"] is True
    assert read_fan(rel_gpu, 1) == (255, 1)
    assert helper.restore_channel(str(rel_gpu), 1, rel_pci, str(rel_journal),
                                  str(rel_auth))["ok"] is True

    # A repeated write-max verifies the channel's ACTUAL fan state under the
    # journal lock, not merely the journal's owned status: a channel that moved
    # to external control is released without being overwritten, exactly like
    # restore's ownership settlement.
    own_gpu, own_journal, own_pci = fresh_fixture("card-own", "0000:28:00.0")
    own_auth = base / "auth-own"
    write_auth_record(own_auth, {own_pci: [1]})
    assert helper.write_max(str(own_gpu), 1, own_pci, str(own_journal),
                            str(own_auth))["ok"] is True
    assert read_fan(own_gpu, 1) == (255, 1)
    # A repeated write-max while the channel is actually owned (manual mode at
    # the verified target) still proceeds and carries the true originals.
    assert helper.write_max(str(own_gpu), 1, own_pci, str(own_journal),
                            str(own_auth))["ok"] is True
    entry = json.loads((own_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned"
    assert (entry["original_pwm"], entry["original_enable"]) == (87, 2), entry
    # External fan control takes the channel while the record is still owned.
    set_fan(own_gpu, 1, 200, 2)
    result = helper.write_max(str(own_gpu), 1, own_pci, str(own_journal),
                              str(own_auth))
    assert result["ok"] is False and result.get("released") is True, result
    assert read_fan(own_gpu, 1) == (200, 2), "external change was overwritten"
    entry = json.loads((own_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "released"
    # The released channel is not re-acquired by a later write-max.
    result = helper.write_max(str(own_gpu), 1, own_pci, str(own_journal),
                              str(own_auth))
    assert result["ok"] is False and "released" in result["error"]
    assert read_fan(own_gpu, 1) == (200, 2)

    # This feature's own partial-write fingerprint still counts as actually
    # owned: a repeated write-max retries the failed PWM write and keeps the
    # true originals, and unreadable state fails closed without releasing.
    pfp_gpu, pfp_journal, pfp_pci = fresh_fixture("card-own2", "0000:29:00.0")
    pfp_auth = base / "auth-own2"
    write_auth_record(pfp_auth, {pfp_pci: [1]})
    (pfp_gpu / "pwm1").chmod(0o444)
    assert helper.write_max(str(pfp_gpu), 1, pfp_pci, str(pfp_journal),
                            str(pfp_auth))["ok"] is False
    assert read_fan(pfp_gpu, 1) == (87, 1)
    # Repeated write-max on the partial fingerprint retries (the PWM write is
    # still blocked) and preserves the owned record and the true originals.
    result = helper.write_max(str(pfp_gpu), 1, pfp_pci, str(pfp_journal),
                              str(pfp_auth))
    assert result["ok"] is False
    assert read_fan(pfp_gpu, 1) == (87, 1)
    entry = json.loads((pfp_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned"
    assert (entry["original_pwm"], entry["original_enable"]) == (87, 2), entry
    # Unreadable fan state during a repeated write-max fails closed and
    # preserves the record instead of releasing it.
    (pfp_gpu / "pwm1").chmod(0o644)
    (pfp_gpu / "pwm1").write_text("broken\n")
    result = helper.write_max(str(pfp_gpu), 1, pfp_pci, str(pfp_journal),
                              str(pfp_auth))
    assert result["ok"] is False and "unreadable" in result["error"], result
    entry = json.loads((pfp_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned"
    # Once readable and writable again, the retry completes.
    (pfp_gpu / "pwm1").write_text("87\n")
    assert helper.write_max(str(pfp_gpu), 1, pfp_pci, str(pfp_journal),
                            str(pfp_auth))["ok"] is True
    assert read_fan(pfp_gpu, 1) == (255, 1)

    # reset-released removes only settled released entries: pending (owned)
    # recovery records and restored history are never touched.
    mix_journal = base / "reset-mix-journal"
    mix_journal.mkdir()
    helper.save_journal(str(mix_journal), [
        {"pci": "0000:21:00.0", "channel": 1, "directory": str(rel_gpu),
         "original_pwm": 50, "original_enable": 2, "target_pwm": 255,
         "status": "released", "restored_at": 1},
        {"pci": "0000:22:00.0", "channel": 1, "directory": str(rel_gpu),
         "original_pwm": 50, "original_enable": 2, "target_pwm": 255,
         "status": "owned", "since": 2},
        {"pci": "0000:23:00.0", "channel": 1, "directory": str(rel_gpu),
         "original_pwm": 50, "original_enable": 2, "target_pwm": 255,
         "status": "restored", "restored_at": 3},
    ])
    result = helper.reset_released(str(mix_journal))
    assert result["ok"] is True and result["removed"] == 1
    statuses = [item["status"] for item in
                json.loads((mix_journal / "recovery.json").read_text())["entries"]]
    assert sorted(statuses) == ["owned", "restored"], statuses

    # reset-released is serialized with the journal lock and fails closed on a
    # busy or corrupt journal without changing anything.
    reset_locked = base / "reset-locked-journal"
    reset_locked.mkdir()
    handle = open(reset_locked / "journal.lock", "a+")
    test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_EX)
    try:
        result = helper.reset_released(str(reset_locked), lock_timeout=0.2)
    finally:
        test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_UN)
        handle.close()
    assert result["ok"] is False and "busy" in result["error"]
    reset_corrupt = base / "reset-corrupt-journal"
    reset_corrupt.mkdir()
    (reset_corrupt / "recovery.json").write_text("{not json")
    result = helper.reset_released(str(reset_corrupt))
    assert result["ok"] is False and "journal" in result["error"]

    # Unreadable fan state is not evidence of external ownership: a pending
    # (owned) recovery record is never released while the fan state cannot be
    # read. It fails closed and is preserved for retry, then restores normally
    # once readable again.
    unrel_gpu, unrel_journal, unrel_pci = fresh_fixture("card-unread", "0000:24:00.0")
    unrel_auth = base / "auth-unread"
    write_auth_record(unrel_auth, {unrel_pci: [1]})
    assert helper.write_max(str(unrel_gpu), 1, unrel_pci, str(unrel_journal),
                            str(unrel_auth))["ok"] is True
    (unrel_gpu / "pwm1").write_text("broken\n")
    result = helper.restore_channel(str(unrel_gpu), 1, unrel_pci, str(unrel_journal),
                                    str(unrel_auth))
    assert result["ok"] is False and "unreadable" in result["error"], result
    entry = json.loads((unrel_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned", "unreadable state must not release the record"
    (unrel_gpu / "pwm1").write_text("255\n")
    (unrel_gpu / "pwm1_enable").write_text("broken\n")
    result = helper.restore_channel(str(unrel_gpu), 1, unrel_pci, str(unrel_journal),
                                    str(unrel_auth))
    assert result["ok"] is False and "unreadable" in result["error"], result
    entry = json.loads((unrel_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "owned", "unreadable state must not release the record"
    (unrel_gpu / "pwm1_enable").write_text("1\n")
    assert helper.restore_channel(str(unrel_gpu), 1, unrel_pci, str(unrel_journal),
                                  str(unrel_auth))["ok"] is True
    entry = json.loads((unrel_journal / "recovery.json").read_text())["entries"][0]
    assert entry["status"] == "restored"

    # Authorization changes are serialized with journal transactions: a
    # revocation performed while a transaction would hold the lock is seen by
    # the next transaction when it reads the record under that same lock, so
    # the write fails closed on authorization instead of racing past it.
    race_gpu, race_journal, race_pci = fresh_fixture("card-race", "0000:25:00.0")
    race_auth = base / "auth-race"
    write_auth_record(race_auth, {race_pci: [1]})
    peer = open(race_journal / "journal.lock", "a+")
    test_fcntl.flock(peer.fileno(), test_fcntl.LOCK_EX)
    try:
        # The revocation completes under the lock, exactly like the enable and
        # disable flows do with their flock-wrapped record changes.
        (race_auth / "authorization.json").unlink()
    finally:
        test_fcntl.flock(peer.fileno(), test_fcntl.LOCK_UN)
        peer.close()
    result = helper.write_max(str(race_gpu), 1, race_pci, str(race_journal),
                              str(race_auth))
    assert result["ok"] is False and "authorization" in result["error"], result
    assert read_fan(race_gpu, 1) == (87, 2)
    assert not (race_journal / "recovery.json").exists()

    # The journal lock serializes the helper's fcntl.flock transactions with
    # the enable/disable flows' /usr/bin/flock wrappers in both directions.
    compat_dir = base / "lock-compat"
    compat_journal = compat_dir / "journal"
    compat_journal.mkdir(parents=True)
    compat_gpu, _, compat_pci = fresh_fixture("card-compat", "0000:27:00.0")
    compat_auth = compat_dir / "auth"
    write_auth_record(compat_auth, {compat_pci: [1]})
    flock_bin = shutil.which("flock")
    if flock_bin:
        # A flock(1) peer holding the lock blocks a helper transaction, which
        # fails closed as busy instead of racing the authorization change.
        peer = subprocess.Popen(
            [flock_bin, "-w", "10", "--", str(compat_journal / "journal.lock"),
             "sleep", "2"])
        time.sleep(0.3)
        result = helper.write_max(str(compat_gpu), 1, compat_pci,
                                  str(compat_journal), str(compat_auth),
                                  lock_timeout=0.3)
        assert result["ok"] is False and "busy" in result["error"], result
        assert read_fan(compat_gpu, 1) == (87, 2)
        peer.wait(timeout=15)
        # A helper fcntl.flock peer blocks a flock(1) command.
        handle = open(compat_journal / "journal.lock", "a+")
        test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_EX)
        try:
            marker = compat_dir / "flock-ran"
            proc = subprocess.run(
                [flock_bin, "-w", "0.5", "--", str(compat_journal / "journal.lock"),
                 "/usr/bin/touch", str(marker)],
                capture_output=True, text=True, timeout=15)
            assert proc.returncode != 0
            assert not marker.exists(), "flock(1) ran despite the held lock"
        finally:
            test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_UN)
            handle.close()

    # Privileged recovery settles only through the authoritative root journal.
    # A partial-write fingerprint on a privileged channel (manual mode at the
    # recorded original PWM) is restored by the helper and the journal entry is
    # settled, instead of the user side settling the record while the journal
    # stays pending.
    pf_dir = base / "priv-partial-fingerprint"
    pf_hwmon = pf_dir / "hwmon"
    pf_pci = pf_dir / "pci" / "card0" / "0000:03:00.0"
    pf_pci.mkdir(parents=True)
    pf_gpu = make_gpu(pf_hwmon, "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                      device_target=pf_pci)
    pf_helper, pf_mod = load_helper_module(pf_dir)
    pf_journal = pf_dir / "recovery-journal"
    pf_journal.mkdir()
    pf_auth = pf_dir / "auth"
    write_auth_record(pf_auth, {"0000:03:00.0": [1]})
    # A genuine owned journal entry from a real write-max, then the fan placed
    # at this feature's own partial-write fingerprint and made read-only.
    assert pf_mod.write_max(str(pf_gpu), 1, "0000:03:00.0", str(pf_journal),
                            str(pf_auth))["ok"] is True
    set_fan(pf_gpu, 1, 87, 1)
    (pf_gpu / "pwm1").chmod(0o444)
    (pf_gpu / "pwm1_enable").chmod(0o444)
    pf_bins = privileged_sudo(pf_dir / "bin", pf_dir, pf_helper, pf_journal,
                              pf_auth, pf_dir / "sudo.log")
    pf_env = {"AWTARCHY_THERMAL_HWMON_ROOT": pf_hwmon,
              "PATH": str(pf_bins) + ":" + os.environ["PATH"],
              "AWTARCHY_THERMAL_FAN_HELPER": str(pf_helper)}
    pf_state = pf_dir / "state"
    write_config(pf_state, True, ["hwmon0"])
    (pf_state / "state.json").write_text(json.dumps({
        "schema": 1, "updated": 1, "intervention": {"active": True, "since": 1,
         "channels": [{"pci": "0000:03:00.0", "gpu_id": "hwmon0",
                       "directory": str(pf_gpu), "channel": 1,
                       "original_enable": 2, "original_pwm": 87,
                       "target_pwm": 255, "status": "unresolved", "since": 1}]}}))
    # The authoritative journal keys on PCI/channel even if hwmon moved.
    pf_gpu = pf_gpu.rename(pf_hwmon / "hwmon7")
    result = thermal(pf_state, launcher_stub, "restore-owned", env=pf_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert read_fan(pf_gpu, 1) == (87, 2), "partial fingerprint was not restored"
    journal_data = json.loads((pf_journal / "recovery.json").read_text())
    assert journal_data["entries"][0]["status"] == "restored", journal_data["entries"]
    record = intervention_channels(pf_state)[0]
    assert record["status"] == "restored", record

    # Ownership decisions require persistent evidence, never a single instant
    # (the v4.8.4 manual-max stranding failure mode): a transient sysfs
    # mismatch must not release a genuinely owned channel or corrupt the
    # journal's ownership target, while a persistent mismatch is still
    # released with its observed evidence reported for diagnostics.
    oc_dir = base / "priv-ownership-confirm"
    oc_pci = oc_dir / "pci" / "card0" / "0000:03:00.0"
    oc_pci.mkdir(parents=True)
    oc_gpu = make_gpu(oc_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 40, "enable": 2, "max": 255, "rpm": 1000}},
                      device_target=oc_pci)
    oc_helper, oc_mod = load_helper_module(oc_dir)
    oc_journal = oc_dir / "recovery-journal"
    oc_journal.mkdir()
    oc_auth = oc_dir / "auth"
    write_auth_record(oc_auth, {"0000:03:00.0": [1]})
    oc_pwm_path = str(oc_gpu / "pwm1")
    oc_enable_path = str(oc_gpu / "pwm1_enable")
    oc_real_read_int = oc_mod.read_int
    oc_real_time = oc_mod.time
    import types as oc_types
    oc_sleeps = []

    def oc_install_time_shim(module, sleeps):
        # The confirmation windows are bounded by real sleeps in production;
        # the test records them instead so the suite stays fast and the
        # evidence windows are asserted exactly.
        module.time = oc_types.SimpleNamespace(
            sleep=sleeps.append, time=oc_real_time.time,
            monotonic=oc_real_time.monotonic)

    def oc_counting_reader(overrides=None):
        """Wrap the real reader; overrides maps an exact fixture path to
        {read_index: value_or_None} for the first reads of that path."""
        counts = {}
        overrides = overrides or {}

        def reader(path):
            value = oc_real_read_int(path)
            table = overrides.get(path)
            if table is not None:
                index = counts.get(path, 0)
                counts[path] = index + 1
                if index in table:
                    return table[index]
            return value

        return reader

    def oc_journal_entries():
        return json.loads((oc_journal / "recovery.json").read_text())["entries"]

    try:
        oc_install_time_shim(oc_mod, oc_sleeps)
        # (a) An owned first sample confirms immediately: no retry latency.
        set_fan(oc_gpu, 1, 255, 1)
        oc_mod.read_int = oc_counting_reader()
        oc_sleeps.clear()
        verdict, pwm, enable = oc_mod.confirm_ownership(
            oc_pwm_path, oc_enable_path, 255, 40, 2)
        assert (verdict, pwm, enable) == ("owned", 255, 1), (verdict, pwm, enable)
        assert oc_sleeps == [], "a confirmed owner paid retry latency"

        # (b) A persistent mismatch is re-confirmed over the bounded window
        # and only then reported as a mismatch for the caller to release.
        set_fan(oc_gpu, 1, 200, 2)
        oc_mod.read_int = oc_counting_reader()
        oc_sleeps.clear()
        verdict, pwm, enable = oc_mod.confirm_ownership(
            oc_pwm_path, oc_enable_path, 255, 40, 2)
        assert verdict == "mismatch" and (pwm, enable) == (200, 2), (verdict, pwm, enable)
        assert oc_sleeps == ([oc_mod.OWNERSHIP_RETRY_INTERVAL]
                             * oc_mod.OWNERSHIP_CONFIRM_RETRIES), oc_sleeps

        # (c) Unreadable state is never evidence of external ownership.
        oc_mod.read_int = oc_counting_reader({oc_pwm_path: {0: None}})
        verdict, pwm, enable = oc_mod.confirm_ownership(
            oc_pwm_path, oc_enable_path, 255, 40, 2)
        assert verdict == "unreadable", verdict

        # (d) A transient mismatch recovers on the retry.
        set_fan(oc_gpu, 1, 255, 1)
        oc_mod.read_int = oc_counting_reader({oc_pwm_path: {0: 120}})
        oc_sleeps.clear()
        verdict, pwm, enable = oc_mod.confirm_ownership(
            oc_pwm_path, oc_enable_path, 255, 40, 2)
        assert (verdict, pwm, enable) == ("owned", 255, 1), (verdict, pwm, enable)
        assert len(oc_sleeps) == 1, oc_sleeps

        # (e) The reported failure mode: write-max's post-write readback
        # transiently reports the stale pre-write duty. The unstable value
        # must not corrupt the journal's ownership target, and the later
        # restore must succeed instead of stranding the fan at maximum.
        set_fan(oc_gpu, 1, 40, 2)
        oc_mod.read_int = oc_counting_reader({oc_pwm_path: {1: 40}})
        oc_sleeps.clear()
        result = oc_mod.write_max(str(oc_gpu), 1, "0000:03:00.0",
                                  str(oc_journal), str(oc_auth))
        assert result["ok"] is True, result
        assert result["target_pwm"] == 255, result
        assert read_fan(oc_gpu, 1) == (255, 1), read_fan(oc_gpu, 1)
        entries = oc_journal_entries()
        owned = [item for item in entries if item.get("status") == "owned"]
        assert len(owned) == 1 and owned[0]["target_pwm"] == 255, entries
        oc_mod.read_int = oc_real_read_int
        result = oc_mod.restore_channel(str(oc_gpu), 1, "0000:03:00.0",
                                        str(oc_journal), str(oc_auth))
        assert result["ok"] is True, result
        assert read_fan(oc_gpu, 1) == (255, 2), read_fan(oc_gpu, 1)
        assert not any(item.get("status") == "released"
                       for item in oc_journal_entries()), oc_journal_entries()

        # (f) A genuine hardware clamp is still journaled: a stable clamped
        # readback becomes the ownership target and restores cleanly.
        set_fan(oc_gpu, 1, 40, 2)
        oc_mod.read_int = oc_counting_reader({oc_pwm_path: {1: 200, 2: 200}})
        result = oc_mod.write_max(str(oc_gpu), 1, "0000:03:00.0",
                                  str(oc_journal), str(oc_auth))
        assert result["ok"] is True and result["target_pwm"] == 200, result
        owned = [item for item in oc_journal_entries() if item.get("status") == "owned"]
        assert len(owned) == 1 and owned[0]["target_pwm"] == 200, oc_journal_entries()
        oc_mod.read_int = oc_real_read_int
        set_fan(oc_gpu, 1, 200, 1)
        result = oc_mod.restore_channel(str(oc_gpu), 1, "0000:03:00.0",
                                        str(oc_journal), str(oc_auth))
        assert result["ok"] is True, result
        assert read_fan(oc_gpu, 1) == (200, 2), read_fan(oc_gpu, 1)

        # (g) A restore-time transient mismatch no longer releases the
        # channel: the retry sees the owned fingerprint and restores.
        set_fan(oc_gpu, 1, 40, 2)
        result = oc_mod.write_max(str(oc_gpu), 1, "0000:03:00.0",
                                  str(oc_journal), str(oc_auth))
        assert result["ok"] is True, result
        assert read_fan(oc_gpu, 1) == (255, 1), read_fan(oc_gpu, 1)
        oc_mod.read_int = oc_counting_reader({oc_pwm_path: {0: 120}})
        oc_sleeps.clear()
        result = oc_mod.restore_channel(str(oc_gpu), 1, "0000:03:00.0",
                                        str(oc_journal), str(oc_auth))
        assert result["ok"] is True, result
        assert len(oc_sleeps) >= 1, "the transient mismatch was not re-confirmed"
        assert read_fan(oc_gpu, 1) == (255, 2), read_fan(oc_gpu, 1)
        assert not any(item.get("status") == "released"
                       for item in oc_journal_entries()), oc_journal_entries()

        # (h) A persistent mismatch is still released, and the result carries
        # the observed evidence so a future ownership dispute stays
        # diagnosable instead of a single lost sample.
        oc_mod.read_int = oc_real_read_int
        set_fan(oc_gpu, 1, 40, 2)
        result = oc_mod.write_max(str(oc_gpu), 1, "0000:03:00.0",
                                  str(oc_journal), str(oc_auth))
        assert result["ok"] is True, result
        set_fan(oc_gpu, 1, 200, 2)
        oc_sleeps.clear()
        result = oc_mod.restore_channel(str(oc_gpu), 1, "0000:03:00.0",
                                        str(oc_journal), str(oc_auth))
        assert result.get("released") is True, result
        assert result.get("observed_pwm") == 200, result
        assert result.get("observed_enable") == 2, result
        assert result.get("journal_target") == 255, result
        assert oc_sleeps == ([oc_mod.OWNERSHIP_RETRY_INTERVAL]
                             * oc_mod.OWNERSHIP_CONFIRM_RETRIES), oc_sleeps
        assert any(item.get("status") == "released"
                   for item in oc_journal_entries()), oc_journal_entries()

        # (i) The monitor-side reconciliation guard uses the same
        # persistent-evidence rule. The monitor program is import-safe
        # (main() is guarded), so reconfirm_live_ownership is unit-tested
        # directly against the fixture.
        oc_mon_path = oc_dir / "thermal-monitor.py"
        oc_mon_path.write_text(SOURCE)
        oc_mon_state = oc_dir / "mon-state"
        oc_mon_state.mkdir()
        saved_argv = sys.argv
        sys.argv = ["thermal", str(oc_mon_state), str(launcher_stub), "status"]
        try:
            import importlib.util as oc_importlib
            spec = oc_importlib.spec_from_file_location("awtarchy_thermal_monitor_oc",
                                                        oc_mon_path)
            oc_mon = oc_importlib.module_from_spec(spec)
            spec.loader.exec_module(oc_mon)
        finally:
            sys.argv = saved_argv
        oc_mon_real_time = oc_mon.time
        oc_mon_sleeps = []
        oc_mon.time = oc_types.SimpleNamespace(
            sleep=oc_mon_sleeps.append, time=oc_mon_real_time.time,
            monotonic=oc_mon_real_time.monotonic)
        set_fan(oc_gpu, 1, 255, 1)
        oc_mon.read_int = oc_counting_reader({oc_pwm_path: {0: 120}})
        assert oc_mon.reconfirm_live_ownership(str(oc_gpu), 1, 255) == (255, 1)
        # The caller already observed the mismatch, so the transient first
        # re-read consumes both bounded retry iterations.
        assert len(oc_mon_sleeps) == 2, oc_mon_sleeps
        set_fan(oc_gpu, 1, 200, 2)
        oc_mon.read_int = oc_counting_reader()
        oc_mon_sleeps.clear()
        assert oc_mon.reconfirm_live_ownership(str(oc_gpu), 1, 255) is None
        assert len(oc_mon_sleeps) == 2, oc_mon_sleeps
        oc_mon.read_int = oc_counting_reader({oc_pwm_path: {0: None}})
        assert oc_mon.reconfirm_live_ownership(str(oc_gpu), 1, 255) == "unreadable", \
            "unreadable state was conflated with a confirmed ownership mismatch"
        # The exact defect sequence: a readable mismatching sample followed by
        # an unreadable re-confirmation sample is unverifiable, not confirmed
        # external ownership.
        oc_mon.read_int = oc_counting_reader({oc_pwm_path: {0: 120, 1: None}})
        assert oc_mon.reconfirm_live_ownership(str(oc_gpu), 1, 255) == "unreadable", \
            "mismatch-then-unreadable was treated as confirmed external ownership"
    finally:
        oc_mod.read_int = oc_real_read_int
        oc_mod.time = oc_real_time

    # ------------------------------------------------------------------
    # restore_record must never settle a record as externally owned on
    # unreadable re-confirmation samples. The defect sequence (an initial
    # readable mismatch followed by unreadable re-reads) used to abandon
    # recovery: the record was marked external and the channel was added to
    # the external-ownership map, blocking retries and future interventions.
    # A confirmed mismatch (every re-read readable and mismatching) must
    # still settle, and a re-confirmed owned channel must still restore.
    # ------------------------------------------------------------------
    rr_dir = base / "ownership-reconfirm"
    rr_hwmon = rr_dir / "hwmon"
    rr_gpu = make_gpu(rr_hwmon, "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    rr_state = rr_dir / "state"
    rr_state.mkdir(parents=True)
    rr_path = rr_dir / "thermal-monitor.py"
    rr_path.write_text(SOURCE)
    saved_argv = sys.argv
    sys.argv = ["thermal", str(rr_state), str(launcher_stub), "status"]
    try:
        import importlib.util as rr_importlib
        rr_spec = rr_importlib.spec_from_file_location("awtarchy_thermal_monitor_rr",
                                                       rr_path)
        rr_mon = rr_importlib.module_from_spec(rr_spec)
        rr_spec.loader.exec_module(rr_mon)
    finally:
        sys.argv = saved_argv
    rr_real_read_int = rr_mon.read_int
    rr_pwm_path = str(rr_gpu / "pwm1")
    (rr_gpu / "device").symlink_to(pci_card)
    with patch.dict(os.environ, AWTARCHY_THERMAL_HWMON_ROOT=str(rr_hwmon)):
        rr_known = {gpu["directory"]: gpu for gpu in rr_mon.detect()["gpus"]}

    def rr_record():
        return {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
                "directory": str(rr_gpu), "channel": 1,
                "original_enable": 2, "original_pwm": 87,
                "target_pwm": 255, "status": "latched"}

    try:
        # (a) The defect sequence: a readable mismatching sample followed by
        # unreadable re-confirmation samples is unverifiable. The record must
        # be preserved as unresolved and the external map must stay empty;
        # recovery must not be abandoned and the channel must not be claimed
        # as externally owned.
        set_fan(rr_gpu, 1, 120, 1)
        rr_mon.read_int = oc_counting_reader({rr_pwm_path: {0: 120, 1: None, 2: None}})
        record = rr_record()
        external = {}
        note = rr_mon.restore_record(record, rr_known, external)
        assert record["status"] == "unresolved", record
        assert external == {}, external
        assert "unreadable" in note and "preserved" in note, note

        # (b) A confirmed mismatch (every re-read readable and mismatching)
        # still settles as external ownership without overwriting the channel.
        set_fan(rr_gpu, 1, 120, 1)
        rr_mon.read_int = oc_counting_reader(
            {rr_pwm_path: {0: 120, 1: 120, 2: 120}})
        record = rr_record()
        external = {}
        note = rr_mon.restore_record(record, rr_known, external)
        assert record["status"] == "external", record
        entry = external.get("0000:03:00.0")
        assert entry and 1 in (entry.get("channels") or []), external
        assert "external fan ownership" in note, note
        assert read_fan(rr_gpu, 1) == (120, 1), "external settlement overwrote the fan"

        # (c) A transient mismatch that re-confirms as owned restores the
        # channel. The recorded original is automatic (87/2): firmware control
        # resumes without writing PWM, so the last commanded value remains.
        set_fan(rr_gpu, 1, 255, 1)
        rr_mon.read_int = oc_counting_reader({rr_pwm_path: {0: 120}})
        record = rr_record()
        external = {}
        note = rr_mon.restore_record(record, rr_known, external)
        assert record["status"] == "restored", record
        assert external == {}, external
        assert read_fan(rr_gpu, 1) == (255, 2), "owned restore did not resume firmware control"
    finally:
        rr_mon.read_int = rr_real_read_int

    # Fail just the second channel's restore after both readbacks succeed.
    # The result must reflect recovery, even if a stop interrupted the hold.
    test_root = base / "selftest-recovery"
    test_gpu = make_gpu(test_root, "hwmon1", "amdgpu",
                        fans={1: {"pwm": 87, "enable": 2},
                              2: {"pwm": 91, "enable": 2}})
    real_apply = rr_mon.fan_apply

    def fail_second_restore(operation, directory, channel, *args, **kwargs):
        if operation == "restore" and channel == 2:
            return {"ok": False, "error": "injected restore failure"}
        return real_apply(operation, directory, channel, *args, **kwargs)

    with patch.dict(os.environ, AWTARCHY_THERMAL_HWMON_ROOT=str(test_root)), \
            patch.object(rr_mon, "SELFTEST_HOLD_SECONDS", 0), \
            patch.object(rr_mon, "fan_apply", fail_second_restore):
        for interrupted in (False, True):
            set_fan(test_gpu, 2, 91, 2)
            detected = rr_mon.detect()
            state = {}
            rr_mon.run_selftest(detected["gpus"], detected, state, [], {}, False,
                                {"flag": interrupted})
            result = state["selftest"]
            assert result["status"] == ("interrupted" if interrupted else "failed"), result
            assert "pending" in " ".join(result["details"]), result
            assert [r["status"] for r in state["intervention"]["channels"]] == [
                "restored", "unresolved"]
            assert read_fan(test_gpu, 1) == (255, 2)
            assert read_fan(test_gpu, 2) == (255, 1)

    # Privileged external-ownership detection settles the authoritative journal
    # (released, without overwriting) and only then mirrors the settlement on
    # the user-side record.
    ex_dir = base / "priv-external"
    ex_hwmon = ex_dir / "hwmon"
    ex_pci = ex_dir / "pci" / "card0" / "0000:03:00.0"
    ex_pci.mkdir(parents=True)
    ex_gpu = make_gpu(ex_hwmon, "hwmon0", "amdgpu",
                      temps={1: {"input": 96000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                      device_target=ex_pci)
    (ex_gpu / "pwm1").chmod(0o444)
    (ex_gpu / "pwm1_enable").chmod(0o444)
    ex_helper, _ = load_helper_module(ex_dir)
    ex_journal = ex_dir / "recovery-journal"
    ex_journal.mkdir()
    ex_auth = ex_dir / "auth"
    write_auth_record(ex_auth, {"0000:03:00.0": [1]})
    ex_bins = privileged_sudo(ex_dir / "bin", ex_dir, ex_helper, ex_journal,
                              ex_auth, ex_dir / "sudo.log")
    ex_env = {"AWTARCHY_THERMAL_HWMON_ROOT": ex_hwmon,
              "THERMAL_BACKEND_FIXTURE": ex_dir / "backends.json",
              "PATH": str(ex_bins) + ":" + os.environ["PATH"],
              "AWTARCHY_THERMAL_FAN_HELPER": str(ex_helper)}
    (ex_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    ex_state = ex_dir / "state"
    write_config(ex_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    process = start_monitor(ex_state, launcher_stub, env=ex_env)
    try:
        latched = wait_until(lambda: fan_latch_confirmed(ex_state, ex_gpu, (1,)))
        assert latched, "privileged-path latch failed"
        assert read_fan(ex_gpu, 1) == (255, 1)
        # External fan control takes the channel while the monitor runs.
        (ex_gpu / "pwm1").chmod(0o644)
        (ex_gpu / "pwm1_enable").chmod(0o644)
        set_fan(ex_gpu, 1, 200, 2)
        (ex_gpu / "pwm1").chmod(0o444)
        (ex_gpu / "pwm1_enable").chmod(0o444)

        def ex_journal_released():
            path = ex_journal / "recovery.json"
            if not path.exists():
                return False
            try:
                entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
            except (OSError, ValueError):
                return False
            return any(item.get("status") == "released" for item in entries)

        settled = wait_until(ex_journal_released)
        assert settled, "the journal entry was not settled through the authoritative journal"
        mirrored = wait_until(lambda: any(
            item.get("status") == "external" for item in intervention_channels(ex_state)))
        assert mirrored, "the user-side record did not mirror the journal settlement"
        assert read_fan(ex_gpu, 1) == (200, 2), "external change was overwritten"
        snapshot = read_state(ex_state)
        assert (snapshot.get("external_ownership") or {}).get("0000:03:00.0", {}).get("channels") == [1], snapshot
    finally:
        stop_monitor(process)

    # A failed privileged intervention (write-max journaled the record, then
    # the write failed and the fan stayed at its original settings) reconciles
    # the journal through the authoritative helper instead of settling the
    # user-side record while the journal stays owned.
    ni_dir = base / "priv-not-intervened"
    ni_hwmon = ni_dir / "hwmon"
    ni_pci = ni_dir / "pci" / "card0" / "0000:03:00.0"
    ni_pci.mkdir(parents=True)
    ni_gpu = make_gpu(ni_hwmon, "hwmon0", "amdgpu",
                      temps={1: {"input": 96000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                      device_target=ni_pci)
    ni_helper, ni_mod = load_helper_module(ni_dir)
    ni_journal = ni_dir / "recovery-journal"
    ni_journal.mkdir()
    ni_auth = ni_dir / "auth"
    write_auth_record(ni_auth, {"0000:03:00.0": [1]})
    # A genuine owned journal entry, then the fan returned to its original
    # settings (the intervention never stuck) and made read-only.
    assert ni_mod.write_max(str(ni_gpu), 1, "0000:03:00.0", str(ni_journal),
                            str(ni_auth))["ok"] is True
    set_fan(ni_gpu, 1, 87, 2)
    (ni_gpu / "pwm1").chmod(0o444)
    (ni_gpu / "pwm1_enable").chmod(0o444)
    ni_bins = ni_dir / "bin"
    ni_bins.mkdir(parents=True, exist_ok=True)
    ni_sudo = ni_bins / "sudo"
    ni_dispatcher = ni_dir / "helper-dispatcher.py"
    ni_dispatcher.write_text(DISPATCHER_SOURCE)
    ni_dispatcher.chmod(0o755)
    ni_sudo_log = ni_dir / "sudo.log"
    ni_sudo.write_text(
        "#!/usr/bin/env bash\n"
        "while [[ $# -gt 0 && \"$1\" == -* ]]; do shift; done\n"
        "printf '%%s\\n' \"$*\" >> \"%s\"\n"
        "op=\"$2\"; dir=\"$3\"; ch=\"$4\"; pci=\"$5\"\n"
        "if [[ $# -eq 3 && $op == write-max && $dir == awtarchy-probe ]]; then\n"
        "  echo '{\"ok\": false, \"error\": \"invalid fan helper arguments\"}'\n"
        "  exit 1\n"
        "fi\n"
        "if [[ $op == write-max ]]; then\n"
        "  # Simulate a privileged fan write that failed without changing the fan.\n"
        "  echo '{\"ok\": false, \"error\": \"simulated privileged fan write failure\"}'\n"
        "  exit 1\n"
        "fi\n"
        "if [[ $op == restore ]]; then\n"
        "  chmod u+w \"$dir/pwm$ch\" \"$dir/pwm${ch}_enable\" 2>/dev/null || true\n"
        "  python3 \"%s\" \"%s\" \"%s\" \"%s\" \"$op\" \"$dir\" \"$ch\" \"$pci\"\n"
        "  rc=$?\n"
        "  chmod u-w \"$dir/pwm$ch\" \"$dir/pwm${ch}_enable\" 2>/dev/null || true\n"
        "  exit $rc\n"
        "fi\n"
        "exit 1\n" % (ni_sudo_log, ni_dispatcher, ni_helper, ni_journal, ni_auth))
    ni_sudo.chmod(0o755)
    ni_env = {"AWTARCHY_THERMAL_HWMON_ROOT": ni_hwmon,
              "THERMAL_BACKEND_FIXTURE": ni_dir / "backends.json",
              "PATH": str(ni_bins) + ":" + os.environ["PATH"],
              "AWTARCHY_THERMAL_FAN_HELPER": str(ni_helper)}
    (ni_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    ni_state = ni_dir / "state"
    write_config(ni_state, True, ["hwmon0"],
                 {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "debounce_samples": 2, "interval_seconds": 2})
    result = thermal(ni_state, launcher_stub, "monitor", "--max-cycles", "4",
                     env=ni_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    journal_data = json.loads((ni_journal / "recovery.json").read_text())
    assert journal_data["entries"] and all(
        item["status"] == "released" for item in journal_data["entries"]), journal_data["entries"]
    records = intervention_channels(ni_state)
    assert records and all(item["status"] == "not-intervened" for item in records), records
    snapshot = read_state(ni_state)
    assert any("left at its original settings" in note for note in snapshot["notes"]), snapshot["notes"]
    assert read_fan(ni_gpu, 1) == (87, 2)

    # A user-side actionable record whose journal entry was already settled by
    # an earlier attempt mirrors the settled outcome instead of staying
    # actionable forever: an externally controlled channel settles as external.
    st_dir = base / "priv-settled-mirror"
    st_hwmon = st_dir / "hwmon"
    st_pci = st_dir / "pci" / "card0" / "0000:03:00.0"
    st_pci.mkdir(parents=True)
    st_gpu = make_gpu(st_hwmon, "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 200, "enable": 1, "max": 255, "rpm": 1000}},
                      device_target=st_pci)
    (st_gpu / "pwm1").chmod(0o444)
    (st_gpu / "pwm1_enable").chmod(0o444)
    st_helper, _ = load_helper_module(st_dir)
    st_journal = st_dir / "recovery-journal"
    st_journal.mkdir()
    st_auth = st_dir / "auth"
    write_auth_record(st_auth, {"0000:03:00.0": [1]})
    helper.save_journal(str(st_journal), [
        {"pci": "0000:03:00.0", "channel": 1, "directory": str(st_gpu),
         "original_pwm": 87, "original_enable": 2, "target_pwm": 255,
         "status": "released", "restored_at": 1},
    ])
    st_bins = privileged_sudo(st_dir / "bin", st_dir, st_helper, st_journal,
                              st_auth, st_dir / "sudo.log")
    st_env = {"AWTARCHY_THERMAL_HWMON_ROOT": st_hwmon,
              "PATH": str(st_bins) + ":" + os.environ["PATH"],
              "AWTARCHY_THERMAL_FAN_HELPER": str(st_helper)}
    st_state = st_dir / "state"
    write_config(st_state, True, ["hwmon0"])
    (st_state / "state.json").write_text(json.dumps({
        "schema": 1, "updated": 1, "intervention": {"active": True, "since": 1,
         "channels": [{"pci": "0000:03:00.0", "gpu_id": "hwmon0",
                       "directory": str(st_gpu), "channel": 1,
                       "original_enable": 2, "original_pwm": 87,
                       "target_pwm": 255, "status": "unresolved", "since": 1}]}}))
    result = thermal(st_state, launcher_stub, "restore-owned", env=st_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    record = intervention_channels(st_state)[0]
    assert record["status"] == "external", record
    journal_data = json.loads((st_journal / "recovery.json").read_text())
    assert journal_data["entries"][0]["status"] == "released", journal_data["entries"]
    assert read_fan(st_gpu, 1) == (200, 1), "external control was overwritten"

    # Contract checks for the privileged bash flows that cannot run offline
    # (they require real sudo and an interactive confirmation): the sudoers
    # rule authorizes exactly the fixed fan operations and deliberately does
    # NOT make reset-released a persistent passwordless capability (it runs
    # only inside the enable transaction's authenticated sudo approval), an
    # explicit enable resets the release state after staging, and the
    # authorization install/revocation hold the journal lock so they can never
    # race a privileged fan transaction.
    cli_text = CLI.read_text(encoding="utf-8")
    assert ('rule="${user} ALL=(root) NOPASSWD: ${helper_command} write-max *, '
            '${helper_command} restore *, ${helper_command} pending"' in cli_text)
    assert "${helper_command} pending, ${helper_command} reset-released" not in cli_text
    assert 'sudo -n -- "$helper_command" reset-released' in cli_text
    assert ('sudo /usr/bin/flock -w 5 -- "$auth_lock" /usr/bin/install -m 0600 '
            '-o root -g root "$auth_tmp" "$auth_file"' in cli_text)
    assert 'sudo -- "$helper_command" revoke-authorization' in cli_text
    assert "pending, ${helper_command} revoke-authorization" not in cli_text

    # Authorization cannot disappear while a recoverable channel is owned.
    # A corrupt or unknown journal is also a blocker, rather than being
    # interpreted as an empty/settled journal.
    revoke_gpu, revoke_journal, revoke_pci = fresh_fixture("card-atomic-revoke", "0000:26:00.0")
    write_auth_record(revoke_journal, {revoke_pci: [1]})
    auth_record = revoke_journal / "authorization.json"
    assert helper.write_max(str(revoke_gpu), 1, revoke_pci, str(revoke_journal),
                            str(revoke_journal))["ok"]
    assert not helper.revoke_authorization(str(revoke_journal))["ok"]
    assert auth_record.exists()
    assert helper.restore_channel(str(revoke_gpu), 1, revoke_pci, str(revoke_journal),
                                  str(revoke_journal))["ok"]
    journal_file = revoke_journal / "recovery.json"
    valid = journal_file.read_bytes()
    for bad in ({"schema": 1, "entries": [None]},
                {"schema": 1, "entries": [{"status": "unknown"}]},
                {"schema": 1, "entries": [{"status": "restored"}]}):
        journal_file.write_text(json.dumps(bad))
        assert not helper.revoke_authorization(str(revoke_journal))["ok"]
        assert auth_record.exists()
    journal_file.write_bytes(valid)
    handle = open(revoke_journal / "journal.lock", "a+")
    test_fcntl.flock(handle.fileno(), test_fcntl.LOCK_EX)
    try:
        assert not helper.revoke_authorization(str(revoke_journal), lock_timeout=0.2)["ok"]
        assert auth_record.exists()
    finally:
        handle.close()
    assert helper.revoke_authorization(str(revoke_journal))["ok"]
    assert not auth_record.exists()
    assert not helper.write_max(str(revoke_gpu), 1, revoke_pci,
                                str(revoke_journal), str(revoke_journal))["ok"]

    # ------------------------------------------------------------------
    # CLI-level fail-closed behavior: with multiple fan-control GPUs and no
    # explicit --gpu selection, enable refuses instead of guessing backend
    # attribution; a privilege-requiring enable never attempts sudo without
    # an interactive terminal; policy argument validation never reaches the
    # fan path.
    # ------------------------------------------------------------------
    ambiguity_dir = base / "cli-ambiguity"
    ambiguity_hwmon = ambiguity_dir / "hwmon"
    for entry in ("hwmon0", "hwmon1"):
        make_gpu(ambiguity_hwmon, entry, "amdgpu",
                 temps={1: {"input": 50000, "crit": 100000}},
                 fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    cli_home = ambiguity_dir / "home"
    cli_home.mkdir(parents=True)
    cli_state = ambiguity_dir / "state"
    cli_env = os.environ.copy()
    cli_env.pop("AWTARCHY_THERMAL_HWMON_ROOT", None)
    cli_env.update({"HOME": str(cli_home), "XDG_STATE_HOME": str(cli_state),
                    "AWTARCHY_THERMAL_HWMON_ROOT": str(ambiguity_hwmon)})
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "enable"],
                            env=cli_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0, (result.stdout, result.stderr)
    assert "cannot be attributed" in result.stdout + result.stderr, result.stdout + result.stderr
    # No configuration or fan state was created by the refused enable.
    assert not (cli_state / "awtarchy/ai-thermal/thermal-protection.json").exists()
    for entry in ("hwmon0", "hwmon1"):
        assert read_fan(ambiguity_hwmon / entry, 1) == (87, 2)
    # A single GPU needing the privileged helper cannot be enabled without an
    # interactive terminal: it fails closed before any sudo or config write.
    sudo_dir = base / "cli-needs-sudo"
    sudo_hwmon = sudo_dir / "hwmon"
    sudo_gpu = make_gpu(sudo_hwmon, "hwmon0", "amdgpu",
                        temps={1: {"input": 50000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    (sudo_gpu / "pwm1").chmod(0o444)
    (sudo_gpu / "pwm1_enable").chmod(0o444)
    sudo_home = sudo_dir / "home"
    sudo_home.mkdir(parents=True)
    sudo_state = sudo_dir / "state"
    sudo_env = os.environ.copy()
    sudo_env.pop("AWTARCHY_THERMAL_HWMON_ROOT", None)
    sudo_env.update({"HOME": str(sudo_home), "XDG_STATE_HOME": str(sudo_state),
                     "AWTARCHY_THERMAL_HWMON_ROOT": str(sudo_hwmon)})
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "enable", "--gpu", "hwmon0"],
                            env=sudo_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0, (result.stdout, result.stderr)
    combined = result.stdout + result.stderr
    assert "cannot authorize the helper install" in combined, combined
    assert not (sudo_state / "awtarchy/ai-thermal/thermal-protection.json").exists()
    assert read_fan(sudo_gpu, 1) == (87, 2)
    # Policy argument-count validation fails closed through the CLI as well.
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "policy", "set", "warn_offset"],
                            env=cli_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0 and "Usage" in result.stdout + result.stderr
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "policy", "set", "warn_offset", "31"],
                            env=cli_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0, (result.stdout, result.stderr)
    assert not (cli_state / "awtarchy/ai-thermal/thermal-protection.json").exists()

    # ------------------------------------------------------------------
    # v4.8.3 (issue #117): general-purpose GPU thermal management.
    # Workload modes with passive migration, general-protection release
    # hysteresis, the manual maximum fan toggle, the bounded fan self-test,
    # session-request lifecycle, and honest status/live/bar output.
    # ------------------------------------------------------------------
    def write_v483_config(state_dir, enabled, gpus, policy, mode):
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "thermal-protection.json").write_text(json.dumps(
            {"schema": 1, "enabled": enabled, "gpus": list(gpus),
             "policy": policy, "workload_mode": mode}))

    def current_boot():
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()

    def v483_gpu(parent, temps=None):
        hwmon = parent / "hwmon"
        gpu = make_gpu(hwmon, "hwmon0", "amdgpu",
                       temps=temps or {1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
        return hwmon, gpu

    # Configurations saved before workload modes and release hysteresis
    # existed migrate passively to the conservative AI-only defaults without
    # touching the stored policy.
    mig_dir = base / "v483-migration"
    mig_hwmon, mig_gpu = v483_gpu(mig_dir)
    mig_state = mig_dir / "state"
    write_config(mig_state, True, ["hwmon0"],
                 {"warn_offset": 20, "intervene_offset": 10, "critical_margin": 5,
                  "debounce_samples": 3, "interval_seconds": 2})
    mig_env = {"AWTARCHY_THERMAL_HWMON_ROOT": mig_hwmon}
    result = thermal(mig_state, launcher_stub, "workload-mode", "show", env=mig_env)
    assert result.returncode == 0 and result.stdout.strip() == "ai-only", \
        (result.stdout, result.stderr)
    result = thermal(mig_state, launcher_stub, "policy", "show", env=mig_env)
    assert "release_margin: 8 (allowed 2-15)" in result.stdout, result.stdout
    assert "cooldown_seconds: 60 (allowed 0-600)" in result.stdout, result.stdout
    # An invalid stored mode fails closed instead of silently migrating.
    data = json.loads((mig_state / "thermal-protection.json").read_text())
    data["workload_mode"] = "everything"
    (mig_state / "thermal-protection.json").write_text(json.dumps(data))
    result = thermal(mig_state, launcher_stub, "status", env=mig_env)
    assert "Configuration: workload mode must be one of" in result.stdout, result.stdout
    data["workload_mode"] = "ai-only"
    (mig_state / "thermal-protection.json").write_text(json.dumps(data))
    # The new keys enforce validated bounds.
    for key, value in (("cooldown_seconds", "601"), ("cooldown_seconds", "-1"),
                       ("release_margin", "1"), ("release_margin", "16")):
        result = thermal(mig_state, launcher_stub, "policy", "set", key, value, env=mig_env)
        assert result.returncode != 0, (key, value, result.stdout, result.stderr)
    result = thermal(mig_state, launcher_stub, "policy", "set", "cooldown_seconds", "0",
                     env=mig_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    # A policy edit never changes the workload mode silently.
    result = thermal(mig_state, launcher_stub, "workload-mode", "set", "any", env=mig_env)
    assert result.returncode == 0 and "any workload" in result.stdout, result.stdout
    result = thermal(mig_state, launcher_stub, "policy", "set", "warn_offset", "25",
                     env=mig_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = thermal(mig_state, launcher_stub, "workload-mode", "show", env=mig_env)
    assert result.stdout.strip() == "any", result.stdout
    result = thermal(mig_state, launcher_stub, "workload-mode", "set", "bogus", env=mig_env)
    assert result.returncode != 0, (result.stdout, result.stderr)

    # General (any-workload) protection versus the preserved AI-only mode on
    # the same fixture: with every backend state unknown and no workload
    # evidence, actual temperatures alone decide in general mode, while
    # AI-only mode never latches without a verified backend or workload
    # process.
    any_dir = base / "v483-any"
    any_hwmon, any_gpu = v483_gpu(any_dir)
    any_state = any_dir / "state"
    any_policy = {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                  "release_margin": 8, "cooldown_seconds": 4,
                  "debounce_samples": 2, "interval_seconds": 2}
    write_v483_config(any_state, True, ["hwmon0"], any_policy, "any")
    (any_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    any_env = {"AWTARCHY_THERMAL_HWMON_ROOT": any_hwmon,
               "THERMAL_BACKEND_FIXTURE": any_dir / "backends.json"}
    ai_dir = base / "v483-ai-only"
    ai_hwmon, ai_gpu = v483_gpu(ai_dir)
    ai_state = ai_dir / "state"
    write_v483_config(ai_state, True, ["hwmon0"], dict(any_policy, cooldown_seconds=0),
                      "ai-only")
    (ai_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    ai_env = {"AWTARCHY_THERMAL_HWMON_ROOT": ai_hwmon,
              "THERMAL_BACKEND_FIXTURE": ai_dir / "backends.json"}
    set_temp(ai_gpu, 1, 96000)
    process = start_monitor(ai_state, launcher_stub, env=ai_env,
                            extra=("--max-cycles", "4"))
    try:
        # Let the bounded monitor run its cycles naturally; the snapshot must
        # show that AI-only mode never latched without a backend.
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    snapshot = read_state(ai_state)
    assert snapshot["intervention"].get("active") is not True, snapshot["intervention"]
    assert read_fan(ai_gpu, 1) == (87, 2), "AI-only mode latched without a backend"

    set_temp(any_gpu, 1, 96000)
    process = start_monitor(any_state, launcher_stub, env=any_env)
    try:
        latched = wait_until(lambda: read_fan(any_gpu, 1) == (255, 1), timeout=20)
        assert latched, "general protection did not latch on temperature alone"
        snapshot = read_state(any_state)
        records = [item for item in snapshot["intervention"]["channels"]
                   if item.get("status") == "latched"]
        assert records and records[0].get("source") == "auto", records
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["auto"], entry
        # Hysteresis: dropping below the release threshold must not release
        # immediately; the latch holds through the cooldown.
        set_temp(any_gpu, 1, 80000)
        time.sleep(2.5)
        assert read_fan(any_gpu, 1) == (255, 1), "released before the cooldown elapsed"
        # Oscillation around the release threshold resets the timer, so the
        # fans never flap between automatic and maximum.
        for _ in range(3):
            set_temp(any_gpu, 1, 90000)
            time.sleep(2.2)
            set_temp(any_gpu, 1, 80000)
            time.sleep(2.2)
        assert read_fan(any_gpu, 1) == (255, 1), "fans flapped around the release threshold"
        released = wait_until(
            lambda: any("fan intervention released" in note
                        for note in (read_state(any_state) or {}).get("notes", [])),
            timeout=25)
        assert released, "the cooldown release never happened"
        # Restoring automatic control (2) hands PWM back to firmware without
        # writing a PWM value, so the channel keeps its last commanded value.
        assert read_fan(any_gpu, 1) == (255, 2), "release did not return the channel to firmware control"
        snapshot = read_state(any_state)
        assert any("all sensors stayed at least 8°C below" in note
                   for note in snapshot["notes"]), snapshot["notes"]
    finally:
        stop_monitor(process)

    # Manual maximum fan toggle: immediate documented-max request independent
    # of temperature and workload, verified through the monitor's persisted
    # state, with a safe restore on disable.
    man_dir = base / "v483-manual"
    man_hwmon, man_gpu = v483_gpu(man_dir)
    man_state = man_dir / "state"
    write_v483_config(man_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    man_backends = man_dir / "backends.json"
    man_backends.write_text(json.dumps(running_backends()))
    man_env = {"AWTARCHY_THERMAL_HWMON_ROOT": man_hwmon,
               "THERMAL_BACKEND_FIXTURE": man_backends}
    result = thermal(man_state, launcher_stub, "manual-max", "status", env=man_env)
    assert result.returncode == 0 and "Manual maximum fan: Off" in result.stdout, \
        (result.stdout, result.stderr)
    process = start_monitor(man_state, launcher_stub, env=man_env)
    try:
        assert wait_until(lambda: (man_state / "monitor.pid").exists(), timeout=10)
        result = thermal(man_state, launcher_stub, "manual-max", "on", env=man_env)
        assert result.returncode == 0 and "Manual maximum fan: On" in result.stdout, \
            (result.stdout, result.stderr)
        assert read_fan(man_gpu, 1) == (255, 1), "manual max did not raise the fan"
        snapshot = read_state(man_state)
        assert snapshot["manual"]["requested"] is True and snapshot["manual"]["active"] is True
        records = [item for item in snapshot["intervention"]["channels"]
                   if item.get("status") == "latched"]
        assert records and records[0].get("source") == "manual", records
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["manual"], entry
        # Off: safe restore of the previous settings.
        result = thermal(man_state, launcher_stub, "manual-max", "off", env=man_env)
        assert result.returncode == 0 and "Manual maximum fan: Off" in result.stdout
        assert read_fan(man_gpu, 1) == (255, 2), "manual off did not restore the fan"
        snapshot = read_state(man_state)
        assert snapshot["manual"]["active"] is False
        # Coexistence: an automatic latch plus a manual request tracks both
        # sources; turning the manual request off keeps the automatic hold,
        # and the AI-only release still restores when the backend stops.
        man_backends.write_text(json.dumps(running_backends("ollama")))
        set_temp(man_gpu, 1, 96000)
        assert wait_until(lambda: read_fan(man_gpu, 1) == (255, 1), timeout=20), \
            "automatic latch failed with backend running"
        result = thermal(man_state, launcher_stub, "manual-max", "on", env=man_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        snapshot = read_state(man_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["auto", "manual"], entry
        result = thermal(man_state, launcher_stub, "manual-max", "off", env=man_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(man_gpu, 1) == (255, 1), "manual off released the automatic hold"
        snapshot = read_state(man_state)
        assert any("manual maximum fan request was turned off" in note
                   for note in snapshot["notes"]), snapshot["notes"]
        man_backends.write_text(json.dumps(running_backends()))
        assert wait_until(lambda: read_fan(man_gpu, 1) == (255, 2), timeout=20), \
            "AI-only release failed after the manual history"
    finally:
        stop_monitor(process)
    # A manual request from an earlier boot is discarded, never re-applied.
    (man_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": "00000000-0000-0000-0000-000000000000", "updated": 0}))
    process = start_monitor(man_state, launcher_stub, env=man_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    snapshot = read_state(man_state)
    assert any("discarded because the system restarted" in note
               for note in snapshot["notes"]), snapshot["notes"]
    assert read_fan(man_gpu, 1) == (255, 2), "a stale manual request was re-applied"
    assert json.loads((man_state / "manual-max.json").read_text())["requested"] is False

    # The manual request is independent of temperature: it works even when no
    # sensor reports a hardware limit.
    nlim_dir = base / "v483-manual-no-limit"
    nlim_hwmon, nlim_gpu = v483_gpu(nlim_dir, temps={1: {"input": 50000}})
    nlim_state = nlim_dir / "state"
    write_v483_config(nlim_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (nlim_dir / "backends.json").write_text(json.dumps(running_backends()))
    nlim_env = {"AWTARCHY_THERMAL_HWMON_ROOT": nlim_hwmon,
                "THERMAL_BACKEND_FIXTURE": nlim_dir / "backends.json"}
    process = start_monitor(nlim_state, launcher_stub, env=nlim_env)
    try:
        assert wait_until(lambda: (nlim_state / "monitor.pid").exists(), timeout=10)
        result = thermal(nlim_state, launcher_stub, "manual-max", "on", env=nlim_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(nlim_gpu, 1) == (255, 1), "manual max failed without sensor limits"
        result = thermal(nlim_state, launcher_stub, "manual-max", "off", env=nlim_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(nlim_gpu, 1) == (255, 2), "manual off failed without sensor limits"
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # v4.8.4: the manual maximum fan toggle and automatic thermal
    # protection are independent owners. A manual-only intervention must
    # never inherit automatic ownership from a running AI workload, an
    # unknown backend status or a temperature reading: turning the manual
    # request off has to restore the original fan settings even at low
    # temperatures. (Reported failure: the fan stayed at ~3000 RPM with
    # pwm1_enable=1 after manual off while a local inference backend was
    # running at 30-38°C.)
    # ------------------------------------------------------------------
    inde_policy = {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                   "debounce_samples": 2, "interval_seconds": 2}

    # (1) AI-only mode with a verified running backend at 35°C: the manual
    # request is the only owner, must stay labeled manual-only across
    # cycles, and manual off must restore the original fan settings.
    inde_dir = base / "v484-manual-backend"
    inde_hwmon, inde_gpu = v483_gpu(inde_dir, temps={1: {"input": 35000, "crit": 100000}})
    inde_state = inde_dir / "state"
    write_v483_config(inde_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    inde_backends = inde_dir / "backends.json"
    inde_backends.write_text(json.dumps(running_backends("ollama")))
    inde_env = {"AWTARCHY_THERMAL_HWMON_ROOT": inde_hwmon,
                "THERMAL_BACKEND_FIXTURE": inde_backends}
    process = start_monitor(inde_state, launcher_stub, env=inde_env)
    try:
        assert wait_until(lambda: (inde_state / "monitor.pid").exists(), timeout=10)
        result = thermal(inde_state, launcher_stub, "manual-max", "on", env=inde_env)
        assert result.returncode == 0 and "Manual maximum fan: On" in result.stdout, \
            (result.stdout, result.stderr)
        assert read_fan(inde_gpu, 1) == (255, 1), "manual max did not raise the fan"
        # Let several monitor cycles pass: a running backend must not
        # silently upgrade the manual-only latch to automatic ownership.
        time.sleep(4.5)
        snapshot = read_state(inde_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["manual"], \
            "a running backend upgraded the manual-only latch: %s" % entry["sources"]
        records = [item for item in snapshot["intervention"]["channels"]
                   if item.get("status") == "latched"]
        assert records and records[0].get("source") == "manual", records
        # The reported failure: manual off with the backend still running at
        # 35°C must restore the original fan settings. Restoring automatic
        # control (2) hands PWM back to firmware without writing a PWM value,
        # so the channel keeps its last commanded PWM (as everywhere else in
        # this suite); the enable mode is the restored ownership state.
        result = thermal(inde_state, launcher_stub, "manual-max", "off", env=inde_env)
        assert result.returncode == 0 and "Manual maximum fan: Off" in result.stdout, \
            (result.stdout, result.stderr)
        restored = wait_until(lambda: read_fan(inde_gpu, 1) == (255, 2), timeout=15)
        assert restored, ("manual off left the fan held at maximum while a backend "
                          "was running at low temperature: %s" % (read_fan(inde_gpu, 1),))
        snapshot = read_state(inde_state)
        assert snapshot["manual"]["active"] is False
        assert snapshot["intervention"].get("active") is not True, snapshot["intervention"]
        assert any("fan intervention released for hwmon0" in note
                   for note in snapshot["notes"]), snapshot["notes"]
        # (2) Disabling protection reliably restores the owned settings even
        # while the backend runs and a manual request is active.
        result = thermal(inde_state, launcher_stub, "manual-max", "on", env=inde_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert wait_until(lambda: read_fan(inde_gpu, 1) == (255, 1), timeout=15), \
            "the second manual request did not raise the fan"
        result = thermal(inde_state, launcher_stub, "disable-config", env=inde_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        stopped = wait_until(lambda: process.poll() is not None, timeout=15)
        assert stopped, "the monitor did not exit after protection was disabled"
        assert read_fan(inde_gpu, 1) == (255, 2), \
            "disabling protection did not restore the manual fan hold"
    finally:
        stop_monitor(process)

    # (3) AI-only mode with unknown backend status at low temperature: the
    # conservative unknown-status hold applies to a genuine automatic
    # intervention only; it must never hold a manual-only request after
    # manual off.
    unk_dir = base / "v484-manual-unknown"
    unk_hwmon, unk_gpu = v483_gpu(unk_dir, temps={1: {"input": 35000, "crit": 100000}})
    unk_state = unk_dir / "state"
    write_v483_config(unk_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    (unk_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    unk_env = {"AWTARCHY_THERMAL_HWMON_ROOT": unk_hwmon,
               "THERMAL_BACKEND_FIXTURE": unk_dir / "backends.json"}
    process = start_monitor(unk_state, launcher_stub, env=unk_env)
    try:
        assert wait_until(lambda: (unk_state / "monitor.pid").exists(), timeout=10)
        result = thermal(unk_state, launcher_stub, "manual-max", "on", env=unk_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(unk_gpu, 1) == (255, 1), "manual max did not raise the fan"
        result = thermal(unk_state, launcher_stub, "manual-max", "off", env=unk_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        restored = wait_until(lambda: read_fan(unk_gpu, 1) == (255, 2), timeout=15)
        assert restored, ("unknown backend status held a manual-only request "
                          "after manual off: %s" % (read_fan(unk_gpu, 1),))
    finally:
        stop_monitor(process)

    # (4) Any-workload mode at low temperature with a long cooldown: a
    # manual-only request must release immediately on manual off. The
    # temperature-hysteresis cooldown belongs to a genuine automatic
    # intervention and must not fabricate one for a manual-only latch.
    anym_dir = base / "v484-any-manual"
    anym_hwmon, anym_gpu = v483_gpu(anym_dir, temps={1: {"input": 35000, "crit": 100000}})
    anym_state = anym_dir / "state"
    write_v483_config(anym_state, True, ["hwmon0"],
                      dict(inde_policy, cooldown_seconds=30, release_margin=8), "any")
    (anym_dir / "backends.json").write_text(json.dumps(running_backends()))
    anym_env = {"AWTARCHY_THERMAL_HWMON_ROOT": anym_hwmon,
                "THERMAL_BACKEND_FIXTURE": anym_dir / "backends.json"}
    process = start_monitor(anym_state, launcher_stub, env=anym_env)
    try:
        assert wait_until(lambda: (anym_state / "monitor.pid").exists(), timeout=10)
        result = thermal(anym_state, launcher_stub, "manual-max", "on", env=anym_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(anym_gpu, 1) == (255, 1), "manual max did not raise the fan"
        result = thermal(anym_state, launcher_stub, "manual-max", "off", env=anym_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        restored = wait_until(lambda: read_fan(anym_gpu, 1) == (255, 2), timeout=15)
        assert restored, ("any-mode manual off was held by a fabricated automatic "
                          "cooldown: %s" % (read_fan(anym_gpu, 1),))
    finally:
        stop_monitor(process)

    # (5) Overlapping interventions in any mode: a genuine automatic latch
    # plus a manual request keeps the automatic hold after manual off and
    # releases only through the temperature hysteresis.
    ovl_dir = base / "v484-overlap"
    ovl_hwmon, ovl_gpu = v483_gpu(ovl_dir, temps={1: {"input": 96000, "crit": 100000}})
    ovl_state = ovl_dir / "state"
    write_v483_config(ovl_state, True, ["hwmon0"],
                      dict(inde_policy, cooldown_seconds=4, release_margin=8), "any")
    (ovl_dir / "backends.json").write_text(json.dumps(running_backends()))
    ovl_env = {"AWTARCHY_THERMAL_HWMON_ROOT": ovl_hwmon,
               "THERMAL_BACKEND_FIXTURE": ovl_dir / "backends.json"}
    process = start_monitor(ovl_state, launcher_stub, env=ovl_env)
    try:
        assert wait_until(lambda: read_fan(ovl_gpu, 1) == (255, 1), timeout=20), \
            "general protection did not latch on temperature alone"
        snapshot = read_state(ovl_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["auto"], entry
        result = thermal(ovl_state, launcher_stub, "manual-max", "on", env=ovl_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        combined = wait_until(
            lambda: ([item for item in (read_state(ovl_state) or {}).get("gpus", [])
                      if item["id"] == "hwmon0"][0].get("sources") == ["auto", "manual"]),
            timeout=10)
        assert combined, "the manual request did not join the automatic latch"
        result = thermal(ovl_state, launcher_stub, "manual-max", "off", env=ovl_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        # The genuine automatic intervention still holds the fans.
        time.sleep(3)
        assert read_fan(ovl_gpu, 1) == (255, 1), \
            "manual off released the genuine automatic hold"
        snapshot = read_state(ovl_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["auto"], entry
        assert any("manual maximum fan request was turned off" in note
                   for note in snapshot["notes"]), snapshot["notes"]
        # Release only through the temperature hysteresis.
        set_temp(ovl_gpu, 1, 80000)
        released = wait_until(lambda: read_fan(ovl_gpu, 1) == (255, 2), timeout=25)
        assert released, "the cooldown release never happened after manual off"
        snapshot = read_state(ovl_state)
        assert any("all sensors stayed at least 8°C below" in note
                   for note in snapshot["notes"]), snapshot["notes"]
    finally:
        stop_monitor(process)

    # (6) Restoration failure with a running backend: manual off releases
    # the manual ownership, but a fan channel whose restore cannot be
    # confirmed stays an honest unresolved recovery record (hardware
    # unchanged, status reports the pending recovery) and is retried on the
    # next monitor start instead of being dropped.
    rfi_dir = base / "v484-restore-failure"
    rfi_pci = rfi_dir / "pci" / "card0" / "0000:03:00.0"
    rfi_pci.mkdir(parents=True)
    rfi_hwmon = rfi_dir / "hwmon"
    # A stable PCI identity exercises the privileged restore path exactly
    # as on real hardware.
    rfi_gpu = make_gpu(rfi_hwmon, "hwmon0", "amdgpu",
                       temps={1: {"input": 35000, "crit": 100000}},
                       fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                       device_target=rfi_pci)
    rfi_state = rfi_dir / "state"
    write_v483_config(rfi_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    (rfi_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    # A fake sudo that always fails: the privileged restore cannot succeed
    # while the fan files are read-only, mirroring a failed recovery.
    rfi_bins = fake_sudo(rfi_dir / "bin", "exit 1\n")
    rfi_env = {"AWTARCHY_THERMAL_HWMON_ROOT": rfi_hwmon,
               "THERMAL_BACKEND_FIXTURE": rfi_dir / "backends.json",
               "PATH": str(rfi_bins) + ":" + os.environ["PATH"]}
    process = start_monitor(rfi_state, launcher_stub, env=rfi_env)
    try:
        assert wait_until(lambda: (rfi_state / "monitor.pid").exists(), timeout=10)
        result = thermal(rfi_state, launcher_stub, "manual-max", "on", env=rfi_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(rfi_gpu, 1) == (255, 1), "manual max did not raise the fan"
        # Take away write access so the restore cannot be confirmed.
        (rfi_gpu / "pwm1").chmod(0o444)
        (rfi_gpu / "pwm1_enable").chmod(0o444)
        result = thermal(rfi_state, launcher_stub, "manual-max", "off", env=rfi_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        pending = wait_until(
            lambda: any(record.get("status") == "unresolved"
                        for record in intervention_channels(rfi_state)),
            timeout=15)
        assert pending, "the failed restore was not preserved as an unresolved record"
        # The release summary reports the actual per-channel outcome instead
        # of claiming a restoration that did not happen. The fixture carries a
        # stable PCI identity, so the summary names the PCI address, not the
        # hwmon directory.
        honest = wait_until(
            lambda: any("fan intervention released" in note
                        and "preserved for retry" in note
                        for note in (read_state(rfi_state) or {}).get("notes", [])),
            timeout=15)
        assert honest, "the release summary did not report the preserved record honestly"
        # The hardware is unchanged and the CLI is honest about it.
        assert read_fan(rfi_gpu, 1) == (255, 1), \
            "the failed restore silently changed the fan"
        assert "could not be confirmed restored" in result.stdout, result.stdout
        status = thermal(rfi_state, launcher_stub, "status", env=rfi_env)
        assert status.returncode == 0 and "Recovery pending" in status.stdout, \
            status.stdout
    finally:
        stop_monitor(process)
    # The record survives the monitor exit and is retried once the channel
    # becomes writable again: the next monitor start restores it.
    unresolved_records = [record for record in intervention_channels(rfi_state)
                          if record.get("status") == "unresolved"]
    assert unresolved_records, "the unresolved recovery record was dropped on monitor exit"
    (rfi_gpu / "pwm1").chmod(0o644)
    (rfi_gpu / "pwm1_enable").chmod(0o644)
    process = start_monitor(rfi_state, launcher_stub, env=rfi_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    assert read_fan(rfi_gpu, 1) == (255, 2), \
        "the preserved recovery record was never retried on the next monitor start"
    snapshot = read_state(rfi_state)
    assert snapshot["intervention"].get("active") is not True, snapshot["intervention"]
    assert not [record for record in snapshot["intervention"]["channels"]
                if record.get("status") == "unresolved"], snapshot["intervention"]
    assert any("recovery was attempted" in note for note in snapshot["notes"]), \
        snapshot["notes"]

    # (7) AI-only mode: manual hold first at low temperature, then a
    # sustained threshold exceedance. Automatic protection must acquire
    # ownership once the debounce window matures — the manual latch must not
    # blind the thermal trigger — and turning the manual request off must not
    # drop the genuinely triggered automatic latch. (Reported defect:
    # automatic protection never acquired while a manual hold was active, so
    # manual off released the fans despite sustained high temperatures.)
    acq_dir = base / "v484-auto-acquire"
    acq_hwmon, acq_gpu = v483_gpu(acq_dir, temps={1: {"input": 35000, "crit": 100000}})
    acq_state = acq_dir / "state"
    write_v483_config(acq_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    acq_backends = acq_dir / "backends.json"
    acq_backends.write_text(json.dumps(running_backends("ollama")))
    acq_env = {"AWTARCHY_THERMAL_HWMON_ROOT": acq_hwmon,
               "THERMAL_BACKEND_FIXTURE": acq_backends}
    process = start_monitor(acq_state, launcher_stub, env=acq_env)
    try:
        assert wait_until(lambda: (acq_state / "monitor.pid").exists(), timeout=10)
        result = thermal(acq_state, launcher_stub, "manual-max", "on", env=acq_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(acq_gpu, 1) == (255, 1), "manual max did not raise the fan"
        # Sustained exceedance of the intervention threshold: automatic
        # protection acquires ownership alongside the manual request.
        set_temp(acq_gpu, 1, 96000)
        acquired = wait_until(
            lambda: ([item for item in (read_state(acq_state) or {}).get("gpus", [])
                      if item["id"] == "hwmon0"][0].get("sources")
                     == ["auto", "manual"]),
            timeout=20)
        assert acquired, ("automatic protection never acquired ownership while "
                          "the manual hold was active")
        snapshot = read_state(acq_state)
        records = [item for item in snapshot["intervention"]["channels"]
                   if item.get("status") == "latched"]
        assert records and records[0].get("source") == "auto+manual", records
        assert any("automatic protection acquired ownership" in note
                   for note in snapshot["notes"]), snapshot["notes"]
        # Acquisition records the source; it never rewrites the fan state.
        assert read_fan(acq_gpu, 1) == (255, 1), "acquisition changed the fan state"
        # Turning the manual request off must not drop the genuine automatic
        # latch while the sustained trigger still warrants it.
        result = thermal(acq_state, launcher_stub, "manual-max", "off", env=acq_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        time.sleep(3)
        assert read_fan(acq_gpu, 1) == (255, 1), \
            "manual off released the fans despite the sustained automatic trigger"
        snapshot = read_state(acq_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["auto"], entry
        assert any("manual maximum fan request was turned off" in note
                   for note in snapshot["notes"]), snapshot["notes"]
        # The AI-only release still works once the workload is gone.
        acq_backends.write_text(json.dumps(running_backends()))
        released = wait_until(lambda: read_fan(acq_gpu, 1) == (255, 2), timeout=20)
        assert released, \
            "AI-only release failed after acquisition during a manual hold"
    finally:
        stop_monitor(process)

    # (8) Any-workload mode: the same acquisition defect applied to the
    # temperature-alone decision. Manual hold at low temperature, then
    # sustained exceedance with no backend at all: automatic protection
    # acquires on temperature alone, manual off keeps the automatic hold, and
    # release happens only through the temperature hysteresis.
    acq2_dir = base / "v484-auto-acquire-any"
    acq2_hwmon, acq2_gpu = v483_gpu(acq2_dir, temps={1: {"input": 35000, "crit": 100000}})
    acq2_state = acq2_dir / "state"
    write_v483_config(acq2_state, True, ["hwmon0"],
                      dict(inde_policy, cooldown_seconds=4, release_margin=8), "any")
    (acq2_dir / "backends.json").write_text(json.dumps(running_backends()))
    acq2_env = {"AWTARCHY_THERMAL_HWMON_ROOT": acq2_hwmon,
                "THERMAL_BACKEND_FIXTURE": acq2_dir / "backends.json"}
    process = start_monitor(acq2_state, launcher_stub, env=acq2_env)
    try:
        assert wait_until(lambda: (acq2_state / "monitor.pid").exists(), timeout=10)
        result = thermal(acq2_state, launcher_stub, "manual-max", "on", env=acq2_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(acq2_gpu, 1) == (255, 1), "manual max did not raise the fan"
        set_temp(acq2_gpu, 1, 96000)
        acquired = wait_until(
            lambda: ([item for item in (read_state(acq2_state) or {}).get("gpus", [])
                      if item["id"] == "hwmon0"][0].get("sources")
                     == ["auto", "manual"]),
            timeout=20)
        assert acquired, ("any-mode automatic protection never acquired ownership "
                          "while the manual hold was active")
        result = thermal(acq2_state, launcher_stub, "manual-max", "off", env=acq2_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        time.sleep(3)
        assert read_fan(acq2_gpu, 1) == (255, 1), \
            "any-mode manual off released the genuine automatic hold"
        snapshot = read_state(acq2_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry["sources"] == ["auto"], entry
        # Release only through the temperature hysteresis.
        set_temp(acq2_gpu, 1, 80000)
        released = wait_until(lambda: read_fan(acq2_gpu, 1) == (255, 2), timeout=25)
        assert released, "the cooldown release never happened after acquisition"
        snapshot = read_state(acq2_state)
        assert any("all sensors stayed at least 8°C below" in note
                   for note in snapshot["notes"]), snapshot["notes"]
    finally:
        stop_monitor(process)

    # (9) A latched channel whose fan state is unreadable stays held and its
    # record stays actionable (fail closed); once the state becomes readable
    # again and a confirmed external mismatch is observed, the channel settles
    # as external without being overwritten.
    unl_dir = base / "v484-unreadable-held"
    unl_hwmon, unl_gpu = v483_gpu(unl_dir, temps={1: {"input": 35000, "crit": 100000}})
    unl_state = unl_dir / "state"
    write_v483_config(unl_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    (unl_dir / "backends.json").write_text(json.dumps(running_backends("ollama")))
    unl_env = {"AWTARCHY_THERMAL_HWMON_ROOT": unl_hwmon,
               "THERMAL_BACKEND_FIXTURE": unl_dir / "backends.json"}
    process = start_monitor(unl_state, launcher_stub, env=unl_env)
    try:
        assert wait_until(lambda: (unl_state / "monitor.pid").exists(), timeout=10)
        result = thermal(unl_state, launcher_stub, "manual-max", "on", env=unl_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert read_fan(unl_gpu, 1) == (255, 1), "manual max did not raise the fan"
        # Unreadable fan state must never settle the record: the channel stays
        # held and the record stays actionable across multiple cycles.
        (unl_gpu / "pwm1").chmod(0o000)
        (unl_gpu / "pwm1_enable").chmod(0o000)
        time.sleep(5)
        records = [item for item in intervention_channels(unl_state)
                   if item.get("status") == "latched"]
        assert records, ("an unreadable fan state settled the held record: %s"
                         % intervention_channels(unl_state))
        # Readable again, and a confirmed external mismatch: settle without
        # overwriting the foreign setting.
        (unl_gpu / "pwm1").chmod(0o644)
        (unl_gpu / "pwm1_enable").chmod(0o644)
        set_fan(unl_gpu, 1, 120, 1)
        settled = wait_until(
            lambda: any(item.get("status") == "external"
                        for item in intervention_channels(unl_state)),
            timeout=20)
        assert settled, "the confirmed external mismatch never settled"
        assert read_fan(unl_gpu, 1) == (120, 1), \
            "external settlement overwrote the foreign fan setting"
    finally:
        stop_monitor(process)

    # hold-state: the menu label data source distinguishes the requested fan
    # mode from verified hardware control. The cached record alone is never
    # trusted: every claimed hold must verify against the live sysfs state of
    # the GPU resolved by verified PCI identity, and a PCI identity that does
    # not resolve must never fall back to a possibly reassigned hwmon device.
    hs_dir = base / "hold-state"
    hs_hwmon = hs_dir / "hwmon"
    hs_gpu = make_gpu(hs_hwmon, "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}},
                      device_target=str(base / "fake-bus" / "0000:03:00.0"))
    hs_state = hs_dir / "state"
    write_v483_config(hs_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    hs_env = {"AWTARCHY_THERMAL_HWMON_ROOT": hs_hwmon}
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and result.stdout.strip() == "Free", \
        (result.stdout, result.stderr)

    def hs_record(status="latched", source="manual", pci="0000:03:00.0",
                  gpu_id="hwmon0", directory=None):
        return {"schema": 2, "intervention": {"active": status != "restored",
                                              "channels": [
            {"pci": pci, "gpu_id": gpu_id,
             "directory": str(directory or hs_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": status, "source": source}]}}

    # A stale latched record whose fan has actually returned to firmware
    # control is never a confirmed hold: the cache claim is refuted by the
    # live hardware, so report unverified instead of falsely Holding.
    (hs_state / "state.json").write_text(json.dumps(hs_record()))
    assert read_fan(hs_gpu, 1) == (87, 2), "fixture fan must start free"
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and "Unverified (hold not confirmed)" \
        in result.stdout and "Holding" not in result.stdout, \
        (result.stdout, result.stderr)

    # The same record verified against live hardware that really holds the
    # channel is a confirmed hold. The label uses the stable PCI identity.
    set_fan(hs_gpu, 1, 255, 1)
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and "Holding (0000:03:00.0)" in result.stdout, \
        (result.stdout, result.stderr)
    # A verified hold alongside an unresolved recovery record reports both
    # honestly instead of dropping the pending recovery.
    (hs_state / "state.json").write_text(json.dumps(
        {"schema": 2, "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(hs_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual"},
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(hs_gpu), "channel": 2,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "unresolved", "source": "auto"}]}}))
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 \
        and "Holding (0000:03:00.0); recovery pending" in result.stdout, \
        (result.stdout, result.stderr)

    # An unresolved-only record reports honest uncertainty, not a hold.
    (hs_state / "state.json").write_text(json.dumps(hs_record(status="unresolved",
                                                              source="auto")))
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and "Unverified (recovery pending)" \
        in result.stdout, (result.stdout, result.stderr)

    # Settled records (restored or externally owned) are not holds.
    set_fan(hs_gpu, 1, 87, 2)
    (hs_state / "state.json").write_text(json.dumps(hs_record(status="restored",
                                                              source="auto")))
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and result.stdout.strip() == "Free", \
        (result.stdout, result.stderr)
    (hs_state / "state.json").write_text(json.dumps(hs_record(status="external",
                                                              source="auto")))
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and result.stdout.strip() == "Free", \
        (result.stdout, result.stderr)

    # Unreadable fan state can never confirm a hold: fail closed to
    # unverified, never a claimed or denied hold.
    (hs_state / "state.json").write_text(json.dumps(hs_record()))
    set_fan(hs_gpu, 1, 255, 1)
    (hs_gpu / "pwm1").chmod(0o000)
    (hs_gpu / "pwm1_enable").chmod(0o000)
    try:
        result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    finally:
        (hs_gpu / "pwm1").chmod(0o644)
        (hs_gpu / "pwm1_enable").chmod(0o644)
    assert result.returncode == 0 and "Unverified (hold not confirmed)" \
        in result.stdout and "Holding" not in result.stdout, \
        (result.stdout, result.stderr)
    set_fan(hs_gpu, 1, 87, 2)

    # A PCI identity that does not resolve must never fall back to the
    # recorded hwmon id: after renumbering, that id can belong to a different
    # device, so verifying the channel against it would confirm or refute the
    # wrong hardware. The resolvable gpu_id and the held fixture fan must not
    # turn this into a confirmed hold.
    set_fan(hs_gpu, 1, 255, 1)
    (hs_state / "state.json").write_text(json.dumps(
        hs_record(pci="0000:9999:99:99.0")))
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and "Unverified (hold not confirmed)" \
        in result.stdout and "Holding" not in result.stdout, \
        (result.stdout, result.stderr)

    # Missing state with live manual fan control: a selected GPU fan in
    # manual PWM at its documented maximum with no records or request at all
    # could be a hold whose records were lost. That is ambiguous and must
    # never report a false Free.
    (hs_state / "state.json").unlink()
    set_fan(hs_gpu, 1, 255, 1)
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 \
        and "Unverified (manual fan control observed)" in result.stdout \
        and "Free" not in result.stdout, (result.stdout, result.stderr)
    # Manual control below the documented maximum is not this feature's
    # fingerprint (it only holds at the maximum): honest Free.
    set_fan(hs_gpu, 1, 87, 1)
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and result.stdout.strip() == "Free", \
        (result.stdout, result.stderr)
    # Settled records are authoritative evidence of non-hold: the hardware
    # scan must not contradict a settled (restored/external) settlement.
    set_fan(hs_gpu, 1, 255, 1)
    (hs_state / "state.json").write_text(json.dumps(
        hs_record(status="external", source="auto")))
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and result.stdout.strip() == "Free", \
        (result.stdout, result.stderr)
    set_fan(hs_gpu, 1, 87, 2)
    (hs_state / "state.json").unlink()

    # manual-max status verifies the cached "held" claim against live
    # hardware before reporting it: the menu's Maximum (held) label must
    # never rest on an unverified record.
    set_fan(hs_gpu, 1, 255, 1)
    (hs_state / "state.json").write_text(json.dumps(
        {"schema": 2,
         "manual": {"requested": True, "active": True, "gpus": ["hwmon0"]},
         "intervention": {"active": True, "channels": [
             {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
              "directory": str(hs_gpu), "channel": 1,
              "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
              "status": "latched", "source": "manual"}]}}))
    result = thermal(hs_state, launcher_stub, "manual-max", "status", env=hs_env)
    assert result.returncode == 0 \
        and "On (held at the documented maximum" in result.stdout, \
        (result.stdout, result.stderr)
    # The same cached claim refuted by live hardware: never "held".
    set_fan(hs_gpu, 1, 87, 2)
    result = thermal(hs_state, launcher_stub, "manual-max", "status", env=hs_env)
    assert result.returncode == 0 and "On (not verified" in result.stdout \
        and "held" not in result.stdout, (result.stdout, result.stderr)
    set_fan(hs_gpu, 1, 87, 2)

    # The menu label itself is exercised as the installed command runs it:
    # the real bash label function driving the real embedded program against
    # fixture state, not a source-text assertion.
    label_script = base / "label-harness.sh"
    label_script.write_text(
        "set -u\n"
        "ai_thermal_dir() { printf '%s' \"$LABEL_STATE\"; }\n"
        "ai_thermal_launcher() { printf '/bin/true'; }\n"
        + bash_function("ai_thermal_source")
        + bash_function("ai_thermal_python")
        + bash_function("ai_thermal_fan_speed_label")
        + "ai_thermal_fan_speed_label\n")

    def menu_label(state_dir, hwmon_root):
        environment = os.environ.copy()
        environment.pop("AWTARCHY_THERMAL_HWMON_ROOT", None)
        environment.update({"LABEL_STATE": str(state_dir),
                            "AWTARCHY_THERMAL_HWMON_ROOT": str(hwmon_root)})
        proc = subprocess.run(["bash", str(label_script)], env=environment,
                              text=True, capture_output=True, timeout=30)
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        return proc.stdout.strip()

    with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as stream:
        live_boot = stream.read().strip()

    # A manual request verified against held hardware: Maximum (held).
    set_fan(hs_gpu, 1, 255, 1)
    (hs_state / "state.json").write_text(json.dumps(
        {"schema": 2,
         "manual": {"requested": True, "active": True, "gpus": ["hwmon0"]},
         "intervention": {"active": True, "channels": [
             {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
              "directory": str(hs_gpu), "channel": 1,
              "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
              "status": "latched", "source": "manual"}]}}))
    (hs_state / "manual-max.json").write_text(json.dumps(
        {"boot": live_boot, "requested": True, "updated": 1}))
    assert menu_label(hs_state, hs_hwmon) == "Maximum (held)"
    # A manual request whose hold cannot be verified: Maximum (unverified),
    # never a claimed hold.
    set_fan(hs_gpu, 1, 87, 2)
    assert menu_label(hs_state, hs_hwmon) == "Maximum (unverified)"
    # Requested but not yet applied: Maximum (applying).
    (hs_state / "state.json").unlink()
    assert menu_label(hs_state, hs_hwmon) == "Maximum (applying)"
    # Automatic protection holding, no manual request: the label says
    # protection holding, not firmware control.
    (hs_state / "manual-max.json").unlink()
    set_fan(hs_gpu, 1, 255, 1)
    (hs_state / "state.json").write_text(json.dumps(
        {"schema": 2, "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(hs_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "auto"}]}}))
    assert menu_label(hs_state, hs_hwmon) == "Automatic (protection holding)"
    # Lost hold: hardware in manual PWM at maximum with no records or
    # request — ambiguous, never plain Automatic.
    (hs_state / "state.json").unlink()
    assert menu_label(hs_state, hs_hwmon) == "Automatic (protection unverified)"
    # Clean firmware control with no evidence: plain Automatic.
    set_fan(hs_gpu, 1, 87, 2)
    assert menu_label(hs_state, hs_hwmon) == "Automatic"

    # PCI identity resolves the live GPU even when the recorded directory is
    # stale or wrong (hwmon renumbering): the record names a directory that
    # does not exist, while the verified PCI identity resolves to the device
    # that really holds the channel. The label uses the stable PCI identity.
    hs2_dir = base / "hold-state-renumbered"
    hs2_hwmon = hs2_dir / "hwmon"
    hs2_gpu = make_gpu(hs2_hwmon, "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 255, "enable": 1,
                                 "max": 255, "rpm": 2000}},
                       device_target=str(base / "fake-bus"
                                         / "0000:7777:03:00.0"))
    hs2_state = hs2_dir / "state"
    write_v483_config(hs2_state, True, ["hwmon0"], dict(inde_policy), "ai-only")
    hs2_env = {"AWTARCHY_THERMAL_HWMON_ROOT": hs2_hwmon}
    (hs2_state / "state.json").write_text(json.dumps(
        {"schema": 2, "intervention": {"active": True, "channels": [
            {"pci": "0000:7777:03:00.0", "gpu_id": "hwmon99",
             "directory": str(hs2_hwmon / "hwmon99"), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual"}]}}))
    result = thermal(hs2_state, launcher_stub, "hold-state", env=hs2_env)
    assert result.returncode == 0 \
        and "Holding (0000:7777:03:00.0)" in result.stdout, \
        (result.stdout, result.stderr)

    # A current-boot manual request with no records must never become a false
    # Free: the monitor has not verified applying it, so report unverified.
    (hs2_state / "state.json").unlink()
    with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as stream:
        live_boot = stream.read().strip()
    (hs2_state / "manual-max.json").write_text(json.dumps(
        {"boot": live_boot, "requested": True, "updated": 1}))
    result = thermal(hs2_state, launcher_stub, "hold-state", env=hs2_env)
    assert result.returncode == 0 and "Unverified (hold not confirmed)" \
        in result.stdout and "Free" not in result.stdout, \
        (result.stdout, result.stderr)
    # A request from an earlier boot is never honored. Release the fixture
    # fan first so this case isolates the boot-identity logic: with free
    # firmware-controlled hardware and a stale request, report Free honestly.
    # (Held hardware with no records or current request is the ambiguous
    # lost-hold case, covered above.)
    set_fan(hs2_gpu, 1, 87, 2)
    (hs2_state / "manual-max.json").write_text(json.dumps(
        {"boot": "00000000-0000-0000-0000-000000000000", "requested": True,
         "updated": 1}))
    result = thermal(hs2_state, launcher_stub, "hold-state", env=hs2_env)
    assert result.returncode == 0 and result.stdout.strip() == "Free", \
        (result.stdout, result.stderr)
    (hs2_state / "manual-max.json").unlink()

    # Disabled protection: unavailable, never a guessed state.
    write_v483_config(hs_state, False, ["hwmon0"], dict(inde_policy), "ai-only")
    result = thermal(hs_state, launcher_stub, "hold-state", env=hs_env)
    assert result.returncode == 0 and result.stdout.strip() == "Unavailable", \
        (result.stdout, result.stderr)

    # Fan self-test: one explicit bounded end-to-end verification through the
    # authorized path, with honest readback/RPM verification and restore.
    st_dir = base / "v483-selftest"
    st_hwmon, st_gpu = v483_gpu(st_dir)
    st_state = st_dir / "state"
    write_v483_config(st_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (st_dir / "backends.json").write_text(json.dumps(running_backends()))
    st_env = {"AWTARCHY_THERMAL_HWMON_ROOT": st_hwmon,
              "THERMAL_BACKEND_FIXTURE": st_dir / "backends.json"}
    # Without a running monitor the start fails closed.
    result = thermal(st_state, launcher_stub, "fan-self-test", "start", env=st_env)
    assert result.returncode != 0 and "monitor is not running" in result.stderr, \
        (result.stdout, result.stderr)
    process = start_monitor(st_state, launcher_stub, env=st_env)
    try:
        assert wait_until(lambda: (st_state / "monitor.pid").exists(), timeout=10)
        result = thermal(st_state, launcher_stub, "fan-self-test", "start",
                         env=st_env, timeout=80)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert "Fan self-test: passed" in result.stdout, result.stdout
        assert read_fan(st_gpu, 1) == (255, 2), "the self-test did not restore the fan"
        snapshot = read_state(st_state)
        assert snapshot["selftest"]["status"] == "passed", snapshot["selftest"]
        assert snapshot["selftest"]["rpm_verified"] is True, snapshot["selftest"]
        # The result persists across later cycles and appears in status.
        time.sleep(1.5)
        snapshot = read_state(st_state)
        assert snapshot.get("selftest", {}).get("status") == "passed"
        result = thermal(st_state, launcher_stub, "fan-self-test", "status", env=st_env)
        assert result.returncode == 0 and "Fan self-test: passed" in result.stdout
        result = thermal(st_state, launcher_stub, "status", env=st_env)
        assert "Fan self-test: passed" in result.stdout, result.stdout
        # Guard: while the manual maximum fan is active, a self-test is
        # refused, so fan ownership never overlaps.
        result = thermal(st_state, launcher_stub, "manual-max", "on", env=st_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
        result = thermal(st_state, launcher_stub, "fan-self-test", "start", env=st_env)
        assert result.returncode != 0 and "already active" in result.stderr, \
            (result.stdout, result.stderr)
        result = thermal(st_state, launcher_stub, "manual-max", "off", env=st_env)
        assert result.returncode == 0, (result.stdout, result.stderr)
    finally:
        stop_monitor(process)

    # Monitor-side backstop: a directly written self-test request while a
    # manual request is pending is consumed with an honest skip instead of
    # overlapping fan ownership; the manual request still owns the fan.
    bs_dir = base / "v483-selftest-backstop"
    bs_hwmon, bs_gpu = v483_gpu(bs_dir)
    bs_state = bs_dir / "state"
    write_v483_config(bs_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (bs_dir / "backends.json").write_text(json.dumps(running_backends()))
    bs_env = {"AWTARCHY_THERMAL_HWMON_ROOT": bs_hwmon,
              "THERMAL_BACKEND_FIXTURE": bs_dir / "backends.json"}
    process = start_monitor(bs_state, launcher_stub, env=bs_env)
    try:
        assert wait_until(lambda: (bs_state / "monitor.pid").exists(), timeout=10)
        (bs_state / "manual-max.json").write_text(json.dumps(
            {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
        (bs_state / "fan-selftest.json").write_text(json.dumps(
            {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
        skipped = wait_until(
            lambda: (read_state(bs_state) or {}).get("selftest", {}).get("status") == "failed",
            timeout=20)
        assert skipped, "the pending-manual self-test backstop never ran"
        snapshot = read_state(bs_state)
        assert any("skipped" in detail for detail in snapshot["selftest"]["details"]), \
            snapshot["selftest"]
        assert json.loads((bs_state / "fan-selftest.json").read_text())["requested"] is False
        assert wait_until(lambda: read_fan(bs_gpu, 1) == (255, 1), timeout=15), \
            "the manual request lost ownership after the skipped self-test"
    finally:
        stop_monitor(process)

    # Interruption: SIGTERM during the bounded hold restores the fans and
    # reports an interrupted result instead of claiming a pass.
    it_dir = base / "v483-selftest-interrupt"
    it_hwmon, it_gpu = v483_gpu(it_dir)
    it_state = it_dir / "state"
    write_v483_config(it_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (it_dir / "backends.json").write_text(json.dumps(running_backends()))
    it_env = {"AWTARCHY_THERMAL_HWMON_ROOT": it_hwmon,
              "THERMAL_BACKEND_FIXTURE": it_dir / "backends.json"}
    process = start_monitor(it_state, launcher_stub, env=it_env)
    try:
        assert wait_until(lambda: (it_state / "monitor.pid").exists(), timeout=10)
        (it_state / "fan-selftest.json").write_text(json.dumps(
            {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
        assert wait_until(lambda: read_fan(it_gpu, 1) == (255, 1), timeout=20), \
            "the self-test never raised the fan"
        process.terminate()
        process.wait(timeout=15)
        snapshot = read_state(it_state)
        assert snapshot.get("selftest", {}).get("status") == "interrupted", \
            snapshot.get("selftest")
        assert read_fan(it_gpu, 1) == (255, 2), "the interrupted self-test did not restore"
    finally:
        stop_monitor(process)

    # A monitoring-only selection reports an honest no-usable-channel result.
    mo_dir = base / "v483-selftest-monitoring-only"
    make_gpu(mo_dir / "hwmon", "hwmon0", "nvidia", temps={1: {"input": 50000}})
    mo_state = mo_dir / "state"
    write_v483_config(mo_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (mo_dir / "backends.json").write_text(json.dumps(running_backends()))
    mo_env = {"AWTARCHY_THERMAL_HWMON_ROOT": mo_dir / "hwmon",
              "THERMAL_BACKEND_FIXTURE": mo_dir / "backends.json"}
    (mo_state / "fan-selftest.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    process = start_monitor(mo_state, launcher_stub, env=mo_env,
                            extra=("--max-cycles", "1"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    snapshot = read_state(mo_state)
    assert snapshot["selftest"]["status"] == "failed", snapshot["selftest"]
    assert any("no selected GPU has a usable" in detail
               for detail in snapshot["selftest"]["details"]), snapshot["selftest"]

    # Session-request lifecycle: a fresh enable and a disable both reset the
    # manual and self-test requests to Off, and re-enable preserves the saved
    # workload mode.
    clr_dir = base / "v483-request-clearing"
    clr_hwmon, clr_gpu = v483_gpu(clr_dir)
    clr_state = clr_dir / "state"
    clr_env = {"AWTARCHY_THERMAL_HWMON_ROOT": clr_hwmon}
    clr_state.mkdir(parents=True, exist_ok=True)
    boot = current_boot()
    (clr_state / "manual-max.json").write_text(json.dumps({"requested": True, "boot": boot}))
    (clr_state / "fan-selftest.json").write_text(json.dumps({"requested": True, "boot": boot}))
    result = thermal(clr_state, launcher_stub, "enable", "--gpus", "hwmon0", env=clr_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert json.loads((clr_state / "manual-max.json").read_text())["requested"] is False
    assert json.loads((clr_state / "fan-selftest.json").read_text())["requested"] is False
    thermal(clr_state, launcher_stub, "workload-mode", "set", "any", env=clr_env)
    thermal(clr_state, launcher_stub, "disable-config", env=clr_env)
    result = thermal(clr_state, launcher_stub, "enable", "--gpus", "hwmon0", env=clr_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    result = thermal(clr_state, launcher_stub, "workload-mode", "show", env=clr_env)
    assert result.stdout.strip() == "any", result.stdout
    (clr_state / "manual-max.json").write_text(json.dumps({"requested": True, "boot": boot}))
    result = thermal(clr_state, launcher_stub, "disable-config", env=clr_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert json.loads((clr_state / "manual-max.json").read_text())["requested"] is False

    # Honest status/live/bar output: actual Celsius warn and max-fan
    # thresholds per sensor, sensors without a hardware limit report no
    # threshold, and the bar snapshot exposes the new fields.
    out_dir = base / "v483-status-output"
    out_hwmon = out_dir / "hwmon"
    make_gpu(out_hwmon, "hwmon0", "amdgpu",
             temps={1: {"input": 62000, "crit": 100000, "label": "edge"},
                    2: {"input": 70000, "label": "junction"}},
             fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    out_state = out_dir / "state"
    write_v483_config(out_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    out_env = {"AWTARCHY_THERMAL_HWMON_ROOT": out_hwmon}
    result = thermal(out_state, launcher_stub, "status", env=out_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "warn 85.0°C, max fan 95.0°C" in result.stdout, result.stdout
    assert "hardware limit not reported (no threshold)" in result.stdout, result.stdout
    assert "Workload protection: AI inference backends only" in result.stdout
    result = thermal(out_state, launcher_stub, "live", env=out_env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "Workload protection: AI backends only · manual max fan: Off" in result.stdout
    assert "warn 85 / max fan 95" in result.stdout, result.stdout
    bar = json.loads(thermal(out_state, launcher_stub, "bar", env=out_env).stdout)
    assert bar["workload_mode"] == "ai-only"
    assert bar["manual_max"] == {"requested": False, "active": False, "gpus": []}

    # v4.8.3 command dispatch and menu wiring through the installed command.
    disp_dir = base / "v483-cli"
    disp_hwmon, _ = v483_gpu(disp_dir)
    disp_home = disp_dir / "home"
    disp_home.mkdir(parents=True)
    disp_state = disp_dir / "state"
    disp_env = os.environ.copy()
    disp_env.pop("AWTARCHY_THERMAL_HWMON_ROOT", None)
    disp_env.update({"HOME": str(disp_home), "XDG_STATE_HOME": str(disp_state),
                     "AWTARCHY_THERMAL_HWMON_ROOT": str(disp_hwmon)})
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "workload-mode", "show"],
                            env=disp_env, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0 and result.stdout.strip() == "ai-only", \
        (result.stdout, result.stderr)
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "manual-max", "status"],
                            env=disp_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0 and "not enabled" in result.stderr, \
        (result.stdout, result.stderr)
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "self-test", "status"],
                            env=disp_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0 and "not enabled" in result.stderr, \
        (result.stdout, result.stderr)
    result = subprocess.run(["bash", str(CLI), "ai", "thermal", "nonsense"],
                            env=disp_env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0 and "Usage" in result.stdout + result.stderr
    # Menu wiring: both entry points exist and the thermal menu exposes the
    # fan speed mode selector and the single protection toggle (source-level
    # guards against accidental unwiring). The self-test is intentionally
    # CLI-only and must not reappear as a menu entry.
    cli_text = CLI.read_text(encoding="utf-8")
    assert '"GPU thermal management" \\' in cli_text, "maintenance menu entry missing"
    assert "Fan speed: $(ai_thermal_fan_speed_label)" in cli_text, \
        "fan speed mode menu entry missing"
    assert 'protection="$(ai_thermal_protection_label)"' in cli_text and \
        "Protection [$protection]" in cli_text, "protection toggle menu entry missing"
    assert "Repair fan control [$health]" in cli_text and \
        'ai_thermal_enable --repair' in cli_text, "fan-control repair menu entry missing"
    assert "ai_thermal_python hold-state" in cli_text, \
        "fan speed label does not consult the actual hardware hold state"
    assert '/usr/bin/python3 -I -B - "$(ai_thermal_dir)"' in cli_text, \
        "embedded thermal program must be passed on stdin, never as one argv " \
        "element (it exceeds the kernel's single-argument size limit)"
    assert '"Fan self-test"' not in cli_text, "self-test must stay off the menu"
    assert "Workload protection: $(ai_thermal_workload_label)" in cli_text, \
        "workload mode menu entry missing"
    assert '"Advanced settings"' in cli_text, "advanced settings menu entry missing"

    # ------------------------------------------------------------------
    # Review findings 1-2 regression coverage: post-reboot fan recovery
    # (boot-scoped journal/state records, bounded retries, honest manual
    # cancellation, delayed spin-up verification) and all-sensor release
    # verification in general workload mode.
    # ------------------------------------------------------------------
    dead_boot = "00000000-dead-beef-0000-000000000000"

    # Helper level: a recovery journal entry from a dead boot is superseded,
    # never mistaken for external ownership. The restart already returned the
    # channel to driver/firmware control, so re-acquisition journals the
    # current live settings as the fresh originals.
    sb_dir = base / "review-superseded-boot"
    sb_pci = sb_dir / "pci" / "card0" / "0000:03:00.0"
    sb_pci.mkdir(parents=True)
    sb_gpu = make_gpu(sb_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0}},
                      device_target=sb_pci)
    sb_helper, sb_mod = load_helper_module(sb_dir)
    sb_journal = sb_dir / "recovery-journal"
    sb_journal.mkdir()
    sb_auth = sb_dir / "auth"
    write_auth_record(sb_auth, {"0000:03:00.0": [1]})
    # A boot-tagged entry from a boot that no longer exists.
    sb_mod.save_journal(str(sb_journal), [
        {"pci": "0000:03:00.0", "channel": 1, "directory": str(sb_gpu),
         "original_pwm": 2, "original_enable": 2, "target_pwm": 255,
         "status": "owned", "boot": dead_boot, "since": 1},
    ])
    result = sb_mod.write_max(str(sb_gpu), 1, "0000:03:00.0",
                              str(sb_journal), str(sb_auth))
    assert result.get("ok") is True and result.get("superseded_boot") is True, result
    # The fresh acquisition journals the post-reboot live settings, not the
    # dead boot's stale originals.
    assert (result.get("original_pwm"), result.get("original_enable")) == (0, 2), result
    assert read_fan(sb_gpu, 1) == (255, 1), read_fan(sb_gpu, 1)
    entries, error = sb_mod.load_journal(str(sb_journal))
    assert not error and len(entries) == 1, entries
    assert entries[0]["status"] == "owned" and entries[0]["boot"] == current_boot(), entries
    # A legacy untagged entry recorded before the current boot started is
    # stale the same way.
    set_fan(sb_gpu, 1, 0, 2)
    sb_mod.save_journal(str(sb_journal), [
        {"pci": "0000:03:00.0", "channel": 1, "directory": str(sb_gpu),
         "original_pwm": 2, "original_enable": 2, "target_pwm": 255,
         "status": "owned", "since": 1},
    ])
    result = sb_mod.write_max(str(sb_gpu), 1, "0000:03:00.0",
                              str(sb_journal), str(sb_auth))
    assert result.get("ok") is True and result.get("superseded_boot") is True, result
    assert (result.get("original_pwm"), result.get("original_enable")) == (0, 2), result
    # A same-boot released channel keeps its authoritative refusal: the
    # dead-boot exception never leaks into genuine external ownership.
    set_fan(sb_gpu, 1, 0, 2)
    entries, error = sb_mod.load_journal(str(sb_journal))
    assert not error, entries
    entries[0]["status"] = "released"
    sb_mod.save_journal(str(sb_journal), entries)
    result = sb_mod.write_max(str(sb_gpu), 1, "0000:03:00.0",
                              str(sb_journal), str(sb_auth))
    assert result.get("ok") is False and result.get("released") is True, result
    assert read_fan(sb_gpu, 1) == (0, 2), "a released channel was re-acquired"

    # Monitor level: the exact post-reboot failure from the field report. A
    # manual request made after a reboot must re-acquire the channel from the
    # post-reboot live settings instead of retrying forever against a dead
    # boot's journal record.
    rb_dir = base / "review-reboot-manual"
    rb_pci = rb_dir / "pci" / "card0" / "0000:03:00.0"
    rb_pci.mkdir(parents=True)
    rb_gpu = make_gpu(rb_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0}},
                      device_target=rb_pci)
    (rb_gpu / "pwm1").chmod(0o444)
    (rb_gpu / "pwm1_enable").chmod(0o444)
    rb_helper, rb_mod = load_helper_module(rb_dir)
    rb_journal = rb_dir / "recovery-journal"
    rb_journal.mkdir()
    rb_auth = rb_dir / "auth"
    write_auth_record(rb_auth, {"0000:03:00.0": [1]})
    rb_mod.save_journal(str(rb_journal), [
        {"pci": "0000:03:00.0", "channel": 1, "directory": str(rb_gpu),
         "original_pwm": 87, "original_enable": 2, "target_pwm": 255,
         "status": "owned", "boot": dead_boot, "since": 1},
    ])
    rb_bins = privileged_sudo(rb_dir / "bin", rb_dir, rb_helper, rb_journal,
                              rb_auth, rb_dir / "sudo.log")
    rb_state = rb_dir / "state"
    write_v483_config(rb_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (rb_dir / "backends.json").write_text(json.dumps(running_backends()))
    rb_state.mkdir(parents=True, exist_ok=True)
    # The field state after a reboot: a dead boot's manual record still
    # marked active, while the restart returned the fan to firmware control.
    (rb_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "manual": {"requested": True, "active": True, "gpus": ["hwmon0"]},
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(rb_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    # The user toggles maximum fan back on in the new boot.
    (rb_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    rb_env = {"AWTARCHY_THERMAL_HWMON_ROOT": rb_dir / "hwmon",
              "PATH": str(rb_bins) + ":" + os.environ["PATH"],
              "THERMAL_BACKEND_FIXTURE": rb_dir / "backends.json"}
    process = start_monitor(rb_state, launcher_stub, env=rb_env)
    try:
        latched_ok = wait_until(lambda: fan_latch_confirmed(rb_state, rb_gpu, [1]),
                                timeout=45)
        assert latched_ok, "the post-reboot manual request never re-acquired the fan"
        records = intervention_channels(rb_state)
        latched_records = [item for item in records if item.get("status") == "latched"]
        assert len(latched_records) == 1, records
        # The fresh record journals the post-reboot live settings and the
        # current boot; the dead boot's stale originals are never carried
        # forward, and the failure loop never starts.
        assert latched_records[0]["boot"] == current_boot(), records
        assert (latched_records[0]["original_pwm"],
                latched_records[0]["original_enable"]) == (0, 2), records
        assert not any(item.get("status") == "not-intervened" for item in records), records
        snapshot = read_state(rb_state)
        assert snapshot.get("external_ownership") in ({}, None), snapshot
        # Exactly one acquisition, no failure records, and the authoritative
        # journal holds a single fresh owned entry.
        entries, error = rb_mod.load_journal(str(rb_journal))
        assert not error and len(entries) == 1, entries
        assert entries[0]["status"] == "owned", entries
        assert entries[0]["boot"] == current_boot(), entries
        assert (entries[0]["original_pwm"], entries[0]["original_enable"]) == (0, 2), entries
    finally:
        stop_monitor(process)

    # Monitor level: a dead boot's record settles honestly as superseded at
    # startup when no new request exists. The channel is under current
    # driver/firmware control: never claimed as external ownership, never
    # touched, and the stale originals are never carried forward.
    sd_dir = base / "review-dead-boot-settle"
    sd_gpu = make_gpu(sd_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    sd_state = sd_dir / "state"
    write_v483_config(sd_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (sd_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    sd_state.mkdir(parents=True, exist_ok=True)
    (sd_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "-", "gpu_id": "hwmon0", "directory": str(sd_gpu),
             "channel": 1, "original_enable": 2, "original_pwm": 87,
             "target_pwm": 255, "status": "latched", "source": "manual",
             "boot": dead_boot, "since": 1},
        ]},
    }))
    sd_env = {"AWTARCHY_THERMAL_HWMON_ROOT": sd_dir / "hwmon",
              "THERMAL_BACKEND_FIXTURE": sd_dir / "backends.json"}
    process = start_monitor(sd_state, launcher_stub, env=sd_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(sd_state)
    assert records and all(item.get("status") == "superseded" for item in records), records
    assert read_fan(sd_gpu, 1) == (87, 2), "a dead boot record touched the fan"
    snapshot = read_state(sd_state)
    assert any("previous boot" in note for note in snapshot.get("notes", [])), \
        snapshot.get("notes")
    assert not snapshot.get("external_ownership"), snapshot

    # Bounded retries: an explicit manual request that cannot be applied is
    # cancelled with an honest reason after a bounded number of consecutive
    # failed attempts instead of retrying every poll interval forever.
    br_dir = base / "review-bounded-retry"
    br_hwmon, br_gpu = v483_gpu(br_dir)
    (br_gpu / "pwm1").chmod(0o444)
    (br_gpu / "pwm1_enable").chmod(0o444)
    br_state = br_dir / "state"
    write_v483_config(br_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (br_dir / "backends.json").write_text(json.dumps(running_backends()))
    # A fake sudo that refuses every fan operation: write-max and restore both
    # fail, so the manual request can never be applied. The probe still sees a
    # JSON answer, so the monitor reaches the intervention path honestly.
    br_bins = fake_sudo(br_dir / "bin", """
echo '{"ok": false, "error": "fixture: fan write refused"}'
exit 1
""")
    (br_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    br_env = {"AWTARCHY_THERMAL_HWMON_ROOT": br_hwmon,
              "PATH": str(br_bins) + ":" + os.environ["PATH"],
              "THERMAL_BACKEND_FIXTURE": br_dir / "backends.json"}
    process = start_monitor(br_state, launcher_stub, env=br_env)
    try:
        cancelled = wait_until(
            lambda: any("could not be applied" in note
                        for note in (read_state(br_state) or {}).get("notes", [])),
            timeout=90)
        assert cancelled, "the persistently failing manual request was never cancelled"
        assert json.loads((br_state / "manual-max.json").read_text())["requested"] is False
        # The bounded attempt count: four consecutive failures, not one retry
        # per poll interval forever.
        records = intervention_channels(br_state)
        assert len(records) <= 4, records
        assert read_fan(br_gpu, 1) == (87, 2), "a failed request touched the fan"
        snapshot = read_state(br_state)
        assert snapshot["manual"]["requested"] is False, snapshot["manual"]
    finally:
        stop_monitor(process)

    # Self-test tachometer polling during the bounded hold: a fan that spins
    # up slowly still verifies, and a spin-up the hold polling never saw can
    # never be claimed at the hold end.
    rt_dir = base / "review-selftest-slow-spinup"
    rt_hwmon, rt_gpu = v483_gpu(rt_dir)
    # Start at 0 RPM: the fixture fan spins up only after the hold began,
    # then stops reporting before the hold ends. Only polling during the
    # hold can verify this spin-up honestly.
    (rt_gpu / "fan1_input").write_text("0\n")
    rt_state = rt_dir / "state"
    write_v483_config(rt_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (rt_dir / "backends.json").write_text(json.dumps(running_backends()))
    rt_env = {"AWTARCHY_THERMAL_HWMON_ROOT": rt_hwmon,
              "THERMAL_BACKEND_FIXTURE": rt_dir / "backends.json"}
    process = start_monitor(rt_state, launcher_stub, env=rt_env)

    def slow_spinup():
        raised = wait_until(lambda: read_fan(rt_gpu, 1) == (255, 1), timeout=30)
        if not raised:
            return
        time.sleep(3)
        (rt_gpu / "fan1_input").write_text("1200\n")
        time.sleep(3)
        (rt_gpu / "fan1_input").write_text("0\n")

    spinner = threading.Thread(target=slow_spinup, daemon=True)
    spinner.start()
    try:
        assert wait_until(lambda: (rt_state / "monitor.pid").exists(), timeout=10)
        (rt_state / "fan-selftest.json").write_text(json.dumps(
            {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
        done = wait_until(
            lambda: (read_state(rt_state) or {}).get("selftest", {}).get("status")
            in ("passed", "failed", "interrupted"), timeout=60)
        assert done, "the self-test never finished"
        snapshot = read_state(rt_state)
        assert snapshot["selftest"]["status"] == "passed", snapshot["selftest"]
        # The mid-hold spin-up was seen by the hold polling even though the
        # hold-end sample read 0 RPM.
        assert snapshot["selftest"]["rpm_verified"] is True, snapshot["selftest"]
        # Restoration returns the channel to firmware control (enable=2)
        # without rewriting PWM, matching the documented restore protocol.
        assert read_fan(rt_gpu, 1) == (255, 2), "the self-test did not restore the fan"
    finally:
        spinner.join(timeout=15)
        stop_monitor(process)

    # A fan that never spins up during the hold is never claimed as verified:
    # the unverified RPM is reported honestly instead of a spin-up claim.
    nr_dir = base / "review-selftest-no-spinup"
    nr_hwmon, nr_gpu = v483_gpu(nr_dir)
    (nr_gpu / "fan1_input").write_text("0\n")
    nr_state = nr_dir / "state"
    write_v483_config(nr_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                       "debounce_samples": 2, "interval_seconds": 2}, "ai-only")
    (nr_dir / "backends.json").write_text(json.dumps(running_backends()))
    nr_env = {"AWTARCHY_THERMAL_HWMON_ROOT": nr_hwmon,
              "THERMAL_BACKEND_FIXTURE": nr_dir / "backends.json"}
    process = start_monitor(nr_state, launcher_stub, env=nr_env)
    try:
        assert wait_until(lambda: (nr_state / "monitor.pid").exists(), timeout=10)
        (nr_state / "fan-selftest.json").write_text(json.dumps(
            {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
        done = wait_until(
            lambda: (read_state(nr_state) or {}).get("selftest", {}).get("status")
            == "passed", timeout=60)
        assert done, "the self-test never finished"
        snapshot = read_state(nr_state)
        assert snapshot["selftest"]["rpm_verified"] is False, snapshot["selftest"]
        assert any("no tachometer RPM could be verified" in detail
                   for detail in snapshot["selftest"]["details"]), snapshot["selftest"]
        assert read_fan(nr_gpu, 1) == (255, 2)
    finally:
        stop_monitor(process)

    # General-mode release verification must cover every sensor that reported
    # a hardware limit when the hold began. A sensor that becomes unreadable
    # or stops reporting a limit blocks the release (fail closed) instead of
    # silently releasing on the surviving sensors.
    rv_dir = base / "review-release-verification"
    rv_gpu = make_gpu(rv_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000},
                             2: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    rv_state = rv_dir / "state"
    rv_policy = {"warn_offset": 15, "intervene_offset": 5, "critical_margin": 5,
                 "release_margin": 8, "cooldown_seconds": 3,
                 "debounce_samples": 2, "interval_seconds": 2}
    write_v483_config(rv_state, True, ["hwmon0"], rv_policy, "any")
    (rv_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    rv_env = {"AWTARCHY_THERMAL_HWMON_ROOT": rv_dir / "hwmon",
              "THERMAL_BACKEND_FIXTURE": rv_dir / "backends.json"}
    set_temp(rv_gpu, 1, 96000)
    set_temp(rv_gpu, 2, 96000)
    process = start_monitor(rv_state, launcher_stub, env=rv_env)
    try:
        # Both limited sensors trigger the hold in general mode.
        assert wait_until(lambda: read_fan(rv_gpu, 1) == (255, 1), timeout=25), \
            "general protection did not latch"
        snapshot = read_state(rv_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert entry.get("sources") == ["auto"], entry
        # Cooling below the release threshold must not release while one of
        # the latched sensors is unreadable: the release cannot be verified.
        (rv_gpu / "temp2_input").write_text("not-a-temperature\n")
        set_temp(rv_gpu, 1, 80000)
        time.sleep(7)
        assert read_fan(rv_gpu, 1) == (255, 1), \
            "released with an unreadable latched sensor"
        snapshot = read_state(rv_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert any("a sensor temperature is unavailable" in warning
                   for warning in entry["warnings"]), entry["warnings"]
        records = [item for item in snapshot["intervention"]["channels"]
                   if item.get("status") == "latched"]
        assert records, "the latched record disappeared during the blocked release"
        # Restoring the sensor's readability lets the verified cooldown run.
        set_temp(rv_gpu, 2, 80000)
        released = wait_until(lambda: read_fan(rv_gpu, 1) == (255, 2), timeout=25)
        assert released, "the release never happened after the sensor returned"
        # A latched sensor that stops reporting a hardware limit blocks the
        # release the same way.
        set_temp(rv_gpu, 1, 96000)
        set_temp(rv_gpu, 2, 96000)
        assert wait_until(lambda: read_fan(rv_gpu, 1) == (255, 1), timeout=25), \
            "the hold never re-latched"
        (rv_gpu / "temp2_crit").unlink()
        set_temp(rv_gpu, 1, 80000)
        set_temp(rv_gpu, 2, 80000)
        time.sleep(7)
        assert read_fan(rv_gpu, 1) == (255, 1), \
            "released with a latched sensor that lost its hardware limit"
        snapshot = read_state(rv_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert any("no longer report a verifiable limit" in warning
                   for warning in entry["warnings"]), entry["warnings"]
        # Restoring the limit lets the verified cooldown release the hold.
        (rv_gpu / "temp2_crit").write_text("100000\n")
        released = wait_until(lambda: read_fan(rv_gpu, 1) == (255, 2), timeout=25)
        assert released, "the release never happened after the limit returned"
        # A latched sensor that disappears entirely (its input file is gone)
        # blocks the release the same way and reports it honestly.
        set_temp(rv_gpu, 1, 96000)
        set_temp(rv_gpu, 2, 96000)
        assert wait_until(lambda: read_fan(rv_gpu, 1) == (255, 1), timeout=25), \
            "the hold never re-latched"
        (rv_gpu / "temp2_input").unlink()
        set_temp(rv_gpu, 1, 80000)
        time.sleep(7)
        assert read_fan(rv_gpu, 1) == (255, 1), \
            "released with a disappeared latched sensor"
        snapshot = read_state(rv_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert any("no longer report a verifiable limit or temperature" in warning
                   for warning in entry["warnings"]), entry["warnings"]
        # Restoring the sensor lets the verified cooldown release the hold.
        (rv_gpu / "temp2_input").write_text("80000\n")
        released = wait_until(lambda: read_fan(rv_gpu, 1) == (255, 2), timeout=25)
        assert released, "the release never happened after the sensor returned"
    finally:
        stop_monitor(process)

    # A sensor that never reported a hardware limit does not block the
    # release: verification covers the sensors the hold was triggered on.
    rl_dir = base / "review-release-unlimited-sensor"
    rl_gpu = make_gpu(rl_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000},
                             2: {"input": 50000}},
                      fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    rl_state = rl_dir / "state"
    write_v483_config(rl_state, True, ["hwmon0"], dict(rv_policy), "any")
    (rl_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    rl_env = {"AWTARCHY_THERMAL_HWMON_ROOT": rl_dir / "hwmon",
              "THERMAL_BACKEND_FIXTURE": rl_dir / "backends.json"}
    set_temp(rl_gpu, 1, 96000)
    process = start_monitor(rl_state, launcher_stub, env=rl_env)
    try:
        assert wait_until(lambda: read_fan(rl_gpu, 1) == (255, 1), timeout=25), \
            "general protection did not latch on the limited sensor"
        set_temp(rl_gpu, 1, 80000)
        released = wait_until(lambda: read_fan(rl_gpu, 1) == (255, 2), timeout=25)
        assert released, "the unlimited sensor blocked a verified release"
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # Round 2 review regression coverage (candidate 8c54c416):
    # live-evidence gating of stale-boot settlement, boot-scoped
    # external-ownership reconciliation with terminal manual-request
    # states, latch-sensor identity preservation across automatic
    # acquisition, and the no_record/stale_hold_present adapter protocol.
    # ------------------------------------------------------------------

    # --- Finding 1 (helper): a stale entry is classified against verified
    # live evidence. It is never silently abandoned, re-journaled as the
    # original, or settled without evidence.
    r2_dir = base / "review2-stale-hold"
    r2_pci = r2_dir / "pci" / "card0" / "0000:03:00.0"
    r2_pci.mkdir(parents=True)
    r2_gpu = make_gpu(r2_dir / "hwmon", "hwmon0", "amdgpu",
                      temps={1: {"input": 50000, "crit": 100000}},
                      fans={1: {"pwm": 255, "enable": 1, "max": 255, "rpm": 2000}},
                      device_target=r2_pci)
    r2_helper, r2_mod = load_helper_module(r2_dir)
    r2_journal = r2_dir / "recovery-journal"
    r2_journal.mkdir()
    r2_auth = r2_dir / "auth"
    write_auth_record(r2_auth, {"0000:03:00.0": [1]})
    r2_stale_entry = {
        "pci": "0000:03:00.0", "channel": 1, "directory": str(r2_gpu),
        "original_pwm": 0, "original_enable": 2, "target_pwm": 255,
        "status": "owned", "boot": dead_boot, "since": 1}

    # A still-present dead-boot hold: neither write_max nor restore_channel
    # overwrites it, abandons it, or re-journeys it as the original.
    r2_mod.save_journal(str(r2_journal), [dict(r2_stale_entry)])
    result = r2_mod.write_max(str(r2_gpu), 1, "0000:03:00.0",
                              str(r2_journal), str(r2_auth))
    assert result.get("ok") is False, result
    assert result.get("stale_hold_present") is True, result
    assert read_fan(r2_gpu, 1) == (255, 1), read_fan(r2_gpu, 1)
    entries, error = r2_mod.load_journal(str(r2_journal))
    assert not error and len(entries) == 1, entries
    assert entries[0]["status"] == "owned" and entries[0]["boot"] == dead_boot, entries
    assert (entries[0]["original_pwm"], entries[0]["original_enable"]) == (0, 2), entries

    result = r2_mod.restore_channel(str(r2_gpu), 1, "0000:03:00.0",
                                    str(r2_journal), str(r2_auth))
    assert result.get("ok") is False, result
    assert result.get("stale_hold_present") is True, result
    assert read_fan(r2_gpu, 1) == (255, 1), read_fan(r2_gpu, 1)
    entries, error = r2_mod.load_journal(str(r2_journal))
    assert not error and entries[0]["status"] == "owned", entries

    # Unreadable sysfs settles nothing: the record is preserved and no
    # history is marked settled.
    (r2_gpu / "pwm1").write_text("not-a-number\n")
    result = r2_mod.restore_channel(str(r2_gpu), 1, "0000:03:00.0",
                                    str(r2_journal), str(r2_auth))
    assert result.get("ok") is False, result
    assert result.get("stale_hold_present") is not True, result
    assert result.get("superseded") is not True, result
    entries, error = r2_mod.load_journal(str(r2_journal))
    assert not error and entries[0]["status"] == "owned", entries
    assert entries[0]["boot"] == dead_boot, entries
    result = r2_mod.write_max(str(r2_gpu), 1, "0000:03:00.0",
                              str(r2_journal), str(r2_auth))
    assert result.get("ok") is False, result
    entries, error = r2_mod.load_journal(str(r2_journal))
    assert not error and entries[0]["status"] == "owned", entries
    (r2_gpu / "pwm1").write_text("255\n")

    # Recognized external control: the stale record is released without
    # overwriting, fighting or re-acquiring the external change.
    set_fan(r2_gpu, 1, 100, 1)
    result = r2_mod.write_max(str(r2_gpu), 1, "0000:03:00.0",
                              str(r2_journal), str(r2_auth))
    assert result.get("ok") is False and result.get("released") is True, result
    assert read_fan(r2_gpu, 1) == (100, 1), "external fan control was overwritten"
    entries, error = r2_mod.load_journal(str(r2_journal))
    assert not error and entries[0]["status"] == "released", entries

    # --- Finding 1 (monitor/adapter): a privileged dead-boot record whose
    # partial-write fingerprint is still live is preserved through the real
    # adapter (fake sudo -> real helper module), never overwritten.
    r2m_dir = base / "review2-stale-hold-adapter"
    r2m_pci = r2m_dir / "pci" / "card0" / "0000:03:00.0"
    r2m_pci.mkdir(parents=True)
    r2m_gpu = make_gpu(r2m_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 87, "enable": 1, "max": 255, "rpm": 900}},
                       device_target=r2m_pci)
    (r2m_gpu / "pwm1").chmod(0o444)
    (r2m_gpu / "pwm1_enable").chmod(0o444)
    r2m_helper, r2m_mod = load_helper_module(r2m_dir)
    r2m_journal = r2m_dir / "recovery-journal"
    r2m_journal.mkdir()
    r2m_auth = r2m_dir / "auth"
    write_auth_record(r2m_auth, {"0000:03:00.0": [1]})
    r2m_mod.save_journal(str(r2m_journal), [
        {"pci": "0000:03:00.0", "channel": 1, "directory": str(r2m_gpu),
         "original_pwm": 87, "original_enable": 2, "target_pwm": 255,
         "status": "owned", "boot": dead_boot, "since": 1},
    ])
    r2m_bins = privileged_sudo(r2m_dir / "bin", r2m_dir, r2m_helper,
                               r2m_journal, r2m_auth, r2m_dir / "sudo.log")
    r2m_state = r2m_dir / "state"
    write_v483_config(r2m_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r2m_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r2m_state.mkdir(parents=True, exist_ok=True)
    (r2m_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(r2m_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    r2m_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2m_dir / "hwmon",
               "PATH": str(r2m_bins) + ":" + os.environ["PATH"],
               "THERMAL_BACKEND_FIXTURE": r2m_dir / "backends.json"}
    process = start_monitor(r2m_state, launcher_stub, env=r2m_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(r2m_state)
    assert records and all(item.get("status") == "unresolved"
                           for item in records), records
    assert read_fan(r2m_gpu, 1) == (87, 1), "the still-present hold was overwritten"
    entries, error = r2m_mod.load_journal(str(r2m_journal))
    assert not error and len(entries) == 1, entries
    assert entries[0]["status"] == "owned" and entries[0]["boot"] == dead_boot, entries
    snapshot = read_state(r2m_state)
    assert any("still physically present" in note
               for note in snapshot.get("notes", [])), snapshot.get("notes")

    # --- Finding 4: the no_record protocol response is propagated by the
    # real fan_apply adapter, and settles a dead-boot record only when live
    # evidence verifies the hold is gone.
    r2a_dir = base / "review2-no-record-adapter"
    r2a_pci = r2a_dir / "pci" / "card0" / "0000:03:00.0"
    r2a_pci.mkdir(parents=True)
    r2a_gpu = make_gpu(r2a_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0}},
                       device_target=r2a_pci)
    (r2a_gpu / "pwm1").chmod(0o444)
    (r2a_gpu / "pwm1_enable").chmod(0o444)
    r2a_helper, _ = load_helper_module(r2a_dir)
    r2a_journal = r2a_dir / "recovery-journal"
    r2a_journal.mkdir()
    r2a_auth = r2a_dir / "auth"
    write_auth_record(r2a_auth, {"0000:03:00.0": [1]})
    r2a_bins = privileged_sudo(r2a_dir / "bin", r2a_dir, r2a_helper,
                               r2a_journal, r2a_auth, r2a_dir / "sudo.log")
    # The reviewer's exact repro: the real fan_apply through fake sudo must
    # propagate the structured no_record flag instead of dropping it.
    import types
    saved_env = os.environ.copy()
    saved_argv = sys.argv
    try:
        os.environ["AWTARCHY_THERMAL_HWMON_ROOT"] = str(r2a_dir / "hwmon")
        os.environ["AWTARCHY_THERMAL_FAN_HELPER"] = str(r2a_helper)
        os.environ["PATH"] = str(r2a_bins) + ":" + os.environ["PATH"]
        adapter = types.ModuleType("awtarchy_thermal_adapter_fixture")
        sys.argv = ["awtarchy", str(r2a_dir / "state"),
                    str(launcher_stub), "status"]
        exec(compile(SOURCE, "AWTARCHY_THERMAL_PY", "exec"), adapter.__dict__)
        adapter.hwmon_root()
        result = adapter.fan_apply("restore", str(r2a_gpu), 1,
                                   "0000:03:00.0", (87, 2))
    finally:
        sys.argv = saved_argv
        os.environ.clear()
        os.environ.update(saved_env)
    assert result.get("ok") is False, result
    assert result.get("no_record") is True, result
    assert "no recorded intervention" in result.get("error", ""), result

    # Monitor level: a dead-boot record with no journal entry behind it
    # settles as superseded only after a live re-check verifies the hold is
    # gone (channel under firmware control here).
    r2n_dir = base / "review2-no-record-settle"
    r2n_pci = r2n_dir / "pci" / "card0" / "0000:03:00.0"
    r2n_pci.mkdir(parents=True)
    r2n_gpu = make_gpu(r2n_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0}},
                       device_target=r2n_pci)
    (r2n_gpu / "pwm1").chmod(0o444)
    (r2n_gpu / "pwm1_enable").chmod(0o444)
    r2n_helper, _ = load_helper_module(r2n_dir)
    r2n_journal = r2n_dir / "recovery-journal"
    r2n_journal.mkdir()  # empty: no journal entry behind the user record
    r2n_auth = r2n_dir / "auth"
    write_auth_record(r2n_auth, {"0000:03:00.0": [1]})
    r2n_bins = privileged_sudo(r2n_dir / "bin", r2n_dir, r2n_helper,
                               r2n_journal, r2n_auth, r2n_dir / "sudo.log")
    r2n_state = r2n_dir / "state"
    write_v483_config(r2n_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r2n_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r2n_state.mkdir(parents=True, exist_ok=True)
    (r2n_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(r2n_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    r2n_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2n_dir / "hwmon",
               "PATH": str(r2n_bins) + ":" + os.environ["PATH"],
               "THERMAL_BACKEND_FIXTURE": r2n_dir / "backends.json"}
    process = start_monitor(r2n_state, launcher_stub, env=r2n_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(r2n_state)
    assert records and all(item.get("status") == "superseded"
                           for item in records), records
    assert read_fan(r2n_gpu, 1) == (0, 2), "the settlement touched the fan"
    snapshot = read_state(r2n_state)
    assert any("no longer held" in note for note in snapshot.get("notes", [])), \
        snapshot.get("notes")

    # The same missing journal entry never settles a record whose partial
    # fingerprint is still live: the record is preserved for review.
    r2p_dir = base / "review2-no-record-preserve"
    r2p_pci = r2p_dir / "pci" / "card0" / "0000:03:00.0"
    r2p_pci.mkdir(parents=True)
    r2p_gpu = make_gpu(r2p_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 87, "enable": 1, "max": 255, "rpm": 900}},
                       device_target=r2p_pci)
    (r2p_gpu / "pwm1").chmod(0o444)
    (r2p_gpu / "pwm1_enable").chmod(0o444)
    r2p_helper, _ = load_helper_module(r2p_dir)
    r2p_journal = r2p_dir / "recovery-journal"
    r2p_journal.mkdir()
    r2p_auth = r2p_dir / "auth"
    write_auth_record(r2p_auth, {"0000:03:00.0": [1]})
    r2p_bins = privileged_sudo(r2p_dir / "bin", r2p_dir, r2p_helper,
                               r2p_journal, r2p_auth, r2p_dir / "sudo.log")
    r2p_state = r2p_dir / "state"
    write_v483_config(r2p_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r2p_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r2p_state.mkdir(parents=True, exist_ok=True)
    (r2p_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(r2p_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    r2p_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2p_dir / "hwmon",
               "PATH": str(r2p_bins) + ":" + os.environ["PATH"],
               "THERMAL_BACKEND_FIXTURE": r2p_dir / "backends.json"}
    process = start_monitor(r2p_state, launcher_stub, env=r2p_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(r2p_state)
    assert records and all(item.get("status") == "unresolved"
                           for item in records), records
    assert read_fan(r2p_gpu, 1) == (87, 1), "the preserved record touched the fan"
    snapshot = read_state(r2p_state)
    assert any("could not verify that the hold is gone" in note
               for note in snapshot.get("notes", [])), snapshot.get("notes")

    # --- Finding 2: persisted external-ownership markers are reconciled
    # with boot-scoped/live evidence at monitor start, and a manual request
    # blocked by external ownership reaches a terminal actionable state.
    r2e_dir = base / "review2-stale-external-marker"
    r2e_pci = r2e_dir / "pci" / "card0" / "0000:03:00.0"
    r2e_pci.mkdir(parents=True)
    r2e_gpu = make_gpu(r2e_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0}},
                       device_target=r2e_pci)
    r2e_state = r2e_dir / "state"
    write_v483_config(r2e_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r2e_dir / "backends.json").write_text(json.dumps(running_backends()))
    r2e_state.mkdir(parents=True, exist_ok=True)
    # The reviewer's repro: a persisted prior-boot external marker (legacy
    # untagged, timestamp predating the current boot), live automatic
    # control, and a fresh current-boot manual request. The marker cannot
    # survive the restart that returned the channel to firmware control.
    (r2e_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "external_ownership": {"0000:03:00.0": {"channels": [1], "since": 1}},
    }))
    (r2e_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    r2e_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2e_dir / "hwmon",
               "THERMAL_BACKEND_FIXTURE": r2e_dir / "backends.json"}
    process = start_monitor(r2e_state, launcher_stub, env=r2e_env)
    try:
        latched_ok = wait_until(lambda: fan_latch_confirmed(r2e_state, r2e_gpu, [1]),
                                timeout=45)
        assert latched_ok, "a stale external marker blocked a fresh manual request"
        request = json.loads((r2e_state / "manual-max.json").read_text())
        assert request.get("requested") is True, request
        snapshot = read_state(r2e_state)
        assert not snapshot.get("external_ownership"), \
            snapshot.get("external_ownership")
        assert any("stale external-ownership marker" in note
                   for note in snapshot.get("notes", [])), snapshot.get("notes")
    finally:
        stop_monitor(process)

    # A legacy marker whose timestamp cannot prove its age is still dropped
    # when live fan state shows driver/firmware control.
    r2f_dir = base / "review2-live-disproven-marker"
    r2f_pci = r2f_dir / "pci" / "card0" / "0000:03:00.0"
    r2f_pci.mkdir(parents=True)
    r2f_gpu = make_gpu(r2f_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0}},
                       device_target=r2f_pci)
    r2f_state = r2f_dir / "state"
    write_v483_config(r2f_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r2f_dir / "backends.json").write_text(json.dumps(running_backends()))
    r2f_state.mkdir(parents=True, exist_ok=True)
    (r2f_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "external_ownership": {"0000:03:00.0": {
            "channels": [1], "since": int(time.time())}},
    }))
    (r2f_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    r2f_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2f_dir / "hwmon",
               "THERMAL_BACKEND_FIXTURE": r2f_dir / "backends.json"}
    process = start_monitor(r2f_state, launcher_stub, env=r2f_env)
    try:
        latched_ok = wait_until(lambda: fan_latch_confirmed(r2f_state, r2f_gpu, [1]),
                                timeout=45)
        assert latched_ok, "a live-disproven external marker blocked acquisition"
    finally:
        stop_monitor(process)

    # A genuine current-boot external marker is preserved, and the manual
    # request blocked by it is cancelled with an honest terminal reason
    # instead of remaining pending ("applying") forever.
    r2g_dir = base / "review2-genuine-external-marker"
    r2g_pci = r2g_dir / "pci" / "card0" / "0000:03:00.0"
    r2g_pci.mkdir(parents=True)
    r2g_gpu = make_gpu(r2g_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 50000, "crit": 100000}},
                       fans={1: {"pwm": 100, "enable": 1, "max": 255, "rpm": 1100}},
                       device_target=r2g_pci)
    r2g_state = r2g_dir / "state"
    write_v483_config(r2g_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r2g_dir / "backends.json").write_text(json.dumps(running_backends()))
    r2g_state.mkdir(parents=True, exist_ok=True)
    (r2g_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "external_ownership": {"0000:03:00.0": {
            "channels": [1], "since": int(time.time()),
            "boot": current_boot()}},
    }))
    (r2g_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    r2g_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2g_dir / "hwmon",
               "THERMAL_BACKEND_FIXTURE": r2g_dir / "backends.json"}
    process = start_monitor(r2g_state, launcher_stub, env=r2g_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    request = json.loads((r2g_state / "manual-max.json").read_text())
    assert request.get("requested") is False, \
        "an externally blocked manual request stayed pending forever"
    assert read_fan(r2g_gpu, 1) == (100, 1), "external fan control was fought"
    snapshot = read_state(r2g_state)
    assert snapshot.get("manual", {}).get("requested") is False, snapshot.get("manual")
    assert snapshot.get("external_ownership", {}).get("0000:03:00.0", {}).get("channels") == [1], \
        snapshot.get("external_ownership")
    assert any("all fan channels are externally owned" in note
               and "cancelled" in note
               for note in snapshot.get("notes", [])), snapshot.get("notes")

    # --- Finding 3: a hardware-limited sensor that appears during an
    # existing manual hold (before automatic ownership joins) stays part of
    # release verification for the lifetime of the hold.
    r2s_dir = base / "review2-late-limited-sensor"
    r2s_gpu = make_gpu(r2s_dir / "hwmon", "hwmon0", "amdgpu",
                       temps={1: {"input": 32000, "crit": 100000}},
                       fans={1: {"pwm": 87, "enable": 2, "max": 255, "rpm": 1000}})
    r2s_state = r2s_dir / "state"
    r2s_policy = {"warn_offset": 15, "intervene_offset": 5,
                  "critical_margin": 5, "release_margin": 8,
                  "cooldown_seconds": 3, "debounce_samples": 2,
                  "interval_seconds": 2}
    write_v483_config(r2s_state, True, ["hwmon0"], r2s_policy, "any")
    (r2s_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r2s_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r2s_dir / "hwmon",
               "THERMAL_BACKEND_FIXTURE": r2s_dir / "backends.json"}
    # Manual maximum begins with only cool sensor 1.
    (r2s_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    process = start_monitor(r2s_state, launcher_stub, env=r2s_env)
    try:
        assert wait_until(lambda: read_fan(r2s_gpu, 1) == (255, 1), timeout=25), \
            "manual maximum did not latch"

        def sources_now():
            snapshot = read_state(r2s_state) or {}
            entries = snapshot.get("gpus") or []
            if not entries:
                return []
            return entries[0].get("sources") or []

        # A hardware-limited sensor appears hot while the manual hold is
        # active; automatic ownership joins alongside it.
        (r2s_gpu / "temp2_crit").write_text("100000\n")
        set_temp(r2s_gpu, 2, 96000)
        assert wait_until(lambda: "auto" in sources_now(), timeout=25), \
            "automatic ownership never joined the manual hold"
        # Turn the manual request off; automatic protection keeps holding.
        (r2s_state / "manual-max.json").write_text(json.dumps(
            {"requested": False, "boot": current_boot(),
             "updated": int(time.time())}))
        time.sleep(3)
        # Sensor 2's input is removed: the sensor disappears from detection
        # entirely. Its identity was acquired during the hold and must not
        # be forgotten by release verification.
        (r2s_gpu / "temp2_input").unlink()
        (r2s_gpu / "temp2_crit").unlink()
        time.sleep(8)
        assert read_fan(r2s_gpu, 1) == (255, 1), \
            "released while a hardware-limited sensor acquired during the hold was gone"
        snapshot = read_state(r2s_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert any("no longer report a verifiable limit" in warning
                   for warning in entry["warnings"]), entry["warnings"]
        records = [item for item in snapshot["intervention"]["channels"]
                   if item.get("status") == "latched"]
        assert records, "the latched record disappeared during the blocked release"
        # Successful recovery after the sensor returns: the verified
        # cooldown runs again and releases the hold. Returning to automatic
        # control switches to firmware control and leaves PWM under firmware
        # control (no PWM write), so the channel settles at enable=2 with the
        # recorded original preserved in the recovery record, not re-written.
        (r2s_gpu / "temp2_crit").write_text("100000\n")
        set_temp(r2s_gpu, 2, 40000)
        released = wait_until(lambda: read_fan(r2s_gpu, 1) == (255, 2), timeout=25)
        assert released, "the release never recovered after the sensor returned"
        snapshot = read_state(r2s_state)
        entry = [item for item in snapshot["gpus"] if item["id"] == "hwmon0"][0]
        assert not entry.get("sources"), entry.get("sources")
    finally:
        stop_monitor(process)

    # ------------------------------------------------------------------
    # Round 3 review regression coverage (candidate abdbb61e):
    # readback-latch gating on authoritative outcomes, per-channel
    # recovery-record retention across acquisition, verified-evidence
    # dead-boot settlement on the unprivileged path, and live-evidence-only
    # external-marker reconciliation with per-channel partial resets.
    # ------------------------------------------------------------------

    # --- Finding 1 + Round 4 follow-up (monitor/adapter/helper): a
    # stale_hold_present refusal during acquisition is never latched as a new
    # hold even though the live PWM already equals the target, and a later
    # successful acquisition hydrates the user-side record from the
    # authoritative helper response instead of carrying provisional observed
    # originals into the new hold. Root-only stale record, missing user
    # record, existing full fingerprint (255, 1). Extends through a firmware
    # reset, successful re-acquisition, user-state synchronization,
    # release/settlement and a normal same-boot acquisition.
    r3f1_dir = base / "review3-stale-hold-no-latch"
    r3f1_pci = r3f1_dir / "pci" / "card0" / "0000:03:00.0"
    r3f1_pci.mkdir(parents=True)
    r3f1_gpu = make_gpu(r3f1_dir / "hwmon", "hwmon0", "amdgpu",
                        temps={1: {"input": 50000, "crit": 100000}},
                        fans={1: {"pwm": 255, "enable": 1, "max": 255, "rpm": 2000}},
                        device_target=r3f1_pci)
    (r3f1_gpu / "pwm1").chmod(0o444)
    (r3f1_gpu / "pwm1_enable").chmod(0o444)
    r3f1_helper, r3f1_mod = load_helper_module(r3f1_dir)
    r3f1_journal = r3f1_dir / "recovery-journal"
    r3f1_journal.mkdir()
    r3f1_auth = r3f1_dir / "auth"
    write_auth_record(r3f1_auth, {"0000:03:00.0": [1]})
    # Previous-boot record: originals mode 2 / PWM 60, target 255.
    r3f1_mod.save_journal(str(r3f1_journal), [
        {"pci": "0000:03:00.0", "channel": 1, "directory": str(r3f1_gpu),
         "original_pwm": 60, "original_enable": 2, "target_pwm": 255,
         "status": "owned", "boot": dead_boot, "since": 1},
    ])
    r3f1_bins = privileged_sudo(r3f1_dir / "bin", r3f1_dir, r3f1_helper,
                                r3f1_journal, r3f1_auth, r3f1_dir / "sudo.log")
    r3f1_state = r3f1_dir / "state"
    write_v483_config(r3f1_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r3f1_dir / "backends.json").write_text(json.dumps(running_backends()))
    r3f1_state.mkdir(parents=True, exist_ok=True)
    # No user-side intervention record: the monitor must attempt a fresh
    # acquisition, which the authoritative journal refuses because the
    # previous boot's hold is still physically present.
    (r3f1_state / "state.json").write_text(json.dumps({"schema": 2}))
    (r3f1_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    r3f1_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r3f1_dir / "hwmon",
                "PATH": str(r3f1_bins) + ":" + os.environ["PATH"],
                "THERMAL_BACKEND_FIXTURE": r3f1_dir / "backends.json"}

    def r3f1_latched():
        for item in intervention_channels(r3f1_state):
            if item.get("status") == "latched" and "cooling_verified" in item:
                return item
        return None

    def r3f1_settled():
        items = intervention_channels(r3f1_state)
        return items and all(item.get("status") not in (None, "latched", "unresolved")
                             for item in items)

    process = start_monitor(r3f1_state, launcher_stub, env=r3f1_env,
                            extra=("--max-cycles", "20"))
    try:
        # Phase A: the refusal is reported honestly and never claimed as a new
        # hold. The provisional record keeps the observed pre-write state, but
        # it is not verified ownership and the root journal is untouched.
        refusal = wait_until(lambda: next(
            (item for item in intervention_channels(r3f1_state)
             if item.get("status") == "unresolved"), None), timeout=30)
        assert refusal, "the stale-hold refusal never produced a record"
        assert (refusal.get("original_pwm"), refusal.get("original_enable")) == (255, 1), refusal
        assert read_fan(r3f1_gpu, 1) == (255, 1), "the refused acquisition touched the fan"
        entries, error = r3f1_mod.load_journal(str(r3f1_journal))
        assert not error and len(entries) == 1, entries
        assert entries[0]["status"] == "owned" and entries[0]["boot"] == dead_boot, entries
        assert (entries[0]["original_pwm"], entries[0]["original_enable"]) == (60, 2), entries
        snapshot = read_state(r3f1_state)
        assert any("still physically present" in note
                   for note in snapshot.get("notes", [])), snapshot.get("notes")

        # Phase B: a verified firmware reset returns the channel to mode 2 at
        # PWM 60. The next manual retry supersedes the dead-boot record and
        # re-acquires; the monitor must hydrate the record from the
        # authoritative response (originals 2/60), not the provisional
        # (1/255) carry-forward. The fixture fan files are read-only to force
        # the privileged helper path, so briefly make them writable to
        # simulate the firmware reset, then restore the read-only state.
        (r3f1_gpu / "pwm1").chmod(0o644)
        (r3f1_gpu / "pwm1_enable").chmod(0o644)
        set_fan(r3f1_gpu, 1, 60, 2)
        (r3f1_gpu / "pwm1").chmod(0o444)
        (r3f1_gpu / "pwm1_enable").chmod(0o444)
        acquired = wait_until(
            lambda: r3f1_latched() if any(
                "was superseded" in note
                for note in ((read_state(r3f1_state) or {}).get("notes") or [])
            ) else None, timeout=30)
        assert acquired, "the re-acquisition never latched with a superseded note"
        assert (acquired.get("original_pwm"), acquired.get("original_enable")) == (60, 2), \
            "the latched record kept provisional originals: %r" % (acquired,)
        assert acquired.get("target_pwm") == 255, acquired
        assert read_fan(r3f1_gpu, 1) == (255, 1), "the acquired channel is not held"

        # Phase C: end the manual request. The release restores from the
        # authoritative journal and settles without a false readback failure:
        # physical mode 2, no pending record, no external marker.
        (r3f1_state / "manual-max.json").write_text(json.dumps(
            {"requested": False, "boot": current_boot(), "updated": int(time.time())}))
        assert wait_until(r3f1_settled, timeout=30), intervention_channels(r3f1_state)
        records = intervention_channels(r3f1_state)
        assert all(item.get("status") == "restored" for item in records), records
        assert all((item.get("original_pwm"), item.get("original_enable")) == (60, 2)
                   for item in records), records
        assert read_fan(r3f1_gpu, 1) == (255, 2), \
            "the channel is not under firmware control after settlement"
        final = read_state(r3f1_state) or {}
        assert not (final.get("external_ownership") or {}), final.get("external_ownership")
        entries, error = r3f1_mod.load_journal(str(r3f1_journal))
        assert not error and len(entries) == 1, entries
        assert entries[0]["status"] == "restored", entries

        # Phase D: a normal same-boot acquisition still works end to end: the
        # settled journal entry is replaced, the live originals are journaled
        # and hydrated, and the release settles cleanly.
        (r3f1_state / "manual-max.json").write_text(json.dumps(
            {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
        latched2 = wait_until(r3f1_latched, timeout=30)
        assert latched2, "the same-boot re-acquisition never latched"
        assert (latched2.get("original_pwm"), latched2.get("original_enable")) == (255, 2), \
            "the same-boot record did not carry the live originals: %r" % (latched2,)
        (r3f1_state / "manual-max.json").write_text(json.dumps(
            {"requested": False, "boot": current_boot(), "updated": int(time.time())}))
        assert wait_until(r3f1_settled, timeout=30), intervention_channels(r3f1_state)
        records = intervention_channels(r3f1_state)
        assert all(item.get("status") == "restored" for item in records), records
        assert read_fan(r3f1_gpu, 1) == (255, 2), \
            "the channel is not under firmware control after the same-boot release"
        final = read_state(r3f1_state) or {}
        assert not (final.get("external_ownership") or {}), final.get("external_ownership")
    finally:
        stop_monitor(process)

    # --- Finding 2 (monitor): acquiring one fan channel never deletes the
    # pending recovery record of another. A two-channel GPU where channel 1
    # holds a still-present previous-boot recovery record and channel 2 is
    # acquired: the skipped record survives acquisition, persistence and
    # restoration instead of being trimmed away.
    r3f2_dir = base / "review3-two-channel-retention"
    r3f2_pci = r3f2_dir / "pci" / "card0" / "0000:03:00.0"
    r3f2_pci.mkdir(parents=True)
    r3f2_gpu = make_gpu(r3f2_dir / "hwmon", "hwmon0", "amdgpu",
                        temps={1: {"input": 50000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 1, "max": 255, "rpm": 1000},
                              2: {"pwm": 90, "enable": 2, "max": 255, "rpm": 1100}},
                        device_target=r3f2_pci)
    r3f2_state = r3f2_dir / "state"
    write_v483_config(r3f2_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r3f2_dir / "backends.json").write_text(json.dumps(running_backends()))
    r3f2_state.mkdir(parents=True, exist_ok=True)
    # Channel 1 carries a pending previous-boot recovery record whose hold is
    # still present (partial fingerprint), so startup settlement preserves it
    # as unresolved. Channel 2 has no record. A manual request acquires the
    # GPU: channel 1 is skipped for review, channel 2 is acquired, and
    # channel 1's record must be retained through the whole cycle.
    (r3f2_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(r3f2_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    (r3f2_state / "manual-max.json").write_text(json.dumps(
        {"requested": True, "boot": current_boot(), "updated": int(time.time())}))
    r3f2_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r3f2_dir / "hwmon",
                "THERMAL_BACKEND_FIXTURE": r3f2_dir / "backends.json"}
    process = start_monitor(r3f2_state, launcher_stub, env=r3f2_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(r3f2_state)
    by_channel = {item.get("channel"): item for item in records}
    assert set(by_channel) == {1, 2}, records
    # Channel 1's previous-boot record was retained (not deleted by the
    # acquisition of channel 2), keeps its dead-boot identity, and its fan was
    # never touched.
    assert by_channel[1].get("boot") == dead_boot, records
    assert read_fan(r3f2_gpu, 1) == (87, 1), "the skipped channel was touched"
    # Channel 2 was acquired (write-max) and restored on monitor exit. Its
    # original control mode was automatic (enable=2), so the restore returns
    # the channel to firmware control without rewriting PWM; the value therefore
    # stays at the held maximum (255) rather than the pre-acquisition 90.
    assert by_channel[2].get("status") == "restored", records
    assert read_fan(r3f2_gpu, 2) == (255, 2), "the acquired channel was not restored"

    # --- Finding 3 (monitor/unprivileged): a dead-boot record is settled only
    # on verified live evidence. A still-present partial fingerprint is
    # preserved for review (never settled as superseded), and a verified-gone
    # channel under external control is released as external (never claimed as
    # a firmware reset that did not happen).
    r3f3_dir = base / "review3-dead-boot-partial-hold"
    r3f3_pci = r3f3_dir / "pci" / "card0" / "0000:03:00.0"
    r3f3_pci.mkdir(parents=True)
    r3f3_gpu = make_gpu(r3f3_dir / "hwmon", "hwmon0", "amdgpu",
                        temps={1: {"input": 50000, "crit": 100000}},
                        fans={1: {"pwm": 87, "enable": 1, "max": 255, "rpm": 900}},
                        device_target=r3f3_pci)
    r3f3_state = r3f3_dir / "state"
    write_v483_config(r3f3_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r3f3_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r3f3_state.mkdir(parents=True, exist_ok=True)
    # original_enable=2 with pwm=original_pwm=87 and a live enable=1 is the
    # partial-write fingerprint: the hold may still be this feature's.
    (r3f3_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(r3f3_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    r3f3_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r3f3_dir / "hwmon",
                "THERMAL_BACKEND_FIXTURE": r3f3_dir / "backends.json"}
    process = start_monitor(r3f3_state, launcher_stub, env=r3f3_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(r3f3_state)
    assert records and all(item.get("status") == "unresolved" for item in records), records
    assert read_fan(r3f3_gpu, 1) == (87, 1), "the preserved record touched the fan"
    snapshot = read_state(r3f3_state)
    assert any("could not be verified as gone" in note for note in snapshot.get("notes", [])), \
        snapshot.get("notes")
    # The startup note must not claim a settlement that did not happen.
    assert any("remain preserved for review" in note for note in snapshot.get("notes", [])), \
        snapshot.get("notes")
    assert not any("the restart already returned those fans" in note
                   for note in snapshot.get("notes", [])), snapshot.get("notes")

    # A verified-gone dead-boot channel that is under external (non-recorded)
    # control is released as external, not settled as a firmware reset.
    r3f3x_dir = base / "review3-dead-boot-external"
    r3f3x_pci = r3f3x_dir / "pci" / "card0" / "0000:03:00.0"
    r3f3x_pci.mkdir(parents=True)
    r3f3x_gpu = make_gpu(r3f3x_dir / "hwmon", "hwmon0", "amdgpu",
                         temps={1: {"input": 50000, "crit": 100000}},
                         fans={1: {"pwm": 100, "enable": 1, "max": 255, "rpm": 1100}},
                         device_target=r3f3x_pci)
    r3f3x_state = r3f3x_dir / "state"
    write_v483_config(r3f3x_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r3f3x_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r3f3x_state.mkdir(parents=True, exist_ok=True)
    (r3f3x_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "intervention": {"active": True, "channels": [
            {"pci": "0000:03:00.0", "gpu_id": "hwmon0",
             "directory": str(r3f3x_gpu), "channel": 1,
             "original_enable": 2, "original_pwm": 87, "target_pwm": 255,
             "status": "latched", "source": "manual", "boot": dead_boot,
             "since": 1},
        ]},
    }))
    r3f3x_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r3f3x_dir / "hwmon",
                 "THERMAL_BACKEND_FIXTURE": r3f3x_dir / "backends.json"}
    process = start_monitor(r3f3x_state, launcher_stub, env=r3f3x_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    records = intervention_channels(r3f3x_state)
    assert records and all(item.get("status") == "external" for item in records), records
    assert read_fan(r3f3x_gpu, 1) == (100, 1), "the external channel was fought"
    snapshot = read_state(r3f3x_state)
    assert (snapshot.get("external_ownership") or {}).get("0000:03:00.0", {}).get("channels") == [1], \
        snapshot.get("external_ownership")
    assert any("under external fan control" in note for note in snapshot.get("notes", [])), \
        snapshot.get("notes")
    assert not any("the restart already returned those fans" in note
                   for note in snapshot.get("notes", [])), snapshot.get("notes")

    # --- Finding 4 (monitor): persisted external-ownership markers are
    # reconciled against live evidence only. A prior-boot marker is retained
    # when the live fan state does not verify firmware control, and a partial
    # per-channel reset retains only the not-verifiably-reset channels.
    r3f4_dir = base / "review3-stale-tag-marker-retained"
    r3f4_pci = r3f4_dir / "pci" / "card0" / "0000:03:00.0"
    r3f4_pci.mkdir(parents=True)
    r3f4_gpu = make_gpu(r3f4_dir / "hwmon", "hwmon0", "amdgpu",
                        temps={1: {"input": 50000, "crit": 100000}},
                        fans={1: {"pwm": 100, "enable": 1, "max": 255, "rpm": 1100}},
                        device_target=r3f4_pci)
    r3f4_state = r3f4_dir / "state"
    write_v483_config(r3f4_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r3f4_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r3f4_state.mkdir(parents=True, exist_ok=True)
    # A prior-boot marker alone is not proof the fan is free: the live fan is
    # under manual control (enable=1), so the claim must be retained.
    (r3f4_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "external_ownership": {"0000:03:00.0": {
            "channels": [1], "since": 1, "boot": dead_boot}},
    }))
    r3f4_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r3f4_dir / "hwmon",
                "THERMAL_BACKEND_FIXTURE": r3f4_dir / "backends.json"}
    process = start_monitor(r3f4_state, launcher_stub, env=r3f4_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    snapshot = read_state(r3f4_state)
    assert (snapshot.get("external_ownership") or {}).get("0000:03:00.0", {}).get("channels") == [1], \
        snapshot.get("external_ownership")
    assert read_fan(r3f4_gpu, 1) == (100, 1), "the externally held fan was touched"

    # A per-channel partial reset retains only the channels that are not
    # verifiably under firmware control.
    r3f4p_dir = base / "review3-partial-marker-reset"
    r3f4p_pci = r3f4p_dir / "pci" / "card0" / "0000:03:00.0"
    r3f4p_pci.mkdir(parents=True)
    r3f4p_gpu = make_gpu(r3f4p_dir / "hwmon", "hwmon0", "amdgpu",
                         temps={1: {"input": 50000, "crit": 100000}},
                         fans={1: {"pwm": 0, "enable": 2, "max": 255, "rpm": 0},
                               2: {"pwm": 150, "enable": 1, "max": 255, "rpm": 1200}},
                         device_target=r3f4p_pci)
    r3f4p_state = r3f4p_dir / "state"
    write_v483_config(r3f4p_state, True, ["hwmon0"],
                      {"warn_offset": 15, "intervene_offset": 5,
                       "critical_margin": 5, "debounce_samples": 2,
                       "interval_seconds": 2}, "ai-only")
    (r3f4p_dir / "backends.json").write_text(json.dumps(unknown_backends()))
    r3f4p_state.mkdir(parents=True, exist_ok=True)
    (r3f4p_state / "state.json").write_text(json.dumps({
        "schema": 2,
        "external_ownership": {"0000:03:00.0": {
            "channels": [1, 2], "since": int(time.time()),
            "boot": current_boot()}},
    }))
    r3f4p_env = {"AWTARCHY_THERMAL_HWMON_ROOT": r3f4p_dir / "hwmon",
                 "THERMAL_BACKEND_FIXTURE": r3f4p_dir / "backends.json"}
    process = start_monitor(r3f4p_state, launcher_stub, env=r3f4p_env,
                            extra=("--max-cycles", "2"))
    try:
        process.wait(timeout=60)
    finally:
        stop_monitor(process)
    snapshot = read_state(r3f4p_state)
    # Channel 1 (enable=2) is verifiably free and dropped; channel 2 (enable=1)
    # is retained.
    assert (snapshot.get("external_ownership") or {}).get("0000:03:00.0", {}).get("channels") == [2], \
        snapshot.get("external_ownership")
    assert any("firmware-reset channel" in note for note in snapshot.get("notes", [])), \
        snapshot.get("notes")

print("thermal protection fixtures verified")
