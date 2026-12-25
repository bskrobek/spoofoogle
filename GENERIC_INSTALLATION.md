# Generic installation

Start with [English installation](docs/en/installation.md) or [instalacja po polsku](docs/pl/installation.md). The supported starting point is Ubuntu 24.04+/Debian 13 with Python 3.12+, systemd and Google Home Mini Gen1/Nest Mini Gen2 on a reachable private LAN.

Run `bash install.sh --dry-run` to review first‑install choices without changes. Codex CLI is the default; `--ai-backend openai`, `--ai-backend deepseek` **or** `--ai-backend ollama` are explicit experimental alternatives. Credentials are configured after installation. Pair speakers in Google Home before running the first‑run wizard; HA can be added later.

Provider/model settings are in AI connections; Whisper/Piper and local commands have their own settings. The wizard and normal tabs use the same saved configuration. Installer reruns preserve existing settings/password/privacy choices and are not a factory reset. Runtime configuration belongs to the installing user and is never part of a public source release.
