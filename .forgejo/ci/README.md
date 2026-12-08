# Private Awtarchy CI

Forgejo private workflows live in `.forgejo/workflows`; active validation scripts live in `.forgejo/ci`. Retired GitHub and Gitea workflows remain in Git history only. On the private development repository, the 63 inherited GitHub workflow files were disabled at repository level on 2026-11-28 after enabling Actions. The inherited workflow files are now removed from the candidate tree; historical versions remain in Git history. No automatic release publisher is enabled on Forgejo. Do not restore GitHub workflows on the public distribution branch.

Use the `ci-light` runner only. Forgejo does not enforce workflow `permissions` declarations; the temporary repository-scoped token may have write access. Use trusted private pushes only. Checkout must resolve the exact candidate SHA, credentials must remain scoped to the job, and tests must run without production Docker access or privileged workloads. Scoped development validation covers the relevant regression profile, while full validation is explicitly required before merge/release.

Before enabling another workflow, inspect its event triggers, token exposure, runner label, resource requirements and publication behavior. Before merging or releasing, follow the repository's explicit approval and validation requirements. Do not treat a private CI pass as desktop runtime confirmation.
## Development and full-validation policy

Routine trusted pushes run static contracts and choose a bounded profile from the
complete push diff. Updater/CI changes run focused updater regression checks and
authenticated read-only source verification. Sway-only and Umbriel-only changes
run the corresponding compositor inventory plus shared contracts. Mixed or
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

## Expanded validation candidate

The non-root integration inventory ports 149 historical invocations. It is intentionally not a full historical CI replacement yet: root-only installer/battery tests, the two updater migration tests needing an installed aur-scan fixture, historical ShellCheck coverage, and additional independent workflow suites must still be migrated. Native Arch validation uses a separate disposable job container (not nested Docker), parses the same Foot and Sway configurations and generated QML as the old validation workflow, and runs the parser as an unprivileged account. This is not a live compositor session test. No job may access a production Docker socket or become privileged.

## Public distribution

Keep private development history on Forgejo. Do not push or mirror that history to GitHub: previous CI commits include a private server hostname. After all issues are resolved and explicit public synchronization approval, construct a new public commit with the existing verified GitHub main as its sole parent, using the approved Forgejo tree after auditing it for credentials, internal hostnames, private notes and unintended files. Exclude private-only CI configuration from the public export if necessary; retain all public runtime and test files. Do not use a force push, push all branches or tags, or publish a release as part of synchronization. Compare the sanitized tree with the tested candidate and validate it before pushing. If GitHub diverged, stop and reconcile rather than overwriting it. The public commit will have a different SHA from the private commit; record the mapping and use the exact appropriate commit/tag per repository for releases, with identical approved distributable content.
