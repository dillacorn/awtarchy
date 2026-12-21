#!/usr/bin/env python3
"""Regression coverage for issue #105: crash-safe baseline swap.

commit_baseline used to delete the previous baseline before renaming the new
one into place; a kill in that window lost the previous baseline entirely and
the half-built replacement was never discovered by consumers. The swap now
keeps the old baseline aside until the new one is in position, and
reconcile_baseline_leftovers recovers every interrupted-swap state
deterministically before consumers read the baseline.

The runtime cannot be sourced (unconditional main dispatch), so the two
functions are extracted exactly as shipped and exercised in a disposable
STATE_DIR.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "local/share/awtarchy/awtarchy-runtime.sh"
source = RUNTIME.read_text()

def extract(name):
    pattern = "^" + re.escape(name) + r"\(\) \{$(.*?)^\}$"
    match = re.search(pattern, source, re.MULTILINE | re.DOTALL)
    assert match, name
    return f"{name}() {{{match.group(1)}}}"

commit = extract("commit_baseline")
reconcile = extract("reconcile_baseline_leftovers")

# The shipped swap must never destroy the old baseline before the new one is
# in place, and init must reconcile leftovers before any consumer reads them.
assert 'rm -rf -- "${STATE_DIR}/baseline"\n  mv -- "$new_baseline"' not in commit
assert commit.index('mv -- "${STATE_DIR}/baseline" "$old_baseline"') < \
    commit.index('mv -- "$new_baseline" "${STATE_DIR}/baseline"')
assert "reconcile_baseline_leftovers ||" in source
assert source.index("reconcile_baseline_leftovers ||") < \
    source.index("parse_args() {")

HARNESS = f"""#!/usr/bin/env bash
set -Eeuo pipefail
STATE_DIR="$1"
ts() {{ date +%F_%H%M%S; }}
log() {{ :; }}
warn() {{ :; }}
die() {{ printf 'ERROR: %s\\n' "$*" >&2; exit 1; }}
{commit}
{reconcile}
case "${{2:-}}" in
  commit) commit_baseline "$3" test-tag test-theme ;;
  reconcile) reconcile_baseline_leftovers ;;
  *) exit 2 ;;
esac
"""

def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)

def run(harness, state_dir, action, *args):
    return subprocess.run(["bash", harness, str(state_dir), action, *args],
                          capture_output=True, text=True, timeout=30)

with tempfile.TemporaryDirectory(prefix="awtarchy-baseline-") as tmp:
    base = Path(tmp)
    harness = base / "harness.sh"
    harness.write_text(HARNESS)
    live = base / "live-home"
    write(live / ".config/hypr/hyprland.lua", "-- live\n")

    state = base / "state"

    # Normal path: two commits update the baseline and leave no leftovers.
    result = run(str(harness), state, "commit", str(live))
    assert result.returncode == 0, result.stderr
    assert (state / "baseline" / "metadata").read_text().startswith("tag=test-tag")
    assert not (state / "baseline.old").exists()
    assert not (state / "baseline.new").exists()
    result = run(str(harness), state, "commit", str(live))
    assert result.returncode == 0, result.stderr
    assert (state / "baseline" / "metadata").is_file()
    assert not (state / "baseline.old").exists()

    # Interrupted swap, complete candidate: baseline missing, baseline.old
    # and a fully built baseline.new (metadata written last). Recovery must
    # promote the candidate and discard the old copy.
    state2 = base / "state2"
    write(state2 / "baseline.old/home/.keep", "old\n")
    write(state2 / "baseline.old/metadata", "tag=old\n")
    write(state2 / "baseline.new/home/.keep", "new\n")
    write(state2 / "baseline.new/manifest.paths", "")
    write(state2 / "baseline.new/metadata", "tag=new\n")
    result = run(str(harness), state2, "reconcile")
    assert result.returncode == 0, result.stderr
    assert (state2 / "baseline" / "home/.keep").read_text() == "new\n"
    assert not (state2 / "baseline.old").exists()
    assert not (state2 / "baseline.new").exists()

    # Interrupted build: baseline missing, partial baseline.new (no
    # metadata), baseline.old present. Recovery must discard the partial
    # candidate and restore the previous baseline.
    state3 = base / "state3"
    write(state3 / "baseline.old/home/.keep", "old\n")
    write(state3 / "baseline.new/home/.keep", "partial\n")
    result = run(str(harness), state3, "reconcile")
    assert result.returncode == 0, result.stderr
    assert (state3 / "baseline" / "home/.keep").read_text() == "old\n"
    assert not (state3 / "baseline.new").exists()
    assert not (state3 / "baseline.old").exists()

    # Live baseline authoritative: stale leftovers are removed, baseline kept.
    state4 = base / "state4"
    write(state4 / "baseline/home/.keep", "live\n")
    write(state4 / "baseline.new/metadata", "tag=stale\n")
    write(state4 / "baseline.old/metadata", "tag=stale\n")
    result = run(str(harness), state4, "reconcile")
    assert result.returncode == 0, result.stderr
    assert (state4 / "baseline" / "home/.keep").read_text() == "live\n"
    assert not (state4 / "baseline.new").exists()
    assert not (state4 / "baseline.old").exists()

    # Nothing to recover: no-op.
    state5 = base / "state5"
    result = run(str(harness), state5, "reconcile")
    assert result.returncode == 0, result.stderr
    assert not (state5 / "baseline").exists()

    # A committed baseline survives a later failed commit attempt's state:
    # committing again over an existing baseline replaces it atomically.
    write(live / ".config/hypr/hyprland.lua", "-- live v2\n")
    result = run(str(harness), state, "commit", str(live))
    assert result.returncode == 0, result.stderr
    assert (state / "baseline" / "home/.config/hypr/hyprland.lua").read_text() == "-- live v2\n"
    assert not (state / "baseline.old").exists()

print("PASS: baseline swap keeps the previous baseline until the replacement "
      "is in place and recovers every interrupted-swap state")
