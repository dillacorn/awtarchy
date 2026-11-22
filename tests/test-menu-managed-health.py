#!/usr/bin/env python3
"""Offline regression for conservative bare-menu recovery of missing stock files."""
from pathlib import Path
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
end = source.index('\n}\n\nmaintenance_menu() {', start)
body = source[start:end]
match = re.search(r"python3 - \"\$TARGET_HOME\" \"\$STATE_HOME\" <<'PY'\n(.*?)\nPY$", body, re.S)
assert match, "health code must remain a single isolated Python function"
health = match.group(1)
compile(health, str(LAUNCHER) + ":menu_managed_file_health", "exec")
assert source.count('      menu_managed_file_health\n') == 1
assert source.index('      menu_managed_file_health\n') > source.index('    "")\n')
assert source.index('      menu_managed_file_health\n') < source.index('      maintenance_menu\n')
# No health check on read-only command paths (help/version/status).
assert source.index('      menu_managed_file_health\n') > source.index('    check-update)\n')
assert 'sudo' not in health and 'subprocess' not in health
assert 'os.link(name, target, follow_symlinks=False)' in health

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

    def run(candidate_home=home, candidate_state=state):
        return subprocess.run(
            [sys.executable, "-", str(candidate_home), str(candidate_state)],
            input=health, text=True, capture_output=True, timeout=8,
        )

    result = run()
    assert result.returncode == 0, result.stderr
    assert target.read_bytes() == original
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert "restored missing managed file" in result.stdout
    assert not list(live.glob(".awtarchy-health-*"))
    mtime = target.stat().st_mtime_ns
    assert run().returncode == 0
    assert target.stat().st_mtime_ns == mtime, "healthy menu must never write"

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

    # If a stock file was not recorded in the installed release manifest,
    # an otherwise plausible baseline file may not be copied into live config.
    (baseline / "manifest.paths").write_text("")
    result = run()
    assert result.returncode == 0
    assert not target.exists()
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

print("PASS: menu health only restores verified missing stock files, never custom state")
