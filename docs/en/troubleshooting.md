# Troubleshooting

For the normal setup sequence, use the [first-run guide](first-run.md). Expand **Details and diagnostics** on the speaker card for technical state; follow the single current instruction above it.

| Symptom | Check or next action |
| --- | --- |
| No speakers found | Same L2 subnet; mDNS/UDP 5353; guest/client isolation; correct server interface; speaker paired and controllable in Google Home. Discovery itself does not require HA. |
| Google Home pairing fails while Spoofoogle runs | Use the wizard's pause action and wait for interception to stop. Check other Spoofoogle servers and router Internet restrictions before pairing. |
| A second speaker fails after configuring the first | The original scan may be over five minutes old. Preparation attempts fresh discovery for an unprepared device; if it still fails, scan again and select the current identity. Restarting the whole wizard is unnecessary. |
| No OAuth request after a restart | Start that speaker's download window before the restart. After boot, open **that exact speaker in the Google Home app and change its volume**, then ask a short question while the five-minute countdown is running. Check LAN reachability and current IP too. |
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
| No transcript in the panel | Fresh installs save transcripts for 24 hours; upgrades preserve older choices. Check transcript saving, expiry and retention in Settings. An expired/deleted transcript cannot be recovered by enabling storage later. |

## OAuth timing and the Google Home volume control

Gen1 may boot and even establish voice transport before the expected OAuth request arrives. In an observed setup, the request arrived after changing that speaker's volume in Google Home; the helper then saved an HTTP 200 response. This is a practical setup step, not proof that volume changes always cause OAuth on every firmware.

Use the current five-minute window, not a previous attempt's timer. The countdown stops early when the required data is saved; complete the voice test and audible-response confirmation afterwards. If capture repeatedly fails despite LAN reachability, include the sanitized preparation phase, generation and timing in a bug report. Do not share the OAuth response.

## Service checks and reporting

```bash
systemctl status mini-panel mini-device-manager
journalctl -u mini-device-manager -u mini-panel -n 100 --no-pager
.venv/bin/python -m pip check
```

Logs may contain local addresses and device identity. Review and redact before sharing; do not attach runtime/, credentials, bootstrap/OAuth files, transcripts, recordings or packet captures to a public issue. Include OS/Python, Gen1/Gen2, firmware if known, exact steps and whether the speaker actually answered. Automated tests are not proof of compatibility with an untested device/firmware.
