# Configuration

Start with the [first-run wizard](first-run.md). The wizard and normal tabs use the same saved configuration. **Initial setup** is in the top bar; rerunning it preserves credentials, rooms and device OAuth data, and requires fresh voice confirmations.

## Dashboard sections and scope

| Location | Settings and scope |
| --- | --- |
| **AI Assistant → Connections** | AI provider and model for the whole house, account balance/limits, and shared HA MCP connection |
| **AI Assistant → Responses** | Effort and reply style for shared speaker defaults or one speaker |
| **AI Assistant → Context** | Shared household instructions and additional context for one speaker |
| **Speech and rooms → Voice** | Whisper, Piper, response/recognition language and listening behavior; shared defaults or one speaker |
| **Speech and rooms → Commands** | Local command phrases, time units, number words and music aliases; shared defaults or one speaker |
| **Speech and rooms → Rooms** | Shared local rooms, speaker display names and explicit HA mappings |
| **Settings** | Network, shared speaker arbitration, local HA preference and transcript retention |
| **Timers / Diagnostics** | Events for all speakers or the selected device |

Scope labels identify installation-wide settings, **Shared speaker settings** (used when a speaker has no override) and device overrides. The speaker selector is hidden in global connection/room sections. Background refresh updates data while preserving edits, expanded details, focus and selected text. The dashboard has one dark theme. EN/PL is a browser preference, independent of speech.

## AI connections and models

Choose **Codex CLI**, **OpenAI API** or **DeepSeek API** in **AI Assistant → Connections**, select the model there and save. This choice applies to every speaker; conversations and context remain separate. Changing the dropdown alone does not activate the draft.

| Provider | Setup | Account information |
| --- | --- | --- |
| Codex CLI, installation default | Sign in with your own supported ChatGPT account; refresh the available model list | Quota windows, reset times and daily token data when supported by the installed CLI |
| OpenAI API, experimental | Enter an OpenAI API key, refresh models, select one and save | Link to OpenAI billing; the normal project key does not expose a credit balance here |
| DeepSeek API, experimental | Enter a separate DeepSeek key, refresh models, select one and save | Balance and currency returned by DeepSeek |

Codex keeps an existing CLI or uses the installer’s pinned official package with SHA-256 verification. **Default Codex model** follows the CLI configuration. Saving a shared Codex model takes precedence over legacy per-speaker model overrides; upgrades leave old choices effective until a shared model is saved. The overview reads the effective configuration.

OpenAI and DeepSeek retain separate keys and model choices. An empty key field preserves the saved key; the browser never receives its value. **Delete API key** removes only that provider’s locally saved key, leaving the backend/model unchanged. It is disabled without a saved key. If the active API loses its key, add one or choose another backend yourself. Environment-provided keys must be changed on the server. Deleting a saved key does not revoke it at the provider.

Model lists and access checks use the selected provider/key. A successful check confirms model access and optional MCP tool discovery, not available credit or an audible answer. **Connected** reflects the latest check or Codex sign-in, and a known API failure is shown separately. Codex sign-in alone is not a response test. API usage is billed separately from ChatGPT; complete a real voice test on your own speaker. Automated adapter checks do not establish physical-speaker compatibility for either API backend.

### Response settings

Effort and reply style stay in **Responses** and support speaker defaults/overrides. OpenAI uses the selected effort. DeepSeek maps Low to disabled thinking (`none`), Medium to `low`, and High to `high`. Higher effort can increase latency. Supported local timers/HA commands run before cloud AI; failed or uncertain home actions are not automatically replayed or moved to another provider.

## DeepSeek API

Get your own key from [DeepSeek Platform](https://platform.deepseek.com/), choose **DeepSeek API**, refresh the model list and save. The initial model is `deepseek-flash`; use the returned list for account availability. This adapter uses the [Responses API](https://api-docs.deepseek.com/guides/responses_api/) at `https://api.deepseek.com` with locally executed HA MCP tools. DeepSeek web search is not enabled in this integration. The OpenAI web-search option applies only to OpenAI.

## Balance, limits and API errors

Use **Refresh balance / limits** for the selected provider’s saved account. Reads have a 60-second cache and send no AI prompt or HA action. They do not use an unsaved draft key.

- **DeepSeek:** available balance, currency and availability status. This endpoint does not return daily/weekly spend.
- **Codex CLI:** actual quota-window lengths and reset times, commonly five hours and a week. They are not labelled as a daily quota. When supported, account tokens show today and the last seven days in UTC. These totals include other sessions on the same account. Older CLIs may expose limits without token activity.
- **OpenAI:** a billing-dashboard link. Organization Costs/Usage requires a separate admin key; Spoofoogle does not request or store that key for this feature.

Activity and Diagnostics distinguish **No API credit**, **Spending limit**, **API credit / quota**, **Request limit**, rejected keys, unavailable models, timeouts and provider outages. Matching spoken messages use PL/EN. A known provider error affects the connection display and is invalidated on a key change or cleared after a successful voice API answer. A model-access check does not clear a credit error. Older activity without an error code remains a generic API error. If an HA action was already dispatched, unconfirmed execution takes priority: check the device before repeating. See [troubleshooting](troubleshooting.md#api-billing-and-request-limits).

## Home Assistant

HA is optional for all three backends. Without it, prepare a speaker with **Without Home Assistant for now** for conversations and native timers. Each device still needs Google Home pairing, identity-bound bootstrap/OAuth preparation and an audible test.

Configure the shared MCP form in **AI Assistant → Connections**. Use one compatible [ha-mcp server](https://github.com/homeassistant-ai/ha-mcp), exposing the custom `ha_*` interface listed in [README](../../README.md#what-you-need). The built-in HA MCP integration is not a drop-in replacement. The UI’s **Where do I find the HA-MCP URL?** shows both supported installation paths:

| HA-MCP installation | Where to obtain the full endpoint |
| --- | --- |
| HA-MCP Server integration inside HA | Settings → Devices & services → HA-MCP → Configure; enable Local network access, submit, reopen and copy the local direct-access URL, usually port 9584 |
| Home Assistant MCP Server app/add-on | Settings → Apps/Add-ons → Home Assistant MCP Server → start → Logs; copy the full MCP Server URL, usually port 9583 |

Paste the complete URL including its secret path. The usual secret-URL variant leaves Bearer empty; other compatible servers may need a token. The HA dashboard URL or a bare host/port is not the endpoint. A blank saved-URL field preserves the existing address; changing the URL without a token removes the old token. Save and check access: **Connected** appears only after a successful check of the current connection. Changing credentials invalidates that check. Restart already running speaker handling after changing MCP.

The same connection serves the local HA route, Codex CLI and both API adapters. After a successful MCP check, **Prefer local Home Assistant** is enabled if no choice was saved; an explicit opt-out is preserved. Without a verified connection it is not enabled automatically. Expose intended entities to HA Assist for the native local route; this does not restrict every MCP tool. [Full HA setup](first-run.md#connect-home-assistant).

## Speakers, names, rooms and firmware

Discovery reads Google Cast mDNS advertisements, initially using the name supplied by the speaker. It does not need HA. UUID/MAC validation preserves identity; a name or matching IP is insufficient. A scan result is fresh for five minutes. Preparation attempts fresh discovery for an unprepared device if needed. A factory reset can change UUID: choose the current entry and retire the inactive old profile.

| Item | Behavior |
| --- | --- |
| Spoofoogle display name | An editable local label; does not rename Google Home/HA or change identity |
| Local room | Stable local ID, available without HA; renaming retains assignments |
| HA room | Read from HA using its stable area/device IDs and matched through the speaker’s Cast UUID |
| Local-to-HA mapping | Explicit; names are not automatically matched, and mapping alone does not move every speaker |
| Firmware/build | Read-only Cast metadata from the last network scan, cached when available; unknown means it could not be read |

For HA binding, Google Cast must discover the speaker in HA. Stop handling before changing its HA room or HA mode, apply an assignment to each intended speaker and verify the saved result. Adding HA later does not require reinstalling. The firmware label reports versions; it does not download, flash or update firmware.

Use [the preparation sequence](first-run.md#5-prepare-and-test-each-speaker): shared TLS is automatic; the device download window is up to five minutes. After restarting the indicated speaker, ask a question during the countdown. If Gen1 still sends no OAuth request, optionally try changing its volume in Google Home while capture is open, then ask again. This is a Gen1 troubleshooting tip for missing bootstrap/OAuth data, not a TLS certificate step or a requirement for every speaker. Confirm only an actually audible, correct reply.

A successful setup test is historical. A running manager/process or existing TLS files do not establish current voice readiness. After a restart a configured speaker may wait for a new question/voice connection. Auxiliary `play.googleapis.com`/`www.googleapis.com` events remain diagnostic when native speech works; rejection of the S3 voice connection affects readiness.

## Speech and local commands

**Voice** separates Whisper recognition language/model from response language/Piper voice. Download and verify weights before saving their selection. A download alone does not switch models. Automatic recognition can misidentify short commands. Advanced recognition hints guide vocabulary; they do not replace a transcript.

The saved Whisper language selects the local command profile: PL gets Polish defaults; EN, auto and other languages get English defaults. UI language never translates custom phrases, units, room aliases or household context. An English panel with Polish recognition intentionally shows Polish spoken examples, with an explicit recognition-language label. Change Whisper/profile settings to use different spoken commands. [Editable phrases, units and number words](voice-commands.md).

### Refreshing Home Assistant devices by voice

Default PL/EN sync and status phrases follow the Whisper profile. “Sync devices” refreshes shared entity/device/room metadata, not current state, hardware pairing or HA integrations. Work can continue in the background after a short acknowledgement; the job has a 30-second budget. Concurrent requests share a job; a short repeat reuses its result. Failed refreshes preserve the old catalog. Check Assist exposure for newly added entities. [Command behavior](voice-commands.md).

## Native timers

Timers belong to a speaker; use names for independent timers. Create, list, cancel and stop by voice near the owner. Remote cross-speaker cancellation is not implemented. An unconfirmed cancellation remains unconfirmed.

For a sound test, select a speaker in **Timers** and follow the displayed five-second voice command. Examples use its saved phrases and seconds unit. Stop the ringing with its displayed stop phrase. Native operations need the voice conversation; there is no one-click native sound test or panel timer creation. The old three-second local/Cast test is shown only for the legacy transport, not for native speakers. No Cast replacement alert is enabled. [Timer troubleshooting](troubleshooting.md#timer-sound-test).

## Speaker selection and transcripts

The shared arbitration mode is in **Settings → Which speaker responds?**; technical comparisons remain in **Diagnostics**. It is a household policy, not an individual speaker setting. This release does not change an existing mode or guarantee the closest microphone wins. Compare real utterances in adjacent rooms: gain, acoustics and timing differ.

Fresh installations enable transcripts with **six-hour retention**; audio recording is off. Change saving/retention in **Settings**. Upgrades preserve existing privacy choices. [Data flow and credentials](privacy.md).
