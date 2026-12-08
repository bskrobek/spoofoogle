# Dashboard/backend contract

The backend is the source of truth. Settings POSTs include speaker_id and expected_revision; stale forms are rejected. Saving returns validated canonical values. The UI distinguishes unsaved edits, confirmed persistence, worker acknowledgement and physical voice readiness.

GET refreshes do not overwrite unsaved forms or newer save results. Switching speakers requires resolving edits. Switching only the UI language preserves form values and does not send settings to the server.

Speech configuration has independent speech_language and whisper_language. A Piper voice must match response language. Downloads run separately from selection; a missing voice or changed Whisper model cannot be activated. The runtime build fingerprint includes speech language/model modules and the voice catalog.

Worker acknowledgement means configuration was read, not that an HA action executed or a speaker played audio. Active speaker readiness needs current transport and voice evidence. Auxiliary API errors do not replace the status of the S3 voice connection.

English UI strings are generated from app/locales/ui.en.json. Device names, room names, transcripts, custom context and entity IDs remain user data. EN/PL locale affects presentation; it never changes the selected speech language.

See [English documentation](docs/en/configuration.md) / [dokumentacja PL](docs/pl/configuration.md).
