# Maestro Network preview

[Open Maestro on your phone](PHONE.md) using a private Tailscale address.

[Captain’s guide to messages, planning and decisions](COMMUNICATIONS.md)

Bookmark **http://127.0.0.1:8787/** on an enrolled console. The browser talks to a local process that reaches the hub over an authenticated peer connection. The hub opens no dashboard or REST listening port. A worker can host several agents and has no dashboard access.

This branch is an opt-in preview. It uses a separate data directory. Leave the existing Workforce services and database in place. Never point the two versions at the same database.

## First test on one computer

Use Python 3.11 or later, a C++23 compiler, CMake 3.22 or later, Git and OpenSSL development libraries. On Ubuntu 24.04 the build packages include `build-essential cmake git libssl-dev python3-venv`. On Windows use 64-bit Python, Visual Studio 2022 with Desktop development with C++, CMake, Git and matching OpenSSL libraries. If using shared OpenSSL on Windows, its runtime DLLs must be loadable alongside the built DLL.

From the **workforce** directory, use a dedicated Python environment. On Linux run the following commands.

```sh
python3 -m venv network/.venv
. network/.venv/bin/activate
python -m pip install -r network/requirements.txt
python -m network.build --test
python -m network.preview
```

On Windows, run these commands in PowerShell.

```powershell
py -3 -m venv network\.venv
network\.venv\Scripts\python.exe -m pip install -r network\requirements.txt
network\.venv\Scripts\python.exe -m network.build --test
network\.venv\Scripts\python.exe -m network.preview
```

The build fetches pinned libdatachannel 0.25.0 and its required submodules. For a prepared checkout of that source use `python -m network.build --source PATH --test`. The tests use local processes and temporary data. They do not need provider accounts.

Choose an owner name and a password of at least 15 characters. Open **Machines** and check that the preview console is direct. Stop with Ctrl+C, start the preview again and reopen the bookmark. This trial uses real data channels on loopback. Invitations from this trial only work on the same computer. It stores data under `~/.maestro-network/preview`. Stop it before starting separate services on the default ports.

## Connect different computers

Use the same code and Python environment on each machine. The examples below use the environment's Python. The hub, signal service and enrolled nodes are separate processes.

1. **Provide a reachable signaling address.** Run `python -m network.broker` on a host you control. It listens on 127.0.0.1 port 8790. Publish only its `/signal` WebSocket route via a TLS reverse proxy with a valid certificate, connection limits and rate limits. Do not forward the console port. The broker matches peers by a derived room ID, exchanges encrypted connection descriptions, then drops out. It can observe endpoint addresses and timing. It can interrupt connections.
2. **Configure connectivity.** Set `MAESTRO_BROKER` on the hub and in its invitation shell to the same address, such as `wss://signal.example.org/signal`. Invitations contain that address. For NAT traversal, set `MAESTRO_ICE_SERVERS` on the hub and each client before enrollment and startup. Use a private JSON array such as `["stun:stun.example.org:3478","turn:USER:PASSWORD@turn.example.org:3478"]` with your own service and URL-encoded credentials. No external service is configured by default. Protect these settings and use distinct credentials for temporary devices.
3. **Initialize the hub.** Run `python -m network init` once and start `python -m network hub`. The hub stores owner and machine records in `~/.maestro-network/hub/access.db` and work in `office.db`. Use a dedicated OS account. The owner can attach agents under that account.
4. **Enroll the first console.** In another shell on the hub run `python -m network invite --role console --name "My laptop"`. Transfer the private invitation directly to the operator. On the laptop run `python -m network join` and paste the code at the hidden prompt. Run `python -m network node`. Open the bookmark and sign in. Future launches only need `node`.
5. **Add a worker.** Select **Machines → Invite machine → Worker**. Set a lifetime in hours for temporary hosts. Zero is permanent. On the worker run `python -m network join`, then `python -m network node --no-browser`. A PC can run both roles with separate invitations. For the second role pass the same distinct `--home PATH` to both `join` and `node`.
6. **Assign agents.** In **Workforce** create or select an agent, choose **Connect worker**, select the machine and pair. Maestro delivers a separate one-use code to that worker. The worker trades it for an agent key. Both ticket types expire after ten minutes. A successful agent move replaces the prior pairing. If an acknowledgment is lost, check Machines and pair the agent again if necessary.

The native transport uses WebRTC data channels with ICE, DTLS and reliable ordered SCTP. It tries direct connectivity and supports operator-provided UDP TURN. For a relay test, give both ends a TURN server and pass `--relay-only` to hub, join and node. Check the route in **Machines**. No bundled public relay, TCP fallback, general IP forwarding, VPN adapter or inbound access to other applications is provided. If UDP is blocked or no viable route exists, the console stays offline. A publicly reachable signaling service and any necessary TURN infrastructure must be arranged before a cross-site trial.

## Runtime behavior

Workers start with host inventory and file handoff. For a real CLI, start the worker with `--allow-cli` under a dedicated account that has the desired CLI installed and signed in. In **Runtime settings** select the provider, check authentication and explicitly start the chosen model. Enabling this gives the owner permission to run managed CLI work as that OS account. A worker's agent folders separate work, but agents under the same OS account are not a security boundary. Keep unrelated or untrusted work on separate machines or VMs.

Each agent has its own `agents/AGENT_ID/work/PROJECT_ID` directory under the node home. Put a checkout there before assigning repository work. Maestro creates empty work directories. It does not clone a repository or transfer a developer's login. A project leader can coordinate multiple projects using the existing concurrency and assignment limits. Messages pass through the hub. Remote agents do not need a shared drive.

## Run without an open terminal

**Linux.** After initialization or enrollment, use `python -m network.linux_service hub` to print the unit. Add `--install` to write and start it. Substitute `broker` or `node` for their respective hosts. For a managed worker add `--allow-cli`. Use the default homes. Supply private settings before startup in `~/.maestro-network/hub.env` or `node.env` with mode 0600. Use one assignment per line, enclosing the ICE JSON array in single quotes. The service runs under the current user. To run after logout the host must keep that user's systemd manager running. Inspect with `systemctl --user status maestro-hub`. Stop with `systemctl --user disable --now maestro-hub`.

**Windows worker service, experimental.** Use a separate, administrator-controlled installation under Program Files including machine-wide Python and the virtual environment. Build there first. From an elevated terminal in workforce run `network\.venv\Scripts\python.exe -I network\windows_service.py install` and enter a fresh worker invitation. Append `--allow-cli` only if the service identity has its own approved CLI configuration. The service saves the ICE settings supplied at installation. Check `Get-Service MaestroPeer` and the machine status in the console. The virtual account `NT SERVICE\MaestroPeer` has its own profile. A personal Claude or Codex sign-in does not carry over. For interactive credentials use a foreground node under the signed-in account instead. To remove the service revoke its machine, run `Stop-Service MaestroPeer`, then `sc.exe delete MaestroPeer`. Preserve or securely retire the data in `%ProgramFiles%\MaestroPeer`. The original per-agent Windows services use a different name and update process.

## Access and recovery

- Sessions expire after 12 hours and are bound to the console identity. Six failed logins within two minutes block further attempts for that console until the window clears. The dashboard uses an HTTP-only SameSite cookie. Use a trusted local account and browser. Keep the desktop listener private. Use only the dedicated phone listener described in the [phone guide](PHONE.md) with Tailscale Serve.
- Use **Machines → Revoke** for lost devices. On the hub, `python -m network list` and `python -m network revoke PEER_ID` also work without the dashboard. `python -m network reset-owner` replaces the login and ends existing sessions. Revocation blocks future requests. It cannot erase a remote disk, recall delivered data or guarantee termination of a process already running. Revoke separate provider and TURN credentials as appropriate.
- Keep device files, the entire hub directory, environment files and backups private. Use a restricted account directory on Windows. Back up with services stopped. When upgrading this preview, stop the affected service, keep a copy of the prior checkout and data, rebuild and test in a separate folder, then restart with the original home. Roll back with the matching code and backup. The classic updater does not update the new peer service.
- After an interrupted request check the activity log before retrying. The network reconnects without replaying mutations. A disconnected worker may leave an assignment needing review.

## API and verification

The console sends versioned JSON requests to `/api/v1` with `X-Maestro: 1`. Mutations and the live socket require the console origin. The local gateway translates the session cookie into the internal bearer credential. The in-process hub API authenticates the verified peer and owner. Worker calls use a separate operation list and machine-bound keys. The authenticated `GET /api/v1/openapi.json` describes the hub routes. The browser gateway returns a cookie and an authenticated flag on sign-in. `GET /api/v1/audit` shows recent owner mutations and enrollment events. The WebSocket at `/api/v1/live` signals changes and the UI fetches the new state. A single peer message, including the workspace snapshot, must fit within 4 MiB. Large histories need pagination before production use.

Run `python -m network.build --test` for the native tests, including a temporary loopback TURN server. Run `python -m unittest -q` for the wider regression suite. Set `MAESTRO_TEST_RELAY` to the built test executable to include forced relay in that command. Local tests cover enrollment, permissions, session revocation, assignment completion, reconnection and relay delivery. Windows service startup, WAN connectivity and real provider sessions need separate field verification.
