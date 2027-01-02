#!/usr/bin/env python3
"""Offline AI CLI regression: no real packages, services, models or user data."""
import fcntl
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "local/bin/awtarchy"
assert os.geteuid() != 0, "Run in the isolated non-root integration suite"

# The stock Hyprland shortcut opts into the existing return-menu wrapper.
# Preserved configs must receive that exact change without modifying custom
# commands or repeating the migration on subsequent updates.
stock_hypr = ROOT / "config/hypr/hyprland.lua"
stock_text = stock_hypr.read_text()
stock_command = next(row for row in stock_text.splitlines()
                     if row.startswith("local opencode_float = "))
assert "awtarchy ai launch --return-menu --continue" in stock_command
migrator = ROOT / "local/share/awtarchy/migrate-opencode-hyprland.py"
with tempfile.TemporaryDirectory() as migration_dir:
    live = Path(migration_dir) / "live.lua"
    result = Path(migration_dir) / "result.lua"
    prior_command = stock_command.replace(" --return-menu", "", 1)
    for command in (prior_command,
                    prior_command.replace('= "', '= "APP_NO_LAUNCH_IF_TILED=1 ', 1)):
        live.write_text(stock_text.replace(stock_command, command))
        subprocess.run(["python3", str(migrator), str(live), str(stock_hypr),
                        str(result)], check=True, capture_output=True)
        assert result.read_text() == stock_text
        result.unlink()
    for command in (stock_command, prior_command.replace("--continue", "--new"),
                    prior_command + " -- custom"):
        live.write_text(stock_text.replace(stock_command, command))
        before = live.read_bytes()
        subprocess.run(["python3", str(migrator), str(live), str(stock_hypr),
                        str(result)], check=True, capture_output=True)
        assert not result.exists() and live.read_bytes() == before

# Exercise the actual shared maintenance selector without packages/services.
def menu_shell(body, *args):
    return subprocess.run(
        ["bash", "-c", 'source <(sed "\\$d" "$1"); shift; ' + body, "_", str(CLI), *args],
        env={**os.environ, "TERM": "dumb", "NO_COLOR": "1"},
        text=True, capture_output=True, check=True, timeout=10).stdout

menu_items = [f"Action {i}" for i in range(1, 13)]
wide = menu_shell('menu_list_draw "Test menu" 180 30 0 "" "" "0:First|4:Second|8:Third" "$@"', *menu_items)
assert "> [ 1] Action 1" in wide
assert "  -- First --" in wide and "  -- Second --" in wide and "  -- Third --" in wide
assert wide.count("Action ") == len(menu_items), wide
assert all(line.count("Action ") <= 1 for line in wide.splitlines()), wide
assert wide.index("Action 4") < wide.index("-- Second --") < wide.index("Action 5")
assert all(len(line) < 100 for line in wide.splitlines())
long_label = "Model metadata with full runtime memory context and capability details " * 2
narrow = menu_shell('menu_list_draw "Model menu" 45 18 11 "" "" "" "$@"',
                    *menu_items[:11], long_label, "Back")
assert "Lines " in narrow and "Selected:" in narrow and "capability details" in narrow
assert all(len(line) < 45 for line in narrow.splitlines()), narrow
# A multi-line heading must consume only its own rows plus one separator.
heading_view = menu_shell('menu_list_draw "$1" 80 24 0 "" "" "0:Actions" "${@:2}"',
                          "Heading\nStatus: Running\nProvider: local", *menu_items)
assert heading_view.startswith("Heading\nStatus: Running\nProvider: local\n\n"), heading_view
assert len(heading_view.splitlines()) < 24, heading_view
# Menu state is per running shell, keyed by stable menu ID. Returning via
# Back and cancelling must not overwrite the previous actual action.
memory_probe = r'''
single_select_menu() {
    [[ $2 == "$expected" ]] || { printf 'Wrong default: %s expected %s\n' "$2" "$expected" >&2; return 1; }
    printf '%s\n' "$answer"
}
expected=0; answer=1
menu_choose selected parent Parent 0 --groups "0:Group" First Second Back
[[ $selected == 1 ]]
expected=0; answer=0
menu_choose selected child Child 0 Item Back
[[ $selected == 0 ]]
expected=1; answer=2
menu_choose selected parent Parent 0 First Second Back
[[ $selected == 2 ]]
expected=1; answer=1
menu_choose selected parent Parent 0 First Second Back
expected=0; answer=0
menu_choose selected child Child 1 Item Back
single_select_menu() { return 1; }
if menu_choose selected parent Parent 0 First Second Back; then false; fi
[[ ${MENU_POSITIONS[parent]} == 1 && ${MENU_POSITIONS[child]} == 0 ]]
printf 'memory verified\n'
'''
assert "memory verified" in menu_shell(memory_probe)

def menu_keys(keys, *, width=120, rows=30, body=None, term="xterm", interrupt=None, argv=None, fixture_env=None):
    import errno
    import fcntl
    import pty
    import select
    import struct
    import termios
    import time
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, width, 0, 0))
    # Create a controlling tty so the real selector reads the keyboard.
    def controlling_tty():
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
    if body is None:
        body = 'if result=$(single_select_menu "Test menu" 0 --groups "0:First|4:Second|8:Third" "$@"); then printf "\\nRESULT=%s\\n" "$result"; else printf "\\nCANCELLED\\n"; fi'
    cmd = 'source <(sed "\\$d" "$1"); shift; ' + body
    command = argv if argv is not None else ["bash", "-c", cmd, "_", str(CLI), *menu_items]
    if interrupt is not None:
        # Keep the controlling terminal alive independently of the signalled
        # foreground job, just as a terminal's interactive shell would. If
        # the session leader dies with the job, the kernel hangs up its tty
        # before a menu subshell can reliably write its cleanup sequence.
        # Reap orphaned menu descendants before closing the terminal as well.
        supervisor = r"""
import ctypes, os, signal, subprocess, sys
# Linux PR_SET_CHILD_SUBREAPER: adopt descendants if their shell dies first.
libc = ctypes.CDLL(None, use_errno=True)
if libc.prctl(36, 1, 0, 0, 0) != 0:
    raise OSError(ctypes.get_errno(), "could not arrange menu child reaping")
def foreground():
    os.setpgid(0, 0)
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    os.tcsetpgrp(0, os.getpgrp())
    signal.signal(signal.SIGTTOU, signal.SIG_DFL)
child = subprocess.Popen(sys.argv[1:], preexec_fn=foreground)
status = child.wait()
while True:
    try:
        os.wait()
    except ChildProcessError:
        break
sys.exit(status if status >= 0 else 128 - status)
"""
        command = ["python3", "-c", supervisor, *command]
    process = subprocess.Popen(
        command,
        stdin=slave, stdout=slave, stderr=slave, preexec_fn=controlling_tty,
        env={**(fixture_env if fixture_env is not None else os.environ), "TERM": term, "NO_COLOR": "1"})
    os.close(slave)
    output = bytearray()
    deadline = time.monotonic() + 12
    def read_output():
        if not select.select([master], [], [], 0.1)[0]:
            return
        try:
            chunk = os.read(master, 65536)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            return
        output.extend(chunk)
    def wait_for_prompt(previous):
        while output.count(b"q/Esc: back") <= previous and time.monotonic() < deadline:
            if process.poll() is not None:
                break
            read_output()
        assert output.count(b"q/Esc: back") > previous, bytes(output)
    try:
        wait_for_prompt(0)
        for i, key in enumerate(keys):
            previous = output.count(b"q/Esc: back")
            if isinstance(key, tuple):
                if len(key) == 2:
                    # Hold a mouse press across the selector's idle read
                    # timeout; the matching release must still select it.
                    press, key = key
                    os.write(master, press)
                    time.sleep(1.25)
                else:
                    new_rows, new_width, key = key
                    fcntl.ioctl(master, termios.TIOCSWINSZ,
                                struct.pack("HHHH", new_rows, new_width, 0, 0))
            if key is not None:
                os.write(master, key)
            if i+1 < len(keys):
                wait_for_prompt(previous)
        if interrupt is not None:
            foreground_group = os.tcgetpgrp(master)
            assert foreground_group > 0 and foreground_group != process.pid
            os.killpg(foreground_group, interrupt)
        while process.poll() is None and time.monotonic() < deadline:
            read_output()
        try:
            status = process.wait(timeout=1)
        except subprocess.TimeoutExpired as error:
            raise AssertionError(f"Menu did not terminate: interrupt={interrupt}, output={bytes(output)!r}") from error
        if interrupt is None:
            assert status == 0, bytes(output)
        else:
            assert status in (-interrupt, 128 + interrupt), (status, bytes(output))
        while select.select([master], [], [], 0)[0]:
            before = len(output)
            read_output()
            if len(output) == before:
                break
        return bytes(output).decode("utf-8", "replace")
    finally:
        if process.poll() is None:
            # Kill the isolated PTY process group, not only its outer shell.
            import signal
            groups = {process.pid}
            if interrupt is not None:
                try:
                    foreground_group = os.tcgetpgrp(master)
                    if foreground_group > 0:
                        groups.add(foreground_group)
                except OSError:
                    pass
            for group in groups:
                try:
                    os.killpg(group, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait()
        os.close(master)

assert "RESULT=11" in menu_keys([b"1", b"2", b"\r"])
assert "RESULT=11" in menu_keys([b"\x1b[A", b"\r"])
assert "RESULT=1" in menu_keys([b"\x1b[B", b"\r"])
assert "RESULT=4" in menu_keys([b"5", b"\r"])
assert "RESULT=0" in menu_keys([b"9", b"9", b"\r", b"\r"])
assert "CANCELLED" in menu_keys([b"q"])
assert "CANCELLED" in menu_keys([b"\x1b"])

# Real SGR press/release events through the controlling PTY. All actions
# continue through the existing keyboard-selected index and confirmation paths.
def menu_click(row, column=8, button=0):
    return f"\x1b[<{button};{column};{row}M\x1b[<{button};{column};{row}m".encode()

def assert_mouse_menu(keys, result, **kwargs):
    view = menu_keys(keys, **kwargs)
    assert result in view.splitlines(), view
    assert "\x1b[?1000h\x1b[?1006h" in view, view
    assert "\x1b[?1006l\x1b[?1000l" in view, view
    return view

assert_mouse_menu([menu_click(5)], "RESULT=1")
assert_mouse_menu([(b"\x1b[<0;8;5M", b"\x1b[<0;8;5m")], "RESULT=1")
assert_mouse_menu([menu_click(3) + menu_click(8) + menu_click(9) + b"q"], "CANCELLED")
assert_mouse_menu([menu_click(5, button=2) + b"\x1b[<0;8;4m" + b"q"], "CANCELLED")
assert_mouse_menu([b"\x1b[<0;8;4M\x1b[<0;8;5m" + b"q"], "CANCELLED")
assert_mouse_menu([b"\x1b[<65;8;4M", b"\r"], "RESULT=1")
assert_mouse_menu([b"\x1b[A", menu_click(5)], "RESULT=9", rows=12)
assert_mouse_menu([b"9", menu_click(5)], "RESULT=1")
assert_mouse_menu([menu_click(5, column=110) + b"q"], "CANCELLED")
assert_mouse_menu([b"\x1b[<9;8;4M" + b"q"], "CANCELLED")
assert_mouse_menu([(20, 80, menu_click(5)), b"q"], "CANCELLED")
assert_mouse_menu([b"q"], "CANCELLED")
console_view = menu_keys([b"\r"], term="linux")
assert "RESULT=0" in console_view and "\x1b[?1000h" not in console_view, console_view

# Signals must leave the terminal mouse modes disabled even if a menu is blocked.
import signal
for interrupt in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    interrupted = menu_keys([], interrupt=interrupt)
    assert "\x1b[?1006l\x1b[?1000l" in interrupted, interrupted

# Unsafe wrapped/control-character frames must never expose stale hit regions.
map_probe = r'''
menu_mouse_active=1
menu_list_draw "Title" 80 24 0 "" "" "0:Group" First Second Back >/dev/null
[[ ${MENU_HIT_ROWS[4]} == 0 && ${MENU_HIT_ROWS[5]} == 1 ]]
[[ -z ${MENU_HIT_ROWS[3]+present} ]]
menu_list_draw "Title" 80 24 0 "" "" "" $'First\nextra' Second Back >/dev/null
[[ ${#MENU_HIT_ROWS[@]} == 0 ]]
printf 'hit regions verified\n'
'''
assert "hit regions verified" in menu_shell(map_probe)
# Actual grouped AI menu, parent/child re-entry and selected-row restoration.
# Only read-only state and the informational comparison action are mocked.
# Application cursor mode (SS3) is accepted as well as ordinary CSI.
assert "RESULT=1" in menu_keys([b"\x1bOB", b"\r"])
assert "RESULT=11" in menu_keys([b"\x1bOA", b"\r"])
# Force a refresh to occur before a second key using the menu test PTY.
live_body = r'''
MENU_LIVE_TITLE=ai_thermal_live_title
ai_thermal_live_title() { printf 'Live readings\n'; }
if result=$(single_select_menu "Initial" 0 "$@"); then printf '\nRESULT=%s\n' "$result"; fi
'''
assert "RESULT=1" in menu_keys([b"\x1b[B", None, b"\r"], body=live_body)
assert "RESULT=11" in menu_keys([b"1", None, b"2", b"\r"], body=live_body)

ai_navigation = r'''
have() { [[ $1 == opencode ]]; }
ai_local_service_state() { printf Running; }
ai_llama_service_state() { printf None; }
ai_thermal_summary() { printf 'Not configured'; }
ai_sleep_guard_label() { printf 'not installed'; }
ai_config() { case "$1" in provider-status) printf 'local\n' ;; default-status) printf 'native (unset)\n' ;; *) printf 'http://127.0.0.1:11434\n' ;; esac; }
ai_options() { printf 'COMPARE\n'; }
pause_menu() { :; }
ai_menu
printf '\nRETURNED\n'
'''
# Issue #72 inserted GPU thermal protection at component position 13, and
# Issue #80 inserted the AI sleep guard at component position 14, so the
# Help & guidance number key moved from 19 to 20 to 21. The number buffer
# accumulates digits ("2" then "1") and Enter commits the listed position.
view = menu_keys([b"2", b"1", b"\r", b"2", b"\r", b"3", b"\r",
                  b"\r", b"q", b"q"], rows=40, body=ai_navigation)
assert "  -- OpenCode --" in view and "  -- Support --" in view, view
assert "[10] llama.cpp service (None)" in view, view
assert "[11] Strata backend (CLI not installed)" in view, view
assert "[12] Basalt backend (not installed)" in view, view
assert "[13] GPU thermal management (Not configured)" in view, view
assert "[14] AI sleep guard (not installed)" in view, view
assert "Default model: native (unset)" in view, view
assert view.count("> [21] Help & guidance") >= 2, view
assert view.count("> [2] Compare AI options") >= 2, view
assert "COMPARE" in view and "RETURNED" in view
# Contextual installation actions never offer removal for independent
# installations. The unchanged package helpers own all writes.
install_probe = r'''
single_select_menu() {
    shift 2
    case "$fixture_state" in
      "not installed") [[ $# == 2 && $1 == Install && $2 == Back ]] || return 1 ;;
      "installed, managed") [[ $# == 2 && $1 == Uninstall && $2 == Back ]] || return 1 ;;
      *) [[ $# == 1 && $1 == Back ]] || { printf 'UNSAFE ACTION\n'; return 99; } ;;
    esac
    printf '0\n'
}
clear_screen() { :; }
pause_menu() { :; }
ai_install_package() { printf 'INSTALL:%s\n' "$1"; }
ai_uninstall_package() { printf 'REMOVE:%s\n' "$1"; }
ai_component_state() { printf '%s' "$fixture_state"; }
fixture_state="not installed"
ai_installation_actions opencode OpenCode
fixture_state="installed, managed"
ai_installation_actions ollama-vulkan Vulkan
fixture_state="installed, independent"
ai_installation_actions ollama-rocm ROCm
fixture_state="available, independent"
ai_installation_actions opencode OpenCode
'''
assert menu_shell(install_probe).splitlines() == ["INSTALL:opencode", "REMOVE:ollama-vulkan"]

# Remote pairing is intentionally gated by a real controlling terminal and
# fresh explicit consent, even when the native CLI remembers past approval.
# The fake executable only records argv; no QR, credentials or tunnel exist.
remote_probe = r'''
have() { [[ $1 == opencode ]]; }
opencode() {
    case "$*" in
      *) printf 'Unexpected call\n' >&2; return 1 ;;
    esac
}
timeout() {
    local duration="$1"
    shift
    [[ $1 == opencode ]] || return 1
    shift
    case "$1:$2" in
      pair:--help)
        if [[ $fixture_supported == yes ]]; then printf 'Usage: pair --remote\n'; else printf 'Usage: pair\n'; fi ;;
      service:get) printf '%s\n' "$fixture_remote" ;;
      service:set)
        [[ $3 == remote && $4 == false ]] || return 1
        printf 'DISABLE\n'
        fixture_remote=false ;;
      *) return 1 ;;
    esac
}
fixture_supported=yes
fixture_remote=false
[[ $(ai_remote_state) == 'Disabled (configured)' ]]
fixture_remote=true
[[ $(ai_remote_state) == 'Enabled (configured)' ]]
fixture_remote=unexpected
[[ $(ai_remote_state) == Unknown ]]
fixture_supported=no
[[ $(ai_remote_state) == 'Unavailable (update OpenCode)' ]]
fixture_supported=yes
fixture_remote=true
ai_confirm() { return 1; }
ai_remote_disable
[[ $fixture_remote == true ]]
ai_confirm() { return 0; }
ai_remote_disable
[[ $fixture_remote == false ]]
fixture_remote=unexpected
if ai_remote_disable; then false; fi
printf 'remote controls verified\n'
'''
remote_controls = menu_shell(remote_probe)
assert remote_controls.count("DISABLE\n") == 1, remote_controls
assert "configured off" in remote_controls and "remote controls verified" in remote_controls

# Existing keyboard helper opens the actual remote menu and validates the
# deeper inference submenu route, without reading real system state.
sharing_navigation = r'''
have() { [[ $1 == opencode ]]; }
ai_local_service_state() { printf Running; }
ai_llama_service_state() { printf None; }
ai_thermal_summary() { printf 'Not configured'; }
ai_sleep_guard_label() { printf 'not installed'; }
ai_config() { case "$1" in provider-status) printf 'local\n' ;; default-status) printf 'native (unset)\n' ;; *) printf 'http://127.0.0.1:11434\n' ;; esac; }
ai_remote_state() { printf 'Disabled (configured)'; }
ai_share_menu() {
    menu_choose selected mock-inference "Ollama inference server sharing" 0 \
        "Tailscale sharing" "NetBird sharing" "WireGuard sharing" "Back" || return 0
}
ai_menu
printf '\nRETURNED\n'
'''
# Issue #72 shifted Remote access & sharing from listed position 13 to 14,
# and Issue #80's AI sleep guard at 14 shifted it to 15.
remote_view = menu_keys([b"1", b"5", b"\r", b"3", b"\r", b"q", b"q", b"q"],
                        rows=40, body=sharing_navigation)
assert "Pair phone / browser remotely (QR)" in remote_view
assert "Ollama server sharing (LAN / VPN)" in remote_view
assert "> [ 3] Ollama server sharing" in remote_view or "> [3] Ollama server sharing" in remote_view
assert "> [15] Remote access & sharing" in remote_view
assert "Tailscale sharing" in remote_view and "WireGuard sharing" in remote_view
assert "RETURNED" in remote_view

# The default-model picker lists actually configured provider models, keeps
# the live Ollama inventory flow, and routes each choice correctly.
default_menu_probe = r'''
ai_config() {
    case "$1" in
      provider-inventory)
        printf 'ollama\tdefault\t-\tunset\tqwen3.5:9b, fixture:latest\n'
        printf 'llama.cpp\thttp://127.0.0.1:18080\tlocal\tunset\tqwen4-35b-a3b\n'
        printf 'empty\tdefault\t-\tunset\t-\n'
        ;;
      select-default) printf 'SELECTED:%s:%s\n' "$2" "$3" ;;
      *) return 1 ;;
    esac
}
ai_pick_model() { printf 'http://127.0.0.1:11434\nfixture:latest\n'; }
ai_models() { printf 'LIVE:%s:%s\n' "$1" "$2"; }
single_select_menu() {
    local title="$1" default="$2"
    shift 2
    # Validate the exact picker contents; stdout stays the bare selection.
    [[ $title == "Select preferred OpenCode model" && $default == 0 ]] || return 1
    [[ $# == 5 && $1 == "ollama: qwen3.5:9b" && $2 == "ollama: fixture:latest"
       && $3 == "llama.cpp: qwen4-35b-a3b" && $4 == "Ollama server inventory (live)..."
       && $5 == Back ]] || return 1
    printf '%s\n' "$fixture_answer"
}
fixture_answer=0
ai_default_model_menu
fixture_answer=2
ai_default_model_menu
fixture_answer=3
ai_default_model_menu
fixture_answer=4
ai_default_model_menu
'''
default_menu = menu_shell(default_menu_probe)
assert "SELECTED:ollama:qwen3.5:9b" in default_menu, default_menu
assert "SELECTED:llama.cpp:qwen4-35b-a3b" in default_menu, default_menu
assert "LIVE:select:fixture:latest" in default_menu, default_menu
assert default_menu.count("SELECTED:") == 2 and default_menu.count("LIVE:") == 1, default_menu

# The llama.cpp service menu offers the state-appropriate action and stays
# informational when no verified unit or an ambiguous state exists.
llama_menu_probe = r'''
fixture_log=$(mktemp)
fixture_counter=$(mktemp)
ai_llama_service_state() { printf '%s' "$fixture_state"; }
ai_llama_detect() {
    case "${1:-}" in
        --list) printf 'UNIT\tllama-a.service\tinactive\tdisabled\t127.0.0.1\t8081\nUNIT\tllama-b.service\tactive\tenabled\t127.0.0.1\t8082\n' ;;
        llama-a.service) printf 'UNIT\tllama-a.service\tinactive\tdisabled\t127.0.0.1\t8081\n' ;;
        *) return 1 ;;
    esac
}
clear_screen() { :; }
pause_menu() { :; }
ai_llama_service() { printf 'ACTION:%s\n' "$1"; }
single_select_menu() {
    local joined="" item calls
    for item in "${@:3}"; do joined+="$item|"; done
    # Labels go to the cumulative log; stdout stays the bare selection like
    # the real menu. The counter file survives the command-substitution
    # subshell, so the first call answers and later calls choose Back.
    printf 'TITLE:%s\nITEMS:%s\n' "$1" "$joined" >>"$fixture_log"
    calls=$(cat "$fixture_counter")
    calls=$((calls + 1))
    printf '%s' "$calls" >"$fixture_counter"
    if (( calls == 1 )); then printf '%s\n' "$fixture_answer"; else printf '%s\n' 1; fi
}
printf 0 >"$fixture_counter"
fixture_state=Running
fixture_answer=0
ai_llama_service_menu
printf 0 >"$fixture_counter"
fixture_state=Stopped
fixture_answer=0
ai_llama_service_menu
printf 0 >"$fixture_counter"
fixture_state=Failed
fixture_answer=0
ai_llama_service_menu
printf 0 >"$fixture_counter"
fixture_state=None
fixture_answer=0
ai_llama_service_menu
printf 0 >"$fixture_counter"
fixture_state=Ambiguous
fixture_answer=0
ai_llama_service_menu
cat "$fixture_log"
rm -f "$fixture_log" "$fixture_counter"
'''
llama_menu = menu_shell(llama_menu_probe)
assert "ITEMS:Stop llama.cpp service|Back|" in llama_menu, llama_menu
assert "ITEMS:Start llama.cpp service|Back|" in llama_menu, llama_menu
assert "ITEMS:Back|" in llama_menu, llama_menu
assert llama_menu.count("ACTION:") == 3, llama_menu
assert "ACTION:stop" in llama_menu and llama_menu.count("ACTION:start") == 2, llama_menu
assert "No verified llama-server user service" in llama_menu, llama_menu
assert "ITEMS:llama-a.service (Stopped)|llama-b.service (Running)|Back|" in llama_menu, llama_menu

# Strata lifecycle support is deliberately narrow: native status, confirmed
# interactive setup/start, and confirmed stop. Cancellation and a missing CLI
# perform no engine action, while native failures remain visible.
strata_probe = r'''
fixture_log=$(mktemp)
fixture_present=yes
fixture_confirm=yes
have() { [[ $fixture_present == yes ]]; }
timeout() { shift; "$@"; }
strata() {
    local IFS=' '
    printf 'STRATA:%s\n' "$*" >>"$fixture_log"
    case "$*" in
        "launch --status")
            if [[ ${fixture_status_failure:-no} == yes ]]; then return 1; fi
            printf 'Strata fixture: not serving\n' ;;
        "launch")
            if [[ ${fixture_start_failure:-no} == yes ]]; then return 1; fi
            printf 'Strata fixture native setup finished (serving not verified)\n' ;;
        "launch --stop")
            if [[ ${fixture_stop_failure:-no} == yes ]]; then return 1; fi
            printf 'Strata fixture stopped\n' ;;
        *) return 99 ;;
    esac
}
ai_confirm() { [[ $fixture_confirm == yes ]]; }
[[ $(ai_strata_backend_state) == 'CLI installed' ]]
ai_strata_service status
fixture_confirm=no
ai_strata_service start
fixture_confirm=yes
ai_strata_service stop
fixture_status_failure=yes
if (ai_strata_service status); then false; fi
fixture_present=no
[[ $(ai_strata_backend_state) == 'CLI not installed' ]]
if (ai_strata_service status); then false; fi
printf 'CALLS:\n'
cat "$fixture_log"
rm -f "$fixture_log"
'''
strata_backend = menu_shell(strata_probe)
assert strata_backend.count("STRATA:launch --status") == 2, strata_backend
assert "STRATA:launch\n" not in strata_backend, strata_backend
assert strata_backend.count("STRATA:launch --stop") == 1, strata_backend

# The menu separates saved presets from native setup and never installs Strata.
strata_menu_probe = r'''
fixture_log=$(mktemp)
fixture_counter=$(mktemp)
printf 0 >"$fixture_counter"
fixture_present=yes
fixture_confirm=yes
have() { [[ $fixture_present == yes ]]; }
timeout() { shift; "$@"; }
strata() { local IFS=' '; printf 'STRATA:%s\n' "$*" >>"$fixture_log"; }
ai_confirm() { [[ $fixture_confirm == yes ]]; }
clear_screen() { :; }
pause_menu() { :; }
ai_web_menu() { printf 'WEB:%s\n' "$1" >>"$fixture_log"; }
single_select_menu() {
    local calls joined="" item
    for item in "${@:3}"; do joined+="$item|"; done
    printf 'TITLE:%s\nITEMS:%s\n' "$1" "$joined" >>"$fixture_log"
    calls=$(cat "$fixture_counter")
    calls=$((calls + 1))
    printf '%s' "$calls" >"$fixture_counter"
    if (( calls == 1 )); then printf '%s\n' "$fixture_answer"; else printf '%s\n' 7; fi
}
fixture_answer=0
ai_strata_menu
printf 0 >"$fixture_counter"
fixture_confirm=no
fixture_answer=6
ai_strata_menu
printf 0 >"$fixture_counter"
fixture_answer=2
ai_strata_menu
printf 0 >"$fixture_counter"
fixture_answer=3
ai_strata_menu
cat "$fixture_log"
rm -f "$fixture_log" "$fixture_counter"
'''
strata_menu = menu_shell(strata_menu_probe)
assert "ITEMS:Native status|Start saved preset|Stop (confirmed)|Installation / hardware guidance|List saved presets|List native models|Open native setup (may download)|Back|" in strata_menu, strata_menu
assert strata_menu.count("STRATA:launch --status") == 1, strata_menu
assert "STRATA:launch\n" not in strata_menu, strata_menu
assert "STRATA:launch --stop" not in strata_menu, strata_menu
assert "WEB:Strata documentation" in strata_menu, strata_menu

preset_probe = r'''
have() { [[ $1 == strata ]]; }
timeout() { shift; "$@"; }
strata() { local IFS=' '; printf 'STRATA:%s\n' "$*"; }
ai_confirm() { [[ $fixture_confirm == yes ]]; }
fixture_confirm=no
ai_strata_start_preset "coding"
fixture_confirm=yes
ai_strata_start_preset "coding"
'''
preset_output = menu_shell(preset_probe)
assert preset_output.count("STRATA:launch --preset coding --plan") == 2
assert preset_output.count("STRATA:launch --preset coding --yes --no-tui") == 1
assert "--restart" not in preset_output
picker_probe = r'''
have() { [[ $1 == strata ]]; }
timeout() { shift; "$@"; }
strata() {
    local IFS=' '
    [[ "$*" == "launch --list-presets --output json" ]] || return 1
    printf '%s\n' "$fixture_json"
}
single_select_menu() {
    [[ $1 == "Start Strata preset" && $3 == "Qwen 4" && $4 == "Coding" && $5 == Back ]] || return 1
    printf '%s\n' "$fixture_choice"
}
ai_strata_start_preset() { printf 'SELECTED:<%s>\n' "$1"; }
fixture_json='{"schema_version":1,"ok":true,"presets":[{"name":"Qwen 4","api_key":"DO_NOT_PRINT"},{"name":"Coding"},{"name":"--restart"},{"name":"Coding"}]}'
fixture_choice=0
ai_strata_choose_preset
fixture_choice=1
ai_strata_choose_preset
fixture_choice=2
ai_strata_choose_preset
'''
picker = menu_shell(picker_probe)
assert picker.count("SELECTED:") == 2 and "SELECTED:<Qwen 4>" in picker and "SELECTED:<Coding>" in picker
assert "DO_NOT_PRINT" not in picker and "--restart" not in picker


performance_probe = r'''
ai_ollama_policy() { printf 'Backend: vulkan\nContext: 16384\n'; }
single_select_menu() { printf '%s\n' "$@" >&2; printf '4\n'; }
menu_choose() {
    local result_var="$1"
    shift 4
    printf '%s\n' "$@"
    printf -v "$result_var" '%s' 4
}
ai_inference_menu
'''
performance_output = menu_shell(performance_probe)
assert "GPU backend (vulkan)" in performance_output
assert "Server default context (16384)" in performance_output

# Basalt remains guidance-only. The hardware helper is stubbed here so this
# offline probe cannot inspect real GPU hardware; the integration fixture below
# exercises the actual read-only report through a mocked nvidia-smi.
basalt_probe = r'''
fixture_log=$(mktemp)
fixture_counter=$(mktemp)
printf 0 >"$fixture_counter"
fixture_present=no
have() { [[ $fixture_present == yes && $1 == "$fixture_command" ]]; }
ai_basalt_hardware_report() { printf 'HARDWARE:fixture\n'; }
clear_screen() { :; }
pause_menu() { :; }
ai_web_menu() { printf 'WEB:%s\n' "$1" >>"$fixture_log"; }
single_select_menu() {
    local calls joined="" item
    for item in "${@:3}"; do joined+="$item|"; done
    printf 'TITLE:%s\nITEMS:%s\n' "$1" "$joined" >>"$fixture_log"
    calls=$(cat "$fixture_counter")
    calls=$((calls + 1))
    printf '%s' "$calls" >"$fixture_counter"
    if (( calls == 1 )); then printf '%s\n' "$fixture_answer"; else printf '%s\n' 3; fi
}
fixture_command=basalt-inference
[[ $(ai_basalt_backend_state) == 'not installed' ]]
ai_basalt_status
if (ai_basalt_doctor); then false; fi
fixture_answer=0
ai_basalt_menu
printf 0 >"$fixture_counter"
fixture_answer=1
ai_basalt_menu
printf 0 >"$fixture_counter"
fixture_answer=2
ai_basalt_menu
fixture_present=yes
fixture_command=basalt
[[ $(ai_basalt_backend_state) == 'command available, unmanaged' ]]
fixture_command=basalt-inference
[[ $(ai_basalt_backend_state) == 'command available, unmanaged' ]]
cat "$fixture_log"
rm -f "$fixture_log" "$fixture_counter"
'''
basalt_backend = menu_shell(basalt_probe)
assert "ITEMS:Status / hardware guidance|Run native Basalt doctor|Installation / compatibility guidance|Back|" in basalt_backend, basalt_backend
assert "Basalt command is not installed" in basalt_backend, basalt_backend
assert "Basalt is user-installed" in basalt_backend, basalt_backend
assert "HARDWARE:fixture" in basalt_backend, basalt_backend
assert "WEB:Basalt documentation" in basalt_backend, basalt_backend

MOCK = r'''#!/usr/bin/env python3
import fcntl, json, os, pathlib, subprocess, sys, time
root = pathlib.Path(os.environ["AI_FIXTURE"])
state_path = root / "fixture.json"
# Concurrent probe processes also need to synchronize their initial read,
# not just the later read/modify/write section. Otherwise an unrelated mock
# may observe a truncated JSON file while a writer holds the exclusive lock.
with (root / "fixture.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_SH)
    state = json.loads(state_path.read_text())
    fcntl.flock(lock, fcntl.LOCK_UN)
command = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
def save():
    with (root / "fixture.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state_path.write_text(json.dumps(state))
        fcntl.flock(lock, fcntl.LOCK_UN)
def fail():
    sys.exit(1)
def emit(value):
    print(json.dumps(value))
def event(action, pkg):
    with (root / "pacman.log").open("a") as log:
        log.write(f"[2026-12-02T21:00:00-0500] [ALPM] {action} {pkg} (1.0-1)\n")
if command == "pacman-conf":
    assert args == ["LogFile"]
    print(root / "pacman.log")
elif command == "pacman":
    action, *rest = args
    pkg = rest[-1].split("/")[-1]
    if action in ("-Q", "-Qq"):
        if pkg not in state["packages"]:
            fail()
        print(pkg + (" 2.4.3-1" if action == "-Q" else ""))
    elif action == "-Si":
        if pkg in state.get("unavailable", []):
            fail()
    elif action == "-Qlq":
        print("/usr/bin/opencode")
        if state.get("package_launcher"):
            print("/usr/share/applications/vendor-opencode.desktop")
    else:
        fail()
elif command == "sudo":
    assert args.pop(0) == "--"
    executable = args.pop(0)
    if executable == "/usr/bin/pacman":
        action = args.pop(0)
        if state.get("transaction_failure"):
            fail()
        if action == "-S":
            assert args.pop(0) == "--needed"
            assert all(p.startswith("extra/") for p in args)
            for p in args:
                state["packages"].append(p.split("/")[-1])
                event("installed", p.split("/")[-1])
                if p.endswith("/openai-codex"):
                    (root / "bin/codex").symlink_to(root / "bin/mock")
        elif action == "-R":
            assert len(args) == 1
            state["packages"].remove(args[0])
            event("removed", args[0])
            if args[0] == "openai-codex":
                (root / "bin/codex").unlink()
        else:
            fail()
    elif executable == "/usr/bin/systemctl":
        if args in (["start", "ollama.service"], ["stop", "ollama.service"]):
            state["active"] = args[0] == "start"
        elif args == ["start", "tailscaled.service"]:
            state["tailscale_active"] = True
        elif args == ["start", "netbird@main.service"]:
            state["netbird_active"] = True
        elif args == ["stop", "awtarchy-ollama-wireguard.service"]:
            assert state.get("wireguard_proxy") and not state.get("wireguard_unmanaged")
            state.pop("wireguard_proxy")
        elif args == ["stop", "awtarchy-ollama-netbird.service"]:
            assert state.get("netbird_proxy") and not state.get("netbird_unmanaged")
            state.pop("netbird_proxy")
        elif args == ["stop", "awtarchy-ollama-lan.service"]:
            assert state.get("lan") and not state.get("lan_unmanaged")
            state.pop("lan")
        elif args[0] in ("enable", "disable") and args[1] in ("ollama.service", "tailscaled.service", "netbird@main.service"):
            state.setdefault("boot", {})[args[1]] = "enabled" if args[0] == "enable" else "disabled"
        else:
            fail()
    elif executable == "/usr/bin/systemd-run":
        assert "--property=DynamicUser=yes" in args and "--property=ProtectHome=yes" in args
        if "--unit=awtarchy-ollama-wireguard.service" in args:
            assert not state.get("wireguard_proxy")
            assert args[-3:] == ["/usr/bin/socat", "TCP4-LISTEN:11435,bind=10.77.0.1,reuseaddr,fork,range=10.77.0.2/32,max-children=16,so-bindtodevice=wg0", "TCP4:127.0.0.1:11434"]
            state["wireguard_proxy"] = args[-2]
        elif "--unit=awtarchy-ollama-netbird.service" in args:
            assert not state.get("netbird_proxy")
            assert args[-3:] == ["/usr/bin/socat", "TCP4-LISTEN:11435,bind=100.80.10.20,reuseaddr,fork,range=100.80.0.0/16,max-children=16,so-bindtodevice=wt0", "TCP4:127.0.0.1:11434"]
            state["netbird_proxy"] = args[-2]
        else:
            assert "--unit=awtarchy-ollama-lan.service" in args and not state.get("lan")
            assert args[-3:] == ["/usr/bin/socat", "TCP4-LISTEN:11435,bind=192.168.50.10,reuseaddr,fork,range=192.168.50.0/24,max-children=16", "TCP4:127.0.0.1:11434"]
            state["lan"] = args[-2]
    elif executable == "/usr/bin/netbird":
        assert args == ["up"] and state.get("netbird_active")
        state["netbird_state"] = "Connected"
    elif executable == "/usr/bin/tailscale":
        if args == ["up"]:
            state["tailnet_backend"] = "Running"
        elif args == ["serve", "--bg", "--tcp=11435", "tcp://127.0.0.1:11434"]:
            tcp = state.setdefault("serve_config", {}).setdefault("TCP", {})
            assert "11435" not in tcp
            if state.get("serve_failure"):
                fail()
            tcp["11435"] = {"TCPForward": "127.0.0.1:11434"}
        elif args == ["serve", "--tcp=11435", "off"]:
            assert state["serve_config"]["TCP"]["11435"] == {"TCPForward": "127.0.0.1:11434"}
            del state["serve_config"]["TCP"]["11435"]
        else:
            fail()
    else:
        fail()
    state["transactions"].append([executable, *sys.argv[3:]])
    save()
elif command == "systemctl":
    if args[:1] == ["--user"]:
        # User-level llama.cpp fixture: native systemd metadata only.
        uargs = args[1:]
        units = state.get("llama_units", [])
        def llama_find(name):
            return next((u for u in units if u["unit"] == name), None)
        if uargs[:1] in (["list-units"], ["list-unit-files"]):
            listing = uargs[0] == "list-units"
            expected = (["list-units", "--all", "--type=service", "--plain", "--no-legend"] if listing
                        else ["list-unit-files", "--type=service", "--plain", "--no-legend"])
            assert uargs == expected, uargs
            for u in units:
                if listing and (u.get("transient") is not True and u.get("loaded") is False):
                    continue
                if not listing and u.get("transient") is True:
                    continue
                if listing:
                    print(f"{u['unit']} loaded {u['active']} servers fixture")
                else:
                    print(f"{u['unit']} simple {u['file']} - -")
            sys.exit(0)
        if uargs[0] == "show":
            if "-p" in uargs:
                name = uargs[1]
                prop = uargs[uargs.index("-p") + 1]
                assert uargs[-1] == "--value" and prop in ("ExecStart", "ActiveState"), uargs
                u = llama_find(name)
                if prop == "ExecStart":
                    if u is not None:
                        print("{ path=" + u["exec"].split()[0] + " ; argv[]=" + u["exec"] + " ; ignore_errors=no ; }")
                    else:
                        print("")
                else:
                    print(u["active"] if u is not None else "")
                sys.exit(0)
            assert uargs[1:3] == ["--all", "--property=Id,Names,LoadState,ActiveState,UnitFileState,ExecStart"], uargs
            missing = False
            for name in uargs[3:]:
                if state.get("llama_partial_show") and len(uargs[3:]) > 1 and name == "unrelated.service":
                    missing = True
                    continue
                if name.endswith("@.service"):
                    fail()
                u = llama_find(name)
                if u is None:
                    print(f"Id={name}")
                    print("LoadState=not-found")
                    print("ActiveState=")
                    print("UnitFileState=")
                    print("ExecStart=")
                else:
                    print("ExecStart={ path=" + u["exec"].split()[0] + " ; argv[]=" + u["exec"] + " ; ignore_errors=no ; }")
                    print(f"Id={name}")
                    print("LoadState=loaded")
                    print(f"ActiveState={u['active']}")
                    print(f"UnitFileState={u['file']}")
                print()
            if missing:
                fail()
            if state.get("llama_mutate_after_show"):
                # Simulate the unit changing between detection and action.
                state.pop("llama_mutate_after_show")
                target = llama_find(state.get("llama_mutate_unit", ""))
                if target is not None:
                    if state.get("llama_mutate_remove"):
                        units.remove(target)
                    else:
                        target["exec"] = state.get("llama_mutate_exec", "/usr/bin/other-binary --port 1")
                save()
            sys.exit(0)
        if uargs[0] in ("start", "stop", "restart") and len(uargs) == 2:
            u = llama_find(uargs[1])
            if u is None:
                fail()
            if uargs[0] == "start" and state.get("llama_start_failure"):
                fail()
            if uargs[0] == "start" and state.get("llama_stays_failed"):
                sys.exit(0)
            u["active"] = "inactive" if uargs[0] == "stop" else "active"
            state.setdefault("llama_actions", []).append([uargs[0], uargs[1]])
            save()
            sys.exit(0)
        fail()
    if args[0] == "is-active":
        active = (state["active"] if args[-1] == "ollama.service" else
                  state.get("netbird_active", False) if args[-1] == "netbird@main.service" else
                  state.get("tailscale_active", False))
        if "--quiet" not in args:
            print("active" if active else "inactive")
        sys.exit(0 if active else 3)
    if args[0] == "is-enabled":
        value = state.get("boot", {}).get(args[-1], "disabled")
        print(value)
        sys.exit(0 if value == "enabled" else 1)
    if args[:4] == ["show", "-p", "LoadState", "--value"]:
        assert args[-1] in ("netbird@main.service", "netbird.service")
        print("loaded" if args[-1] == "netbird@main.service" and state.get("netbird_installed") else "not-found")
    elif args[:2] == ["show", "awtarchy-ollama-wireguard.service"]:
        if not state.get("wireguard_proxy"):
            print("LoadState=not-found")
        else:
            print("LoadState=loaded\nActiveState=active\nTransient=yes")
            print("Description=Other service" if state.get("wireguard_unmanaged") else "Description=Awtarchy Ollama WireGuard proxy")
            print("ExecStart={ path=/usr/bin/socat ; argv[]=/usr/bin/socat " + state["wireguard_proxy"] + " TCP4:127.0.0.1:11434 ; ignore_errors=no ; }")
    elif args[:2] == ["show", "awtarchy-ollama-netbird.service"]:
        if not state.get("netbird_proxy"):
            print("LoadState=not-found")
        else:
            print("LoadState=loaded\nActiveState=active\nTransient=yes")
            print("Description=Other service" if state.get("netbird_unmanaged") else "Description=Awtarchy Ollama NetBird proxy")
            print("ExecStart={ path=/usr/bin/socat ; argv[]=/usr/bin/socat " + state["netbird_proxy"] + " TCP4:127.0.0.1:11434 ; ignore_errors=no ; }")
    elif args[:2] == ["show", "awtarchy-ollama-lan.service"]:
        if not state.get("lan"):
            print("LoadState=not-found")
        else:
            print("LoadState=loaded\nActiveState=active\nTransient=yes")
            print("Description=Other service" if state.get("lan_unmanaged") else "Description=Awtarchy Ollama LAN proxy")
            print("ExecStart={ path=/usr/bin/socat ; argv[]=/usr/bin/socat " + state["lan"] + " TCP4:127.0.0.1:11434 ; ignore_errors=no ; }")
    else:
        assert args == ["show", "-p", "ActiveState", "--value", "ollama.service"]
        print("active" if state["active"] else "inactive")
elif command == "ss":
    assert args[:2] == ["-H", "-ltn"]
    if args[-1] == "sport = :11435":
        if state.get("netbird_proxy"):
            print("LISTEN 0 4096 100.80.10.20:11435 0.0.0.0:*")
        if state.get("wireguard_proxy"):
            print("LISTEN 0 4096 10.77.0.1:11435 0.0.0.0:*")
    else:
        assert args[-1] == "sport = :11434"
        print("LISTEN 0 4096 " + ("0.0.0.0:11434" if state.get("wildcard") else "127.0.0.1:11434") + " 0.0.0.0:*")
elif command == "ip":
    assert args in (["-j", "-4", "address", "show", "up", "scope", "global"], ["-j", "-d", "-4", "address", "show", "up", "scope", "global"])
    interfaces = [{"ifname": "eth0", "addr_info": [{"family": "inet", "scope": "global", "local": ip, "prefixlen": mask}
        for ip, mask in (("192.168.50.10", 24), ("100.64.0.10", 32), ("8.8.8.8", 24), ("10.0.0.1", 8))]}]
    if state.get("netbird_installed") and not state.get("netbird_missing_ip"):
        interfaces.append({"ifname": "wt0", "addr_info": [{"family": "inet", "scope": "global", "local": "100.80.10.20", "prefixlen": 16}]})
    if state.get("wireguard_active"):
        interfaces.append({"ifname": "wg0", "linkinfo": {"info_kind": "wireguard"}, "addr_info": [{"family": "inet", "scope": "global", "local": "10.77.0.1", "prefixlen": 32}]})
        if state.get("wireguard_duplicate"):
            interfaces.append({"ifname": "other", "addr_info": [{"family": "inet", "scope": "global", "local": "10.77.0.1", "prefixlen": 32}]})
    emit(interfaces)
elif command == "netbird":
    assert args == ["status", "--json"]
    current = state.get("netbird_state", "NeedsLogin")
    emit({"daemonStatus": current, "management": {"connected": current == "Connected"},
          "netbirdIp": state.get("netbird_ip", "100.80.10.20/16")})
elif command == "tailscale":
    if args == ["status", "--json"]:
        emit({"BackendState": state.get("tailnet_backend", "Running"), "Self": {"ID": state.get("tailnet_id", "nodeFixture")}, "TailscaleIPs": ["100.64.10.20", "fd7a:115c:a1e0::1"]})
    elif args == ["serve", "status", "--json"]:
        emit(state.get("serve_config", {}))
    else:
        fail()
elif command == "curl":
    assert args[0] == "--disable"
    assert "--globoff" in args
    url = args[-1]
    if url == "https://raw.githubusercontent.com/dillacorn/LLM-personality/main/README.md":
        if (root / "personality-offline").exists():
            fail()
        sys.stdout.write((root / "personality.md").read_text() + "\n200")
        sys.exit(0)
    if url.endswith("/v1/models"):
        # Bounded OpenAI-compatible models probe for an eligible local provider.
        # Concurrent CLI probes share the fixture, so serialize read/modify/write.
        with (root / "fixture.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state.clear()
            state.update(json.loads(state_path.read_text()))
            state.setdefault("probes", []).append(url)
            state_path.write_text(json.dumps(state))
            fcntl.flock(lock, fcntl.LOCK_UN)
        if state.get("offline"):
            fail()
        if state.get("models_invalid"):
            emit({"object": "list", "data": [{"id": 5, "object": "model"}]})
            sys.exit(0)
        served = state.get("served_models", {}).get(url)
        if served is None:
            fail()
        emit({"object": "list", "data": [{"id": name, "object": "model"} for name in served]})
        sys.exit(0)
    assert url.startswith(state["endpoint"] + "/api/") or (state.get("lan") and url == "http://192.168.50.10:11435/api/version"), (url, state["endpoint"], args, os.getpid(), state_path)
    route = url.split("/api/")[-1]
    payload = json.loads(args[args.index("-d") + 1]) if "-d" in args else {}
    with (root / "fixture.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = json.loads(state_path.read_text())
        current.setdefault("requests", []).append([route, payload])
        state_path.write_text(json.dumps(current))
        fcntl.flock(lock, fcntl.LOCK_UN)
    if current.get("offline"):
        fail()
    if route == "version":
        emit({"version": "fixture"})
    elif route in ("tags", "ps"):
        names = current["models"] if route == "tags" else current["loaded"]
        emit({"models": [{"name": name, "size": 5368709120, "size_vram": 4294967296} for name in names]})
    elif route == "show":
        if payload["model"] not in state["models"]:
            fail()
        emit({"capabilities": ["completion", "tools", "vision"]})
    elif route == "pull":
        assert payload["stream"] is True
        emit({"status": "downloading", "completed": 4, "total": 8})
        if state.get("pull_failure"):
            emit({"error": "fixture"})
        else:
            state["models"].append(payload["model"])
            save()
            emit({"status": "success"})
    elif route == "delete":
        assert "-X" in args and args[args.index("-X") + 1] == "DELETE"
        state["models"].remove(payload["model"])
        save()
    elif route == "generate":
        assert payload["stream"] is False
        if "prompt" in payload:
            assert payload["prompt"] == "Reply with the word OK."
            assert payload["options"] == {"num_predict": 512}
            assert payload["model"] in state["models"]
            emit({"done": not state.get("inference_failure"), "response": "OK", "eval_count": 1})
        else:
            assert payload["keep_alive"] == 0
            state["loaded"].remove(payload["model"])
            save()
            emit({"done": True})
    else:
        fail()
elif command == "npm":
    if args == ["--version"]:
        print(state.get("npm_version", "12.2.3"))
        sys.exit(0)
    action, *rest = args
    assert action in ("install", "uninstall")
    assert rest[:2] == ["--global", "--prefix"]
    prefix = pathlib.Path(rest[2])
    assert prefix.parent == root / "home/data/awtarchy/ai-clients"
    packages = {"claude": "@anthropic-ai/claude-code", "gemini": "@google/gemini-cli", "copilot": "@github/copilot"}
    assert prefix.name in packages
    package = packages[prefix.name]
    native = prefix / "bin" / prefix.name
    if action == "install":
        flags = ["--registry=https://registry.npmjs.org/", "--include=optional"]
        if int(state.get("npm_version", "12.2.3").split(".")[0]) >= 12:
            flags.append("--allow-scripts=" + package)
        assert rest[3:-1] == flags + ["--"]
        assert rest[-1].startswith(package + "@")
        native.parent.mkdir(exist_ok=True)
        if not native.exists():
            native.symlink_to(root / "bin/mock")
    else:
        assert rest[3:] == ["--", package]
        native.unlink()
    state.setdefault("npm_transactions", []).append(args)
    save()
elif command in ("codex", "claude", "gemini", "copilot"):
    if args == ["--version"] and state.get("broken_native_client") == command:
        print("native binary not installed", file=sys.stderr)
        fail()
    print("native client", command, *args)
elif command == "xdg-open":
    assert len(args) == 1 and args[0].startswith("https://")
    state.setdefault("browser_urls", []).append(args[0])
    save()
    if state.get("browser_failure"):
        fail()
elif command == "foot":
    assert args == ["--override=colors-dark.alpha=1.0",
                    "--override=colors-light.alpha=1.0",
                    "--hold", "opencode", "pair", "--remote"], args
    state.setdefault("pair_windows", []).append(args)
    save()
    if state.get("foot_launch_failure"):
        sys.exit(230)
    sys.exit(subprocess.call(args[3:]))
elif command == "opencode":
    if args == ["pair", "--help"]:
        print("Usage: pair --remote" if state.get("remote_supported", True) else "Usage: pair")
    elif args == ["service", "get", "remote"]:
        print(state.get("remote_setting", "false"))
    elif args == ["service", "set", "remote", "false"]:
        state.setdefault("remote_calls", []).append(args)
        state["remote_setting"] = "false"
        save()
    elif args == ["pair", "--remote"]:
        state.setdefault("remote_calls", []).append(args)
        state["remote_setting"] = "true"
        save()
        print("native pairing QR fixture (no credential)")
        sys.exit(state.get("pair_returncode", 0))
    else:
        print("native OpenCode", *args)
        sys.exit(state.get("opencode_returncode", 0))
elif command == "strata":
    with (root / "fixture.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state.clear()
        state.update(json.loads(state_path.read_text()))
        state.setdefault("strata_actions", []).append(args)
        state_path.write_text(json.dumps(state))
        fcntl.flock(lock, fcntl.LOCK_UN)
    if args == ["launch", "--status", "--output", "json"]:
        if state.get("strata_status_failure"):
            fail()
        if state.get("strata_status_invalid"):
            print("not json")
            sys.exit(0)
        running = []
        if state.get("strata_running"):
            if state.get("strata_slow_status"):
                time.sleep(2.2)
            running.append({"name": state.get("strata_launch_name", "fixture"), "profile": "launch-fixture",
                            "state": "ready", "port": 8080,
                            "url": "http://127.0.0.1:8080",
                            "host": "127.0.0.1", "config": "fixture"})
        emit({"schema_version": 1, "ok": True, "running": running})
    elif args == ["launch", "--status"]:
        if state.get("strata_status_failure"):
            fail()
        print("Strata fixture: " + ("serving" if state.get("strata_running") else "not serving"))
    elif args == ["launch"]:
        if state.get("strata_start_failure"):
            fail()
        state["strata_running"] = True
        save()
        print("Strata fixture native setup finished (serving not verified)")
    elif args == ["launch", "--stop"]:
        if state.get("strata_stop_failure"):
            fail()
        state["strata_running"] = False
        save()
        print("Strata fixture stopped")
    else:
        fail()
elif command in ("basalt-inference", "basalt"):
    if args == ["doctor"]:
        state.setdefault("basalt_actions", []).append(args)
        save()
        if state.get("basalt_doctor_failure"):
            fail()
        print("Basalt fixture doctor: requirements not managed by Awtarchy")
    else:
        fail()
elif command == "nvidia-smi":
    if "--query-gpu=name,compute_cap,driver_version,memory.total" in args:
        if state.get("nvidia_query_failure"):
            fail()
        print(state.get("nvidia_gpu", "Fixture Blackwell, 12.0, 580.0, 24000"))
    elif "--query-gpu=name,driver_version,memory.total" in args:
        print(state.get("nvidia_gpu_fallback", "Fixture GPU, 580.0, 24000"))
    else:
        fail()
else:
    fail()
'''

# Execute the embedded recommendation implementation with hardware fixtures.
recommend_ns = {"__name__": "fixture"}
recommend_source = CLI.read_text().split("<<'AWTARCHY_RECOMMEND_PY'\n", 1)[1].split("\nAWTARCHY_RECOMMEND_PY\n", 1)[0]
exec(compile(recommend_source, "ai-recommend", "exec"), recommend_ns)
gib = recommend_ns["GIB"]
hw = dict(cpu="fixture", ram=32*gib, available=22*gib,
          gpus=[dict(name="RX 6800 XT", identity="gpu", backend="vulkan", total=16*gib, free=13*gib)])
snapshot = dict(tags={"models":[
    {"name":"qwen3.5:9b","size":6600000000,"digest":"fixture"},
    {"name":"devstral-small-2:24b","size":15000000000},
    {"name":"cloud:cloud","size":1},
    {"name":"unknown:latest","size":1000}]}, loaded={"models":[]},
    metadata={"qwen3.5:9b":{"capabilities":["completion","tools","vision"],"context":262144},
              "devstral-small-2:24b":{"capabilities":["completion","tools"],"context":262144}},
    online=True)
recommend = recommend_ns["plan"]
result = recommend(hw, snapshot, {})
assert result["backend"] == "vulkan"
best = next(row for row in result["rows"] if row["recommended"])
assert best["name"] == "qwen3.5:9b" and best["context"] == 16384 and best["installed"]
assert not next(row for row in result["rows"] if row["name"] == "devstral-small-2:24b")["recommended"]
assert not next(row for row in result["rows"] if row["name"] == "unknown:latest")["eligible"]
assert all(row["name"] != "cloud:cloud" for row in result["rows"])
# Task profiles and memory pressure affect the actual recommendation.
assert best["estimated"] > best["size"]
for purpose in ("chat", "vision", "fast"):
    selected = next(row for row in recommend(hw, snapshot, {}, purpose)["rows"] if row["recommended"])
    assert selected["estimated"] > selected["size"]
    if purpose == "vision":
        assert selected["name"].startswith("qwen3.5:")
    if purpose == "fast":
        assert selected["size"] < best["size"] and selected["context"] == 4096
large = dict(hw, gpus=[dict(hw["gpus"][0], total=32*gib, free=29*gib)])
assert next(row for row in recommend(large, snapshot, {}, "coding")["rows"] if row["recommended"])["name"] in ("qwen3-coder:30b", "devstral-small-2:24b")
assert next(row for row in recommend(large, snapshot, {}, "chat")["rows"] if row["recommended"])["name"] == "qwen3.5:27b"
low = dict(hw, gpus=[], available=2*gib)
assert not any(row["recommended"] for row in recommend(low, snapshot, {}, "coding")["rows"])
vision_rows = recommend(hw, snapshot, {}, "vision")["rows"]
assert not next(row for row in vision_rows if row["name"] == "devstral-small-2:24b")["eligible"]
assert recommend_ns["estimated_bytes"](gib, 16384, {}, "coding") > recommend_ns["estimated_bytes"](gib, 4096, {}, "coding")
assert recommend_ns["estimated_bytes"](gib, 4096, {"kv":{"layers":64,"heads":16,"key":128,"value":128}}, "coding") > recommend_ns["estimated_bytes"](gib, 4096, {}, "coding")
hw["gpus"][0]["free"] = 7*gib
snapshot["loaded"]["models"] = [{"name":"qwen3.5:9b","size_vram":6*gib}]
assert next(row for row in recommend(hw, snapshot, {})["rows"] if row["recommended"])["name"] == "qwen3.5:9b"
cpu = dict(hw, gpus=[], available=8*gib)
assert recommend(cpu, snapshot, {})["backend"] == "cpu"
assert not any(row["recommended"] and row["size"] > 4*gib for row in recommend(cpu, snapshot, {})["rows"])
with tempfile.TemporaryDirectory() as history_temp:
    state_dir = Path(history_temp) / "history"
    snapshot["loaded"]["models"][0].update(size=6*gib, context_length=16384)
    recommend_ns["remember"](state_dir, hw, "qwen3.5:9b", "vulkan", snapshot)
    history = recommend_ns["read_history"](state_dir)
    assert history["context"] == 16384 and history["vram"] == 6*gib
    assert "tested 16384" in next(row for row in recommend(hw, snapshot, history)["rows"] if row["name"] == "qwen3.5:9b")["description"]

# Exercise the exact embedded policy implementation on isolated files. Only
# systemd and API readiness are replaced, not ownership or transaction logic.
policy_ns = {"__name__": "fixture"}
policy_source = CLI.read_text().split("<<'AWTARCHY_OLLAMA_POLICY_PY'\n", 1)[1].split("\nAWTARCHY_OLLAMA_POLICY_PY\n", 1)[0]
exec(compile(policy_source, "ollama-policy", "exec"), policy_ns)
with tempfile.TemporaryDirectory() as policy_temp:
    policy_base = Path(policy_temp)
    persistent = policy_base / "persistent"
    runtime = policy_base / "runtime"
    persistent.mkdir()
    runtime.mkdir()
    temporary_override = runtime / "99-vulkan-test.conf"
    temporary_override.write_bytes(policy_ns["TEST_OVERRIDE"])
    policy_ns.update(OWNER=os.getuid(), PERSISTENT=persistent, TEMPORARY=temporary_override)
    calls = []
    def fixture_systemctl(*args):
        calls.append(args)
        return "active" if args[0] == "show" else ""
    policy_ns.update(systemctl=fixture_systemctl, wait_api=lambda: None)
    apply_policy = policy_ns["apply"]
    backend_file = policy_ns["policy_path"]("backend")
    context_file = policy_ns["policy_path"]("context")
    unrelated = persistent / "override.conf"
    unrelated.write_text("[Service]\nEnvironment=OLLAMA_HOST=127.0.0.1:11434\n")
    apply_policy("backend", "vulkan")
    assert not temporary_override.exists()
    assert b'ROCR_VISIBLE_DEVICES="-1"' not in backend_file.read_bytes()
    assert b'Environment="ROCR_VISIBLE_DEVICES=-1"' in backend_file.read_bytes()
    assert ("restart", "ollama.service") in calls
    apply_policy("context", "16384")
    assert b'OLLAMA_CONTEXT_LENGTH=16384' in context_file.read_bytes()
    original_backend = backend_file.read_bytes()
    original_context = context_file.read_bytes()
    calls.clear()
    apply_policy("recommended", "cpu", "4096")
    assert calls.count(("restart", "ollama.service")) == 1
    apply_policy("recommended", "vulkan", "16384")
    assert backend_file.read_bytes() == original_backend and context_file.read_bytes() == original_context
    def fail_once():
        policy_ns["wait_api"] = lambda: None
        raise ValueError("Fixture API failure")
    policy_ns["wait_api"] = fail_once
    try:
        apply_policy("backend", "cpu")
    except ValueError:
        pass
    else:
        raise AssertionError("Failed API startup was accepted")
    assert backend_file.read_bytes() == original_backend
    assert context_file.read_bytes() == original_context
    temporary_override.write_text("custom")
    try:
        apply_policy("backend", "auto")
    except ValueError:
        pass
    else:
        raise AssertionError("Unmanaged override was removed")
    assert temporary_override.read_text() == "custom"
    temporary_override.unlink()
    apply_policy("backend", "auto")
    assert not backend_file.exists() and context_file.read_bytes() == original_context
    apply_policy("context", "auto")
    assert not context_file.exists()
    backend_file.symlink_to(unrelated)
    try:
        apply_policy("backend", "cpu")
    except OSError:
        pass
    else:
        raise AssertionError("Symlink override was accepted")
    assert unrelated.read_text() == "[Service]\nEnvironment=OLLAMA_HOST=127.0.0.1:11434\n"

with tempfile.TemporaryDirectory() as temporary:
    base = Path(temporary)
    home = base / "home"
    home.mkdir()
    bins = base / "bin"
    bins.mkdir()
    mock = bins / "mock"
    mock.write_text(MOCK)
    mock.chmod(0o755)
    for name in ("pacman", "pacman-conf", "sudo", "systemctl", "curl", "npm", "ss", "ip", "xdg-open"):
        (bins / name).symlink_to(mock)
    env = os.environ.copy()
    for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "COPILOT_HOME"):
        env.pop(key, None)
    # Build a hermetic system PATH that reproduces the Debian integration CI
    # container (validate-private-source.yml) the suite is written against, so
    # it neither depends on nor is perturbed by whatever a developer host has
    # installed. Two groups of host executables leak into the CLI's command -v /
    # have detection and must be hidden:
    #   1. AI clients/backends (OpenCode, Codex, Claude, Gemini, Copilot,
    #      Ollama, Strata, Basalt, llama.cpp). Their presence changes the
    #      install/cancel/upgrade/launcher paths under test; the suite creates
    #      its own stubs in `bins` when it needs one (e.g. opencode, foot).
    #   2. Network agents and compositor/terminal/notification/PCI/GPU tools
    #      that the CLI probes (tailscale, netbird, foot, hyprctl, notify-send,
    #      lspci, maccel, nvidia-smi) but that CI does not install. Leaving them
    #      visible makes host-specific branches diverge from CI - e.g. an
    #      installed tailscale turns the tailnet share probe into a live identity
    #      read, and lspci flips NVIDIA hardware detection from "unknown" to
    #      "absent". Every tool CI installs (jq, curl, flock, python3,
    #      desktop-file-validate, git, nodejs, sudo, ...) is deliberately NOT
    #      hidden, because the CLI and these checks require them; hiding jq, for
    #      instance, would break model management.
    # Symlink every other host executable into clean_bins so those required
    # tools plus the rest of the host toolchain stay available. This weakens no
    # assertion: a suite that is green in a container lacking these binaries
    # cannot require them. Backend *service* state is decided by the MOCK
    # systemctl/have stubs above, never by a live process scan, so host services
    # that happen to be running cannot leak either.
    hidden_binaries = {
        # AI clients and inference backends.
        "opencode", "codex", "claude", "gemini", "copilot", "ollama",
        "strata", "basalt", "basalt-inference", "llama-server", "llama-cli",
        # Network agents and CLI-probed desktop/GPU tools absent from CI.
        "tailscale", "netbird", "foot", "hyprctl", "notify-send", "lspci",
        "maccel", "nvidia-smi",
    }
    clean_bins = base / "clean-bin"
    clean_bins.mkdir()
    for directory_text in env["PATH"].split(":"):
        directory = Path(directory_text)
        if not directory.is_dir():
            continue
        try:
            entries = list(directory.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.name in hidden_binaries:
                continue
            try:
                if not entry.is_file() or not os.access(entry, os.X_OK):
                    continue
                target = clean_bins / entry.name
                if not target.exists():
                    target.symlink_to(entry)
            except OSError:
                continue
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
               XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"),
               XDG_DATA_DIRS=str(base / "system-data"),
               PATH=str(bins) + ":" + str(clean_bins), AI_FIXTURE=str(base))
    # Issue #72: deterministic offline GPU sensors for the read-only thermal
    # snapshot section. The fixture root override is guarded by the CLI to
    # user-owned absolute directories outside the real /sys tree.
    thermal_hwmon = base / "thermal-hwmon" / "hwmon0"
    thermal_hwmon.mkdir(parents=True)
    (thermal_hwmon / "name").write_text("amdgpu\n")
    (thermal_hwmon / "temp1_input").write_text("51000\n")
    (thermal_hwmon / "temp1_crit").write_text("100000\n")
    (thermal_hwmon / "pwm1").write_text("30\n")
    (thermal_hwmon / "pwm1_enable").write_text("2\n")
    (thermal_hwmon / "pwm1_max").write_text("255\n")
    (thermal_hwmon / "fan1_input").write_text("900\n")
    env["AWTARCHY_THERMAL_HWMON_ROOT"] = str(base / "thermal-hwmon")
    fixture = base / "fixture.json"
    initial = dict(packages=[], active=False, transactions=[], requests=[],
                   endpoint="http://127.0.0.1:11434", models=[], loaded=[])
    fixture.write_text(json.dumps(initial))
    (base / "pacman.log").touch()
    upstream = base / "personality.md"
    upstream_offline = base / "personality-offline"
    fixture_prompt = "Purpose:\nFixture for evidence-first instructions.\n\nGuardrails:\nPreserve user files and validate all required changes.\n\nCommunication:\nBe concise."
    def personality_readme(prompt):
        return f"# LLM Personality\n\nCharacter count: **{len(prompt):,}**\n\n```text\n{prompt}\n```\n"
    upstream.write_text(personality_readme(fixture_prompt))

    def state():
        return json.loads(fixture.read_text())

    def change(**values):
        with (base / "fixture.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            current = state()
            current.update(values)
            fixture.write_text(json.dumps(current))
            fcntl.flock(lock, fcntl.LOCK_UN)

    def run(*args, answer="", ok=True):
        result = subprocess.run(["bash", str(CLI), "ai", *args], env=env,
                                input=answer, text=True, capture_output=True, timeout=20)
        assert (result.returncode == 0) == ok, (args, result.returncode, result.stdout, result.stderr)
        return result.stdout + result.stderr

    launcher = home / "data/applications/opencode.desktop"
    new_launcher = launcher.with_name("opencode-new.desktop")
    config = home / "config/opencode/opencode.json"
    records = home / "state/awtarchy/ai-packages"
    new_marker = records / new_launcher.name
    personality = home / "config/opencode/AGENTS.md"

    # Cancel, fail and install without any model or service side effects.
    run("install", "opencode")
    assert not state()["packages"] and not launcher.exists() and not personality.exists()
    change(transaction_failure=True)
    run("install", "opencode", answer="y\n", ok=False)
    assert not (records / "opencode").exists() and not personality.exists()
    change(transaction_failure=False)
    run("install", "opencode", answer="y\n")
    assert state()["packages"] == ["opencode"]
    assert "Exec=foot --app-id=opencode awtarchy ai launch --return-menu --continue\n" in launcher.read_text()
    assert not new_launcher.exists() and not new_marker.exists()
    cli_settings_path = config.with_name("cli.json")
    assert json.loads(cli_settings_path.read_text())["theme"] == {"name": "system", "mode": "system"}
    cli_settings_path.write_text(json.dumps({"theme": {"name": "tokyonight", "mode": "dark"}, "attention": {"notifications": False}}))
    theme_before = cli_settings_path.read_bytes()
    run("install", "opencode")
    assert cli_settings_path.read_bytes() == theme_before
    run("launchers", "sync")
    assert cli_settings_path.read_bytes() == theme_before
    cli_settings_path.write_text('{"attention":{"notifications":false}}\n')
    native_default = cli_settings_path.read_bytes()
    run("launchers", "sync")
    run("install", "opencode")
    assert cli_settings_path.read_bytes() == native_default
    cli_settings_path.write_bytes(theme_before)
    assert "Custom / native" in run("preferences", "theme")
    run("preferences", "theme", "system")
    assert json.loads(cli_settings_path.read_text()) == {"theme": {"name": "system", "mode": "system"}, "attention": {"notifications": False}}
    assert "System" in run("preferences", "theme")
    assert not new_launcher.exists() and not new_marker.exists()
    subprocess.run(["desktop-file-validate", str(launcher)], check=True)
    # Upgrade only a stock previously owned launcher, never a customized one.
    stock = launcher.read_bytes()
    legacy = stock.replace(b"Comment=Resume the latest OpenCode session", b"Comment=AI-assisted development in the terminal").replace(b" awtarchy ai launch --return-menu --continue", b" /usr/bin/opencode")
    launcher.write_bytes(legacy)
    run("install", "opencode")
    assert launcher.read_bytes() == stock and not new_launcher.exists()
    launcher.write_bytes(stock.replace(b" --return-menu", b""))
    new_stock = stock.replace(b"Name=OpenCode\n", b"Name=OpenCode (New Session)\n").replace(
        b"Comment=Resume the latest OpenCode session", b"Comment=Start a new OpenCode conversation"
    ).replace(b" --continue\n", b" --new\n")
    # All three previously shipped byte-exact templates are retired, including
    # their ownership records. Repeated sync must not recreate them.
    for old_new in (new_stock, new_stock.replace(b" --return-menu", b""),
                    new_stock.replace(b"awtarchy ai launch --return-menu --new", b"/usr/bin/opencode")):
        new_launcher.write_bytes(old_new)
        new_marker.write_text(new_launcher.name + "\n")
        run("launchers", "sync")
        assert launcher.read_bytes() == stock
        assert not new_launcher.exists() and not new_marker.exists()
    run("launchers", "sync")
    assert not new_launcher.exists() and not new_marker.exists()

    # Preserve modified, independently owned, symlinked and vendor entries.
    custom_new = new_stock + b"X-Custom=true\n"
    new_launcher.write_bytes(custom_new)
    new_marker.write_text(new_launcher.name + "\n")
    run("launchers", "sync")
    assert new_launcher.read_bytes() == custom_new and not new_marker.exists()
    new_launcher.write_bytes(new_stock)
    run("launchers", "sync")
    assert new_launcher.read_bytes() == new_stock and not new_marker.exists()
    new_launcher.unlink()
    symlink_target = base / "personal-new.desktop"
    symlink_target.write_bytes(new_stock)
    new_launcher.symlink_to(symlink_target)
    new_marker.write_text(new_launcher.name + "\n")
    run("launchers", "sync")
    assert new_launcher.is_symlink() and symlink_target.read_bytes() == new_stock
    assert not new_marker.exists()
    new_launcher.unlink()
    vendor_new = base / "system-data/applications/opencode-new.desktop"
    vendor_new.parent.mkdir(parents=True, exist_ok=True)
    vendor_new.write_bytes(new_stock)
    run("launchers", "sync")
    assert vendor_new.read_bytes() == new_stock and not new_launcher.exists()
    vendor_new.unlink()
    assert not state()["requests"] and not state()["active"] and not config.exists()
    policy = personality.read_bytes()
    assert policy == (fixture_prompt + "\n").encode()
    newer = fixture_prompt + "\nRefreshed guidance."
    upstream.write_text(personality_readme(newer))
    run("personality", "update")
    assert personality.read_bytes() == (newer + "\n").encode()
    assert (records / "opencode-personality").read_bytes() == personality.read_bytes()
    upstream_offline.touch()
    run("personality", "update", ok=False)
    assert personality.read_bytes() == (newer + "\n").encode()
    upstream_offline.unlink()
    upstream.write_text("# broken upstream\n")
    run("personality", "update", ok=False)
    assert personality.read_bytes() == (newer + "\n").encode()
    upstream.write_text(personality_readme(fixture_prompt))
    run("personality", "update")
    assert personality.read_bytes() == policy
    assert "Enabled" in run("personality", "status")
    run("personality", "toggle")
    assert not personality.exists() and "Disabled" in run("personality", "status")
    run("install", "opencode")
    assert not personality.exists(), "Explicit opt-out must survive repeated installation"
    upstream_offline.touch()
    run("personality", "toggle")
    assert personality.read_bytes() == policy
    upstream_offline.unlink()
    personality.write_text("Existing user guidance\n")
    run("install", "opencode")
    assert "User-managed" in run("personality", "status")
    run("personality", "toggle", ok=False)
    run("personality", "update", ok=False)
    assert personality.read_text() == "Existing user guidance\n"
    personality.write_bytes(policy)
    # Drive the ordinary update entrypoint with the config transaction mocked,
    # but keep the actual personality discovery, fetching and ownership logic.
    def normal_update(*args, runtime_status=0):
        body = r'''
protect_git_state_before_updater_refresh() { :; }
ensure_latest_updater() { :; }
check_package_mirrors_once() { :; }
ensure_update_disk_headroom() { :; }
config_release_ready_or_noop() { return 0; }
run_runtime() { return "$FIXTURE_UPDATE_RC"; }
reconcile_quickshell_ui_after_update() { :; }
clear_deferred_resume_marker() { :; }
shift
main update "$@"
'''
        result = subprocess.run(
            ["bash", "-c", 'source <(sed "\\$d" "$1"); ' + body, "_", str(CLI), *args],
            env={**env, "FIXTURE_UPDATE_RC": str(runtime_status)},
            text=True, capture_output=True, timeout=20)
        assert result.returncode == (0 if runtime_status in (0, 20, 21) else runtime_status), result.stderr
        return result.stdout + result.stderr

    upstream.write_text(personality_readme(newer))
    # No actual OpenCode executable: no refresh.
    normal_update()
    assert personality.read_bytes() == policy
    (bins / "opencode").symlink_to(mock)
    normal_update("--review-only")
    normal_update("--help")
    normal_update(runtime_status=20)
    normal_update(runtime_status=21)
    normal_update(runtime_status=1)
    assert personality.read_bytes() == policy
    normal_update()
    assert personality.read_bytes() == (newer + "\n").encode()
    upstream_offline.touch()
    assert "refresh not completed" in normal_update()
    assert personality.read_bytes() == (newer + "\n").encode()
    upstream_offline.unlink()
    personality.write_text("custom instructions\n")
    normal_update()
    assert personality.read_text() == "custom instructions\n"
    personality.write_bytes((newer + "\n").encode())
    run("personality", "disable")
    normal_update()
    assert not personality.exists()
    upstream.write_text(personality_readme(fixture_prompt))
    run("personality", "enable")
    assert personality.read_bytes() == policy
    assert "native OpenCode /tmp" in run("launch", "/tmp")
    assert "native OpenCode --continue /tmp" in run("launch", "--continue", "/tmp")
    assert "native OpenCode /tmp" in run("launch", "--new", "/tmp")
    # Exercise the wrapper and exact argv using an isolated native CLI mock.
    # script allocates a PTY so the real noninteractive rejection is tested too.
    def tty_remote(answer, *args):
        result = subprocess.run(
            ["script", "-qefc", shlex.join(["bash", str(CLI), "ai", "remote", *args]), "/dev/null"],
            env={**env, "TERM": "xterm"}, input=answer,
            text=True, capture_output=True, timeout=25)
        return result.returncode, result.stdout + result.stderr

    (bins / "foot").symlink_to(mock)
    foot_config = home / "config/foot/foot.ini"
    foot_config.parent.mkdir(parents=True, exist_ok=True)
    foot_config.write_text("[colors-dark]\nalpha=0.85\n[colors-light]\nalpha=0.7\n")
    foot_before = foot_config.read_bytes()
    assert "Disabled (configured)" in run("remote", "status")
    run("remote", "pair", answer="y\n", ok=False)
    assert not state().get("remote_calls")
    code, output = tty_remote("n\n", "pair")
    assert code == 0 and not state().get("remote_calls"), output
    code, output = tty_remote("y\n", "pair")
    assert code == 0 and "native pairing QR fixture" in output, output
    assert state()["remote_calls"] == [["pair", "--remote"]]
    assert len(state()["pair_windows"]) == 1
    assert foot_config.read_bytes() == foot_before
    assert "Enabled (configured)" in run("remote", "status")
    code, output = tty_remote("n\n", "pair")
    assert code == 0 and len(state()["remote_calls"]) == 1, output
    run("remote", "disable", answer="n\n")
    assert state()["remote_setting"] == "true"
    run("remote", "disable", answer="y\n")
    assert state()["remote_setting"] == "false"
    assert state()["remote_calls"][-1] == ["service", "set", "remote", "false"]
    change(remote_supported=False)
    code, output = tty_remote("y\n", "pair")
    assert code != 0 and "unavailable" in output and len(state()["remote_calls"]) == 2, output
    change(remote_supported=True, remote_setting="unknown")
    code, output = tty_remote("y\n", "pair")
    assert code != 0 and "Cannot verify" in output and len(state()["remote_calls"]) == 2, output
    assert len(state()["pair_windows"]) == 1, state()
    change(remote_setting="false", foot_launch_failure=True)
    code, output = tty_remote("y\n", "pair")
    assert code == 230 and "Native pairing failed" in output, output
    assert state()["remote_setting"] == "false" and len(state()["remote_calls"]) == 2
    assert foot_config.read_bytes() == foot_before
    change(foot_launch_failure=False, pair_returncode=7)
    code, output = tty_remote("y\n", "pair")
    assert code == 7 and "Remote access may still be enabled" in output, output
    run("remote", "disable", answer="y\n")
    change(pair_returncode=0)
    assert state()["remote_setting"] == "false"
    assert len(state()["pair_windows"]) == 3
    assert foot_config.read_bytes() == foot_before
    (bins / "foot").unlink()
    assert not state()["requests"] and not state()["active"]
    # Exercise the real interactive menu through a controlling PTY, including
    # the managed resume launcher and the explicit new-session command.
    def tty_launch(*args):
        result = subprocess.run(
            ["script", "-qefc", shlex.join(["bash", str(CLI), "ai", "launch", *args]), "/dev/null"],
            env={**env, "TERM": "xterm"}, input="q\n",
            text=True, capture_output=True, timeout=20)
        return result.returncode, result.stdout + result.stderr

    exec_line = next(line for line in launcher.read_text().splitlines() if line.startswith("Exec="))
    args = shlex.split(exec_line.removeprefix("Exec="))
    assert args == ["foot", "--app-id=opencode", "awtarchy", "ai", "launch", "--return-menu", "--continue"]
    # Use the stock shortcut's actual arguments in the controlling PTY.
    shortcut_args = shlex.split(stock_command.split("awtarchy ai launch ", 1)[1].split(chr(92) + '"', 1)[0])
    assert shortcut_args == ["--return-menu", "--continue"]
    code, output = tty_launch(*shortcut_args)
    assert code == 0 and output.count("AI Management") == 1 and "native OpenCode --continue" in output, output
    for mode in ("--continue", "--new"):
        code, output = tty_launch("--return-menu", mode)
        assert code == 0 and output.count("AI Management") == 1, output
        assert "native OpenCode" in output
        assert ("native OpenCode --continue" in output) == (mode == "--continue")
        code, output = tty_launch(mode)
        assert code == 0 and "AI Management" not in output, output
    # Pipelines must never open a TUI; failures retain the actual exit code.
    assert "AI Management" not in run("launch", "--return-menu", "--new")
    change(opencode_returncode=7)
    code, output = tty_launch("--return-menu", "--new")
    assert code == 7 and "AI Management" not in output, (code, output)
    change(opencode_returncode=0)
    (bins / "opencode").unlink()
    original = launcher.read_bytes()
    run("install", "opencode")
    assert launcher.read_bytes() == original
    run("uninstall", "opencode")
    assert "opencode" in state()["packages"] and launcher.exists()
    run("uninstall", "opencode", answer="yes\n")
    assert not launcher.exists() and not new_launcher.exists() and not state()["packages"]
    new_launcher.write_bytes(new_stock)
    new_marker.write_text(new_launcher.name + "\n")
    run("launchers", "sync")
    assert not new_launcher.exists() and not new_marker.exists()
    assert personality.read_bytes() == policy, "Uninstall retains global instructions"
    run("personality", "disable")
    assert not personality.exists()

    # Independent package/launcher ownership, customized launcher preservation.
    change(packages=["opencode"])
    run("install", "opencode")
    run("uninstall", "opencode", answer="y\n", ok=False)
    assert state()["packages"] == ["opencode"] and launcher.exists() and not new_launcher.exists()
    assert not (records / "opencode").exists()
    launcher.unlink()
    change(packages=[], package_launcher=True)
    run("install", "opencode", answer="y\n")
    vendor_resume = launcher.with_name("awtarchy-opencode-resume.desktop")
    assert not launcher.exists() and vendor_resume.exists() and not new_launcher.exists()
    subprocess.run(["desktop-file-validate", str(vendor_resume)], check=True)
    run("uninstall", "opencode", answer="y\n")
    change(package_launcher=False)
    run("install", "opencode", answer="y\n")
    launcher.write_text(original.decode() + "X-Custom=true\n")
    run("uninstall", "opencode", answer="y\n")
    assert "X-Custom=true" in launcher.read_text()
    # Even an identical pre-existing launcher is not Awtarchy-owned.
    launcher.write_bytes(original)
    run("install", "opencode", answer="y\n")
    run("uninstall", "opencode", answer="y\n")
    assert launcher.read_bytes() == original

    # External removal/reinstallation invalidates ownership without
    # changing the package name or version. Ordinary upgrade preserves it.
    run("install", "opencode", answer="y\n")
    with (base / "pacman.log").open("a") as history:
        history.write("[2026-12-02T21:01:00-0500] [ALPM] upgraded opencode (1.0-1 -> 1.0-2)\n")
    assert "Recorded as Awtarchy-installed" in run("status")
    with (base / "pacman.log").open("a") as history:
        history.write("[2026-12-02T21:01:00-0500] [ALPM] removed opencode (1.0-2)\n")
        history.write("[2026-12-02T21:01:00-0500] [ALPM] installed opencode (1.0-2)\n")
    run("uninstall", "opencode", answer="y\n", ok=False)
    assert "opencode" in state()["packages"]
    change(packages=[])

    # Base package and explicit GPU backend; existing base never adopted.
    change(packages=["ollama"])
    run("install", "ollama-vulkan", answer="y\n")
    assert state()["packages"] == ["ollama", "ollama-vulkan"]
    assert not (records / "ollama").exists()
    run("service", "start")
    assert state()["active"]
    run("uninstall", "ollama-vulkan", answer="y\n", ok=False)
    run("service", "stop")
    assert state()["active"]
    run("service", "stop", answer="y\n")
    assert not state()["active"]
    run("uninstall", "ollama-vulkan", answer="y\n")
    assert state()["packages"] == ["ollama"]

    # No sudo on cancellation, no inference download, and no remote service edits.
    before = state()["transactions"]
    run("inference", "backend", "cpu")
    run("inference", "context", "16384")
    run("inference", "backend", "vulkan", ok=False)
    run("inference", "context", "invalid", ok=False)
    assert state()["transactions"] == before
    change(models=["fixture:latest"], loaded=["fixture:latest"])
    assert "Inference completed." in run("inference", "test", "fixture:latest")
    assert state()["requests"][-2][0] == "generate"
    change(inference_failure=True)
    run("inference", "test", "fixture:latest", ok=False)
    change(inference_failure=False)
    run("inference", "test", "missing:latest", ok=False)
    run("inference", "test", "fixture:cloud", ok=False)
    change(models=[], loaded=[])

    # Network sharing starts only with explicit consent, binds only an actual
    # private IPv4 subnet, and does not change local Ollama or firewall policy.
    run("service", "start")
    before = state()["transactions"]
    addresses = run("share", "lan-addresses")
    assert "192.168.50.10\t192.168.50.0/24" in addresses
    assert "100.64.0.10" not in addresses and "8.8.8.8" not in addresses and "10.0.0.1" not in addresses
    run("share", "lan-start", "0.0.0.0", answer="y\n", ok=False)
    change(wildcard=True)
    run("share", "lan-start", "192.168.50.10", answer="y\n", ok=False)
    change(wildcard=False)
    run("share", "lan-start", "192.168.50.10", answer="n\n")
    assert state()["transactions"] == before
    run("share", "lan-start", "192.168.50.10", answer="y\ny\n")
    assert "http://192.168.50.10:11435" in run("share", "lan-status")
    assert state()["lan"] and state()["active"]
    run("uninstall", "socat", answer="y\n", ok=False)
    change(lan_unmanaged=True)
    run("share", "lan-stop", answer="y\n", ok=False)
    change(lan_unmanaged=False)
    run("share", "lan-stop", answer="n\n")
    assert state().get("lan")
    run("share", "lan-stop", answer="y\n")
    assert not state().get("lan") and state()["active"]
    run("uninstall", "socat", answer="y\n")
    assert state()["packages"] == ["ollama"]
    # Preserve independent Tailscale node identity, other ports and Funnel state.
    (bins / "tailscale").symlink_to(mock)
    unrelated = {"TCP": {"443": {"HTTPS": True}}, "AllowFunnel": {"fixture.example:443": True}}
    change(serve_config=unrelated, tailscale_active=True)
    before = state()["transactions"]
    run("share", "tailnet-setup", answer="y\n")
    run("share", "tailnet-start", answer="n\n")
    assert state()["transactions"] == before
    marker = records / "ollama-tailnet-11435"
    assert not marker.exists()
    conflict = {**unrelated, "Foreground": {"session": {"TCP": {"11435": {"TCPForward": "127.0.0.1:11434"}}}}}
    change(serve_config=conflict)
    run("share", "tailnet-start", answer="y\n", ok=False)
    change(serve_config={**unrelated, "TCP": {**unrelated["TCP"], "11435": {"TCPForward": "127.0.0.1:11434"}}})
    run("share", "tailnet-stop", answer="y\n", ok=False)
    assert state()["transactions"] == before
    change(serve_config=unrelated, serve_failure=True)
    run("share", "tailnet-start", answer="y\n", ok=False)
    assert not marker.exists()
    change(serve_failure=False)
    run("share", "tailnet-start", answer="y\n")
    assert marker.read_text().strip() == "nodeFixture"
    assert "http://100.64.10.20:11435" in run("share", "tailnet-status")
    change(tailnet_id="differentNode")
    run("share", "tailnet-stop", answer="y\n", ok=False)
    change(tailnet_id="nodeFixture")
    run("share", "tailnet-stop", answer="n\n")
    assert marker.exists()
    run("share", "tailnet-stop", answer="y\n")
    assert not marker.exists() and state()["serve_config"] == unrelated
    run("share", "boot", "ollama", "enable", answer="n\n")
    assert state().get("boot", {}).get("ollama.service") is None
    run("share", "boot", "ollama", "enable", answer="y\n")
    assert state()["boot"]["ollama.service"] == "enabled" and state()["active"]
    run("share", "boot", "ollama", "disable", answer="y\n")
    assert state()["boot"]["ollama.service"] == "disabled" and state()["active"]
    (bins / "tailscale").unlink()

    # NetBird joins the existing native profile only after consent and binds
    # the separate proxy to the uniquely assigned overlay address/interface.
    (bins / "netbird").symlink_to(mock)
    change(netbird_installed=True, netbird_state="NeedsLogin", netbird_active=False)
    before = state()["transactions"]
    run("share", "netbird-setup", answer="n\n")
    assert state()["transactions"] == before
    run("share", "netbird-start", answer="y\n", ok=False)
    run("share", "netbird-setup", answer="y\ny\ny\n")
    assert state()["netbird_state"] == "Connected" and state()["netbird_active"]
    before = state()["transactions"]
    run("share", "netbird-setup", answer="y\n")
    assert state()["transactions"] == before
    change(netbird_ip="192.168.50.10/24")
    run("share", "netbird-start", answer="y\n", ok=False)
    change(netbird_ip="100.80.10.20/16", netbird_missing_ip=True)
    run("share", "netbird-start", answer="y\n", ok=False)
    change(netbird_missing_ip=False)
    run("share", "netbird-start", answer="n\n")
    assert state()["transactions"] == before and not state().get("netbird_proxy")
    run("share", "netbird-start", answer="y\ny\n")
    assert "http://100.80.10.20:11435" in run("share", "netbird-status")
    assert state()["netbird_proxy"] and state()["active"]
    run("uninstall", "socat", answer="y\n", ok=False)
    change(netbird_unmanaged=True)
    run("share", "netbird-stop", answer="y\n", ok=False)
    change(netbird_unmanaged=False)
    run("share", "netbird-stop", answer="n\n")
    assert state().get("netbird_proxy")
    # Removal does not require NetBird to remain connected and never changes it.
    change(netbird_state="Idle")
    run("share", "netbird-stop", answer="y\n")
    assert not state().get("netbird_proxy") and state()["netbird_state"] == "Idle"
    assert state()["netbird_active"] and state()["active"]
    run("share", "boot", "netbird", "enable", answer="y\n")
    assert state()["boot"]["netbird@main.service"] == "enabled"
    run("share", "boot", "netbird", "disable", answer="y\n")
    assert state()["boot"]["netbird@main.service"] == "disabled" and state()["netbird_active"]
    run("uninstall", "socat", answer="y\n")
    assert state()["packages"] == ["ollama"]
    (bins / "netbird").unlink()
    change(netbird_installed=False)

    # Native WireGuard uses an existing tunnel and one authorized source /32.
    # No VPN configuration, keys, routes or firewall changes.
    before = state()["transactions"]
    assert "no VPN vendor account" in run("share", "wireguard-guide")
    run("share", "wireguard-start", "wg0", "10.77.0.1", "10.77.0.2", answer="y\n", ok=False)
    change(wireguard_active=True)
    assert run("share", "wireguard-addresses").strip() == "wg0\t10.77.0.1"
    change(wireguard_duplicate=True)
    run("share", "wireguard-start", "wg0", "10.77.0.1", "10.77.0.2", answer="y\n", ok=False)
    change(wireguard_duplicate=False)
    for dev, address, peer in (("eth0", "192.168.50.10", "10.77.0.2"), ("wg0", "10.77.0.1", "8.8.8.8"), ("wg0", "10.77.0.1", "10.77.0.0/24"), ("wg0", "10.77.0.1", "10.77.0.1")):
        run("share", "wireguard-start", dev, address, peer, answer="y\n", ok=False)
    run("share", "wireguard-start", "wg0", "10.77.0.1", "10.77.0.2", answer="n\n")
    assert state()["transactions"] == before
    run("share", "wireguard-start", answer="wg0\n10.77.0.1\n10.77.0.2\ny\ny\n")
    assert "http://10.77.0.1:11435" in run("share", "wireguard-status")
    assert "authorized source 10.77.0.2" in run("share", "wireguard-status")
    run("uninstall", "socat", answer="y\n", ok=False)
    change(wireguard_unmanaged=True)
    run("share", "wireguard-stop", answer="y\n", ok=False)
    change(wireguard_unmanaged=False)
    run("share", "wireguard-stop", answer="n\n")
    assert state().get("wireguard_proxy")
    run("share", "wireguard-stop", answer="y\n")
    assert not state().get("wireguard_proxy") and state()["wireguard_active"] and state()["active"]
    run("uninstall", "socat", answer="y\n")
    assert state()["packages"] == ["ollama"]
    change(wireguard_active=False)
    run("service", "stop", answer="y\n")

    # Guided setup is deliberately opt-in; no TTY is required to verify the
    # scripted flow with the existing selector and menu pauses stubbed.
    def sourced(body, answer=""):
        result = subprocess.run(
            ["bash", "-c", 'source <(sed "\\$d" "$1"); init_target; ' + body, "_", str(CLI)],
            env=env, input=answer, text=True, capture_output=True, timeout=20)
        assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
        return result.stdout + result.stderr

    def sourced_status(body, answer=""):
        # Same sourcing invocation as sourced(), but returns the exit status so
        # fail-closed discovery paths can be asserted without aborting the test.
        result = subprocess.run(
            ["bash", "-c", 'source <(sed "\\$d" "$1"); init_target; ' + body, "_", str(CLI)],
            env=env, input=answer, text=True, capture_output=True, timeout=20)
        return result.returncode, result.stdout + result.stderr

    assert sourced("ai_share_toggle_state lan") == "Disabled"
    assert sourced("ai_share_toggle_state wireguard") == "Disabled"
    assert sourced("ai_share_toggle_state netbird") == "Disabled"
    assert sourced("ai_share_toggle_state tailnet") == "Not installed"
    assert sourced("ai_share_boot_state ollama") == "Disabled"
    sourced('ai_share_boot_toggle ollama Disabled', "y\n")
    assert sourced("ai_share_boot_state ollama") == "Enabled"
    sourced('ai_share_boot_toggle ollama Enabled', "y\n")
    assert sourced("ai_share_boot_state ollama") == "Disabled"
    menu = sourced('single_select_menu() { printf "%s\\n" "$@" >&2; return 1; }; ai_share_menu')
    assert menu.count("LAN sharing (Disabled)") == 1
    assert "WireGuard sharing (Disabled)" in menu and "Ollama at boot (Disabled)" in menu
    assert "Enable trusted LAN share" not in menu and "Disable LAN share" not in menu
    assert "Ollama: Stopped" in sourced("ai_menu_summary")
    assert "Ollama endpoint: not configured (local default)" in sourced("ai_menu_summary")
    assert sourced('ai_menu() { printf "AI MENU\\n"; }; ai_cli menu') == "AI MENU\n"
    assert sourced_status('ai_menu() { printf "AI MENU\\n"; }; ai_cli menu unexpected')[0] != 0
    assert "installed, independent" in sourced("ai_component_state ollama")
    assert "not installed" in sourced("ai_component_state ollama-vulkan")
    before_state = state()
    sourced('single_select_menu() { printf "3\\n"; }; ai_setup')
    assert state() == before_state and not config.exists()
    # Each provider disclosure appears before a package transaction, provider
    # mutation or network request. Refusing the disclosure leaves state intact.
    for mode in range(3):
        output = sourced(
            'single_select_menu() { printf "%s\\n" "$1" >&2; '
            'if [[ $1 == "Guided AI setup" ]]; then printf "%s\\n" ' + str(mode) +
            '; else printf "1\\n"; fi; }; ai_setup')
        assert "Account:" in output and "Privacy:" in output
        assert state() == before_state and not config.exists()
    comparison = run("options")
    assert "Optional coding clients and desktop agent:" in comparison
    assert "tunnel ID and runtime credential" in comparison
    assert state() == before_state and not config.exists()
    (bins / "opencode").symlink_to(mock)
    # Decline provider configuration after choosing the already-installed CPU
    # package: no service or config changes.
    sourced('single_select_menu() { printf "0\\n"; }; clear_screen() { :; }; ai_setup', "n\n")
    assert not state()["active"] and not config.exists()
    # Existing executable gets launchers without package adoption.
    run("launchers", "sync")
    management_launcher = launcher.with_name("awtarchy-ai.desktop")
    assert management_launcher.exists() and not new_launcher.exists()
    subprocess.run(["desktop-file-validate", str(management_launcher)], check=True)
    management_launcher.unlink()
    run("launchers", "sync")
    assert management_launcher.exists() and not new_launcher.exists()
    assert not state()["models"] and not state()["active"]
    # Exercise the guided orchestration with a simulated installed model and
    # service policy; do not call sudo or change the host inference service.
    change(models=["fixture:latest"], loaded=["fixture:latest"], active=True)
    guided_stub = r'''
ai_ollama_policy() {
  # The launcher deliberately uses newline/tab IFS; compare argv, not $*.
  [[ $# == 3 && $1 == recommended && $2 == cpu && $3 == 4096 ]] || {
    printf 'Unexpected recommended policy arguments: %q\\n' "$@" >&2
    return 1
  }
}
ai_inference_test() { [[ $1 == fixture:latest ]]; }
ai_recommend_data() { cat >/dev/null; }
ai_api() {
  case "$2" in
    api/version) printf '{"version":"fixture"}\n' ;;
    api/tags) printf '{"models":[{"name":"fixture:latest","size":100,"digest":"fixture"}]}\n' ;;
    api/ps) printf '{"models":[{"name":"fixture:latest","size":100,"size_vram":0,"context_length":4096}]}\n' ;;
    api/show) printf '{"capabilities":["completion","tools"],"model_info":{"general.architecture":"fixture","fixture.context_length":4096}}\n' ;;
    *) return 1 ;;
  esac
}
'''
    sourced(guided_stub + 'ai_recommend_apply fixture:latest cpu 4096', "n\n")
    assert not config.exists()
    output = sourced(guided_stub + 'ai_recommend_apply fixture:latest cpu 4096', "y\n")
    assert "Selected model verified" in output
    guided_config = json.loads(config.read_text())
    assert guided_config["model"] == "ollama/fixture:latest"
    assert guided_config["providers"]["ollama"]["settings"]["baseURL"] == initial["endpoint"] + "/v1"
    config.unlink()
    change(models=[], loaded=[], active=False)
    # Existing CPU backend, confirm provider and explicitly start, then return
    # from a stubbed model menu. No model is downloaded.
    out = sourced('single_select_menu() { printf "0\\n"; }; clear_screen() { :; }; pause_menu() { :; }; ai_model_menu() { printf "MODELS MENU\\n"; }; ai_setup', "y\ny\n")
    assert state()["active"] and "MODELS MENU" in out and not state()["models"]
    run("service", "stop", answer="y\n")
    config.unlink()
    (bins / "opencode").unlink()

    # Native config keys; preserve unrelated credentials, themes and MCP.
    run("configure", "local")
    assert "runtime memory" in run("models", "browse")
    saved = json.loads(config.read_text())
    assert saved["providers"]["ollama"]["settings"]["baseURL"] == initial["endpoint"] + "/v1"
    saved.update(theme="custom", mcp={"example": {"enabled": False}},
                 providers={**saved["providers"], "other": {"settings": {"apiKey": "{env:EXAMPLE_KEY}"}}})
    config.write_text(json.dumps(saved))
    run("configure", "remote", "http://user:password@example.invalid", ok=False)
    run("configure", "remote", "{env:ENDPOINT}", ok=False)
    assert json.loads(config.read_text()) == saved
    remote = "https://inference.example.invalid/prefix"
    run("configure", "remote", remote + "/v1/")
    change(endpoint=remote)
    result = json.loads(config.read_text())
    assert result["theme"] == saved["theme"] and result["mcp"] == saved["mcp"]
    assert result["providers"]["other"] == saved["providers"]["other"]
    assert result["providers"]["ollama"]["settings"]["baseURL"] == remote + "/v1"
    run("service", "start", ok=False)
    result["providers"]["ollama"]["settings"]["apiKey"] = "{env:OLLAMA_API_KEY}"
    config.write_text(json.dumps(result))
    before = config.read_bytes()
    run("configure", "local", ok=False)
    run("models", ok=False)
    assert config.read_bytes() == before
    del result["providers"]["ollama"]["settings"]["apiKey"]
    config.write_text(json.dumps(result))
    jsonc = config.with_suffix(".jsonc")
    config.rename(jsonc)
    jsonc.write_text("// preserve comments\n" + jsonc.read_text())
    before = jsonc.read_bytes()
    run("configure", "local", ok=False)
    assert jsonc.read_bytes() == before and not config.exists()
    jsonc.unlink()
    config.write_text(json.dumps(result))
    assert "Ollama endpoint: remote" in sourced("ai_menu_summary")
    # Read-only discovery must report sanitized provider/model IDs and the
    # saved global default without probing endpoints or rewriting config.
    discovery_before = config.read_bytes()
    discovery_requests = state()["requests"]
    discovery_result = sourced("ai_config discovery")
    assert "provider ollama: endpoint: https://inference.example.invalid/prefix (remote); models: none configured; credential: not set" in discovery_result
    assert "provider other: endpoint: native default; models: none configured; credential: set (value hidden)" in discovery_result
    assert "EXAMPLE_KEY" not in discovery_result
    assert "default model: native (unset)" in discovery_result
    assert config.read_bytes() == discovery_before
    assert state()["requests"] == discovery_requests
    config.unlink()
    assert "No OpenCode configuration found; native defaults apply." in sourced("ai_config discovery")
    assert not config.exists()
    config.write_bytes(discovery_before)
    config.write_text(config.read_text() + "not-json")
    discovery_invalid = sourced_status("ai_config discovery")
    assert discovery_invalid[0] != 0
    assert "not plain JSON" in discovery_invalid[1]
    config.write_bytes(discovery_before)
    legacy = json.loads(discovery_before)
    legacy["provider"] = legacy.pop("providers")
    config.write_text(json.dumps(legacy))
    discovery_legacy = sourced_status("ai_config discovery")
    assert discovery_legacy[0] != 0
    assert "Legacy OpenCode provider configuration" in discovery_legacy[1]
    config.write_bytes(discovery_before)
    legacy_settings = json.loads(discovery_before)
    legacy_settings["providers"]["ollama"]["settings"] = "https://inference.example.invalid"
    config.write_text(json.dumps(legacy_settings))
    discovery_shape = sourced_status("ai_config discovery")
    assert discovery_shape[0] != 0
    assert "Unsupported provider settings or models" in discovery_shape[1]
    config.write_bytes(discovery_before)
    invalid_endpoint = json.loads(discovery_before)
    invalid_endpoint["providers"]["ollama"]["settings"]["baseURL"] = "file:///etc/passwd"
    config.write_text(json.dumps(invalid_endpoint))
    discovery_endpoint = sourced_status("ai_config discovery")
    assert discovery_endpoint[0] != 0
    assert "Invalid provider endpoint" in discovery_endpoint[1]
    config.write_bytes(discovery_before)
    local_endpoint = json.loads(discovery_before)
    local_endpoint["providers"]["ollama"]["settings"]["baseURL"] = "http://127.0.0.1:11434"
    config.write_text(json.dumps(local_endpoint))
    discovery_local = sourced("ai_config discovery")
    assert "provider ollama: endpoint: http://127.0.0.1:11434 (local)" in discovery_local
    config.write_bytes(discovery_before)
    assert config.read_bytes() == discovery_before
    assert state()["requests"] == discovery_requests
    # A local default endpoint stays a generic OpenAI-compatible report;
    # discovery must not assume or name any particular server runtime.
    local_default = json.loads(discovery_before)
    local_default["model"] = "llama.cpp/qwen4-35b-a3b"
    config.write_text(json.dumps(local_default))
    discovery_default = sourced("ai_config discovery")
    assert "default model: llama.cpp/qwen4-35b-a3b" in discovery_default
    config.write_bytes(discovery_before)
    before = state()
    output = sourced('single_select_menu() { printf "%s\\n" "$@" >&2; return 1; }; ai_service_menu')
    assert "Local service control requires" in output and "Start local Ollama" not in output and "Stop local Ollama" not in output
    assert state() == before

    # The local bridge needs a separately selected scope; no service, token,
    # SDK or client starts merely by inspecting status.
    assert "Agent: Disabled" in run("agent", "status")
    assert not (home / "state/awtarchy/desktop-agent").exists()
    project = home / "project"
    project.mkdir()
    (project / "sample.txt").write_text("original")
    run("agent", "configure", answer=str(project) + "\nreview\nn\n")
    assert not (home / "state/awtarchy/desktop-agent").exists()
    run("agent", "configure", answer=str(project) + "\nreview\ny\n")
    assert "Agent: Enabled" in run("agent", "status")
    run("agent", "toggle")
    assert "Agent: Disabled" in run("agent", "status")
    run("agent", "toggle")
    assert "Agent: Enabled" in run("agent", "status")
    run("agent", "disable")
    assert "Agent: Disabled" in run("agent", "status")
    # Removing an independent SDK must not disable the agent or stop a tunnel.
    run("agent", "toggle")
    saved_packages = state()["packages"]
    change(packages=[*saved_packages, "python-mcp"])
    before = state()
    output = sourced(
        'menu_choose() { local -n chosen=$1; if [[ ${visited:-0} == 1 ]]; then return 1; fi; visited=1; chosen=14; }; '
        'clear_screen() { :; }; pause_menu() { :; }; ai_agent_menu')
    assert "SDK ownership cannot be verified" in output and state() == before
    assert "Agent: Enabled" in run("agent", "status")
    change(packages=saved_packages)
    run("agent", "disable")
    # Native client info does not install packages or prompt for credentials.
    before_clients = state()
    for client in ("codex", "claude", "gemini", "copilot"):
        assert "Account:" in run("clients", "info", client)
    assert state() == before_clients
    assert "codex: Not installed" in run("clients", "status")
    run("clients", "install", "codex")
    assert state() == before_clients
    run("clients", "install", "codex", answer="y\ny\n")
    assert "openai-codex" in state()["packages"]
    assert "codex: Installed, managed" in run("clients", "status")
    assert (home / ".codex/AGENTS.md").read_bytes() == policy
    assert "native client codex --version" in run("clients", "launch", "codex", "--version")
    client_launcher = home / "data/applications/awtarchy-codex.desktop"
    subprocess.run(["desktop-file-validate", str(client_launcher)], check=True)
    run("clients", "uninstall", "codex", answer="y\n")
    assert "openai-codex" not in state()["packages"] and not client_launcher.exists()
    assert (home / ".codex/AGENTS.md").read_bytes() == policy
    # Independent Codex is visible but must not offer removal.
    saved_packages = state()["packages"]
    change(packages=[*saved_packages, "openai-codex"])
    (bins / "codex").symlink_to(mock)
    before = state()
    assert "codex: Installed, independent" in run("clients", "status")
    out = sourced(
        'menu_choose() { local -n chosen=$1; if [[ $2 == ai-clients ]]; then '
        'if [[ ${visited:-0} == 1 ]]; then return 1; fi; visited=1; chosen=0; '
        'else printf "%s\\n" "$@" >&2; return 1; fi; }; ai_client_menu')
    assert "Awtarchy cannot verify ownership" in out and "Launch / sign in natively" in out
    assert "Uninstall managed client" not in out and state() == before
    (bins / "codex").unlink()
    change(packages=saved_packages)
    for client, instruction in (("claude", ".claude/CLAUDE.md"), ("gemini", ".gemini/GEMINI.md"), ("copilot", ".copilot/copilot-instructions.md")):
        path = home / instruction
        path.parent.mkdir(exist_ok=True)
        path.write_text("existing user instructions")
        run("clients", "install", client, answer="y\n1.2.3\ny\n")
        assert path.read_text() == "existing user instructions"
        assert "native client " + client in run("clients", "launch", client, "--version")
        run("clients", "update", client, answer="y\n1.2.4\ny\n")
        assert state()["npm_transactions"][-1][-1].endswith("@1.2.4")
        run("clients", "uninstall", client, answer="y\n")
        assert path.read_text() == "existing user instructions"
        assert not (home / "data/applications" / ("awtarchy-" + client + ".desktop")).exists()
    # A successfully installed wrapper is not proof the native executable runs.
    change(broken_native_client="claude")
    result = run("clients", "install", "claude", answer="y\n1.2.3\ny\n", ok=False)
    assert "Native client version check failed" in result
    assert not (home / "data/applications/awtarchy-claude.desktop").exists()
    assert "--allow-scripts=@anthropic-ai/claude-code" in state()["npm_transactions"][-1]
    # Reinstall the broken managed prefix, not an unrelated executable.
    change(broken_native_client=None)
    # Repair/update also verifies the real executable before recreating the launcher.
    run("clients", "update", "claude", answer="y\n1.2.4\ny\n")
    assert (home / "data/applications/awtarchy-claude.desktop").exists()
    run("clients", "uninstall", "claude", answer="y\n")
    change(npm_version="11.3.0")
    run("clients", "install", "claude", answer="y\n1.2.3\ny\n")
    assert not any(x.startswith("--allow-scripts") for x in state()["npm_transactions"][-1])
    run("clients", "uninstall", "claude", answer="y\n")
    change(npm_version="12.2.3")
    # Do not adopt independent executables.
    (bins / "claude").symlink_to(mock)
    before = state()
    run("clients", "install", "claude", answer="y\ny\n")
    assert state() == before
    independent_launcher = home / "data/applications/awtarchy-claude.desktop"
    assert independent_launcher.is_file()
    independent_launcher.unlink()
    run("launchers", "sync")
    assert independent_launcher.is_file() and state() == before
    (bins / "claude").unlink()
    original_preferences = config.read_bytes()
    run("preferences", "profile", "balanced")
    assert json.loads(config.read_text())["permissions"][0]["effect"] == "ask"
    run("preferences", "profile", "review")
    assert json.loads(config.read_text())["permissions"][0]["effect"] == "deny"
    run("preferences", "profile", "native")
    assert "permissions" not in json.loads(config.read_text())
    run("preferences", "context", "compact")
    assert json.loads(config.read_text())["compaction"]["buffer"] == "25%"
    run("preferences", "context", "native")
    run("preferences", "notification", "on")
    cli_config = config.with_name("cli.json")
    assert json.loads(cli_config.read_text())["attention"]["notifications"] is True
    cli_settings = json.loads(cli_config.read_text())
    cli_settings["attention"]["sound"] = True
    cli_config.write_text(json.dumps(cli_settings))
    run("preferences", "notification", "off")
    assert json.loads(cli_config.read_text())["attention"] == {"notifications": False, "sound": True}
    assert json.loads(config.read_text()) == json.loads(original_preferences)
    custom_preferences = json.loads(config.read_text())
    custom_preferences["permissions"] = [{"action": "edit", "resource": "*", "effect": "deny"}]
    config.write_text(json.dumps(custom_preferences))
    run("preferences", "profile", "balanced", ok=False)
    assert json.loads(config.read_text()) == custom_preferences
    output = sourced(
        'menu_choose() { local -n chosen=$1; if [[ ${visited:-0} == 1 ]]; then return 1; fi; visited=1; chosen=0; }; '
        'clear_screen() { :; }; pause_menu() { :; }; ai_preferences_menu')
    assert "Custom permissions preserved" in output and "Restart OpenCode" not in output and "ERROR:" not in output
    assert json.loads(config.read_text()) == custom_preferences
    config.write_bytes(original_preferences)
    output = sourced(
        'menu_choose() { local -n chosen=$1; if [[ ${visited:-0} == 1 ]]; then return 1; fi; visited=1; chosen=0; }; '
        'single_select_menu() { printf "1\\n"; }; clear_screen() { :; }; pause_menu() { :; }; ai_preferences_menu', "n\n")
    assert "Restart OpenCode" not in output and config.read_bytes() == original_preferences
    # Extensions are opt-in and preserve unrelated configuration and skills.
    assert "native default" in run("extensions", "status")
    run("extensions", "search", "tavily")
    assert json.loads(config.read_text())["websearch"] == {"provider": "tavily"}
    run("extensions", "search", "off")
    assert json.loads(config.read_text())["websearch"] is False
    run("extensions", "search", "default")
    assert "websearch" not in json.loads(config.read_text())
    customized = json.loads(config.read_text())
    customized["websearch"] = {"provider": "tavily", "custom": True}
    config.write_text(json.dumps(customized))
    run("extensions", "search", "off", ok=False)
    assert json.loads(config.read_text()) == customized
    output = sourced('ai_web_menu() { printf "%s\\n" "$@"; }; ai_search_menu')
    assert "user-managed and preserved" in output and "ERROR:" not in output
    assert json.loads(config.read_text()) == customized
    del customized["websearch"]
    config.write_text(json.dumps(customized))
    run("extensions", "install")
    assert "tesseract" not in state()["packages"]
    run("extensions", "install", answer="y\ny\n")
    assert set(["tesseract", "tesseract-data-eng", "poppler", "imagemagick"]) <= set(state()["packages"])
    docs_skill = home / "config/opencode/skills/awtarchy-documents/SKILL.md"
    assert "tesseract IMAGE" in docs_skill.read_text()
    assert "enabled (managed)" in run("extensions", "status")
    run("extensions", "skill", "disable", "awtarchy-documents")
    assert docs_skill.exists()
    run("extensions", "skill", "disable", "awtarchy-documents", answer="y\n")
    assert not docs_skill.exists() and "tesseract" in state()["packages"]
    transactions = state()["transactions"]
    run("extensions", "skill", "toggle", "awtarchy-documents")
    assert docs_skill.exists()
    assert sourced("ai_skill_label awtarchy-documents") == "Enabled"
    run("extensions", "skill", "toggle", "awtarchy-documents")
    assert not docs_skill.exists()
    assert sourced("ai_skill_label awtarchy-documents") == "Disabled"
    assert state()["transactions"] == transactions
    # Simulate one Enter, redraw at the same index, then Back. Capture the
    # actual menu labels from the shared selector invocation.
    menu_trace = base / "extension-menu.log"
    out = sourced(
        'single_select_menu() { printf "%s\\n" "$@" >> "$AI_FIXTURE/extension-menu.log"; '
        'if [[ $2 == 0 ]]; then printf "2\\n"; else printf "10\\n"; fi; }; '
        'clear_screen() { :; }; pause_menu() { :; }; ai_extensions_menu')
    trace = menu_trace.read_text()
    assert "Document analysis skill [Disabled]" in trace
    assert "Document analysis skill [Enabled]" in trace
    assert "Optional AI extensions\\n2\\n".replace("\\n", "\n") in trace
    assert docs_skill.exists() and state()["transactions"] == transactions
    assert "Evidence-first personality [Disabled]" in trace
    run("extensions", "skill", "toggle", "awtarchy-documents")
    run("extensions", "skill", "enable", "awtarchy-research")
    research = home / "config/opencode/skills/awtarchy-research/SKILL.md"
    assert research.exists()
    research.write_text("user customization")
    run("extensions", "skill", "enable", "awtarchy-research")
    run("extensions", "skill", "disable", "awtarchy-research", answer="y\n", ok=False)
    run("extensions", "skill", "toggle", "awtarchy-research", ok=False)
    assert sourced("ai_skill_label awtarchy-research") == "User-managed"
    assert research.read_text() == "user customization"
    # Protected rows are informational no-ops; CLI guards remain unchanged.
    personality.write_text("custom personality")
    before = state()
    for index, expected in ((3, "Existing skill is user-managed"), (8, "Existing global instructions are user-managed")):
        output = sourced(
            'menu_choose() { local -n chosen=$1; if [[ ${visited:-0} == 1 ]]; then return 1; fi; '
            'visited=1; chosen=' + str(index) + '; }; clear_screen() { :; }; pause_menu() { :; }; ai_extensions_menu')
        assert expected in output and "ERROR:" not in output, output
    assert personality.read_text() == "custom personality" and research.read_text() == "user customization"
    assert state() == before
    personality.unlink()
    saved_packages = state()["packages"]
    image_marker = records / "imagemagick"
    image_ownership = image_marker.read_bytes()
    image_marker.unlink()
    try:
        for packages, expected in (([], "Package is not installed"), (["imagemagick"], "Package ownership cannot be verified")):
            change(packages=packages)
            before = state()
            output = sourced('single_select_menu() { printf "3\\n"; }; ai_extension_remove_menu')
            assert expected in output and "ERROR:" not in output and state() == before, output
    finally:
        change(packages=saved_packages)
        image_marker.write_bytes(image_ownership)
        image_marker.chmod(0o600)
    run("extensions", "install", "data-analysis", answer="y\ny\n")
    assert {"python-pandas", "python-openpyxl", "python-matplotlib"} <= set(state()["packages"])
    assert (home / "config/opencode/skills/awtarchy-data-analysis/SKILL.md").is_file()
    run("uninstall", "imagemagick", answer="y\n")
    assert "imagemagick" not in state()["packages"]

    # Drive the actual optional-extension menu for every row. The selector
    # supplies one action, then Back; package/API/configuration logic is real
    # under the same isolated fixtures as the CLI tests above.
    def extension_row(index, submenu=0, answer=""):
        return sourced(
            'menu_choose() { local -n chosen=$1; if [[ ${visited:-0} == 1 ]]; then return 1; fi; '
            'visited=1; chosen=' + str(index) + '; }; '
            'single_select_menu() { printf "%s\\n" ' + str(submenu) + '; }; '
            'clear_screen() { :; }; pause_menu() { :; }; ai_extensions_menu', answer)

    before = state()
    original = config.read_bytes()
    extension_row(0, 1)
    assert json.loads(config.read_text())["websearch"] is False
    extension_row(0, 0)
    assert "websearch" not in json.loads(config.read_text())
    assert state() == before
    config.write_bytes(original)
    extension_row(1, answer="n\n")
    assert "imagemagick" not in state()["packages"] and state() == before
    extension_row(2)
    assert docs_skill.exists()
    extension_row(2)
    assert not docs_skill.exists()
    assert "Existing skill is user-managed" in extension_row(3)
    extension_row(4, answer="n\n")
    assert state() == before
    data_skill = home / "config/opencode/skills/awtarchy-data-analysis/SKILL.md"
    extension_row(5)
    assert not data_skill.exists()
    extension_row(5)
    assert data_skill.exists()
    assert "Package is not installed" in extension_row(6, 3)
    assert "Evidence-first personality:" in extension_row(7)
    extension_row(8)
    assert personality.read_bytes() == policy
    extension_row(8)
    assert not personality.exists()
    extension_row(10)
    assert state() == before and config.read_bytes() == original

    # API inventory, live pull progress, failures, explicit deletion/unload.
    assert "DOWNLOAD GiB" in run("models")
    assert "ollama.com/library" in run("models", "browse")
    assert "Remote inference: check memory" in run("models", "browse")
    assert "huggingface.co/models" in run("models", "browse")
    assert not state().get("browser_urls")
    run("models", "browse", "ollama")
    run("models", "browse", "huggingface")
    assert state()["browser_urls"] == ["https://ollama.com/library", "https://huggingface.co/models?library=gguf"]
    change(browser_failure=True)
    assert "Browser could not be opened" in run("models", "browse", "ollama", ok=False)
    change(browser_failure=False)
    before = state()["requests"]
    run("models", "pull-hf", "https://example.invalid/model", answer="y\n", ok=False)
    run("models", "pull-hf", "owner/repo", answer="y\n", ok=False)
    run("models", "pull-hf", "owner/repo:Q4_K_M", answer="n\n")
    assert state()["requests"] == before
    run("models", "pull-hf", "owner/repo:Q4_K_M", answer="y\n")
    hf = "hf.co/owner/repo:Q4_K_M"
    assert hf in run("models", "list")
    assert "vision" in run("models", "show", hf)
    run("models", "select", hf)
    assert json.loads(config.read_text())["model"] == "ollama/" + hf
    run("models", "remove", hf, answer="y\n")
    assert not state()["models"]
    assert "/themes" in run("guidance")
    (bins / "opencode").symlink_to(mock)
    assert "native OpenCode mcp list" in run("mcp", "list")
    assert "native OpenCode plugin list" in run("plugins", "list")
    assert "native OpenCode plugin add example@1.2.3" in run("plugins", "add", "example@1.2.3")
    assert "native OpenCode mcp add demo --global --url https://example.invalid/mcp" in run("mcp", "add", "demo", "--global", "--url", "https://example.invalid/mcp")
    original_config = config.read_bytes()
    native_config = json.loads(original_config)
    native_config["mcp"] = {"timeout": 5000, "servers": {
        "demo": {"type": "remote", "url": "https://example.invalid/mcp", "headers": {"Authorization": "{env:EXAMPLE_TOKEN}"}},
        "other": {"type": "local", "command": ["example"], "disabled": True}}}
    config.write_text(json.dumps(native_config))
    listing = sourced("ai_config mcp-list")
    assert "demo\\tEnabled".replace("\\t", "\t") in listing and "EXAMPLE_TOKEN" not in listing
    sourced("ai_config mcp-toggle demo Enabled")
    modified = json.loads(config.read_text())
    assert modified["mcp"]["servers"]["demo"]["disabled"] is True
    assert modified["mcp"]["servers"]["demo"]["headers"] == native_config["mcp"]["servers"]["demo"]["headers"]
    assert modified["mcp"]["servers"]["other"] == native_config["mcp"]["servers"]["other"]
    sourced("ai_config mcp-toggle demo Disabled")
    sourced("ai_config mcp-remove demo Enabled")
    # Failed configuration writes cannot report success.
    output = sourced(
        'ai_config() { if [[ $1 == mcp-list ]]; then printf "demo\\tEnabled\\n"; else return 1; fi; }; '
        'single_select_menu() { printf "0\\n"; }; if ai_mcp_pick toggle; then false; fi')
    assert "Global configuration changed" not in output, output
    assert "demo" not in json.loads(config.read_text())["mcp"]["servers"]
    assert "other" in json.loads(config.read_text())["mcp"]["servers"]
    config.write_bytes(original_config)
    (bins / "opencode").unlink()
    run("models", "pull", "coder:7b")
    assert not state()["models"]
    change(pull_failure=True)
    run("models", "pull", "coder:7b", answer="yes\n", ok=False)
    change(pull_failure=False)
    assert "4 / 8 bytes" in run("models", "pull", "coder:7b", answer="y\n")
    assert "coder:7b" in run("models", "list")
    assert "vision" in run("models", "show", "coder:7b")
    out = sourced('AI_SELECT_AFTER_PULL=1 ai_models pull coder:8b', "y\ny\n")
    assert "Use coder:8b as the default OpenCode model?" in out
    assert json.loads(config.read_text())["model"] == "ollama/coder:8b"
    run("models", "remove", "coder:8b", answer="y\n")
    out = sourced('AI_SELECT_AFTER_PULL=1 ai_models pull canceled:latest', "n\n")
    assert "Use canceled:latest" not in out and "canceled:latest" not in state()["models"]
    # Exercise the actual picker with the existing selector stubbed to
    # choose the first row. No TTY or destructive operation is required.
    pick = subprocess.run(
        ["bash", "-c", 'source <(sed "\\$d" "$1"); init_target; single_select_menu() { printf "0\\n"; }; ai_pick_model select', "_", str(CLI)],
        env=env, text=True, capture_output=True, timeout=20)
    assert pick.returncode == 0 and pick.stdout.splitlines() == [remote, "coder:7b"], (pick.stdout, pick.stderr)
    run("models", "select", "coder:7b")
    assert json.loads(config.read_text())["model"] == "ollama/coder:7b"
    change(loaded=["coder:7b"])
    assert "VRAM GiB" in run("models", "loaded")
    run("models", "unload", "coder:7b")
    assert state()["loaded"]
    run("models", "unload", "coder:7b", answer="y\n")
    assert not state()["loaded"]
    run("models", "remove", "coder:7b")
    assert state()["models"]
    run("models", "remove", "coder:7b", answer="y\n")
    assert not state()["models"]
    # Native provider inventory visibility: attribute served models to their
    # provider/endpoint, probe only eligible local unauthenticated endpoints,
    # distinguish served models from verified residency, and keep backend
    # failures independent.
    inventory_before = config.read_bytes()
    inventory_config = json.loads(inventory_before)
    inventory_config["providers"]["llama.cpp"] = {"settings": {"baseURL": "http://127.0.0.1:18080/v1"}, "models": {"qwen4-35b-a3b": {}}}
    inventory_config["providers"]["locked"] = {"settings": {"baseURL": "http://127.0.0.1:18081/v1", "apiKey": "{env:LOCKED_KEY}"}}
    inventory_config["providers"]["far"] = {"settings": {"baseURL": "https://remote.example.invalid/v1"}}
    inventory_config["providers"]["varp"] = {"settings": {"baseURL": "{env:LLAMA_BASE}"}}
    inventory_config["providers"]["nativep"] = {"settings": {}}
    config.write_text(json.dumps(inventory_config))
    inventory_saved = config.read_bytes()
    local_url = "http://127.0.0.1:18080/v1/models"
    listing = sourced("ai_config provider-inventory")
    assert "llama.cpp\thttp://127.0.0.1:18080\tlocal\tunset\tqwen4-35b-a3b" in listing
    assert "locked\thttp://127.0.0.1:18081\tlocal\tset\t-" in listing
    assert "far\thttps://remote.example.invalid\tremote\tunset\t-" in listing
    assert "varp\tvariable\t-\tunset\t-" in listing
    assert "nativep\tdefault\t-\tunset\t-" in listing
    assert "LOCKED_KEY" not in listing and "EXAMPLE_KEY" not in listing
    assert config.read_bytes() == inventory_saved and not state().get("probes")
    change(served_models={local_url: ["qwen4-35b-a3b"]}, probes=[])
    out = run("models")
    assert "DOWNLOAD GiB" in out
    assert ("provider llama.cpp: endpoint: http://127.0.0.1:18080 (local); models: qwen4-35b-a3b; "
            "credential: not set; served models (RAM/VRAM residency not verified): qwen4-35b-a3b") in out
    assert "provider locked: endpoint: http://127.0.0.1:18081 (local); models: none configured; credential: set (value hidden); not probed" in out
    assert "provider far: endpoint: https://remote.example.invalid (remote); models: none configured; credential: not set; not probed" in out
    assert "provider varp: endpoint: variable-based (value not shown); models: none configured; credential: not set; not probed" in out
    assert "provider nativep: endpoint: native default; models: none configured; credential: not set; not probed" in out
    assert "LOCKED_KEY" not in out and "EXAMPLE_KEY" not in out
    assert state()["probes"] == [local_url]
    assert config.read_bytes() == inventory_saved
    # An empty Ollama loaded inventory does not imply no model is running.
    change(loaded=[], probes=[])
    out = run("models", "loaded")
    assert "VRAM GiB" in out
    assert "served models (RAM/VRAM residency not verified): qwen4-35b-a3b" in out
    # One unavailable backend does not hide the others.
    change(served_models={}, probes=[])
    out = run("models")
    assert "DOWNLOAD GiB" in out
    assert "provider llama.cpp: endpoint: http://127.0.0.1:18080 (local); models: qwen4-35b-a3b; credential: not set; unavailable" in out
    change(served_models={}, probes=[], models_invalid=True)
    out = run("models")
    assert "provider llama.cpp: endpoint: http://127.0.0.1:18080 (local); models: qwen4-35b-a3b; credential: not set; unavailable (invalid models response)" in out
    change(models_invalid=False, probes=[], served_models={local_url: ["qwen4-35b-a3b"]})
    # Authenticated Ollama settings still fail closed, yet the eligible local
    # provider remains visible and attributed.
    inventory_config["providers"]["ollama"]["settings"]["apiKey"] = "{env:OLLAMA_API_KEY}"
    config.write_text(json.dumps(inventory_config))
    failed = sourced_status("ai_models list")
    assert failed[0] != 0
    assert "ollama: unavailable." in failed[1]
    assert "provider llama.cpp: endpoint: http://127.0.0.1:18080 (local); models: qwen4-35b-a3b; credential: not set; served models (RAM/VRAM residency not verified): qwen4-35b-a3b" in failed[1]
    assert state()["probes"] == [local_url]
    config.write_bytes(inventory_before)
    change(served_models={}, probes=[])

    # llama.cpp lifecycle (issue #67): detection comes only from native user
    # systemd metadata (ExecStart executable verification). Ambiguous,
    # unrelated, and changing units fail closed; lifecycle actions verify the
    # resulting state, never use sudo, and never touch Ollama, packages, or
    # model/session files.
    before = state()["transactions"]
    change(llama_units=[], llama_actions=[], probes=[], served_models={})
    out = run("llama", "status", ok=False)
    assert "No llama.cpp (llama-server) user service found" in out
    # An unrelated user unit is not adopted, started, or stopped.
    change(llama_units=[{"unit": "other-ai.service", "active": "active", "file": "enabled",
                         "exec": "/usr/bin/python3 -m fixture_server --port 9100"}])
    out = run("llama", "status", ok=False)
    assert "No llama.cpp" in out
    assert state()["llama_units"][0]["active"] == "active"
    # Multiple verified llama-server units are ambiguous: fail closed.
    change(llama_units=[
        {"unit": "llama-a.service", "active": "inactive", "file": "enabled",
         "exec": "/usr/bin/llama-server --port 8081"},
        {"unit": "llama-b.service", "active": "active", "file": "enabled",
         "exec": "/usr/local/bin/llama-server --host 0.0.0.0 --port 9090"}])
    out = run("llama", "stop", answer="y\n", ok=False)
    assert "Multiple llama.cpp user services found" in out
    assert "llama-a.service" in out and "llama-b.service" in out
    assert state()["llama_units"][1]["active"] == "active"
    assert not state().get("llama_actions")
    assert state()["transactions"] == before
    # Exercise the exact terminal entry point launched by the Quickshell
    # Manage button with real keyboard input and mocked systemd metadata.
    selection = menu_keys([b"2", b"\r", b"q"],
                          argv=["bash", str(CLI), "ai", "llama", "menu"],
                          fixture_env=env)
    assert "Select llama.cpp service" in selection, selection
    assert "llama-a.service (Stopped)" in selection, selection
    assert "llama-b.service (Running)" in selection, selection
    assert "Stop llama.cpp service" in selection, selection
    assert not state().get("llama_actions")
    assert "Unit: llama-a.service" in run("llama", "status", "llama-a.service")
    assert "Unit: llama-b.service" in run("llama", "status", "llama-b.service")
    run("llama", "stop", "missing.service", answer="y\n", ok=False)
    run("llama", "stop", "llama-b.service", answer="n\n")
    assert not state().get("llama_actions")
    run("llama", "stop", "llama-b.service", answer="y\n")
    assert state()["llama_actions"] == [["stop", "llama-b.service"]]
    assert state()["llama_units"][0]["active"] == "inactive"
    change(llama_actions=[])
    # Single verified unit: parse the endpoint from ExecStart argv (wildcard
    # host normalizes to loopback for probing) and report readiness.
    change(llama_units=[{"unit": "llama-server.service", "active": "active", "file": "enabled",
                         "exec": "/usr/bin/llama-server --host 0.0.0.0 --port 8080"}],
           served_models={"http://127.0.0.1:8080/v1/models": ["fixture-model"]}, probes=[])
    out = run("llama", "status")
    assert "Unit: llama-server.service" in out
    assert "Service state: active (unit file: enabled)" in out
    assert "Endpoint: http://127.0.0.1:8080/v1" in out
    assert "API ready" in out
    assert state()["probes"] == ["http://127.0.0.1:8080/v1/models"]
    # Starting an already-running unit is an idempotent no-op.
    out = run("llama", "start")
    assert "already running" in out
    assert not state().get("llama_actions")
    # Stop requires explicit confirmation; declining changes nothing.
    out = run("llama", "stop", answer="n\n")
    assert state()["llama_units"][0]["active"] == "active"
    assert not state().get("llama_actions")
    # Confirmed stop verifies the resulting inactive state.
    out = run("llama", "stop", answer="y\n")
    assert "Service is stopped" in out
    assert state()["llama_units"][0]["active"] == "inactive"
    # Start from stopped reaches active and reports readiness.
    change(probes=[])
    out = run("llama", "start")
    assert "Service is active" in out and "API ready" in out
    assert state()["llama_actions"] == [["stop", "llama-server.service"], ["start", "llama-server.service"]]
    # Restart is confirmed and verified active again.
    out = run("llama", "restart", answer="y\n")
    assert "Service is active" in out
    assert state()["llama_actions"][-1] == ["restart", "llama-server.service"]
    # A failing start job reports failure; a unit that stays failed is not
    # silently accepted as running.
    change(llama_units=[{"unit": "llama-server.service", "active": "inactive", "file": "enabled",
                         "exec": "/usr/bin/llama-server"}], llama_start_failure=True)
    out = run("llama", "start", ok=False)
    assert "systemctl start failed" in out
    change(llama_start_failure=False)
    change(llama_units=[{"unit": "llama-server.service", "active": "failed", "file": "enabled",
                         "exec": "/usr/bin/llama-server"}], llama_stays_failed=True)
    out = run("llama", "start", ok=False)
    assert "did not reach active state" in out and "final state: failed" in out
    change(llama_stays_failed=False)
    # The unit changing between detection and action fails closed; neither a
    # replaced executable nor a disappeared unit is acted upon.
    change(llama_units=[{"unit": "llama-server.service", "active": "inactive", "file": "enabled",
                         "exec": "/usr/bin/llama-server --port 8080"}],
           llama_mutate_after_show=True, llama_mutate_unit="llama-server.service",
           llama_mutate_exec="/usr/bin/other-binary --port 1")
    actions_before = state().get("llama_actions", [])
    out = run("llama", "start", ok=False)
    assert "changed or disappeared" in out
    assert state().get("llama_actions", []) == actions_before
    change(llama_units=[{"unit": "llama-server.service", "active": "inactive", "file": "enabled",
                         "exec": "/usr/bin/llama-server --port 8080"}],
           llama_mutate_after_show=True, llama_mutate_remove=True)
    out = run("llama", "start", ok=False)
    assert "changed or disappeared" in out
    # Unloaded unit files and transient units are both detected; the menu
    # state mapping is read-only and never fails the caller.
    change(llama_mutate_after_show=False, llama_mutate_remove=False,
           llama_units=[{"unit": "llama-off.service", "active": "inactive", "file": "disabled",
                         "exec": "/usr/bin/llama-server --port 8080", "loaded": False}])
    out = run("llama", "status")
    assert "Unit: llama-off.service" in out and "Service state: inactive" in out
    change(llama_units=[{"unit": "llama-run.service", "active": "active", "file": "transient",
                         "exec": "/usr/bin/llama-server", "transient": True}])
    assert "Unit: llama-run.service" in sourced("ai_llama_service status")
    assert sourced("ai_llama_service_state") == "Running"
    change(llama_units=[{"unit": "a.service", "active": "inactive", "file": "enabled",
                         "exec": "/usr/bin/llama-server"},
                        {"unit": "b.service", "active": "inactive", "file": "enabled",
                         "exec": "/bin/llama-server"}])
    assert sourced("ai_llama_service_state") == "Ambiguous"
    change(llama_units=[{"unit": "a.service", "active": "failed", "file": "enabled",
                         "exec": "/usr/bin/llama-server"}])
    assert sourced("ai_llama_service_state") == "Failed"
    change(llama_units=[{"unit": "a.service", "active": "deactivating", "file": "enabled",
                         "exec": "/usr/bin/llama-server"}])
    assert sourced("ai_llama_service_state") == "Stopping"
    change(llama_partial_show=True, llama_units=[
        {"unit": "unrelated.service", "active": "inactive", "file": "disabled",
         "exec": "/usr/bin/unrelated"},
        {"unit": "unrelated@.service", "active": "inactive", "file": "disabled",
         "exec": "/usr/bin/unrelated"},
        {"unit": "qwen4.service", "active": "active", "file": "disabled",
         "exec": "/usr/bin/llama-server --port 8081"},
    ])
    out = run("llama", "status")
    assert "qwen4.service" in out and "active" in out, out
    change(llama_partial_show=False, llama_units=[], served_models={}, probes=[])

    # Default model selection (issue #67 task 4): the native default is
    # reflected on each read; selection requires an actually configured
    # provider/model pair and preserves unrelated settings and independent
    # backends; custom default shapes are never silently rewritten.
    default_saved = config.read_bytes()
    default_config = {
        "theme": "custom",
        "providers": {
            "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"},
                       "models": {"qwen3.5:9b": {}, "fixture:latest": {}}},
            "llama.cpp": {"settings": {"baseURL": "http://127.0.0.1:18080/v1"},
                          "models": {"qwen4-35b-a3b": {}}},
        },
    }
    config.write_text(json.dumps(default_config))
    # An unset default reflects as native on every visit.
    assert sourced("ai_config default-status") == "native (unset)\n"
    # Explicit selection persists through the guarded write and preserves
    # unrelated settings; the summary reflects the saved default.
    run("models", "default", "llama.cpp", "qwen4-35b-a3b")
    selected = json.loads(config.read_text())
    assert selected["model"] == "llama.cpp/qwen4-35b-a3b"
    assert selected["providers"] == default_config["providers"]
    assert selected["theme"] == "custom"
    assert sourced("ai_config default-status") == "llama.cpp/qwen4-35b-a3b\n"
    assert "Default model: llama.cpp/qwen4-35b-a3b" in sourced("ai_menu_summary")
    # Validation fails closed without touching the file.
    before_fail = config.read_bytes()
    run("models", "default", "ollama", ok=False)
    run("models", "default", "nosuchprovider", "qwen4-35b-a3b", ok=False)
    run("models", "default", "ollama", "nosuch", ok=False)
    run("models", "default", "a/b", "m", ok=False)
    run("models", "default", "ol lama", "m", ok=False)
    run("models", "default", "ollama", "bad model", ok=False)
    assert config.read_bytes() == before_fail
    # External native changes are reflected on the next read, and a provider
    # removed natively can no longer be selected.
    native_change = json.loads(config.read_text())
    native_change["model"] = "ollama/qwen3.5:9b"
    config.write_text(json.dumps(native_change))
    assert sourced("ai_config default-status") == "ollama/qwen3.5:9b\n"
    native_removed = dict(native_change)
    native_removed["providers"] = {key: value for key, value in native_change["providers"].items()
                                   if key != "llama.cpp"}
    config.write_text(json.dumps(native_removed))
    before_gone = config.read_bytes()
    run("models", "default", "llama.cpp", "qwen4-35b-a3b", ok=False)
    assert config.read_bytes() == before_gone
    # A custom (dict-shaped) default is reported, preserved, and not rewritten.
    custom_default = json.loads(config.read_text())
    custom_default["model"] = {"model": "qwen3.5:9b", "providerID": "ollama"}
    config.write_text(json.dumps(custom_default))
    assert sourced("ai_config default-status") == "custom / native\n"
    before_custom = config.read_bytes()
    run("models", "default", "ollama", "qwen3.5:9b", ok=False)
    assert config.read_bytes() == before_custom
    assert "Default model: custom / native" in sourced("ai_menu_summary")
    # Non-plain JSON config fails closed and stays untouched.
    jsonc = config.with_suffix(".jsonc")
    config.rename(jsonc)
    jsonc.write_text("// native comments\n" + json.dumps(default_config))
    before_jsonc = jsonc.read_bytes()
    run("models", "default", "ollama", "qwen3.5:9b", ok=False)
    assert jsonc.read_bytes() == before_jsonc and not config.exists()
    jsonc.unlink()
    # Independent backends: the live Ollama selection flow still writes
    # ollama/<model> without disturbing configured providers or the endpoint.
    # (The existing endpoint guard treats extra ollama provider keys as
    # customized, so this flow uses the stock settings-only shape.)
    backend_config = {
        "theme": "custom",
        "providers": {
            "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}},
            "llama.cpp": {"settings": {"baseURL": "http://127.0.0.1:18080/v1"},
                          "models": {"qwen4-35b-a3b": {}}},
        },
    }
    config.write_text(json.dumps(backend_config))
    remote_endpoint = state()["endpoint"]
    change(endpoint="http://127.0.0.1:11434", models=["fixture:latest"], loaded=[])
    run("models", "select", "fixture:latest")
    result = json.loads(config.read_text())
    assert result["model"] == "ollama/fixture:latest"
    assert result["providers"] == backend_config["providers"]
    run("models", "default", "llama.cpp", "qwen4-35b-a3b")
    after = json.loads(config.read_text())
    assert after["model"] == "llama.cpp/qwen4-35b-a3b"
    assert after["providers"]["ollama"]["settings"]["baseURL"] == "http://127.0.0.1:11434/v1"
    change(endpoint=remote_endpoint, models=[], loaded=[])
    config.write_bytes(default_saved)

    # Optional Strata/Basalt backends (issue #69) remain independent of the
    # Ollama and llama.cpp flows. Native provider entries are discovered and
    # selectable without Awtarchy owning their engines, models, services or
    # session files; backend lifecycle actions do not rewrite OpenCode config.
    optional_backend_saved = config.read_bytes()
    optional_backend_config = {
        "theme": "custom",
        "providers": {
            "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1"}},
            "strata": {"settings": {"baseURL": "http://127.0.0.1:8080/v1"},
                       "models": {"qwen4-35b-a3b": {}}},
            "basalt": {"settings": {"baseURL": "http://127.0.0.1:8090/v1"},
                       "models": {"qwen4-35b-a3b": {}}},
        },
    }
    config.write_text(json.dumps(optional_backend_config))
    strata_url = "http://127.0.0.1:8080/v1/models"
    basalt_url = "http://127.0.0.1:8090/v1/models"
    backend_previous_endpoint = state()["endpoint"]
    change(endpoint="http://127.0.0.1:11434", probes=[], served_models={
        "http://127.0.0.1:11434/v1/models": [],
        strata_url: ["qwen4-35b-a3b"],
        basalt_url: ["qwen4-35b-a3b"],
    })
    backend_inventory_before = config.read_bytes()
    listing = sourced("ai_config provider-inventory")
    assert "strata\thttp://127.0.0.1:8080\tlocal\tunset\tqwen4-35b-a3b" in listing
    assert "basalt\thttp://127.0.0.1:8090\tlocal\tunset\tqwen4-35b-a3b" in listing
    assert config.read_bytes() == backend_inventory_before
    backend_status = run("models")
    assert "provider strata:" in backend_status and "qwen4-35b-a3b" in backend_status
    assert "provider basalt:" in backend_status and "qwen4-35b-a3b" in backend_status
    assert "RAM/VRAM residency not verified" in backend_status
    assert config.read_bytes() == backend_inventory_before
    run("models", "default", "strata", "qwen4-35b-a3b")
    selected_backends = json.loads(config.read_text())
    assert selected_backends["model"] == "strata/qwen4-35b-a3b"
    assert selected_backends["providers"] == optional_backend_config["providers"]
    run("models", "default", "basalt", "qwen4-35b-a3b")
    selected_backends = json.loads(config.read_text())
    assert selected_backends["model"] == "basalt/qwen4-35b-a3b"
    assert selected_backends["providers"] == optional_backend_config["providers"]
    external_change = json.loads(config.read_text())
    external_change["model"] = "strata/qwen4-35b-a3b"
    config.write_text(json.dumps(external_change))
    assert sourced("ai_config default-status") == "strata/qwen4-35b-a3b\n"
    external_change["providers"].pop("strata")
    config.write_text(json.dumps(external_change))
    external_before = config.read_bytes()
    run("models", "default", "strata", "qwen4-35b-a3b", ok=False)
    assert config.read_bytes() == external_before
    config.write_bytes(optional_backend_saved)

    (bins / "strata").symlink_to(mock)
    (bins / "basalt-inference").symlink_to(mock)
    (bins / "nvidia-smi").symlink_to(mock)
    change(strata_actions=[], strata_running=False, basalt_actions=[],
           strata_status_failure=False, strata_start_failure=False,
           strata_stop_failure=False, basalt_doctor_failure=False)
    backend_transactions = state()["transactions"]
    backend_requests = state()["requests"]
    out = run("strata", "status")
    assert "Strata fixture: not serving" in out
    out = run("strata", "start", answer="n\n")
    assert state()["strata_actions"] == [["launch", "--status"]]
    # Native setup is interactive; exercise the exact documented argv under a
    # PTY without allowing a real engine, model download or service operation.
    def backend_tty(*args, answer):
        result = subprocess.run(
            ["script", "-qefc", shlex.join(["bash", str(CLI), "ai", *args]), "/dev/null"],
            env={**env, "TERM": "xterm"}, input=answer,
            text=True, capture_output=True, timeout=25)
        assert result.returncode == 0, (args, result.returncode, result.stdout, result.stderr)
        return result.stdout + result.stderr

    out = backend_tty("strata", "start", answer="y\n")
    assert "Strata fixture native setup finished" in out
    assert state()["strata_actions"][-2:] == [["launch"], ["launch", "--status"]]
    out = run("strata", "stop", answer="n\n")
    assert state()["strata_actions"][-2:] == [["launch"], ["launch", "--status"]]
    out = run("strata", "stop", answer="y\n")
    assert "Strata fixture stopped" in out
    assert state()["strata_actions"][-1] == ["launch", "--stop"]
    change(strata_status_failure=True)
    out = run("strata", "status", ok=False)
    assert "Strata native status failed" in out
    change(strata_status_failure=False, strata_start_failure=True)
    # backend_tty asserts success above; exercise the failure with a direct PTY.
    result = subprocess.run(
        ["script", "-qefc", shlex.join(["bash", str(CLI), "ai", "strata", "start"]), "/dev/null"],
        env={**env, "TERM": "xterm"}, input="y\n", text=True, capture_output=True, timeout=25)
    assert result.returncode != 0
    assert "Strata native setup did not complete" in result.stdout + result.stderr
    change(strata_start_failure=False, strata_stop_failure=True)
    out = run("strata", "stop", answer="y\n", ok=False)
    assert "Strata native stop did not complete" in out
    change(strata_stop_failure=False)

    out = run("basalt", "status")
    assert "Basalt command available: basalt-inference" in out
    assert "GPU: Fixture Blackwell; compute capability 12.0; driver 580.0; total memory 24000 MiB." in out
    assert "does not verify those requirements" in out
    change(nvidia_query_failure=True,
           nvidia_gpu_fallback="Fixture Older, 570.0, 12000")
    out = run("basalt", "status")
    assert "GPU: Fixture Older; driver 570.0; total memory 12000 MiB; compute capability unavailable." in out
    assert "does not verify those requirements" in out
    change(nvidia_query_failure=False)
    out = run("basalt", "doctor")
    assert "Basalt fixture doctor" in out
    assert state()["basalt_actions"] == [["doctor"]]
    change(basalt_doctor_failure=True)
    out = run("basalt", "doctor", ok=False)
    assert "Basalt native doctor failed" in out
    change(basalt_doctor_failure=False)
    out = run("basalt", "guide")
    assert "guidance-only" in out
    assert "https://github.com/jesdga95/basalt" in out
    assert state()["transactions"] == backend_transactions
    assert state()["requests"] == backend_requests
    assert config.read_bytes() == optional_backend_saved
    change(endpoint=backend_previous_endpoint)
    (bins / "strata").unlink()
    (bins / "basalt-inference").unlink()
    (bins / "nvidia-smi").unlink()

    # Issue #68 desktop polling uses one read-only JSON snapshot. It reuses
    # the existing status classifiers and eligible local API checks, reflects
    # external native/service/model changes on the next read, fails closed on
    # unsafe config, and never performs a lifecycle transaction or claims
    # unsupported residency/generation state.
    bar_saved = config.read_bytes()
    bar_config = {
        "providers": {
            "ollama": {"settings": {"baseURL": "http://127.0.0.1:11434/v1",
                                     "apiKey": "{env:OLLAMA_API_KEY}"},
                       "models": {"qwen3.5:9b": {}}},
            "llama.cpp": {"settings": {"baseURL": "http://127.0.0.1:18080/v1"},
                          "models": {"qwen4-35b-a3b": {}}},
            "strata": {"settings": {"baseURL": "http://127.0.0.1:8080/v1"},
                       "models": {"qwen4-35b-a3b": {}}},
            "remote": {"settings": {"baseURL": "https://remote.example.invalid/v1"}},
            "variable": {"settings": {"baseURL": "{env:BAR_VAR_ENDPOINT}"}},
            "native": {"settings": {}},
            "invalid": {"settings": {"baseURL": "file:///etc/passwd"}},
        },
    }
    config.write_text(json.dumps(bar_config))
    change(packages=["ollama"], active=True, endpoint="http://127.0.0.1:11434",
           llama_units=[{"unit": "llama-server.service", "active": "active",
                         "file": "enabled", "exec": "/usr/bin/llama-server --port 8080"}],
           llama_actions=[], strata_actions=[], basalt_actions=[],
           probes=[], served_models={}, loaded=[],
           strata_status_failure=False, strata_status_invalid=False)

    def bar_snapshot(*args, ok=True):
        result = subprocess.run(["bash", str(CLI), "ai", "bar-status", *args],
                                env=env, text=True, capture_output=True, timeout=20)
        assert (result.returncode == 0) == ok, (args, result.returncode, result.stdout, result.stderr)
        return result

    def read_only_suffix(before):
        after = state()
        for key in ("transactions", "llama_actions", "basalt_actions"):
            assert after[key] == before[key], (key, before[key], after[key])
        assert all(action == ["launch", "--status", "--output", "json"]
                   for action in after["strata_actions"]), after["strata_actions"]
        return after

    before = state()
    first = bar_snapshot()
    snapshot = json.loads(first.stdout)
    assert first.stderr == "" and snapshot["schema"] == 4 and snapshot["available"] is True
    assert snapshot["default_model"] == "native (unset)"
    assert snapshot["ollama"]["service"] == "Running"
    assert snapshot["ollama"]["endpoint"] == "local"
    assert snapshot["ollama"]["configured_models"] == ["qwen3.5:9b"]
    assert snapshot["ollama"]["served"] == {
        "state": "not-probed", "models": [],
        "reason": "not an eligible local credential-free endpoint"}
    assert snapshot["ollama"]["resident"]["state"] == "not-probed"
    assert snapshot["llama_cpp"]["service"] == "Running"
    assert snapshot["llama_cpp"]["served"] == {
        "state": "unavailable", "models": [], "reason": "probe failed or invalid response"}
    assert snapshot["strata"]["state"] == "CLI not installed"
    assert snapshot["strata"]["cli_installed"] is False
    assert snapshot["strata"]["service"] == "Unknown"
    assert snapshot["strata"]["status"]["state"] == "not-installed"
    assert snapshot["basalt"] == {"command": "", "service": "not installed"}
    # Issue #72: the thermal section is a read-only snapshot of the optional
    # monitor state; with no configuration it reports the fixture sensors.
    thermal = snapshot["thermal"]
    assert thermal["enabled"] is False and thermal["monitor_running"] is False
    assert thermal["intervention_active"] is False and thermal["warnings"] == []
    # Issue #117: the snapshot carries the workload protection mode, the
    # session manual fan request and per-GPU intervention sources.
    assert thermal["workload_mode"] == "ai-only", thermal
    assert thermal["manual_max"] == {"requested": False, "active": False, "gpus": []}, thermal
    assert thermal["gpus"] == [{"driver": "amdgpu", "fan_mode": "automatic",
                                "fan_pwm": 30, "fan_rpm": 900,
                                "hottest_temp": 51000, "id": "hwmon0",
                                "latched": False, "sources": [], "support": "fan-control"}], thermal
    assert thermal["updated"] is None
    by_provider = {row["id"]: row for row in snapshot["providers"]}
    assert by_provider["llama.cpp"]["endpoint"] == "local"
    assert by_provider["remote"]["endpoint"] == "remote"
    assert by_provider["variable"]["endpoint"] == "variable"
    assert by_provider["native"]["endpoint"] == "default"
    assert by_provider["invalid"]["endpoint"] == "invalid"
    assert by_provider["strata"]["credential"] == "unset"
    assert by_provider["ollama"]["credential"] == "set"
    assert by_provider["remote"]["served"]["state"] == "not-probed"
    assert by_provider["variable"]["served"]["state"] == "not-probed"
    assert by_provider["native"]["served"]["state"] == "not-probed"
    assert by_provider["invalid"]["served"]["state"] == "not-probed"
    assert "apiKey" not in by_provider["ollama"] and "OLLAMA_API_KEY" not in json.dumps(by_provider["ollama"])
    assert snapshot["generating"] == "unavailable"
    # Issue #80: the sleep-guard section is optional; the fake home has no
    # staged shared guard, so the snapshot reports null rather than failing.
    assert snapshot["sleep_guard"] is None
    assert "18080" not in first.stdout and "remote.example.invalid" not in first.stdout
    assert "OLLAMA_API_KEY" not in first.stdout
    after = read_only_suffix(before)
    assert set(after["probes"]) == {"http://127.0.0.1:18080/v1/models",
                                    "http://127.0.0.1:8080/v1/models"}, (after["probes"], first.returncode, first.stderr, snapshot["llama_cpp"], snapshot["providers"])

    # Issue #80: a staged shared guard flows its read-only status snapshot
    # into the bar payload without any lifecycle transaction or extra probe.
    guard_dir = home / "config/awtarchy/scripts"
    guard_dir.mkdir(parents=True, exist_ok=True)
    guard_stub = guard_dir / "ai_activity_guard.py"
    guard_stub.write_text(
        '#!/usr/bin/env python3\n'
        'import sys\n'
        'if sys.argv[1:2] == ["status"]:\n'
        '    print(\'{"enabled":true,"state":"processing",'
        '"reason":"AI processing active (strata strata:qwen4: busy=true)",'
        '"probeFailures":0,"backends":[{"name":"strata","id":"strata:qwen4",'
        '"state":"busy","detail":"busy=true"}]}\')\n'
        '    raise SystemExit(0)\n'
        'raise SystemExit(1)\n')
    guard_before = state()
    guarded = json.loads(bar_snapshot().stdout)
    assert guarded["schema"] == 4 and guarded["available"] is True
    assert guarded["sleep_guard"]["enabled"] is True
    assert guarded["sleep_guard"]["state"] == "processing"
    assert guarded["sleep_guard"]["backends"][0]["id"] == "strata:qwen4"
    guard_after = read_only_suffix(guard_before)
    assert set(guard_after["probes"]) == set(after["probes"])
    guard_stub.unlink()

    # A credential-free local Ollama exposes both a served-model list and a
    # positively verified /api/ps residency record. Serving and residency stay
    # separate from active generation, which remains unavailable.
    eligible = json.loads(config.read_text())
    eligible["providers"]["ollama"]["settings"].pop("apiKey")
    eligible["providers"].pop("strata")
    # Native provider IDs are arbitrary. Rename the previous exact llama.cpp
    # provider so the verified llama-server unit endpoint remains the only
    # source of llama.cpp service attribution.
    eligible["providers"]["local-inference"] = eligible["providers"].pop("llama.cpp")
    eligible["model"] = "local-inference/qwen4-35b-a3b"
    config.write_text(json.dumps(eligible))
    change(active=True, loaded=["qwen3.5:9b"], probes=[],
           served_models={
               "http://127.0.0.1:11434/v1/models": ["qwen3.5:9b"],
               "http://127.0.0.1:18080/v1/models": ["qwen4-35b-a3b"],
               "http://127.0.0.1:8080/v1/models": ["fixture-llama-service"],
           })
    (bins / "strata").symlink_to(mock)
    (bins / "basalt-inference").symlink_to(mock)
    before = state()
    second_result = bar_snapshot()
    second = json.loads(second_result.stdout)
    assert second["schema"] == 4 and second["available"] is True
    assert second["default_model"] == "local-inference/qwen4-35b-a3b"
    assert second["ollama"]["service"] == "Running"
    assert second["ollama"]["served"] == {"state": "ok", "models": ["qwen3.5:9b"], "truncated": False}
    assert second["ollama"]["resident"] == {
        "state": "ok", "truncated": False,
        "models": [{"name": "qwen3.5:9b", "size_bytes": 5368709120,
                    "vram_bytes": 4294967296}]}, (second["ollama"], state()["requests"][-10:], state()["loaded"], config.read_text(), second_result.stderr)
    assert second["llama_cpp"]["served"] == {
        "state": "ok", "models": ["fixture-llama-service"], "truncated": False}
    assert second["strata"]["cli_installed"] is True
    assert second["strata"]["service"] == "Not serving"
    assert second["strata"]["status"] == {"state": "ok", "serving": False, "launches": [], "truncated": False}
    assert second["basalt"]["command"] == "basalt-inference"
    assert second["basalt"]["service"] == "unmanaged"
    second_providers = {row["id"]: row for row in second["providers"]}
    assert "strata" not in second_providers and "llama.cpp" not in second_providers
    assert second_providers["local-inference"]["served"] == {
        "state": "ok", "models": ["qwen4-35b-a3b"], "truncated": False}
    assert second["generating"] == "unavailable"
    assert "11434" not in second_result.stdout and "18080" not in second_result.stdout
    assert "OLLAMA_API_KEY" not in second_result.stdout
    after = read_only_suffix(before)
    assert set(after["probes"]) == {"http://127.0.0.1:11434/v1/models",
                                    "http://127.0.0.1:18080/v1/models",
                                    "http://127.0.0.1:8080/v1/models"}
    assert after["requests"] == before["requests"] + [["ps", {}]]

    # Native Strata JSON status distinguishes a ready launch from no launch
    # without exposing its URL. A malformed native response fails closed to
    # unavailable rather than inventing serving or residency state.
    change(strata_running=True, strata_actions=[], probes=[], served_models={})
    before = state()
    serving_result = bar_snapshot()
    serving = json.loads(serving_result.stdout)
    assert serving["strata"]["service"] == "Serving"
    assert serving["strata"]["status"] == {
        "state": "ok", "serving": True,
        "launches": [{"name": "fixture", "state": "ready"}], "truncated": False}
    assert "http://127.0.0.1:8080" not in serving_result.stdout
    assert '"url"' not in serving_result.stdout and '"port"' not in serving_result.stdout
    after = read_only_suffix(before)
    assert after["strata_actions"] == [["launch", "--status", "--output", "json"]]
    change(strata_slow_status=True, strata_launch_name="Qwen 4", strata_actions=[])
    slow = json.loads(bar_snapshot().stdout)
    assert slow["strata"]["service"] == "Serving"
    assert slow["strata"]["status"]["launches"] == [{"name": "Qwen 4", "state": "ready"}]
    change(strata_slow_status=False, strata_launch_name="fixture", strata_status_invalid=True, strata_actions=[])
    before = state()
    invalid_strata_result = bar_snapshot()
    invalid_strata = json.loads(invalid_strata_result.stdout)
    assert invalid_strata["strata"]["service"] == "Unknown"
    assert invalid_strata["strata"]["status"]["state"] == "unavailable"
    assert invalid_strata["strata"]["status"]["serving"] is None
    assert invalid_strata["strata"]["status"]["launches"] == []
    read_only_suffix(before)

    # External service and CLI changes are visible on the next poll. A stopped
    # Ollama is not residency-probed, and an ambiguous/failed llama unit is
    # never adopted or acted upon by the read-only snapshot.
    change(active=False, strata_status_invalid=False, strata_running=False,
           llama_units=[{"unit": "llama-server.service", "active": "failed",
                         "file": "enabled", "exec": "/usr/bin/llama-server --port 8080"}],
           probes=[], served_models={}, loaded=[])
    before = state()
    stopped_result = bar_snapshot()
    stopped = json.loads(stopped_result.stdout)
    assert stopped["ollama"]["service"] == "Stopped"
    assert stopped["ollama"]["resident"]["state"] == "unavailable"
    assert stopped["llama_cpp"]["service"] == "Failed"
    assert stopped["strata"]["service"] == "Not serving"
    after = read_only_suffix(before)
    assert set(after["probes"]) == {"http://127.0.0.1:11434/v1/models",
                                    "http://127.0.0.1:18080/v1/models"}
    assert after["requests"] == before["requests"]

    # Unsafe/invalid native config removes provider visibility without
    # breaking the rest of the bounded status snapshot or rewriting config.
    config.write_text("{invalid json")
    change(probes=[], served_models={}, strata_actions=[])
    before = state()
    invalid_result = bar_snapshot()
    invalid = json.loads(invalid_result.stdout)
    assert invalid["available"] is True and invalid["providers"] == []
    assert invalid["ollama"]["endpoint"] == "unavailable"
    assert invalid["ollama"]["served"]["state"] == "not-probed"
    assert invalid["llama_cpp"]["served"]["state"] == "not-probed"
    assert config.read_text() == "{invalid json"
    read_only_suffix(before)
    run("bar-status", "unexpected", ok=False)
    config.write_bytes(bar_saved)
    change(endpoint=backend_previous_endpoint)

    run("models", "pull", "foo:cloud", answer="y\n", ok=False)
    assert "remote/custom" in run("status")
    change(offline=True)
    run("status", ok=False)
    assert json.loads(config.read_text())["theme"] == "custom"
    print("PASS: optional AI management, ownership, launcher, configuration, service and model API")