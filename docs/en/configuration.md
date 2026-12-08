# Configuration

## AI and Home Assistant

The default backend is **Codex CLI with your own ChatGPT sign-in**. A new installation automatically installs the pinned official CLI when none is available, checking the release SHA-256 digest. An existing CLI and its account configuration are preserved. In **AI → Codex CLI**, complete sign-in with your own account.

Configure a compatible HTTP MCP server named `home-assistant` in that service user's `~/.codex/config.toml`. The server must expose the custom `ha_*` tools listed in README, including room/device discovery and `ha_get_skill_guide`. The built-in HA MCP interface is not a drop-in replacement. Use your MCP server's documentation for its endpoint, token and HA access. Use HTTPS for connections outside the trusted LAN. Do not copy another user's auth.json.

**OpenAI API is an optional experimental backend.** Automated adapter tests exist; complete physical-speaker voice operation has not been confirmed. To try it, select **AI → OpenAI API**, enter your key, choose an available model, supply the MCP URL/token, run **Check API and MCP**, and save. This check verifies access and tool discovery, not physical operation or billing balance. API usage is billed separately from ChatGPT. The OpenAI form's MCP fields configure the local API client; Codex MCP settings remain separate.

## Adding speakers

1. Add your speaker to HA's Google Cast integration and assign its device to a room in HA.
2. In Spoofoogle, check **Settings → Network**. Verify interface, server address, subnet and router identity. The project does not choose between ambiguous routes automatically.
3. In **Speakers**, scan and select a supported Mini. Identity uses UUID/MAC and HA device binding, not a speaker name alone. Check the connection and room assignment.
4. Start preparation. If prompted, explicitly permit the one-time retrieval of this device's own bootstrap/OAuth configuration. Follow the bold instructions, including unplugging for 10 seconds when requested. A factory reset removes device state; repeat preparation if needed.
5. Say “Hey Google” and ask a short question at this speaker. Confirm whether the response was audible and error-free. Files being present or a running worker do not prove voice readiness.
6. Repeat for other speakers. Each keeps its own context and transport resources. Select **All speakers** for defaults or a specific speaker for overrides.

Speaker discovery uses local Google Cast mDNS advertisements and the speaker's own name. Room assignment comes from Home Assistant's area registry, matched by the Cast UUID. The display name is saved separately from the stable HA area/device IDs; renaming a speaker does not move it to another room. Without the Google Cast integration in HA, network discovery can still find the speaker, but preparation stops with a specific integration message.


Normal answer delivery does not require successful auxiliary `play.googleapis.com` logging. Auxiliary failures belong in diagnostics; failures of the native S3 voice connection affect readiness. Do not change working S3 certificates just to remove an auxiliary message.

## Speech

**Speech and rooms** separates recognition language, response language and dashboard language. Install the desired Whisper model before selecting it. `tiny/base` need less memory; larger models may improve recognition at higher latency. Automatic language detection can misidentify short commands. The recognition prompt is vocabulary guidance, not a command or transcript replacement.

Select a response language and a matching Piper voice together. Download, listen to the browser sample, then save. Existing speaker overrides keep their settings. Changing language does not translate custom end phrases, room aliases or household context: edit those yourself. HA Assist uses the configured speech language unless explicitly overridden in advanced local policy. Music rules have their own language selection.

Native countdown timers are per speaker. Use a number and unit, e.g. “set a timer for two minutes”. Use a name for multiple timers. Stopping a native timer requires the owner's active voice connection; stopping a timer on another speaker is not implemented. An unconfirmed cancellation remains unconfirmed and is not reported as physically completed. No Cast replacement alert is enabled by this release.

Arbitration reduces duplicate answers but cannot guarantee that the physically closest microphone wins: firmware gain, acoustics and timing differ. Test adjacent rooms with real speech; report reproducible examples and sanitized diagnostics.
