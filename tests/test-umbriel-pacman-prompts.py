#!/usr/bin/env python3
"""Exercise the real migration terminal responder; native mode uses an isolated package DB."""
import errno
import io
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tarfile
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "local/share/awtarchy/awtarchy-package-reconcile.sh").read_text()
helper = "umbriel_pacman_capture() {" + source.split(
    "umbriel_pacman_capture() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


def drive(raw, command, manual):
    """No responses are provided for the approved migration prompts."""
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        ["bash", "-c", helper + '\numbriel_pacman_capture "$@"\n',
         "fixture", str(raw), *command], stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    output = b""
    cursor = 0
    deadline = time.monotonic() + 20
    replies = list(manual)
    try:
        while True:
            if time.monotonic() >= deadline:
                raise AssertionError("Migration prompt timed out: " + output.decode(errors="replace"))
            if not select.select([master], [], [], 0.1)[0]:
                if proc.poll() is not None:
                    break
                continue
            try:
                data = os.read(master, 65536)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
            if not data:
                break
            output += data
            if replies and (index := output.find(replies[0][0], cursor)) >= 0:
                prompt, reply = replies.pop(0)
                cursor = index + len(prompt)
                os.write(master, reply + b"\n")
        status = proc.wait(timeout=2)
        assert not replies, (replies, output)
        assert status == 0, (status, output)
        assert raw.read_bytes(), "Terminal output was not captured"
        return output
    finally:
        if proc.poll() is None:
            try:
                os.write(master, b"\x03")
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
                proc.wait(timeout=2)
        os.close(master)


with tempfile.TemporaryDirectory(prefix="umbriel-prompt-") as tmp:
    root = Path(tmp)
    mock = r'''
import sys, time

def ask(prompt, expected):
    print(prompt, end="", flush=True)
    actual = input()
    assert actual == expected, (prompt, actual, expected)

# The old and new pacman conflict formats, ANSI and split reads.
print("\x1b[1m:: umbriel-1.0.0-1 and umbriel-git-1:0.1.0.r1644.adc3fd3-1", end="", flush=True)
time.sleep(0.05)
ask(" are in conflict (umbriel). Remove umbriel-git? [y/N] \x1b[0m", "y")
ask(":: xdg-desktop-portal-umbriel and xdg-desktop-portal-umbriel-git are in conflict. Remove xdg-desktop-portal-umbriel-git? [y/N] ", "y")
ask(":: driver and driver-git are in conflict. Remove driver-git? [y/N] ", "n")
ask(":: umbriel and other-package are in conflict. Remove other-package? [y/N] ", "n")
ask(":: umbriel and umbriel-git are in conflict. Remove umbriel-git? [y/N] ", "n")
ask(":: Proceed with installation? [Y/n] ", "y")
print(":: Processing package changes...")
ask(":: Replace umbriel-git with extra/umbriel? [Y/n] ", "n")
print("PASS mock transaction")
'''
    # Distinct markers let the outer driver supply only manual answers.
    output = drive(root / "mock.log", [sys.executable, "-c", mock], [
        (b"Remove driver-git? [y/N] ", b"n"),
        (b"Remove other-package? [y/N] ", b"n"),
        (b":: umbriel and umbriel-git are in conflict. Remove umbriel-git? [y/N] ", b"n"),
        (b":: Proceed with installation? [Y/n] ", b"y"),
        (b":: Replace umbriel-git with extra/umbriel? [Y/n] ", b"n"),
    ])
    assert b"PASS mock transaction" in output, output
    replacement = r'''
for name in ("umbriel", "xdg-desktop-portal-umbriel"):
    print(f":: Replace {name}-git with extra/{name}? [Y/n] ", end="", flush=True)
    assert input() == "y"
print("PASS replacement")
'''
    assert b"PASS replacement" in drive(root / "replace.log", [sys.executable, "-c", replacement], [])
    print("PASS: exact Umbriel prompt approvals, unrelated and repeated prompts, transaction boundary")

    if "--native" in sys.argv:
        # This is a disposable Arch CI fixture, never a host package transaction.
        assert os.geteuid() == 0 and Path("/.dockerenv").is_file()
        assert not Path("/var/run/docker.sock").exists()
        assert not Path("/etc/gitea-runner").exists() and not Path("/etc/forgejo-runner").exists()
        db = root / "db"
        db.mkdir()
        isolated = root / "isolated"
        isolated.mkdir()
        config = root / "pacman.conf"
        config.write_text("[options]\nArchitecture = auto\nSigLevel = Never\nLocalFileSigLevel = Never\n")
        base = ["/usr/bin/pacman", "--root", str(isolated), "--dbpath", str(db),
                "--config", str(config), "--logfile", str(root / "pacman.log")]

        def package(name, conflict=None, provides=None):
            path = root / (name + "-1.0-1-any.pkg.tar.gz")
            lines = [f"pkgname = {name}", "pkgver = 1.0-1", "pkgdesc = CI-only dummy package",
                     "builddate = 1", "packager = Awtarchy CI", "size = 0", "arch = any", "license = MIT"]
            if conflict:
                lines.append("conflict = " + conflict)
            if provides:
                lines.append("provides = " + provides)
            data = ("\n".join(lines) + "\n").encode()
            with tarfile.open(path, "w:gz") as archive:
                member = tarfile.TarInfo(".PKGINFO")
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
            return str(path)

        stable = ("umbriel", "xdg-desktop-portal-umbriel")
        old = [package(name + "-git", name, name) for name in stable]
        new = [package(name) for name in stable]
        subprocess.run(base + ["-U", "--dbonly", "--noconfirm", *old], check=True, timeout=20)
        assert set(subprocess.check_output(base + ["-Qq"], text=True).splitlines()) == {n + "-git" for n in stable}
        drive(root / "native.log", base + ["-U", "--dbonly", *new],
              [(b":: Proceed with installation? [Y/n]", b"y")])
        assert set(subprocess.check_output(base + ["-Qq"], text=True).splitlines()) == set(stable)
        print("PASS: actual pacman approved exact conflict replacements in an isolated package database")
