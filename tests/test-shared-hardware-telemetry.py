#!/usr/bin/env python3
"""Compositor-independent Quickshell telemetry and preservation contract."""
from pathlib import Path
import hashlib
import os
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "config/awtarchy/scripts"
NAMES = (
    "cpu_temp.sh",
    "system_temperatures.sh",
    "memory_topology.sh",
    "quickshell_battery_care.sh",
    "quickshell_battery_health.sh",
)
for name in NAMES:
    backend = SHARED / name
    assert backend.is_file() and not backend.is_symlink(), name
    assert backend.read_text().startswith("#!/usr/bin/env bash"), name
    subprocess.run(["bash", "-n", str(backend)], check=True, timeout=8)
    assert (ROOT / "config/hypr/scripts" / name).is_file(), (
        "Historic Hyprland helper unexpectedly removed: " + name)
assert 'CPU_TEMP_SCRIPT="$CONFIG_HOME/awtarchy/scripts/cpu_temp.sh"' in (
    SHARED / "system_temperatures.sh").read_text()

for qml, subset in (
    ("SystemState.qml", NAMES[:3]),
    ("BatteryCareCard.qml", NAMES[3:]),
):
    source = (ROOT / "config/quickshell/awtarchy" / qml).read_text()
    for name in subset:
        assert '"/awtarchy/scripts/' + name + '"' in source
        assert '"/hypr/scripts/' + name + '"' not in source

setup = (ROOT / "compositors/sway/setup.sh").read_text()
sway = (ROOT / "compositors/sway/sync.py").read_text()
umbriel = (ROOT / "compositors/umbriel/sync.py").read_text()
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
launcher = (ROOT / "local/bin/awtarchy").read_text()
history = (ROOT / "local/share/awtarchy/quickshell-managed-history.sha256").read_text()
for name in NAMES:
    rel = ".config/awtarchy/scripts/" + name
    assert name in setup and 'config/awtarchy/scripts/$helper' in setup
    assert '"' + rel + '"' in sway and 'result[home / ".config/awtarchy/scripts" / name]' in sway
    assert 'result[home / ".config/awtarchy/scripts" / name]' in umbriel
    assert name in runtime
    assert '"' + rel + '"' in runtime, "Missing preserve-mode guard: " + name
    assert '"' + rel + '"' in launcher, "Missing menu health inventory: " + name
    assert rel in history, "Missing managed-stock history: " + name
for variable in ("helper", "shared_helper"):
    inventories = re.findall(r"(?m)^\s*for " + variable + r" in ([^;\n]+); do$", runtime)
    # Other loops use expansions or unrelated lists; identify the shared inventory.
    inventories = [entry.split() for entry in inventories if "default_applications.py" in entry.split()]
    assert len(inventories) == 1, (variable, inventories)
    assert set(NAMES) | {"default_applications.py", "default_terminal.sh", "screenshot_sound.sh"} <= set(inventories[0])

# Exercise actual shell output with a controlled sysfs and nvidia-smi.
# No host GPU or driver is required and secondary telemetry is not polled.
with tempfile.TemporaryDirectory(prefix="awtarchy-gpu-") as tmp:
    root = Path(tmp)
    hwmon = root / "hwmon"
    pci = root / "pci"
    fakebin = root / "bin"
    for folder in (hwmon, pci, fakebin):
        folder.mkdir()
    log = root / "queries"
    mock = fakebin / "nvidia-smi"
    mock.write_text("""#!/bin/sh
printf 'query\\n' >> "$QUERY_LOG"
case "$MOCK_MODE" in
  good) printf 'N/A\\n57\\n83\\n999\\n' ;;
  fractional) printf '42.43\\n42.37\\n' ;;
  mixed) printf 'N/A\\n57\\n83.99\\n999\\n150.01\\n-20.01\\n' ;;
  invalid) printf 'N/A\\nNaN\\n42.\\n.42\\n42.4junk\\n42.4.3\\n1e2\\n150.01\\n-20.01\\n999.9\\n' ;;
  boundary) printf '%s\\n' '-20.00' '150.00' ;;
  negative) printf '%s\\n' '-0.43' ;;
  fail) printf '99\\n'; exit 1 ;;
  timeout) sleep 30 ;;
esac
""")
    mock.chmod(0o755)
    env = dict(os.environ, PATH=str(fakebin) + ":/usr/bin:/bin",
               XDG_CONFIG_HOME=str(root / "config"),
               AWTARCHY_HWMON_ROOT=str(hwmon), AWTARCHY_PCI_ROOT=str(pci),
               QUERY_LOG=str(log), MOCK_MODE="good")

    def run(backend, mode="good", *args):
        return subprocess.run(["bash", str(backend), *(args or ("--primary",))],
                              env=dict(env, MOCK_MODE=mode),
                              capture_output=True, text=True, check=True, timeout=6)

    def sensor(chip, temperature):
        folder = hwmon / chip
        folder.mkdir()
        (folder / "name").write_text(chip)
        (folder / "temp1_input").write_text(str(temperature))
        return folder

    for backend in (SHARED / "system_temperatures.sh",
                    ROOT / "config/hypr/scripts/system_temperatures.sh"):
        assert hashlib.sha256(backend.read_bytes()).hexdigest() + "\t." + str(
            backend.relative_to(ROOT)) in history
        subprocess.run(["bash", "-n", str(backend)], check=True)
        log.write_text("")
        assert "GPU_TEMP 83°" in run(backend).stdout
        assert "GPU_TEMP 42°" in run(backend, "fractional").stdout
        assert "GPU_TEMP 83°" in run(backend, "mixed").stdout
        assert "GPU_TEMP N/A" in run(backend, "invalid").stdout
        assert "GPU_TEMP 150°" in run(backend, "boundary").stdout
        assert "GPU_TEMP 0°" in run(backend, "negative").stdout
        details = run(backend, "fractional", "").stdout
        assert "TEMP\tGPU\tNVIDIA\t42°" in details and "GPU_TEMP 42°" in details
        assert "GPU_TEMP N/A" in run(backend, "fail").stdout
        intel = sensor("i915", 41000)
        log.write_text("")
        assert "GPU_TEMP 41°" in run(backend).stdout
        assert log.read_text() == ""
        device = pci / "0000:01:00.0"
        (device / "power").mkdir(parents=True)
        (device / "vendor").write_text("0x10de")
        (device / "class").write_text("0x030000")
        runtime = device / "power/runtime_status"
        runtime.write_text("active")
        assert "GPU_TEMP 83°" in run(backend).stdout
        assert "TEMP\tGPU\tNVIDIA\t83°" in run(backend, "good", "").stdout
        assert "GPU_TEMP 42°" in run(backend, "fractional").stdout
        assert "GPU_TEMP 41°" in run(backend, "fail").stdout
        started = time.monotonic()
        assert "GPU_TEMP 41°" in run(backend, "timeout").stdout
        assert time.monotonic() - started < 5
        log.write_text("")
        runtime.write_text("suspended")
        assert "GPU_TEMP 41°" in run(backend).stdout
        assert log.read_text() == ""
        runtime.write_text("active")
        native = sensor("nvidia", 65000)
        assert "GPU_TEMP 65°" in run(backend).stdout
        assert log.read_text() == ""
        for folder in (native, intel):
            for child in folder.iterdir():
                child.unlink()
            folder.rmdir()
        runtime.unlink()
        (device / "power").rmdir()
        (device / "vendor").unlink()
        (device / "class").unlink()
        device.rmdir()

print("PASS: shared telemetry, mixed GPU fallback, suspended GPU, bounded failures and managed history")
