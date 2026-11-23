# Laptop runtime acceptance evidence

The Awtarchy laptop test is a **read-only** diagnostic. GitHub-hosted Actions
test the probe against simulated machines; hosted CI cannot inspect a real
Wayland session, attached hardware or private capture pixels.

**Do not install a self-hosted Actions runner on the maintainer's laptop for
this public repository.** A public PR could execute code with the runner user's
permissions. Use the one-shot laptop probe instead.

## Run on the real laptop

From a reviewed Awtarchy checkout with Python 3.11 or newer:

```bash
python3 tests/laptop-runtime-audit.py --json
```

The program invokes no `sudo`, writes no files, installs no packages, changes
no displays, closes no sessions, launches no VPN configuration, and sends no
network traffic. It does not record raw IPC responses, captured frames, window
titles, usernames, monitor identifiers, EDID information, private keys or user
file contents. Git's read-only HEAD command identifies the exact source commit.

The JSON output remains local until the operator chooses to share it. Review it
before posting publicly, as even active service names and application presence
can be sensitive. The statuses **observed**, **attention**, and **not-tested**
apply only to the narrow diagnostic described. None means an entire issue
has been resolved.

| Issue(s) | Laptop probe | What still needs separate evidence |
| --- | --- | --- |
| #347, #348, #352 | Native include state, display-state presence, Umbriel config validation | Actual first installs, output edits/relogin, independent persistence |
| #349 | Managed checksum-baseline presence | Safe incomplete-install recovery in an isolated home |
| #354, #355 | Organized path and shared helper inventory | Full upgrade-preservation and active caller parity |
| #383 | Effective Umbriel protected XDG window rule | Real screenshot, OBS recording and screen-share capture for all eyes |
| #386 | Read-only live Umbriel color/output queries | Affected game/monitor HDR transitions and actual root cause |
| #397 | OBS/picker identities and workspace numbers only | Requester-specific picker placement, which current upstream portal does not expose |
| #295 | Active power-service snapshot | Real power-control preservation on a supported laptop |
| #229 | No suspend test | Repeat suspend/resume on affected NVIDIA hardware |

Use the actual GUI for any visual/capture validation, and do not publish
screenshots or recordings containing VPN credentials or private application
contents. A protected surface must remain visible locally but absent from the
captured frame. Confirm both direct screenshots and OBS/portal capture.

For #397, switching to workspace 10 and opening the picker with OBS focused
is an established workaround; it does not provide requester-aware placement
when OBS is routed without taking focus. For #386, one snapshot cannot diagnose
repeated HDR switching. Neither issue should be closed on a static probe result.

No merge, release or automatic issue closure is part of this test.
