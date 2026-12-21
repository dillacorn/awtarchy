#!/usr/bin/env python3
"""Regression coverage for issue #87: legacy adapter guard conventions.

Every compatibility adapter under config/hypr/scripts/ dispatches to the
compositor-neutral implementation in the shared Awtarchy scripts directory.
The adapter family must share one convention: resolve the target through
${XDG_CONFIG_HOME:-$HOME/.config} (absolute only), require the directory
chain and the helper to exist, not be symlinks, and be owned by the current
user, then exec the helper. play_pause.sh previously hardcoded
$HOME/.config with no guard at all, so relocated configs silently lost the
media-key adapter; theme_select.sh had XDG awareness but no validation.
"""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ADAPTERS = ROOT / "config/hypr/scripts"

# adapter file -> shared target name -> fixed extra argument (or None)
CONTRACT = {
    "play_pause.sh": ("play_pause.sh", "hyprland"),
    "default_terminal.sh": ("default_terminal.sh", None),
    "screenshot_sound.sh": ("screenshot_sound.sh", None),
    "quickshell_theme_restore.sh": ("quickshell_theme_restore.sh", None),
    "theme_select.sh": ("theme_select.sh", None),
    "quickshell_volume.sh": ("quickshell_volume.sh", None),
}

for adapter, (target, _fixed) in CONTRACT.items():
    source = (ADAPTERS / adapter).read_text()
    # One shared convention: XDG-aware resolution with an absolute-path gate.
    assert 'config_home="${XDG_CONFIG_HOME:-$HOME/.config}"' in source, adapter
    assert '"$config_home" == /*' in source, adapter
    # No hardcoded, XDG-blind target path.
    assert '"$HOME/.config/awtarchy' not in source, adapter
    # Directory chain and helper must be real, current-user-owned files.
    assert '! -L "$directory" && -O "$directory"' in source, adapter
    assert f'helper="$config_home/awtarchy/scripts/{target}"' in source, adapter
    assert '! -L "$helper" && -O "$helper"' in source, adapter
    subprocess.run(["bash", "-n", str(ADAPTERS / adapter)], check=True, timeout=8)

STUB = '#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$ADAPTER_LOG"\n'


def build(base: Path) -> tuple[Path, Path, Path]:
    home = base / "home"
    cfg = base / "relocated-config"
    scripts = cfg / "awtarchy" / "scripts"
    scripts.mkdir(parents=True)
    home.mkdir()
    for target, _fixed in CONTRACT.values():
        stub = scripts / target
        stub.write_text(STUB)
        stub.chmod(0o755)
    return home, cfg, scripts


def run(adapter: Path, home: Path, cfg: Path | None, log: Path,
        args: list[str], xdg_unset: bool = False, xdg_relative: bool = False):
    env = dict(os.environ, HOME=str(home), ADAPTER_LOG=str(log), LC_ALL="C")
    env.pop("XDG_CONFIG_HOME", None)
    if xdg_unset:
        pass
    elif xdg_relative:
        env["XDG_CONFIG_HOME"] = "relative/config"
    else:
        env["XDG_CONFIG_HOME"] = str(cfg)
    return subprocess.run(["bash", str(adapter), *args], env=env,
                          capture_output=True, text=True, timeout=15)


with tempfile.TemporaryDirectory(prefix="awtarchy-adapter-guards-") as tmp:
    base = Path(tmp)
    home, cfg, scripts = build(base)
    log = base / "adapter.log"

    for adapter, (target, fixed) in CONTRACT.items():
        path = ADAPTERS / adapter
        expected = fixed if fixed is not None else "--flag value"
        call_args = [] if fixed is not None else ["--flag", "value"]

        # A relocated config directory is honored, and arguments forward.
        log.write_text("")
        result = run(path, home, cfg, log, call_args)
        assert result.returncode == 0, (adapter, result.stderr)
        assert log.read_text().strip() == expected, (adapter, log.read_text())

        # Without XDG_CONFIG_HOME the adapter falls back to $HOME/.config.
        fallback_home = base / "fallback-home"
        fallback_scripts = fallback_home / ".config/awtarchy/scripts"
        fallback_scripts.mkdir(parents=True, exist_ok=True)
        stub = fallback_scripts / target
        stub.write_text(STUB)
        stub.chmod(0o755)
        log.write_text("")
        result = run(path, fallback_home, cfg, log, call_args, xdg_unset=True)
        assert result.returncode == 0, (adapter, result.stderr)
        assert log.read_text().strip() == expected, (adapter, log.read_text())

        # A relative XDG_CONFIG_HOME is refused.
        result = run(path, home, cfg, log, call_args, xdg_relative=True)
        assert result.returncode != 0, adapter
        assert "absolute" in result.stderr, (adapter, result.stderr)

        # A missing helper fails closed with a diagnostic.
        missing = base / f"missing-{adapter}"
        _h, _c, s = build(missing)
        (s / target).unlink()
        result = run(path, _h, _c, log, call_args)
        assert result.returncode != 0, adapter
        assert "missing or unsafe" in result.stderr, (adapter, result.stderr)

        # A symlinked helper is refused instead of executed.
        linked = base / f"linked-{adapter}"
        _h, _c, s = build(linked)
        real = s / f"real-{target}"
        (s / target).rename(real)
        (s / target).symlink_to(real)
        result = run(path, _h, _c, log, call_args)
        assert result.returncode != 0, adapter
        assert "missing or unsafe" in result.stderr, (adapter, result.stderr)

        # A symlinked scripts directory in the chain is refused.
        symlinked = base / f"dirlink-{adapter}"
        _h, _c, s = build(symlinked)
        elsewhere = symlinked / "elsewhere"
        s.rename(elsewhere)
        s.symlink_to(elsewhere)
        result = run(path, _h, _c, log, call_args)
        assert result.returncode != 0, adapter
        assert "missing or unsafe" in result.stderr, (adapter, result.stderr)

print("PASS: all six legacy adapters share one XDG-aware, fail-closed "
      "guard convention")
