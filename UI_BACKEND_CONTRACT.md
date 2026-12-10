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

Preparation shows one current instruction and expandable diagnostics. Shared TLS is automatic. Each speaker has its own bootstrap/OAuth configuration; no cache is transferred after a Cast UUID reset. The restart/capture window is up to five minutes: start it before power restart, then ask a question. If a Gen1 device sends no OAuth request, changing its volume in Google Home during the open window is an optional observed workaround, not a mandatory Gen1/Gen2 step or a TLS certificate operation. OAuth capture, TLS acceptance, response submission and audible-response confirmation are distinct states.

## Speech, commands, timers and privacy

Recognition language (`whisper_language`), response language (`speech_language`) and browser locale are independent. Piper must match the response language. Downloads run separately from selection; missing weights cannot be activated. The runtime build fingerprint includes speech, voice catalog and provider-error modules.

Local command profiles obey shared/per-speaker scope and revision checks. Saved Whisper PL selects Polish defaults; EN/auto/other settings select English defaults. The editor displays effective phrases/units/number words directly: additions extend, deletion saves a replacement, and reset remains a draft until saved. Validate full-utterance literals, bounded duration/name templates and unit/number aliases; no arbitrary regular expressions. Old custom conversation endings are preserved. User phrases, room names, transcripts, custom context and entity IDs are data, not translatable UI labels.

Native timers remain per speaker. Create/remove operations require that speaker’s voice conversation, and the short-stop path is owner/due-only. The native Timers page shows a five-second spoken test generated from actual configured phrases/seconds units, with an explicit recognition-language label. Do not offer the legacy three-second local/Cast test or panel-only native create/silence controls for this transport. Cross-speaker native cancellation is not implemented. Cancellation requests remain unconfirmed until supported evidence establishes otherwise.

Fresh installations enable transcripts with six-hour retention and leave recordings disabled. Installer reruns preserve explicit privacy choices. Operational error metadata is bounded/allowlisted; account caches and private last-error status are excluded from source exports. Disabling transcript storage does not disable cloud text processing.

## Localization checks

English strings are generated from `app/locales/ui.en.json`; use `uiT`, `uiH` and `uiText`. Static strings, owned backend messages and dynamic status templates must be translated. Voice examples retain their recognition-profile language and are labelled, even in an EN panel. Check the generated catalog, backend messages and expanded EN pages/wizard states using the development commands.

See [configuration EN](docs/en/configuration.md), [konfiguracja PL](docs/pl/configuration.md), [development EN](docs/en/development.md) and [praca nad kodem PL](docs/pl/development.md).
