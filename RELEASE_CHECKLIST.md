# Release checklist

- Run the full isolated Python suite, PL/EN browser checks and the onboarding journey.
- Check first sign-in, reload/resume, rerunning setup and equivalent edits in ordinary tabs.
- Exercise standalone voice/timers without HA and the optional shared MCP/HA room-binding path separately.
- On Gen1 and Gen2, verify the five-minute restart/capture instruction, Google Home volume action and explicit audible-response confirmation. Record model/firmware and separate observed hardware results from mocked tests.
- Confirm fresh installs enable transcripts with 24-hour retention, recordings remain disabled, and reruns preserve an explicit opt-out.
- Check factory-reset identities, inactive-profile removal and no OAuth transfer between speakers.
- Review both READMEs and EN/PL guides for consistent behavior; keep all real room names, addresses and account data out of examples.
- Verify fresh dependency installation and selected model download/synthesis separately.
- Exercise installer --dry-run; inspect generated systemd units without installing on a production host.
- Export to a new directory with tools/build_source.py and verify tools/audit_release.py and SOURCE_MANIFEST.json.
- Confirm no credentials, personal installation data, weights, recordings, packet captures or git history are included.
- Keep MIT source licensing separate from third-party/model licenses.
- Describe firmware/TLS limitations and require per-device voice confirmation.
- Enable private vulnerability reporting on the destination GitHub repository.
- Publish only the clean export. Never upload the working installation directory.

See [development](docs/en/development.md) / [praca nad kodem](docs/pl/development.md).
