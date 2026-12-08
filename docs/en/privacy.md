# Privacy and data flow

Audio is decoded and transcribed locally by Whisper; Piper synthesizes the response locally. The selected AI backend receives recognized text, conversation context and the configured household/device information needed for a request. HA requests go to the configured MCP endpoint. Cloud AI and web search follow the selected provider's policies. Local STT/TTS does not make the entire system offline.

Device preparation may explicitly request one bounded retrieval of that device's own Google bootstrap/OAuth data. This local device-specific cache is necessary for the compatibility path. It is not included in source exports and must not be shared. Normal source installation does not include anyone's Google, ChatGPT, API or HA account.

Recordings and saved diagnostic transcripts are off by default. Optional diagnostic capture has retention controls; temporary audio can exist during processing. Operational metrics and timer state are stored locally under runtime/, and logs are bounded. Review Settings and Diagnostics before enabling capture.

The dashboard stores its password hash in runtime/panel_auth.json. API/MCP secrets are stored locally with restrictive permissions and omitted from dashboard responses. Codex maintains its own authentication storage. Browser UI language and speaker selection are browser preferences, not AI credentials.

Backups of an installation contain sensitive data. Use tools/build_source.py for a public source export, inspect its manifest, and run tools/audit_release.py. A .gitignore alone does not remove previously committed data or redact an archive. If a secret was published, revoke it and remove it from history; do not merely delete the current file.
