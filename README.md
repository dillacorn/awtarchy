# `awtarchy-shell`

#### [Install](INSTALL.md) · [Update](UPDATING.md) · [Releases](https://github.com/dillacorn/awtarchy/releases)

pronounced: **aw-tar-chee**

**Awtarchy** is a lightweight desktop overlay for **Arch Linux and CachyOS**, with **Umbriel, Sway, or Hyprland** and Quickshell. It is not a distribution; start with a supported base system. Intended for users comfortable with Arch Linux and the terminal.

> **Development note:** A personal passion project maintained in my spare time. I use LLMs to assist development; changes are reviewed and tested before release.

**Click the image to see more previews.**

[![overview](previews/overview.png)](previews.md)

## Installation

- Full desktop overlay: [Installation guide](INSTALL.md).
- Standalone management app: [awtarchy on the AUR](https://aur.archlinux.org/packages/awtarchy).

```bash
aur-scan install awtarchy  # if aur-scanner is installed
# or
yay -S awtarchy
# or
paru -S awtarchy
```

Run `awtarchy` for the management menu. The package offers AUR Security and read-only Desktop Manager without applying dotfiles. Use `awtarchy-aur` to explicitly launch the packaged app alongside an existing overlay.

## System overview

| Component | Details |
| --- | --- |
| Base | [Arch Linux](https://archlinux.org/) (recommended) or [CachyOS](https://cachyos.org/) |
| Installation | [archinstall](https://github.com/archlinux/archinstall) (Minimal), manual Arch installation, or CachyOS installation |
| Filesystems | [ext4](https://man.archlinux.org/man/ext4.5.en), [Btrfs](https://wiki.archlinux.org/title/Btrfs) |
| Repositories | core, extra, multilib, [AUR](https://aur.archlinux.org/), [Flathub](https://flathub.org/) |
| Compositors | [Umbriel](https://github.com/noctalia-dev/umbriel), [Sway](https://github.com/swaywm/sway), [Hyprland](https://github.com/hyprwm/Hyprland) |
| Shell / terminal | [Quickshell](https://github.com/quickshell-mirror/quickshell) ([config](config/quickshell/awtarchy)), [Foot](https://codeberg.org/dnkl/foot) |
| Bootloader | [systemd-boot](https://man.archlinux.org/man/systemd-boot.7), [Limine](https://github.com/limine-bootloader/limine) |
| Kernel | [Linux](https://archlinux.org/packages/core/x86_64/linux/), [Linux LTS](https://archlinux.org/packages/core/x86_64/linux-lts/), [CachyOS kernel](https://github.com/CachyOS/linux-cachyos) |

## AUR Security

In Awtarchy's managed Bash shell, `yay -S package` and `paru -S package` use [aur-scanner](https://github.com/KiefStudioMA/ks-aur-scanner) for AUR builds. Outside that shell or with direct helper binaries, scanning is not automatic; review the PKGBUILD. You can also use `aur-scan install package` and `aur-scan -h`.

Optional [VAUR](https://vaur.butterfly.so/packages) advisories use package-name lookups and supplement local scanning, not replace it. Neither is a guarantee of safety. Manage VAUR in **AUR Security**.

## Documentation

- [INSTALL.md](INSTALL.md) — fresh installation.
- [UPDATING.md](UPDATING.md) — updates, recovery and optional private Forgejo sources.
- [AUR_PACKAGING.md](docs/AUR_PACKAGING.md) — standalone package.
- [YAZI_CUSTOMIZATION.md](YAZI_CUSTOMIZATION.md) — Yazi configuration.
- [AI_MANAGEMENT.md](docs/AI_MANAGEMENT.md) — local AI and coding tools.
- [AI_AGENT_ASSISTANCE.md](docs/AI_AGENT_ASSISTANCE.md) — safe AI-assisted maintenance.
- [cachyos-compatibility.md](docs/cachyos-compatibility.md) — compatibility.
- [optional_packages.md](extra_notes/optional_packages.md) — optional applications.
- [Steam_Launch_Options_Wayland_Hyprland.md](extra_notes/Steam_Launch_Options_Wayland_Hyprland.md) — gaming and mouse curves.

## Wallpapers and browser notes

- [Wallhaven](https://wallhaven.cc/) · [Awtarchy Geology](awtarchy_geology.png) · [Awtarchy Space](awtarchy_space.png)
- [firefox.md](browser_notes/firefox.md) — Firefox + Betterfox
- [brave.md](browser_notes/brave.md) — Brave
- [mullvad.md](browser_notes/mullvad.md) — Mullvad

## License and privacy

Awtarchy-authored code and configuration is [MIT licensed](LICENSE) unless otherwise noted. Third-party material retains its original licensing; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Awtarchy is a general-purpose open-source utility that runs locally. See [PRIVACY.md](PRIVACY.md) for local diagnostics and network access. Users are responsible for complying with applicable laws.

## Donate

Built and maintained out of passion. Always FOSS. Donations appreciated.
[Donate via PayPal](https://www.paypal.com/donate/?business=XSNV4QP8JFY9Y&no_recurring=0&item_name=Built+and+maintained+out+of+passion.+Always+FOSS.+Donations+appreciated.+%28smtty%2C+MicLockTray%2C+awtarchy%29&currency_code=USD)
