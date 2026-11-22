#!/usr/bin/env python3
"""Umbriel launcher keeps argv/cwd and uses compositor-owned launch placement."""
from pathlib import Path
import importlib.util
import os
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
renderer_path = ROOT / "compositors/umbriel/render-quickshell.py"
spec = importlib.util.spec_from_file_location("umbriel_renderer", renderer_path)
assert spec and spec.loader
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)

with tempfile.TemporaryDirectory(prefix="awtarchy-umbriel-focus-") as directory:
    destination = Path(directory) / "shell"
    renderer.render(ROOT, destination)
    launcher = (destination / "Launcher.qml").read_text(encoding="utf-8")
    source = (ROOT / "config/quickshell/awtarchy/Launcher.qml").read_text()
    assert 'command: ["umbriel", "msg", "spawn", command]' in launcher
    assert 'const args = entry.runInTerminal ? ["foot", ...entry.command] : [...entry.command];' in launcher
    assert r"""const quote = value => "'" + String(value).replace(/'/g, "'\\''") + "'";""" in launcher
    assert 'command = "cd -- " + quote(workingDirectory) + " && " + command;' in launcher
    assert 'usageRecorder.exec(["bash", usageScript, "record", entryId]);' in launcher
    assert 'Quickshell.execDetached({' in launcher
    assert 'command: ["umbriel", "msg", "spawn", command]' not in source
    assert 'command: ["foot", ...entry.command]' in source
    assert launcher.count('command: ["umbriel", "msg", "spawn", command]') == 1

    # Reproduce QML's POSIX single-quote algorithm and prove that commas,
    # spaces, single quotes, shell metacharacters and newlines remain one arg.
    # Only printf runs in this fixture: no user app or Umbriel session is started.
    argv = ["foot", "-e", "app", "with spaces", "it's quoted",
            "$(not-executed)", "a;b", "line\nbreak", ""]
    quote = lambda val: "'" + val.replace("'", "'\\''") + "'"
    shell = "printf '%s\\0' " + " ".join(quote(value) for value in argv)
    out = subprocess.run(["/bin/sh", "-c", shell], check=True,
                         capture_output=True, timeout=5).stdout
    assert out.split(b"\0")[:-1] == [s.encode() for s in argv]
    cwd = Path(directory) / "name 'with quotes"
    cwd.mkdir()
    shell = "cd -- " + quote(str(cwd)) + " && pwd"
    out = subprocess.run(["/bin/sh", "-c", shell], check=True,
                         capture_output=True, text=True, timeout=5).stdout.strip()
    assert out == str(cwd)

print("PASS: Umbriel desktop launches use quoted native spawn and preserve cwd.")
