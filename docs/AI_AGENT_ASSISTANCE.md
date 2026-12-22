# AI-assisted Awtarchy maintenance

Awtarchy is designed to be worked on and customized safely with help from a
local AI agent — any model, any tool, or a human following the same steps.
This guide explains how to get reliable assistance without losing control of
your system. It is deliberately tool-agnostic: nothing here requires a
particular AI product, a cloud service, or a development checkout.

## Principles

- **Local-first and optional.** Awtarchy runs entirely on your machine and
  collects no telemetry. Local AI is an optional aid, not a dependency. You
  are never required to use an AI service, and no external AI service is
  needed to install, update, customize or troubleshoot Awtarchy.
- **You stay in control.** Control means the scope and the publication
  decisions, not a checkpoint on every step. Within an explicitly requested
  scope, an agent should carry the work through investigation, implementation
  and validation autonomously; it should not pause for routine re-approval.
  What you decide is what gets changed and what gets published. Hold any AI
  assistant to the same standard: no surprise or unrequested changes, no silent
  privilege escalation, no unpublished "helpful" extras.
- **Generated is not correct.** AI-written changes are reviewed and validated
  like any other change. Never apply a suggested edit, script or configuration
  because it "looks right" — verify it against the steps below.
- **Preserve what is yours.** Awtarchy deliberately protects your personal
  configuration across updates. Assistants must respect that boundary rather
  than working around it.

## Understand your system first

Before changing anything, know which kind of state you are looking at.

**Installed system vs. repository source.** The files an AI agent edits in a
development checkout are *source*. What your desktop actually runs is the
*installed* copy under your home directory. They can differ:

- Installed configuration lives under `~/.config/` (for example
  `~/.config/hypr/`, `~/.config/sway/`, `~/.config/umbriel/`,
  `~/.config/quickshell/`, and shared helpers under `~/.config/awtarchy/`).
- Installed maintenance state lives under `~/.local/state/awtarchy/`
  (command/runtime version, managed-configuration version, optional Git-testing
  record, and updater baselines). These are separate concepts; an assistant
  should not assume they are one "version".
- An assistant reasoning only from a repository checkout is not reasoning about
  your live system. Ask it to inspect installed state when the question is
  about what actually happens on your desktop.

**Managed vs. user-owned files.** Awtarchy manages a baseline of configuration
but treats your edits as yours:

- *Managed* files are delivered from published releases and refreshed by
  `awtarchy update`.
- *User-owned* files are your personalizations. Preserve-mode updates keep
  them in place (never silently overwritten), and core compositor configs use
  verified merges so direct customization survives. Some files are explicitly
  never release-managed (for example the Yazi `custom.lua` starter and your
  `~/.config/yazi/custom/*.lua` modules).
- An assistant must not delete, reset or overwrite user-owned state to "fix"
  something. If a change would touch personal configuration, stop and confirm.

## Find the right documentation

Start with the canonical guides, then go deeper only as needed:

- `INSTALL.md` — fresh installation and supported bases.
- `UPDATING.md` — stable updates, review/reset, Git-testing, backups, and
  optional private update sources. This is the primary reference for update,
  recovery and backup behavior.
- `docs/AI_MANAGEMENT.md` — optional local inference, coding clients and
  scoped MCP.
- `docs/theme-engine-development.md`, `docs/COMPOSITOR_SCRIPT_LAYOUT.md`,
  `docs/cachyos-compatibility.md` — subsystem references.
- `compositors/COMPOSITOR_PARITY.md` — behavior parity across Hyprland, Sway
  and Umbriel.

Run `awtarchy help` for the full command list, or `awtarchy` with no arguments
for the interactive maintenance menu (also opened with **Super+Shift+A**, or
**Super+Alt+Shift+A** in VM mode).

## Customize safely

Awtarchy's configuration is meant to be edited directly. A safe loop for any
assistant or human:

1. **Identify the exact target file** under `~/.config/` and confirm whether it
   is managed or user-owned. Prefer editing the native config (for example
   `hyprland.lua`, or the Sway/Umbriel native profiles) over scripting around
   it.
2. **Make a small, scoped change.** Avoid opportunistic cleanup unrelated to
   the goal.
3. **Validate before relying on it.** Reload or restart the relevant component
   and confirm the behavior you intended. Static inspection is not proof that
   a compositor, shell or helper behaves correctly at runtime.
4. **Keep personalization update-safe.** If a managed file is involved, expect
   preserve mode to merge rather than overwrite; do not defeat that protection.
   If you want a change to reach other users through normal updates, it has to
   become part of a release — an assistant cannot "post-release patch" managed
   configuration by editing notes or local files.

## Troubleshoot and recover

- `awtarchy troubleshoot` — guided diagnostics for common problems.
- `awtarchy review` — a **non-mutating** preview of what an update would
  change. Use it before `awtarchy update` to see the plan, including any
  manual-merge warnings for personalized files.
- `awtarchy update` — apply the stable update. `awtarchy reset` performs an
  explicit clean reset of managed configuration (preview and approve first).
- `awtarchy version` / `awtarchy check-update` — report installed and
  available versions.
- Backups and recovery are documented in `UPDATING.md`. Before any reset or
  large change, confirm backups exist and understand the rollback path.

When an assistant proposes a fix, ask for the evidence: the exact file it
changed, how it validated the result, and how to recover if it is wrong.

## Working with an AI agent

Whether you use a local model directly or another tool, the reliable pattern is
the same:

- **Scope the task.** One clear goal beats "improve my desktop." State the
  exact file, behavior and constraint.
- **Match the action to the request.** A question, diagnosis, review or
  explanation request is read-only: the agent investigates and explains, and
  its diagnosis stays a hypothesis until verified. An explicit request to
  change, fix, add or update authorizes the agent to implement, validate and
  iterate autonomously within that scope — it should not stop for a separate
  approval checkpoint before editing or testing. Keep investigation read-only
  when that is what you asked for, and let an authorized change proceed all the
  way through validation without unnecessary intervention.
- **Demand evidence.** A passing static check is not runtime proof. For
  compositor, hardware, suspend or display behavior, require real validation or
  clearly label it unverified.
- **Respect authorization at the publication boundary.** An authorized change
  is the agent's to complete, including the fixes and validation needed to make
  it work. Publication is the checkpoint: merging, tagging, releasing or pushing
  to a public destination needs your explicit, version-specific approval, and
  generic "looks good" is not approval to publish.
- **No standing permissions.** Do not let an agent keep broad write access,
  install background services, or modify your own agent settings automatically.
  Awtarchy adds no mandatory AI dependency, daemon, or cloud requirement to
  support any of this.

## Optional local AI in Awtarchy

Awtarchy ships *optional* local-AI tooling for users who want it:
`awtarchy ai` manages local inference backends, coding clients, models and
scoped features. It is entirely optional and independent of this guide's
general safety advice. If you use it, `docs/AI_MANAGEMENT.md` is the reference,
and `awtarchy ai status` / `awtarchy ai doctor` report health. Nothing in
Awtarchy requires you to run a local model, and nothing here makes an external
AI service mandatory.

## Safety boundaries

Do not let any assistant — human or AI — do the following without your
explicit, informed consent:

- Delete or reset user-owned configuration, backups, or state.
- Broaden privilege (sudo, setuid, PolicyKit, fan/GPU writes) beyond what the
  documented, restricted helpers already do.
- Weaken, disable or bypass tests, validation or release gates to make a change
  appear to pass.
- Publish, merge, tag, or push to a public destination.
- Expose secrets, tokens or credentials in logs, commits or responses.

These boundaries protect your system and match the safeguards Awtarchy itself
enforces. An assistant that respects them is being helpful, not restricted.