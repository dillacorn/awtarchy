#!/usr/bin/env python3
"""Prepare an unpublished, checksum-bound local source archive and PKGBUILD."""
import argparse
import gzip
import hashlib
import io
from pathlib import Path
import re
import tarfile

from recipe_assets import FILES, ROOT, render, source_files

VERSION = re.compile(r"0\.0\.0\.dev[1-9][0-9]{0,5}\Z")


def prepare(output, version):
    if not VERSION.fullmatch(version):
        raise ValueError("preview versions must use 0.0.0.devN; do not use a real release version")
    contents = source_files()
    output.mkdir(parents=True, exist_ok=False)
    name = f"awtarchy-{version}"
    archive = output / f"{name}.tar.gz"
    # Only explicitly listed distributable assets; no private git metadata,
    # checkout credentials, user data, overlay installer or install hooks.
    with archive.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for relative, content in sorted(contents.items()):
                entry = tarfile.TarInfo(f"{name}/{relative}")
                entry.size = len(content)
                entry.mode = 0o644
                tar.addfile(entry, io.BytesIO(content))
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / "PKGBUILD").write_text(
        render(version, checksum, "$pkgname-$pkgver.tar.gz"), encoding="utf-8")
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new, nonexistent output directory")
    parser.add_argument("--version", default="0.0.0.dev1")
    args = parser.parse_args()
    try:
        archive = prepare(args.output, args.version)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Prepared private preview: {archive.parent}")


if __name__ == "__main__":
    main()
