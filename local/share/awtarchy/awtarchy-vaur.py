#!/usr/bin/env python3
"""Optional version-level VAUR advice, never a substitute for aur-scanner."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, urlencode

VAUR = "https://vaur.butterfly.so/packages/"
AUR = "https://aur.archlinux.org/rpc/v5/info"
BUDGET = 5.0
CACHE_TTL = 300
MAX_BYTES = 2 * 1024 * 1024
NAME = re.compile(r"[A-Za-z0-9@_+][A-Za-z0-9@._+-]{0,255}\Z")
VERSION = re.compile(r"[A-Za-z0-9.+:_~@-]{1,256}\Z")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._+()/-]{0,95}\Z")
SEVERITY = re.compile(r"(?:10|[1-9]) (?:None|Low|Medium|High|Critical)\Z")
STATE = Path.home() / ".local/state/awtarchy/vaur-advisory.enabled"
CACHE = Path.home() / ".cache/awtarchy/vaur-advisory"


def read_owned(path, limit):
    # No symlink/FIFO/device reads. User state is not a security boundary.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > limit:
            raise ValueError("invalid local state")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("oversized local state")
        return data


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def enabled():
    try:
        if read_owned(STATE, 16) != b"on\n":
            raise ValueError("invalid VAUR preference")
        return True
    except FileNotFoundError:
        return False


def declined_path():
    return STATE.with_name("vaur-advisory.disabled")


def preference_chosen():
    if enabled():
        return True
    try:
        if read_owned(declined_path(), 16) != b"off\n":
            raise ValueError("invalid VAUR preference")
        return True
    except FileNotFoundError:
        return False


def set_preference(enable):
    # Keep disabled as a separate decision marker so old and new shell
    # adapters skip Python/network work entirely when checks are off.
    if enable:
        atomic_write(STATE, b"on\n")
        declined_path().unlink(missing_ok=True)
    else:
        atomic_write(declined_path(), b"off\n")
        STATE.unlink(missing_ok=True)


def ask(prompt):
    if not sys.stdin.isatty():
        return None
    try:
        with open("/dev/tty", "r", encoding="utf-8") as reader, open("/dev/tty", "w", encoding="utf-8") as writer:
            writer.write(prompt)
            writer.flush()
            line = reader.readline()
            return line.strip() if line else None
    except (OSError, UnicodeError):
        return None


def offer_preference(fresh, noninteractive=False):
    if preference_chosen() or noninteractive or not sys.stdin.isatty():
        return
    message = (
        "VAUR advisory checks (recommended)\n"
        "Send requested AUR package names to VAUR and the official AUR for review status.\n"
        "Local aur-scanner is still required; no repository changes.\n"
        "High/critical unsafe current-version reports block protected installs.\n"
        "You can change this setting later in Awtarchy > AUR Security.\n"
        "Enable VAUR advisory checks? " + ("[Y/n] " if fresh else "[y/N] ")
    )
    while True:
        answer = ask(message)
        if answer is None:
            return  # EOF/cancel is not consent; ask during a later interactive setup.
        answer = answer.lower()
        if answer in ("y", "yes", "n", "no", ""):
            set_preference(answer in ("y", "yes") or (fresh and not answer))
            print("VAUR advisory: " + ("Enabled" if enabled() else "Disabled"))
            return
        message = "Enter y or n: "


def fetch(url, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("lookup budget exhausted")
    # -q ignores user curlrc; no redirect, credentials or unbounded transfer.
    result = subprocess.run(
        ["/usr/bin/curl", "-q", "--fail", "--silent", "--show-error", "--globoff",
         "--proto", "=https", "--connect-timeout", str(min(2, remaining)),
         "--max-time", str(remaining), "--max-filesize", str(MAX_BYTES), url],
        capture_output=True, timeout=remaining + 0.15, check=True,
    )
    if len(result.stdout) > MAX_BYTES:
        raise ValueError("response too large")
    return result.stdout.decode("utf-8", errors="strict")


class ReportParser(HTMLParser):
    """Read semantic HTML labels, not CSS classes or embedded script state."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.fields = {}
        self.heading = []
        self.models = []
        self.review = False
        self.review_count = 0
        self.review_label = None
        self.model_list = False
        self.capture = None
        self.buffer = []
        self.key = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and attrs.get("aria-label") == "Review":
            self.review = True
            self.review_count += 1
        if self.review and tag == "ul" and self.review_label and attrs.get("aria-labelledby") == self.review_label:
            self.model_list = True
        if tag in ("h1", "dt", "dd") or (tag == "p" and self.review and attrs.get("id")) or (tag == "li" and self.model_list):
            if self.capture:
                raise ValueError("nested report field")
            self.capture = tag
            self.buffer = []
            if tag == "p":
                self.paragraph_id = attrs["id"]

    def handle_data(self, data):
        if self.capture:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if self.capture == tag:
            value = " ".join("".join(self.buffer).split())
            self.capture = None
            if tag == "h1":
                self.heading.append(value)
            elif tag == "dt":
                self.key = (self.review, value)
            elif tag == "dd":
                if self.key:
                    self.fields.setdefault(self.key, []).append(value)
                self.key = None
            elif tag == "p" and value == "Reviewed by":
                self.review_label = self.paragraph_id
            elif tag == "li":
                self.models.append(value)
        if tag == "ul":
            self.model_list = False
        if tag == "section" and self.review:
            self.review = False

    def get(self, review, label):
        values = self.fields.get((review, label), [])
        if len(values) != 1:
            raise ValueError("missing or ambiguous report field")
        return values[0]


def valid_record(record, name):
    return (isinstance(record, dict) and record.get("name") == name
            and isinstance(record.get("base"), str) and NAME.fullmatch(record["base"])
            and isinstance(record.get("version"), str) and VERSION.fullmatch(record["version"])
            and record.get("status") in ("Safe", "Unsafe")
            and isinstance(record.get("severity"), str) and SEVERITY.fullmatch(record["severity"])
            and isinstance(record.get("models"), list) and 1 <= len(record["models"]) <= 8
            and all(isinstance(model, str) and MODEL.fullmatch(model) for model in record["models"]))


def parse_report(html, name):
    parser = ReportParser()
    parser.feed(html)
    parser.close()
    if parser.heading != [name] or parser.review_count != 1:
        raise ValueError("unexpected package page")
    record = {"name": name, "base": parser.get(False, "Package Base"),
              "version": parser.get(False, "Version"), "status": parser.get(True, "Status"),
              "severity": parser.get(True, "Severity"), "models": parser.models}
    if not valid_record(record, name):
        raise ValueError("unsupported review data")
    return record


def current_versions(names, deadline):
    url = AUR + "?" + urlencode([("arg[]", name) for name in names])
    result = json.loads(fetch(url, deadline))
    if not isinstance(result, dict) or result.get("type") != "multiinfo" or not isinstance(result.get("results"), list):
        raise ValueError("unexpected AUR response")
    versions = {}
    for item in result["results"]:
        name, version, base = item["Name"], item["Version"], item["PackageBase"]
        if (name not in names or name in versions or not VERSION.fullmatch(version)
                or not NAME.fullmatch(base)):
            raise ValueError("unexpected AUR package identity")
        versions[name] = (version, base)
    return versions


def report(name, current, deadline, refresh=False):
    path = CACHE / (sha256(name.encode()).hexdigest() + ".json")
    if current and not refresh:
        try:
            saved = json.loads(read_owned(path, 16384))
            record = saved["record"]
            if (saved["current"] == list(current) and 0 <= time.time() - saved["at"] < CACHE_TTL
                    and valid_record(record, name) and record["base"] == current[1]):
                return record, ""
        except (OSError, ValueError, KeyError, TypeError):
            pass
    try:
        response = fetch(VAUR + quote(name, safe=""), deadline)
    except (OSError, TimeoutError, subprocess.SubprocessError):
        return None, "VAUR lookup unavailable"
    try:
        record = parse_report(response, name)
        if current and record["base"] != current[1]:
            raise ValueError("package base mismatch")
    except (ValueError, UnicodeError):
        return None, "unexpected VAUR report; cannot establish status"
    if current:
        try:
            atomic_write(path, json.dumps({"current": current, "at": time.time(),
                                          "record": record}).encode())
        except OSError:
            pass  # Cache failure must not alter the observed result.
    return record, ""


def lookup(names, refresh=False):
    deadline = time.monotonic() + BUDGET
    # One version request, then a bounded concurrent batch of uncached reports.
    try:
        versions = current_versions(names, deadline)
    except (OSError, TimeoutError, subprocess.SubprocessError) as error:
        # A fast connection failure can be transient. Retry once within the
        # same group deadline, but never hammer an HTTP rejection (curl 22).
        retryable = (not isinstance(error, subprocess.CalledProcessError)
                     or error.returncode in (5, 6, 7, 18, 28, 52, 55, 56))
        versions = {}
        if retryable and deadline - time.monotonic() >= 0.5:
            try:
                versions = current_versions(names, deadline)
            except (OSError, TimeoutError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                pass
        if not versions:
            print("Official AUR version lookup unavailable (network or service response).")
    except (ValueError, KeyError, TypeError):
        print("Official AUR version lookup returned an unrecognized response.")
        versions = {}
    with ThreadPoolExecutor(max_workers=min(12, len(names))) as pool:
        futures = {name: pool.submit(report, name, versions.get(name), deadline, refresh) for name in names}
        return [(name, versions.get(name), *futures[name].result()) for name in names]


def definitely_newer(current, reviewed):
    """Use Arch's epoch/pkgver/pkgrel comparison, never lexical comparison."""
    try:
        result = subprocess.run(
            ["/usr/bin/vercmp", current, reviewed], capture_output=True,
            text=True, timeout=0.5, check=True)
        return result.stdout.strip() == "1"
    except (OSError, subprocess.SubprocessError):
        return False


def summarize(rows):
    blocked = []
    override = []
    unknown = False
    print("VAUR advisory (package-version evidence; local aur-scanner still required):")
    for name, current, record, error in rows:
        if record is None:
            print(f"  {name}: {error}")
            if error.startswith("unexpected"):
                blocked.append((name, "review format or identity cannot be established"))
            else:
                unknown = True
            continue
        status = record["status"]
        matching = current is not None and current[0] == record["version"]
        older_unsafe = (status == "Unsafe" and current is not None and not matching
                        and definitely_newer(current[0], record["version"]))
        if current is None:
            note = "current AUR version unavailable"
        elif not matching:
            note = f"current AUR version {current[0]}; different version reviewed"
            if older_unsafe:
                note += " (unsafe report is for an older version)"
        else:
            note = "matching published version (not exact Git revision)"
        print(f"  {name}: VAUR reports {status} — {record['version']} — {record['severity']}")
        print(f"    Reviewers: {', '.join(record['models'])}; {note}")
        if status == "Safe":
            unknown |= not matching
            continue
        print(f"    VAUR report: {VAUR}{quote(name, safe='')}")

        score, severity = record["severity"].split(" ", 1)
        score = int(score)
        # Never offer an unsafe override for ambiguous version identity or
        # unclear/contradictory severity. Use both score and label defensively.
        classified = (severity == "Low" and 3 <= score <= 4
                      or severity == "Medium" and 5 <= score <= 6
                      or severity == "High" and 7 <= score <= 8
                      or severity == "Critical" and 9 <= score <= 10)
        if not classified:
            blocked.append((name, "unsafe report has unclear severity"))
        elif older_unsafe:
            # The new version has no matching verdict. Do not characterize
            # the fixed/new version as unsafe, but require advanced consent.
            override.append((name, current[0], record["version"]))
        elif not matching:
            blocked.append((name, "unsafe report cannot be established as older than the current version"))
        elif severity in ("High", "Critical") or score >= 7:
            blocked.append((name, "high/critical unsafe report for the current published version"))
        else:
            override.append((name, current[0], record["version"]))
    return blocked, override, unknown


def confirm_local():
    answer = ask("Some review information is unavailable or for a different version.\n"
                 "This is not evidence of malware. Continue this request with local aur-scanner only? [y/N] ")
    return answer is not None and answer.lower() in ("y", "yes")


def confirm_unsafe(overrides, unknown):
    """Advanced, one-transaction decision. All three steps must be explicit."""
    print("VAUR reported unsafe review information for the following packages:")
    for name, current, reviewed in overrides:
        print(f"  {name}: requested {current}; unsafe report {reviewed}")
    if unknown:
        print("Other requested packages also lack matching review information.")
    answer = ask("1/3: Acknowledge the VAUR warnings and review the listed packages? [y/N] ")
    if answer is None or answer.lower() not in ("y", "yes"):
        return False
    for name, current, _ in overrides:
        if ask(f"2/3: Type the exact package name '{name}' ({current}) to acknowledge its risk: ") != name:
            return False
    answer = ask("3/3: Continue this AUR request with mandatory local aur-scanner checks? [y/N] ")
    return answer is not None and answer.lower() in ("y", "yes")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "enable", "disable", "offer-fresh", "offer-existing", "report", "gate"))
    parser.add_argument("--noninteractive", action="store_true")
    parser.add_argument("packages", nargs="*")
    args = parser.parse_intermixed_args(argv)
    if os.geteuid() == 0:
        print("VAUR advisory must run as the desktop user.", file=sys.stderr)
        return 2
    try:
        if args.action in ("status", "enable", "disable", "offer-fresh", "offer-existing"):
            if args.packages:
                parser.error("unexpected package arguments")
            if args.action.startswith("offer-"):
                offer_preference(args.action == "offer-fresh", args.noninteractive)
                return 0
            if args.action == "enable":
                set_preference(True)
            elif args.action == "disable":
                set_preference(False)
            print("VAUR advisory: " + ("Enabled" if enabled() else "Disabled"))
            return 0
        if args.action == "gate" and not enabled():
            return 0
        names = list(dict.fromkeys(args.packages))
        if not names or len(names) > 128 or not all(NAME.fullmatch(n) for n in names):
            parser.error("specify 1–128 exact AUR package names")
        blocked, override, unknown = summarize(lookup(names, refresh=args.action == "report"))
        if args.action == "report":
            return 0 if not (blocked or override or unknown) else 1
        if blocked:
            for name, reason in blocked:
                print(f"  {name}: blocked — {reason}.")
            print("AUR request deferred. No unsafe override is available for this group.")
            return 1
        if override:
            if args.noninteractive or not confirm_unsafe(override, unknown):
                print("AUR request deferred. No unsafe override was approved.")
                return 1
            return 0
        if unknown and (args.noninteractive or not confirm_local()):
            print("AUR request deferred. Retry later or review in an interactive terminal.")
            return 1
        return 0
    except KeyboardInterrupt:
        print("\nVAUR request canceled.", file=sys.stderr)
        return 130
    except (OSError, ValueError, UnicodeError) as error:
        print(f"VAUR advisory unavailable: {type(error).__name__}. AUR request deferred.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
