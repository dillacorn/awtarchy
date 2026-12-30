#!/usr/bin/env python3
"""Offline regression tests for opt-in Forgejo transport; no network or real credentials."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("source", ROOT / "local/share/awtarchy/awtarchy-source.py")
SOURCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SOURCE)
SETTINGS = {"origin": "https://gitea.example.test", "username": "test-user",
            "token": "fake-read-only-token"}
SHA = "a" * 40


class SourceTests(unittest.TestCase):
    def test_origin_and_credentials(self):
        for url in ("http://example.test", "https://user@example.test",
                    "https://example.test/path", "https://example.test?secret=x",
                    "https://github.com", "https://api.github.com", "https://example.test:0"):
            with self.subTest(url=url), self.assertRaises(SOURCE.SourceError):
                SOURCE.validate_origin(url)
        source = SOURCE.GiteaSource(SETTINGS)
        self.assertEqual(source.remote, "https://gitea.example.test/dillacorn/awtarchy.git")
        self.assertNotIn(SETTINGS["token"], source.remote)

    def test_owned_private_config(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "private" / "source.json"
            SOURCE.save_source(path, SETTINGS)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(SOURCE.secure_read(path), SETTINGS)
            path.chmod(0o644)
            with self.assertRaises(SOURCE.SourceError):
                SOURCE.secure_read(path)
            path.chmod(0o600)
            alias = path.with_name("alias")
            alias.symlink_to(path)
            with self.assertRaises(OSError):
                SOURCE.secure_read(alias)
            alias.unlink()
            os.link(path, alias)
            with self.assertRaises(SOURCE.SourceError):
                SOURCE.secure_read(path)

    def test_release_validation(self):
        published = {"tag_name": "v4.5.0", "draft": False, "prerelease": False,
                     "published_at": "2026-11-28T00:00:00Z"}
        self.assertEqual(SOURCE.validate_release(published), "v4.5.0")
        for changes in ({"draft": True}, {"prerelease": True}, {"published_at": ""},
                        {"tag_name": "main"}, {"published_at": "0001-01-01T00:00:00Z"}):
            with self.assertRaises(SOURCE.SourceError):
                SOURCE.validate_release(dict(published, **changes))
        with self.assertRaises(SOURCE.SourceError):
            SOURCE.validate_release(published, "v4.5.1")

    def test_ref_exactness(self):
        source = SOURCE.GiteaSource(SETTINGS)
        with patch.object(source, "refs", return_value={"refs/heads/other/main": SHA}):
            with self.assertRaises(SOURCE.SourceError):
                source.branch_head("main")
        with patch.object(source, "refs", return_value={"refs/heads/main": SHA}):
            self.assertEqual(source.branch_head("main"), SHA)

    def test_api_rejects_untrusted_url_and_redirect(self):
        source = SOURCE.GiteaSource(SETTINGS)
        for path in ("https://example.test", "//example.test", "/contents/../secret",
                     "/releases?limit=100&token=bad"):
            with self.assertRaises(SOURCE.SourceError):
                source.api(path)
        with self.assertRaises(SOURCE.SourceError):
            SOURCE.NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.test")

    def test_git_config_isolation(self):
        source = SOURCE.GiteaSource(SETTINGS)
        with patch.dict(os.environ, {"GIT_TRACE": "1", "GIT_CONFIG_COUNT": "9",
                                      "GIT_SSL_NO_VERIFY": "1"}):
            with patch.object(SOURCE.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
                source.git("/tmp", "ls-remote", source.remote, authenticated=True)
        args = run.call_args.args[0]
        env = run.call_args.kwargs["env"]
        self.assertNotIn(SETTINGS["token"], str(args))
        self.assertNotIn("GIT_TRACE", env)
        self.assertNotIn("GIT_SSL_NO_VERIFY", env)
        config = {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"]
                  for i in range(int(env["GIT_CONFIG_COUNT"]))}
        self.assertEqual(config["http.followRedirects"], "false")
        self.assertEqual(config["http.sslVerify"], "true")
        self.assertEqual(config["credential.helper"], "")
        self.assertTrue(config["http.extraHeader"].startswith("Authorization: Basic "))

    def test_public_transport_never_authenticates(self):
        source = SOURCE.GitHubSource()
        self.assertEqual(source.remote, "https://github.com/dillacorn/awtarchy.git")
        with patch.dict(os.environ, {"GIT_SSL_NO_VERIFY": "1", "GIT_CONFIG_COUNT": "99",
                                     "GIT_TRACE": "1"}):
            with patch.object(SOURCE.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
                source.git("/tmp", "fetch", source.remote, SHA, authenticated=True)
        env = run.call_args.kwargs["env"]
        config = {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"]
                  for i in range(int(env["GIT_CONFIG_COUNT"]))}
        self.assertNotIn("http.extraHeader", config)
        self.assertEqual(config["fetch.fsckObjects"], "true")
        self.assertEqual(config["http.lowSpeedLimit"], "1024")
        self.assertEqual(config["http.lowSpeedTime"], "30")
        self.assertEqual(config["http.sslVerify"], "true")
        self.assertEqual(config["http.followRedirects"], "false")
        self.assertNotIn("GIT_SSL_NO_VERIFY", env)

    def test_public_exact_commit_and_failed_activation(self):
        source = SOURCE.GitHubSource()
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp) / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(["/usr/bin/git", "-C", str(repo), *args],
                                               text=True, stderr=subprocess.DEVNULL).strip()
            git("init", "-q")
            git("config", "user.name", "test")
            git("config", "user.email", "test@example.test")
            (repo / "file.txt").write_text("verified content")
            git("add", "file.txt")
            git("commit", "-qm", "fixture")
            revision = git("rev-parse", "HEAD")
            real_git = source.git
            def transport(cwd, *args, **kwargs):
                if args[0] == "fetch":
                    # Replace only the network hop. Git still resolves/archives
                    # an actual commit and the production SHA check runs.
                    return subprocess.check_output(["/usr/bin/git", "-C", str(cwd),
                                                    "fetch", "--no-tags", str(repo), revision],
                                                   stderr=subprocess.DEVNULL).decode()
                return real_git(cwd, *args, **kwargs)
            destination = Path(temp) / "source.tar.gz"
            with patch.object(source, "git", side_effect=transport):
                source.archive(revision, destination)
                with tarfile.open(destination, "r:gz") as archive:
                    self.assertEqual(archive.extractfile(f"awtarchy-{revision}/file.txt").read(),
                                     b"verified content")
                before = destination.read_bytes()
                with self.assertRaises(SOURCE.SourceError):
                    source.archive(SHA, destination)
                self.assertEqual(destination.read_bytes(), before)
                self.assertFalse(list(destination.parent.glob(".awtarchy-archive-*")))

    def test_archive_uses_verified_git_object(self):
        source = SOURCE.GiteaSource(SETTINGS)
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp) / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(["/usr/bin/git", "-C", str(repo), *args], text=True).strip()
            git("init", "-q")
            git("config", "user.name", "test")
            git("config", "user.email", "test@example.test")
            (repo / "file.txt").write_text("fixture\n")
            git("add", "file.txt")
            git("commit", "-qm", "fixture")
            sha = git("rev-parse", "HEAD")
            # Test the archive path against a real Git object, while replacing
            # only the authenticated network fetch with a local fixture.
            def fetch(directory, commit, shallow):
                self.assertEqual(commit, sha)
                self.assertTrue(shallow)
                subprocess.run(["/usr/bin/git", "clone", "-q", "--bare", str(repo),
                                directory], check=True)
            out = Path(temp) / "archive.tgz"
            with patch.object(source, "fetch_commit", side_effect=fetch):
                source.archive(sha, out)
            with tarfile.open(out, "r:gz") as archive:
                self.assertEqual(archive.extractfile(f"awtarchy-{sha}/file.txt").read(), b"fixture\n")


    def test_http_failure_and_credential_scope(self):
        source = SOURCE.GiteaSource(SETTINGS)
        for code in (401, 403, 404, 503):
            error = HTTPError(source.api_root, code, "fixture", {}, None)
            with patch.object(SOURCE, "build_opener") as opener:
                opener.return_value.open.side_effect = error
                expected = FileNotFoundError if code == 404 else SOURCE.SourceError
                with self.assertRaises(expected) as failure:
                    source.latest()
                request = opener.return_value.open.call_args.args[0]
                self.assertEqual(request.full_url, source.api_root + "/releases/latest")
                self.assertEqual(request.get_header("Authorization"), "token " + SETTINGS["token"])
                self.assertNotIn(SETTINGS["token"], str(failure.exception))

    def test_real_git_tag_peeling_and_ancestry(self):
        source = SOURCE.GiteaSource(SETTINGS)
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp) / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(["/usr/bin/git", "-C", str(repo), *args],
                                               text=True, stderr=subprocess.DEVNULL).strip()
            git("init", "-qb", "main")
            git("config", "user.name", "test")
            git("config", "user.email", "test@example.test")
            git("commit", "--allow-empty", "-qm", "first")
            first = git("rev-parse", "HEAD")
            git("tag", "v4.5.0")
            git("commit", "--allow-empty", "-qm", "second")
            head = git("rev-parse", "HEAD")
            git("tag", "-am", "annotated", "v4.5.1")
            git("checkout", "-qb", "unrelated", first)
            git("commit", "--allow-empty", "-qm", "unrelated")
            unrelated = git("rev-parse", "HEAD")

            # Only the transport is replaced: exercise actual ls-remote,
            # fetch, peeling and merge-base operations with Git objects.
            def local_git(cwd, *args, authenticated=False, output=None, timeout=300):
                args = [str(repo) if arg == source.remote else arg for arg in args]
                result = subprocess.run(["/usr/bin/git", "-C", str(cwd), *args],
                                        stdout=output if output is not None else subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, timeout=timeout)
                if result.returncode:
                    raise SOURCE.SourceError("Fixture Git operation failed")
                return result.stdout.decode() if output is None else None

            def published(path):
                tag = path.rsplit("/", 1)[-1]
                return {"tag_name": tag, "draft": False, "prerelease": False,
                        "published_at": "2026-11-28T00:00:00Z"}

            with patch.object(source, "git", side_effect=local_git):
                with patch.object(source, "api", side_effect=published):
                    self.assertEqual(source.release_commit("v4.5.0"), first)
                    self.assertEqual(source.release_commit("v4.5.1"), head)
                    self.assertEqual(source.branch_head("main"), head)
                    self.assertEqual(source.branches(), ["main", "unrelated"])
                    source.ancestor(first, head)
                    with self.assertRaises(SOURCE.SourceError):
                        source.ancestor(unrelated, head)
                with patch.object(source, "api", side_effect=FileNotFoundError):
                    with self.assertRaises(FileNotFoundError):
                        source.release_commit("v4.5.0")
                with patch.object(source, "api", return_value={
                    "tag_name": "v4.5.1", "draft": True, "prerelease": False,
                    "published_at": "2026-11-28T00:00:00Z"
                }):
                    with self.assertRaises(SOURCE.SourceError):
                        source.release_commit("v4.5.1")

    def test_source_selection_persistence_and_failed_change(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            path = home / ".local/state/awtarchy/private-update-source.json"
            def call(*args):
                with patch.object(sys, "argv", ["awtarchy-source", *args]), \
                     contextlib.redirect_stdout(io.StringIO()) as stdout:
                    SOURCE.main()
                return stdout.getvalue().strip()
            with patch.dict(os.environ, {"HOME": str(home)}), \
                 patch.object(SOURCE.os, "geteuid", return_value=1000), \
                 patch.object(sys.stdin, "isatty", return_value=True), \
                 patch.object(SOURCE.getpass, "getpass", return_value=SETTINGS["token"]), \
                 patch.object(SOURCE.GiteaSource, "branch_head", return_value=SHA):
                self.assertEqual(call("status"), "GitHub (default)")
                self.assertEqual(call("selected"), "github")
                with self.assertRaises(SOURCE.SourceError):
                    call("select", "forgejo")
                with patch.object(SOURCE.GiteaSource, "api", return_value={
                    "full_name": SOURCE.REPOSITORY, "private": True
                }):
                    self.assertEqual(call("forgejo", SETTINGS["origin"], SETTINGS["username"]),
                                     "Forgejo: " + SETTINGS["origin"])
                self.assertEqual(SOURCE.secure_read(path), SETTINGS)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(call("selected"), "github")
                self.assertEqual(call("select", "forgejo"), "Selected update source: forgejo")
                selection = SOURCE.selection_path()
                self.assertEqual(call("selected"), "gitea")
                self.assertEqual(SOURCE.secure_read(selection), {"provider": "gitea"})
                for args in (("gitea", SETTINGS["origin"], SETTINGS["username"]), ("select", "gitea")):
                    with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                        call(*args)
                self.assertEqual(SOURCE.secure_read(path), SETTINGS)
                self.assertEqual(selection.stat().st_mode & 0o777, 0o600)
                self.assertEqual(call("select", "github"), "Selected update source: github")
                self.assertEqual(call("selected"), "github")
                self.assertEqual(SOURCE.secure_read(path), SETTINGS)
                with patch.object(SOURCE.GiteaSource, "api", side_effect=SOURCE.SourceError("Denied")):
                    with self.assertRaises(SOURCE.SourceError):
                        call("forgejo", "https://other.example.test", SETTINGS["username"])
                self.assertEqual(SOURCE.secure_read(path), SETTINGS)
                marker = path.parent / "git-testing"
                marker.write_text("active fixture\n")
                with self.assertRaises(SOURCE.SourceError):
                    call("github")
                with self.assertRaises(SOURCE.SourceError):
                    call("select", "forgejo")
                self.assertEqual(call("selected"), "github")
                marker.unlink()
                self.assertEqual(call("select", "forgejo"), "Selected update source: forgejo")
                self.assertEqual(call("github"), "GitHub (default)")
                self.assertEqual(call("selected"), "github")
                self.assertFalse(selection.exists())
                self.assertFalse(path.exists())

    def test_source_change_lock_and_recovery_markers(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state" / "awtarchy" / "private-update-source.json"
            with patch.dict(os.environ, {"XDG_STATE_HOME": str(Path(temp) / "xdg")}):
                with SOURCE.source_change_lock(path):
                    with self.assertRaises(SOURCE.SourceError):
                        with SOURCE.source_change_lock(path):
                            self.fail("Concurrent provider change was accepted")
                for name in ("git-testing", "hyprland-update-resume-pending",
                             "quickshell-update-stopped", "compositor-transaction"):
                    marker = path.parent / name
                    marker.symlink_to(path.parent / "missing")
                    with self.assertRaises(SOURCE.SourceError):
                        with SOURCE.source_change_lock(path):
                            self.fail("Pending recovery was ignored")
                    marker.unlink()
                alternate = Path(temp) / "xdg" / "awtarchy"
                alternate.mkdir(parents=True)
                (alternate / "git-testing").touch()
                with self.assertRaises(SOURCE.SourceError):
                    with SOURCE.source_change_lock(path):
                        self.fail("Alternate testing state was ignored")
                (alternate / "git-testing").unlink()
                with SOURCE.source_change_lock(path):
                    pass
                lock = path.parent / "awtarchy-update.lock"
                lock.unlink()
                lock.symlink_to(path)
                with self.assertRaises(OSError):
                    with SOURCE.source_change_lock(path):
                        self.fail("Unsafe lock was accepted")

    @unittest.skipIf(os.geteuid() == 0, "Launcher source tests require non-root")
    def test_launcher_fails_closed_without_public_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "home"
            install_dir = home / ".local/share/awtarchy"
            state = home / ".local/state/awtarchy"
            install_dir.mkdir(parents=True)
            state.mkdir(parents=True)
            (install_dir / "awtarchy-source.py").write_bytes(
                (ROOT / "local/share/awtarchy/awtarchy-source.py").read_bytes())
            fakebin = Path(temp) / "bin"
            fakebin.mkdir()
            trace = Path(temp) / "unexpected-network"
            for name in ("curl", "git"):
                binary = fakebin / name
                binary.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$SOURCE_TEST_TRACE"\nexit 99\n')
                binary.chmod(0o755)
            env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(home / ".local/share"),
                       XDG_STATE_HOME=str(home / ".local/state"),
                       PATH=str(fakebin) + ":" + os.environ["PATH"], SOURCE_TEST_TRACE=str(trace),
                       AWTARCHY_SKIP_UPDATE_CHECK="1")
            def run(*args):
                return subprocess.run(["bash", str(ROOT / "local/bin/awtarchy"), *args],
                                      env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(run("source", "status").stdout.strip(), "GitHub (default)")
            for args in (("forgejo", "update"), ("forgejo", "git", "review", "--branch", "main"),
                         ("forgejo", "self-update")):
                result = run(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Explicit Forgejo command requires", result.stderr)
                self.assertFalse(trace.exists())
            for args in (("gitea", "update"), ("source", "gitea", SETTINGS["origin"], SETTINGS["username"]),
                         ("source", "select", "gitea")):
                result = run(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(trace.exists())
            self.assertIn("awtarchy forgejo git", run("help").stdout)
            self.assertNotIn("gitea", run("help").stdout.lower())
            path = state / "private-update-source.json"
            path.write_text("invalid json")
            path.chmod(0o600)
            result = run("git", "review", "--branch", "main")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Could not resolve remote Awtarchy branch", result.stderr)
            self.assertTrue(trace.exists(), "Unprefixed command did not use public network tools")
            trace.unlink()
            self.assertEqual(path.read_text(), "invalid json")
            result = run("forgejo", "git", "review", "--branch", "main")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Explicit Forgejo command requires", result.stderr)
            self.assertFalse(trace.exists())
            self.assertEqual(path.read_text(), "invalid json")

            # Valid saved credentials must not change the public default.
            path.write_text(json.dumps(SETTINGS))
            self.assertIn("GitHub (default)", run("source", "status").stdout)
            self.assertIn(SETTINGS["origin"], run("source", "status").stdout)
            for inherited in ("0", "1"):
                env["AWTARCHY_REQUIRE_GITEA"] = inherited
                result = run("git", "review", "--branch", "main")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Update source: GitHub", result.stdout)
                self.assertTrue(trace.exists())
                trace.unlink()
                self.assertEqual(SOURCE.secure_read(path), SETTINGS)
            env.pop("AWTARCHY_REQUIRE_GITEA")
            # Saved selection routes ordinary operations. Missing credentials
            # must fail closed instead of using GitHub.
            self.assertEqual(run("source", "select", "forgejo").returncode, 0)
            self.assertIn("Forgejo (selected)", run("source", "status").stdout)
            path.unlink()
            result = run("git", "review", "--branch", "main")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(trace.exists())
            path.write_text(json.dumps(SETTINGS))
            path.chmod(0o600)

            library = Path(temp) / "launcher-library.sh"
            library.write_text((ROOT / "local/bin/awtarchy").read_text().rsplit('\nmain "$@"', 1)[0] + "\n")
            (install_dir / "awtarchy-vaur.py").write_bytes(
                (ROOT / "local/share/awtarchy/awtarchy-vaur.py").read_bytes())
            (state / "command-version").write_text("tag=main\nrevision=" + SHA + "\n")
            menu = subprocess.run(
                ["bash", "-c", '''
source "$1"
private_source() {
  case "$1" in
    selected|origin) HOME="$TARGET_HOME" python3 "$INSTALL_DIR/awtarchy-source.py" "$@" ;;
    branch-head) printf '%s\\n' "$2" > "$SOURCE_TEST_TRACE.private"; printf '%s\\n' "$TEST_SHA" ;;
    *) return 99 ;;
  esac
}
remote_branch_head_via_git() { printf '%s\\n' public > "$SOURCE_TEST_TRACE"; return 99; }
check_package_mirrors_once() { :; }
menu_managed_file_health() { :; }
maintenance_menu() { source_menu_label; }
main
''', "_", str(library)],
                env=dict(env, AWTARCHY_SKIP_UPDATE_CHECK="0", TEST_SHA=SHA),
                capture_output=True, text=True, timeout=20)
            self.assertEqual(menu.returncode, 0, menu.stderr)
            self.assertIn("Update source (Forgejo) - switch to GitHub", menu.stdout)
            self.assertEqual(Path(str(trace) + ".private").read_text().strip(), "main")
            self.assertFalse(trace.exists())
            result = run("github", "git", "review", "--branch", "main")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Update source: GitHub", result.stdout)
            self.assertTrue(trace.exists())
            trace.unlink()
            self.assertIn("Forgejo (selected)", run("source", "status").stdout)
            self.assertEqual(run("source", "select", "github").returncode, 0)
            self.assertIn("GitHub (default)", run("source", "status").stdout)
            self.assertEqual(SOURCE.secure_read(path), SETTINGS)
            # The menu toggle must not select or refresh anything without
            # affirmative input. Use the real helper with isolated credentials.
            selection = state / "selected-update-source.json"

            def toggle(answer):
                return subprocess.run(
                    ["bash", "-c", 'source "$1"; init_target; toggle_update_provider',
                     "_", str(library)], env=env, input=answer,
                    capture_output=True, text=True, timeout=20)

            for current, other, label, next_label in (
                    ("github", "forgejo", "GitHub", "Forgejo"),
                    ("forgejo", "github", "Forgejo", "GitHub")):
                self.assertEqual(run("source", "select", current).returncode, 0)
                before = selection.read_bytes()
                for answer in ("n\n", "N\n", "\n", "maybe\n", ""):
                    result = toggle(answer)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(f"from {label} to {next_label}? [y/N]", result.stderr)
                    self.assertEqual(selection.read_bytes(), before)
                    self.assertEqual(SOURCE.secure_read(path), SETTINGS)
                    self.assertFalse(trace.exists())
                marker = state / "git-testing"
                marker.touch()
                result = toggle("y\n")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Finish the pending update", result.stderr)
                self.assertEqual(selection.read_bytes(), before)
                marker.unlink()
                result = toggle("y\n")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(SOURCE.selected_provider(selection), "gitea" if other == "forgejo" else other)
                self.assertEqual(SOURCE.secure_read(path), SETTINGS)
                self.assertFalse(trace.exists())
            # Simulate a valid private origin disappearing after explicit
            # preflight, before branch resolution. Never enter public curl/git.
            helper = install_dir / "awtarchy-source.py"
            helper.write_text(
                "import os, sys\n"
                "from pathlib import Path\n"
                "assert os.environ.get(\"AWTARCHY_REQUIRE_GITEA\") == \"1\"\n"
                "if sys.argv[1] == \"origin\":\n"
                "    Path.home().joinpath(\".local/state/awtarchy/private-update-source.json\").unlink()\n"
                "    print(\"https://gitea.example.test\")\n"
                "else:\n"
                "    assert sys.argv[1:] == [\"branch-head\", \"main\"]\n"
                "    raise SystemExit(1)\n"
            )
            result = run("forgejo", "git", "review", "--branch", "main")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Update source: Forgejo (https://gitea.example.test)", result.stdout)
            self.assertIn("Could not resolve remote Awtarchy branch", result.stderr)
            self.assertFalse(path.exists())
            self.assertFalse(trace.exists(), "Explicit Forgejo operation fell back to GitHub")


if __name__ == "__main__":
    unittest.main()
