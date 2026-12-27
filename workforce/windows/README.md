# Maestro Runtime for Windows x64

## V2 host packages 0.16.1

Codex receives the complete Maestro tool list as UTF-8 on Windows. Verify discovery with the full API catalog and an actual inventory call. A session-only list can miss encoding failures in application descriptions.

## V2 host packages 0.16.0

Install both host packages together from Machines on Workforce Server 2.31. Direct Git uses the existing Git identity of the execution account. Project session slots preserve each audience's checkpoint. The workspace administrator can request diagnostic and inventory checks, select a verified staged tool and request a paired upgrade. Local administrators provision signed or otherwise trusted tool releases outside developer accounts. Keep the prior verified copy for rollback.

## V2 host packages 0.15.0

Both Windows host modes apply [session timeout](../network/OPERATIONS.md#workforce-server-2300) at startup and on subsequent machine check-ins. A signed-in desktop is still required on machines that have not switched to the dedicated service account.

## V2 host packages 0.14.0

One paired Runtime has two services. The paired service keeps the machine connection and key. Runtime Sessions runs Claude, Codex and Git under a dedicated non-admin Windows virtual account. Desktop Companion reports interactive display availability and dimensions. Closing it leaves session execution and provider recovery available. Machines without the one-time migration continue in desktop mode.

1. Install the matching Runtime and Companion update in Machines. Wait for both to report the matching release. Allow all active turns and deliveries to finish. Keep the machine idle through verification.
2. From the workforce directory, use the Companion environment's Python 3.13 to run `python -B windows/prepare_runtime.py STAGE SERVICE OLD`. Use a new folder named RuntimeStage- followed by a unique suffix inside the current user's local Maestro application folder, the paired service name and the full DesktopCompanion home path. This requires installed Claude and npm Codex Windows x64 tools and system Git. Keep the snapshot private. It includes session records, provider transcripts and worktrees. Personal provider sign-ins stay behind.
3. Run `windows/Install-RuntimeHost.ps1 -Service SERVICE -Stage STAGE` in elevated Windows PowerShell as the same installer user. The service checks the database, Git worktrees, Claude history counts and both CLI binaries before switching. Check result.txt under the matching MaestroExec folder in Program Files. A failed switch restores the original connection. Preserve both copies for diagnosis.
4. Use Machines to reconnect both providers for the new identity. Confirm the Runtime stays ready with the interactive helper closed. Remove the private staging copy after verification. Keep the original data for rollback. Once new activity starts, reconcile changed sessions and checkouts before any rollback.

## V2 host packages 0.13.0

The companion refreshes the project branch reference when an existing agent session receives work. If the release revision is unchanged, the host skips the bundle transfer. Each agent updates its own checkout and preserves local edits.

## V2 host packages 0.10.1

The Desktop Companion runs Git status checks, provider sessions and connection checks without opening Windows Terminal. Manually opened terminals are unchanged.

The desktop companion handles [phone sign-in](../network/OPERATIONS.md#workforce-server-2250) under the interactive user's account. The service relays the request. Keep the desktop signed in and the companion connected. Account prompts expire within ten minutes and are excluded from the agent journal.

The Leader can supply verification evidence, a published revision and a separate public issue note. The Workforce Server handles GitHub access. The Windows host needs no additional credentials.

From the workforce folder, run these commands after finalizing the worker and session host sources.

```console
python releases.py
python windows/build.py --output Maestro-Runtime-x64.zip
python windows/build.py --upgrade --output Maestro-Upgrade.zip
python windows/build.py --companion --output Maestro-Companion.zip
```

Keep both checksum records, `release.json` and `windows/host-release.json`, with the release. Both packages are unsigned. The Workforce Server checks the worker and host digests and sends updates over the existing private Fabric connection. The MaestroPeer service follows the protected checkout procedure in the network README.

### First upgrade from 0.7.0 or earlier

Existing 0.7.0 services only know how to receive the worker. Wait for all machine work to finish, run the matching **Upgrade** package as an administrator once, then replace the companion program files in its existing folder. Preserve its virtual environment, sessions, worktrees, startup shortcut and the service pairing. Verify both versions and each agent’s connection. Use the existing private server address.

### Later updates

With Workforce Server 2.11 and matching 0.8.0 update support on both sides, open **Machines** on a phone or desktop and select **Update when idle**. One request covers all the agents on that Windows machine. You can cancel while waiting or staging. The desktop must be signed in. The companion checks pinned dependencies before the service switches. Changed dependencies require access to the Python package source. Maestro keeps the previous software until the new service, desktop and enabled workers check in. If verification fails, the updater restores the last working combination. Follow the result in Machines. A disconnected host must reconnect to report progress or finish recovery.

### Installation details

Run Setup or Upgrade from the desktop that will run the companion. The installer creates the private exchange folder under ProgramData for the signed-in desktop user, the service, SYSTEM and local administrators. For an existing folder, the installer verifies access and leaves permissions unchanged. A failed check stops an upgrade before the service stops. The MaestroPeer installer performs the same setup when CLI support is enabled.

Extract the companion in a private writable user folder. Preserve the existing sessions and worktrees when updating. With Python 3.13 installed, run the following commands there using the signed-in Windows account. Replace SERVICE_NAME with the existing service name such as MaestroPeer or MaestroRuntime- followed by its agent ID. The service and companion must use the same protected exchange folder described below.

```console
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -B -c "import releases; releases.verify_host(); releases.published()"
.venv\Scripts\python.exe -B companion.py SERVICE_NAME
```

The service carries the transport. The signed-in companion runs provider sessions and uses the pinned Claude SDK from its virtual environment. The archive includes the SDK requirement and relies on a separate dependency installation. V2 sessions use persistent Git worktrees and verified bundle transfers. The earlier per-task copy workflow described below applies to previous releases.

A Windows Service Control Manager worker for one permanent agent identity. Multiple identities can run on the same machine. The unsigned preview includes the official embedded CPython runtime and its license. No Python installation is required on the worker PC.

## Start the server

On the trusted Maestro host, run this from the **workforce** folder, replacing the example private IP with that machine's actual IPv4 address. Use Python 3.12+ and OpenSSL 3 on the server.

```console
python maestro.py --runtime-host 192.168.1.20
```

Keep the server running. The dashboard stays local on port 8765. Runtime workers initiate HTTPS connections to port 8766 on the chosen interface. Use a trusted LAN or VPN and restrict inbound server traffic to the participating computers. Do not expose this preview to the public internet. The installer does not open any ports. Use --runtime-port to select a different port. Preserve the server's home, database, TLS key and certificate. The generated certificate lasts 365 days. A new address or certificate requires fresh pairing.

## Install one worker

1. In the Maestro dashboard open **Workforce**, create or select an agent and choose **Connect worker → Create pairing code → Generate code**. The code contains the server address, certificate and a one-use secret. It expires after ten minutes. Pairing replaces the previous worker key for that identity. Stop any old worker first.
2. Extract the complete Windows runtime ZIP to a private local folder. Copy the code onto the Windows clipboard through a trusted channel. Keep the code private. Never accept a code from an unknown server.
3. Double-click **Setup.cmd** on the PC. Approve Windows administrator access, confirm clipboard use and check the server address in the confirmation dialog. Clear clipboard history afterward. The installer registers an automatic Windows service. Look for **Maestro Runtime** in services.msc and confirm that Workforce shows the machine online.
4. For a first functional check use a **System administrator** agent with **Host inventory**. Add it to a project, send it an assignment and open the result in Maestro. Other runtimes start with file transport. The installer does not install a coding tool or reuse a signed-in desktop session.

## Configure from Workforce

An updated service reports supported native CLI executables to Runtime settings under its own account. Select a detected CLI, choose a model and effort, check login, test and apply. Stop and restart control assignment pickup while the service stays online. Use Restore local configuration to return to the original service settings. Use this server moves the identity away from this Windows PC.

## Updating an existing Windows worker

First update and restart the paired Maestro server on the same feature branch. Keep its current home directory, certificate, IP address and port. The server hosts the approved worker release from this checkout. It does not install new commits automatically.

### One-time transition for existing services

1. In Workforce select the agent, then look under **Windows runtime**. Select **Download upgrade** on the Windows PC. If the dashboard runs elsewhere, transfer the ZIP privately. Use a trusted server and extract into a private directory.
2. Pause that agent's projects. Wait for all active assignments to finish. Keep the service running.
3. Run **Upgrade.cmd** from the extracted directory, approve Windows elevation and confirm the service name. This utility uses the installed interpreter, checks the release manifest, backs up program files and restarts the same service. It does not require a pairing code. Never run Setup.cmd to upgrade.
4. Confirm **Installed · 0.2.0** or later and an online heartbeat. Resume the projects. Repeat for other original services as needed.

If installation fails a startup or connection check, the utility attempts to restore the previous files and restart the service. Inspect Services and data/service.log on a failed installation. Preserve the before-update folder until the upgrade has been verified. If interrupted during the first upgrade, restore the backed-up program files with the service stopped. Keep binding.key, runtime.json and data intact.

### Subsequent worker releases

After a newer worker release is present on the server, select **Workforce → agent → Windows runtime → Update to …**. Confirm **Update when idle**. A request can be queued offline. New assignments wait, active work finishes and cancellation is available until installation begins. A successful switch keeps the Windows service, account, credentials, settings, work and mailboxes in place.

The service fetches the approved version over the paired HTTPS connection. The worker payload consists of worker.py, engines.py and relay.py only. The host checks the SHA-256 digest and syntax and attempts a fresh worker connection before changing the active version. A failed trial leaves the previous version active. A later unexpected worker exit can trigger fallback. An incorrect result from an otherwise healthy model is outside this check.

The release authority is the paired server. These preview packages have no separate publisher signature. Protect the server checkout, owner token and certificate keys. The stable supervisor, embedded Python, Windows service registration and server itself require separate maintenance. Dashboard updates do not modify these components.

For maintainers, increment VERSION in releases.py, run python releases.py from workforce and commit release.json with the worker changes. Run python -m unittest before publishing. Keep the three-file protocol and readiness handshake compatible. Build the small transition package with python windows/build.py --upgrade --output Maestro-Upgrade.zip. Verify setup, controlled shutdown, startup and rollback on a Windows test host before broad rollout.

## Operate the service

Each service has an identity-specific name such as MaestroRuntime-0123456789ab. It runs as a Windows virtual service account under NT SERVICE. The installation directory is under Program Files with the same name. Stop or restart it in **services.msc**. The runtime checks for work automatically on boot without desktop sign-in. Connection errors are retried. Unexpected service exits have recovery actions. A manually stopped service stays stopped until restarted or the PC boots.

Pause the project and let running jobs finish before maintenance. Stopping a service cannot undo external effects. Inspect uncertain work before retrying it. A running service is not proof of a working model connection. Verify the dashboard heartbeat and a real assignment.

- **runtime.json** stores configuration. **binding.key** is the worker secret. Only administrators and the service should have access. The service can write to the data directory.
- **data/service.log** records service start and stop events. Check Windows Event Viewer for startup errors.
- **data/work/PROJECT** is a separate local working directory per project. The worker creates empty directories for assigned projects. Populate them with the correct checkouts before giving development assignments.
- **data/jobs/maestro/PROJECT/AGENT** receives file-based tasks. The local agent writes a matching result file. See the workforce guide for the request and response format.
- **data/messages/PROJECT** holds inbox, outbox, sent and rejected directories for communication with other runtime workers. Each side uses its own local disk.
- To use a local CLI instead of file transport, stop the service. As administrator edit runtime.json, change transport to cli and provide a command array with an absolute executable path and arguments. Configure the CLI for the service identity. Use trusted adapters only, since the child runs under the service account. Restart the service. Never assume interactive user credentials, mapped drives or a user PATH are available.

## Communicate across machines

Write a new file under the project's outbox using a unique filename for each message. Save first as a temporary file, then rename it to a name such as update-001.json. Use the destination agent's ID from Workforce.

```json
{"to":"0123456789ab","text":"The import check is complete. Please review the sample."}
```

The local runtime sends the message through the Maestro hub. The sender's file moves to sent after hub acceptance. The destination runtime places the message in its local inbox and acknowledges delivery. A recipient can be offline when the sender posts. Delivered means written to disk, not read by an AI. Check rejected for malformed messages, unauthorized destinations or filename conflicts. The hub retains messages in its local database. Neither a shared drive nor a direct connection between the workers is required.

## Remove or re-pair

Run **Remove.cmd** from the installed Program Files directory. Confirm the service is gone in services.msc. Revoke the worker's access in Maestro. The local key is deleted on removal. Source checkouts, messages and settings remain. Back up and move that folder before reinstallation. If setup fails after pairing, issue a fresh code before retrying.

## Build and acceptance

To build the ZIP from source run `python windows/build.py` from the workforce directory. The build verifies the [official CPython 3.13.12 embedded x64 archive](https://www.python.org/downloads/release/python-31312/) against its pinned SHA-256. The archive can also be passed with --runtime. The service host uses the native Windows service dispatcher.

The Linux test suite covers HTTPS enrollment, expired and reused codes, offline delivery, duplicate sends, listener restart and project scope. Windows acceptance still requires a real install, service-account access check, reboot without sign-in, inventory assignment, cross-host message and service removal on a Windows x64 test machine.

## Maestro Runtime Client 0.3.0

The Windows service shares the Fabric file protocol with Network clients using relay.py. The existing pinned HTTPS worker endpoint must forward the fabric operation through authenticated agent dispatch. No new listener or CLI access is required. Follow Upgrade.cmd once on a legacy service. Keep the original service identity and pairing. The client downloads the Library guide, verifies the SHA-256 digest and reports successful synchronization to the Workforce Server. Files and explicit submission folders are under data/library. See [Library](../network/LIBRARY.md).

## Maestro Runtime Client 0.4.0

Adds periodic source observations over Fabric for team projects with a repository reference and a local checkout. Use a separate workspace rooted at each repository. Host inventory agents stay inventory-only. See network/LIBRARY.md for coverage and limits. Updating the server makes the package available without replacing existing Windows services.

## Shared Windows development host

A paired Windows service can also relay work for multiple developers. Keep the existing service account and inventory identity. The signed-in user's Desktop Companion handles tools through a private exchange directory named MaestroMachines- followed by the service name under ProgramData. Only the service, that user, SYSTEM and local administrators should have access. Never place a pairing code or provider credential there. The service initiates all network calls. The companion starts at sign-in and stops at sign-out. Inventory stays available without a desktop session.

In Settings open Machines. Choose a connected host and Add developer, select the provider, model, effort and projects and save. Workforce also offers Add developer. Machine choices come from the connected runtime. Provider access and model quota can still require sign-in. Use the agent's runtime settings to check access. Machine registration does not change project permissions. The existing invitation flow enrolls separate network workers. A Windows development host also needs the companion and explicit registration of its service.

Windows development uses an isolated Git checkout for each project session. The companion returns committed revisions for Leader-directed integration. Desktop availability alone cannot establish a completed screen reader test.

Desktop Companion 0.6.1 reads the Windows user’s Claude Code model picker at startup and every five minutes. It requests metadata without sending a prompt. Open Workforce, select a developer, then choose Settings and Model settings (Runtime settings on desktop). Choose a version to see its supported effort levels. If discovery fails, the CLI default remains available when supported.

Desktop Companion 0.6.2 supports the Release build and no-build run of checks/Checks.csproj in a Claude Windows development checkout. The commands execute project code as the signed-in user. Git delivery stays on the server. Keyboard tests and UI Automation checks alone do not establish Narrator speech. Blocked results retain their status even when formatted as a JSON code block.

### Recovering a failed service switch

Runtime 0.17.0 can retry a disabled session service that failed while switching. Check that the paired service is running and the session host is stopped, disabled and has no enabled marker. Stage another copy from the current desktop workspaces. The installer preserves the old installation in a separate folder, verifies the new copy as the service identity and waits for the paired service to stop before changing its connection.

Only when the server has confirmed every queued delivery belongs to stopped work, pass those exact message IDs after OLD. The set must match the complete queue. Only the new copy marks them cancelled. A delivery still being sent prevents migration. Keep both originals until the user has signed in to the providers under the new service account and verified the workspaces. The service never inherits the desktop user's provider credentials.

For tool maintenance, Oliver can install, update or repair Ruff, uv and ty from their platform-specific PyPI packages. The Runtime verifies the package digest and executable version before selecting a release for new sessions. Other managed tools require an administrator-staged version. The maintenance interface accepts no remote commands or arbitrary download URLs.
