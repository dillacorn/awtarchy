# Updating Awtarchy

Use the installed `awtarchy` maintenance command for normal updates. Do not reclone the repository or rerun the full installer for routine upgrades.

## Update to the latest stable release

```bash
awtarchy update
```

Stable update/reset/review operations target published Awtarchy releases.
From **v4.2.0**, an installed Sway profile with a recorded Awtarchy baseline
is reviewed and updated from the same published release. Personalized Sway
settings, monitor layouts and shell files are preserved. Any unsuccessful
Sway-specific update is reported, and can be retried separately.

Use `awtarchy compositor` to manage Hyprland, Sway and Umbriel (including
optional installation, review and removal of eligible compositor packages). The stable manager uses the exact published
configuration release instead of requiring the old experimental checkout.
There is no preferred compositor. The initial installer currently preselects Hyprland; adding Sway or Umbriel does not remove another compositor.
Umbriel's managed configuration lives at `~/.config/umbriel/awtarchy`; legacy
`awtarchy-trial` files are preserved during the upgrade.

When updating to a release that adopts stable Umbriel, existing Awtarchy-managed installations migrate `umbriel-git` and `xdg-desktop-portal-umbriel-git` to the official Arch Extra packages `umbriel` and `xdg-desktop-portal-umbriel`. Run the interactive update normally. If Umbriel is running, save your work; Awtarchy stages the stable profile and asks you to log out and back in, then repeat the update to finish. Other running Umbriel sessions must be closed first. The two Git package replacements are approved automatically; normal full system upgrade and recovery confirmations remain. Do not uninstall the Git packages separately. Systems without an installed managed Umbriel profile are not migrated.

From **v4.4.5**, normal Umbriel updates three-way merge direct edits to
`~/.config/umbriel/awtarchy/config/config.toml` against a trusted stock baseline.
You can continue editing that file; no separate custom configuration is required.
Monitor profiles and display-editor settings remain separately preserved. The
updater can recover known historical configurations with independently verified
personal edits. If the old baseline cannot be established or changes overlap,
the Umbriel update stops before replacing its configuration or shell files;
review the reported conflict manually. The original file is backed up before a
successful replacement. `awtarchy version` reports Umbriel-specific update state
separately from the overall configuration release.

### Migrating an existing Sway trial

The older trial launcher blocks ordinary stable updates until it is refreshed.
From the trial installation, run `awtarchy self-update` and then
`awtarchy update` to adopt v4.2.0. Awtarchy preserves the recorded Sway
baseline and your personal display settings. Do not delete the old checkout
or rerun the full installer as an upgrade shortcut.

The maintenance command/runtime itself can refresh from `main` independently so updater-only fixes do not require a new configuration release. Changes to release-managed configuration are available to normal stable updates only after a new published stable release includes them; editing release notes does not change the configuration payload users receive. Optional package choices remain separate.

When a Hyprland package upgrade is detected after you approve the config update, Awtarchy offers a **separate, optional full system upgrade** before changing managed files. It never installs Hyprland alone or upgrades the system without an interactive yes/no response. This uses Awtarchy's existing NVIDIA/kernel rollback safeguards, but a managed-config rollback does not reverse a system package upgrade. For a fresh, read-only upgrade check, install `pacman-contrib` (which provides `checkupdates`); otherwise Awtarchy consults the local pacman database, which might be stale. On Arch and CachyOS, use full system upgrades instead of partial package upgrades.

If Hyprland's installed version differs from the running session after the package upgrade, Awtarchy leaves managed config files untouched and stops that update safely. If the **currently installed Hyprland Lua config contains the one-time resume hook**, Awtarchy records the previously approved stable release and, after you log out and log back in, opens Foot once with the normal interactive config review. It never auto-approves the update or installs packages silently. You may decline the review without an automatic retry on subsequent logins. If the resume hook is missing (for example, on an older immutable release or in a locally preserved customized Lua file), **log out, log back in, and run `awtarchy update` manually**. This avoids Hyprland's automatic Lua-config reload in an older session. A full reboot may be needed separately for kernel or graphics-driver changes. Genuine Hyprland configuration errors still trigger managed-file rollback; restarting cannot fix invalid configuration.

When updating from a live managed desktop using a source with live-preview support, choose preserve or clean-slate first. The active compositor configuration is applied, Quickshell is restarted, and the updated desktop can be inspected before keeping or rolling back managed files. Inactive profiles are updated separately after acceptance. Rollback does not undo package upgrades or arbitrary application state.

## Review changes before applying them

```bash
awtarchy review
```

This previews release-managed configuration differences without applying the update.

Awtarchy intentionally distinguishes user-owned files/state from release-managed files. Normal updates preserve selected user configuration such as `hyprland.lua` according to the current updater policy and create backup files when managed local edits are overwritten.

## Reset managed configuration

```bash
awtarchy reset
```

Use reset when you intentionally want Awtarchy-managed configuration returned to the published release defaults. Review the updater prompts and backups rather than treating reset as a generic system wipe.

On reset-capable releases, Sway and Umbriel also preview and restore their
private managed main configuration, scripts, assets and Quickshell code.
Direct edits to those files (including inline monitor rules) are backed up
and replaced by release defaults. Separately saved display/workspace
profiles, theme/preferences, custom native entrypoints and unknown files
remain protected. Ordinary `awtarchy update` continues to preserve personal
edits. Older releases without optional-compositor reset support refuse this
combined reset before applying primary managed-file changes.

## Check installed/update state

```bash
awtarchy version
```

Awtarchy tracks maintenance-command/runtime state separately from managed configuration release state. The version output also shows Git-testing state when active.

## Test unreleased work

```bash
awtarchy git
```

`awtarchy git` is the explicit Git-testing path for an unreleased remote branch or exact branch commit. Git-testing remains separate from stable published release state; a repository branch is not treated as a stable release tag.

Use `awtarchy update` to return from Git-testing to the normal stable release path.
When the maintenance command itself was installed from a named non-main checkout,
its command-version state retains that branch on ordinary `awtarchy` menu entry.
This is separate from the managed-config Git-testing state. Explicit stable
refresh, update, reset and review retain the normal main/release behavior.

## Awtarchy Management desktop access

Press `SUPER+SHIFT+A` (VM mode: `SUPER+ALT+SHIFT+A`), use the terminal
icon in Quick Settings, or select **Awtarchy Management** in the application
launcher. Each opens a new centered Foot terminal; none toggles an existing
window closed. Running `awtarchy` in your terminal remains unchanged.

Management opens at login by default. Change **Management on login** in its
menu, or run `awtarchy autostart disable` / `awtarchy autostart enable`.
Login startup displays the menu without automatic update checks, mirror repairs
or managed-file changes. Help retains its separate **Tips on Login** preference.

## Kernel Management

Open `awtarchy` → **Kernel Management**, or run `awtarchy kernels`.
Use `awtarchy kernels status` for read-only running/installed kernel and bootloader information.

- Arch Linux: Arch, Arch LTS, CachyOS and CachyOS EACv2.
- CachyOS: CachyOS and CachyOS EACv2.

The menu explains required manual steps before installation and after the package
transaction. It performs a full pacman upgrade with matching ordinary-kernel
headers and supported existing NVIDIA module families, not a partial upgrade.
Existing kernels are not removal targets. Package hooks may regenerate or reorder
boot entries. Awtarchy identifies the current bootloader where runtime evidence
is available, recognizes the existing Limine and systemd-boot-manager tools and
common GRUB regeneration hooks, and checks conventional kernel/EFI path
references after ordinary installation. It leaves existing boot automation in
charge and provides specific manual guidance if a reference cannot be confirmed.
rEFInd, custom paths, unreadable partitions and ambiguous loaders require
manual review. A matching reference does not prove bootability: verify the active
boot menu, initramfs, fallback entry and signatures before rebooting.
Unknown or incompatible module plans stop without installing.

On Arch, [configure CachyOS repositories](https://wiki.cachyos.org/features/optimized_repos/)
explicitly if needed; this may affect other packages. Awtarchy does not enroll
repository keys or add repositories automatically.

EACv2 uses the official [CachyOS setup guide](https://wiki.cachyos.org/configuration/easy_anti_cheat/)
and packaged `eac-setup`, with separate approval before it changes boot trust.
A short read-only preflight reports UEFI, TPM 2.0, IOMMU firmware-table
presence, detected bootloader and readable Secure Boot/Setup Mode state.
It lists actionable blockers before offering any package changes, with CPU-vendor
specific TPM/IOMMU guidance and example Gigabyte/AORUS AMD firmware terminology
where detected. Missing TPM/IOMMU requirements get only the relevant numbered
firmware steps, including Security Device Support when TPM is missing, followed
by save and reboot. Firmware menu names vary by model and revision; do not clear
or switch a provisioned TPM without checking recovery keys. The official tool
remains authoritative for the remaining setup and firmware requirements.
Keep recovery keys and a normal fallback boot available.
The signed kernel does not support ordinary DKMS modules. No EAC headers are
installed by the helper. GRUB support is experimental; encrypted GRUB /boot
and Steam Deck are unsupported upstream. Do not re-sign vendor-signed images.
After setup, follow its firmware instructions and reboot your normal kernel.
Awtarchy opens an independent floating continuation terminal at login for
initial setup started through Kernel Management: enable Secure Boot, approve a
one-time EAC boot, then approve official verification. Once the EAC kernel
is reached, ordinary kernel logins are quiet, including after package updates.
On EAC boots, completed checks (including warning-only outcomes) are remembered
locally; changed signed packages or boot parameters require verification again.
Warnings are not a clean pass or a guarantee of game compatibility. Failed
checks remain retryable on EAC. Declining postpones the current step; no
automatic sudo or reboot occurs. The Management login preference is independent.
Manual continuation/reverification is available through `awtarchy eac-continue`; the official
fallback commands remain `sudo eac-setup boot` and `sudo eac-status`.
A successful package transaction is not evidence of a bootable or EAC-ready
system. Arch use of the CachyOS-specific setup tool is not upstream-validated.

## Libinput / Maccel Manager

Open `awtarchy` → **Libinput / Maccel Manager**, or run `awtarchy mouse`.
The manager displays the running kernel, Maccel module state, and live mouse
settings for Hyprland, Umbriel or Sway. `awtarchy mouse status` is read-only.

Convert a current or saved Maccel profile (or enter settings manually).
Choose the installed compositors and approve the native profile; no copying
or manual config editing is needed. Exact changes are available on request.
Original files are backed up before changes; rejected validation or live
readback rolls back the manager's edits. Native flat/adaptive speed editing
is also available.

- Hyprland and Umbriel support sampled native acceleration curves.
- Sway supports flat/adaptive speed only; custom curves are skipped.
- Curves approximate Maccel's scalar movement; Y/X ratio, rotation and
  unbounded acceleration cannot be reproduced safely. Raw-input games may
  ignore compositor acceleration.
- At login and when opening the manager, Maccel-loaded sessions select flat
  input at zero speed (Hyprland also uses its raw-input baseline). Sessions
  without Maccel restore the last saved native profile, including on EACv2.
  Profiles are saved per compositor; recognizable manual edits are retained.
  Only the managed mouse fields are switched, not packages or kernel modules.
  If a runtime or device-specific override prevents verification, the manager
  reports the problem. Loading/unloading Maccel mid-session requires reopening
  the manager or logging in again.

## Optional private development source

GitHub remains the default for every installation, including installations with
saved private credentials. No private account or service is required. Configure an
independently hosted private Forgejo repository with the same project identity, then
choose the **Update source (GitHub/Forgejo)** row in the Awtarchy maintenance menu
or use `awtarchy source select forgejo` / `awtarchy source select github`.
The per-user selection persists across launches and is not part of managed dotfiles.
The selected provider supplies the maintenance command's main branch and the
published stable releases used by ordinary maintenance operations.

After installing the source-aware maintenance command from a trusted checkout:

```bash
awtarchy source forgejo https://forgejo.example.net YOUR_FORGEJO_USERNAME
awtarchy source status
awtarchy version
```

Enter a dedicated, read-only repository access token at the terminal prompt.
The token is stored unencrypted in an owner-only 0600 file at
`~/.local/state/awtarchy/private-update-source.json`, outside managed desktop
configuration. Do not share the file, add it to Git, or use an admin/write
token. The updater verifies the selected HTTPS origin and repository and does
not fall back to GitHub on private-source failures.

Use the explicit Forgejo prefix to make the intended provider visible:

```bash
awtarchy forgejo update
awtarchy forgejo git review --branch main
awtarchy forgejo git update --branch main
```

`awtarchy forgejo` also supports `reset`, `git reset`, and `self-update`.
These commands require configured private credentials and refuse public fallback.
An explicit `awtarchy github` or `awtarchy forgejo` prefix overrides the saved
selection for one invocation. Only the `forgejo` private-source command is
supported. Existing saved preferences and credentials remain readable; the
configured HTTPS origin determines the server. A provider change retains credentials and is
blocked while an update, compositor operation, or Git-testing recovery is pending.
With private credentials configured, updater refresh and branch runtime selection
reject older code that might silently select the private provider from the credential file.
Use a compatible revision or the trusted-checkout bootstrap below before main
is updated. Normal update notifications refer to GitHub. Deferred updates resume
with their original provider; ambiguous old markers require manual continuation.

The maintenance command tracks the selected origin's main branch; stable
updates require published non-draft, non-prerelease version tags. Git testing
requires a branch and exact commit with private-source-aware runtime support.
Tags alone are not releases. Do not publish a new release merely to test a branch.

To refresh an already installed command from a trusted development checkout,
run its `awtarchy-install.sh` without --reinstall. This does not perform a
full desktop reinstall. Until private-source support has been merged to the
selected main, the self-updater deliberately refuses to downgrade to an older
launcher. For a source-aware development checkout only, the existing
AWTARCHY_SKIP_UPDATE_CHECK=1 override allows explicit Git testing without
refreshing main. Do not use this override for ordinary stable maintenance.

Private Forgejo is the development source of truth; public releases may later
be published from the identical approved commit and tag on GitHub. Publication
requires explicit release approval. To return to GitHub, select it in the menu or
run `awtarchy source select github`; credentials remain available for later use.
Only to remove credentials, finish pending updates and leave active Git testing,
then run `awtarchy source github`. If GitHub main predates the source selector,
switching to it may install the older menu. To recover the selector while the
repositories differ, run `awtarchy forgejo self-update`, then
`awtarchy source select forgejo` before opening the menu. The existing named
development-command pin still takes precedence over automatic main refresh; use
the explicit Refresh updater action to leave that pin.

## Other maintenance commands

```text
awtarchy clean-backups   Review and clean Awtarchy backup files
awtarchy help            Show the full command list
```

The backup cleaner recognizes both historical `.backup` / `.backup.YYYYMMDD-HHMMSS` files and Sway/Umbriel's `.backup-YYYYMMDD-HHMMSS-ffffff` files in their managed configuration trees. It also lists top-level backup files in `~/.local/state/awtarchy`, but never recursively scans that state directory. Active baselines, transaction journals, test snapshots, legacy profile directories and ordinary configuration files are not cleanup targets. Use `awtarchy clean-backups --dry-run` to review matches; the interactive cleaner retains its KEEP and delete confirmation controls.

For a fresh machine or intentional full reinstall, use [INSTALL.md](INSTALL.md).
