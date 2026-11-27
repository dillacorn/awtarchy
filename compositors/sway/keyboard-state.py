#!/usr/bin/env python3
"""Best-effort keyboard LED state for Sway and Umbriel, without input access."""
import argparse
import json
from pathlib import Path
import time


def read_keyboards(led_root: Path):
    values = []
    for led in sorted(led_root.glob("*::capslock/brightness")):
        try:
            values.append({"capsLock": int(led.read_text(encoding="ascii").strip()) > 0})
        except (OSError, ValueError):
            continue
    return values


def watch(led_root: Path, interval: float = 0.25):
    """Publish initial state and changes only; discover devices on every sample."""
    previous = None
    while True:
        enabled = any(k["capsLock"] for k in read_keyboards(led_root))
        if enabled != previous:
            print("1" if enabled else "0", flush=True)
            previous = enabled
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    led_root = Path("/sys/class/leds")
    if args.watch:
        watch(led_root)
    else:
        print(json.dumps({"keyboards": read_keyboards(led_root)}))


if __name__ == "__main__":
    main()
