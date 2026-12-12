# Security

The dashboard is for a trusted private LAN. It uses password authentication, Origin/Host checks and network restrictions. HTTP does not encrypt passwords or sessions. For access over an untrusted network use a secure tunnel/VPN; there is no built-in HTTPS listener. Never forward port 8088 to the public Internet.

Voice transport uses narrowly scoped Linux network capabilities to redirect traffic for explicitly selected, identity-verified speakers. Do not run the whole application as root or flush the host firewall. Review generated units with `linux/install_generic.py --prepare`; stop workers before changing network configuration.

The Mini compatibility profile depends on a known revoked intermediate certificate and firmware-specific trust behavior. Modern general-purpose TLS clients reject this hierarchy. Do not install it as a general system trust root. TLS file validation does not establish firmware acceptance, ongoing Google service availability or compatibility with future firmware. Private keys are generated/prepared locally and are excluded from exports.

Do not publish installation JSON, runtime/, logs, models, keys, HA/API tokens, Codex authentication, device OAuth/bootstrap data, audio or packet captures. Use the allowlisted source exporter and release audit. See [privacy](docs/en/privacy.md) / [prywatność](docs/pl/privacy.md).

Before enabling public issue reporting, repository maintainers should enable GitHub private vulnerability reporting. Report security issues through that private channel when available. Do not post credentials or exploitable private deployment details in public issues. This source package does not advertise an unconfigured email/contact address.

## AI, MCP and account status

Codex CLI, OpenAI API and DeepSeek API are independent authentication paths. The selected cloud provider can receive recognized text, configured context and relevant HA tool data. A local-first route does not enforce an allowlist on every AI-accessible MCP tool; expose only a trusted compatible server and review its permissions.

Treat the complete secret MCP URL as a credential. Stored API keys/URL tokens are not returned to the browser. Deleting a local key does not revoke it at its provider, and environment credentials must be changed on the host. Balance/limit metadata is for the authenticated LAN panel and can cover the entire account. Spoofoogle does not collect an OpenAI admin billing key for this feature.

Error diagnostics store only allowlisted categories, status and known provider codes, not raw SDK bodies, authentication headers or prompts. Last-error files are credential-fingerprinted private runtime data; account snapshots are cached in server memory. Keep both out of public releases. An uncertain HA action must be checked before repeating; a provider billing failure after dispatch is not proof that the action did not run.

A fresh application directory can reuse an existing Codex authentication/MCP configuration in the service user's `~/.codex`, outside the project. This is local account inheritance, not a credential supplied by the source package. Clean onboarding tests must isolate that external state as described in the installation guides; backups remain private and the normal installer does not silently delete a user's CLI account.

During explicitly armed device preparation, the helper permits only fixed clients3 OAuth and device-baseconfig endpoints, validates incoming endpoint/body/header framing even for cached replies, bounds requests/responses and verifies the selected LAN identity and live WAN isolation. Device-owned baseconfig and OAuth remain private installation data and are excluded from source archives.

## Downloadable speaker diagnostics

The authenticated LAN panel can export a bounded, allowlisted preparation report. It excludes credentials, OAuth bodies, raw logs, device/room names, network identifiers and conversation content. OS/firmware/software versions, service states, stage timings and public Google hostnames are included; users should review the file before sharing. No report is uploaded automatically. Do not attach raw capture/transport logs instead, and never include downloaded reports or runtime diagnostic history in source commits. Source-owned report catalogs are updateable; private preparation journals are user data preserved by the normal backup/update mechanism.

TLS diagnostic evidence exports public certificate metadata/fingerprints and syntactically valid public Google service hostnames; it excludes private keys, certificate subject/SAN values, arbitrary domains and LAN names. File/context snapshots do not establish device trust or prove exactly which bytes crossed the network.

The optional TLS message hook filters only initial ClientHello, ServerHello and numeric TLS alerts. It never retains raw handshake messages, random values, session IDs, resumption tickets, PSK identities/binders, key-share material or application payloads. Callback failures are isolated from TLS I/O. TLS policy and verification settings are not relaxed. Offer overlap and EOF are diagnostic observations, not proof of device certificate trust.
