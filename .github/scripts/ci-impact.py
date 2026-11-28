#!/usr/bin/env python3
"""Conservative draft-only selection for the expensive integration step.

Only reuse a recent, fully executed successful integration step on the same
PR and exact base. Unknown, mixed, structural or shared changes run full CI.
A focused result is never eligible as a full baseline. Final review, main
pushes and manual dispatch always run the complete integration suite.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

WORKFLOW = ".github/workflows/validate-awtarchy.yml"
FULL_STEP = "Command and updater integration tests"
HISTORY = "local/share/awtarchy/quickshell-managed-history.sha256"
MAX_BASELINE_AGE = timedelta(hours=24)
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")

# These are deliberately leaf scopes, not a blanket glob for Quick Settings,
# compositor configuration, runtime helpers, installers or lock security.
# Extend only after reviewing the affected tests and cross-component inputs.
FOCUSED_TESTS = {
    "sound": (
        ("bash", "-n", "config/awtarchy/scripts/screenshot_sound.sh"),
        ("bash", "-n", "config/awtarchy/scripts/login_sound.sh"),
        ("bash", "-n", "config/hypr/scripts/quickshell_ready_sound.sh"),
        ("python3", "tests/test-sway-screenshot-sound.py"),
        ("python3", "tests/test-sway-login-sound.py"),
        ("bash", "tests/test-quickshell-lockscreen-quicksettings-header.sh"),
        ("bash", "tests/test-quickshell-production-readiness.sh"),
        ("bash", "tests/test-quickshell-backend-readiness.sh"),
    ),
    "yazi": (
        ("python3", "tests/test-yazi-custom-extension.py"),
        ("bash", "tests/test-yazi-clipboard.sh"),
        ("bash", "tests/test-yazi-installation.sh"),
        ("lua5.4", "tests/test-yazi-tab-workspaces.lua"),
        ("lua5.4", "tests/test-yazi-quickmark.lua"),
    ),
    "foot": (
        ("bash", "tests/test-foot-terminal-migration.sh"),
        ("python3", "tests/test-shared-terminal.py"),
        ("python3", "tests/test-theme-login-restore.py"),
        ("bash", "tests/test-foot-ssh-term.sh"),
        ("python3", "tests/test-foot-live-theme.py"),
        ("bash", "tests/test-quickshell-theme-catalog.sh"),
        ("bash", "tests/test-quickshell-theme-picker.sh"),
    ),
    "cursor": (
        ("bash", "tests/test-bibata-cursor-migration.sh"),
        ("bash", "tests/test-bibata-cursor-options.sh"),
        ("python3", "tests/test-umbriel-cursor-theme.py"),
        ("python3", "tests/test-sway-cursor-theme.py"),
    ),
}

EXACT_SOURCES = {
    "sound": {
        "config/quickshell/awtarchy/ScreenshotSoundSettings.qml",
        "config/awtarchy/scripts/screenshot_sound.sh",
        "config/awtarchy/scripts/login_sound.sh",
        "config/hypr/scripts/quickshell_ready_sound.sh",
    },
    "foot": {"config/foot/foot.ini"},
    "cursor": {
        "config/quickshell/awtarchy/CursorThemeSettings.qml",
        "config/hypr/scripts/quickshell_cursor_theme.sh",
    },
    "yazi": set(),
}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], timeout=20,
                                   stderr=subprocess.DEVNULL)


def ancestor(old: str, new: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", old, new],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=20).returncode == 0


def path_scope(path: str) -> str | None:
    for scope, commands in FOCUSED_TESTS.items():
        if path in EXACT_SOURCES[scope] or any(path in command[1:] for command in commands):
            return scope
    if path.startswith("config/yazi/") and path.endswith((".lua", ".toml")):
        return "yazi"
    if re.fullmatch(r"config/foot/themes/[^/]+\.ini", path):
        return "foot"
    return None


def modified_regular_files(old: str, new: str) -> set[str] | None:
    # No additions, deletions, type/mode changes, renames, or submodules are
    # eligible. NUL-delimited raw Git output avoids filename parsing guesses.
    fields = git("diff", "--raw", "-z", "--no-renames", "--no-abbrev",
                 old, new, "--").split(b"\0")
    if fields[-1] != b"" or len(fields) % 2 != 1:
        return None
    paths = set()
    for i in range(0, len(fields) - 1, 2):
        match = re.fullmatch(rb":(100644|100755) (100644|100755) [0-9a-f]{40} [0-9a-f]{40} M",
                             fields[i])
        if not match or match[1] != match[2]:
            return None
        paths.add(fields[i + 1].decode("utf-8"))
    return paths


def source_history_digests(old: str, new: str, path: str) -> tuple[set[str], str]:
    # Consecutive focused revisions may append the stock hash at each edit.
    # Verify those hashes against actual reachable source revisions, not
    # merely the format of the history entry. Bound work and fail closed.
    revisions = git("rev-list", "--ancestry-path", "--max-count=65",
                    f"{old}..{new}", "--", path).decode("ascii").splitlines()
    if len(revisions) > 64 or any(not SHA.fullmatch(revision) for revision in revisions):
        raise ValueError("too many or invalid source-history revisions")
    current = hashlib.sha256(git("show", f"{new}:{path}")).hexdigest()
    valid = {current}
    for revision in set([old, *revisions]):
        valid.add(hashlib.sha256(git("show", f"{revision}:{path}")).hexdigest())
    return valid, current


def history_is_append_only(old: str, new: str, changed: set[str]) -> bool:
    before = git("show", f"{old}:{HISTORY}")
    after = git("show", f"{new}:{HISTORY}")
    if not before.endswith(b"\n") or not after.startswith(before):
        return False
    entries: dict[str, set[str]] = {}
    verified: dict[str, tuple[set[str], str]] = {}
    for line in after[len(before):].decode("utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        digest, sep, installed = line.partition("\t")
        if not sep or not DIGEST.fullmatch(digest) or not installed.startswith(".config/"):
            return False
        path = installed[1:]
        if path not in changed:
            return False
        if path not in verified:
            verified[path] = source_history_digests(old, new, path)
        if digest not in verified[path][0]:
            return False
        entries.setdefault(path, set()).add(digest)
    return bool(entries) and all(verified[path][1] in digests for path, digests in entries.items())


def classify(old: str, new: str) -> str | None:
    paths = modified_regular_files(old, new)
    if not paths:
        return None
    history = HISTORY in paths
    paths.discard(HISTORY)
    scopes = {path_scope(path) for path in paths}
    if len(scopes) != 1 or None in scopes:
        return None
    if history and not history_is_append_only(old, new, paths):
        return None
    return scopes.pop()


def api(repo: str, token: str, suffix: str) -> dict:
    request = Request(
        f"https://api.github.com/repos/{repo}/{suffix}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "awtarchy-ci-impact"},
    )
    with urlopen(request, timeout=10) as response:
        data = response.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("oversized GitHub response")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError("unexpected GitHub response")
    return result


def trusted_draft(event: dict, repo: str) -> tuple[str, str, str, int] | None:
    pr = event.get("pull_request", {})
    head, base = pr.get("head", {}), pr.get("base", {})
    if (event.get("action") != "synchronize" or pr.get("draft") is not True
            or pr.get("state") != "open" or base.get("ref") != "main"
            or head.get("repo", {}).get("full_name") != repo
            or base.get("repo", {}).get("full_name") != repo):
        return None
    h, b, branch, number = head.get("sha"), base.get("sha"), head.get("ref"), pr.get("number")
    if (not isinstance(h, str) or not SHA.fullmatch(h)
            or not isinstance(b, str) or not SHA.fullmatch(b)
            or not isinstance(branch, str) or not branch
            or type(number) is not int or number <= 0):
        return None
    return h, b, branch, number


def prior_full(run: dict, repo: str, head: str, base: str, branch: str,
               number: int, now: datetime) -> str | None:
    sha = run.get("head_sha")
    if (run.get("path") != WORKFLOW or run.get("event") != "pull_request"
            or run.get("status") != "completed" or run.get("conclusion") != "success"
            or run.get("head_branch") != branch
            or run.get("head_repository", {}).get("full_name") != repo
            or not isinstance(sha, str) or not SHA.fullmatch(sha) or sha == head
            or type(run.get("id")) is not int or run["id"] <= 0
            or type(run.get("run_attempt")) is not int or run["run_attempt"] <= 0):
        return None
    updated = datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
    age = now - updated
    if not timedelta(0) <= age <= MAX_BASELINE_AGE:
        return None
    for pr in run.get("pull_requests", []):
        if (pr.get("number") == number and pr.get("head", {}).get("sha") == sha
                and pr.get("base", {}).get("sha") == base
                and pr.get("head", {}).get("repo", {}).get("name") == repo.split("/", 1)[1]
                and pr.get("base", {}).get("repo", {}).get("name") == repo.split("/", 1)[1]):
            return sha
    return None


def full_step_passed(doc: dict, sha: str, run_id: int, attempt: int) -> bool:
    jobs = doc.get("jobs", [])
    if doc.get("total_count") != len(jobs):
        return False
    matches = [job for job in jobs if job.get("name") == "validate"]
    if len(matches) != 1:
        return False
    job = matches[0]
    if (job.get("head_sha") != sha or job.get("run_id") != run_id
            or job.get("run_attempt") != attempt or job.get("status") != "completed"
            or job.get("conclusion") != "success"):
        return False
    steps = [step for step in job.get("steps", []) if step.get("name") == FULL_STEP]
    return (len(steps) == 1 and steps[0].get("status") == "completed"
            and steps[0].get("conclusion") == "success")


def plan(event: dict, repo: str, token: str, event_name: str,
         *, request=api, now: datetime | None = None) -> tuple[str, str, str]:
    if event_name != "pull_request" or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not token:
        return "full", "", "non-PR or unavailable authenticated evidence"
    identity = trusted_draft(event, repo)
    if identity is None:
        return "full", "", "initial, ready-for-review, fork or non-draft PR"
    head, base, branch, number = identity
    # Do not reuse a prior result if the checked-out synthetic merge includes
    # anything not in the head revision or the branch is behind its base.
    if not ancestor(base, head) or git("rev-parse", "HEAD^{tree}") != git("rev-parse", head + "^{tree}"):
        return "full", "", "base is not contained in the checked-out head"
    query = urlencode({"branch": branch, "event": "pull_request",
                       "status": "success", "per_page": 20})
    runs = request(repo, token, "actions/workflows/validate-awtarchy.yml/runs?" + query)
    now = now or datetime.now(timezone.utc)
    for run in runs.get("workflow_runs", [])[:20]:
        sha = prior_full(run, repo, head, base, branch, number, now)
        if not sha or not ancestor(base, sha) or not ancestor(sha, head):
            continue
        # Classify the cumulative change since the actual full run, not just
        # the last commit; a previous focused pass never resets this baseline.
        scope = classify(sha, head)
        if not scope:
            continue
        attempt, run_id = run["run_attempt"], run["id"]
        jobs = request(repo, token, f"actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")
        if full_step_passed(jobs, sha, run_id, attempt):
            return "focused", scope, f"full integration passed at {sha} (run {run_id}, attempt {attempt})"
    return "full", "", "no recent full same-base pass for a recognized leaf change"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("plan", "run"))
    parser.add_argument("scope", nargs="?", choices=tuple(FOCUSED_TESTS))
    args = parser.parse_args()
    if args.command == "run":
        if not args.scope:
            parser.error("focused test scope required")
        for command in FOCUSED_TESTS[args.scope]:
            print("+ " + " ".join(command), flush=True)
            subprocess.run(command, check=True)
        return 0
    mode, scope, reason = "full", "", "no CI event"
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        mode, scope, reason = plan(event, os.environ.get("GITHUB_REPOSITORY", ""),
                                   os.environ.get("GH_TOKEN", ""),
                                   os.environ.get("GITHUB_EVENT_NAME", ""))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as error:
        # Lack of evidence must never result in skipping. Do not print tokens,
        # request details, or untrusted response bodies in runner logs.
        mode, scope, reason = "full", "", f"evidence unavailable ({type(error).__name__})"
    message = f"CI integration mode: {mode}" + (f" ({scope})" if scope else "") + f" — {reason}"
    print(message)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"mode={mode}\nscope={scope}\n")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as out:
            out.write("## Integration validation\n\n" + message + "\n\n")
            if mode == "focused":
                out.write("Only the listed focused tests run now. This is not a full pass for this SHA. "
                          "Full validation is required at review and on main.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
