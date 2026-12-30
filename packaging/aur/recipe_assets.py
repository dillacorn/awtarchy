"""Single package payload allowlist and recipe renderer for preview and release."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = (
    "LICENSE",
    "local/bin/awtarchy",
    "docs/AUR_PACKAGING.md",
    "local/share/awtarchy/awtarchy-vaur.py",
    "packaging/aur/standalone.py",
    "packaging/aur/menu.sh",
    "packaging/aur/export-menu.py",
    "packaging/aur/awtarchy-aur.desktop",
)


def source_files():
    contents = {}
    for relative in FILES:
        source = ROOT / relative
        if not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(ROOT):
            raise ValueError(f"missing or symlinked package source: {relative}")
        contents[relative] = source.read_bytes()
    return contents


def render(version, checksum, source):
    template = (ROOT / "packaging/aur/PKGBUILD.in").read_text(encoding="utf-8")
    return (template.replace("@VERSION@", version).replace("@SHA256@", checksum)
            .replace("@SOURCE@", source))
