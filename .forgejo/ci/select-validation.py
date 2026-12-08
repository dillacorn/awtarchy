#!/usr/bin/env python3
"""Choose a bounded development check profile; unknown changes fail to full CI."""
import argparse
import re
import subprocess

SOURCE_FILES = {
    "local/bin/awtarchy",
    "local/share/awtarchy/awtarchy-source.py",
    "local/share/awtarchy/awtarchy-runtime.sh",
    "local/share/awtarchy/awtarchy-compositor-stable.sh",
    "tests/test-private-update-source.py",
    "tests/test-awtarchy-command.sh",
    "tests/test-awtarchy-git-mode.sh",
    "tests/test-git-runtime-selection.sh",
    "tests/test-awtarchy-command-shim.sh",
    "tests/test-awtarchy-update-notifications.sh",
    "tests/test-install-update-docs.sh",
    "tests/test-security-boundaries.sh",
    "tests/test-quickshell-production-readiness.sh",
    "tests/test-ci-validation-scope.py",
}
DOCS = {"README.md", "AGENTS.md", "INSTALL.md"}


def classify(paths):
    profiles = set()
    for path in paths:
        if path in DOCS:
            continue
        if path in SOURCE_FILES or path.startswith((".forgejo/workflows/", ".forgejo/ci/")):
            profiles.add("source")
        elif path.startswith("compositors/sway/") or re.fullmatch(r"tests/test-sway-[^/]+", path):
            profiles.add("sway")
        elif path.startswith("compositors/umbriel/") or re.fullmatch(r"tests/test-umbriel-[^/]+", path):
            profiles.add("umbriel")
        else:
            return "full"
    if not profiles:
        return "source"
    return profiles.pop() if len(profiles) == 1 else "full"


def select(base, force_full):
    if force_full or not re.fullmatch(r"[0-9a-f]{40}", base) or base == "0" * 40:
        return "full"
    try:
        subprocess.run(["git", "cat-file", "-e", base + "^{commit}"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        diff = subprocess.check_output(["git", "diff", "--name-only", "--no-renames",
                                        "-z", base, "HEAD", "--"], stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return "full"
    return classify([p.decode("utf-8", errors="surrogateescape") for p in diff.split(b"\0") if p])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="")
    parser.add_argument("--full", choices=("true", "false"), default="false")
    args = parser.parse_args()
    print(select(args.base, args.full == "true"))


if __name__ == "__main__":
    main()
