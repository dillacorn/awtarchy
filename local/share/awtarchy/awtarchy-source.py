#!/usr/bin/env python3
"""Opt-in Awtarchy source transport and per-user provider selection."""
# AWTARCHY_PERSISTENT_SOURCE_V1
# AWTARCHY_VERIFIED_PUBLIC_SOURCE_V1
import argparse
import base64
import contextlib
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import ssl
import stat
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

REPOSITORY = "dillacorn/awtarchy"
SHA = re.compile(r"[0-9a-f]{40}")
STABLE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
MAX_JSON = 16 * 1024 * 1024
GIT = "/usr/bin/git"


class SourceError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SourceError("Unexpected redirect from configured Forgejo origin")


def source_path():
    # A fixed per-user path is intentional: sudo privilege dropping and all
    # three compositor sessions must agree on the same source.
    return Path.home() / ".local/state/awtarchy/private-update-source.json"


def selection_path():
    return source_path().with_name("selected-update-source.json")


def selected_provider(path):
    if not (path.exists() or path.is_symlink()):
        return "github"
    value = secure_read(path)
    if not isinstance(value, dict) or set(value) != {"provider"} or value["provider"] not in ("github", "gitea"):
        raise SourceError("Invalid saved update-source selection")
    return value["provider"]


def validate_origin(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"https://[a-zA-Z0-9][a-zA-Z0-9.-]*(?::[0-9]{1,5})?", value
    ):
        raise SourceError("Forgejo origin must be HTTPS with a hostname and optional port")
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host == "github.com" or host.endswith(".github.com"):
        raise SourceError("Forgejo credentials cannot target GitHub")
    try:
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError()
    except ValueError:
        raise SourceError("Invalid Forgejo port") from None
    return value


def validate_sha(value):
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise SourceError("Expected an exact SHA-1 commit")
    return value


def validate_tag(value):
    if not isinstance(value, str) or not STABLE_TAG.fullmatch(value):
        raise SourceError("Expected a stable vMAJOR.MINOR.PATCH tag")
    return value


def secure_read(path):
    # Refuse symlinks, hardlinks, shared permissions and non-owned files.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o077
                or info.st_size > 8192):
            raise SourceError("Unsafe private update-source file (requires owned 0600 regular file)")
        return json.load(stream)


def validate_release(payload, tag=None):
    if not isinstance(payload, dict):
        raise SourceError("Malformed release response")
    actual = validate_tag(payload.get("tag_name"))
    if (tag is not None and actual != tag or payload.get("draft") is not False
            or payload.get("prerelease") is not False
            or not isinstance(payload.get("published_at"), str)
            or not payload["published_at"] or payload["published_at"].startswith("0001-")):
        raise SourceError("Expected an exact published stable release")
    return actual


class GiteaSource:
    def __init__(self, settings):
        if not isinstance(settings, dict) or set(settings) != {"origin", "username", "token"}:
            raise SourceError("Invalid private update-source settings")
        self.origin = validate_origin(settings["origin"])
        self.username = settings["username"]
        self.token = settings["token"]
        if not isinstance(self.username, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", self.username):
            raise SourceError("Invalid Forgejo username")
        if not isinstance(self.token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,512}", self.token):
            raise SourceError("Invalid Forgejo access token")
        self.remote = f"{self.origin}/{REPOSITORY}.git"
        self.api_root = f"{self.origin}/api/v1/repos/{REPOSITORY}"

    def api(self, path):
        # Only repository-relative endpoints are accepted; never follow links
        # from JSON or permit arbitrary credential-bearing requests.
        if not re.fullmatch(
            r"/(?:releases(?:/latest|/tags/v[0-9]+\.[0-9]+\.[0-9]+|\?limit=100)?"
            r"|commits/[0-9a-f]{40}|contents/(?:local/bin/awtarchy|"
            r"local/share/awtarchy/(?:awtarchy-runtime\.sh|awtarchy-source\.py|"
            r"quickshell-managed-history\.sha256))\?ref=[0-9a-f]{40})?", path
        ):
            raise SourceError("Unsupported Forgejo API endpoint")
        url = self.api_root + ("" if path == "/" else path)
        request = Request(url, headers={"Authorization": "token " + self.token,
                                       "Accept": "application/json",
                                       "User-Agent": "awtarchy-source"})
        opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
        try:
            with opener.open(request, timeout=20) as response:
                body = response.read(MAX_JSON + 1)
                if len(body) > MAX_JSON:
                    raise SourceError("Forgejo metadata response exceeded limit")
                return json.loads(body)
        except HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError("Selected Forgejo resource is unavailable") from None
            raise SourceError(f"Forgejo request failed (HTTP {exc.code})") from None

    def git(self, cwd, *args, authenticated=False, output=None, timeout=300):
        # A clean Git configuration prevents URL rewrites, credential helper
        # execution, tracing, alternate object stores or TLS overrides.
        env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        for key in ("SSLKEYLOGFILE", "CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR"):
            env.pop(key, None)
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                   GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/bin/false",
                   GIT_ALLOW_PROTOCOL="https", LC_ALL="C")
        settings = {"http.followRedirects": "false", "http.sslVerify": "true",
                    "credential.helper": "", "http.lowSpeedLimit": "1024",
                    "http.lowSpeedTime": "30", "fetch.fsckObjects": "true",
                    "transfer.fsckObjects": "true", "core.hooksPath": "/dev/null"}
        if authenticated:
            # Secret is scoped to this subprocess environment, not argv,
            # Git remotes, config files or diagnostic output.
            auth = base64.b64encode(f"{self.username}:{self.token}".encode()).decode()
            settings["http.extraHeader"] = "Authorization: Basic " + auth
        env["GIT_CONFIG_COUNT"] = str(len(settings))
        for i, (key, value) in enumerate(settings.items()):
            env[f"GIT_CONFIG_KEY_{i}"] = key
            env[f"GIT_CONFIG_VALUE_{i}"] = value
        result = subprocess.run([GIT, "-C", str(cwd), *args], env=env,
                                stdout=output if output is not None else subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=timeout, check=False)
        if result.returncode:
            raise SourceError("Git source operation failed")
        return result.stdout.decode("utf-8") if output is None else None

    def refs(self, *patterns, heads=False):
        with tempfile.TemporaryDirectory(prefix="awtarchy-refs-") as temp:
            args = ["ls-remote", "--exit-code"]
            if heads:
                args.append("--heads")
            lines = self.git(temp, *args, self.remote, *patterns, authenticated=True).splitlines()
        refs = {}
        for line in lines:
            sha, ref = line.split("\t", 1)
            validate_sha(sha)
            if ref in refs:
                raise SourceError("Duplicate Git reference")
            refs[ref] = sha
        return refs

    def branch_head(self, branch):
        # Git ref patterns can match suffixes. Require the exact full ref.
        if not branch or any(c in branch for c in "\r\n\t"):
            raise SourceError("Invalid branch")
        name = "refs/heads/" + branch
        refs = self.refs(name, heads=True)
        if name not in refs:
            raise SourceError("Exact branch not found")
        return refs[name]

    def branches(self):
        refs = self.refs("refs/heads/*", heads=True)
        return sorted(ref.removeprefix("refs/heads/") for ref in refs
                      if ref.startswith("refs/heads/"))

    def latest(self):
        return validate_release(self.api("/releases/latest"))

    def release_commit(self, tag):
        validate_tag(tag)
        validate_release(self.api("/releases/tags/" + quote(tag, safe="")), tag)
        ref = "refs/tags/" + tag
        refs = self.refs(ref, ref + "^{}")
        if ref not in refs:
            raise SourceError("Published release has no matching Git tag")
        # Fetch and peel the exact tag object to a commit, rejecting tree/blob
        # tags and verifying the advertised peeled SHA for annotated tags.
        expected = refs.get(ref + "^{}", refs[ref])
        with tempfile.TemporaryDirectory(prefix="awtarchy-tag-") as temp:
            self.git(temp, "init", "--bare", "--template=", "-q")
            self.git(temp, "fetch", "--no-tags", "--depth=1", self.remote, ref,
                     authenticated=True)
            actual = self.git(temp, "rev-parse", "FETCH_HEAD^{commit}").strip()
            if actual != expected:
                raise SourceError("Release tag changed during resolution")
            return validate_sha(actual)

    def fetch_commit(self, temp, commit, shallow):
        validate_sha(commit)
        self.git(temp, "init", "--bare", "--template=", "-q")
        args = ["fetch", "--no-tags"]
        if shallow:
            args.append("--depth=1")
        self.git(temp, *args, self.remote, commit, authenticated=True)
        actual = self.git(temp, "rev-parse", "FETCH_HEAD^{commit}").strip()
        if actual != commit:
            raise SourceError("Fetched commit does not match requested revision")

    def ancestor(self, commit, head):
        validate_sha(commit)
        validate_sha(head)
        if commit == head:
            return
        # A shallow history cannot disprove ancestry. Use actual Git history
        # for non-head selections rather than trusting compare API ordering.
        with tempfile.TemporaryDirectory(prefix="awtarchy-history-") as temp:
            self.fetch_commit(temp, head, shallow=False)
            self.git(temp, "merge-base", "--is-ancestor", commit, head)

    def archive(self, commit, destination):
        validate_sha(commit)
        destination = Path(destination)
        with tempfile.TemporaryDirectory(prefix="awtarchy-source-") as temp:
            self.fetch_commit(temp, commit, shallow=True)
            # Use Git's verified object and fixed archive prefix instead of
            # relying on the provider's tarball directory naming convention.
            fd, staging = tempfile.mkstemp(prefix=".awtarchy-archive-", dir=destination.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    self.git(temp, "archive", "--format=tar.gz",
                             f"--prefix=awtarchy-{commit}/", commit, output=stream)
                os.replace(staging, destination)
            finally:
                Path(staging).unlink(missing_ok=True)

    def has_file(self, commit, path):
        validate_sha(commit)
        data = self.api("/contents/" + path + "?ref=" + commit)
        if not isinstance(data, dict) or data.get("type") != "file":
            raise SourceError("Expected regular repository file")
        validate_sha(data.get("sha"))


class GitHubSource(GiteaSource):
    """Public source transport: same Git-object verification, no credentials."""

    def __init__(self):
        self.remote = f"https://github.com/{REPOSITORY}.git"

    def git(self, cwd, *args, authenticated=False, output=None, timeout=300):
        # The inherited exact-commit fetch requests authentication for Forgejo.
        # GitHub is public and must never receive private-provider credentials.
        return super().git(cwd, *args, authenticated=False, output=output, timeout=timeout)


@contextlib.contextmanager
def source_change_lock(path):
    """Serialize provider changes with managed updates and compositor operations."""
    parent = path.parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise SourceError("Unsafe private source settings directory")
    lock = parent / "awtarchy-update.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o022):
            raise SourceError("Unsafe Awtarchy update lock file")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SourceError("Another Awtarchy update or compositor operation is already running") from None
        state_dirs = {parent}
        xdg_state = os.environ.get("XDG_STATE_HOME")
        if xdg_state and Path(xdg_state).is_absolute():
            state_dirs.add(Path(xdg_state) / "awtarchy")
        for state in state_dirs:
            for name in ("git-testing", "hyprland-update-resume-pending",
                         "quickshell-update-stopped", "compositor-transaction"):
                marker = state / name
                if marker.exists() or marker.is_symlink():
                    raise SourceError("Finish the pending update or return to a stable release before switching source")
        yield
    finally:
        os.close(fd)


def save_source(path, settings):
    parent = path.parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise SourceError("Unsafe private source settings directory")
    if path.exists() or path.is_symlink():
        secure_read(path)
    fd, temp = tempfile.mkstemp(prefix=".update-source-", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(settings, stream)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "github", "latest", "branches", "origin", "selected"):
        commands.add_parser(name)
    select = commands.add_parser("select")
    select.add_argument("provider", choices=("github", "forgejo"))
    setup = commands.add_parser("forgejo")
    setup.add_argument("origin")
    setup.add_argument("username")
    for name, params in {
        "branch-head": ("branch",), "release-commit": ("tag",),
        "ancestor": ("commit", "head"), "archive": ("commit", "destination"),
        "github-archive": ("commit", "destination"),
        "has-file": ("commit", "path"), "api": ("path",),
    }.items():
        command = commands.add_parser(name)
        for param in params:
            command.add_argument(param)
    args = parser.parse_args()
    # Keep the v1 on-disk provider value and capability contract readable by
    # existing stable releases. Public commands accept only Forgejo.
    if args.action == "forgejo":
        args.action = "gitea"
    if args.action == "select" and args.provider == "forgejo":
        args.provider = "gitea"
    if os.geteuid() == 0:
        raise SourceError("Private source access must run as the desktop user")
    if args.action == "github-archive":
        GitHubSource().archive(args.commit, args.destination)
        return
    path = source_path()
    configured = path.exists() or path.is_symlink()
    selection = selection_path()
    if args.action == "selected":
        print(selected_provider(selection))
        return
    if args.action == "select":
        with source_change_lock(path):
            if args.provider == "gitea":
                if not configured:
                    raise SourceError("Configure private Forgejo credentials before selecting Forgejo")
                GiteaSource(secure_read(path))
            save_source(selection, {"provider": args.provider})
            print("Selected update source: " + ("forgejo" if args.provider == "gitea" else "github"))
        return
    if args.action == "status":
        print("Forgejo: " + GiteaSource(secure_read(path)).origin if configured else "GitHub (default)")
        return
    if args.action in ("gitea", "github"):
        with source_change_lock(path):
            if args.action == "github":
                # Explicit legacy credential removal also clears the preference.
                if path.exists() or path.is_symlink():
                    secure_read(path)
                if selection.exists() or selection.is_symlink():
                    secure_read(selection)
                    selection.unlink()
                if path.exists():
                    path.unlink()
                print("GitHub (default)")
                return
            origin = validate_origin(args.origin)
            if not sys.stdin.isatty():
                raise SourceError("Configure credentials from an interactive terminal")
            settings = {"origin": origin, "username": args.username,
                        "token": getpass.getpass("Forgejo read-only access token: ")}
            source = GiteaSource(settings)
            identity = source.api("/")
            if identity.get("full_name") != REPOSITORY or identity.get("private") is not True:
                raise SourceError("Unexpected private repository identity")
            source.branch_head("main")
            save_source(path, settings)
            print("Forgejo: " + origin)
            return
    if not configured:
        raise SourceError("Private Forgejo source is not configured")
    source = GiteaSource(secure_read(path))
    if args.action == "origin":
        print(source.origin)
    elif args.action == "latest":
        print(source.latest())
    elif args.action == "branches":
        print("\n".join(source.branches()))
    elif args.action == "branch-head":
        print(source.branch_head(args.branch))
    elif args.action == "release-commit":
        print(source.release_commit(args.tag))
    elif args.action == "ancestor":
        source.ancestor(args.commit, args.head)
    elif args.action == "archive":
        source.archive(args.commit, args.destination)
    elif args.action == "has-file":
        source.has_file(args.commit, args.path)
    elif args.action == "api":
        print(json.dumps(source.api(args.path)))


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError:
        print("Awtarchy source: requested resource unavailable", file=sys.stderr)
        sys.exit(3)
    except (SourceError, OSError, ValueError, TypeError, KeyError,
            subprocess.SubprocessError) as exc:
        # Only our fixed error messages may be printed. Library exceptions
        # can contain URLs, paths, HTTP request data or credential details.
        detail = str(exc) if isinstance(exc, SourceError) else "Private source operation failed"
        print("Awtarchy source: " + detail, file=sys.stderr)
        sys.exit(1)
