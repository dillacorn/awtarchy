# Release-governance deferral records

This document is the authoritative record of Awtarchy's version-specific
release-gate deferrals and the maintainer decisions behind them. It was
relocated from `AGENTS.md` (v4.8.3 cycle) so the always-loaded project
instructions stay focused on durable rules; the historical audit trail lives
here and is read on demand during release preparation.

## Governance contract (enforced)

- The stable release gate in `AGENTS.md` ("Mandatory open-work release gate")
  is unchanged and governs **stable** releases. It is implemented by
  `tests/release-tools/check-release-readiness.py`, which exempts only issues
  #229 and #295 (plus any named exact-version deferral) and queries the GitHub
  tracker only, so it cannot and does not gate private Forgejo issue state. No
  stable release, public or private, may be published while required work
  remains open.
- `tests/release-tools/check-release-readiness.py` carries a
  `VERSION_DEFERRED_ISSUES` map for named, exact-version, maintainer-approved
  exceptions. **Every key in that map must have a matching `###` heading in
  this document**, so an approval can never exist only in code. This coupling
  is enforced by `tests/test-release-readiness.py`, which fails when a dict
  key lacks a record here.
- A deferral record documents a maintainer decision; it is **not** advance
  permission to ship. Publication still requires the explicit final approval
  checkpoint described in `AGENTS.md` ("Merge and release authorization").
- Deferred issues are **not fixed** by being permitted through a gate. Record
  and disclose their unresolved state in the release notes; never close or
  reopen them temporarily to game the gate, and never present their acceptance
  tests as runtime verified without evidence.
- Published versions inherit no deferral. Keys for published versions are
  removed from the gate map rather than kept reusable, so a stale or unrecorded
  key cannot make an inherited exception trivially reachable. Any future
  version-specific exception requires both an explicit final approval and a
  record here.
- Private Forgejo testing prereleases (`vX.Y.Z-rc.N`) are a distinct,
  explicitly authorized track that the GitHub readiness script does not gate;
  they still require explicit maintainer approval and honest disclosure of
  unverified behavior. Private Forgejo **stable** releases and public GitHub
  delivery follow the process in `AGENTS.md` ("Private development and public
  distribution"): explicit approval for both destinations, the private stable
  release completed first, then GitHub delivery through the private publisher,
  with the maintainer's final version-specific approval. Prerelease status never
  substitutes for the stable gate.

The records below are kept in publication order. Version strings in the `###`
headings are what `tests/test-release-readiness.py` matches against
`VERSION_DEFERRED_ISSUES`.

### Version-specific v4.4.0 deferral (maintainer direction, 2026-11-22)

The maintainer elected to publish v4.4.0 after live validation of the final
Quick Settings reset fix and to plan remaining **unresolved** issues for v4.4.1.
This is a *single-release exception*, not a general weakening of the strict
release gate. Only v4.4.0's publisher may call
`tests/release-tools/check-release-readiness.py --version v4.4.0`, which allows
the exact issue IDs #347, #348, #349, #352, #354, #355, #383, #384, #386,
#389, #396 and #397 to remain open as the v4.4.1 backlog. The script must
still fail for every other open issue and **every** open PR, including drafts.
Calls without the version flag, and any later release such as v4.4.1, retain
the original #229/#295-only exceptions.

These deferred issues are **not fixed** by being permitted through the gate.
Record and disclose their unresolved state in v4.4.0 release notes. Do not
close/reopen them temporarily to game the gate, and do not present their
acceptance tests as runtime verified without evidence. Any change to the
deferral list, publisher, or proposed release target is a new candidate that
requires renewed final approval under the checkpoint above. Retire the
version-specific publishing workflow after successful publication.

### Conditional v4.4.1 release proposal (requires explicit final approval)

The v4.4.1 preparation branch proposes a **single-release-only** exception for
open issues #383 (physical Umbriel capture-pixel testing), #386 (reported,
unreproduced HDR switching on gaming hardware) and #397 (upstream portal
requester-relative OBS picker placement). They are **not fixed** merely
because an exact-version release gate can defer them. The maintained
implementation/regression issues #347, #348, #349, #352, #354 and #355
were independently reviewed and closed as source/CI-validated, with any
unperformed physical Sway/runtime tests expressly disclosed on their issues.

This is not advance permission to ship. The candidate must be reviewed,
validated, and explicitly approved for **v4.4.1** by the maintainer before
merging or creating/enabling a release publisher. The proposed
`tests/release-tools/check-release-readiness.py --version v4.4.1` accepts only
those three specified issues plus the existing #229/#295 exceptions. Every
other open issue and **every** open PR (including draft PR #417) still blocks.
Calls without a version, or for any version without its own named
approval, keep the original #229/#295-only gate. Recheck live status
immediately before writing a release.

Release notes must plainly state that a native capture rule's existence does
not prove screenshot/OBS/portal pixel exclusion; an Umbriel runtime result
must not be invented. Do not close deferred issues, imply HDR was diagnosed,
or route all portal pickers to workspace 10. Require fresh final approval if
the candidate's version, issue set, privacy claims or publisher scope changes.

### Proposed v4.4.2 one-release Yazi customization patch

The v4.4.1 release was published with #383, #386 and #397 still open. The
Yazi starter patch proposed as v4.4.2 does **not** diagnose or fix those
issues. Its proposed `--version v4.4.2` release gate permits only those
three IDs plus the historical #229/#295 exemptions; every other open
issue or PR blocks publication. The exception applies **only** to
v4.4.2. Neither the patch nor its release gate closes any open issue.

Before merging the release-preparation PR or enabling the v4.4.2
publisher, verify the candidate and ask for the maintainer's explicit
**final v4.4.2 approval** under the release checkpoint. The WGDot
v4.9.0 release is separate and does not authorize this publication.
Do not claim an HDR fix, live screenshot recording verification, or
a requester-aware portal fix.

### Approved v4.4.3 one-release deferral

The maintainer confirmed laptop runtime testing of PR #420 and explicitly
approved merging and publishing v4.4.3 with only upstream-dependent #397
remaining open beyond historical exemptions #229/#295. The exact-version
gate must reject every other open issue and every open PR. No later release
inherits this exception. The affected CachyOS machine has not yet confirmed
the flyout fix. Do not claim requester-aware portal placement is fixed.

### Approved v4.4.4 one-release deferral

The maintainer explicitly approved v4.4.4 restoring native per-window
floating controls in all three compositors, with #397 remaining open
beyond historical exemptions #229/#295. Global Floating Windows mode
remains owned by Quick Settings. Preserve the v4.4.3 Umbriel flyout
fixes. The v4.4.4-only gate rejects every other open issue and all open
PRs; no future release inherits this exception. Full candidate and main
CI must pass before delivery; physical runtime retesting of the restored
shortcuts is not yet recorded.

### Approved v4.4.5 one-release deferral

The maintainer confirmed the laptop's direct Umbriel customization survived
the three-way update in PR #422 (gap 12 and personal comment retained,
upstream documentation present, merged status, native config validation
passed) and explicitly approved v4.4.5 with upstream-dependent #397 deferred.
The exact-version gate still rejects every other non-exempt issue and every
open PR. This does not authorize any future release or close #397.
Physical confirmation of launcher geometry and Qt theming on the affected
CachyOS machine is still outstanding. Require successful candidate and exact
main CI before publication.

### v4.4.6 stability scope: #397 deferred

On 2026-11-24 the maintainer explicitly requested resolving the stability
issues before the next release, excluding the upstream Umbriel OBS picker
limitation (#397). Carry only that issue forward for v4.4.6. This is a
scope decision, not authorization to merge, tag, or publish. All other
non-permanent issues and all PRs must satisfy the normal release gate;
require exact candidate CI and final version-specific approval.

### Proposed v4.4.7 Quick Settings scope

The maintainer physically confirmed improved brightness and cursor selection
on the combined Umbriel testing branch and requested a small release with a
conservative NVIDIA telemetry mitigation. The proposed exact-version gate
carries #397 (upstream OBS placement), #432 (remaining comprehensive audit),
and #433 (reported NVIDIA temperature behavior awaiting hardware evidence).
The mitigation is not a confirmed resolution of the reported GPU issue.
No exception is approved merely by preparing this candidate; the maintainer
must explicitly approve the version and these named deferrals after CI.
All other non-permanent issues and all open PRs must satisfy the normal gate.
No future release inherits this exception.

### Proposed v4.4.8 compositor reset and media parity scope

The two independently tested fixes (#438, #440) are staged for combined
validation. Proposed v4.4.8-only deferrals are #397 (upstream OBS picker),
#432 (remaining Quick Settings audit), and #433 (NVIDIA hardware confirmation).
The final exact-version approval must explicitly cover these deferrals.
Do not enable a publisher or merge to main before that approval. No open
PR or other non-permanent issue may remain at publication. Require combined
candidate and exact main CI; native desktop reset and media-key testing are
not yet confirmed. No later release inherits this exception.

### Release-gate deferral record reconciliation (#94, 2026-12-21)

v4.4.7 through v4.4.9 are historical version targets (their tags exist), and
their `check-release-readiness.py` version keys were removed rather than kept
reusable. The v4.4.7/v4.4.8 entries still said "Proposed" after publication,
and the v4.4.9 `{432}` entry claimed maintainer approval this document never
recorded; the v4.4.9 release-preparation commit is the only approval evidence.
Every remaining version-specific key (v4.4.0 through v4.4.6) has a matching
record above, and `tests/test-release-readiness.py` now fails when a dict key
lacks one. Published versions inherit no deferral; any future version-specific
exception requires both an explicit final approval and a record here.

### v4.8.1 audit scope and deferral record (private Forgejo tracker, maintainer decisions, 2026-12-21)

The v4.8.1 stabilization cycle fixed six findings from the private #81
comprehensive audit: #84 (PolicyKit TUI sanitization and root-sender
verification), #90 (idle-inhibitor PID identity check), #91 (release-readiness
test wired into CI), #92 (CI-routing scope classification), #103 (GPU path
full-upgrade, no standalone `pacman -Sy`), and #104 (atomic keyring PAM
enable stage). These are private Forgejo issue numbers, not GitHub numbers.

The remaining 27 audit findings were first deferred to v4.8.2, but the
maintainer has since redirected them into the v4.8.1 cycle: they are
implemented on the `fix/audit-81-backlog` branch and ship with v4.8.1-rc.7,
so the v4.8.2 deferral is withdrawn. Each was independently verified, given
regression coverage, and carries a Forgejo evidence comment; the issues stay
open until the branch merges and are then closed with that evidence. They
are #82, #83, #85, #86, #87, #88, #89, #93, #94, #95, #96, #97, #98, #99,
#100, #101, #102, #105, #106, #107, #108, #109, #110, #111, #112, #113,
#114. One follow-on finding surfaced during that work — #115 (Battery Care
rollback no longer verifies hardware state after the TLP delegation) — is
also fixed in this candidate and closed with evidence, without restoring any
legacy vendor-specific code.

The GitHub-based stable release gate is unchanged: it still exempts only
#229/#295 and has no v4.8.1 exception. It queries GitHub only and never sees
these Forgejo IDs. The GitHub tracker currently has only #229/#295 open, so
stable readiness remains governed by that gate.

The remaining open private Forgejo issues after v4.8.1-rc.7 are the actual
residual limitations, not fixed audit findings: #8 stays open as an explicit
upstream-tracking item (Umbriel #956, non-blocking per maintainer
disposition), and the v4.8.x AI/thermal cluster (#67-#80) is implemented on
main but stays open pending maintainer physical acceptance and unresolved
acceptance feedback (#75/#76 rc.3 acceptance, #77 runtime/sudo/amdgpu
validation, #79/#80 lock-suspend regression checks); these are active feature
work, not v4.8.1 blockers. Every fixed audit issue above stays open on
Forgejo until this branch merges to private main, and must be closed as fixed
only after merge, never temporarily. No Forgejo issue is exempted from the
GitHub gate.

v4.8.1-rc.7 is a prerelease for desktop testing only. Stable v4.8.1 is not
published, and nothing is published to GitHub, until the maintainer explicitly
approves it after desktop validation. Do not claim any audit finding is fixed
merely because a prerelease exists; the v4.8.1 release notes must state the
actual scope and remaining limitations plainly.