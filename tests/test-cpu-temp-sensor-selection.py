#!/usr/bin/env python3
"""Regression coverage for issue #88: cpu_temp.sh sensor selection.

When no preferred hwmon CPU chip matched, the helper fell back to the first
readable /sys/class/thermal zone and reported it as the CPU temperature.
The first zone is frequently an ACPI/EC or chassis sensor, so the Quickshell
bar could show a plausible-but-wrong value. The fallback now accepts only
thermal zones whose type verifiably identifies a CPU package/SoC sensor
(x86_pkg_temp, cpu_thermal, soc_thermal, k10temp, coretemp, zenpower);
anything else yields N/A instead of a wrong number. Test roots follow the
existing AWTARCHY_HWMON_ROOT/AWTARCHY_THERMAL_ROOT convention used by
system_temperatures.sh.
"""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "config/awtarchy/scripts/cpu_temp.sh"
LEGACY = ROOT / "config/hypr/scripts/cpu_temp.sh"

# The historic Hyprland copy must remain byte-identical to the shared helper.
assert SHARED.read_bytes() == LEGACY.read_bytes()
source = SHARED.read_text()
assert "AWTARCHY_HWMON_ROOT" in source and "AWTARCHY_THERMAL_ROOT" in source
assert "zone_is_cpu" in source
subprocess.run(["bash", "-n", str(SHARED)], check=True, timeout=8)


def chip(root: Path, name: str, readings: dict[str, int]) -> Path:
    folder = root / name
    folder.mkdir()
    (folder / "name").write_text(name + "\n")
    for index, (label, value) in enumerate(readings.items(), 1):
        (folder / f"temp{index}_input").write_text(str(value))
        if label:
            (folder / f"temp{index}_label").write_text(label + "\n")
    return folder


def zone(root: Path, index: int, zone_type: str | None, value: int) -> Path:
    folder = root / f"thermal_zone{index}"
    folder.mkdir()
    if zone_type is not None:
        (folder / "type").write_text(zone_type + "\n")
    (folder / "temp").write_text(str(value))
    return folder


def run(hwmon: Path, thermal: Path) -> str:
    result = subprocess.run(
        ["bash", str(SHARED)],
        env=dict(os.environ, LC_ALL="C",
                 AWTARCHY_HWMON_ROOT=str(hwmon),
                 AWTARCHY_THERMAL_ROOT=str(thermal)),
        capture_output=True, text=True, check=True, timeout=10)
    return result.stdout.strip()


with tempfile.TemporaryDirectory(prefix="awtarchy-cpu-temp-") as tmp:
    base = Path(tmp)

    def fixture(name: str):
        root = base / name
        hwmon = root / "hwmon"
        thermal = root / "thermal"
        hwmon.mkdir(parents=True)
        thermal.mkdir(parents=True)
        return hwmon, thermal

    # A preferred CPU hwmon chip keeps priority over any thermal zone.
    hwmon, thermal = fixture("hwmon-priority")
    chip(hwmon, "k10temp", {"Tdie": 47000})
    zone(thermal, 0, "x86_pkg_temp", 99000)
    assert run(hwmon, thermal).startswith("47°"), run(hwmon, thermal)

    # Without a CPU hwmon chip, a CPU-typed zone is used, never an earlier
    # ACPI zone (the original bug reported the first readable zone).
    hwmon, thermal = fixture("cpu-zone-picked")
    chip(hwmon, "nvme", {"Composite": 41000})
    zone(thermal, 0, "ACPI", 35000)
    zone(thermal, 1, "x86_pkg_temp", 55000)
    assert run(hwmon, thermal).startswith("55°"), run(hwmon, thermal)

    # AMD SoC and ARM SoC zone types are CPU-identifiable too.
    hwmon, thermal = fixture("soc-zone")
    zone(thermal, 0, "ACPI", 33000)
    zone(thermal, 1, "soc_thermal", 61000)
    assert run(hwmon, thermal).startswith("61°"), run(hwmon, thermal)

    hwmon, thermal = fixture("arm-zone")
    zone(thermal, 0, "cpu_thermal", 42500)
    assert run(hwmon, thermal).startswith("42°"), run(hwmon, thermal)

    # Without any CPU-identifiable source the helper reports N/A rather than
    # a wrong board/ACPI value.
    hwmon, thermal = fixture("acpi-only")
    chip(hwmon, "nvme", {"Composite": 41000})
    zone(thermal, 0, "ACPI", 35000)
    zone(thermal, 1, "x86_software_thermal", 36000)
    assert run(hwmon, thermal) == "N/A", run(hwmon, thermal)

    # An untyped zone cannot be verified as CPU-associated, so it is skipped.
    hwmon, thermal = fixture("untyped")
    zone(thermal, 0, None, 48000)
    assert run(hwmon, thermal) == "N/A", run(hwmon, thermal)

    # No sensors anywhere still reports N/A.
    hwmon, thermal = fixture("empty")
    assert run(hwmon, thermal) == "N/A", run(hwmon, thermal)

print("PASS: cpu_temp.sh reports only CPU-identified sensors and N/A "
      "otherwise; the Hyprland copy stays identical")
