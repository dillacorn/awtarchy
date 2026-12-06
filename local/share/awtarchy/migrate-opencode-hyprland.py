#!/usr/bin/env python3
"""Restore stock OpenCode utility bindings and geometry in preserved Hyprland Lua.

Only exact Awtarchy anchors are used. Unknown/custom shortcuts and rules are
left intact; the caller owns validation, rollback and persistent backups.
"""
from pathlib import Path
import re
import sys


def migrate(live: Path, staged: Path, output: Path) -> None:
    original = live.read_text(encoding="utf-8")
    target = staged.read_text(encoding="utf-8")
    text = original

    def line(prefix):
        matches = [row for row in target.splitlines() if row.startswith(prefix)]
        if len(matches) != 1:
            raise ValueError(f"Expected one staged Awtarchy line: {prefix}")
        return matches[0]

    def uncommented(value):
        return "\n".join(row for row in value.splitlines()
                         if not row.lstrip().startswith("--"))

    # Migrate only an exact stock command, including the prior tiled guard.
    # A different user-selected command stays.
    command = line("local opencode_float = ")
    prior = command.replace('= "', '= "APP_NO_LAUNCH_IF_TILED=1 ', 1)
    previous = command.replace(" --return-menu --continue", " --continue", 1)
    previous_guard = previous.replace('= "', '= "APP_NO_LAUNCH_IF_TILED=1 ', 1)
    historical = {prior, previous, previous_guard} - {command}
    rows = text.splitlines()
    matches = [row for row in rows if row in historical]
    if len(matches) == 1 and command not in rows:
        text = re.sub(r"(?m)^" + re.escape(matches[0]) + r"$",
                      lambda _: command, text, count=1)

    # Older preserved configurations have neither the variable nor its two
    # binds. Insert only when both stock launcher-list anchors are present,
    # and never overwrite a custom use of the shortcut.
    active = uncommented(text)
    if ("opencode_float" not in active
            and "awtarchy-opencode-float" not in active
            and not re.search(r'\bSUPER\s*\+\s*O\b', active, re.IGNORECASE)):
        btop = line("local btop = ")
        anchor = '    { "SUPER + SHIFT + B", btop },'
        default = "\n" + anchor + "\n"
        noalt = "\n    " + anchor + "\n"
        if (text.count(btop + "\n") == 1 and text.count(default) == 1
                and text.count(noalt) == 1):
            text = text.replace(btop + "\n", btop + "\n" + command + "\n", 1)
            text = text.replace(default, default +
                                '    { "SUPER + O", opencode_float },\n', 1)
            text = text.replace(noalt, noalt +
                                '        { "SUPER + O", opencode_float },\n', 1)
        else:
            print("OpenCode migration: custom launcher structure retained; review Super+O.")

    # Restore missing stock geometry even if the command already existed.
    # If any non-stock rule for the identity is present, leave its entire
    # geometry policy to the owner rather than creating competing rules.
    rules = [row for row in target.splitlines()
             if row.startswith('hl.window_rule({ match = { class = "^(awtarchy-opencode-float)$"')]
    if len(rules) != 3:
        raise ValueError("Staged OpenCode geometry rules are incomplete")
    existing = [row.strip() for row in uncommented(text).splitlines()
                if "hl.window_rule(" in row and "awtarchy-opencode-float" in row]
    if (command in text or prior in text) and all(row in rules for row in existing):
        missing = [row for row in rules if row not in existing]
        anchor = line('hl.window_rule({ match = { class = "^(btop)$" }, center')
        if missing and text.count(anchor + "\n") == 1:
            text = text.replace(anchor + "\n", anchor + "\n" +
                                "\n".join(missing) + "\n", 1)

    smtty = line("local smtty_O = ")
    historical = smtty.replace(" --hold --no-profile -- smtty -O", " --hold -- smtty -O")
    if historical != smtty and text.count(historical) == 1:
        text = text.replace(historical, smtty, 1)

    if text != original:
        output.write_text(text, encoding="utf-8")
        print("Restored recognized OpenCode/smtty utility settings; custom settings retained.")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("usage: migrate-opencode-hyprland.py LIVE STAGED OUTPUT", file=sys.stderr)
        raise SystemExit(2)
    try:
        migrate(*(Path(arg) for arg in sys.argv[1:]))
    except (OSError, UnicodeError, ValueError) as error:
        print(f"OpenCode migration: {error}", file=sys.stderr)
        raise SystemExit(1)
