# Maestro Workforce · developer preview

A local console for permanent development teams. Keep one identity per leader, developer or administrator. Give each project access to a pool of people. The leader defines the roles for that job, writes communication rules, delegates and receives results. Separate projects can run at the same time.

This implementation sits beside the existing Maestro service. Its persistent identity and cross-platform worker protocol replace the older requirement to start a registration, generate milestone declarations and configure a separate Development Manager. The earlier database, CLI, installer and upgrade service remain untouched. There is no automatic migration or promotion to production.

## Start here

Use Python 3.12 or later with SQLite. All commands run from the **workforce** directory. No package installation or JavaScript build is needed. Use `python3` on Linux or `py -3` on Windows if appropriate.

| Goal | Command | Windows shortcut |
| --- | --- | --- |
| See a complete, temporary delivery | `python trial.py` | Double-click **Trial.cmd** |
| Explore sample projects | `python maestro.py --demo` | Run `Start.cmd --demo` |
| Start a real workspace | `python maestro.py` | Double-click **Start.cmd** |

The trial uses five worker identities on the current computer, two projects and eight jobs. Two scripted leaders delegate real file checks and machine inventories, then review the results. No model, account, cloud service or repository is needed. The trial exits its workers when the checks finish and deletes the temporary data after Ctrl+C. The demo uses a separate persistent database with sample records. No agent is connected by default.

The real console opens a private local link. Keep the terminal open. Use the newest printed link after restarting. The owner key changes on restart, paired worker keys persist. Use `--no-browser` on a headless host or `--port 8890` to change the port. Ctrl+C stops the console. Pause projects and let work finish before scheduled maintenance.

## First team

1. Open **Workforce → Add agent**. Create a leader, a developer and a system administrator. Save each one-time key separately in a secret manager. Lost keys can be rotated from the agent page.
2. Add your working agreements to **Handbook**. Each agent has separate editable memory and skills. A proposed lesson appears on its profile. Copy approved content into memory and dismiss the suggestion. A new suggestion replaces the previous pending suggestion. Keep private project information out of reusable memory.
3. Choose **New project**. Enter an objective, choose the leader and check the available team. Leave the queue checkbox clear for a manual start. The repository reference is descriptive. Workers use locally approved paths. No repositories are cloned or pushed automatically.
4. On each worker machine, copy this workforce folder. Open **Connect worker** for that identity and use its commands. Example for your first administrator:

```console
python worker.py admin.json --setup
python worker.py admin.json --check
python worker.py admin.json
```

The setup wizard verifies the supplied key with the server, retrieves the assigned projects and offers to create empty workspace folders. Choose **Host inventory** for an administrator that only reports platform, disk space and tool availability. Use **Assign work** to send that worker a check. Open the completed assignment to read the result. A full administrator agent can instead use an operator-configured CLI with a restricted account.

5. For each developer and leader, use a separate configuration and OS account or isolated environment. Choose either a local CLI adapter or a shared-file mailbox in setup. Provision a separate working copy for each identity. A workspace folder by itself contains no application source.
6. Select **Assign work** and give the leader an objective. Check **Assignments** for missing workspaces, offline workers and results. Project notes arrive with the next job. The leader can return structured work for the team. When every member of a batch succeeds, exactly one review job is queued for the leader. A closed batch member requires manual follow-up.

For a new project, include the existing team and prepare a folder named with the project ID below each member's approved workspace root. The running worker discovers those folders automatically. To use a different existing checkout, set an explicit mapping and restart the worker. Each worker owns one identity and processes one assignment at a time. The UI allows multiple leaders. Two simultaneous projects can use distinct leaders or share one that alternates between jobs.

## Connecting different machines

The console listens only on 127.0.0.1. For each remote Windows or Linux machine, use an authenticated SSH tunnel to the console host. The host needs a configured SSH server. Keep the tunnel open in another terminal.

```console
ssh -N -L 8765:127.0.0.1:8765 account@console-host
```

Use the default server URL in setup. There are no inbound worker ports. For unattended workers inject MAESTRO_KEY through a local secret manager, otherwise the runner prompts on startup. Run one worker under each trusted service account. Configuration files do not contain pairing keys. The wizard writes these files locally and refuses to overwrite them.

## CLI adapter contract

Codex CLI, Claude Code CLI and Qwen CLI are selectable identity labels. The local operator supplies the installed executable and arguments for a noninteractive adapter. The label alone never selects a binary, account, model, permissions or unattended mode. This preview does not bundle or validate vendor-specific commands. If your CLI requires an interactive session, use the file transport.

Example configuration with an operator-owned executable:

```json
{
  "server": "http://127.0.0.1:8765",
  "runtime": "Custom CLI",
  "workspace_root": "/work/agent-one",
  "projects": {
    "0123456789ab": {"workspace": "/work/private-checkout", "shared": "/mnt/team"}
  },
  "command": ["/opt/team/adapter", "--stdin"],
  "timeout": 3600
}
```

Use absolute native paths. In Windows JSON, for example, write `"C:/Work/Ada"`. A CLI runs with its working directory set to the mapped folder. The first two lines of UTF-8 standard input provide instructions. The last line is the assignment JSON. The environment contains MAESTRO_PROJECT, MAESTRO_AGENT, MAESTRO_SHARED and a temporary MAESTRO_RESULT path. Write a JSON object to that file or print a final JSON object to stdout. Plain stdout becomes a completed text result on exit 0. A nonzero exit or an explicit false ok flag requires inspection. Avoid sending progress logs or secrets to stdout.

Example leader response, with the agent ID taken from the supplied team list:

```json
{
  "result": "I split out the import check and will review the evidence.",
  "rules": "Use the agreed shared folder for import examples. Write results in your project checkout.",
  "assignments": [{"agent": "0123456789ab", "task": "Check the sample import and report the exact failing row."}],
  "lesson": "Record the parser version alongside test evidence."
}
```

The worker may return only result, ok, assignments, rules and lesson. Only the assigned leader can delegate or update project rules. Each project starts with 24 automatic slots. A batch uses one per child and one for the return review. There are at most 16 children in one response. The owner can replenish the allowance. Manual assignments are separate. These are work limits, not token or billing limits.

## File transport

Choose **files** during setup, or set `"transport": "files"` and `"shared"` to an existing private drop directory. Each machine can mount the same drive differently. With explicit project mappings, include shared inside each mapping. The worker writes a request under:

```text
<shared>/maestro/<project-id>/<agent-id>/<job-id>-<attempt>.request.json
```

The agent reads the request JSON and writes the same basename ending in `.result.json` using the response contract above. Write a temporary file and rename it into place after closing. The worker waits for the exact attempt. Protect each mailbox with OS-level permissions. Requests include individual memory and project context. Anyone able to write the leader's result file can issue delegations. Retain or delete these files under your own data policy. The leader chooses conventions for direct collaboration outside this transport.

## Operation and recovery

- A worker polls every five seconds while idle. Running commands renew their claim roughly every ten seconds. A lost claim expires after 75 seconds on the next state check. An interrupted assignment goes to **Needs review**. Inspect processes, files and any external effects before choosing Retry or Close. The service ignores duplicate acknowledged completions. External side effects are not guaranteed exactly once.
- Pause prevents new starts. Running assignments can finish. Revocation disconnects a worker and cannot guarantee termination of its processes or descendants. Stop local processes first. Default command timeout is one hour and is configurable per worker.
- Set `--home` to change the local storage directory. The default is `~/.maestro-workforce`. Back up office.db while the server is stopped. Keep the database on a local disk. The preview serializes transactions over one SQLite state document, with a 500-event dashboard window and an unbounded stored history. It targets small trusted teams.
- The console has one owner. Keep it private. Memory, results and project data are plaintext on disk. Use isolated accounts, restrictive permissions and approved CLI settings. Commands inherit local account access and environment. A working directory is not a sandbox. No privileged package installer, remote shell service, model subscriptions, provider credentials or automatic Git promotion are included.
- On restart workers reconnect by key. Each run gets the current handbook, curated identity memory, project notes, team roster and up to 25 recent messages and results. Native model sessions are not restored. Router labels can be changed without discarding the identity. Reconfigure the local worker to match.

## Verification

```console
python -m unittest -v
python trial.py --headless
```

Local Linux checks cover concurrency, restart, late results, access isolation, duplicate responses, setup, new workspace discovery, mailbox transport, real child processes, inventory and delegated review. Browser checks exercised creating a leader and project, queuing work, pausing, resuming, posting notes and navigating on a narrow viewport. Windows execution, a physical multi-host shared drive, live model sessions, long-duration behavior and independent review are pending. Keep the preview on its feature branch until those checks are complete.

Icons are from Lucide. See LICENSE-icons.txt.
