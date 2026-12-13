#!/usr/bin/env python3
"""Trusted stock baselines and conservative three-way Umbriel TOML merging."""
from __future__ import annotations

import difflib
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def regular(path: Path) -> bool:
    if path.is_symlink() or (path.exists() and
            (not path.is_file() or path.stat().st_size > 2 * 1024 * 1024)):
        raise ValueError("Unsafe Umbriel stock snapshot: " + str(path))
    return path.is_file()


def stock_path(state: Path, data: bytes) -> Path:
    return state / ("umbriel-config-stock-" + digest(data) + ".toml")


# Without an ancestor hash, only exact textual matches apart from these
# narrowly scoped edits are sufficient evidence. Never infer a base from
# overall similarity or adopt a modified file as stock.
PERSONAL_TABLES = frozenset({
    "layout", "input.keyboard", "input.mouse", "input.focus", "appearance",
    "appearance.title_bar", "appearance.shadow",
})
TABLE = re.compile(r"^\[([A-Za-z0-9_.-]+)\]\s*$")
ASSIGN = re.compile(r"^([A-Za-z0-9_-]+)\s*=\s*(.+)$")


def table_at(lines, index):
    for line in reversed(lines[:index]):
        if line.lstrip().startswith("["):
            match = TABLE.fullmatch(line.rstrip())
            return match.group(1) if match else None
    return None


def personal_edits(base: bytes, local: bytes):
    """Return only byte-accounted scalar edits or whole output additions."""
    old = base.decode("utf-8").splitlines(keepends=True)
    new = local.decode("utf-8").splitlines(keepends=True)
    changes = []
    for tag, i, j, k, l in difflib.SequenceMatcher(
            None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace" and j-i == l-k == 1:
            table = table_at(old, i)
            a = ASSIGN.fullmatch(old[i].rstrip("\n"))
            b = ASSIGN.fullmatch(new[k].rstrip("\n"))
            if table in PERSONAL_TABLES and a and b and a[1] == b[1]:
                changes.append(("scalar", table, a[1], old[i], new[k]))
                continue
        if tag == "insert":
            block = "".join(new[k:l])
            # An output block is an independent TOML table; preserve its
            # original text and reject any unrelated inserted sections.
            try:
                parsed = tomllib.loads(block)
            except tomllib.TOMLDecodeError:
                parsed = {}
            if set(parsed) == {"output"} and isinstance(parsed["output"], dict) \
                    and parsed["output"] and all(
                        isinstance(v, dict) and v for v in parsed["output"].values()):
                changes.append(("output", parsed["output"], block))
                continue
            table = table_at(old, i)
            if table in PERSONAL_TABLES and l-k == 1:
                b = ASSIGN.fullmatch(new[k].rstrip("\n"))
                if b:
                    changes.append(("scalar", table, b[1], None, new[k]))
                    continue
        return None
    return changes


def replay_personal(base: bytes, local: bytes, target: bytes) -> bytes | None:
    changes = personal_edits(base, local)
    if changes is None:
        return None
    lines = target.decode("utf-8").splitlines(keepends=True)
    for edit in changes:
        if edit[0] == "output":
            _, outputs, block = edit
            existing = tomllib.loads("".join(lines)).get("output", {})
            if set(outputs) & set(existing):
                return None  # overlapping output policy: manual review
            lines.append("\n" + block.rstrip("\n") + "\n")
            continue
        _, table, key, old, new = edit
        headers = [i for i, line in enumerate(lines)
                   if TABLE.fullmatch(line.rstrip()) and
                   TABLE.fullmatch(line.rstrip())[1] == table]
        if len(headers) != 1:
            return None
        start = headers[0] + 1
        end = next((i for i in range(start, len(lines))
                    if lines[i].lstrip().startswith("[")), len(lines))
        matches = [i for i in range(start, end)
                   if (m := ASSIGN.fullmatch(lines[i].rstrip("\n"))) and m[1] == key]
        if len(matches) > 1:
            return None
        if matches:
            i = matches[0]
            if lines[i] == new:
                continue
            if old is None or lines[i] != old:
                return None  # upstream changed the same setting
            lines[i] = new
        elif old is None:
            lines.insert(start, new)
        else:
            return None
    result = "".join(lines).encode("utf-8")
    tomllib.loads(result.decode("utf-8"))
    return result


def migrate_modifier_block(base: bytes, local: bytes, target: bytes):
    """Migrate only the known old modifier block; keep direct personal edits."""
    old = (b"# Umbriel has a single native modifier for mouse-move and mouse-resize.\n"
           b"# Use Super for both drags in every submap; keep default Alt keyboard aliases explicit.\n")
    stock = old + b'mod_key = "Super"\n'
    new = (b"# Umbriel has one native mouse modifier. Edit either value directly.\n"
           b"# Keep these labels for mode switching, or use a single unmarked mod_key.\n"
           b'mod_key = "Alt" # Awtarchy default mode\n'
           b'# mod_key = "Super" # Awtarchy alternate modes\n')
    if base.count(stock) != 1 or target.count(new) != 1:
        return base, local
    matches = list(re.finditer(re.escape(old) + rb"(mod_key[ \t]*=[^\r\n]+)\n", local))
    if len(matches) != 1:
        return base, local
    match = matches[0]
    value = tomllib.loads(match[1].decode("utf-8")).get("mod_key")
    if not isinstance(value, str) or value != tomllib.loads(local.decode("utf-8")).get("general", {}).get("mod_key"):
        return base, local
    replacement = new
    if match[1] != b'mod_key = "Super"':
        replacement = new.replace(b'mod_key = "Alt" # Awtarchy default mode',
                                  match[1] + b" # Awtarchy default mode", 1)
    return base.replace(stock, new, 1), local[:match.start()] + replacement + local[match.end():]


def merge_config(repo: Path, state: Path, recorded: str | None,
                 local: bytes, target: bytes) -> tuple[bytes, str]:
    """Return merged text; never silently keep stale config on conflict."""
    if max(len(local), len(target)) > 2 * 1024 * 1024:
        raise ValueError("Umbriel main configuration exceeds merge limit")
    tomllib.loads(local.decode("utf-8"))
    tomllib.loads(target.decode("utf-8"))
    if local == target or recorded == digest(local):
        return target, "stock"
    candidates = {digest(target): target}
    history = repo / "compositors/umbriel/config-history"
    if history.is_symlink():
        raise ValueError("Unsafe Umbriel stock history")
    for path in sorted(history.glob("*.toml")):
        if regular(path):
            data = path.read_bytes()
            # History filenames are the exact SHA-256 of immutable stock bytes.
            if path.stem != digest(data):
                raise ValueError("Invalid Umbriel historical stock digest")
            candidates[digest(data)] = data
    if digest(local) in candidates:
        return target, "historical stock"
    if recorded:
        if not re.fullmatch(r"[0-9a-f]{64}", recorded):
            raise ValueError("Invalid Umbriel recorded stock hash")
        saved = state / ("umbriel-config-stock-" + recorded + ".toml")
        if regular(saved):
            data = saved.read_bytes()
            if digest(data) != recorded:
                raise ValueError("Umbriel stock snapshot does not match its recorded hash")
            candidates[recorded] = data
        base = candidates.get(recorded)
        if base is None:
            raise ValueError("Umbriel config requires manual merge: recorded stock unavailable")
    else:
        matches = [data for data in candidates.values()
                   if personal_edits(data, local) is not None]
        if len(matches) != 1:
            raise ValueError("Umbriel config requires manual merge: no unique trusted historical baseline")
        base = matches[0]
        merged = replay_personal(base, local, target)
        if merged is None:
            raise ValueError("Umbriel config requires manual merge: historical personal settings overlap upstream")
        return merged, "recovered historical baseline"
    if base == target:
        return local, "personal settings retained"
    base, local = migrate_modifier_block(base, local, target)
    # The newly introduced stock default must not override a user's explicit
    # native tiled-edge policy, including an existing [input] table elsewhere.
    # Only suppress this exact new stock block when the verified ancestor
    # lacked the setting; subsequent three-way updates use the normal merge.
    edge_default = (b"[input]\n"
                    b"# Resize tiled windows at movable edges without holding a modifier.\n"
                    b"tiled_edge_resize = true\n\n")
    base_input = tomllib.loads(base.decode("utf-8")).get("input", {})
    local_input = tomllib.loads(local.decode("utf-8")).get("input", {})
    if ("tiled_edge_resize" not in base_input and
            isinstance(local_input.get("tiled_edge_resize"), bool) and
            target.count(edge_default) == 1):
        target = target.replace(edge_default, b"", 1)
    with tempfile.TemporaryDirectory(prefix="umbriel-config-merge-") as tmp:
        files = [Path(tmp) / name for name in ("local", "base", "target")]
        for path, data in zip(files, (local, base, target)):
            path.write_bytes(data)
        result = subprocess.run(["git", "merge-file", "-p", "--", *map(str, files)],
                                capture_output=True, timeout=15)
    if result.returncode == 0:
        try:
            tomllib.loads(result.stdout.decode("utf-8"))
            return result.stdout, "three-way merge"
        except (UnicodeError, tomllib.TOMLDecodeError):
            pass
    # A large upstream rewrite can overlap a simple local preference in
    # the text diff. Replay only provably independent settings.
    merged = replay_personal(base, local, target)
    if merged is None:
        raise ValueError("Umbriel config requires manual merge: overlapping or invalid changes")
    return merged, "independent personal settings merged"
