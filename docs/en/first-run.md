# First-run wizard

The wizard opens after the first dashboard sign-in and resumes the saved step until you explicitly finish it. Existing speakers alone do not mark it complete. Open **Initial setup** in the top bar to return at any time. Progress is stored on the server, so a browser refresh does not start over.

## 1. Pair speakers in Google Home

Pair each Google Home Mini (Gen1) or Nest Mini (Gen2) in the **Google Home app**, connect it to Wi-Fi and check that its controls work. The phone, speaker and Spoofoogle host must be able to communicate on the LAN. Allow the speaker Internet access during Google Home pairing.

If Spoofoogle is already handling speakers, use **Pause all speakers**. Wait until the wizard confirms that interception has stopped before pairing or resetting a speaker. This pauses handling on this server; check other running installations separately. The wizard cannot change router rules. After clicking, the panel shows stopping progress and then confirms that handling is paused. Continuing unlocks preparation but leaves speakers off. Start each speaker separately with “Prepare speaker” in the Speaker tests step.

## 2. Connect AI

Choose the provider and model together: **Codex CLI** (default, your own ChatGPT sign-in), **OpenAI API** or **DeepSeek API** (separate provider keys). Refresh the model list and save. API adapters are experimental; an access check does not verify credit or an audible answer. Home Assistant is optional for all three. Later, the same fields are in **AI Assistant → Connections**; effort/style are in **Responses**. [Account setup and balance/limits](configuration.md).

## 3. Discover speakers

The wizard starts a local Google Cast mDNS scan. Select the speakers to prepare. Names come from Cast; names alone are not device identity. Connection checks use the device UUID, LAN address and MAC.

A scan is considered fresh for five minutes. If an unprepared speaker needs discovery again after you finish another device, preparation attempts a new scan automatically. If it is still missing, check power, Google Home and LAN access, scan again and select the current entry. Do not select an old identity after a factory reset.

## 4. Choose HA and rooms

Choose **Skip HA for now** for conversations and native timers. Create local rooms and display names if desired; they work without HA. The local name does not rename the speaker in Google Home or change its identity in HA.

Alternatively, configure and check the shared HA MCP connection, then map local rooms to HA areas and assign speakers. See [Connect Home Assistant](#connect-home-assistant). Adding HA later does not require reinstalling Spoofoogle.

## 5. Prepare and test each speaker

Prepare one selected speaker at a time:

1. Click **Prepare speaker**. TLS files are checked/prepared automatically. The one-time download permission is checked by default; you may uncheck it. Missing device data still requires this download.
2. If the wizard offers **Start download and restart device**, click it **before** unplugging the speaker. Wait for the instruction that the capture window is open.
3. Unplug the indicated speaker for **10 seconds**, then reconnect it. The download window lasts **up to 5 minutes** and closes earlier when the required data is saved.
4. Say **“Hey Google”** and ask a short question while the countdown is still running. This step retrieves the device’s own bootstrap/OAuth configuration; TLS certificates are prepared separately.
5. Follow the current instruction. When a response has been sent, choose **I heard a response without an error** only if it was actually audible and correct. Otherwise choose the negative result and investigate before continuing.

The card shows one setup status and the current instruction. Expand **Details and diagnostics** for TLS, this device’s own bootstrap/OAuth files, public configuration and transport issues. A running process, completed file generation or HTTP 200 alone does not confirm audible speech.

If the OAuth window closes without a request, repeat preparation for this speaker, start its download window, then restart and ask a question. Speaking after the countdown has ended does not reopen capture. A power restart is sufficient for this step; a factory reset is not required.

Rechecking an active speaker keeps its worker running and requires a new response; earlier confirmation cannot pass a new check. If a speaker does not reconnect after handling was stopped, the panel shows guidance for “Something went wrong” and a countdown. Power-cycle it while the check is active. The hint allows up to 3 minutes to reconnect, with a 5-minute cap for the entire voice test. Missing S3 connections, missing audio and missing submitted responses have separate errors; they do not automatically require another OAuth download.

## 6. Finish or configure later

Finish becomes available after every selected speaker passes a confirmed voice test. Outside the wizard, use:

| Setting | Dashboard location |
| --- | --- |
| AI backend/model, balance/limits and HA MCP | **AI Assistant → Connections** |
| Effort, reply style and additional context | **AI Assistant → Responses / Context** |
| Prepare, test, start/stop or remove a speaker profile | **Speakers** |
| Local room names, speaker display names and explicit HA mappings | **Speech and rooms** |
| Network, local HA preference and transcript storage/retention | **Settings** |
| Transport failures and detailed events | **Diagnostics** |

These views and the wizard write the same configuration. Stop the speaker before changing its HA mode or using the manual device room editor; the direct HA selector and local-room mappings manage their own stop/resume. Local label changes do not replace device identifiers.

When HA rooms are available, choose a room directly for each speaker; no separate local copy or mapping step is needed. Saving also updates the assignment in HA and verifies readback before reporting completion. **Local rooms and HA mapping** starts collapsed. It stays open without HA, when the HA room list is empty or unavailable, and when a selected speaker still uses an unmapped local room. Adding HA does not automatically change existing assignments.

## Connect Home Assistant

1. In HA, add [Google Cast](https://www.home-assistant.io/integrations/cast/), verify that it discovers the speakers, and assign their devices to areas. This integration is required for HA device/room binding, not for standalone conversations.
2. For the native local HA route, [expose the intended entities to Assist](https://www.home-assistant.io/voice_control/voice_remote_expose_devices/). This route uses the built-in Assist conversation agent through the same MCP connection. Spoofoogle supplies Whisper and Piper; a second HA speech pipeline is not required. Assist exposure is not an access restriction on every MCP tool.
3. Install/start a compatible [Home Assistant MCP Server](https://github.com/homeassistant-ai/ha-mcp/blob/master/homeassistant-addon/DOCS.md#installation), or reuse your existing server. It must expose the custom `ha_*` tools listed in [README](../../README.md#what-you-need); the built-in HA MCP integration is not a drop-in replacement.
4. In **AI Assistant → Connections**, copy the full endpoint for your HA-MCP installation: for the HA integration, enable Local network access in Configure, reopen it and copy its direct-access URL (usually port 9584); for the app/add-on, copy **MCP Server URL** from Logs (usually port 9583). Include the `/private_…` path when present. [Endpoint instructions](configuration.md#home-assistant). Do not use the HA dashboard URL or just a host/port. The standard ha-mcp app/add-on uses its secret URL path; leave Bearer token empty for that variant. Other HTTP servers may require a token. Treat the full secret URL as a credential.
5. Save, check the connection and refresh rooms. The same saved connection is used by local HA, Codex CLI and both API adapters. A verified connection enables **Prefer local Home Assistant** only if no choice was already saved; an explicit opt-out is retained. The green MCP status refers to the current checked credentials. Restart existing speaker handling after changing MCP.
6. If speakers were prepared without HA, open **Speech and rooms → Rooms**, select the HA area for their local room and save its mapping. The manager applies it to the assigned speakers, clears their standalone mode after verified HA readback, and resumes previously active handling. Progress and failures are shown in the rooms section; wait for confirmation before continuing voice preparation. No OAuth capture or pairing is repeated.

Local rooms have stable local IDs; HA areas and devices retain their HA IDs. Mapping does not rename rooms or speakers. It affects only speakers assigned to that local room. Assigning a speaker to an already mapped room follows the same checked operation. Other rooms and explicit local-HA preferences are preserved. A shared MCP connection alone does not enable every standalone speaker; the explicit mapping does.

## Run the wizard again

While setup is in progress, reached earlier steps are clickable; future steps still require validation. After completion, step navigation is locked until **Run setup again**. Ordinary dashboard edits remain available.

**Run setup again** is available during setup and after completion. It resets the wizard’s temporary speaker selection, HA choice and Google Home confirmation and requires fresh voice confirmations. Saved AI/MCP credentials, rooms and each device’s own OAuth data are retained. Newly saved choices replace the corresponding settings; merely opening or restarting the wizard does not erase the installation or reset hardware.

## Factory resets and old profiles

A factory reset can change the Cast UUID while the IP and MAC stay the same. Scan again and choose the new entry. Private OAuth caches are not copied between identities.

On an inactive profile, choose **Remove profile from Spoofoogle** and confirm the exact name/address. It retires only that identity and keeps a private archive in `runtime/retired_speakers/`; it does not reset hardware or delete Google Home/HA devices. Another active profile at the same IP/MAC is preserved. Keep all runtime data private.
