#!/usr/bin/env python3
"""Validate Awtarchy stable release notes before publication."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


TITLE_FREE_FROM = (4, 8, 6)

REQUIRED_HEADINGS = (
    "## Install and update",
)

FORBIDDEN_HEADINGS = (
    "## Post-release updates",
)

INSTALL_GUIDE_URL = "https://github.com/dillacorn/awtarchy/blob/main/INSTALL.md"
UPDATING_GUIDE_URL = "https://github.com/dillacorn/awtarchy/blob/main/UPDATING.md"


def fail(message: str) -> None:
    print(f"release-notes validation failed: {message}", file=sys.stderr)
    raise SystemExit(1)


def section(body: str, heading: str) -> str:
    marker = f"{heading}\n"
    if body.count(marker) != 1:
        fail(f"expected exactly one {heading!r} heading")
    start = body.index(marker) + len(marker)
    next_heading = re.search(r"(?m)^## ", body[start:])
    end = start + next_heading.start() if next_heading else len(body)
    return body[start:end].strip()


def require_text(haystack: str, needle: str, context: str) -> None:
    if needle not in haystack:
        fail(f"{context} is missing required text: {needle}")


def validate(
    version: str,
    notes_path: Path,
    previous_path: Path | None,
    release_title: str | None,
) -> None:
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        fail(f"invalid stable version {version!r}; expected vX.Y.Z")

    body = notes_path.read_text(encoding="utf-8")
    title_prefix = f"Awtarchy {version}"
    first_line = body.partition("\n")[0]

    if release_title is not None and (
        release_title != title_prefix
        and not release_title.startswith((title_prefix + " ", title_prefix + ": "))
    ):
        fail(
            f"release title must be {title_prefix!r} or begin with "
            f"{(title_prefix + ' ')!r} or {(title_prefix + ': ')!r}"
        )

    # Published releases before v4.8.6 may retain their original H1. New
    # releases use the platform's title metadata, not a second body heading.
    version_parts = tuple(int(part) for part in version[1:].split("."))
    legacy_heading = version_parts < TITLE_FREE_FROM and first_line.startswith("# ")
    if legacy_heading:
        if release_title is not None:
            expected_heading = f"# {release_title}"
            if first_line != expected_heading:
                fail(f"historical release must start with {expected_heading!r}")
        else:
            expected_heading = f"# {title_prefix}"
            if first_line != expected_heading and not first_line.startswith(
                (expected_heading + " ", expected_heading + ": ")
            ):
                fail(f"historical release must start with {expected_heading!r} or a themed suffix")
        overview_start = len(first_line) + 1
    else:
        if release_title is None:
            fail("title-free release notes require the actual release title via --title")
        if body.lstrip().startswith("#"):
            fail("release body must begin with an overview, not a title or heading")
        for line in body.splitlines():
            heading = re.match(r"^ {0,3}(#{1,6})(?:[ \t]+|$)", line)
            plain = re.sub(r"^ {0,3}#{1,6}[ \t]+", "", line).strip().strip("*_").strip()
            if (heading and len(heading.group(1)) == 1
                    or plain in (title_prefix, release_title)
                    or (heading and plain.startswith((title_prefix + " ", title_prefix + ": ")))):
                fail("release title belongs only in metadata; omit it and H1 headings from the body")
        overview_start = 0

    install_update_pos = body.find("## Install and update")
    if install_update_pos < 0 or not body[overview_start:install_update_pos].strip():
        fail("release overview is missing before Install and update")

    positions: list[int] = []
    for heading in REQUIRED_HEADINGS:
        marker = f"{heading}\n"
        if body.count(marker) != 1:
            fail(f"expected exactly one {heading!r} heading")
        positions.append(body.index(marker))
    if positions != sorted(positions):
        fail("required stable release sections are out of order")

    install_update = section(body, "## Install and update")
    require_text(install_update, INSTALL_GUIDE_URL, "Install and update")
    require_text(install_update, UPDATING_GUIDE_URL, "Install and update")

    # Validation evidence belongs in review/CI records, not user-facing notes.
    # Accept historical nonempty Validation sections without requiring them.
    if re.search(r"(?m)^## Validation$", body):
        if not section(body, "## Validation"):
            fail("Validation section is empty")

    for heading in FORBIDDEN_HEADINGS:
        if heading in body:
            fail(f"retired stable release section is not allowed: {heading}")

    if previous_path is not None:
        previous = previous_path.read_text(encoding="utf-8")
        for heading in REQUIRED_HEADINGS:
            if heading in previous and heading not in body:
                fail(f"protected section from previous stable release disappeared: {heading}")

    print(f"PASS: stable release notes satisfy the {version} release contract")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--title")
    parser.add_argument("--notes", required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    validate(args.version, args.notes, args.previous, args.title)


if __name__ == "__main__":
    main()
