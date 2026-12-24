# Optional AI development

Awtarchy manages optional packages and local inference; OpenCode supplies the
native conversational TUI. Nothing in this feature is installed by default.
No model is downloaded, no service is enabled or started, and no network
listener is configured during installation.

## Start

Development testing: the AI feature lives in the maintenance command, not the
managed configuration payload. In an existing installation, refresh the command
from a verified checkout of the named development branch using
`sudo ./awtarchy-install.sh` (without `--reinstall`). The installer retains
branch command/runtime code and records its branch and commit. Run `awtarchy`
or `awtarchy ai` normally; bare maintenance-menu entry retains the installed
branch. Explicit stable refresh/update/reset/review can return the command to main. For an
isolated test without replacing the command, run `bash local/bin/awtarchy ai`
from the verified branch checkout. Neither method requires a config reset.

Open the **AI Management** entry in the Awtarchy maintenance menu, or run
`awtarchy ai` / `awtarchy ai menu`. Choose **Guided setup**, or run
`awtarchy ai setup` directly.
The maintenance and AI menus use a single vertical numbered list with
short section headings and separators. Up/Down wraps between actions,
Enter chooses the highlight, or type the displayed number and press Enter.
q, b, or Esc returns without selecting. Returning from a submenu highlights
the action last entered. Stable menus remember their own last real action
during the running command; Back/Exit and cancellation do not replace it.
Transient confirmations and changing model inventories use fresh safe
defaults. Short terminals page the list; long model entries show the
complete highlighted label below it. No new dependency or theme change.

AI Management groups OpenCode sessions and preferences, setup and local AI
(AI provider, recommended setup, models, model performance settings, Ollama
service and sharing), components and integrations, and support. Manage
installations shows the actual core package state and offers Install or
Uninstall only when appropriate; independent installations are left
untouched. Optional coding clients and launcher repair are in the same
submenu. Plugins & extensions groups native plugins and optional AI
extensions. Help & guidance contains provider/theme guidance and AI
comparison.

The wizard offers local inference, a remote Ollama server, or OpenCode only.
Before any setup change it displays account, cost/quota, privacy, resource
and local tool access limitations and requires selecting Continue setup.
Back leaves configuration, packages and network state unchanged.
Run `awtarchy ai options` or select Compare AI options for an offline summary.
Select a backend explicitly; package installation, provider changes, and
starting a local service each retain their confirmation. After connecting,
the wizard opens the model manager. A successful interactive download offers
to set that model as the default. Individual controls remain available.
The menu shows local package/service state without probing the network. Install OpenCode from Extra. Install local Ollama only if
you need inference on this machine. For a laptop using a remote Ollama
server, install only OpenCode and configure the remote endpoint.

For a local setup, select the CPU/base package or explicitly install a GPU
backend (Vulkan, ROCm or CUDA). GPU variants depend on the base package.
These are package selections, not guarantees of driver or GPU compatibility.

### Recommended local setup

Choose **Recommended setup**, or the recommended
option under local Guided setup. It estimates available RAM and dedicated
AMD/NVIDIA VRAM, ranks installed models and a small official Ollama download
catalog for the chosen purpose, and shows download size, estimated runtime
memory, fit, and starting context. Choose:
- Coding/agents: debug scripts, inspect repositories, write tests (requires tools).
- General chat: explain concepts, summarize notes, draft text.
- Vision: analyze screenshots, diagrams, images (requires vision).
- Fast/lightweight: short answers and routine tasks (smaller models favored).

Recommendations reserve desktop memory, estimate runtime and context/KV
overhead, and use actual installed capabilities and quantization when
available. They are heuristics, not quality or speed benchmarks. Small
models can struggle with complex reasoning. A tight model may require CPU
offloading and be slower. Unknown custom model quality is not ranked by
a benchmark. The last measured full-offload allocation for a matching
model digest, hardware and context can refine the estimate.
The catalog is based on https://ollama.com/library/qwen3.5,
https://ollama.com/library/qwen3, https://ollama.com/library/devstral-small-2
and https://ollama.com/library/qwen3-coder (December 2026). It is not a
live leaderboard or a guarantee of fit. Unknown GPUs get a conservative CPU
plan; remote endpoints are not sized from the client. Select an exact model
and approve the proposed setup. Package installation, downloads, and starting
a stopped service retain their own confirmation. The backend/context pair is
applied as one managed service transaction. The global OpenCode default is
changed only after the model advertises the required purpose capabilities, passes a text inference health test, and
reports the requested context and GPU/CPU allocation. Successful measurements
are stored locally by model digest and hardware fingerprint, not treated as
proof of a specific GPU runtime. Failure leaves approved changes visible and
offers manual controls; no repeated autonomous backend retries.

### Local inference backend and context

The **Model performance settings** submenu shows the configured Ollama backend and default context on entry, including any known temporary override. It separates package installation from the active service policy. Choose Auto, Vulkan, ROCm,
CUDA, or CPU after installing the appropriate package. Auto removes only
Awtarchy's own backend override. Mixed CUDA/ROCm installations require
native configuration when selecting ROCm, since HIP also interprets CUDA
visibility settings. Backend selection is a policy, not proof of actual
GPU use; other administrator settings may override it.

```bash
awtarchy ai inference status
awtarchy ai inference backend vulkan
awtarchy ai inference context 16384
awtarchy ai inference test MODEL:TAG
```

Context choices range from 4096 to 131072 tokens plus Auto. This is the
Ollama server default, not OpenCode compaction or a guarantee that a
particular model/client supports that context. Larger contexts consume
more memory. The health test submits a fixed prompt to an exact installed
local model, reports the response and available loaded-model memory/context
information, and never downloads a model. Use the Ollama journal or
`ollama ps` to confirm actual acceleration.

Service changes require explicit confirmation and sudo, and persist in
separate Awtarchy drop-ins under `/etc/systemd/system/ollama.service.d/`.
An active service is restarted and its loopback API checked; failure
attempts to restore the prior managed policy and service. An inactive
service remains inactive. Existing unrelated overrides, packages, models,
boot policy, sharing and OpenCode settings are not changed. The exact
temporary `99-vulkan-test.conf` used in troubleshooting can be retired
by a confirmed backend selection; unknown content is not removed.
Remote endpoints must be managed on their own server. No automatic
backend change occurs during installation or routine updates.

```bash
awtarchy ai install opencode
awtarchy ai install ollama-vulkan
awtarchy ai configure local
awtarchy ai service start
awtarchy ai models browse
awtarchy ai models list
```

Browse model libraries using the arrow-key selector and Enter to open the
default browser: [Ollama library](https://ollama.com/library) or
[Hugging Face GGUF models](https://huggingface.co/models?library=gguf).
Choose a compatible model with tool calling and allow memory for context and KV cache. Download only the tag you explicitly choose.
The browse action also reports a conservative local model-size budget from available GPU memory or RAM. Remote inference never uses client memory as a sizing recommendation. The interactive model menu selects from the actual server inventory for inspect/select/unload/remove. Use the menu or the following commands:

```bash
awtarchy ai models browse huggingface
awtarchy ai models pull MODEL:TAG
awtarchy ai models pull-hf OWNER/REPOSITORY:QUANTIZATION
awtarchy ai models show MODEL:TAG
awtarchy ai models select MODEL:TAG
awtarchy ai launch
```

Replace MODEL:TAG with an actual tag from the library. Hugging Face import uses
native Ollama `hf.co/OWNER/REPOSITORY:QUANTIZATION` references, not a second
inference engine. Choose an exact compatible public GGUF repository and
quantization; check license, architecture, tool support and size. The existing
Ollama server performs the download after confirmation. Gated/private models
require native server-side authentication; Awtarchy does not collect HF tokens.
See [Hugging Face Ollama instructions](https://huggingface.co/docs/hub/ollama). OpenCode also provides
its native model picker. The selected global model is a default; project
configuration, system policy and existing sessions can override it.

### Default model selection

**Select preferred OpenCode model** in the model menu lists the models actually
configured under your native OpenCode providers, plus an option for the live
Ollama server inventory. Choosing a configured model writes only the global
OpenCode default through the guarded atomic configuration write; provider
settings, endpoints, credentials and unrelated settings are preserved. Custom
or ambiguous default shapes are preserved and must be managed with native
OpenCode. The AI Management menu summary reflects the current default on each
visit.

```bash
awtarchy ai models default PROVIDER MODEL
```

PROVIDER and MODEL must be an exact pair configured in your native OpenCode
configuration; unknown pairs fail closed without changing the file. The live
Ollama flow (`awtarchy ai models select MODEL:TAG`) is unchanged and selects
from the actual server inventory.

### llama.cpp service

The **llama.cpp service** menu controls a user-level llama-server systemd unit
when one exists. Detection uses native systemd metadata only: a unit is
eligible when its ExecStart executable is exactly `llama-server`. There is no
hardcoded unit name, Awtarchy registry, or package ownership, and Awtarchy
never installs, enables, downloads, or adopts the unit. Multiple verified
units require an explicit selection in the service menu or an exact unit argument; an unselected mutation fails closed. A unit that
changes between detection and action is not acted upon.

Status, start, graceful stop, and restart verify the resulting service state;
stop and restart require explicit confirmation because active inference
requests are interrupted. A wildcard bind address is probed on loopback for
API readiness after starting. User units need no sudo, and the Ollama service,
packages, models and session files are untouched.

```bash
awtarchy ai llama menu
awtarchy ai llama status
awtarchy ai llama start
awtarchy ai llama stop
awtarchy ai llama restart
```

### Optional Strata backend

Strata is an optional user-installed local inference engine. Awtarchy does not
install Strata, manage its engines, models, presets, credentials or sessions, or
rewrite its configuration. The **Strata backend** menu and CLI delegate only the
documented Terminal operations:

```bash
awtarchy ai strata status
awtarchy ai strata presets
awtarchy ai strata start-preset NAME
awtarchy ai strata start
awtarchy ai strata stop
awtarchy ai strata guide
```

`status` shows what native `strata launch --status` reports.
**Start saved preset** lists native presets as selectable menu entries; no name typing is required.
It shows the native launch plan before asking for confirmation; it never
requests a replacement launch. If you have only launched with explicit flags
and have no saved presets, the menu offers native setup; alternatively, add `--save-preset NAME` to your normal
`strata launch` command (or save a preset through native setup). The separate
**List native models** action delegates to `strata models list`.
`start` must run in
an interactive terminal; after confirmation it opens native `strata launch` so
Strata can choose the model and settings. That setup may download an engine or
model. A completed command alone does not prove serving, and Awtarchy does not
infer RAM/VRAM residency. `stop` requires explicit confirmation because active
inference requests are interrupted. There is no Awtarchy restart action; use
native Strata controls for a replacement launch.

Configure the actual Strata API endpoint in native OpenCode provider configuration.
A configured provider entry is not proof that the CLI, server or model is
installed, running or resident. Use Ollama or llama.cpp when Strata requirements
are not met; their services, models and session files remain separate.

### Optional Basalt backend

Basalt is detection and guidance only in Awtarchy. It documents support for
NVIDIA Blackwell sm_120 on Linux x86-64, or integrated Blackwell sm_121 on
supported DGX Spark / RTX Spark Arm64 systems, with NVIDIA R580+ drivers,
CUDA 13 / cuBLAS, AVX2 on x86-64 and a compatible build or package. Awtarchy does
not execute an unverified installer, adopt a community service, or claim
compatibility from package presence alone. AMD-only systems do not meet the currently documented NVIDIA requirements; if hardware cannot be verified, the menu says so rather than guessing.

```bash
awtarchy ai basalt status
awtarchy ai basalt doctor
awtarchy ai basalt guide
```

`status` reports whether a Basalt command is available and prints a bounded,
read-only GPU report when `nvidia-smi` can provide one. That report is guidance,
not a compatibility certification. `doctor` delegates to the installed native
Basalt doctor command when available. Awtarchy does not install, start, stop,
restart, reconfigure or unload Basalt. After a verified native installation,
configure its actual local API endpoint through native OpenCode provider
configuration; otherwise use Ollama or llama.cpp.

## GPU thermal management

AI Management and the main Management menu include an optional **GPU thermal
management** feature for sustained hot workloads: local AI inference, gaming,
rendering or any mix. It is configuration entry point only: enabling it is an
explicit, separate decision from the #67–#69 backend features. Nothing
activates without that explicit consent; when you enable protection, its
monitor is installed as a managed user service (see **Persistent supervision**
below) so protection cannot silently disappear after a reboot or a crash. The
same implementation, settings and monitoring service back both menu entry
points; it works fully even with no AI backend installed.

What it does, and what it never does:

- **AMD amdgpu first.** Fan control uses the documented sysfs hardware
  monitoring interface (`/sys/class/hwmon/.../pwm*`, `pwm*_enable` and
  `fan*_input`). Other GPU sensors, including NVIDIA, are **monitoring-only**
  until a verified control interface exists for them.
- **Two workload modes, conservative by default.** Protection runs in *AI
  inference backends only* mode by default: a selected GPU above its
  hardware-derived intervention threshold has its fans raised to the
  documented maximum in manual PWM mode and stays latched there while a local
  inference workload is running — a verified backend (Ollama service, a
  verified llama.cpp user service, or a serving Strata launch) **or** a local
  inference workload process detected directly (for example a `llama-server`,
  `ollama` or `strata` process launched from SSH, tmux or a plain shell). The
  latch releases when the workload stops or protection is disabled.
  Process-level detection is conservative evidence for fan intervention only;
  it never claims model residency or active generation, and a latch releases
  only when both verified backends and workload processes are gone. This uses
  the documented amdgpu `pwm*_enable` semantics (0 = fan control disabled,
  1 = manual PWM, 2 = automatic): intervention writes manual mode (1) and the
  channel maximum, and never writes 0. A healthy but idle server is not
  treated as an active workload, and configured models or installed commands
  never prove GPU residency. Unknown or unavailable backend status is handled
  conservatively: it never starts a new fan intervention on service evidence
  alone and never falsely releases an existing one.
  A separate explicit choice switches to *any workload* mode (gaming,
  rendering, AI inference): the temperature thresholds then decide regardless
  of workload or backend state, and expanding an existing AI-only
  authorization to all workloads asks for its own confirmation. General-mode
  release uses verified hysteresis: every hardware-limited sensor must stay at
  least `release_margin` °C below its intervention threshold for
  `cooldown_seconds` before the fans are released, which prevents rapid
  automatic/maximum flapping around the threshold. Release verification
  covers every sensor that reported a hardware limit when the hold began: a
  sensor that becomes unreadable, disappears, or stops reporting its limit
  blocks the release (the hold stays latched with an honest warning) instead
  of silently releasing on the surviving sensors. Configurations saved before
  workload modes existed keep the conservative AI-only behavior; the mode is
  never migrated silently.
- **Fan speed mode selector.** The menu's *Fan speed* entry switches between
  *Automatic* (firmware control) and *Maximum* (held at the documented maximum
  for the session) with no extra confirmation. The menu distinguishes the
  requested mode from the actual hardware control: a request that has not been
  applied yet reports *applying*, one whose hold cannot be verified against
  live hardware reports *unverified*, and plain *Automatic* is only shown when
  no hold is active — while automatic protection holds the fans at maximum, the
  label reports that state instead of implying firmware control. Maximum is
  independent of temperature and workload, and verifies the request through the
  monitor's readback and RPM state. It uses the same restricted authorized fan
  path as automatic protection, restores the previous fan settings when
  released, and is never re-applied automatically after a reboot or a fresh
  enable. A manual request made after a reboot applies normally once live
  evidence confirms the restart returned the fans to driver/firmware control,
  re-acquiring the channel from the current live settings; a dead boot's hold
  that is still physically present is preserved for review first. A request
  that persistently cannot be applied is cancelled after a bounded number of
  consecutive failures with an honest reason, and a request whose every
  channel is externally owned or whose fan write privilege is unavailable is
  cancelled immediately with that honest reason instead of remaining pending
  forever; automatic protection is never cancelled and backs off exponentially on
  repeated write failures. Automatic releases the feature's own hold; it never fights external
  fan control or an active automatic thermal hold. The same states are
  available on the CLI as `awtarchy ai thermal manual-max status|on|off`, and
  the read-only hold state as `awtarchy ai thermal hold-state`. The hold state
  never trusts the cached monitor record alone: it verifies each claimed hold
  against the current GPU fan state, resolving the GPU by its verified PCI
  identity so hwmon renumbering cannot verify the wrong device, and reports
  unverified, recovery-pending, and unavailable states honestly instead of
  claiming a hold or a free fan it cannot confirm. It coordinates with
  automatic protection:
  when both want the fans, the channels stay held until the last source
  releases them, and turning the manual request off never drops an automatic
  latch that is still warranted. Maximum fan speed cannot guarantee safe
  temperatures.
- **Fan self-test (CLI diagnostic).** An explicitly confirmed, time-limited
  self-test verifies the authorized fan path end to end: it raises the selected
  GPU's fans to the documented maximum for a fixed bounded hold (about 10
  seconds), verifies the fan readback and tachometer spin-up by sampling the
  tachometer throughout the hold (a fan that spins up slowly is still
  verified; a spin-up the hold never observed is never claimed), then restores
  the previous settings. It never requires artificial overheating, refuses to run
  while another fan intervention or the manual maximum fan is active, and an
  interrupted test still restores what it owns and reports the interruption
  honestly. It is a command-line diagnostic
  (`awtarchy ai thermal self-test status|start`), not a menu entry.
- **Hardware-derived thresholds, no universal constant.** Warning,
  intervention and critical-margin thresholds are offsets in degrees Celsius
  below each sensor's hardware-reported limit (`temp*_crit`, falling back to
  `temp*_max`). A sensor without a hardware limit cannot trigger intervention
  and is reported honestly. The defaults are deliberately conservative for
  sustained inference: warn 25°C and intervene 15°C below the limit, with a
  critical alert 10°C below it (on a GPU with a 100°C edge limit that warns at
  75°C, intervenes at 85°C and raises the critical alert at 90°C). The policy
  is validated and configurable: `awtarchy ai thermal policy show`, then
  `awtarchy ai thermal policy set KEY VALUE` within the printed bounds.
  `intervene_offset` must stay below `warn_offset`; invalid configurations fail
  closed. Configurations saved before the conservative defaults were introduced
  keep their saved policy unchanged; detailed status offers a passive review
  hint when the saved intervention offset is less conservative than the
  default.
- **Debounce and hysteresis.** Intervention requires consecutive samples above
  the intervention threshold (`debounce_samples`), and the monitor polls at
  `interval_seconds`.
- **Ownership and recovery.** Original fan settings are recorded per GPU and
  fan channel in a root-owned recovery journal (`/var/lib/awtarchy/thermal-fan/`)
  before any write, and a repeated intervention never overwrites those recorded
  originals with the intervened settings — the true originals survive until
  recovery settles. Only those recorded settings are restored, and only while
  this feature still owns the channel: the privileged helper never accepts
  caller-supplied PWM or control-mode values, it restores only what its own
  journal recorded for that exact GPU and channel, and it re-verifies the
  stable PCI GPU identity immediately before every write, so a reassigned hwmon
  directory can never be mistaken for the selected GPU. Restoration is refused
  once external fan-control software has taken the channel: the record is
  released without overwriting, fighting or re-acquiring the external change.
  A repeated write re-verifies the channel's actual fan state under the journal
  lock before re-intervening, because a journal status alone is never ownership
  proof: only manual mode at the previously verified target, or this feature's
  own partial-write fingerprint, counts as actually owned, and a channel that
  moved to external fan control is released without being overwritten. A
  released channel stays released and is never re-acquired by a later write
  until protection is explicitly enabled again, which resets the release state
  (the `reset-released` helper operation removes only settled released entries;
  pending recovery records and restored history are never touched). Unreadable
  fan state never releases a pending recovery record; it fails closed and the
  record is preserved for retry. Privileged recovery is reconciled entirely
  through the authoritative root journal — the user-side monitor status mirrors
  journal settlements and never settles a privileged record on its own.
  Journal transactions are serialized with a lock inside the root-owned journal
  directory. Intervention and recovery are tracked independently per verified
  GPU identity and channel. Recovery journal entries and user-side
  intervention records are tagged with the boot that created them. A record
  or entry from a boot that no longer exists is classified against verified
  live evidence under the journal lock rather than assumed gone: a verified
  firmware reset settles it as superseded and a new intervention re-acquires
  from the current live settings, recognized external control settles it as
  released without being fought, and a hold that is still physically present
  or unreadable is preserved for review without being overwritten, abandoned
  or re-journaled as the original. A same-boot released channel
  still keeps its authoritative refusal. Returning a channel to automatic control switches
  to firmware control and leaves PWM entirely under firmware control — no PWM
  write occurs, so PWM is never reduced before firmware resumes; an exact PWM
  readback is not required there. Monitor crashes, failed or
  partial writes, readback mismatches, engine exit and reboots are handled: a
  stale latch from a dead monitor is restored on the next monitor start or when
  protection is disabled, and a restoration that cannot be confirmed keeps its
  recovery record (rather than being dropped or trimmed) for retry. Maximum fan
  speed is never claimed to guarantee safe temperatures.
- **Bounded and independent.** The monitor is a lightweight user process that
  works with the display off, locked or without a compositor. It performs no
  inference calls and no repeated privilege prompts. Fan writes
  that need root go through a root-owned helper installed transactionally at
  enable time under `/usr/local/libexec/awtarchy`, authorized only for its
  fixed fan operations (`write-max`, `restore` and the read-only `pending`
  journal query) by a narrow per-user sudoers rule validated with `visudo`.
  The `reset-released` release-state reset used by an explicit re-enable is
  deliberately not a persistent capability: it runs only inside the enable
  transaction's authenticated sudo approval, so no passwordless release reset
  survives the enable. Every privileged write is additionally gated by a
  root-owned authorization record covering exactly the GPUs and fan channels
  explicitly selected at enable time, so a caller-supplied PCI identity alone
  is never sufficient; a missing, corrupt or out-of-scope record fails closed.
  The record is read under the journal lock, and authorization changes and
  revocation hold the same lock, so an authorization change can never race a
  privileged fan transaction. A failed enable attempts to roll back what it
  staged without discarding pending recovery, and no broad passwordless sudo is granted and no user-writable code is
  ever run as root. The helper, its authorization record and its sudoers rule
  are revoked automatically when protection is disabled and recovery is
  complete, consulting the authoritative root-owned recovery journal (not just
  the user-visible state) so an unknown or unresolved record keeps them until
  the retry finishes; the recovery journal is preserved unless empty. A failed
  privilege path degrades to honest monitoring-only warnings.
- **Persistent supervision, never a silent gap.** Enabling protection (or the
  explicit persistence toggle) installs a managed user service,
  `~/.config/systemd/user/awtarchy-ai-thermal.service`, enabled for your user
  with `systemctl --user enable` and user lingering enabled (with your
  confirmation, same as the OpenCode boot startup) so monitoring survives
  reboots, logouts, compositor changes and unexpected monitor termination. The
  unit restarts the monitor automatically after a crash (`Restart=on-failure`
  with a bounded restart delay and start limit); a configuration fault that
  keeps failing turns the unit into a visible failed state instead of looping
  silently. The unit is user-owned and content-verified: a unit file with
  different content is treated as user-managed and left untouched, and no new
  sudo permissions are involved — privileged fan writes still go only through
  the helper and authorization record above.
  **Failure visibility:** when protection is enabled but the monitor is
  missing, stale (no recent state refresh), failed, or running without fan
  privilege, the AI Management summary, detailed status and the desktop AI
  indicator say so immediately instead of reporting healthy. Detailed status
  also shows the supervision mode (persistent / incomplete / legacy transient /
  none).
  **Migrating an existing protection:** configurations enabled before this
  change are never converted silently. They keep working exactly as before,
  and status plus the AI indicator warn that monitoring is not persistent.
  Run `awtarchy ai thermal persist enable` (or the thermal menu's *Monitoring
  persistence* entry) to install the persistent service under its own consent;
  `awtarchy ai thermal persist disable` removes it again without touching your
  protection settings or user lingering.
- **Verified cooling and headless observability.** Where a fan tachometer
  reports RPM, actual rotation is verified; otherwise cooling is honestly
  reported as unverified rather than assumed. Critical warnings and lifecycle
  events are written to the user journal (`journalctl --user -u
  awtarchy-ai-thermal`), so they remain observable during headless operation.
- **Honest limits.** Missing sensors, missing permission, ambiguous GPU
  selection and readback failures produce explicit warnings. Warnings also
  appear if temperatures keep rising after intervention or approach the
  hardware limit; in that case stop the workload and investigate cooling.
  Clocks, voltages, power limits, kernel security settings and firmware are
  never changed.

The thermal menu displays current sensor temperatures with each sensor's
actual Celsius warn and max-fan thresholds, fan RPM and mode, the workload
protection mode, the fan speed mode and protection state, refreshing every
five seconds without starting the monitor or changing fan settings. Its
actions are detailed status, the fan speed mode selector (Automatic /
Maximum), a single protection toggle showing the current state, the workload
protection mode, monitoring persistence, advanced settings (the raw hardware
offsets and timing controls) and how it works. The fan self-test is a
command-line diagnostic only. Read-only live monitoring is useful even with
automatic intervention disabled. The same GPU thermal management entry is
available from the main Management menu.

**Upgrades and repair:** The installed launcher and the root-owned helper
are separate artifacts. Updating the launcher never silently grants or
changes root privileges. GPU Manager compares the installed helper with the
bundled helper and the running monitor with its bundled program; a missing,
mismatched or unverifiable component is shown as needing repair. A new monitor
with an incompatible helper continues temperature monitoring but does not
start privileged fan intervention. Manual maximum and self-test requests are
refused rather than queued against incompatible software.

Use **Repair fan control** in GPU Manager (or `awtarchy ai thermal repair`).
An explicit confirmation temporarily stops only Awtarchy's verified managed
monitor, checks recovery, refreshes the narrowly scoped helper and existing
GPU authorization when needed, resets settled external-release markers,
and restarts the previous monitoring mode. A repeated `enable` on an already
enabled configuration takes the same repair path instead of applying fresh
configuration. Saved GPU selection, workload mode, thermal policy, user
lingering and persistence preference are unchanged. Manual maximum and pending
self-test requests are turned off; new maximum requests require a deliberate
selection. Pending or unverifiable recovery blocks repair without dropping
recovery records. A failed repair attempts to resume the existing monitoring
mode and reports any remaining fault. After the monitor has refreshed its state,
detailed status verifies its software generation against the installed launcher.

Disable consults the root-owned journal again **under the same lock** that
revokes authorization. Unknown, malformed or pending records prevent removal;
the helper and recovery files remain available for retries. An installed older
helper that lacks the atomic revocation operation is retained rather than
removed unsafely; inspect the recovery status and have an administrator review
the existing installation. A repeated enable is idempotent where it is safe to
be: when the recovery journal is settled and the installed helper and sudoers
rule exactly match the current version, the existing verified artifacts are
reused; when they are stale or mismatched, they are revoked and rebuilt inside
the same authenticated transaction. An unresolved recovery record is never
deleted, a pending journal keeps the existing authorization in place with an
actionable message, and partial artifacts (a rule or authorization without the
trusted helper) fail closed instead of being silently completed.

Enable, disable, policy and status:

```bash
awtarchy ai thermal live            # current read-only readings
awtarchy ai thermal status
awtarchy ai thermal enable          # interactive GPU selection, or repair if already enabled
awtarchy ai thermal repair          # explicitly repair existing fan control without changing settings
awtarchy ai thermal disable
awtarchy ai thermal policy show     # advanced offsets and timing controls
awtarchy ai thermal workload-mode show|set ai-only|any
awtarchy ai thermal manual-max status|on|off   # session manual fan toggle
awtarchy ai thermal hold-state            # read-only: verified fan hold state
awtarchy ai thermal self-test status|start     # bounded fan path self-test
awtarchy ai thermal persist status  # persistent monitoring mode
awtarchy ai thermal persist enable  # install the persistent user service (consent)
awtarchy ai thermal persist disable # remove it; protection settings stay
```

With multiple GPU sensors, a running backend cannot be attributed to one GPU
automatically; enable requires an explicit selection (interactive menu or
`--gpu ID`). The AI Management menu and the desktop AI flyout expose the same
state read-only. Validate real thermal behavior on your hardware separately;
never intentionally overheat a GPU to test this feature.

## AI sleep guard

Active local AI work should survive idle time, but an installed or idle server
should not keep the machine awake. The **AI sleep guard** (on by default) is
consulted only when a compositor is about to suspend automatically, and defers
that suspend only while work is actually being processed. Hyprland, Sway and
Umbriel all use the same shared guard.

What it protects, and what it never does:

- **Defers during active work.** A Strata launch reporting busy or queued
  requests through its native status endpoint, and a llama.cpp user service
  exposing its native `requests_processing` metrics gauge, defer automatic
  suspend during prefill, generation and reliably observable queued work.
  Work started unattended from SSH or a service is protected too.
- **Never defers on residency.** Installed, running, listening or
  model-resident backends are not active work. Ollama currently exposes no
  native activity signal, so a running Ollama service is explicitly reported
  as unsupported rather than guessed; Basalt stays detection and guidance
  only; a llama.cpp unit that does not enable its metrics endpoint is
  reported as unsupported (enable `--metrics` on the unit for protection).
- **Leaves other decisions alone.** It never blocks the display timeout or
  session lock, never takes a logind inhibitor lock, and never delays or
  refuses an explicit user sleep/shutdown. The four-hour safety timer and
  Keep Awake behave exactly as before.

Guarantees and honest limits:

- **Between requests the guard clears.** During gaps such as agent tool-call
  pauses, where the engine is genuinely idle, automatic suspend may proceed
  once the idle timer expires. Use Keep Awake when the machine must stay
  awake through a longer idle-but-intentional session.
- **Unknown never means idle.** If a probe fails, a status response is
  malformed, backend discovery is incomplete, or a state cannot be
  verified while the backend process is alive, suspend stays deferred
  (fail closed) and the guard journals it under the `awtarchy-idle`
  identifier. It recovers automatically on the next successful probe or when
  the backend exits; the compositor's existing suspend retry rechecks. There
  is no daemon and no stale lock to clean up.
- **Credentials stay local.** For a key-gated Strata server, the guard makes
  one in-memory retry with that launch's local-config key. The key is never
  logged, printed or persisted, and is only ever sent to a verified loopback
  endpoint: probes connect directly and never route through an HTTP proxy or
  follow redirects, so the key cannot leave that origin. A key-gated server on
  a non-local address is reported unknown and
  stays deferred. A starting, not-yet-probeable launch is also unknown
  (deferred), never idle.

Controls:

```bash
awtarchy ai sleep-guard status       # JSON state snapshot
awtarchy ai sleep-guard enable       # turn protection on (default)
awtarchy ai sleep-guard disable      # let automatic suspend proceed
awtarchy ai sleep-guard diagnose     # per-backend probe detail
```

The AI Management menu exposes the same controls with the current on/off
state. While the guard is deferring a suspend, the desktop AI bar indicator
tooltip reports **Sleep prevented: AI processing** (or that activity is
unverified). The on/off preference lives in
`~/.local/state/awtarchy/ai-sleep-guard`; a missing or malformed value keeps
protection enabled.

## Optional coding clients and desktop agent

The client menu supports OpenCode, Codex, Claude Code, Gemini CLI and GitHub
Copilot CLI without requiring a local model. Other tools can still be installed
independently. The user selects the provider and signs in through the client's
native authentication. No Awtarchy account, commercial relay or mandatory
API subscription.

| Option | Account and cost constraints | Main limitation |
| --- | --- | --- |
| OpenCode + local Ollama | No account for inference | RAM/VRAM, model capabilities, storage |
| OpenCode + remote Ollama | Server access as required | Remote data handling and capacity |
| OpenCode + cloud model | Supported provider sign-in/API key | Quotas, API billing, provider policies |
| Codex CLI | Eligible ChatGPT sign-in or API billing | Provider usage and workspace limits |
| Claude Code | Eligible Claude plan or supported API provider | Native authentication only |
| Gemini CLI | Eligible Google account or API key | Quotas and possible Google Cloud project requirements |
| Copilot CLI | Eligible Copilot access or supported own provider | Account, provider and organization policies |
| Local Awtarchy Agent | No additional account | Explicit local directory/capability scope |
| ChatGPT tunnel | Eligible OpenAI workspace, tunnel ID and restricted runtime credential | Custom MCP eligibility and policy; local agent must be online |

```bash
awtarchy ai clients
awtarchy ai clients info codex
awtarchy ai clients install codex
awtarchy ai clients launch codex
```

Codex uses Arch Extra's openai-codex package; normal full system upgrades
update it. Claude Code, Gemini CLI and Copilot CLI use their official npm
packages in separate user-owned prefixes under the Awtarchy data directory.
Choose an exact version or the current published version; the installer
displays the source and confirms before package code executes. No sudo npm.
On npm 12 and newer, the selected official package's lifecycle scripts are
allowed for that transaction only, with platform-specific optional dependencies
included. This is needed for native binary linking in Claude Code and Copilot.
Awtarchy does not change global npm policy or blanket-enable dependency scripts.
The installed client must pass a native version check before the launcher and
default instructions are installed. A failed check retains the managed prefix
for explicit repair/update or removal. Additional optional native features of
individual clients may need their upstream dependencies or install-script policy.
Independent installations are not adopted. Managed clients can be updated
and removed separately; removal retains credentials, sessions and instructions.
The optional Foot launchers invoke the corresponding managed client.
Global instructions are copied only if absent, to the native client's
instruction file. Existing/customized files are preserved.
Native sign-in, provider policies and account entitlements remain the
provider's responsibility.

- [Codex](https://developers.openai.com/codex/)
- [Claude Code](https://code.claude.com/docs/en/overview)
- [Gemini CLI authentication](https://geminicli.com/docs/get-started/authentication/)
- [Copilot CLI authentication](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli)

## Floating OpenCode shortcut

Super+O opens the dedicated floating OpenCode window (80% width, 85% height)
in normal and noalt modes. When the native shared OpenCode service is
enabled, pressing Super+O again closes only the dedicated terminal client.
The shared server owns sessions and tool execution; the next launch uses
OpenCode's native --continue behavior and the normal terminal font size.
A normal OpenCode quit returns to AI Management in that same floating
terminal; Back or q closes the window. Pressing Super+O to toggle the
window itself retains the existing close or hide behavior.
Awtarchy does not stop the service or change its settings. If shared-service
mode cannot be verified (including standalone/older OpenCode), the terminal
is hidden instead to avoid interrupting local work. Application-launcher
instances remain independent and tiled under stock rules. A manually tiled
Super+O client is also independent: subsequent shortcut presses ignore it
and may open or toggle another floating client. Tiled clients are never
closed or moved by this shortcut; native continuation may select the same
conversation as an existing client.
Hyprland uses a dedicated special workspace for the fallback, Sway uses its
scratchpad, and Umbriel uses native minimize/restore. All three capture
the invoking workspace. Hyprland and Sway relocate existing remote windows.
In verified shared-service mode, Umbriel closes the remote dedicated client,
waits for it to disappear, then launches native `--continue` on the invoking
workspace without deliberately focusing the old workspace. Native session
selection is not a guarantee of reopening a particular conversation.
With unverified shared-service mode, Umbriel instead restores and relocates
the same terminal. That fallback or correction of a misrouted fresh launch
may briefly visit another workspace because native move acts on the focused
window.
Font zoom persistence is not a requirement. Actual session continuation,
window placement and server lifetime require live testing.

## OpenCode boot startup

In **AI Management > Preferences**, select **Start OpenCode at boot** to
toggle unattended startup. It is off by default and supports the system
OpenCode CLI at `/usr/bin/opencode`. Enabling it creates an Awtarchy-owned
systemd user unit, enables it for the next boot, and enables user lingering
so no desktop or SSH login is required. This also keeps other user services
eligible to run after logout. The service runs as your regular user.

```bash
awtarchy ai autostart status
awtarchy ai autostart enable
awtarchy ai autostart disable
```

Startup uses native `opencode service start`, not a new terminal, a new
conversation, or a second listener. Remote access is not enabled by this
setting. Previously paired devices may reconnect if native remote access
is already configured and the network is available. Disabling startup
does not stop current sessions or disable shared user lingering. It does
not change existing remote access, credentials, or service settings.

For recovery after power loss, configure the firmware to power on after
AC is restored, ensure disks can unlock without a local prompt, and
enable any separately required inference service at boot. A running
service does not guarantee an interrupted tool operation completed;
OpenCode owns session recovery. Test a normal reboot before relying on
unattended recovery.

## OpenCode preferences

`awtarchy ai preferences` controls the global native permission rules,
automatic context compaction and desktop attention notifications. Review
allows ordinary reads/searches and denies other tools, including shell and
external directories. Balanced asks before non-read actions; Development
allows ordinary project edits and asks before other actions. Custom global
rules and policies are preserved. These are native OpenCode permission
preferences, not an OS sandbox: project/agent overrides and arbitrary
approved shell commands may have wider access. Sensitive file patterns
remain restricted. Native defaults are available again without removing
unrelated settings. Restart OpenCode after changes. The system theme is initialized only for a newly installed OpenCode with no existing native configuration. Awtarchy updater refresh, launcher repair, repeated setup and package updates do not reset a selected theme or replace native theme migration state.

Compact and Balanced compaction profiles tune recent tokens and the buffer,
not Ollama's hard model context size or GPU allocation. Inspect
`awtarchy ai models loaded` and native Ollama configuration for actual
context and VRAM behavior. Notifications use OpenCode's native
`cli.json` attention setting and respect existing unrelated attention
settings and desktop notification policy. Older TUI settings must be
migrated by OpenCode itself.

## Awtarchy Agent: local MCP

Run `awtarchy ai agent` and choose Install local MCP SDK / configure scope.
The optional Arch python-mcp package is installed only on request. Select
one specifically permitted project or configuration subdirectory, then
Review (bounded reads) or Proposals (reads plus a local edit queue). No
provider account is needed. No listener or service is created for stdio.

The connection instructions show the exact local stdio command for
OpenCode or another MCP-capable client. Run the local SDK and scope test
before connecting. The agent exposes aggregate CPU/memory/storage
information, a bounded directory listing, UTF-8 file reads up to 128 KiB,
and optional proposals to replace existing text. It does not expose an
arbitrary shell, Git mutations, arbitrary logs, screenshots, app control,
sudo, file deletion or credential access. Hidden and common credential
names, symlinks, hardlinks, special files, cross-device directories and
scope identity changes are refused. File-name filters are not data-loss
prevention: ordinary source files may still contain confidential data.
Choose a directory appropriate for the selected provider.

In Proposals mode the model submits the relative path, SHA256 from read_text
and new text. The file is unchanged until you inspect the exact escaped diff
in a local terminal and type APPLY. Scope/policy and source bytes are
rechecked, the original is retained in a private backup, and the replacement
is read back. Requests expire after 24 hours and are invalidated by changes
to the scope or enabled state. Discard stale proposals from the menu.
Do not edit the same file concurrently during approval. Existing files with
extended attributes, special modes or unexpected ownership are not replaced.
No command is executed on behalf of a remote caller.

```bash
awtarchy ai agent status
awtarchy ai agent connection
awtarchy ai agent requests
awtarchy ai agent activity
awtarchy ai agent disable
```

## Guided ChatGPT Secure MCP Tunnel

This is optional and uses the official outbound tunnel-client rather than
a commercial relay. Custom MCP availability and permitted tools depend on
the target ChatGPT workspace and OpenAI Platform organization. Tunnel
creation/association and runtime key permissions are separate. This is
not an assertion that every ChatGPT plan supports a custom MCP plugin,
nor that OpenAI's API or provider services are always free.

1. Configure a dedicated harmless local test project and the scope.
2. In the intended OpenAI Platform organization, create a tunnel and
   associate the intended ChatGPT workspace. Obtain a restricted runtime
   key with Tunnels Read + Use, not an admin key. Follow the current official
   [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).
3. Download the official [tunnel-client release](https://github.com/openai/tunnel-client/releases).
   Follow its signed provenance and archive verification instructions before
   extracting. Awtarchy intentionally does not automatically trust or execute
   an unverified download. The wizard imports the verified executable and
   requires its SHA256, checking it again on each start.
4. Choose Guided ChatGPT tunnel setup. Enter the extracted executable path,
   its verified SHA256 and the tunnel ID. Enter the restricted runtime key
   at the hidden local prompt; never paste credentials into chat or commands.
   Enrollment stores a private separate credential file (0600), and does not
   start a connection.
5. Run Tunnel doctor, then Start tunnel after reviewing the selected scope.
   The user service is transient and not enabled at boot. It uses an outbound
   connection, a loopback-only health listener and a supervised stdio child.
   The child receives no runtime key in its environment; the same desktop
   UID is nevertheless one OS trust boundary, not credential isolation.
6. In ChatGPT Plugins choose Add custom MCP server, Connection: Tunnel,
   choose the same tunnel and complete the native review. Verify a representative
   get_capabilities call and then a harmless read. Service status alone is
   not proof of a successful connection.

Stop tunnel or disable the agent locally to revoke future access; verify
a fresh tool call is refused. Disabling invalidates all pending edits.
Forget local tunnel credentials removes the local enrollment after stopping
the tunnel; revoke the key and connector in OpenAI separately. It does not
remove the imported binary or unrelated tunnel profiles. Never reuse an
Awtserver or work-account tunnel. The initial implementation is user-scoped,
not a privileged remote administration service. End-to-end account enrollment,
real compositor desktop behavior and physical tunnel connectivity require
operator testing.

## Default evidence-first instructions

Awtarchy downloads the exact instruction block from the public MIT-licensed [LLM-personality README](https://github.com/dillacorn/LLM-personality/blob/main/README.md) into OpenCode's native global `AGENTS.md` (normally `~/.config/opencode/AGENTS.md`). Bounded HTTPS and the advertised character count are checked before writing. No private source or credentials are required. Instructions supplement repository guidance and do not enforce permissions.

Normal `awtarchy update` (including Update configs in the maintenance menu) detects installed OpenCode and refreshes unchanged managed instructions after a successful apply. Managed OpenCode installation/reinstallation also refreshes them. Choose **Update personality** in Optional AI extensions to refresh without updating Awtarchy. Independent OpenCode installations are only refreshed when the personality was explicitly enabled. Customized instructions and opt-outs are preserved. Offline or invalid downloads retain the last installed instructions; a fresh offline install skips the personality until it can be enabled. OpenCode launches never fetch instructions. Other supported native clients use the same upstream block for fresh instructions only. Restart OpenCode or start a new session after a refresh.

```bash
awtarchy ai personality status
awtarchy ai personality toggle
awtarchy ai personality update
```

## Remote inference

Use the provider menu or run:

```bash
awtarchy ai configure remote https://inference.example.invalid
awtarchy ai models list
```

Replace the example with your own Ollama HTTP(S) endpoint. A path-prefixed
reverse proxy is supported; the manager uses the native Ollama API and
OpenCode uses the corresponding /v1 URL. Use HTTPS or a trusted private
network. Remote requests and model mutations affect that server. No local
Ollama installation is required. Authenticated endpoints and JSONC containing
comments or trailing commas are not edited or managed by this initial
integration; use native configuration for those cases.

## Optional extensions

Run `awtarchy ai extensions` or choose **Optional AI extensions** in AI Management.
Nothing here is enabled by the Awtarchy installer.

- Native web search: choose default (OpenCode asks on first use), Exa, Firecrawl,
  Parallel, Tavily, TinyFish, random connected provider, Claude Agent, or disabled.
  Connect credentials in OpenCode with /connect. Search providers may have fees
  or limits and receive queries. Disabling native search does not disable
  web fetch or independently configured MCP servers.
- Local OCR / PDF / image tools: install tesseract, tesseract-data-eng, poppler
  and imagemagick with one explicit package confirmation. The agent can use
  these tools through its native shell tool, subject to existing permissions.
  English OCR data is included; additional languages remain user-managed.
- Enable the awtarchy-documents skill to guide image/PDF extraction, scanned
  page OCR, coordinate inspection, conversion and calibrated measurement.
- Separately install data analysis tools (pandas, openpyxl, Matplotlib) for
  local CSV/JSON/log/XLSX analysis and charts. Enable awtarchy-data-analysis
  independently; the document package bundle does not install these libraries.
- Enable the awtarchy-research skill to encourage evidence-first upstream
  research before changes. Neither skill changes agent permissions.
- Each managed skill has a single Enabled/Disabled menu row. Highlight it and
  press Enter to toggle immediately, retaining the selection. User-owned or
  customized skills are shown as User-managed and left unchanged. Restart
  OpenCode after toggling. Toggle does not change installed packages.
- Disable the managed skill without uninstalling dependencies; remove individual
  managed packages through the extensions menu. Existing or customized skills
  and independently installed packages are preserved.

```bash
awtarchy ai extensions status
awtarchy ai extensions install
awtarchy ai extensions install data-analysis
awtarchy ai extensions search default
awtarchy ai extensions skill enable awtarchy-research
awtarchy ai extensions skill toggle awtarchy-documents
```

Restart OpenCode to refresh skill discovery. Use @awtarchy-documents or
@awtarchy-research to load the skill explicitly. In a prompt, reference a local
file with OpenCode's native attachment support. Use a model advertising vision
for visual structure; text-only models can still use OCR and PDF extraction
through their shell tool. Remote inference may receive attachment contents.
OCR and vision cannot replace calibrated CAD/vector geometry.

OpenCode also provides project instructions (AGENTS.md), plan/build agents,
persistent sessions, context compaction, snapshots, permissions and MCP
connections natively. Awtarchy uses those native mechanisms and does not add
automatic external data access.

## MCP connections and native plugins

Choose **Manage MCP connections** or **Manage OpenCode plugins** in AI
Management. No external server or plugin is installed or connected by default.

MCP servers expose tools and resources (for example GitHub/Gitea, documentation,
browser automation or a self-hosted search adapter). Use the menu to add a
trusted local command or remote URL globally, list runtime status, authenticate
with native OAuth, log out, and toggle or remove global server entries. The
global toggle preserves the server settings and credentials; project-specific
overrides are not changed. For commented JSONC or custom MCP schemas, use
native configuration. Use `/mcps` inside OpenCode for session-level controls.
Do not embed credentials in commands or URLs.

Native OpenCode package plugins extend the application itself. The menu
delegates listing, installation, update checking, updating and removal to the
native CLI. Review third-party source and prefer pinned versions or commits:
plugins and local MCP servers execute code under your account. No global
permission rules are altered. Local plugin discovery, exact plugin-ID toggles,
project scope and TUI-only configuration remain native.

```bash
awtarchy ai mcp
awtarchy ai mcp list
awtarchy ai mcp add context7 --global --url https://mcp.context7.com/mcp
awtarchy ai plugins
awtarchy ai plugins list
awtarchy ai plugins check
```

The Context7 command is an explicit example, not an automatically added service.
See [MCP registry](https://registry.modelcontextprotocol.io/),
[OpenCode MCP](https://opencode.ai/docs/mcp-servers/) and
[OpenCode plugins](https://opencode.ai/docs/plugins/).

## Desktop AI status indicator

The Quickshell bar shows a compact **Awtarchy AI** indicator only when the
read-only status snapshot is available. The bar displays a robot icon only.
Hover for a concise default-model, backend, residency and temperature summary;
click for the detailed flyout. The gear panel and Quick Settings → Awtarchy
both let you show or hide the AI bar icon. Quick Settings also opens AI
Management directly, even when the icon is hidden. Flyout display preferences
are saved with the same save icon as other flyouts. Lifecycle commands keep
their terminal output visible until you dismiss it; where multiple native
llama-server user services exist, select the specific unit instead of guessing. Merely installed Strata/Basalt commands remain
status-only. Selecting the indicator opens the managed **Awtarchy AI** flyout,
which shows configured providers and models, endpoint scope categories, service
state, and explicit unavailable states for active generation and RAM/VRAM
residency.

The indicator polls `awtarchy ai bar-status` at most once every 30 seconds and
stops that read-only process after 10 seconds. The snapshot may make one short
local API check for each eligible credential-free provider, one check of the
verified llama-server unit endpoint, and Ollama's native residency endpoint when
its service is running. It can also read Strata's native JSON launch status when
that CLI is installed. These checks never start, stop, download, adopt,
reconfigure, probe remote endpoints, or infer active generation. Native provider
IDs are user-selected and do not establish llama.cpp backend identity; the
llama.cpp status line uses only the verified systemd unit and its endpoint.
A served model is not evidence of RAM/VRAM residency, and Strata launch status is
not evidence of residency or active generation. Endpoint URLs, API keys and
credentials are not included in the status JSON. Opening a backend action launches
the existing guarded AI management command in the managed terminal, where its
confirmation, sudo, TTY and native Strata safeguards remain in force. When Ollama
positively verifies resident models, the flyout offers the existing guarded
`awtarchy ai models unload MODEL:TAG` action for those models; unloading does not
stop the Ollama service. Basalt remains detection and guidance only.

The flyout uses the same per-monitor sizing, capture preference, ownership and
close behavior as the other Awtarchy flyouts. Hyprland, Sway and Umbriel use
their existing managed renderers; physical screenshot/recording behavior still
requires compositor-specific runtime verification.

## Resume or start a new OpenCode session

The desktop entries are **Awtarchy AI Management** and **OpenCode** (native
`opencode --continue`, when installed). Installed alternate clients get their
own launchers too. These entries use Foot. OpenCode resumes according to
native session selection, not an Awtarchy session database. Use **New Session**
in AI Management or native OpenCode session controls to start a new conversation.
The installer registers installed clients and the AI Management shortcut.
Use `awtarchy ai launchers sync` or Repair / register application launchers
in AI Management to repair missing entries or register independently installed
clients without adopting package ownership. Existing stock managed launchers
are migrated; the retired New Session shortcut is removed only if it matches
an Awtarchy-owned, unmodified historical entry. Customized, independent,
symlinked and vendor entries are preserved. The default OpenCode
CLI theme is `system` with mode `system` in `cli.json` when no theme is already
configured. Existing themes and legacy/custom configuration are preserved.
Select Theme in OpenCode preferences or run `awtarchy ai preferences theme system`
to explicitly apply system colors to an existing installation. No sessions are deleted.
The native v2 shared user service owns session state and tool execution.
Resuming is not a guarantee that an interrupted turn continued running.

```bash
awtarchy ai launch --continue
awtarchy ai launch --new
```

Either command optionally takes an existing project directory. The original
`awtarchy ai launch [DIRECTORY]` behavior remains a normal native launch.
The Awtarchy-managed OpenCode desktop shortcut and Super+O add `--return-menu`:
normal OpenCode quit returns to AI Management in the same Foot window.
Back or q closes that launcher window. Ordinary terminal launches retain
native behavior, and failed OpenCode launches retain their exit status.
A redirected/noninteractive launch does not open a menu.

## OpenCode remote access (phone or browser)

In **AI Management → Remote access & sharing**, choose **Pair phone / browser
remotely (QR)**. OpenCode's native OpenTunnel feature generates a one-time
pairing link and QR in a dedicated opaque Foot window (both dark and light
color themes). Transparency is overridden only for that window, with no
changes to Foot configuration. Scan it in OpenCode Mobile or open the link
in a trusted browser, then close the pairing window to return to the menu.
Foot is required; failure to open the window is reported rather than silently
falling back to a translucent QR. Closing the window does not turn off remote
access. No Tailscale, NetBird, WireGuard, router forwarding, or separate
Awtarchy tunnel is required for this feature. It is separate from using
another machine's Ollama API.

```bash
awtarchy ai remote
awtarchy ai remote status
awtarchy ai remote pair
awtarchy ai remote disable
```

Remote pairing explicitly exposes the OpenCode server to the internet.
Upstream documents encrypted transport and password authentication; a
paired device can access native sessions and tools. The QR is sensitive,
single-use, and expires after five minutes. Awtarchy requires fresh consent
for every remote pairing, does not copy or store the link, and never enables
this feature automatically. The native service can start/restart and
remote configuration may stay enabled even if pairing fails. Disable it
explicitly when finished. The disable action changes only OpenCode's native
remote setting, which stops the shared service; restart OpenCode for local
use. A configured state is not proof of tunnel reachability or revocation
of all previously authenticated sessions. See
https://opencode.ai/docs/cli/web/ for native pairing and authentication details.
Older OpenCode versions without the pairing flag are reported as unsupported.
The actual phone connection requires a physical test.

## Optional inference server sharing

On a dedicated inference host, install a local Ollama backend, explicitly
start the service, and download the desired model. Open **Ollama inference
server sharing (LAN / VPN)** under **Remote access & sharing** in AI Management,
or run `awtarchy ai share`. Each sharing
and boot-policy row shows its current state; Enter toggles it with the existing
confirmation. Unknown/unmanaged state is never treated as disabled. VPN setup
and browser-openable documentation are separate actions. Awtarchy
requires the existing local Ollama API to listen only on loopback
(127.0.0.1:11434), and probes the version endpoint. It will not overwrite
a custom bind address, service configuration or firewall policy. The
reserved external port is 11435, forwarded to local 11434.

- **Trusted LAN:** Select an assigned RFC1918 IPv4 address and its connected
  /16–/30 subnet. The optional official socat package supplies a restricted
  TCP proxy running as a separate transient system service under a dynamic
  user. Only sources in that selected subnet are accepted. This is plain HTTP
  and is not authenticated. Anyone reachable in that subnet may call the
  full Ollama API, including downloading and deleting models. Do not use
  untrusted networks, expose it through a router or publicly forward it.
  The proxy survives terminal close/logout, but disappears on reboot.
- **Private Tailscale:** Install/start Tailscale and sign in using its native
  browser flow on the host and other devices. A Tailscale account/tailnet is
  required for this optional route. Restrict grants/ACLs to authorized
  devices first: Ollama has no application-level authentication, and all
  permitted peers can use the full API. The native Serve TCP forwarding
  entry is encrypted between tailnet nodes; it is persistent across reboots.
  The wizard prints the host's Tailscale address. It refuses an occupied
  reserved port, records the node identity, verifies the exact mapping
  and removes only its recorded forward. Never use Funnel. Do not edit
  the reserved mapping concurrently in native tools.
- **Private NetBird:** Join the same NetBird Cloud or self-hosted network on
  the host and client. The optional setup assistant recognizes existing
  connections and the standard Arch `netbird@main.service` or upstream
  `netbird.service`. If needed, it offers the community-maintained
  `netbird-bin` AUR package through the existing `aur-scan install` workflow.
  Use the native browser sign-in; configure a new self-hosted management URL
  through NetBird itself. Awtarchy does not collect keys or replace profiles.
  In NetBird Access Control, grant only the trusted source peer groups access
  to the inference host on TCP 11435. Review broad existing policies such
  as the default full-mesh policy; Awtarchy never edits them. The separate
  socat proxy binds the locally verified CGNAT IPv4 address and interface
  and restricts the source network. It does not use the public NetBird
  `expose` feature. Ollama remains unauthenticated. Stop this proxy before
  changing NetBird profiles. It survives logout but not reboot; NetBird boot
  enablement is independent of the proxy. Custom overlay address ranges
  outside 100.64.0.0/10 and ambiguous/nonlocal interfaces are not managed.
- **Native WireGuard:** No Tailscale, NetBird, vendor account or hosted relay
  is required. Use an existing WireGuard tunnel, including the Awtarchy
  Network/VPN flyout's user-owned `~/vpn/*.conf` profiles. AI Management
  lists active kernel WireGuard interfaces with uniquely assigned private
  IPv4 addresses, including /32 addresses. Select the local interface,
  host tunnel IPv4 address and one authorized client's tunnel IPv4 address.
  The separate interface-bound proxy accepts only that source /32. It does
  not change the tunnel, peers, profiles, keys, routes or firewall. A
  configured WireGuard tunnel and peer access rules remain prerequisites.
  The proxy survives logout but not reboot.
- **Boot policy:** Separately enable Ollama and the chosen VPN service at
  boot. These explicit options change only the service's boot policy, not
  its current running state. Disabling a VPN service at boot affects other
  uses of it. No network service is enabled by default. For unattended
  inference after reboot, the built-in persistent sharing path currently
  uses Tailscale; LAN, NetBird and native WireGuard proxies require restarting
  their share.

```bash
awtarchy ai share
awtarchy ai share status
awtarchy ai share lan-addresses
awtarchy ai share tailnet-setup
awtarchy ai share tailnet-start
awtarchy ai share boot ollama enable
awtarchy ai share boot tailscaled enable

# Alternative VPN: NetBird (on the inference host)
awtarchy ai share netbird-setup
awtarchy ai share netbird-start
awtarchy ai share netbird-status
awtarchy ai share boot netbird enable

# Alternative VPN: existing native WireGuard tunnel
awtarchy ai share wireguard-guide
awtarchy ai share wireguard-start
awtarchy ai share wireguard-status
```

Run these on the **inference host**, not a client. On another authorized
computer, choose Remote Ollama in guided setup and enter the displayed
`http://ADDRESS:11435` endpoint, or use `awtarchy ai configure remote`
with that actual URL. Verify the API from that computer with
`awtarchy ai status`. Local probe/Serve configuration success alone
does not prove cross-device reachability. Firewall rules, network policy,
VPN grants, device connectivity, sleep and power state remain the
operator's responsibility. OpenCode tools run on the client; remote
inference receives the relevant prompt and tool data.

Use the corresponding `awtarchy ai share lan-stop`, `tailnet-stop`,
`netbird-stop` or `wireguard-stop` action before removing the inference host's
packages. The NetBird and WireGuard stop actions stop only the inference
proxy, not the VPN. Stopping Ollama does not
remove persistent forwarding; disable the share if no longer wanted.
An independently created or modified forward is never adopted automatically.

### Conventional WireGuard setup guidance

If a tunnel is not already available, install the official
`wireguard-tools` package and follow the [WireGuard quick start](https://www.wireguard.com/quickstart/)
and [ArchWiki setup guide](https://wiki.archlinux.org/title/WireGuard).
Create and protect private keys separately on each device; exchange only
public keys. The following is an illustrative split-tunnel layout, not
ready-to-install profiles. Choose unused addresses and your actual keys
and reachable endpoint.

Host interface `wg0`: tunnel IPv4 10.77.0.1/24, listen UDP 51820,
client peer public key, and client AllowedIPs 10.77.0.2/32.

Client interface: tunnel IPv4 10.77.0.2/32, host peer public key,
host AllowedIPs 10.77.0.1/32, and Endpoint set to the actual reachable
host or VPN gateway UDP address/port. A client behind NAT can use
PersistentKeepalive = 25 when needed. Do not use a default route for
inference-only access. A separately reachable UDP VPN endpoint may require
manual router/firewall setup; CGNAT can require a reachable intermediary.
Never forward TCP 11434 or 11435 publicly. For a direct host tunnel,
no IP forwarding is needed to reach the local inference service.
Existing root-managed wg-quick profiles can be started at boot with
the native wg-quick@PROFILE.service; do not enable a second manager
for the same interface.

After the tunnel is working, run `awtarchy ai share wireguard-start` on the
host, select wg0, 10.77.0.1 and 10.77.0.2 (or your actual addresses), and
confirm the source restriction. Set the client's remote endpoint to
http://10.77.0.1:11435 for this example. Verify from the authorized peer.
Awtarchy does not create VPN credentials, automatically open any ports,
or configure router, firewall or routing policies.

References: [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve),
[NetBird Linux installation](https://docs.netbird.io/get-started/install/linux),
[NetBird access policies](https://docs.netbird.io/manage/access-control/manage-network-access),
[Ollama FAQ](https://docs.ollama.com/faq), [OpenCode CLI](https://opencode.ai/docs/cli).

## Resource management and removal

```bash
awtarchy ai models loaded
awtarchy ai models unload MODEL:TAG
awtarchy ai service stop
awtarchy ai doctor
```

The service starts only on request by default. Boot enablement and network
sharing are separately opted into through inference server sharing. Ollama normally unloads idle models after five minutes. Explicit
unload or service stop helps recover GPU memory before gaming. Service control
is local only. Installed backend packages do not prove acceleration; inspect
loaded model VRAM and Ollama logs. Local memory and disk readings do not
describe remote server capacity.

Uninstall through the AI component menu or
`awtarchy ai uninstall COMPONENT`. Only packages recorded as installed
through this user's AI management are eligible, with explicit confirmation.
Package removal additionally requires the original installation event to remain verifiable in pacman's configured log; manual removal/reinstall, manual same-version reinstall, or missing/rotated history invalidates automatic ownership. Dependency removal is not recursive. Awtarchy does not delete Ollama models,
OpenCode sessions, authentication files or configuration. A customized or
independently created desktop launcher is not removed. Explicit model
deletion is separate and requires confirmation.

This initial integration uses native OpenCode v2 provider discovery and
plain JSON global configuration. Existing unrelated keys are preserved;
legacy provider configuration and ambiguous or unsafe files are rejected.
OpenCode's theme, MCP, provider authentication and web-search settings
remain user-owned. Awtarchy changes only explicitly selected supported settings. To match Foot, open OpenCode and select the `system` theme
via `/themes`; this uses terminal colors without modifying existing themes.
Native MCP management is available through `awtarchy ai mcp` (see `--help`).
For example, use `awtarchy ai mcp add NAME --url URL` for a remote server, or
`awtarchy ai mcp add NAME --global -- COMMAND ARG` for a local one. Replace
placeholders with your own trusted server details. Use native OAuth or
configuration-based environment variable references for secrets; do not put
credentials into shell history. For self-hosted search, configure a trusted
SearXNG MCP server; SearXNG is not a built-in OpenCode web-search provider.
The native search provider can be configured via `/connect`, or disabled with
`"websearch": false` in OpenCode config. No search service is required. Awtarchy does not collect AI usage telemetry. OpenCode
and Ollama may have their own network features; use local models and review
upstream privacy and provider settings.

- [OpenCode configuration](https://opencode.ai/docs/config/)
- [OpenCode model discovery](https://opencode.ai/docs/models/)
- [Ollama Linux configuration and resource management](https://docs.ollama.com/faq)