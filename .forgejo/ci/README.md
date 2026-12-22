# Private Awtarchy CI

Forgejo private workflows live in `.forgejo/workflows`; active validation scripts live in `.forgejo/ci`. Retired GitHub and Gitea workflows remain in Git history only. On the private development repository, the 63 inherited GitHub workflow files were disabled at repository level on 2026-11-28 after enabling Actions. The inherited workflow files are now removed from the candidate tree; historical versions remain in Git history. No automatic release publisher is enabled on Forgejo. Do not restore GitHub workflows on the public distribution branch.

Use the `ci-light` runner only. Forgejo does not enforce workflow `permissions` declarations; the temporary repository-scoped token may have write access. Use trusted private pushes only. Checkout must resolve the exact candidate SHA, credentials must remain scoped to the job, and tests must run without production Docker access or privileged workloads. Scoped development validation covers the relevant regression profile, while full validation is explicitly required before merge/release.

Before enabling another workflow, inspect its event triggers, token exposure, runner label, resource requirements and publication behavior. Before merging or releasing, follow the repository's explicit approval and validation requirements. Do not treat a private CI pass as desktop runtime confirmation.
## Development and full-validation policy

Routine trusted pushes run static contracts and choose a bounded profile from the
complete push diff; `.forgejo/ci/select-validation.py` is the source of truth.
Updater and maintenance-command source changes run focused source regression
checks and authenticated read-only source verification. Sway-only and
Umbriel-only changes run the corresponding compositor inventory plus shared
contracts. The docs-only exemption applies only when every changed path is a
maintenance path (the top-level guides, `docs/*.md`, or the release-notes
validator tooling) with unchanged file modes; test files outside the scoped
lists are not maintenance paths. Changes under `.forgejo/workflows/` or
`.forgejo/ci/` — including those directories' documentation — and the selector's
own contract test always route to the **full** profile. That CI-routing safeguard
is deliberate: do not edit the selector merely to avoid full validation. Mixed or
unclassified changes and unavailable base revisions conservatively run full CI.
Native Arch validation has its own relevant-path push trigger.

Dispatch both `validate-private-source.yml` and `validate-native-arch.yml`
on the exact final candidate revision before merging/releasing. A dispatch of
the former always runs the complete existing integration inventory, root
fixtures, full focused regressions and authenticated source smoke. A main push
also runs full integration. Do not treat a scoped result as full acceptance.
The full inventory is unchanged; tests remain serial within an isolated home
because existing fixtures can share state. No additional runner concurrency is
required by this change.

## Hermetic test environment

Tests must be hermetic against the host that runs them. A suite that passes in
a clean CI container but fails on a developer machine is a host-isolation bug,
not an acceptable environment difference: the same tests must behave the same
way in both places.

- Do not depend on binaries, services, or state that exist only on a particular
  host. CLI-detection code paths (for example AI backend binaries, tailscale,
  netbird, foot, hyprctl, notify-send, lspci, maccel, nvidia-smi) must be
  isolated so a test does not change behavior based on what happens to be
  installed on the runner or developer machine.
- Build a controlled PATH for host-dependent tests: expose the tools the test
  actually needs (for example jq, curl, flock, python3, desktop-file-validate,
  git) and hide or shadow the optional, CLI-detected binaries the test is
  verifying. Hiding a required tool breaks the test; hiding an optional detected
  binary is the point.
- Isolate HOME/XDG state and use deterministic fixtures, bounded process waits,
  and explicit expected outcomes. Do not touch the user's real filesystem,
  packages, display, session, or network services.
- When a test legitimately requires a tool, declare it in the workflow's
  container/package set rather than assuming the host provides it. The
  canonical inventory of what a runner provides lives in the workflow
  definitions under `.forgejo/workflows/`.

Regression example: `tests/test-awtarchy-ai.py` builds a hermetic clean-bin PATH
that symlinks every host executable except the CI-absent, CLI-detected set, so
the suite behaves identically on a developer machine and in CI.

## Expanded validation candidate

The non-root integration inventory ports 149 historical invocations. It is intentionally not a full historical CI replacement yet: root-only installer/battery tests, the two updater migration tests needing an installed aur-scan fixture, historical ShellCheck coverage, and additional independent workflow suites must still be migrated. Native Arch validation uses a separate disposable job container (not nested Docker), parses the same Foot and Sway configurations and generated QML as the old validation workflow, and runs the parser as an unprivileged account. This is not a live compositor session test. No job may access a production Docker socket or become privileged.

## Public distribution

Keep private development history on Forgejo. Do not push or mirror that history to GitHub: previous CI commits include a private server hostname. After all issues are resolved and explicit public synchronization approval, construct a new public commit with the existing verified GitHub main as its sole parent, using the approved Forgejo tree after auditing it for credentials, internal hostnames, private notes and unintended files. Exclude private-only CI configuration from the public export if necessary; retain all public runtime and test files. Do not use a force push, push all branches or tags, or publish a release as part of synchronization. Compare the sanitized tree with the tested candidate and validate it before pushing. If GitHub diverged, stop and reconcile rather than overwriting it. The public commit will have a different SHA from the private commit; record the mapping and use the exact appropriate commit/tag per repository for releases, with identical approved distributable content.
