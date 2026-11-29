# Private Awtarchy CI

Gitea selects `.gitea/workflows` before `.github/workflows`. On the private development repository, the 63 inherited GitHub workflow files were disabled at repository level on 2026-11-28 after enabling Actions. The inherited workflow files are now removed from the candidate tree; historical versions remain in Git history. No automatic release publisher is enabled on Gitea. Do not restore GitHub workflows on the public distribution branch.

Use the `ci-light` runner only. Checkout must resolve the exact candidate SHA, credentials must remain scoped to the job, and tests must run without production Docker access or privileged workloads. Focused private validation currently covers source retrieval and relevant updater regressions, not the entire historical GitHub CI suite.

Before enabling another workflow, inspect its event triggers, permissions, runner label, resource requirements and publication behavior. Before merging or releasing, follow the repository's explicit approval and validation requirements. Do not treat a private CI pass as desktop runtime confirmation.
## Expanded validation candidate

The non-root integration inventory ports 149 historical invocations. It is intentionally not a full historical CI replacement yet: root-only installer/battery tests, the two updater migration tests needing an installed aur-scan fixture, historical ShellCheck coverage, and additional independent workflow suites must still be migrated. Native Arch validation uses a separate disposable job container (not nested Docker), parses the same Foot and Sway configurations and generated QML as the old validation workflow, and runs the parser as an unprivileged account. This is not a live compositor session test. No job may access a production Docker socket or become privileged.

## Public distribution

Keep private development history on Gitea. Do not push or mirror that history to GitHub: previous CI commits include a private server hostname. After all issues are resolved and explicit public synchronization approval, construct a new public commit with the existing verified GitHub main as its sole parent, using the approved Gitea tree after auditing it for credentials, internal hostnames, private notes and unintended files. Exclude private-only CI configuration from the public export if necessary; retain all public runtime and test files. Do not use a force push, push all branches or tags, or publish a release as part of synchronization. Compare the sanitized tree with the tested candidate and validate it before pushing. If GitHub diverged, stop and reconcile rather than overwriting it. The public commit will have a different SHA from the private commit; record the mapping and use the exact appropriate commit/tag per repository for releases, with identical approved distributable content.

