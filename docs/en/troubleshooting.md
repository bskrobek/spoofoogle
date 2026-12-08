# Troubleshooting

| Symptom | Check |
| --- | --- |
| No speakers found | Same L2 subnet; mDNS/UDP 5353; guest/client isolation; correct interface; HA Cast discovery. Do not select a device by name alone. |
| Service runs but speaker is not ready | Open its setup state and perform a real voice question. Process status alone does not establish a working S3 connection. |
| Google says it cannot reach the Internet | Check the device's preparation/bootstrap state and current transport logs. Repeat its guided preparation when required. Do not enable unrestricted WAN bypass as a workaround. |
| S3 rejects the CA | Firmware may reject the compatibility chain. Check clock, chain audit and the exact device test. A clean file audit cannot override firmware trust. |
| Auxiliary play/www Google API TLS rejection, but speech works | Inspect diagnostics; auxiliary service failures do not establish that the main voice path is broken. Do not replace working S3 certificates for this reason alone. |
| Model download fails | Check disk space, DNS/HTTPS access to Hugging Face and the selected voice/model. Downloads are bounded and checked before activation. Stop downloads before moving an incomplete model aside, then retry. |
| Missing Whisper model | Download it in Speech and rooms before saving the selection. A clean export intentionally contains no weights. |
| Wrong response language | Set response language and matching Piper voice; recognition and UI language are separate. Check speaker overrides and custom context/end phrases. |
| Home Assistant fails | Check the MCP endpoint, token and required custom tool interface. Do not replay an action after a timeout: it may already have executed. |
| Two speakers answer / wrong room wins | Test with one turn at a time; compare sanitized arbitration timestamps and speaker identities. Gain and acoustics affect selection. Never solve this solely with a permanent room priority. |
| Timer cancellation unconfirmed | Speak near the timer's owning speaker. Native cancellation requires its active voice session. Remote cross-speaker cancellation is not available. |

Useful commands:

```bash
systemctl status mini-panel mini-device-manager
journalctl -u mini-device-manager -n 100 --no-pager
.venv/bin/python -m pip check
```

Logs may contain local addresses and device identity. Review and redact before sharing; do not attach runtime/, credentials, bootstrap/OAuth files, recordings or packet captures to a public issue. Include OS/Python, Gen1/Gen2, firmware version if known, exact steps and whether the speaker actually answered. Automated tests are not proof of compatibility with an untested device/firmware.
