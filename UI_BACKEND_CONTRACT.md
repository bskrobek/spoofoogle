# Dashboard/backend contract

The backend is the source of truth. Settings POSTs include speaker_id and expected_revision; stale forms are rejected. Saving returns validated canonical values. The UI distinguishes unsaved edits, confirmed persistence, worker acknowledgement and physical voice readiness.

GET refreshes do not overwrite unsaved forms or newer save results. Switching speakers requires resolving edits. Switching only the UI language preserves form values and does not send settings to the server.

Speech configuration has independent speech_language and whisper_language. A Piper voice must match response language. Downloads run separately from selection; a missing voice or changed Whisper model cannot be activated. The runtime build fingerprint includes speech language/model modules and the voice catalog.

Worker acknowledgement means configuration was read, not that an HA action executed or a speaker played audio. Active speaker readiness needs current transport and voice evidence. Auxiliary API errors do not replace the status of the S3 voice connection.

English UI strings are generated from app/locales/ui.en.json. Device names, room names, transcripts, custom context and entity IDs remain user data. EN/PL locale affects presentation; it never changes the selected speech language.

Installation setup and the normal tabs use the same AI/MCP, local-room, HA-room and speaker-preparation APIs. Wizard progress is separate from durable configuration: restarting clears working selections and requires new voice confirmation while retaining credentials and per-device OAuth data. A fresh dashboard opens setup until explicitly completed.

Speaker preparation uses one current instruction plus expandable technical details. Each speaker has its own identity-bound bootstrap/OAuth data; no cache is transferred after a Cast UUID reset. The bounded restart/capture window is five minutes. The instructions identify the current speaker and ask the user to change its volume in the Google Home app, then ask a question. OAuth capture, TLS acceptance, response submission and the user's audible-response confirmation remain distinct states.

Fresh installations enable transcripts with one-day retention and leave recordings disabled. Installer reruns preserve an explicitly saved privacy policy. Transcript storage and cloud AI processing are independent choices.

See [English documentation](docs/en/configuration.md) / [dokumentacja PL](docs/pl/configuration.md).

Local command profiles are stored in the canonical speech preferences and obey shared/per-speaker scope and revision checks. The saved Whisper language selects the profile; PL uses Polish defaults and other settings use English defaults. UI/Piper language does not select command matching. User additions use literal full utterances and bounded duration/name templates, with validated time-unit/number aliases. The editor displays effective phrases/units/number words directly, without mode checkboxes: appending extends defaults, deletion persists an explicit replacement, and reset is a draft until saved. Unknown actions, conflicting meanings, invalid durations and arbitrary regular expressions are not accepted as commands. The native short-stop path remains owner/due-only. Older custom conversation endings are exposed as editable user data rather than silently discarded.
