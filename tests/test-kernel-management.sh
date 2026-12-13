#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
reconciler="$root/local/share/awtarchy/awtarchy-package-reconcile.sh"
launcher="$root/local/bin/awtarchy"
bash -n "$reconciler"
bash -n "$launcher"
source <(sed -n '/^# Kernel management uses normal package hooks/,/^if \[\[ -n "\$KERNEL_ACTION" \]\]; then/{ /^if \[\[ -n "\$KERNEL_ACTION" \]\]; then/d; p; }' "$reconciler")
warn() { printf '%s\n' "$*" >&2; }
log() { printf '%s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }
fail() { printf 'FAIL: %s\n' "$*" >&2; return 1; }
kernel_target_allowed arch linux
kernel_target_allowed arch linux-lts
kernel_target_allowed arch linux-cachyos
kernel_target_allowed arch linux-cachyos-eac
kernel_target_allowed cachyos linux-cachyos
kernel_target_allowed cachyos linux-cachyos-eac
! kernel_target_allowed cachyos linux
! kernel_target_allowed cachyos linux-lts
! kernel_target_allowed unknown linux
! kernel_target_allowed arch --noconfirm

pacman() {
  [[ "$1" == -Si ]] || return 99
  case "$2" in
    core/linux*) printf 'Repository : core\n' ;;
    linux-cachyos*|cachyos-settings) printf 'Repository : cachyos-v3\n' ;;
    nvidia-open*) printf 'Repository : extra\n' ;;
    *) return 1 ;;
  esac
}
[[ "$(kernel_repo_target linux)" == core/linux ]]
[[ "$(kernel_repo_target linux-cachyos-eac)" == cachyos-v3/linux-cachyos-eac ]]
! kernel_repo_target arbitrary-package
[[ "$(kernel_normal_module_plan linux-cachyos $'nvidia-utils\nnvidia-open')" == linux-cachyos-nvidia-open ]]
[[ "$(kernel_normal_module_plan linux-lts $'nvidia-utils\nnvidia-open')" == nvidia-open-lts ]]
[[ -z "$(kernel_normal_module_plan linux $'nvidia-utils\nnvidia-open-dkms\nlinux-cachyos-eac-nvidia-open')" ]]
! kernel_normal_module_plan linux $'nvidia-open\nnvidia-dkms'
! kernel_normal_module_plan linux $'linux-cachyos-zfs'
! kernel_normal_module_plan linux $'nvidia-utils'
# Parse the actual bootctl/efibootmgr and reference helpers without probing
# the runner's own boot partitions. Installed packages are not boot evidence.
product="$(kernel_bootloader_product <<'STATUS'
System:
     Firmware: UEFI
Current Boot Loader:
      Product: Limine 10.0
Random Seed:
      Product: systemd-boot 259
STATUS
)"
[[ "$product" == "Limine 10.0" ]]
[[ "$(kernel_bootloader_kind "$product")" == limine ]]
[[ "$(kernel_bootloader_kind 'systemd-boot 259')" == systemd-boot ]]
[[ "$(kernel_bootloader_kind 'GRUB 2.14')" == grub ]]
[[ "$(kernel_bootloader_kind 'rEFInd 0.14')" == refind ]]
[[ "$(kernel_bootloader_firmware_path <<'EFI'
BootCurrent: 0002
Boot0001* Other HD(1,GPT,x)/File(\EFI\systemd\systemd-bootx64.efi)
Boot0002* Linux HD(1,GPT,x)/File(\EFI\limine\limine.efi)
EFI
)" == '\efi\limine\limine.efi' ]]
[[ "$(kernel_bootloader_firmware_path <<'EFI'
BootCurrent: 0002
Boot0002* Linux HD(1,GPT,x)/\EFI\limine\limine_x64.efi
EFI
)" == '\efi\limine\limine_x64.efi' ]]
(
  have() { [[ "$1" == bootctl || "$1" == efibootmgr ]]; }
  timeout() {
    case "$2" in
      bootctl) printf 'Current Boot Loader:\n      Product: %s\n' "$MOCK_PRODUCT" ;;
      efibootmgr) printf '%s\n' 'BootCurrent: 0001' 'Boot0001* GRUB HD(1,GPT,x)/File(\EFI\grub\grubx64.efi)' ;;
      *) return 1 ;;
    esac
  }
  MOCK_PRODUCT='Limine 10.0'
  [[ "$(kernel_bootloader_probe)" == limine:interface ]]
  MOCK_PRODUCT='systemd-boot 259'
  [[ "$(kernel_bootloader_probe)" == systemd-boot:interface ]]
  MOCK_PRODUCT='systemd-stub 259'
  [[ "$(kernel_bootloader_probe)" == unknown:unverified ]]
  MOCK_PRODUCT='n/a'
  [[ "$(kernel_bootloader_probe)" == grub:firmware ]]
  have() { return 1; }
  [[ "$(kernel_bootloader_probe)" == unknown:unverified ]]
)
kernel_boot_reference_matches linux '' < <(kernel_boot_reference_paths limine <<'LIMINE'
/linux
    kernel_path: boot():/vmlinuz-linux#abcdef
LIMINE
)
if kernel_boot_reference_matches linux '' < <(kernel_boot_reference_paths limine <<'LIMINE'
/linux
    # kernel_path: boot():/vmlinuz-linux
    kernel_path: boot():/vmlinuz-linux-lts
    module_path: boot():/vmlinuz-linux
LIMINE
); then fail "non-target Limine reference accepted"; fi
kernel_boot_reference_matches linux-cachyos '' < <(kernel_boot_reference_paths limine <<'LIMINE'
/linux-cachyos
    kernel_path: boot():/machine-id/linux-cachyos/vmlinuz#abcdef
LIMINE
)
if kernel_boot_reference_matches linux '' < <(kernel_boot_reference_paths systemd-boot <<'BLS'
        linux: /boot/vmlinuz-linux (No such file or directory)
BLS
); then fail "missing systemd-boot image accepted"; fi
kernel_boot_reference_matches linux-lts '6.18.1-1-lts' < <(kernel_boot_reference_paths systemd-boot <<'BLS'
        linux: /boot/token/6.18.1-1-lts/linux
BLS
)
kernel_boot_reference_matches linux '' < <(kernel_boot_reference_paths grub <<'GRUB'
    linux /vmlinuz-linux root=UUID=test
GRUB
)
if kernel_boot_reference_matches linux '' < <(kernel_boot_reference_paths grub <<'GRUB'
    linux /vmlinuz-linux-cachyos root=UUID=test
    initrd /vmlinuz-linux
GRUB
); then fail "non-target GRUB reference accepted"; fi
(
  kernel_bootloader_probe() { printf '%s\n' limine:interface; }
  have() { [[ "$1" == limine-entry-tool ]]; }
  kernel_boot_reference_report() { return 0; }
  output="$(kernel_boot_report after linux-cachyos limine-mkinitcpio-hook)"
  grep -Fq 'existing hooks should generate entries' <<<"$output"
  grep -Fq 'regenerate only if the actual entry or referenced files fail verification' <<<"$output"
  kernel_boot_reference_report() { return 1; }
  output="$(kernel_boot_report after linux-cachyos limine-mkinitcpio-hook)"
  grep -Fq 'No matching boot entry reference was verified' <<<"$output"
  output="$(kernel_boot_report before linux-cachyos-eac limine-mkinitcpio-hook)"
  grep -Fq 'official EAC setup owns' <<<"$output"
  if grep -Fq 'sudo limine-mkinitcpio' <<<"$output"; then fail "ordinary regeneration recommended for EAC"; fi
  kernel_bootloader_probe() { printf '%s\n' systemd-boot:interface; }
  have() { [[ "$1" == sdboot-manage ]]; }
  output="$(kernel_boot_report before linux-cachyos systemd-boot-manager)"
  grep -Fq 'CachyOS systemd-boot-manager detected' <<<"$output"
  have() { [[ "$1" == kernel-install ]]; }
  output="$(kernel_boot_report before linux '')"
  grep -Fq 'does not establish automatic deployment' <<<"$output"
  kernel_bootloader_probe() { printf '%s\n' grub:firmware; }
  kernel_boot_grub_hook_present() { return 0; }
  output="$(kernel_boot_report before linux grub)"
  grep -Fq 'chainloading may differ' <<<"$output"
  grep -Fq 'GRUB regeneration hook was found' <<<"$output"
  kernel_bootloader_probe() { printf '%s\n' refind:interface; }
  output="$(kernel_boot_report after linux refind)"
  grep -Fq 'static entry files are not required' <<<"$output"
  kernel_bootloader_probe() { printf '%s\n' unknown:unverified; }
  output="$(kernel_boot_report before linux-cachyos limine-mkinitcpio-hook)"
  grep -Fq 'Active bootloader could not be identified' <<<"$output"
  if grep -Fq 'existing hooks should generate entries' <<<"$output"; then fail "installed package treated as active bootloader"; fi
)
# Exercise real read-only preflight on synthetic kernel interfaces. No
# host firmware access, package mutation or privileged command is needed.
(
  tmp="$(mktemp -d)"
  trap 'rm -rf -- "$tmp"' EXIT
  sys="$tmp/sys"
  cmdline="$tmp/cmdline"
  cpuinfo="$tmp/cpuinfo"
  printf 'vendor_id : AuthenticAMD\n' >"$cpuinfo"
  mkdir -p "$sys/firmware/efi/efivars" "$sys/firmware/acpi/tables" "$sys/class/tpm/tpm0" "$sys/class/dmi/id"
  printf 'root=normal\n' >"$cmdline"
  printf 'Desktop\n' >"$sys/class/dmi/id/product_name"
  printf 'Gigabyte Technology Co., Ltd.\n' >"$sys/class/dmi/id/board_vendor"
  kernel_bootloader_probe() { printf '%s\n' systemd-boot:interface; }
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "missing TPM and IOMMU accepted"; fi
  grep -Fxq 'Firmware changes required:' <<<"$output"
  grep -Fxq '  1. TPM: Enable ASP fTPM (or AMD CPU fTPM) under Trusted Platform Module.' <<<"$output"
  grep -Fxq '  2. Trusted Computing: Enable Security Device Support, if available.' <<<"$output"
  grep -Fxq '  3. IOMMU: Enable IOMMU / AMD-Vi.' <<<"$output"
  grep -Fxq '  4. Save firmware settings and reboot.' <<<"$output"
  grep -Fq 'No installation attempted' <<<"$output"
  grep -Fq 'Use dTPM only with a physical TPM module' <<<"$output"
  grep -Fq 'Do not clear or switch an existing TPM without checking recovery keys' <<<"$output"
  grep -Fq 'https://wiki.cachyos.org/configuration/easy_anti_cheat/#setup-with-eac-setup' <<<"$output"
  printf '2\n' >"$sys/class/tpm/tpm0/tpm_version_major"
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "missing IOMMU accepted"; fi
  grep -Fxq '  1. IOMMU: Enable IOMMU / AMD-Vi.' <<<"$output"
  grep -Fxq '  2. Save firmware settings and reboot.' <<<"$output"
  if grep -Eq 'TPM:|Security Device Support|dTPM|recovery keys' <<<"$output"; then fail "TPM instructions shown with TPM 2.0 detected"; fi
  rm -- "$sys/class/tpm/tpm0/tpm_version_major"
  if grep -Fq 'Intel PTT' <<<"$output"; then fail "Intel guidance shown for AMD"; fi
  printf 'vendor_id : GenuineIntel\n' >"$cpuinfo"
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "missing Intel TPM accepted"; fi
  grep -Fq 'Intel Platform Trust Technology (PTT)' <<<"$output"
  grep -Fq 'Intel VT-d (not just VT-x)' <<<"$output"
  if grep -Fq 'Enable ASP fTPM' <<<"$output"; then fail "AMD guidance shown for Intel"; fi
  printf 'vendor_id : Unrecognized\n' >"$cpuinfo"
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "missing unknown CPU TPM accepted"; fi
  grep -Fq 'AMD fTPM or Intel PTT' <<<"$output"
  printf 'vendor_id : AuthenticAMD\n' >"$cpuinfo"
  printf 'Other board manufacturer\n' >"$sys/class/dmi/id/board_vendor"
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "missing AMD TPM accepted"; fi
  grep -Fq 'AMD fTPM, AMD CPU fTPM or ASP fTPM' <<<"$output"
  if grep -Fq 'under Trusted Platform Module' <<<"$output"; then fail "Gigabyte path assumed on other board"; fi
  printf '1\n' >"$sys/class/tpm/tpm0/tpm_version_major"
  touch "$sys/firmware/acpi/tables/DMAR1"
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "TPM 1.2 accepted"; fi
  grep -Fq '  1. TPM: Enable AMD fTPM' <<<"$output"
  grep -Fq '  2. Trusted Computing: Enable Security Device Support' <<<"$output"
  grep -Fxq '  3. Save firmware settings and reboot.' <<<"$output"
  if grep -Fq 'IOMMU: Enable' <<<"$output"; then fail "numbered IOMMU table ignored"; fi
  printf '2\n' >"$sys/class/tpm/tpm0/tpm_version_major"
  printf '\007\000\000\000\001' >"$sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
  printf '\007\000\000\000\000' >"$sys/firmware/efi/efivars/SetupMode-8be4df61-93ca-11d2-aa0d-00e098032b8c"
  output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"
  grep -Fq 'Secure Boot   Enabled' <<<"$output"
  grep -Fq 'Setup Mode    Disabled' <<<"$output"
  grep -Fq 'No blockers detected' <<<"$output"
  if [[ $EUID -ne 0 ]]; then
    chmod 000 "$sys/firmware/acpi/tables"
    output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"
    chmod 700 "$sys/firmware/acpi/tables"
    grep -Fq 'Official setup will verify (restricted access)' <<<"$output"
    if grep -Eq 'Action required:|Firmware changes required:' <<<"$output"; then fail "restricted ACPI access misreported as a firmware failure"; fi
  fi
  if grep -Eq 'Action required:|Firmware changes required:|Security Device Support|Save firmware settings' <<<"$output"; then fail "unexpected prerequisite blocker"; fi
  printf '\007\000\000\000\000' >"$sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
  output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"
  grep -Fq 'Secure Boot   Disabled' <<<"$output"
  grep -Fq 'No blockers detected' <<<"$output"
  if grep -Fq 'Firmware changes required:' <<<"$output"; then fail "Secure Boot setup taken away from official tool"; fi
  printf 'rootflags=subvol=.snapshots/1/snapshot\n' >"$cmdline"
  printf 'Jupiter\n' >"$sys/class/dmi/id/product_name"
  if output="$(kernel_eac_platform_ready "$sys" "$cmdline" "$cpuinfo")"; then fail "unsupported system accepted"; fi
  grep -Fq 'Steam Deck is unsupported' <<<"$output"
  grep -Fq 'not a filesystem snapshot' <<<"$output"
  if grep -Fq 'Firmware changes required:' <<<"$output"; then fail "unrelated blockers presented as firmware changes"; fi
)
(
  tmp="$(mktemp -d)"
  trap 'rm -rf -- "$tmp"' EXIT
  STATE_DIR="$tmp/state"
  if [[ $EUID -ne 0 ]]; then
    kernel_eac_mark_pending
    [[ "$(cat "$STATE_DIR/eac-setup-pending")" == pending-v1 ]]
    [[ "$(stat -c %a "$STATE_DIR/eac-setup-pending")" == 600 ]]
    kernel_eac_mark_pending
    rm -- "$STATE_DIR/eac-setup-pending"
    printf 'preserve\n' >"$tmp/foreign"
    ln -s "$tmp/foreign" "$STATE_DIR/eac-setup-pending"
    if kernel_eac_mark_pending; then fail "unsafe EAC pending marker accepted"; fi
    [[ -L "$STATE_DIR/eac-setup-pending" && "$(cat "$tmp/foreign")" == preserve ]]
  fi
)
calls=()
# Subsequent package transaction tests must not inspect the runner.
kernel_boot_report() { :; }
kernel_bootloader_probe() { printf '%s\n' systemd-boot:interface; }
kernel_boot_mounts_ready() { return 0; }
confirm_yes_no() { calls+=("confirm"); return 1; }
recover_package_disk_headroom() { fail "disk recovery called before approval"; }
confirm_nvidia_system_upgrade() { fail "NVIDIA upgrade called before approval"; }
pacman_install_with_recovery() { fail "pacman write called before approval"; }
kernel_normal_install linux linux >/dev/null
[[ "${calls[*]}" == confirm ]]
calls=()
kernel_eac_platform_ready() { return 1; }
! kernel_eac_install cachyos linux-cachyos >/dev/null
(( ${#calls[@]} == 0 ))
kernel_eac_platform_ready() { return 0; }
! kernel_eac_install cachyos linux-cachyos-eac >/dev/null
(( ${#calls[@]} == 0 ))
package_installed() { return 1; }
kernel_eac_install cachyos linux-cachyos >/dev/null
[[ "${calls[*]}" == confirm ]]
confirm_yes_no() { return 0; }
recover_package_disk_headroom() { :; }
confirm_nvidia_system_upgrade() { :; }
pacman_install_with_recovery() { calls=("$@"); }
offer_nvidia_post_upgrade_choice() { :; }
kernel_verify_normal() { [[ "$1" == linux-cachyos ]]; }
kernel_normal_install linux-cachyos $'linux\nnvidia-utils\nnvidia-open' >/dev/null
[[ "${calls[*]}" == "-Syu --needed cachyos-v3/linux-cachyos cachyos-v3/linux-cachyos-headers cachyos-v3/linux-cachyos-nvidia-open" ]]
grep -Fq '"Kernel Management"' "$launcher"
grep -Fq 'awtarchy kernels [status]' "$launcher"
grep -Fq '[[ "$k" != linux-cachyos-eac ]] || continue' "$root/local/share/awtarchy/awtarchy-runtime.sh"
printf 'PASS: distro kernel policy, repo qualification, module plan, cancellation and full transaction\n'
