# Troubleshooting

For the normal setup sequence, use the [first-run guide](first-run.md). Expand **Details and diagnostics** on the speaker card for technical state; follow the single current instruction above it.

| Symptom | Check or next action |
| --- | --- |
| No speakers found | Same L2 subnet; mDNS/UDP 5353; guest/client isolation; correct server interface; speaker paired and controllable in Google Home. Discovery itself does not require HA. |
| Google Home pairing fails while Spoofoogle runs | Use the wizard's pause action and wait for interception to stop. Check other Spoofoogle servers and router Internet restrictions before pairing. |
| A second speaker fails after configuring the first | The original scan may be over five minutes old. Preparation attempts fresh discovery for an unprepared device; if it still fails, scan again and select the current identity. Restarting the whole wizard is unnecessary. |
| No OAuth request after a restart | Start the download window before restart, then ask a short question during its five-minute countdown. Check Google Home availability, LAN reachability and current IP. **For Gen1**, if the request is still missing, try changing that speaker’s volume in Google Home while the window remains open and ask again. This is an optional bootstrap/OAuth workaround, not a TLS certificate operation. |
| The OAuth countdown expired | Repeat preparation/download for that speaker. A later question does not reopen capture. A power restart is sufficient; do not factory-reset just for this error. |
| TLS files ready but device data missing | These are separate checks. Preparation automatically handles shared TLS; use the permitted one-time download for the speaker's own missing bootstrap/OAuth data. |
| Speaker answered but preparation still waits | Check whether it is waiting for OAuth or for your audible-response confirmation. Voice delivery and OAuth capture are separate. If awaiting confirmation, accept only an actually audible, correct answer. |
| A configured speaker waits for a voice connection after reboot | A saved test is historical. Ask a new question and check current transport readiness; a running process alone is not proof of an active voice connection. |
| Google says it cannot reach the Internet | Check the device's bootstrap/preparation state and current transport logs. Repeat its guided preparation when required. Do not treat an Internet bypass as proof that the local voice path works. |
| S3 rejects the CA | Firmware may reject the compatibility chain. Check the clock, chain audit and exact device test. A clean file audit cannot override firmware trust. |
| Auxiliary play/www Google API TLS rejection, but speech works | Inspect diagnostics; auxiliary failures do not establish failure of the main voice path. Do not replace working S3 certificates for this reason alone. |
| No HA rooms / MCP check fails | HA can be skipped for standalone conversations/timers and local rooms. For HA, save the full MCP URL with its secret path where applicable, check required custom tools, then refresh rooms. The HA dashboard URL is not the MCP endpoint. |
| Speaker cannot bind to HA | Add Google Cast in HA and check the Cast UUID/device/area assignment. Stop this speaker before changing HA mode or writing its HA room. Local names are not identity matching rules. |
| An old duplicate remains after a factory reset | Scan again and select the new UUID. Stop/remove the inactive old profile in Spoofoogle. Removal does not delete the Google Home/HA device, and OAuth is not copied to the replacement. |
| Model download fails or a model is missing | Check disk space and DNS/HTTPS access to Hugging Face. Download the chosen model in Speech and rooms before saving the selection. Stop an active download before moving incomplete files. A clean source export contains no weights. |
| Wrong response language | Save response language and a matching Piper voice; recognition and UI languages are separate. Check speaker overrides, custom context and end phrases. |
| HA action times out | Check MCP connectivity and entity exposure to Assist for the local route. A timeout does not prove that the action failed; check the device state before repeating an actuator command. |
| Two speakers answer / farther speaker wins | Test one turn at a time; compare sanitized arbitration times and device identities. Firmware gain and acoustics affect selection. A permanent room priority merely shifts the problem. |
| Timer cancellation unconfirmed | Speak near the timer's owning speaker. Native cancellation requires its active voice session. Remote cross-speaker cancellation is not available. |
| No transcript in the panel | Fresh installs save transcripts for 6 hours; upgrades preserve older choices. Check transcript saving, expiry and retention in Settings. An expired/deleted transcript cannot be recovered by enabling storage later. |
| API activity says No API credit | Open the provider billing page. OpenAI `credit_balance_exhausted`/DeepSeek 402 differ from temporary request limits. A model-list/access check does not verify credit. |
| Codex model is missing from Responses | Choose provider and model together in AI Assistant → Connections. Responses contains effort/style. |
| Delete API key is disabled | There is no file-saved key for that provider, or it comes from the server environment. Deleting a saved key does not change the selected backend. |
| No daily Codex quota or token data | Displayed durations come from the CLI, commonly five hours/week. Daily token activity is optional; account totals include other sessions. |
| English UI shows a Polish spoken timer example | Check the recognition-language label. PL Whisper uses PL phrases independently of UI language; custom commands are user data. |
| Firmware version is unknown | Run a new scan with the device reachable on LAN. Metadata is best-effort/read-only; this is not a firmware installer. |
| A long page seems to refresh | Normal polling preserves forms, focus, selection and expanded details. Report the exact page/section and reproduction if those reset. |
| Shared voice settings are rejected | Check each speaker override: the Piper voice must match its response language. Conflicts are rejected before saving; fix the conflicting override or keep a matching shared choice. |
| A settings save was interrupted | Initialization recovers an unfinished settings transaction from its private backup. Keep runtime/settings_transaction.json and settings_backups private; do not delete pending recovery data to bypass a failure. |
| A push to main does not appear in Updates | The updater installs published versioned GitHub Releases, not branch commits. The release needs the verified archive, metadata and checksums; see the update guide. |
| New data is retained after a failed release | Rollback restores the prior live configuration and keeps new/replaced objects in the update backup's rollback-new-data directory. Use quarantine.json to identify original paths; inspect compatibility before restoring them manually. |

## OAuth timing and the Google Home volume control

Gen1 may boot and even establish voice transport before the expected OAuth request arrives. In an observed setup, the request arrived after changing that speaker's volume in Google Home; the helper then saved an HTTP 200 response. This supports an optional troubleshooting tip for Gen1 when OAuth is missing after restart; it does not make volume changes a required step for Gen1/Gen2. It concerns a device OAuth request/configuration response, not issuing or generating TLS certificates, and may not help on every firmware.

Use the current five-minute window, not a previous attempt's timer. The countdown stops early when the required data is saved; complete the voice test and audible-response confirmation afterwards. If capture repeatedly fails despite LAN reachability, include the sanitized preparation phase, generation and timing in a bug report. Do not share the OAuth response.

## Service checks and reporting

```bash
systemctl status mini-panel mini-device-manager
journalctl -u mini-device-manager -u mini-panel -n 100 --no-pager
.venv/bin/python -m pip check
```

Logs may contain local addresses and device identity. Review and redact before sharing; do not attach runtime/, credentials, bootstrap/OAuth files, transcripts, recordings or packet captures to a public issue. Include OS/Python, Gen1/Gen2, firmware if known, exact steps and whether the speaker actually answered. Automated tests are not proof of compatibility with an untested device/firmware.

### API billing and request limits

**No API credit** means the provider explicitly reported exhausted credit (OpenAI `credit_balance_exhausted`, DeepSeek HTTP 402). **Spending limit** and **API credit / quota** identify billing restrictions; **Request limit** means a temporary request-rate limit. Check provider billing or wait as indicated. These errors appear in activity/diagnostics and AI connection status, with a matching spoken reply. The latest provider error clears after a successful voice API response or a key change; a model-access check does not verify credit. Earlier activity without a saved error code remains a generic API error. After an HA action was dispatched, an unconfirmed-action warning takes priority; check the device before repeating. Logs retain only allowlisted categories/status/codes, never the raw provider message.

### Timer sound test

Gen1/Gen2 use native timers. Their create/stop commands are sent inside a voice conversation, so selecting a speaker does not enable an out-of-session panel sound test. The Timers page shows a five-second spoken test using that speaker’s configured command phrases and seconds unit. Wake the selected speaker, say the shown command, wait for the ring and use the shown stop phrase. The old three-second panel test belongs to the legacy local/Cast timer transport and is not offered for native speakers.
