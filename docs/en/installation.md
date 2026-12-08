# Installation

Use a normal, unprivileged user on Ubuntu 24.04+ or Debian 13. The project directory must belong to that user. Python 3.12+ is required; Debian 12's default Python does not satisfy this. Use a separate interpreter with `--python /absolute/path/python3.12` rather than replacing the system Python. Runtime installation does not need Node.js.

**Speaker setup:** first configure each speaker in the **Google Home app** and connect it to Wi-Fi. Spoofoogle does not replace initial Google Home pairing. Keep speakers and the server on the same local network.

After successful Spoofoogle preparation and voice testing, you can block the speaker's Internet access on your router. Allow local discovery and communication with Spoofoogle and Home Assistant. Do not isolate it from the LAN. The server still needs Internet for cloud AI and downloads. Repeating device preparation may require adjusting router rules for its guided temporary configuration download.

1. Extract the source into your chosen directory and inspect the plan:
   ```bash
   bash install.sh --dry-run --speech-language en --whisper-model base
   ```
2. Install:
   ```bash
   bash install.sh
   ```
   The script asks for speech language/model and a dashboard password. It uses sudo only for apt and installing systemd units. Python libraries and models live inside the project. Network detection generates configuration; ambiguous routes/interfaces must be resolved in Settings. It does not factory-reset or automatically enroll speakers.
3. Open `http://SERVER_LAN_IP:8088` from the trusted LAN. Choose EN/PL and sign in. Browser language is saved only in that browser.
4. Configure AI and HA as described in [configuration](configuration.md), then discover and prepare one speaker before adding others.

The default AI backend is Codex CLI. If no CLI is found, the installer downloads the pinned official package, verifies SHA-256, installs it under `~/.local/lib/mini-codex-VERSION` and creates `~/bin/codex`. An existing CLI is kept. Sign in through the panel after installation; authentication is not automated or copied. Configure the service user's Home Assistant MCP connection before preparing speakers.

OpenAI API is an experimental opt-in: `bash install.sh --ai-backend openai`. Physical-speaker voice operation has not been confirmed for that backend. On rerun, an existing backend selection is preserved; change it in the panel.

## Options

```bash
bash install.sh --speech-language pl --whisper-language pl --whisper-model small
bash install.sh --speech-language de --piper-voice de_DE-thorsten-medium
bash install.sh --skip-system-deps --no-services
```

`--skip-system-deps` assumes prerequisites are already installed. `--no-services` prepares files without installing/enabling systemd services. `--skip-models` is for packaging/testing; voice service is not ready until models are downloaded. `--dry-run` performs no installation, writes, downloads or service changes. `--yes` suppresses speech questions; a first unattended install requires `SPOOFOOGLE_PANEL_PASSWORD` in the environment (at least 12 characters). Supply it through your own secret manager or hidden shell prompt, not a command containing the literal password.

Prerequisites installed by apt: python3-venv, python3-dev, build-essential, iproute2, nftables, libsndfile1 and ffmpeg. A custom Python may also need its matching venv/dev packages.

Models are selected from a bounded public catalog. Piper downloads use a fixed repository revision, sizes and checksums, followed by a synthesis check. Whisper downloads resolve an explicit repository revision and are loaded locally before publication. Downloaded model provenance is saved beside the weights. Read the selected Piper model card before redistributing it.

Existing preferences and password are preserved on rerun. Change installed speech choices in the dashboard. Back up the entire installation privately before updating; a clean source release is not a settings backup. Stop workers before replacing runtime code, preserve local configuration/model/runtime directories, then restart services and repeat a voice test.

## Service checks

```bash
systemctl status mini-panel mini-device-manager
journalctl -u mini-device-manager -n 100 --no-pager
```

Do not run the application as root or apply broad firewall flush commands. Each speaker receives scoped transport resources. Keep host and speakers on the same L2 LAN, allow mDNS, and reserve the server address in DHCP. Details: [troubleshooting](troubleshooting.md).

## Stop or remove

Stop speaker handling from the panel first, then:

```bash
sudo systemctl disable --now mini-device-manager.service mini-panel.service
```

Verify scoped speaker rules have been removed before deleting files. To remove the units, remove only `/etc/systemd/system/mini-device-manager.service` and `/etc/systemd/system/mini-panel.service` after checking their ExecStart points at this installation, then run `sudo systemctl daemon-reload`. Optional legacy voice/network units exist only after legacy migration and need separate review. Preserve private backups if needed; deleting the project also deletes its local device configuration and model files.
