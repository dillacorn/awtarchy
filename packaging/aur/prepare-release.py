#!/usr/bin/env python3
"""Generate an unpublished AUR recipe from an independently verified GitHub tag archive."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import re
import tarfile

from recipe_assets import render, source_files

VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
PUBLIC_SOURCE = ("$pkgname-$pkgver.tar.gz::"
                 "https://github.com/dillacorn/awtarchy/archive/refs/tags/v$pkgver.tar.gz")


def prepare(output, version, archive, expected_sha):
    if not VERSION.fullmatch(version) or version == "0.0.0":
        raise ValueError("specify a stable numeric release version without v")
    if not SHA256.fullmatch(expected_sha):
        raise ValueError("provide the independently verified lowercase SHA-256 of the public tag archive")
    contents = source_files()
    prefix = f"awtarchy-{version}"
    seen = set()
    matched = set()
    with archive.open("rb") as raw:
        actual_sha = hashlib.file_digest(raw, "sha256").hexdigest()
        if actual_sha != expected_sha:
            raise ValueError("public archive SHA-256 mismatch")
        raw.seek(0)
        with tarfile.open(fileobj=raw, mode="r:gz") as tar:
            for member in tar:
                path = PurePosixPath(member.name)
                if (path.is_absolute() or not path.parts or path.parts[0] != prefix
                        or ".." in path.parts or str(path) != member.name.rstrip("/")
                        or str(path) in seen or not (member.isdir() or member.isfile())):
                    raise ValueError(f"unexpected, duplicate, or unsafe archive member: {member.name}")
                seen.add(str(path))
                relative = str(PurePosixPath(*path.parts[1:]))
                if relative in contents:
                    expected = contents[relative]
                    if not member.isfile() or member.size != len(expected):
                        raise ValueError(f"public archive differs from reviewed source: {relative}")
                    stream = tar.extractfile(member)
                    if stream is None or stream.read() != expected:
                        raise ValueError(f"public archive differs from reviewed source: {relative}")
                    matched.add(relative)
                elif member.isfile() and (relative == "." or any(
                        name.startswith(relative + "/") for name in contents)):
                    raise ValueError(f"package source has a non-directory ancestor: {relative}")
    if matched != contents.keys():
        raise ValueError("public archive is missing required package assets")
    # No writes before all archive and asset checks succeed. Never publish,
    # download, or generate .SRCINFO outside native makepkg.
    recipe = render(version, actual_sha, PUBLIC_SOURCE)
    output.mkdir(parents=True, exist_ok=False)
    (output / "PKGBUILD").write_text(recipe, encoding="utf-8")
    return output / "PKGBUILD"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new, nonexistent output directory")
    parser.add_argument("--version", required=True, help="stable release version without v")
    parser.add_argument("--archive", required=True, type=Path, help="downloaded approved public tag archive")
    parser.add_argument("--sha256", required=True, help="independently verified archive SHA-256")
    args = parser.parse_args()
    try:
        recipe = prepare(args.output, args.version, args.archive, args.sha256)
    except (OSError, ValueError, tarfile.TarError) as error:
        parser.error(str(error))
    print(f"Prepared unpublished release recipe: {recipe}")
    print("On Arch, generate .SRCINFO with makepkg --printsrcinfo; verify and build before submission.")


if __name__ == "__main__":
    main()
