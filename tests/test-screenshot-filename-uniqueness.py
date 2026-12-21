#!/usr/bin/env python3
"""Regression coverage for issue #112: screenshot filename collisions.

screenshot_area.sh and screenshot_fullscreen.sh named their output with
%I%p-%S (no minutes). Captures taken in different minutes that happen to
share a seconds value produced the identical path, so a later save could
clobber an earlier one. The display-capture sibling already avoided this
with a mktemp-unique name. Both formats now include %M; this test extracts
the shipped format strings and proves, with real GNU date formatting, that
the original collision class is gone while the existing naming convention
(month/day/year, 12-hour + AM/PM) is preserved.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORMAT_RE = re.compile(r'date \+(%\S+)')


def extract_outfile_format(script: Path) -> str:
    text = script.read_text()
    match = re.search(r'OUTFILE="[^"]*\$\(date \+(%\S+)\)\.png"', text)
    assert match, f"no OUTFILE date format found in {script.name}"
    return match.group(1)


def format_at(fmt: str, moment: str) -> str:
    result = subprocess.run(["date", "-d", moment, "+" + fmt],
                            capture_output=True, text=True, check=True,
                            env={"LC_ALL": "C", "TZ": "UTC"})
    return result.stdout.strip()


area_fmt = extract_outfile_format(ROOT / "config/hypr/scripts/screenshot_area.sh")
full_fmt = extract_outfile_format(ROOT / "config/hypr/scripts/screenshot_fullscreen.sh")
display_text = (ROOT / "config/hypr/scripts/screenshot_display.sh").read_text()

for name, fmt in (("screenshot_area.sh", area_fmt),
                  ("screenshot_fullscreen.sh", full_fmt)):
    assert "%M" in fmt, f"{name} format {fmt!r} omits minutes"
    # The original collision class: different minutes, same seconds.
    first = format_at(fmt, "2026-12-21 21:00:30")
    second = format_at(fmt, "2026-12-21 21:05:30")
    assert first != second, \
        f"{name} still collides across minutes ({first!r} == {second!r})"
    # Sanity: distinct seconds within one minute remain distinct.
    third = format_at(fmt, "2026-12-21 21:05:31")
    assert second != third, f"{name} collides within the same minute"
    # The documented convention is preserved: month/day/year prefix and a
    # 12-hour clock with AM/PM marker.
    evening = format_at(fmt, "2026-12-21 21:05:30")
    morning = format_at(fmt, "2026-12-21 09:05:30")
    assert evening.startswith("12212026-09PM-"), \
        f"{name} lost the 12-hour/AM-PM convention: {evening!r}"
    assert morning.startswith("12212026-09AM-"), \
        f"{name} lost the 12-hour/AM-PM convention: {morning!r}"

# The display sibling keeps its atomic mktemp uniqueness contract.
assert 'mktemp "$out_dir/$(date +%m%d%Y-%I%p-%S)-XXXXXXXX.png"' in display_text

print("PASS: area/fullscreen screenshot names include minutes and no longer "
      "collide across minutes; display mktemp contract unchanged")
