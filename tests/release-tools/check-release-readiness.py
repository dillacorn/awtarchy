#!/usr/bin/env python3
"""Fail closed when Awtarchy has unfinished GitHub issues or pull requests.

All open issues block releases except #229 and #295. Only named, exact-version
deferral sets can be used for a maintainer-authorized release. The v4.4.0
through v4.4.6 exceptions are historical; every remaining key has a matching
docs/RELEASE_DEFERRALS.md release-governance record, enforced by
tests/test-release-readiness.py.
Stale keys were removed rather than kept reusable: v4.4.7/v4.4.8 carried stale
"Proposed" entries after publication, and the v4.4.9 entry claimed an approval
the deferral record never recorded. All three versions are published and inherit nothing.
All open PRs, including drafts, block every release. Use again before each
release write.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ALLOWED_OPEN_ISSUES = frozenset({229, 295})
# Historical version-specific exceptions with matching docs/RELEASE_DEFERRALS.md
# records. These never close an issue or exempt an unrelated issue/PR. Keys for
# published versions are removed instead of kept reusable: a stale or
# unrecorded key would make an inherited exception trivially reachable.
VERSION_DEFERRED_ISSUES = {
    "v4.4.0": frozenset({347, 348, 349, 352, 354, 355,
                        383, 384, 386, 389, 396, 397}),
    "v4.4.1": frozenset({383, 386, 397}),
    "v4.4.2": frozenset({383, 386, 397}),
    "v4.4.3": frozenset({397}),
    "v4.4.4": frozenset({397}),
    "v4.4.5": frozenset({397}),
    "v4.4.6": frozenset({397}),
}
MAX_PAGES = 100
MAX_BYTES = 16 * 1024 * 1024


def _origin(url: str) -> tuple[str, str, int]:
    """The credential-bound origin of a URL: (scheme, lowercase host, port).
    An invalid port never matches a valid origin, so such redirects are
    refused instead of being followed with the token attached."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = -1
    return (parts.scheme.lower(), (parts.hostname or "").lower(),
            port if port is not None else -1)


class OriginBoundRedirectHandler(HTTPRedirectHandler):
    """Follow redirects only within the credential's intended origin.

    The readiness request carries the GitHub token as a Bearer header. A
    cross-origin redirect target must never receive it: such a redirect is
    refused outright (fail closed) instead of being followed with the header
    leaked. Same-origin redirects keep the existing urllib behavior.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _origin(newurl) != _origin(req.full_url):
            raise URLError(
                "cross-origin redirect refused; credentials stay on their "
                "intended origin")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Probes are bound to the literal api.github.com origin and carry the token.
# The default urllib proxy handling would pick up http_proxy/https_proxy
# environment variables and route the credentialed request through the
# configured proxy host, so the readiness opener installs an explicit empty
# ProxyHandler instead and refuses cross-origin redirects.
_SAFE_OPENER = build_opener(ProxyHandler({}), OriginBoundRedirectHandler)


def safe_urlopen(request: Request, timeout: float):
    """Credential-safe opener entry point with the urlopen call contract."""
    return _SAFE_OPENER.open(request, timeout=timeout)


def fetch_open_items(repo: str, token: str, opener=safe_urlopen) -> list[dict]:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Invalid repository identity")
    if not token.strip():
        raise ValueError("GitHub authentication is required")
    all_items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        request = Request(
            f"https://api.github.com/repos/{repo}/issues"
            f"?state=open&per_page=100&page={page}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "awtarchy-release-readiness",
            },
        )
        with opener(request, timeout=20) as response:
            payload = response.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise ValueError("GitHub issue response exceeds the safe limit")
        items = json.loads(payload)
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("GitHub did not return the expected issue list")
        for item in items:
            if (
                not isinstance(item, dict)
                or type(item.get("number")) is not int
                or item["number"] <= 0
                or item.get("state") != "open"
            ):
                raise ValueError("GitHub returned an invalid open issue/PR")
        all_items.extend(items)
        if len(items) < 100:
            return all_items
    raise ValueError("Issue pagination exceeded the safe limit")


def classify(items: list[dict], *, version: str | None = None) -> tuple[list[int], list[int]]:
    allowed = ALLOWED_OPEN_ISSUES | VERSION_DEFERRED_ISSUES.get(version, frozenset())
    issues: set[int] = set()
    pull_requests: set[int] = set()
    for item in items:
        number = item["number"]
        if item.get("pull_request") is not None:
            pull_requests.add(number)
        elif number not in allowed:
            issues.add(number)
    return sorted(issues), sorted(pull_requests)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--version", default=None,
                        help="Exact requested release; only explicitly named versions have deferrals")
    args = parser.parse_args()
    if args.version is not None and not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+",
                                                     args.version):
        print("BLOCKED: invalid release version", file=sys.stderr)
        return 2
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    try:
        items = fetch_open_items(args.repo, token)
        issues, prs = classify(items, version=args.version)
    except (ValueError, TypeError, HTTPError, URLError, OSError) as error:
        # Fail closed, without exposing response bodies or authentication.
        print(f"BLOCKED: unable to verify GitHub release readiness ({type(error).__name__})",
              file=sys.stderr)
        return 2
    if issues or prs:
        if issues:
            print("BLOCKED: unresolved issues: " +
                  ", ".join(f"#{number}" for number in issues), file=sys.stderr)
        if prs:
            print("BLOCKED: open pull requests: " +
                  ", ".join(f"#{number}" for number in prs), file=sys.stderr)
        return 1
    if args.version in VERSION_DEFERRED_ISSUES:
        print(f"PASS: {args.version} exact-version deferrals are tracked; "
              "no other non-exempt open issues or open PRs")
    else:
        print("PASS: no open issues except #229/#295 and no open PRs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
