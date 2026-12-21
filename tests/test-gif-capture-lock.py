#!/usr/bin/env python3
"""Regression coverage for issue #110: gif capture lock.

gif_capture.sh had no capture lock while every sibling capture script takes
one. A second hotkey press during the blocking slurp region drag passed the
PID-file check (the record is only written after slurp returns) and spawned
a second wf-recorder writing the same MP4, corrupting the recording and
orphaning an encoder until the watchdog. The toggle now takes the
non-blocking single-instance lock the screenshot scripts use.

The test also proves the background children (wf-recorder and the watchdog
subshell) close the lock descriptor: a leak would keep the lock held for the
whole recording and make the stop press fail with "already running", which
the end-to-end stop scenario detects.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "config/hypr/scripts/gif_capture.sh"
source = SCRIPT.read_text()

# Static contracts.
assert "flock -n 9" in source
assert 'wf-recorder -g "$COORDS" -f "$MP4_FILE" >/dev/null 2>&1 9>&- &' in source
assert ") 9>&- &" in source, "watchdog subshell must close the lock descriptor"
assert "for cmd in wf-recorder slurp ffmpeg notify-send flock;" in source

with tempfile.TemporaryDirectory(prefix="awtarchy-gif-lock-") as tmp:
    base = Path(tmp)
    home = base / "home"
    runtime = base / "runtime"
    fakebin = base / "bin"
    home.mkdir()
    runtime.mkdir(mode=0o700)
    fakebin.mkdir()
    wf_log = base / "wf.log"
    notify_log = base / "notify.log"

    stubs = {
        "wf-recorder": (
            "#!/usr/bin/env bash\n"
            'printf \'wf-recorder %s\\n\' "$*" >>"$WF_TEST_LOG"\n'
            "# Record whether the lock descriptor leaked into the recorder;\n"
            "# a leak would hold the lock for the whole recording.\n"
            "leaked=$(ls -l /proc/$$/fd 2>/dev/null | grep -c gif_capture.lock || true)\n"
            'printf \'fd-leak %s\\n\' "$leaked" >>"$WF_TEST_LOG"\n'
            "exec sleep 15\n"
        ),
        "slurp": (
            "#!/usr/bin/env bash\n"
            'printf \'slurp\\n\' >>"$WF_TEST_LOG"\n'
            "sleep 2\n"
            'printf \'100,100\\n\'\n'
        ),
        "notify-send": (
            "#!/usr/bin/env bash\n"
            'printf \'%s\\n\' "$*" >>"$NOTIFY_TEST_LOG"\n'
        ),
        "ffmpeg": "#!/usr/bin/env bash\nexit 0\n",
    }
    for name, body in stubs.items():
        path = fakebin / name
        path.write_text(body)
        path.chmod(0o755)

    env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(runtime),
               PATH=f"{fakebin}{os.pathsep}{os.environ.get('PATH', '')}",
               WF_TEST_LOG=str(wf_log), NOTIFY_TEST_LOG=str(notify_log))
    state_dir = runtime / "awtarchy"
    pid_file = state_dir / "gif-record.pid"
    mp4_file = state_dir / "gif-record.mp4"

    def run_script():
        return subprocess.run(["bash", str(SCRIPT)], capture_output=True,
                              text=True, env=env, timeout=30)

    def log_lines(path):
        return path.read_text().splitlines() if path.is_file() else []

    # Scenario A: a second press during the first press's slurp drag must be
    # rejected instead of spawning a second encoder into the same MP4.
    # Redirect to files and use wait(): the watchdog subshell inherits the
    # output descriptors and outlives the script until the recorder dies, so
    # pipe-based communicate() would block for the recording duration.
    first_out = base / "first.out"
    first_err = base / "first.err"
    with first_out.open("w") as out, first_err.open("w") as err:
        first = subprocess.Popen(["bash", str(SCRIPT)], env=env,
                                 stdout=out, stderr=err, text=True)
    try:
        time.sleep(0.5)  # first press is now blocked inside the slurp stub
        second = run_script()
        assert second.returncode == 0, second.stderr
        assert "wf-recorder" not in "\n".join(log_lines(wf_log)), \
            "second press spawned a recorder while the first drag was active"
        assert any("Capture toggle already running" in line
                   for line in log_lines(notify_log)), \
            "second press did not report the running toggle"
        assert first.wait(timeout=30) == 0, first_err.read_text()
        assert pid_file.is_file(), "first press did not record its recorder PID"
        recorder_starts = [line for line in log_lines(wf_log)
                           if line.startswith("wf-recorder")]
        assert len(recorder_starts) == 1, \
            f"expected exactly one recorder start, got {recorder_starts}"

        # Scenario B: the stop press must acquire the lock and stop the
        # recording even though the wf-recorder stub and the watchdog
        # subshell are still running; a leaked lock descriptor in either
        # would block this press.
        notify_log.write_text("")
        third = run_script()
        assert third.returncode == 0, third.stderr
        assert not pid_file.exists(), "stop press did not clear the PID record"
        assert not mp4_file.exists(), "stale empty MP4 was left behind"
        assert any("No video captured" in line for line in log_lines(notify_log)), \
            "stop press did not complete the compile stage"
        fd_leaks = [line for line in log_lines(wf_log) if line.startswith("fd-leak")]
        assert fd_leaks and all(line == "fd-leak 0" for line in fd_leaks), \
            f"lock descriptor leaked into a background child: {fd_leaks}"
    finally:
        # Best effort: never leave an orphaned recorder or watchdog behind on
        # a failed assertion.
        if pid_file.is_file():
            try:
                recorded_pid = int(pid_file.read_text().split()[0])
                os.kill(recorded_pid, 15)
            except (ValueError, IndexError, ProcessLookupError, PermissionError):
                pass

print("PASS: gif capture rejects an overlapping toggle and the stop press "
      "works while background children run (no lock-descriptor leak)")
