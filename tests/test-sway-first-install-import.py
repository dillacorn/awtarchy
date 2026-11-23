#!/usr/bin/env python3
"""Guard Sway's optional one-time monitor import without touching real homes."""
import importlib.util
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
IMPORTER = ROOT / "compositors/sway/import-hypr-monitors.py"
MANAGER = ROOT / "local/share/awtarchy/awtarchy-compositor-manager.sh"
spec = importlib.util.spec_from_file_location("sway_first_install_import", IMPORTER)
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)

with tempfile.TemporaryDirectory(prefix="sway-display-import-guard-") as tmp:
    home = Path(tmp) / "home"
    sway = home / ".config/sway"
    installed = sway / "awtarchy/config"
    installed.mkdir(parents=True)
    cfg = installed / "config"
    # The native Sway include is one level deeper than its source template.
    cfg.write_text((ROOT / "compositors/sway/config").read_text().replace(
        "include ../workspaces", "include ../../workspaces"))
    organized_output = installed / "outputs"
    prior_output = sway / "outputs"
    workspace = sway / "workspaces"
    old_output = sway / "awtarchy-trial/outputs"
    old_output.parent.mkdir()
    targets = (organized_output, prior_output, workspace, old_output)

    for path in targets:
        path.write_text("# Sway display state not customized yet\n")
    imp.require_unconfigured_sway_displays(cfg)

    for path in targets:
        original = path.read_bytes()
        path.write_text("output DP-1 mode 2560x1440@165Hz\n"
                        if path.name == "outputs" else
                        "workspace 1 output DP-1\n")
        try:
            imp.require_unconfigured_sway_displays(cfg)
        except ValueError as error:
            assert "Saved Sway display state exists" in str(error), (path, error)
        else:
            raise AssertionError("Imported over Sway user output/workspace: " + str(path))
        assert path.read_text().startswith("output" if path.name == "outputs" else "workspace")
        path.write_bytes(original)

    # Unsafe native output references must fail closed before source-WM IPC.
    external = home / "external-output"
    external.write_text("output DP-1 disable\n")
    organized_output.unlink()
    organized_output.symlink_to(external)
    try:
        imp.require_unconfigured_sway_displays(cfg)
    except ValueError as error:
        assert "Linked Sway display state" in str(error)
    else:
        raise AssertionError("Linked output unexpectedly accepted")
    assert external.read_text() == "output DP-1 disable\n"
    organized_output.unlink()
    organized_output.write_text("# clean\n")
    prior_output.write_text("# clean\n")

    # The installer runs a separate preview/apply step. A missing source is a
    # normal skip; an apply failure is still fatal rather than silent success.
    text = MANAGER.read_text()
    start = text.index("  import_flags=()\n")
    end = text.index("  sudo install -d -m 0755 /usr/local/bin", start)
    block = text[start:end]
    fake_repo = Path(tmp) / "repo"
    fake = fake_repo / "compositors/sway/import-hypr-monitors.py"
    fake.parent.mkdir(parents=True)
    fake.write_text(
        "import os, sys\n"
        "with open(os.environ['AWTARCHY_TEST_CALLS'], 'a') as output:\n"
        "    output.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "if '--preview' in sys.argv and os.getenv('AWTARCHY_TEST_PREVIEW_FAIL') == '1':\n"
        "    raise SystemExit(7)\n"
        "if '--apply' in sys.argv and os.getenv('AWTARCHY_TEST_APPLY_FAIL') == '1':\n"
        "    raise SystemExit(9)\n"
    )
    calls = Path(tmp) / "calls"
    script = ("set -euo pipefail\n"
              "repo=" + shlex.quote(str(fake_repo)) + "\n"
              + block + "printf 'CONTINUED\\n'\n")

    def simulate(active: bool, preview_fail: bool, apply_fail: bool = False):
        calls.write_text("")
        env = dict(os.environ, AWTARCHY_TEST_CALLS=str(calls),
                   AWTARCHY_TEST_PREVIEW_FAIL=str(int(preview_fail)),
                   AWTARCHY_TEST_APPLY_FAIL=str(int(apply_fail)),
                   XDG_CURRENT_DESKTOP="Hyprland" if active else "sway")
        if active:
            env["HYPRLAND_INSTANCE_SIGNATURE"] = "test-only"
        else:
            env.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
        result = subprocess.run(["bash", "-c", script], env=env,
                                text=True, capture_output=True, timeout=8)
        return result, calls.read_text().splitlines()

    for active in (True, False):
        result, steps = simulate(active, preview_fail=True)
        assert result.returncode == 0, result.stderr
        assert "SKIP: No safe one-time Sway display import" in result.stdout
        assert "CONTINUED" in result.stdout
        assert len(steps) == 1 and "--preview" in steps[0], steps
        assert ("--from-saved" in steps[0]) is not active, steps
        result, steps = simulate(active, preview_fail=False)
        assert result.returncode == 0, result.stderr
        assert "CONTINUED" in result.stdout
        assert len(steps) == 2 and "--preview" in steps[0] and "--apply" in steps[1]
        assert all(("--from-saved" in step) is not active for step in steps)
        result, steps = simulate(active, preview_fail=False, apply_fail=True)
        assert result.returncode != 0, (active, result.stdout)
        assert len(steps) == 2 and "CONTINUED" not in result.stdout

print("PASS: one-time Sway import skips saved target state and unavailable sources")
