#!/usr/bin/env bash
# Shared screenshot and login sound preferences across Awtarchy compositors.
set -euo pipefail

usage() {
    printf 'Usage: screenshot_sound.sh get | is-enabled login | set enabled|login|direct|satty|print true|false | play direct|satty|print\n' >&2
    return 2
}

[[ $# -ge 1 ]] || { usage; exit 2; }

# Session sounds use independent, user-owned state. The original screenshot
# preference format, login mute and capture PCM remain unchanged.
case "$1" in
    session-*)
        python3 - "$@" <<'PY'
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import wave

EVENTS = ("login", "lock", "unlock")
LIMITS = {"login": 30, "lock": 5, "unlock": 5}
MAX_BYTES = 32 * 1024 * 1024
FORMATS = {".wav": "wav", ".mp3": "mp3", ".flac": "flac",
           ".ogg": "ogg", ".opus": "ogg"}
DEFAULTS = {"lock": False, "unlock": False}
home = Path(os.environ["HOME"])
state_home = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state")
directory = state_home / "awtarchy/session-sounds"
prefs = directory / "preferences.json"


def safe_directory(create=False):
    if not state_home.is_absolute():
        raise ValueError("Session sound state path must be absolute")
    for path in (state_home, directory.parent, directory):
        if path.is_symlink() or (path.exists() and
                (not path.is_dir() or path.stat().st_uid != os.getuid())):
            raise ValueError("Unsafe session sound directory")
    if create:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        safe_directory()


def regular_open(path, *, owned=True, limit=MAX_BYTES):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_size > limit
                or (owned and info.st_uid != os.getuid())):
            raise ValueError("Unsafe or oversized audio/state file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_prefs():
    safe_directory()
    try:
        with regular_open(prefs, limit=4096) as source:
            values = json.load(source)
    except FileNotFoundError:
        return dict(DEFAULTS)
    if (not isinstance(values, dict) or set(values) != set(DEFAULTS)
            or any(type(value) is not bool for value in values.values())):
        raise ValueError("Invalid session sound preferences")
    return values


def destination(event):
    return directory / (event + ".wav")


def valid_wav(path, event):
    with regular_open(path) as source, wave.open(source, "rb") as audio:
        frames, rate = audio.getnframes(), audio.getframerate()
        channels, width = audio.getnchannels(), audio.getsampwidth()
        if (not 0 < frames <= LIMITS[event] * rate or not 8000 <= rate <= 192000
                or channels not in (1, 2) or width not in (1, 2, 3, 4)
                or audio.getcomptype() != "NONE"
                or frames * channels * width > MAX_BYTES
                or len(audio.readframes(frames)) != frames * channels * width):
            raise ValueError("Invalid PCM WAV or sound exceeds duration limit")


def custom_path(event):
    safe_directory()
    path = destination(event)
    try:
        valid_wav(path, event)
    except (OSError, ValueError, EOFError, wave.Error):
        return None
    return path


def safe_destination(path):
    try:
        with regular_open(path):
            pass
    except FileNotFoundError:
        pass


def import_sound(event, selected):
    path = Path(selected).expanduser()
    if (not path.is_absolute() or "\n" in str(path) or "\r" in str(path)
            or path.suffix.lower() not in FORMATS):
        raise ValueError("Select an absolute WAV, MP3, FLAC, OGG or Opus file")
    fmt = FORMATS[path.suffix.lower()]
    target = destination(event)
    safe_destination(target)
    # Copy into private storage; reject invalid imports without touching the
    # currently selected sound. No dependency on the original file afterward.
    with tempfile.TemporaryDirectory(prefix=".import-", dir=directory) as temp:
        staged = Path(temp) / ("input." + fmt)
        with regular_open(path, owned=False) as source, staged.open("xb") as out:
            data = source.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("Audio file exceeds 32 MiB")
            out.write(data)
        if fmt == "wav":
            candidate = staged
        else:
            decoder = shutil.which("ffmpeg")
            if not decoder:
                raise ValueError("MP3/FLAC/OGG/Opus import requires ffmpeg; use a PCM WAV instead")
            candidate = Path(temp) / "converted.wav"
            result = subprocess.run([
                decoder, "-nostdin", "-v", "error", "-xerror",
                "-protocol_whitelist", "file,pipe", "-f", fmt, "-i", str(staged),
                "-map", "0:a:0", "-vn", "-sn", "-dn", "-t", str(LIMITS[event] + 1),
                "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
                "-f", "wav", "-y", str(candidate)
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            if result.returncode:
                raise ValueError("Unable to decode selected audio")
        valid_wav(candidate, event)
        os.replace(candidate, target)


def stock_login():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if desktop == "sway":
        preferred = config / "sway/awtarchy/assets/awtarchy-login.mp3"
        legacy = config / "sway/awtarchy-trial/awtarchy-login.mp3"
    elif desktop == "umbriel":
        preferred = config / "umbriel/awtarchy/assets/awtarchy-login.mp3"
        legacy = config / "umbriel/awtarchy/awtarchy-login.mp3"
    else:
        preferred = legacy = config / "hypr/sounds/awtarchy-login.mp3"
    path = preferred if preferred.exists() or preferred.is_symlink() else legacy
    with regular_open(path):
        pass
    return path


def default_tone(event):
    # Short two-note chimes: descending on lock, rising on unlock.
    rate = 48000
    notes = (523.25, 392.0) if event == "lock" else (392.0, 523.25)
    pcm = bytearray()
    for index in range(int(rate * 0.20)):
        t = index / rate
        value = 0.0
        for start, freq in zip((0.0, 0.075), notes):
            position = (t - start) / 0.12
            if 0 <= position < 1:
                value += 0.36 * math.sin(math.pi * position) ** 2 * math.sin(
                    2 * math.pi * freq * (t - start))
        pcm.extend(struct.pack("<h", int(value * 32767)))
    return bytes(pcm)


def play(event):
    player = shutil.which("pw-play")
    if not player:
        raise ValueError("PipeWire playback is unavailable")
    path = custom_path(event)
    args = [player]
    data = None
    if event != "login":
        args += ["--volume=0.35"]
    if event == "login":
        args.append(str(path or stock_login()))
    elif path:
        args.append(str(path))
    else:
        args += ["--raw", "--format=s16", "--rate=48000", "--channels=1",
                 "--latency=20ms", "-"]
        data = default_tone(event)
    result = subprocess.run(args, input=data, stdin=None if data is not None else subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=LIMITS[event] + 5)
    if result.returncode:
        raise ValueError("Audio playback failed")


def choose_file(event):
    picker = shutil.which("zenity")
    if not picker:
        raise ValueError("File picker unavailable; enter an audio path instead")
    result = subprocess.run([
        picker, "--file-selection", "--title=Choose " + event + " sound",
        "--file-filter=Audio | *.wav *.WAV *.mp3 *.MP3 *.flac *.FLAC *.ogg *.OGG *.opus *.OPUS"
    ], capture_output=True, text=True, timeout=300)
    if result.returncode == 1:
        return None
    if result.returncode:
        raise ValueError("Audio file picker failed")
    return result.stdout.rstrip("\n")


def main(args):
    command, *tail = args
    if command == "session-get" and not tail:
        print(json.dumps({**read_prefs(), "custom": {
            event: custom_path(event) is not None for event in EVENTS}}))
        return
    if len(tail) < 1 or tail[0] not in EVENTS:
        raise ValueError("Invalid session sound event")
    event = tail[0]
    if command == "session-path" and tail == ["login"]:
        path = custom_path(event)
        if path:
            print(path)
        return
    if command in ("session-play", "session-preview") and len(tail) == 1:
        if command == "session-play" and (event == "login" or not read_prefs()[event]):
            return
        play(event)
        return
    if command == "session-set" and event in DEFAULTS and len(tail) == 2 \
            and tail[1] in ("true", "false"):
        value = tail[1] == "true"
    elif command == "session-import" and len(tail) == 2:
        selected = tail[1]
    elif command == "session-choose" and len(tail) == 1:
        selected = choose_file(event)
        if selected is None:
            return
    elif command != "session-reset" or len(tail) != 1:
        raise ValueError("Invalid session sound command")

    os.umask(0o077)
    safe_directory(create=True)
    fd = os.open(directory / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
                 | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "rb+") as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("Unsafe session sound lock")
        fcntl.flock(lock, fcntl.LOCK_EX)
        if command == "session-set":
            values = read_prefs()
            with tempfile.NamedTemporaryFile(mode="w", prefix=".prefs-",
                                             dir=directory, delete=False) as out:
                temp = Path(out.name)
                try:
                    values[event] = value
                    json.dump(values, out)
                    out.flush()
                    os.replace(temp, prefs)
                finally:
                    temp.unlink(missing_ok=True)
        elif command == "session-reset":
            target = destination(event)
            safe_destination(target)
            target.unlink(missing_ok=True)
        else:
            import_sound(event, selected)


try:
    main(sys.argv[1:])
except (OSError, ValueError, EOFError, wave.Error, subprocess.TimeoutExpired) as error:
    print("Session sound: " + str(error), file=sys.stderr)
    sys.exit(1)
PY
        exit $?
        ;;
esac

action="$1"
case "$action" in
    get) [[ $# -eq 1 ]] || { usage; exit 2; } ;;
    is-enabled) [[ $# -eq 2 && "$2" == login ]] || { usage; exit 2; } ;;
    set)
        [[ $# -eq 3 ]] || { usage; exit 2; }
        case "$2" in enabled|login|direct|satty|print) ;; *) usage; exit 2 ;; esac
        case "$3" in true|false) ;; *) usage; exit 2 ;; esac
        ;;
    play)
        [[ $# -eq 2 ]] || { usage; exit 2; }
        case "$2" in direct|satty|print) ;; *) usage; exit 2 ;; esac
        ;;
    *) usage; exit 2 ;;
esac

state_home="$HOME/.local/state"
if [[ -v XDG_STATE_HOME && -n "$XDG_STATE_HOME" ]]; then
    state_home="$XDG_STATE_HOME"
fi
state_dir="$state_home/awtarchy"
state_file="$state_dir/screenshot-sound.conf"
enabled=true
login=true
direct=true
satty=true
print=true

load_preferences() {
    [[ ! -L "$state_home" && ! -L "$state_dir" && ! -L "$state_file" ]] || {
        printf 'Unsafe screenshot sound state path\n' >&2
        return 1
    }
    [[ -e "$state_file" ]] || return 0
    [[ -f "$state_file" && -O "$state_file" ]] || {
        printf 'Unsafe screenshot sound state file\n' >&2
        return 1
    }
    local key value
    while IFS='=' read -r key value || [[ -n "$key" ]]; do
        case "$key" in enabled|login|direct|satty|print)
            case "$value" in
                true|false) printf -v "$key" '%s' "$value" ;;
                *) printf 'Invalid screenshot sound state value\n' >&2; return 1 ;;
            esac ;;
        *) printf 'Invalid screenshot sound state entry\n' >&2; return 1 ;;
        esac
    done < "$state_file"
}

if [[ "$action" == set ]]; then
    umask 077
    [[ ! -L "$state_home" && ! -L "$state_dir" ]] || {
        printf 'Unsafe screenshot sound directory\n' >&2; exit 1;
    }
    mkdir -p -- "$state_dir"
    [[ -d "$state_dir" && ! -L "$state_dir" && -O "$state_dir" ]] || exit 1
    lock="$state_dir/screenshot-sound.lock"
    [[ ! -L "$lock" && ( ! -e "$lock" || ( -f "$lock" && -O "$lock" ) ) ]] || exit 1
    exec 8>"$lock"
    flock 8
    load_preferences
    printf -v "$2" '%s' "$3"
    temp="$(mktemp "$state_dir/.screenshot-sound-XXXXXXXX")"
    trap 'if [[ -n "$temp" ]]; then rm -f -- "$temp"; fi' EXIT
    printf 'enabled=%s\nlogin=%s\ndirect=%s\nsatty=%s\nprint=%s\n' \
        "$enabled" "$login" "$direct" "$satty" "$print" > "$temp"
    mv -fT -- "$temp" "$state_file"
    temp=""
    exit 0
fi

if ! load_preferences; then
    # Invalid state must not silently turn muted sounds on.
    [[ "$action" == play ]] && exit 0
    exit 1
fi
if [[ "$action" == get ]]; then
    printf '{"enabled":%s,"login":%s,"direct":%s,"satty":%s,"print":%s}\n' \
        "$enabled" "$login" "$direct" "$satty" "$print"
    exit 0
fi
if [[ "$action" == is-enabled ]]; then
    [[ "$login" == true ]]
    exit $?
fi

[[ "$enabled" == true ]] || exit 0
case "$2" in
    direct) [[ "$direct" == true ]] || exit 0 ;;
    satty) [[ "$satty" == true ]] || exit 0 ;;
    print) [[ "$print" == true ]] || exit 0 ;;
esac
command -v pw-play >/dev/null 2>&1 || exit 0
command -v python3 >/dev/null 2>&1 || exit 0

# Exact user-selected 180ms "Classic: tighter double-click" at 15% volume.
# Fully detached playback cannot delay captures or inherit compositor locks.
(
    python3 -c '
import math
import random
import struct
import sys

rate = 48000
rng = random.Random(2026)

def burst(t, start, duration, strength, decay=6):
    x = (t - start) / duration
    if not 0 <= x < 1:
        return 0.0
    return strength * math.exp(-decay * x)

def tone(t, start, duration, frequency, strength):
    x = (t - start) / duration
    if not 0 <= x < 1:
        return 0.0
    envelope = math.sin(math.pi * x) ** 2
    return strength * envelope * math.sin(
        2 * math.pi * frequency * (t - start)
    )

samples = []
for i in range(int(rate * 0.18)):
    t = i / rate
    noise = rng.uniform(-1, 1)
    value = noise * (
        burst(t, 0.005, 0.042, 1.0) +
        burst(t, 0.064, 0.058, 1.0)
    )
    value += tone(t, 0.006, 0.049, 170, 0.45)
    samples.append(value)

peak = max(abs(s) for s in samples) or 1.0
pcm = bytearray()
for value in samples:
    sample = max(-32768, min(32767, int(value / peak * 28000)))
    pcm.extend(struct.pack("<h", sample))
sys.stdout.buffer.write(pcm)
' | pw-play --raw --format=s16 --rate=48000 --channels=1 \
    --volume=0.15 --latency=20ms - >/dev/null 2>&1
) 8>&- 9>&- </dev/null >/dev/null 2>&1 &
