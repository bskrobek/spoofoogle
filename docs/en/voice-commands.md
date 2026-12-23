# Customize local voice commands

Open **Speech and rooms → Commands → Local commands**. Select **All speakers** for shared defaults or a specific speaker for an override. Saving applies to the next utterance. Adding phrases does not require retraining Whisper or changing the wake word.

## Which language is active?

The profile follows the **saved Whisper recognition language**, independently of the UI language and Piper response language:

| Whisper setting | Built-in command set |
| --- | --- |
| `pl` | Polish |
| `en` | English |
| `de`, `fr`, `es`, `it`, `nl` | German, French, Spanish, Italian, Dutch respectively |
| `tr` | Turkish |
| A language without a valid catalog | English |
| `auto` | English |

`auto` uses its own profile; it does not switch the command set using the language detected for each utterance. Add the phrases you want to understand to that profile. Changing the recognition language selects a separate saved set of custom phrases; it does not translate or delete the previous set. Save Whisper changes before editing the new profile.

The Piper response language remains independent. Timer and synchronization responses support PL, EN, DE, FR, ES, IT, NL and TR, following the Piper response language. Missing response translations fall back to English.

## Built-in examples

Set Whisper to the matching fixed language. These commands work without adding custom phrases; HA synchronization requires a configured HA connection.

| Language | Two-minute timer | HA synchronization |
| --- | --- | --- |
| PL | `ustaw timer na dwie minuty` | `zsynchronizuj urządzenia` |
| EN | `set a timer for two minutes` | `sync devices` |
| DE | `stelle einen timer auf zwei minuten` | `synchronisiere die geräte` |
| FR | `mets un minuteur pour deux minutes` | `synchronise les appareils` |
| ES | `pon un temporizador de dos minutos` | `sincroniza los dispositivos` |
| IT | `imposta un timer per due minuti` | `sincronizza i dispositivi` |
| NL | `zet een timer voor twee minuten` | `synchroniseer de apparaten` |
| TR | `zamanlayıcı kur iki dakika` | `cihazları eşitle` |

## Edit the phrases already in the fields

Each box is prefilled with the current default phrases and saved custom additions. The matching catalog supplies factory phrases; missing catalogs and auto recognition use English. The distributed catalogs cover PL, EN, DE, FR, ES, IT, NL and TR. Edit, remove or add lines, then click **Save local commands**. There are no mode checkboxes.

Adding a line extends the existing set. Removing a default line saves the edited set for that action, so the removed phrase is not silently restored. Other actions and recognition-language profiles retain their settings.

Enter one phrase per line. Matching covers the **whole utterance**, including normal case/accent/punctuation folding. These are literal phrases and the supported placeholders below, not regular expressions or AI instructions. Phrase conflicts with other configured actions are rejected. Unicode scripts are preserved.

| Action | Custom example | Behavior |
| --- | --- | --- |
| Set a timer | `tea countdown {duration}` | Requires a valid duration with a number/unit |
| Set a named timer | `tea countdown {duration} named {name}` | Also captures an optional name |
| Cancel a timer | `remove countdown {name}` | Matches the indicated active timer on this speaker |
| Cancel all timers | `remove every countdown` | Separate, explicit action |
| Timer list / remaining time | `my countdowns` | Read-only query |
| Silence a ringing timer | `quiet the countdown` | Only due/ringing timers on this speaker |
| Short ringing-stop command | `hush now` | A short stop never cancels pending timers on another speaker |
| End conversation | `bye assistant` | Ends the listening conversation, not other pending timers |
| Sync HA devices | `update my house` | Refreshes the shared metadata catalog; requires configured HA |
| HA sync status | `how is the catalog` | Reads status without starting another sync |

For timer creation, `{duration}` is required; `{name}` is optional. Timer cancellation may use `{name}`. Do not put placeholders in sync, list, silence or conversation-ending phrases. Fixed words must precede placeholders. Default timer grammar also accepts supported verb/noun variants; the panel shows examples, not its complete grammar.

With Whisper set to `de`, `stelle einen timer auf zwei minuten` works out of the box. To add a personal variant, append `wecker {duration}` under timer creation; `wecker zwei minuten` then also works. The fields already contain German phrases, units and number words. Your additions remain separate from factory files.

## Other time units and number words

Expand **Time units and number words**. These boxes are also prefilled from the active language catalog. Edit or add one unit word per line under Seconds, Minutes or Hours. Number words use `word = number`, e.g. `pair = 2`. Adding entries extends the preset; deleting entries makes the edited list active. Digits always work independently of the number-word list. A duration must stay within one second to 24 hours; an invalid value is not guessed.

Unit aliases must be single words. Up to 80 number aliases may contain one to four words with integer values from 1 to 86400. For example, `vingt et un = 21` is valid. Common compound numbers are recognized, including French `dix-sept` / `vingt et une`, Spanish `treinta y dos`, German `fünfundvierzig`, Italian `ventitré` and Dutch `tweeëntwintig`. Existing number/unit meanings cannot silently be reassigned to a different duration. Each action allows up to 40 custom phrases, each at most 160 characters; profiles have a combined custom-text bound.

## Existing preferences and reset

Older custom conversation-ending phrases appear in the editor and remain active. You can edit or replace them without disabling timer or sync commands. **Restore defaults** fills the current language’s phrase, unit and number-word fields as a draft; **Save local commands** applies it. Other language profiles and other speakers remain unchanged. The ordinary per-speaker inheritance controls still apply.

Music commands already have their own editable **Music aliases** and language setting in the section above. Music has separate PL/EN/DE/FR/ES/IT/NL/TR catalogs. Automatic music language follows the command catalog when a music catalog exists, otherwise EN; a manually chosen music language is preserved. Music replies follow the configured Piper response language. Music availability still depends on HA/device binding. HA's own intent handling and technical diagnostic probes are not redefined by these phrase lists.

## Native timer sound test

Select a speaker in Timers and use the displayed five-second spoken test. Its phrases and seconds unit come from this same command profile, including your replacements. The guide labels the recognition language: an English UI with Polish Whisper correctly shows Polish commands. If creation phrases or seconds units were removed, restore/add them here before testing. The native protocol requires a voice conversation; there is no panel-only native ring/stop action. Stop the ringing near the owner with its configured phrase. See [timer limitations](configuration.md#native-timers).

## Factory catalogs and update compatibility

Factory data is in `app/assets/local_commands/{pl,en,de,fr,es,it,nl}.json`; user overrides remain in `speech_preferences.json → voice_command_profiles`, keyed by the actual Whisper language. Each profile stays keyed by its actual recognition language, including when a missing catalog requires the English fallback.

The panel labels each field **From catalog EN/PL/...** or **Custom**. Only edited fields are saved. **Restore from catalog** resets that field as a draft; save to apply it. The form-wide reset affects only the active language profile. Existing additive overrides keep their custom additions; existing replacements, empty actions, disabled defaults and legacy conversation endings are preserved. When a new catalog conflicts with an existing custom phrase, the custom phrase has priority. Settings are not rewritten just by reading a catalog.

For contributors, copy `en.json` to a new language filename (for example `sv.json`), set `language` to `sv`, and translate all action lists and time vocabulary. Required top-level keys are `schema: 1`, `language`, `phrases`, `units` and `numbers`. Keep all nine action keys and all three unit groups; templates allow only the placeholders documented above. Number words may include accents and are normalized when matching. No executable expressions or regexes are accepted. Invalid, incomplete, duplicate-key or oversized catalogs fall back to EN. Catalog languages are normalized from codes such as `de-DE`; `auto` remains EN.

Adding a catalog supplies literal/template recognition, without requiring a Python grammar for the new language. Existing PL/EN grammar keeps its compatibility variants. Add automated catalog/parser tests before shipping a new language. Factory catalogs belong to the managed source manifest; use the UI for personal changes so releases can update factory files without touching your overrides. All eight speech-catalog languages are included. Synchronization replies are in `app/assets/ha_intents/ha_sync.json`; music intents remain a separate feature with the same eight languages.
