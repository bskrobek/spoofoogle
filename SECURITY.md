# Security

The dashboard is for a trusted private LAN. It uses password authentication, Origin/Host checks and network restrictions. HTTP does not encrypt passwords or sessions. For access over an untrusted network use a secure tunnel/VPN; there is no built-in HTTPS listener. Never forward port 8088 to the public Internet.

Voice transport uses narrowly scoped Linux network capabilities to redirect traffic for explicitly selected, identity-verified speakers. Do not run the whole application as root or flush the host firewall. Review generated units with `linux/install_generic.py --prepare`; stop workers before changing network configuration.

The Mini compatibility profile depends on a known revoked intermediate certificate and firmware-specific trust behavior. Modern general-purpose TLS clients reject this hierarchy. Do not install it as a general system trust root. TLS file validation does not establish firmware acceptance, ongoing Google service availability or compatibility with future firmware. Private keys are generated/prepared locally and are excluded from exports.

Do not publish installation JSON, runtime/, logs, models, keys, HA/API tokens, Codex authentication, device OAuth/bootstrap data, audio or packet captures. Use the allowlisted source exporter and release audit. See [privacy](docs/en/privacy.md) / [prywatność](docs/pl/privacy.md).

Before enabling public issue reporting, repository maintainers should enable GitHub private vulnerability reporting. Report security issues through that private channel when available. Do not post credentials or exploitable private deployment details in public issues. This source package does not advertise an unconfigured email/contact address.
