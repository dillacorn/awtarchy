# Privacy

Awtarchy is a local open-source desktop utility. Current versions do not collect or submit failure reports, create automated GitHub issues, or use the former hosted reporting service. Local logs and `awtarchy troubleshoot` remain available for manual troubleshooting; nothing in those diagnostics is automatically uploaded.

Installation, maintenance and optional applications can contact their configured package repositories, upstream sources and update provider. GitHub is the default public update source; a private Gitea source is optional. Network providers have their own privacy practices. Keep private update credentials and local diagnostics private, and review any information before sharing it manually.

Optional AI clients, model providers, web search and third-party MCP or plugin integrations have their own network and data-handling behavior. The custom desktop MCP bridge is disabled until the user explicitly selects a scope; it can share approved ordinary project text and aggregate diagnostics with the selected client. An optional OpenAI Secure MCP Tunnel uses a user-provided runtime credential and outbound transport only. It creates no Awtarchy-hosted service. The local activity log stores bounded operation metadata, and proposed edits and backups are stored in private local state. No remote shell is exposed. Ordinary project text can still contain secrets; review the chosen scope and provider before connecting. Disable the local scope or stop the tunnel to refuse new access. See the [AI management guide](docs/AI_MANAGEMENT.md).

Optional Ollama inference sharing requires explicit consent. LAN sharing uses unencrypted HTTP on a selected private subnet; Tailscale Serve is limited to permitted tailnet peers and requires the optional Tailscale account; NetBird sharing binds the selected connected peer interface and uses the existing NetBird Cloud or self-hosted network's access policies. Native WireGuard sharing uses an already configured tunnel and restricts the proxy to one selected private peer IPv4 address; no VPN keys or profiles are modified. None adds Ollama API authentication. Authorized reachable devices can perform model operations; restrict access and disable unused shares. Awtarchy does not automatically configure public ingress, router forwarding or firewall rules. Remote inference may receive prompts and tool data.

Older releases may still contain the retired reporting client. Updating the managed configuration removes that client; existing pending report files are not automatically submitted or deleted. The source change does not itself decommission previously deployed external services.



## Optional VAUR advisory checks

Recommended at new interactive setup (Yes is the displayed default after
explaining the lookups); existing users choose once. No unattended or silent
consent. Enabling this option or explicitly viewing a package report contacts
the public official AUR RPC and VAUR package-report service, sending requested
AUR package names (and normal HTTPS connection metadata). Awtarchy does not
send the full installed-package inventory, private files, credentials or
build contents. Results may be cached locally for five minutes by package
version. The choice is recorded under `~/.local/state/awtarchy/` as
`vaur-advisory.enabled` or `vaur-advisory.disabled`. Disable checks in AUR
Security or with `awtarchy aur-security disable`; refusal is remembered.
VAUR's public reports are advisory version-level information, not a
cryptographic attestation of the code aur-scanner builds.
