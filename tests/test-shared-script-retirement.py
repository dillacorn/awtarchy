#!/usr/bin/env python3
"""Never delete personalized legacy helpers when retiring exact duplicates."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
pattern = re.search(r"(?ms)^cleanup_retired_shared_default_apps\(\) \{\n.*?^\}\n", runtime)
assert pattern, "Missing safe post-update duplicate retirement"
# The maintenance command may be launched under sudo; both source and
# destination ownership must be validated for TARGET_USER, never EUID.
assert pattern.group().count('stat -c %u --') == 2
assert pattern.group().count('id -u "$TARGET_USER"') == 2
assert 'run_target rm -f -- "$legacy"' in pattern.group()
assert '! -O "$legacy"' not in pattern.group()
assert '! -O "$shared"' not in pattern.group()
assert (
    'commit_baseline "$target_home" "$source_label" "$active_theme"\n'
    '  if ! seed_user_yazi_custom_lua "$repo_dir/config/yazi/custom.lua"; then\n'
    '    warn "Could not create the optional Yazi custom.lua starter; existing personal files were preserved."\n'
    '  fi\n'
    '  cleanup_retired_shared_default_apps "$repo_dir"'
) in runtime
assert '! cmp -s -- "$legacy" "$stock"' in pattern.group()
assert 'local stock="$1/config/awtarchy/scripts/default_applications.py"' in pattern.group()
assert runtime.count('if [[ "$rel" == ".config/hypr/scripts/default_applications.py" ]]; then') == 2
assert not (ROOT / "config/hypr/scripts/default_applications.py").exists()
assert (ROOT / "config/awtarchy/scripts/default_applications.py").is_file()
for path in ("config/hypr/hyprland.lua", "compositors/sway/config",
             "compositors/umbriel/config.toml"):
    content = (ROOT / path).read_text()
    assert "awtarchy/scripts/default_applications.py" in content
    assert "hypr/scripts/default_applications.py" not in content

harness = (
    "set -Eeuo pipefail\n"
    "HOME_DIR=\"$1\"\n"
    "TARGET_USER=\"$(id -un)\"\n"
    "run_target() { \"$@\"; }\n"
    "log() { printf 'OK:%s\\n' \"$*\"; }\n"
    "warn() { printf 'WARN:%s\\n' \"$*\"; }\n"
    + pattern.group() + '\ncleanup_retired_shared_default_apps "$2"\n'
)


def fixture(root: Path):
    home = root / "home with space's quote"
    old = home / ".config/hypr/scripts/default_applications.py"
    new = home / ".config/awtarchy/scripts/default_applications.py"
    old.parent.mkdir(parents=True)
    new.parent.mkdir(parents=True)
    new.write_text("print('stock')\n")
    old.write_bytes(new.read_bytes())
    return home, old, new


def run(home):
    # Stand in for the trusted checkout supplied by the updater, independent
    # of either installed user-owned script.
    source = home.parent / "checkout"
    stock = source / "config/awtarchy/scripts/default_applications.py"
    stock.parent.mkdir(parents=True, exist_ok=True)
    stock.write_text("print('stock')\n")
    return subprocess.run(["bash", "-c", harness, "awtarchy-fixture",
                           str(home), str(source)],
                          check=True, capture_output=True, text=True, timeout=8)


with tempfile.TemporaryDirectory(prefix="awtarchy-shared-retire-") as td:
    root = Path(td)

    home, old, new = fixture(root / "clean")
    assert "Removed byte-identical" in run(home).stdout
    assert not old.exists() and new.is_file()

    home, old, new = fixture(root / "custom")
    old.write_text("print('personal custom')\n")
    assert "Preserved customized" in run(home).stdout
    assert old.read_text() == "print('personal custom')\n"

    home, old, new = fixture(root / "identically-customized")
    old.write_text("print('user managed')\n")
    new.write_bytes(old.read_bytes())
    assert "Preserved customized or unrecognized" in run(home).stdout
    assert old.read_bytes() == new.read_bytes()

    home, old, new = fixture(root / "referenced")
    (home / ".config/hypr/hyprland.lua").write_text(
        "python3 ~/.config/hypr/scripts/default_applications.py launch terminal\n")
    assert "still references" in run(home).stdout
    assert old.is_file()

    home, old, new = fixture(root / "symlink")
    old.unlink()
    old.symlink_to(new)
    assert "Preserved unowned, linked" in run(home).stdout
    assert old.is_symlink() and new.is_file()

    home, old, new = fixture(root / "no shared")
    new.unlink()
    assert "Preserved customized" in run(home).stdout
    assert old.is_file()

    home, old, new = fixture(root / "linked-root")
    target = home / ".config/safe-content"
    target.mkdir()
    (home / ".config/quickshell").symlink_to(target, target_is_directory=True)
    assert "linked configuration root" in run(home).stdout
    assert old.is_file()

    # A symlinked scripts parent must not allow deletion outside its normal
    # installed directory, even when the duplicate's contents are stock.
    home, old, new = fixture(root / "linked-scripts-parent")
    scripts = old.parent
    moved = home / ".config/hypr/personal-scripts"
    scripts.rename(moved)
    scripts.symlink_to(moved, target_is_directory=True)
    assert "linked parent directory" in run(home).stdout
    assert old.is_file() and new.is_file()

# Workspace mixing is retired rather than relocated. Exercise the actual
# apply-plan dispatch with controlled plan rows and no live-file operations.
apply_plan = re.search(r"(?ms)^apply_plan\(\) \{\n.*?^\}\n", runtime)
assert apply_plan
assert not (ROOT / "config/hypr/scripts/workspace_mix.sh").exists()
with tempfile.TemporaryDirectory(prefix="awtarchy-workspace-retire-") as td:
    base = Path(td)
    legacy = base / "workspace_mix.sh"
    legacy.write_text("# personal helper\n")
    plan = base / "plan"
    script = (
        'set -Eeuo pipefail\n'
        'UPDATE_MODE="$1"; PRESERVED=(); FAILED=()\n'
        'validate_plan_row() { return 0; }\n'
        'remove_live_file() { return 99; }\n'
        'rollback_changes() { return 99; }\n'
        + apply_plan.group() +
        '\napply_plan "$2"\n'
        '[[ "${#PRESERVED[@]}" == 1 && "${PRESERVED[0]}" == ".config/hypr/scripts/workspace_mix.sh" ]]\n'
    )
    for mode in ("preserve", "reset"):
        for classification in ("REMOVED", "ORPHANED"):
            plan.write_text(f"{classification}\t.config/hypr/scripts/workspace_mix.sh\t{legacy}\tunused\tunused\n")
            subprocess.run(["bash", "-c", script, "_", mode, str(plan)],
                           check=True, capture_output=True, text=True, timeout=8)
            assert legacy.read_text() == "# personal helper\n"

print("PASS: stock duplicate retired, custom/linked/referenced helpers preserved; workspace mixing left user-owned.")
