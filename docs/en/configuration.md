# Configuration

For a new installation, start with the [first-run wizard](first-run.md). The same saved settings remain editable in the normal dashboard tabs; rerunning the wizard is optional.

## AI and optional Home Assistant

**Codex CLI** with your own ChatGPT sign-in is the default backend. The installer keeps an existing CLI or installs the pinned official package after checking SHA-256. Complete sign-in under **AI → Codex CLI**. No account credentials are bundled.

**OpenAI API is an experimental alternative.** Save your key, choose an available model and use the panel's connection check. If HA is configured, the check also verifies MCP access/tool discovery; without HA it checks the AI connection. Automated adapter tests do not confirm physical-speaker voice operation, account balance or future billing. API usage is billed separately from ChatGPT.

HA is optional for both backends. Without it, prepare the speaker with **Without Home Assistant for now** for conversations and native timers. Local rooms and speaker display names are available without HA. Each device still needs Google Home pairing, its own bootstrap/OAuth preparation and an audible voice test.

For HA, use the shared **AI → Home Assistant connection** form. Save the full compatible HTTP MCP endpoint, including its secret path when applicable, and check the connection. The standard ha-mcp app/add-on uses a secret URL path and normally leaves the Bearer field empty; other HTTP servers may require a token. The HA dashboard URL is not the MCP endpoint. This form configures the local client and the service user's Codex CLI; no OpenAI API key is needed for Codex. See the [HA setup steps](first-run.md#connect-home-assistant) for Cast, Assist entity exposure and the required custom `ha_*` interface.

To add HA to a standalone speaker later, stop that speaker, assign its actual HA area and start handling again. Saving an HA room switches it to HA mode. **Settings → Prefer local Home Assistant** selects the native Assist-first route for supported home commands; standalone mode does not use it.

## Speakers, names and rooms

Use **Speakers** to scan, prepare, run a voice test, start/stop handling or remove an inactive profile. For preparation, follow [the five-minute download and voice-test sequence](first-run.md#5-prepare-and-test-each-speaker), including changing **that speaker's volume in the Google Home app** after restart. TLS generation is automatic; it does not require manually preparing a certificate for every speaker.

Discovery uses local Google Cast mDNS advertisements, not HA, and initially shows the name supplied by the speaker. UUID/MAC checks preserve device identity. A fresh scan lasts five minutes; preparation automatically attempts to rediscover an unprepared device if its earlier result is no longer usable. A factory reset can create a new UUID, so choose the current scanned entry.

| Item | Source and behavior |
| --- | --- |
| Speaker identity | Cast UUID with LAN/MAC validation; a matching name or IP is insufficient |
| Display name | Initially Cast; an editable Spoofoogle label does not rename Google Home or an HA device |
| Local room | Created in **Speech and rooms**, with a stable local ID; works without HA |
| HA room | Read from HA, matched to the speaker's Cast UUID and stored with stable HA area/device IDs |
| HA mapping | Explicitly map a local room, then apply its assignment to each intended speaker; names are not automatically matched |

You can rename a local room without changing its ID or existing assignments. Mapping it does not rename the HA area. Writing a speaker's HA room requires a verified readback; stop that speaker before changing its HA assignment or HA mode. Without Google Cast in HA, standalone voice preparation still works; HA binding requires the integration.

**All speakers** selects shared defaults in normal settings tabs; a specific speaker can have overrides. The installation wizard uses its own selected-device list and does not show the global speaker selector. Both routes save the same underlying configuration.

## Reading status

A preparation card shows one setup status, the current instruction and the actions available at that step. Expand **Details and diagnostics** for TLS, this device's own OAuth/bootstrap data, public configuration and transport events.

A confirmed setup test is historical evidence. **Active** depends on current voice readiness; after a service/host restart a configured speaker may wait for a new voice connection or question. A running process or existing files alone do not prove that the speaker can answer now. Do not confirm an audible answer just because the server reports it was sent.

Normal native voice replies do not require successful `play.googleapis.com` logging. Auxiliary failures are diagnostic; rejection of the S3 voice connection affects readiness. Do not replace working S3 certificates only to remove an auxiliary event.

## Transcripts

A fresh installation enables panel transcripts with **24-hour retention**. Disable saving or change retention under **Settings**. Audio recordings stay off by default. Rerunning the installer preserves your existing privacy choices. See [privacy and data flow](privacy.md).

## Speech

**Speech and rooms** separates recognition language, response language and dashboard language. Install the desired Whisper model before selecting it. `tiny/base` need less memory; larger models may improve recognition at higher latency. Automatic language detection can misidentify short commands. The recognition prompt is vocabulary guidance, not a command or transcript replacement.

Select a response language and a matching Piper voice together. Download, listen to the browser sample, then save. Existing speaker overrides keep their settings. Changing language does not translate custom command phrases, room aliases or household context. Local command profiles follow the saved Whisper recognition language: PL uses Polish; EN, auto and other languages fall back to English. Add or replace timer, ringing-stop, conversation-end and HA sync phrases in **Speech and rooms → Local voice commands**. Profiles are kept separately by recognition language and use the normal shared/per-speaker scope. See [custom command examples and time units](voice-commands.md). HA Assist uses the configured speech language unless explicitly overridden in advanced local policy. Music rules have their own language selection.

Native countdown timers are per speaker. Use a number and unit, e.g. “set a timer for two minutes”. Use a name for multiple timers. Stopping a native timer requires the owner's active voice connection; stopping a timer on another speaker is not implemented. An unconfirmed cancellation remains unconfirmed and is not reported as physically completed. No Cast replacement alert is enabled by this release.

Arbitration reduces duplicate answers but cannot guarantee that the physically closest microphone wins: firmware gain, acoustics and timing differ. Test adjacent rooms with real speech; report reproducible examples and sanitized diagnostics.
### Refreshing Home Assistant devices by voice

Say **“sync devices”** or **“refresh device list”** to refresh Spoofoogle’s shared catalog of entity names, devices and rooms. The command is handled locally. Built-in PL/EN phrases follow the saved Whisper profile; custom phrases can use other languages. Replies use Polish for Polish response settings and English otherwise.

The refresh usually takes seconds, depending on HA and the MCP connection. After 1.5 seconds the speaker can acknowledge that work continues in the background; the job has a 30-second budget. Say **“device sync status”** to check the result. Concurrent requests share one job, and repeated requests within 10 seconds reuse its result. Failed refreshes preserve the previous catalog. Only identity and room metadata are cached, never current device states.

This does not reload HA integrations, pair new hardware or expose entities to Assist. If an entity works in HA but cannot be controlled by voice, also check its **Assist exposure** in Home Assistant. The compatible MCP server must allow read-only WebSocket commands through `ha_call_service` (`get_states` and the entity, device and area registries).
