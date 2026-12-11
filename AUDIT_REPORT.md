# Validation scope

## Automated checks

The isolated Python runner creates a disposable source tree and HOME, blocks external networking/raw sockets and service mutations, and reports blocked operations separately from assertions. It exercises configuration, scoped speaker state, native timer logic, transport fixtures, API/MCP adapters, account snapshots and privacy filtering without real devices or cloud accounts.

Provider cases include OpenAI credit exhaustion, DeepSeek insufficient balance, billing quotas/spending limits, temporary request limits, separate credentials/models, key deletion without backend switching and no repeated home actions after uncertain dispatch. Mocked success is not a successful paid API request or a physical-speaker voice test.

Browser checks use synthetic data in PL/EN and desktop/mobile sizes. They cover empty/discovered devices, stale selection, storage restrictions, edits during refresh/language changes, first-run steps, account/model forms, room controls, native timer guidance and specific error badges. The EN audit expands sections and wizard stages, while the backend guard checks literal user-facing errors/statuses against the catalog. A correctly labelled Polish voice phrase is user configuration, not an untranslated EN label.

Downloaded-model load/synthesis checks validate the chosen artifacts, not speaker firmware compatibility. Public CI has no real HA account or speakers. Keep hardware model, firmware, selected backend and test outcome separate from automated counts; see [development](docs/en/development.md) / [praca nad kodem](docs/pl/development.md) for reproducible commands.

## Source-release audit

The source exporter uses an allowlist and creates a manifest/archive. The release audit checks manifest integrity, common credential formats and an optional private identifier denylist. It does not replace manual review, remove secrets from prior git history or establish firmware trust. Inspect the final source, docs and synthetic artwork before publication.

Installation-specific logs, account/credit responses, device identities, personal rooms and private test reports are deliberately excluded from this public document. See the [release checklist](RELEASE_CHECKLIST.md).


## Prepublication regression scope

Configuration tests now exercise transaction recovery and readback, conflicts across speaker overrides, committed-journal cleanup, language-scoped command migration and editable base instructions. Release tests cover repeated installer ownership checks, safe rollback of new data and file/link/directory replacements, and retained-object isolation. Native timer cancel-all and localized nonreplaying timeout paths have regressions too.

The main branch contains the updater and maintainer release workflow; pushing source is not publishing an installable Release. A real tagged release/update on a separate installation remains a separate validation step. The CI workflow tests its exact selected commit on Python 3.12/3.13 and uses only synthetic browser/device fixtures.

## Multilingual catalog regression scope

Instruction and presentation catalogs cover PL/EN/DE/FR/ES/IT/NL, independently of Whisper recognition and the PL/EN dashboard. Tests cover language-specific user overrides and reset, worker instruction files/build identity, native music patterns/reply language, read-only HA hints, retry classification, temperature formatting and provider-error categories. System speech uses stable IDs from `app/assets/speech_messages/system.json`; all 126 original translations were preserved during extraction. Regression checks cover placeholders, duplicate keys, complete language sets, unknown IDs, trailing spaces, caller IDs and updater/export ownership. Automated checks do not replace spoken tests on physical speakers in each language.

## Setup recovery and HA room selection

Managed capture tests cover device-specific baseconfig before OAuth, separate request bounds, unchanged WAN isolation and endpoint validation before returning cached private data. Recheck regressions preserve active workers, reject historical response counters, retain agents on cancellation, bound reconnection waits and distinguish missing S3, audio and submitted responses. Browser journeys exercise normal checks, restart-specific instructions, recovery guidance, confirmation and repeated checks in both panel languages.

Room-selection tests cover direct HA assignment with verified readback, preserved local identities and names, empty/unavailable HA room lists, explicit local choices, standalone preparation without areas, manual-collapse persistence and aligned sibling forms. Installer tests cover explicit/missing speech options while retaining password setup. The node unit suite and both additional browser journeys run in CI; the backend translation guard includes setup and mapping message dictionaries. The documentation does not recommend changing speaker volume as a bootstrap workaround.
