# Release checklist

- Run the full isolated Python suite and PL/EN browser checks.
- Verify fresh dependency installation and selected model download/synthesis separately.
- Exercise installer --dry-run; inspect generated systemd units without installing on a production host.
- Export to a new directory with tools/build_source.py and verify tools/audit_release.py and SOURCE_MANIFEST.json.
- Confirm no credentials, personal installation data, weights, recordings, packet captures or git history are included.
- Keep MIT source licensing separate from third-party/model licenses.
- Describe firmware/TLS limitations and require per-device voice confirmation.
- Enable private vulnerability reporting on the destination GitHub repository.
- Publish only the clean export. Never upload the working installation directory.

See [development](docs/en/development.md) / [praca nad kodem](docs/pl/development.md).
