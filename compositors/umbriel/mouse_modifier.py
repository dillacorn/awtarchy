#!/usr/bin/env python3
"""Umbriel-only virtual pointer modifier; no service or polling while inactive."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import socket
import struct
import subprocess
import sys

MODIFIERS = {"super": "logo", "logo": "logo", "win": "logo",
             "alt": "alt", "ctrl": "ctrl", "control": "ctrl",
             "shift": "shift", "altgr": "altgr"}


def session_socket():
    if os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel":
        raise ValueError("Mouse modifier requires an Umbriel session")
    runtime, display = os.environ.get("XDG_RUNTIME_DIR"), os.environ.get("WAYLAND_DISPLAY")
    if not runtime or not display or "/" in display or display in (".", ".."):
        raise ValueError("Invalid Umbriel session identity")
    root = Path(runtime)
    if (not root.is_absolute() or not root.is_dir() or root.is_symlink()
            or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077):
        raise ValueError("Unsafe Umbriel runtime directory")
    path = Path(os.environ.get("UMBRIEL_SOCKET") or root / ("umbriel-" + display + ".sock"))
    if not path.is_absolute():
        raise ValueError("Invalid Umbriel IPC socket")
    return str(path)


def address():
    session_socket()  # Validate the session even when no helper is running.
    display = Path(os.environ["XDG_RUNTIME_DIR"]).resolve() / os.environ["WAYLAND_DISPLAY"]
    identity = hashlib.sha256(os.fsencode(display)).hexdigest()[:32]
    return "\0awtarchy-umbriel-mouse-" + str(os.getuid()) + "-" + identity


def trusted_peer(connection):
    _, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise ValueError("Unexpected mouse modifier socket owner")


def request(action):
    endpoint = address()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(4)
        try:
            client.connect(endpoint)
        except (ConnectionRefusedError, FileNotFoundError):
            return False
        trusted_peer(client)
        try:
            client.sendall(action)
            with client.makefile("rb", buffering=0) as reply:
                expected = b"stopped\n" if action == b"s" else b"active\n"
                response = reply.readline(32)
            if response == expected:
                return True
            if response:
                raise ValueError("Unexpected mouse modifier helper response")
        except (BrokenPipeError, ConnectionResetError):
            pass
    # A native mode change may have ended the helper during our request.
    # Accept that race only once its listener has actually disappeared.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        try:
            probe.connect(endpoint)
        except (ConnectionRefusedError, FileNotFoundError):
            return False
    raise ValueError("Mouse modifier helper did not confirm " +
                     ("release" if action == b"s" else "status"))


def stop():
    request(b"s")


def running():
    return request(b"?")


def native_mouse():
    result = subprocess.run(["umbriel", "submap", "--json"], check=True,
                            capture_output=True, text=True, timeout=3)
    data = json.loads(result.stdout)
    if isinstance(data, dict):
        if "err" in data or "ok" not in data:
            raise ValueError("Umbriel submap query failed")
        data = data["ok"]
    return data == "mouse"


def event(stream):
    line = stream.readline(4097)
    if not line or len(line) > 4096 or not line.endswith(b"\n"):
        raise ValueError("Umbriel submap subscription disconnected or invalid")
    packet = json.loads(line)
    if not isinstance(packet, dict) or packet.get("event") != "submap" or "err" in packet:
        raise ValueError("Unexpected Umbriel submap subscription event")


def serve(modifier):
    if modifier not in MODIFIERS.values():
        raise ValueError("Unsupported virtual mouse modifier")
    executable = shutil.which("wtype")
    if not executable:
        raise ValueError("wtype is required for Umbriel mouse mode")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener, \
            socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as ipc:
        listener.bind(address())
        listener.listen(4)
        ipc.settimeout(3)
        ipc.connect(session_socket())
        trusted_peer(ipc)
        ipc.sendall(b'{"cmd":"subscribe","events":["submap"]}\n')
        with ipc.makefile("rb", buffering=0) as stream:
            event(stream)
            if not native_mouse():
                raise ValueError("Native mouse submap is not active")
            # Never write keyboard text. EOF releases the modifier; even a
            # killed supervisor closes its pipe. wtype destroys its virtual
            # keyboard on exit, so no physical device or root access is used.
            worker = subprocess.Popen([executable, "-M", modifier, "-", "-m", modifier],
                                      stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            stopper = None
            try:
                try:
                    worker.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    raise ValueError("wtype rejected the virtual modifier")
                with os.fdopen(os.pidfd_open(worker.pid), "rb", buffering=0) as pidfd:
                    # Check for a mode change during startup before announcing
                    # process readiness (not a compositor modifier readback).
                    if not native_mouse():
                        raise ValueError("Mouse mode changed during startup")
                    print("ready", flush=True)
                    while True:
                        ready, _, _ = select.select([listener, ipc, pidfd], [], [])
                        if pidfd in ready:
                            raise ValueError("Virtual modifier process terminated")
                        if ipc in ready:
                            event(stream)
                            if not native_mouse():
                                break
                        if listener in ready:
                            peer, _ = listener.accept()
                            try:
                                peer.settimeout(1)
                                trusted_peer(peer)
                                action = peer.recv(1)
                                if action == b"s":
                                    stopper = peer
                                    break
                                if action == b"?":
                                    peer.sendall(b"active\n")
                            finally:
                                if peer is not stopper:
                                    peer.close()
            finally:
                # Close stdin before terminating anything. Only this exact
                # child may be killed if it fails to acknowledge EOF.
                worker.stdin.close()
                try:
                    worker.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=1)
                except BaseException:
                    if stopper is not None:
                        stopper.close()
                    raise
                # A normal stop is acknowledged only after the exact child
                # has exited. Close the listener first to permit immediate restart.
                listener.close()
                if stopper is not None:
                    with stopper:
                        stopper.sendall(b"stopped\n")


def start(value):
    modifier = MODIFIERS.get(value.casefold())
    if modifier is None:
        raise ValueError("Unsupported mouse-mode modifier: " + value)
    if not shutil.which("wtype"):
        raise ValueError("Install wtype to use Umbriel mouse mode")
    # A prior instance is stopped under the mode-control serialization lock.
    child = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "serve", modifier],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        ready, _, _ = select.select([child.stdout], [], [], 6)
        if not ready or child.stdout.readline() != b"ready\n" or child.poll() is not None:
            raise ValueError("Virtual mouse modifier failed to start")
    except BaseException:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)
        raise
    finally:
        child.stdout.close()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["stop"]:
            stop()
        elif len(sys.argv) == 3 and sys.argv[1] == "serve":
            serve(sys.argv[2])
        else:
            raise ValueError("Usage: mouse_modifier.py stop")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("Umbriel mouse modifier: " + str(error), file=sys.stderr)
        sys.exit(1)
