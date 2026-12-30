# Awtarchy on the AUR

GitHub is the canonical public source, and Forgejo remains the development
source. The optional AUR package is a secondary installation route for the
Awtarchy management application, not a new desktop distribution or a
replacement for the existing full overlay installer. Check the
[AUR listing](https://aur.archlinux.org/packages?K=awtarchy) for availability;
when published, follow [INSTALL.md](../INSTALL.md).

The package exposes the familiar Awtarchy Management menu, using the same
labels and terminal navigation as the full overlay. AUR Security, version
information, package update guidance and Desktop Manager are available without
a desktop overlay; other modules require one. A verified existing installation
opens its full management menu automatically.

## Private package test

On a disposable Arch test system with `base-devel`, from a checkout of this
branch, create a new directory and build as your normal user:

```bash
python3 packaging/aur/prepare-preview.py /tmp/awtarchy-preview
cd /tmp/awtarchy-preview
makepkg --printsrcinfo > .SRCINFO
makepkg --verifysource
makepkg
sudo pacman -U awtarchy-0.0.0.dev1-1-any.pkg.tar.zst
awtarchy-aur --version
awtarchy-aur
```

The preview generator uses a deterministic, versioned local source archive
with an explicit asset allowlist and SHA-256. It rejects real release
versions and existing output directories. Use the actual package filename
from `makepkg --packagelist` if your package compression differs.

The package owns `/usr/bin/awtarchy`, `/usr/bin/awtarchy-aur`,
`/usr/lib/awtarchy/`, the standalone desktop launcher, and its
documentation/license under `/usr/share/`. Installing, upgrading, or
removing the package runs no package install hooks and does not apply
dotfiles, enable services, change repositories, modify privilege policy,
or change desktop settings.

If the overlay is already installed, its user-local command or
`/usr/local/bin/awtarchy` may win PATH resolution. Explicitly use
`awtarchy-aur` or `/usr/bin/awtarchy` for the packaged app.
The primary command is `awtarchy` for either installation; `awtarchy-aur`
is the explicit package entry point when both installations coexist.
Neither installation automatically replaces or migrates the other. The
user-local managed command continues to use its selected GitHub/Forgejo
source and existing self-updater. Launching either package command without
arguments in a terminal opens that existing launcher automatically when the
current user's owned launcher, runtime and configuration revision records are
verified. The interactive `desktop` command similarly opens its compositor
manager (using the compatible `compositor` entrypoint). Partial, symlinked,
untrusted or missing records do not delegate; root and noninteractive launches
cannot hand off. The package never directly executes the managed runtime,
installs the overlay, or runs the Git updater itself.

Explicit package commands such as `--version`, `desktop status`,
`aur-security report` and `self-update` (package update guidance only)
remain package-owned regardless of the existing installation. To open the
package's own menu instead of the existing desktop management menu, run
`awtarchy-aur package-menu`. The package and overlay can be upgraded independently; uninstalling the
package leaves the overlay intact.

## Supported functionality

The main menu retains the managed menu's order, numbering, keyboard and mouse
navigation. The menu headings do not depend on the installation method.
The management title can show a shortcut to either command from Umbriel's
active configuration or an identifiable Hyprland exec binding, including
custom terminal launch commands. It stays plain when a binding cannot be
verified (including opaque Lua callbacks and Sway's unresolved config).
No shortcut is created or changed automatically.
Without a verified overlay, unavailable items explain the missing setup or
unverified records. An explicit package-menu launch with a verified overlay
retains the package's restricted action list; the normal launch hands off to
the full existing menu without a warning.
Desktop Manager replaces the old "Manage compositors" label in
the managed menu; existing compositor actions and CLI commands remain intact.

In standalone mode, Desktop Manager reports distribution/session hints,
compositor and Quickshell executable presence, and whether recognizable
local Awtarchy records exist. It does not start or stop any service, alter
configuration, install a compositor, or claim support based on detection.
The full overlay guide is informational; do not use the full installer to
replace an existing desktop you intend to preserve. Isolated Awtarchy login
sessions on Omarchy, Noctalia and other Arch-based environments are future
work, requiring separate runtime and rollback validation.

The standalone menu also exposes AUR Security. The optional `aur-scanner` AUR
package is needed for local checks, audits and protected AUR installations.
Optional VAUR checks share the existing per-user preference and cache;
enabling them discloses package-name lookups. A protected install offers
the existing preference choice, consults VAUR when enabled, and delegates
to `aur-scan install` only after approval. It requires an interactive
terminal; no raw-helper fallback.

```bash
awtarchy-aur                     # full menu when installed, otherwise package menu
awtarchy-aur package-menu        # explicitly open the package menu
awtarchy-aur desktop status
awtarchy-aur desktop
awtarchy-aur aur-security status
awtarchy-aur aur-security report smtty
awtarchy-aur aur-security install smtty
awtarchy-aur overlay
```

The **Awtarchy (AUR)** application launcher starts a terminal for
the same menu. The overlay option prints the [official installation guide](../INSTALL.md)
without executing installation code. The full installer deliberately remains
a separately authorized operation: it can modify desktop configuration,
packages and services. Do not use a pacman hook to run it.

The standalone application does not install shell wrappers or intercept
normal yay/paru commands. Existing overlay-managed Bash adapters remain
unchanged. Package-owned files must be upgraded with your regular full
system/AUR update; the standalone Git self-updater is unavailable.
`sudo pacman -R awtarchy` removes package-owned files only, not the
existing overlay, personal configuration, or VAUR preferences.

## Before public AUR submission

1. Review the packaged scope, coexistence and clean native install/upgrade/
   remove results. Test on supported Arch and CachyOS systems before making
   a corresponding compatibility claim; other Arch derivatives are not
   yet validated. Verify the proposed package name in the official Arch
   package database and AUR, and the availability of optional dependencies.
2. Obtain approval for the stable v4.8.6 Forgejo and GitHub release
   independently of AUR publication. Verify the exact published public
   tag/commit, approved source snapshot and release metadata. The tag
   archive must come from the canonical public GitHub release, not a
   private snapshot or a moving branch.
3. After publication, download its tag archive and record the verified
   SHA-256. From the reviewed matching source checkout, run:

   ```bash
   python3 packaging/aur/prepare-release.py /tmp/awtarchy-release-recipe \
       --version 4.8.6 --archive /path/to/awtarchy-4.8.6.tar.gz \
       --sha256 VERIFIED_ARCHIVE_SHA256
   cd /tmp/awtarchy-release-recipe
   makepkg --printsrcinfo > .SRCINFO
   makepkg --verifysource
   makepkg
   namcap PKGBUILD awtarchy-4.8.6-1-any.pkg.tar.zst
   ```

   Replace the archive path and digest with the verified values. The
   generator checks the supplied archive digest, release directory,
   safe regular-file payload and exact content of every packaged source
   asset before writing a PKGBUILD with the canonical tag URL. It does not
   fetch, authorize, or publish anything. Native CI uses a synthetic
   release-shaped archive; final validation must use the actual public tag.
4. Confirm the final `.SRCINFO` matches the recipe, test installation
   and removal, inspect the package file list and review namcap warnings.
   Obtain separate explicit AUR publication approval before creating or
   pushing any AUR repository. Do not submit the downloaded source archive,
   binary package, development preview, or private files to the AUR.

Follow the [Arch package guidelines](https://wiki.archlinux.org/title/Arch_package_guidelines)
and [AUR submission guidelines](https://wiki.archlinux.org/title/AUR_submission_guidelines).
