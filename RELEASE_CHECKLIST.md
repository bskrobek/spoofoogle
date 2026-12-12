# Release checklist

## Behavior and documentation

- Run the full isolated Python suite and the PL/EN browser checks listed in [development](docs/en/development.md) / [praca nad kodem](docs/pl/development.md).
- Run the backend translation guard and expanded EN UI audit. Verify PL spoken examples are explicitly labelled rather than translated into commands the saved profile cannot match.
- Check provider/model selection together in Connections for Codex CLI, OpenAI API and DeepSeek API. Verify shared model scope, legacy Codex behavior, per-speaker effort/style and accurate overview values.
- Check independent provider keys/models, saved/draft-key separation, revision conflicts, deletion without backend switching and a disabled deletion button without a file-saved key.
- Mock credit exhaustion, spending/quota restrictions, rate limits, authentication errors and outages. Verify activity, diagnostics, connection status and spoken PL/EN messages; preserve action-uncertainty precedence and no write replay/fallback.
- Verify balance/limit reads use the saved account with a 60-second cache, report actual Codex windows/optional UTC token activity and never imply account-wide data is Spoofoogle-only. Keep OpenAI billing access separate from its standard project key.
- Check first sign-in, wizard reload/resume, previous-step navigation, locked completed steps and explicit rerun without losing durable configuration.
- Exercise standalone voice/timers without HA and the optional MCP/HA room-binding route separately. Check both documented HA-MCP endpoint paths and that a verified connection enables local HA only when no preference exists.
- On Gen1 and Gen2, verify five-minute restart/capture and explicit audible-response confirmation. Verify the device-specific baseconfig response and OAuth capture. Record model/firmware and keep observed hardware evidence separate from mocked tests.
- Verify Cast identity after a factory reset, inactive-profile removal, room display names/stable IDs, explicit HA mapping and no OAuth transfer between speakers.
- Check read-only firmware/build metadata and its unavailable/cached states.
- Verify native Timers offers actual-profile voice-test instructions, not an unavailable Cast test. Test separate timers and unconfirmed cancellation without claiming remote cross-speaker support.
- Confirm background refresh preserves forms, revisions, focus, reading selection and open details. Run `npm run test:ui:unit` and `ui_room_selection_smoke.cjs` for HA-first rooms, explicit local choices and aligned forms.
- Check pause progress and confirmed network cleanup. Continuing Google Home setup must leave speakers stopped until their test; rechecking an already active speaker must not restart it or accept historical response counters.
- Test device-specific baseconfig before OAuth, strict endpoint validation for cached private replies, bounded reconnect hints and separate no-S3/no-audio/no-response errors.
- Verify explicit installer speech flags skip only their own prompts, the dashboard password is still requested, and external Codex sessions/settings are documented separately from application data.
- Confirm fresh installs enable transcripts with six-hour retention, recordings remain off and reruns preserve an explicit opt-out.
- Review both READMEs, all EN/PL guides, the backend contract and generated diagrams/screenshots for consistent behavior. Artwork must use synthetic data only.

- Reject conflicting shared/speaker voice settings before writing. Simulate partial writes, failed readback, interrupted recovery and cleanup/audit failures after a committed save.
- Check rollback of new data and changed file/link/directory types. Preserve displaced data outside live configuration and verify repeated recovery never follows a retained symlink.
- Verify a second installer run recognizes all four owned units, and cancel-all handles an empty timer store without attempting native cancellation through Cast.
- Verify command/instruction catalog updates preserve language-scoped edits, migrate old endings, and keep factory/user data ownership separate.
- Check the seven-language instruction, music, API-error, retry and system-message catalogs. Preserve message IDs/placeholders/spaces and user text; confirm every source asset is exported, updater-owned and visible in worker snapshots.

## Packaging and publication

- Verify fresh dependency installation and selected model download/synthesis separately from source tests. Exercise installer `--dry-run` and inspect generated units without installing on a production host.
- Export into a new directory with `tools/build_source.py`, then verify `tools/audit_release.py` and `SOURCE_MANIFEST.json` on that export.
- Inspect manifest/archive and run a private identifier denylist if available. Exclude credentials, device configuration, account caches/errors, logs, weights, recordings, packet captures and git history.
- Keep MIT source licensing separate from third-party/model licenses. Retain the firmware/TLS limitations and require per-device voice confirmation.
- Enable private vulnerability reporting on the destination GitHub repository.
- Publish only reviewed clean source after explicit release approval. A local edit, test, export or Ubuntu deployment is not publication authorization.

## Updater release gate

- Merge a reviewed release PR into `main` before tagging; bring released changes back to `develop`. Configure GitHub branch protection separately as described in [the branch flow](docs/en/development.md#branch-and-release-flow).
- Follow [the release workflow](docs/en/updates.md#release-compatibility-and-publishing); align version files with tools/prepare_release.py before committing/tagging.
- Run **Publish tested release** for an existing tag. Require the exact tagged commit to pass Python 3.12/3.13, browser tests, source export and privacy audit before a write-enabled publish job runs.
- Keep assets private in a draft until uploaded bytes are verified. Retry drafts only; never overwrite a public release or reuse its tag. Use prerelease suffixes for test versions.
- Exercise a real update on a separate Ubuntu/Debian installation: preserve OAuth, speaker identities, HA mapping, AI credentials, transcript settings and models; confirm startup and a spoken response. Test startup failure/rollback and interrupted recovery in isolation.
- Schema/protocol/service changes need a separately tested migration or administrator upgrade; do not offer unsupported releases as automatic updates.

- Test draft publication with a tag endpoint returning 404: use release IDs for metadata/final publication and asset IDs for binary downloads. Retry partial drafts, reject public releases/unexpected assets, and recheck tag/asset identity after download.
- To repair a publication tool, run a new dispatch from reviewed `main`: test and use the publisher from that dispatch commit while keeping application tests and the release payload on the original tag. Never move a tag or rerun an old workflow expecting it to load the fix.
