#!/usr/bin/env python3
"""Exercise managed Awtwall launch routing without touching real wallpaper state."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "config/awtarchy/scripts/awtwall.sh"
CORE = ROOT / "config/hypr/scripts/hypr_quicksettings_core.sh"
PICKER = ROOT / "config/hypr/scripts/quickshell_lockscreen_wallpaper_picker.sh"
DESKTOP = ROOT / "local/share/applications/awtwall.desktop"
HISTORY = (ROOT / "local/share/awtarchy/quickshell-managed-history.sha256").read_text()
for path in (SHARED, CORE, PICKER, DESKTOP):
    rel = "." + str(path.relative_to(ROOT))
    assert hashlib.sha256(path.read_bytes()).hexdigest() + "\t" + rel in HISTORY, rel
for path in (SHARED, CORE, PICKER, *(ROOT / f"compositors/{name}/awtwall.sh"
                                    for name in ("sway", "umbriel"))):
    subprocess.run(["bash", "-n", str(path)], check=True)
assert "Nerd Font Mono" in (ROOT / "config/foot/foot.ini").read_text()
assert "foot --app-id wallpicker bash ~/.config/awtarchy/scripts/awtwall.sh --resume" in (
    ROOT / "config/hypr/hyprland.lua").read_text()

with tempfile.TemporaryDirectory(prefix="awtarchy-awtwall-") as directory:
    tmp = Path(directory)
    home = tmp / "home"
    config = home / ".config"
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    packaged = tmp / "packaged-awtwall"
    shared = config / "awtarchy/scripts/awtwall.sh"
    shared.parent.mkdir(parents=True)
    # Redirect only the absolute packaged path into the fixture. Neither the
    # host's packaged binary nor its PATH, wallpaper files or state are used.
    source = SHARED.read_text()
    assert source.count("/usr/bin/awtwall") == 2
    shared.write_text(source.replace("/usr/bin/awtwall", str(packaged)))
    shared.chmod(0o755)
    for name in ("bash", "mkdir", "mktemp", "rm", "grep"):
        target = shutil.which(name)
        assert target, name
        (bin_dir / name).symlink_to(target)

    def executable(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        path.chmod(0o755)

    log = tmp / "launch.json"
    selected = tmp / "selected image.png"
    selected.write_text("fixture")
    stub = "#!" + sys.executable + "\n" + '''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["--help"]:
    print("--select-only")
else:
    Path(os.environ["AWTWALL_TEST_LOG"]).write_text(json.dumps(
        [sys.argv[0], os.environ.get("WALLPICKER_ICONS"), args]))
    if "--select-result" in args and not os.environ.get("AWTWALL_TEST_CANCEL"):
        assert "--select-only" in args
        Path(args[args.index("--select-result") + 1]).write_text(
            os.environ["AWTWALL_TEST_SELECTION"] + "\\n")
    sys.exit(int(os.environ.get("AWTWALL_TEST_RC", "0")))
'''
    fallback = bin_dir / "awtwall"
    for binary in (packaged, fallback):
        executable(binary, stub)
    executable(bin_dir / "foot", "#!" + sys.executable + "\n" + '''
import os, sys
args = sys.argv[1:]
while args[0] in ("--fullscreen", "--app-id", "--title"):
    args = args[1 if args[0] == "--fullscreen" else 2:]
os.execvpe(args[0], args, os.environ)
''')
    executable(bin_dir / "setsid", '#!/bin/bash\n[[ "$1" == -f ]] || exit 2\nshift\n"$@"\n')
    handler = config / "hypr/scripts/launch_handler.sh"
    executable(handler, '#!/bin/bash\n[[ "$1" == wallpicker ]] || exit 2\nbash -c "$2"\n')
    for name in ("sway", "umbriel"):
        target = config / f"{name}/awtarchy/scripts"
        target.mkdir(parents=True)
        shutil.copy2(ROOT / f"compositors/{name}/awtwall.sh", target / "awtwall.sh")
        shutil.copy2(ROOT / f"compositors/{name}/toggle-utility.py", target / "toggle-utility.py")
    # Exercise each real utility's declared launch argv, not its compositor
    # window-management IPC (covered by its dedicated utility-toggle tests).
    executable(bin_dir / "python3", "#!" + sys.executable + "\n" + '''
import os, runpy, sys
assert sys.argv[2:] == ["wallpicker"]
argv = runpy.run_path(sys.argv[1])["UTILITIES"]["wallpicker"][1]
os.execvpe(argv[0], argv, os.environ)
''')
    env = {"HOME": str(home), "XDG_CONFIG_HOME": str(config),
           "XDG_CACHE_HOME": str(tmp / "cache"), "PATH": str(bin_dir),
           "AWTWALL_TEST_LOG": str(log), "AWTWALL_TEST_SELECTION": str(selected)}

    def invoke(argv, **extra):
        log.unlink(missing_ok=True)
        return subprocess.run(argv, env=dict(env, **extra), text=True,
                              capture_output=True, timeout=10)

    def check(argv, args, binary=packaged, style="nerd", **extra):
        result = invoke(argv, **extra)
        assert result.returncode == 0, (argv, result.stderr)
        assert json.loads(log.read_text()) == [str(binary), style, list(args)]
        return result

    for entry in (shared, *(config / f"{name}/awtarchy/scripts/awtwall.sh"
                            for name in ("sway", "umbriel"))):
        for args in (["--resume"], ["--restore"], ["--random-all-different"],
                     ["--resume", "--icons", "unicode"],
                     ["--select-only", "--type", "all", "--resume"]):
            check(["bash", str(entry), *args], args)
            check(["bash", str(entry), *args], args, style="unicode",
                  WALLPICKER_ICONS="unicode")
        check(["bash", str(entry), "--resume"], ["--resume"], WALLPICKER_ICONS="")

    core = CORE.read_text()
    launch = re.search(r"(?ms)^launch_awtwall\(\) \{\n.*?^}", core).group()
    assignments = "\n".join(re.search(r"(?m)^" + name + r"=.*$", core).group()
                            for name in ("AWTWALL_CMD", "LAUNCH_HANDLER"))
    command = ("set -euo pipefail\n" + assignments
               + "\nhave_cmd() { command -v \"$1\" >/dev/null 2>&1; }\n"
               + launch + "\nlaunch_awtwall\n")
    check(["bash", "-c", command], ["--resume"])
    check(["bash", "-c", command], ["--resume"], style="unicode",
          WALLPICKER_ICONS="unicode")
    check(["bash", "-c", command], ["--resume"], binary=fallback, style=None,
          HYPR_AWTWALL_CMD=str(fallback))

    desktop = shlex.split(next(line[5:] for line in DESKTOP.read_text().splitlines()
                               if line.startswith("Exec=")))
    for compositor in ("Hyprland", "sway", "Umbriel"):
        check(desktop, ["--resume"], XDG_CURRENT_DESKTOP=compositor)
        check(desktop, ["--resume"], style="unicode", WALLPICKER_ICONS="unicode",
              XDG_CURRENT_DESKTOP=compositor)

    for style in ("nerd", "unicode"):
        result = invoke(["bash", str(PICKER)], **({"WALLPICKER_ICONS": style}
                                                if style == "unicode" else {}))
        assert result.returncode == 0 and result.stdout.strip() == str(selected), result
        binary, actual_style, args = json.loads(log.read_text())
        assert (binary, actual_style) == (str(packaged), style)
        assert args[:5] == ["--select-only", "--type", "all", "--resume", "--select-result"]
        assert len(args) == 6 and not Path(args[5]).exists()
    cancelled = invoke(["bash", str(PICKER)], AWTWALL_TEST_CANCEL="1")
    assert cancelled.returncode == 0 and not cancelled.stdout
    assert not list((tmp / "cache/awtarchy").iterdir())

    packaged.unlink()
    check(["bash", str(shared), "--resume"], ["--resume"], binary=fallback)
    result = invoke(["bash", str(shared), "--restore"], AWTWALL_TEST_RC="7")
    assert result.returncode == 7
    fallback.unlink()
    result = invoke(["bash", str(shared), "--resume"])
    assert result.returncode != 0 and "Awtwall is not installed" in result.stderr
    assert not log.exists()

print("PASS: shared Awtwall icons, packaged priority, overrides, native launch routes and selection-only isolation")
