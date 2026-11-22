#!/usr/bin/env python3
"""Exercise the real Umbriel Git-review guard in isolated Bash fixtures.

A syntax-only check misses a bare "-f" interpreted as a shell command. This
test executes the exact installed-profile gate from awtarchy-runtime.sh without
running the updater, pacman, or touching an actual compositor installation.
"""
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "local/share/awtarchy/awtarchy-runtime.sh"
source = RUNTIME.read_text(encoding="utf-8")
start_marker = "    if { pacman -Qq umbriel-git >/dev/null 2>&1 ||"
end_marker = '      log "Reviewing Umbriel managed changes from the same immutable release..."'
start = source.find(start_marker)
end = source.find(end_marker, start)
assert start >= 0 and end > start, "Umbriel review guard was not found"
guard = source[start:end]
assert guard.strip().endswith("then"), "Umbriel review gate is malformed"
assert 'python3 "$repo_dir/compositors/umbriel/sync.py" preview' in source[end:end + 400], (
    "Guard no longer gates the Umbriel review preview"
)

script = (
    'set -euo pipefail\n'
    'repo_dir="$1"\n'
    'HOME_DIR="$2"\n'
    'installed_package="$3"\n'
    'pacman() {\n'
    '  [[ "$1" == "-Qq" && "$2" == "$installed_package" ]]\n'
    '}\n'
    + guard
    + '  printf "ENABLED\\n"\n'
      'else\n'
      '  printf "SKIPPED\\n"\n'
      'fi\n'
)

# A baseline alone is insufficient without Umbriel installed; symlinks never
# qualify as owned managed state or a safe review script.
cases = [
    ("managed-baseline", "umbriel-git", "managed", False, False, "ENABLED"),
    ("legacy-baseline", "umbriel", "legacy", False, False, "ENABLED"),
    ("no-package", "none", "managed", False, False, "SKIPPED"),
    ("missing-baseline", "umbriel", "none", False, False, "SKIPPED"),
    ("linked-baseline", "umbriel", "managed", True, False, "SKIPPED"),
    ("linked-source", "umbriel-git", "managed", False, True, "SKIPPED"),
]

with tempfile.TemporaryDirectory(prefix="umbriel-review-guard-") as tmp:
    for name, package, baseline, linked_baseline, linked_source, expected in cases:
        fixture = Path(tmp) / name
        home = fixture / "home"
        state = home / ".local/state/awtarchy"
        state.mkdir(parents=True)
        repo = fixture / "repo"
        sync = repo / "compositors/umbriel/sync.py"
        sync.parent.mkdir(parents=True)
        if linked_source:
            original = fixture / "custom-sync.py"
            original.write_text("# untrusted link target\n")
            sync.symlink_to(original)
        else:
            sync.write_text("# fixture\n")
        if baseline != "none":
            name_suffix = ("umbriel-managed-baseline.json" if baseline == "managed"
                           else "umbriel-trial-baseline.json")
            manifest = state / name_suffix
            if linked_baseline:
                original = fixture / "external-baseline.json"
                original.write_text("{}\n")
                manifest.symlink_to(original)
            else:
                manifest.write_text("{}\n")

        result = subprocess.run(
            ["bash", "-c", script, "umbriel-review", str(repo), str(home), package],
            capture_output=True, text=True, timeout=5, check=False
        )
        assert result.returncode == 0, (
            f"{name}: unexpected status {result.returncode}: {result.stderr}"
        )
        assert result.stdout.strip() == expected, (
            f"{name}: expected {expected}, got {result.stdout!r}; {result.stderr}"
        )
        assert not result.stderr, f"{name}: unexpected shell error: {result.stderr}"

print("PASS: Umbriel Git-review guard runs for installed managed profiles and fails closed otherwise")
