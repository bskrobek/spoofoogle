# Dashboard/backend contract

## Persistence, refresh and scope

The backend is the source of truth. Speaker setting POSTs include `speaker_id` and `expected_revision`; shared AI/MCP operations use their own configuration revision. Stale forms are rejected, and successful writes return canonical state. The UI distinguishes unsaved edits, confirmed persistence, worker acknowledgement and physical voice readiness.

Background GET refreshes preserve unsaved forms, their original conflict-check revisions, focus, selection and expanded details. Switching speakers requires resolving edits. A UI-language change preserves drafts and sends no settings write. The panel has one dark theme.

AI provider/model selection is shared in **AI Assistant → Connections**, including Codex CLI. OpenAI/DeepSeek keep independent model/key profiles. Responses contains scoped effort/style, and Context separates household instructions from speaker additions. A shared Codex model, once explicitly saved, takes precedence over legacy speaker model preferences. Upgrades do not silently create that new shared choice.

## AI credentials, account metadata and failures

`/api/ai` saves provider/model settings with a revision. `/api/ai/key/delete` accepts only provider/revision and removes that provider’s file-saved key without changing the backend/model. Its button is disabled without a saved key, including environment-only credentials. Stored keys and secret MCP URL/token values are never returned to the browser. Deletion is local, not provider-side revocation.

`/api/ai/models` lists models for the chosen provider and saved/draft key without storing the draft. `/api/ai/check` checks saved model access and optional MCP tools; it does not generate an answer or verify credit. A successful check alone cannot clear a known billing failure. HA MCP has independent save/check operations, and changing its credentials invalidates its checked status.

`/api/ai/usage` reads a saved account on demand, with a credential/account-scoped 60-second in-memory cache. DeepSeek exposes balance/currency; Codex exposes actual window durations/resets and optional UTC daily token buckets; OpenAI returns the billing-link capability. Account-wide activity must not be described as Spoofoogle-only usage. No admin billing key is requested, AI prompt sent or HA action executed by account reads.

Provider failures are reduced to allowlisted categories, HTTP status and known codes. OpenAI `credit_balance_exhausted`/DeepSeek 402 are insufficient balance; spending/quota errors remain distinct from rate limits. Last-provider status is private and credential-fingerprinted, with protection against a key changing during the request. Successful voice API answers clear it. Old turns without a code remain generic; never infer or backfill a billing cause into unrelated historical failures.

The API adapters execute HA tools locally, validate arguments and do not replay uncertain writes or fall back to another provider. Once an action was dispatched, unconfirmed execution takes precedence over a later billing/response failure in spoken output and activity. Raw SDK messages, prompts, keys and headers do not belong in error metrics.

## Speakers and setup

Worker acknowledgement means configuration was read, not that an HA action executed or audio played. Manager/process status is separate from the count of confirmed voice connections. Current readiness needs transport/voice evidence; a past successful setup can wait for a new question after reboot. Auxiliary play/www API TLS events do not replace the S3 voice status.

Discovery uses Cast mDNS identity, with UUID/MAC checks; display names and local room names are labels, not identity matching rules. Local rooms have stable IDs and optional explicit mappings to HA areas. Firmware/build metadata is a cached, read-only scan result, not a firmware binary or upgrade operation.

The wizard and ordinary tabs share AI/MCP, room and preparation APIs. It opens until explicitly completed. While in progress, reached previous steps are clickable; future steps require validation. Completion locks step navigation until an explicit restart. Restart retains credentials, rooms and identity-bound OAuth data while clearing working selections and requiring new voice confirmations.

Preparation shows one current instruction and expandable diagnostics. Shared TLS is automatic. Each speaker has its own bootstrap/OAuth configuration; no cache is transferred after a Cast UUID reset. The restart/capture window is up to five minutes: start it before power restart, then ask a question. Device-specific baseconfig and OAuth are handled by the bounded helper before accepting the device preparation as complete. OAuth capture, TLS acceptance, response submission and audible-response confirmation are distinct states.

## Speech, commands, timers and privacy

Recognition language (`whisper_language`), response language (`speech_language`) and browser locale are independent. Piper must match the response language. Downloads run separately from selection; missing weights cannot be activated. The runtime build fingerprint includes speech, voice catalog and provider-error modules.

Local command profiles obey shared/per-speaker scope and revision checks. Saved Whisper language selects its valid JSON command catalog, falling back to EN when unavailable; auto always uses EN. Factory PL/EN/DE/FR/ES/IT/NL data lives in app/assets/local_commands, separate from user overrides. The editor displays effective phrases/units/number words directly: additions extend, deletion saves a replacement, and reset remains a draft until saved. Validate full-utterance literals, bounded duration/name templates and unit/number aliases; no arbitrary regular expressions. Legacy conversation_end_phrases storage is migrated on configuration initialization into language-scoped conversation_end profiles, with private backups; explicit new choices win. Runtime consumers use only those profiles. Fresh installer output and the settings response omit the legacy field. User phrases, room names, transcripts, custom context and entity IDs are data, not translatable UI labels.

Native timers remain per speaker. Create/remove operations require that speaker’s voice conversation, and the short-stop path is owner/due-only. The native Timers page shows a five-second spoken test generated from actual configured phrases/seconds units, with an explicit recognition-language label. Do not offer the legacy three-second local/Cast test or panel-only native create/silence controls for this transport. Cross-speaker native cancellation is not implemented. Cancellation requests remain unconfirmed until supported evidence establishes otherwise.

Fresh installations enable transcripts with six-hour retention and leave recordings disabled. Installer reruns preserve explicit privacy choices. Operational error metadata is bounded/allowlisted; account caches and private last-error status are excluded from source exports. Disabling transcript storage does not disable cloud text processing.

## Localization checks

English strings are generated from `app/locales/ui.en.json`; use `uiT`, `uiH` and `uiText`. Static strings, owned backend messages and dynamic status templates must be translated. Voice examples retain their recognition-profile language and are labelled, even in an EN panel. Check the generated catalog, backend messages and expanded EN pages/wizard states using the development commands.

See [configuration EN](docs/en/configuration.md), [konfiguracja PL](docs/pl/configuration.md), [development EN](docs/en/development.md) and [praca nad kodem PL](docs/pl/development.md).

Assistant agent preferences include assistant_name, grammatical_gender, temperature_unit, time_format and timezone. They obey shared/per-speaker inheritance and revision checks. Timezones use server or a validated IANA name. Fresh local_clock/local_time data is attached to each AI turn without making configuration revisions vary every second. Factory instruction localization follows the response language; user context is not automatically translated or overwritten.

Base instructions support per-response-language instruction_overrides in shared agent_context.json. Strings are custom replacements; null explicitly selects the current factory version, including for legacy installations. Context updates merge language entries and check expected_revision. Specific-speaker writes to this shared field are refused. User overrides are not appended to configured_context turn data. instruction_editor exposes source/base/factory text separately from the actual composed system_instructions. API provider policy is included in that composed preview and sent once. Instruction JSON catalogs validate schema, filenames and a bounded allowlist of formatting placeholders.

HA metadata hints use PL/EN/DE/FR/ES/IT/NL token vocabulary and room aliases without caching states or dispatching actions. Room alias metadata uses the neutral area_aliases key. Optional light-state prefetch is read-only and skips recognized control words. Model discovery has no OpenAI generation allowlist, honors declared modalities where available and excludes known non-text tasks; provider credential separation and explicit saved model selection remain intact. Temperature helper responses are room-neutral and localized. Legacy timer vocabulary reuses current PL/EN factory data with extra compatibility languages in speech_compat/time_data.json.


Settings saves prevalidate all effective speech/AI profiles and use a recoverable file transaction, including readback. Interrupted transactions recover before initialization. Update-busy mutations return 409/update_busy; read-only state and login/logout remain available. Failed-release data absent from the pre-update inventory is retained in the private rollback-new-data backup, outside the restored live configuration. Voice timeouts use the selected response language without replay.

## Setup recovery and room-selection invariants

Pausing first-run Google Home provisioning reports stopping until worker/network cleanup is complete. Advancing past that step clears the global pause without restoring previous agents; device preparation starts each selected speaker separately. An already active speaker's recheck reuses its worker, requires a new response counter and preserves its agent on rejection, cancellation or timeout. Missing S3 connections transition to `awaiting_reconnect` with a bounded countdown; missing connection, missing audio and missing submitted response have distinct codes. A cached configuration does not imply a required physical restart.

The explicitly authorized managed bootstrap window accepts only the fixed clients3 OAuth POST and device-baseconfig GET endpoints. Device baseconfig has a separate three-request bound, is stored in the identity-scoped private cache, and does not consume OAuth attempts or start its shorter response deadline. Cached private replies still require endpoint/body/header validation. No raw request values, query strings, tokens or response bodies belong in source, status messages or metrics.

`assign_ha` on the local-room API selects a validated HA area directly. It reuses/creates an internal stable room identity and queues the existing verified background mapping; it does not claim an assignment before readback or move other devices from an unmapped local room. Existing room IDs and user labels are preserved. Internal HA room labels must not alter the spoken room name after a local-name collision. Empty/unavailable HA room lists keep local choices available; setup checkbox defaults and submitted setup payloads use one shared mode resolver, with explicit user choices and existing HA assignments taking priority.

## Speaker setup diagnostic export

Authenticated GET /api/speakers/setup/diagnostics?speaker_id=KEY returns schema_version 2 with no-store caching. The UI offers Download diagnostic report only for terminal ready/error/cancelled/interrupted setup phases, never while busy or before the first attempt. Exporting is read-only and does not start preparation, restart workers or upload a file. Attempt history is bounded to 160 allowlisted events per speaker; the history reader has a separate 256 KiB limit so complete evidence is not discarded at the general JSON limit. Reports distinguish completed-attempt log evidence, worker lifetime counters and current voice freshness. Missing legacy timestamps remain unknown. User actions are enumerated, attempt identifiers are hashed privately and exported as ordinal numbers, and no raw text/log lines are copied. Source-owned PL/EN summary catalogs live in app/locales/setup_diagnostics.*.json; history stays under private runtime/speaker_setup.

Schema 2 TLS evidence adds bounded worker-lifetime ClientHello/outcome groups (maximum 16) with first/last observation times and counts. Inputs are re-sanitized when exported; capture availability and measured offers are separate from configured startup settings. The debugging callback is optional and its exceptions cannot propagate into voice transport. No new UI steps, network probes or TLS policy changes are introduced.

Each handshake sample carries the validated server_context_host selected by the SNI callback. Offer comparisons use only that context’s recorded startup configuration; absent or incomplete context evidence yields unknown comparisons rather than a guessed default.
