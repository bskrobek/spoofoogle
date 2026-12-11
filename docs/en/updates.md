# Updates and data safety

Use **Updates**, below Settings in the sidebar, to check GitHub Releases and explicitly install a newer version. Checking does not install anything. Prereleases are optional; the checkbox starts enabled for an alpha installation. Updates are never taken from the latest commit on main.


Updating a fresh installation with no configured speakers or accounts is supported. Missing user configuration stays missing, and the first-run wizard remains incomplete; the updater does not import demo data or mark setup complete.

## One-time setup

New installations register the updater through the normal installer. Existing installations need the new code first, then the owner runs the following once from the project directory:

```bash
sudo .venv/bin/python linux/install_generic.py --component manager
```

This updates the project-owned systemd units and a narrowly scoped Polkit rule, records the installed source baseline and restarts the speaker manager/dashboard. It does not pair speakers again. The updater runs as the project owner, never as root. The panel cannot submit a shell command, repository or download URL.

## What is code and what is user data?

`VERSION` identifies the installed release. `SOURCE_MANIFEST.json` lists public source files. A separate local ownership record, `runtime/updates/installed.json`, records the exact installed bytes. Only those owned source files can be replaced or removed.

Settings in `app/*.json` (except the public Piper catalog), generated TLS keys/chains, bootstrap/OAuth data, room assignments, speaker profiles, panel authentication and other unowned files under `app` and `runtime` are user data. They are preserved and backed up locally. Models and project logs outside those directories stay in place and are not copied into every backup. External account directories, including Codex sign-in, are not changed. Symlinks are recorded as links, never followed into external directories.

Local source modifications block updates rather than being silently overwritten. A release cannot take ownership of an existing unowned file. Do not edit the ownership record to bypass these checks.

## Update steps

1. Download the release metadata, archive and SHA-256 checksums from this repository over HTTPS. Validate archive paths, the source manifest, the version and compatibility.
2. Build a separate Python environment and check dependencies/imports while the existing speakers keep running. Check free disk space before downtime.
3. Record a recovery journal, stop the currently active application services, and create a private local copy of source and user data.
4. Replace managed source files and switch the Python environment. Models, settings and identities remain in place.
5. Restart the previously active services and check process stability and the loopback dashboard health/version. This is a startup check, not a physical voice test.
6. On failure, restore the previous source, environment and backed-up user data, then restart services. A pending journal is recovered before application services start after reboot. A failed recovery blocks startup on a partial installation.

Do not update during a conversation or active timer. The panel disconnects during the switch; it reconnects or asks you to sign in again afterward. Test each speaker after updating.

Backups live in `runtime/updates/backups/`, with owner-only access. They include secrets: keep them private and never upload them to issues. Backups and staged environments are retained; there is no automatic backup deletion in this version. Review disk usage and keep the last working backup before manually removing old completed update directories. Never remove the directory for an active/pending transaction or an environment targeted by `.venv`.

## Terminal commands

Run as the installation owner:

```bash
bash update.sh status
bash update.sh check
bash update.sh check --prereleases
bash update.sh install --version 0.8.1
```

Replace the example version with the one returned by the check. Installation runs through the same independent service as the panel. Inspect `journalctl -u mini-update.service` and `runtime/updates/status.json` when needed. Dependency diagnostics are in the private `runtime/updates/worker.log`. For an interrupted transaction that could not be recovered automatically, retry `systemctl start mini-update.service`; a failed recovery must be investigated before another update.

## Release compatibility and publishing

The current updater supports data schema 1, service schema 1 and updater protocol 1. Releases declaring another schema/protocol or requiring migrations are refused before installation. This version does not guess how to migrate unknown data. Future schema changes must add and test a migration/rollback path before they can be offered automatically. OS packages, Python upgrades and systemd/Polkit changes require an explicit administrator step.

For maintainers, follow the [branch flow](development.md#branch-and-release-flow). Release publication is a separate, explicit action:
1. Run `python3 -B tools/prepare_release.py --version 0.8.1` on a `release/VERSION` branch created from `develop`. This aligns `VERSION`, npm metadata and the panel fallback, then refreshes the source manifest. Use a new version for every public release; do not reuse tags.
2. Review the diff, tests and privacy audit, commit the reviewed source and merge its release PR into `main`. Create and push a matching tag on that approved `main` commit (for example `v0.8.1`). These are maintainer actions, not updater actions.
3. In GitHub **Actions → Publish tested release → Run workflow**, select `main` and enter that existing tag. Runs from another branch or tags outside `origin/main` history are rejected. The workflow must already be present on the default branch. Do not publish a release manually first.
4. The workflow resolves the tag to a commit and runs the full Python 3.12/3.13 and browser suite against that exact commit. It then builds and audits the allowlisted export. Tag/version mismatches stop the build.
5. The publish job creates or resumes a draft by its numeric release ID, uploads `spoofoogle-VERSION.tar.gz`, `release.json` and `SHA256SUMS`, downloads each uploaded file through its asset ID and compares all three files byte-for-byte by SHA-256. It checks the draft assets and tag commit again before publishing the release by ID. A failed upload/check leaves a draft; an already public release is never overwritten.
6. A version containing a prerelease suffix, such as `0.8.1-beta.1`, is marked as a prerelease and requires that option in the updater. Stable releases are offered on the stable channel.
7. Test the first release on a separate Ubuntu/Debian installation, including configuration preservation, startup and a real voice response, before recommending it to existing users. Automated tests use synthetic data and mocked service control; they do not prove a real published update has completed.

The workflow uses the repository's built-in `GITHUB_TOKEN`; it does not need your personal token. Only the publish job receives write permission. Consider enabling GitHub immutable releases to prevent later tag/asset changes. Never edit published assets; issue a newer version.

To build and audit locally (without publication):

```bash
python3 -B tools/build_release.py --version 0.8.1 --output /tmp/spoofoogle-release
python3 -B tools/audit_release.py /tmp/spoofoogle-release/spoofoogle-0.8.1
```

Checksums detect corrupted/inconsistent downloads. They are not independent publisher signatures: trust relies on HTTPS and control of the GitHub repository/release.

## Data created by a failed release

Configuration-changing POST requests are blocked while an update is active; login, logout and read-only state access remain available. On rollback, the snapshot determines which user files and links existed before the update. Newly created unowned files under `app`/`runtime` are moved out of the live configuration into `rollback-new-data/` inside that update's private backup, with their original paths recorded in `quarantine.json`. Their bytes are retained, including any independently created file, rather than deleted. Owned source is handled separately. Existing user files and links are restored from the snapshot; models and external symlink targets are not followed. Inspect the retained files before manually recovering anything into an older version.

The manager installer recognizes its own updater/recovery units as well as application units, so rerunning the documented setup command on the same installation is supported. Units from another installation are still rejected.


Recovery restores the exact original symlink target even if the failed version replaced a link with a regular file or directory. Replaced entries are retained too. Retained objects use separate private subdirectories so a retained symlink cannot redirect a later rollback write; use quarantine.json to locate their original paths.


### Retrying a failed draft publication

Drafts must be addressed through release/asset IDs, not the published-release-by-tag endpoint. After a publication-tool fix, merge its reviewed PR into `main` and start a **new Run workflow** from `main` with the same existing tag. Do not use **Re-run failed jobs** on the old run: it uses the old workflow commit. The publisher and its focused tests are pinned to the new dispatch commit (`github.sha`); the application tests, build and uploaded source remain pinned to the existing tag commit. This allows repairing publication without moving a tag, changing an approved payload or replacing a public release. The workflow token remains limited to the publish job for writes.

If the draft was published manually while a job was running, the next attempt stops rather than overwriting it. Changed asset IDs/metadata or a moved tag also stop publication. CLI failures report the operation and HTTP status when available without printing raw credential-bearing error output.
