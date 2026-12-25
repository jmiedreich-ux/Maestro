# Maestro Workforce Server 2.30.0

[Session timeout](network/OPERATIONS.md#workforce-server-2300) sets when idle conversations release memory. Set a machine default or choose Always running for individual agents.

[Windows background sessions](windows/README.md) explains the one-time move to an independent Runtime account and fresh provider sign-ins.

[Source and merges](network/OPERATIONS.md#workforce-server-2280) describes how agents use separate checkouts and the Leader integrates their work.

[Tool access](network/OPERATIONS.md#workforce-server-2270) uses the same application catalog on the console and agent hosts. Set workspace defaults, then adjust an agent or a project.

[Leader-owned sprints](network/LEADER-CONTROL.md) start with one handoff. The Leader decides how to plan, delegate, review and deliver. See [sprint controls and tool access](network/OPERATIONS.md#workforce-server-2260).

[Project chat](network/OPERATIONS.md#workforce-server-2255) has a shortcut to the latest message and one completion card per sprint. Open the sprint report for details.

[Project chat and sign-off](network/OPERATIONS.md#workforce-server-2254) keep team updates in time order and show the result without a second approval.

[Reconnect AI providers from your phone](network/OPERATIONS.md#workforce-server-2250) in **More → Machines → AI Providers**.

## Pick up work

Start in **Home → Needs you**. Select a blocked assignment, failed reply, stopped attempt, agent warning, pending file or approval to open it. The badge counts individual items, including each pending file. A stopped attempt can belong to an assignment that is still in review.

On desktop, use **Jump to** or press **Ctrl K** (**⌘ K** on Mac). Type part of a project, person, conversation, assignment or tool name. Use the arrow keys and Enter to open a result or Escape to return. Expand the navigation rail for project shortcuts. Maestro remembers the rail width on this device.

Use **Chat** for private conversations and groups outside projects. Open **Projects** for all conversations tied to a project. Open a project to see **Overview**, then choose **Chat**. On desktop, search the conversation list or choose **Unread**. The list stays open across project tabs until you collapse it. On a phone, tap the conversation title to switch conversations, summarize, mark messages read or open project tools. **More** opens secondary sections. **More chat actions** is for the current discussion.

Open **Library** to find shared documents, skills, components and experience. Search a decision by its subject or original filename. Open a document to read it, check its source and see the reviews. Use **Pending** to select and review several files together. Select each file you want to publish in the review window. **Approvals** has its own rail item. Under **More**, use **System Health** for services and cloud usage or **Machines** for development tools and runtime settings.

## Desktop settings

A setting lives with its owner. Choose **Settings** for the workspace, open a project’s settings for its team, or open the agent’s profile for personal preferences. Select a section from the side list. **Settings → Chat → Show tool calls** controls whether command and tool output appears in chat across the workspace. It starts off. Drafts stay in this tab while you move between sections. Save before leaving the app.

- **Workspace** controls model availability, Help with AI, shared instructions and work limits. Open **Standards** to choose which settings are required and which can change.
- **Agent** owns role, memory, skills and normal model. **Work preferences** lets the agent follow a different default across projects. **Machine settings** explains host defaults and tool choices for this person.
- **Project** owns its team, brief, source access, team instructions and local exceptions. Clearing one exception restores the inherited value. Leader Rules belong to a particular Leader on that project.

**What [agent name] gets** shows the saved model, tool restrictions, effective settings and introduction for a new conversation. Values apply in order from Workspace → Agent → Project. **Required** stays fixed. **Can tighten** only permits stricter limits. **Default** allows overrides at the levels checked by the workspace. A saved exception that conflicts with a rule stays on file. The preview explains which value applies and why.

## Guidance and approval

**Review guidance** lists the original Markdown sources and identifies duplicate, changed and unavailable files. Choose a document, select a section or highlight one instruction and choose **Separate selection**. **Help with AI** can suggest a label and explain a conflict. Review the wording, then approve, defer or reject the selected passages. Only approved classifications reach agents. The original text stays intact.

**Required** is an instruction every applicable agent receives. **Recommended** gives a default approach. **Reference** supplies background. Maestro enforces the structured work settings in software. The agent interprets the written instructions. The versioned Maestro mission and five principles come with the product, remain read-only and apply to every agent and Help with AI request.

## Work and project conversations

In a project's [direct chat with its Leader](network/OPERATIONS.md#workforce-server-2251), list work, start an assignment now or save items for the next sprint or backlog. Starting now sends the objective to General for execution and review. Queued items do not start a sprint.

In **General**, choose [AI Topics](network/COMMUNICATIONS.md#reading-general) to read related messages together. Resolved discussions fold into short summaries and move to **History** after 48 quiet hours. Discussions you follow and decisions that need you stay visible.

The Leader can create several distinct assignments from one request. Each has its own receipt. Only an unresolved question from the project Leader gives a project a red **Needs you** badge. Select the badge to open that question. **Blocked** means the Leader is handling an obstacle. **Working** means work is running. **Active** means the project is available. The assignment count includes completed and queued work once each.

On desktop, resizing the conversation list applies across that project. Chat follows the latest message when you’re at the bottom. Scrolling up or following a message link keeps your reading position.

## Windows updates

Open **Machines** to check the service, worker and companion. On a Windows machine with coordinated update support, **Update when idle** covers all its agents. See the [Windows guide](windows/README.md) for the first upgrade from 0.7.0.

## Leadership preferences

Choose how Leaders start approved work, delegate, follow up, handle obstacles, verify results and report back. Expand a label to read its effect. **Try suggested choices** previews one possible setup. **Help with AI** can suggest individual selections. Review the affected projects and save only the changes you want.

## Editing and searching

Use **Write** and **Formatted** on the same page. **Help with AI** opens beside the draft. For Leadership, each suggestion shows its source and the sentence the Leader would receive. Uncheck changes you do not want, then select **Accept selected**. Accepting a suggestion edits the draft. Only **Save changes** writes the result. A conflicting update leaves your draft available for comparison.

A search in **Work** follows you from the queue into a stage and back. Counts show how many items match. Clear the search to see the whole plan. On a phone, choose **Next sprint** before **Add work** to plan an assignment for that sprint. Review the timing before saving.

## Help with AI

Select text or use a whole field, then choose **Help with AI**. Open **Sources** to see the exact guidance included, read excerpts or uncheck individual items. A project editor picks the project automatically. When editing a shared role or handbook, choose a project to include its instructions and decisions in this comparison. The document you are editing keeps its original scope.

Switching projects keeps each suggestion and request separate while writing help is open. Refreshing the sources keeps your exclusions. New or changed passages are unchecked until you select them.

Choose **Check for conflicts** to compare the draft with the selected sources. Open a flagged source to check the evidence. These are suggestions and may miss a conflict. Ask for revised wording, compare it with the original, then choose **Accept edit** in Settings. **Undo suggestion** restores the previous text until you edit it again. Save the form when ready.

On desktop, **Settings → Help with AI → Change model** lists approved models available on the AI Box and their supported reasoning levels. Writing starts on local Qwen4. For a cloud model, confirm each request before sending the text and selected guidance. Usage may be billed. This setting leaves agent models unchanged.

Writing help is available for editable Markdown, project instructions and notes, agent guidance and assignment objectives. Use the named controls for structured values. Generated reports are under **System Health → Settings report**.

## Project work

Open **Work** for Current, Next sprint, Backlog and Done. Use **Add** to create a work item or issue. Both default to Backlog. Use **Issues** or **From chat** to narrow any stage. Search by task, owner or issue number. On a narrow screen, scroll the list horizontally to see the remaining columns.

Open a title for details or use its row menu to change responsibility or move work. The Leader continues to coordinate the team. Select several planned items to move them together. Current starts work immediately after confirmation. **Next sprint → Review & start** reviews the entire plan, even if a filter is active.

An open issue starts in Backlog and keeps its number when scheduled. The issue page links to the source and lets you customize the assignment. The Leader can [close verified issues](network/OPERATIONS.md#github-updates-from-the-leader). A manual completion records the Captain’s decision without claiming verification. An open issue still needing work remains in Backlog.

Done counts only completed assignments in the active sprint. Expand earlier sprints, work completed outside a sprint, closed issues or review records to see history. Searching Done opens the matching groups.

## Workspace settings and health

Desktop Settings shows where each value comes from. Project Settings holds team instructions and Leader Rules. System Health shows the running server version, service checks, machine versions and cloud usage.

Each participant runs a native CLI session per conversation. The Workforce Server saves the conversation, routes team calls and presents approvals. The host keeps the provider history and checkout. On Windows the service carries messages and the signed-in companion runs the CLI.

The tested versions are Codex CLI 0.179.0, Claude Code 2.1.353 with Python SDK 0.2.200, and Qwen Code 0.30.8. Qwen uses a local endpoint and queues messages during work. Its approval window is ten minutes.

Production uses the host's persistent service and paired workspace. The server and Windows host have separate version numbers. Keep the previous server stopped and back up the workspace before switching releases. Never share a database between running versions.

For each server release, update [the server version](network/operations.py) and tag the same commit with `vMAJOR.MINOR.PATCH`. Increase the patch number for fixes, minor for compatible features and major for breaking changes. Check System Health against the tag after deployment. Update the [Windows package version](releases.py) and its manifests separately when the runtime or companion changes.

For an isolated preview, use the [network build instructions](network/README.md) and run `python -m v2 --home /path/to/private-copy` against a separate copy with an existing hub and console pairing.

See [conversation controls](network/COMMUNICATIONS.md) and [Windows setup](windows/README.md). The older standalone instructions below describe a separate application.

[Workforce roadmap](ROADMAP.md)

[Try the private peer network](network/README.md) with a stable console address, owner sign-in and paired machines. This preview uses a separate workspace.

[Captain’s guide](network/COMMUNICATIONS.md) covers project channels, private conversations, roadmap approvals and the activity view.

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

## Runtime settings from the dashboard

Use **Workforce → select an agent → Runtime settings** in the live console. For a CLI on the server, choose **Use this server → Attach agent**. This invalidates any previous pairing for that identity. Stop the old worker first. Saved projects, history and memory stay attached to the agent. There is no per-agent JSON file to create. The built-in runner starts with the server and uses its OS account, environment and provider login. Local directories are under the server's data directory in agents/AGENT/work/PROJECT. Empty workspaces still need project files before meaningful code review.

1. Select an installed CLI. The worker looks in its own ~/.local/bin and absolute PATH directories. On Windows native .exe files are supported. A service account cannot assume access to desktop logins. Missing tools or credentials must be installed or authenticated on the host.
2. Leave Model ID and effort at the CLI defaults or supply a supported model ID and level. CLI and subscription support varies. Maestro constructs fixed commands locally. The dashboard never accepts arbitrary executable paths or shell arguments.
3. **Check login** checks the local CLI version and the Codex or Claude login status. For Qwen use **Test connection**. That button sends one short prompt requesting MAESTRO_OK and may consume model allowance. It sends no project files or assignment context. Login checks and probes run under the worker account. A login check cannot establish whether a particular model is available.
4. **Apply & start** enables assignment pickup. **Apply settings** saves without starting a stopped agent. With an active agent changes take effect after in-flight work finishes. **Stop agent** prevents new starts. **Restart** recreates the agent's execution pool after current work settles. Neither action restarts the OS service. The control connection remains available. Stopping the server stops its built-in runners.
5. Managed adapters use Codex read-only mode, Claude with built-in tools disabled, or Qwen plan mode. These are initial planning and review configurations. CLI processes run with the account's permissions, configuration and environment. Use trusted workspaces and dedicated accounts. Review the data that will be shared before changing a provider. For development requiring edits, use the separately approved local adapter workflow.

Upgraded paired workers with a certificate report their tools automatically. **Restore local configuration** on a paired worker returns to its prior file, inventory or adapter settings. A remote worker from an earlier version can continue its existing duties. It needs updated runtime files for dashboard management. **Use this server** would relocate it. Legacy profile switching applies to unmanaged workers only.


## Windows service and network setup

**Already paired?** Follow the [Windows update instructions](windows/README.md#updating-an-existing-windows-worker). Original services require a one-time upgrade. Later worker releases can be approved on each agent page.

Start with the [Windows runtime guide](windows/README.md) for remote agents. The Windows ZIP includes its own interpreter. Use **Setup.cmd** and a one-time code from Workforce. The paired Windows service starts at boot. It automatically prepares empty project folders and enables local file transport or administrator inventory. Use the manual CLI setup below for standalone, interactive workers.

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

For a new project, include the existing team and prepare a folder named with the project ID below each member's approved workspace root. The running worker discovers those folders automatically. To use a different existing checkout, set an explicit mapping and restart the worker. One leader can manage multiple projects concurrently.

## Parallel leaders and model changes

Upgrade the server and workers together. Pause projects and finish current work first. Stop the server and workers, back up the local database, replace the application files, then restart with the original home and worker configuration. Existing identities and pairing keys continue to work. Existing projects default to Normal priority. New session history starts with the first assignment after upgrade.

- **Workforce → leader → Settings → Role & memory → Concurrent projects** sets a limit of 1–8, initially 3. Use the continuous worker command, without `--once`. The service and worker both enforce limits. Each leader runs at most one assignment per project at once. Developers and administrators process one job at a time. Use separate, non-overlapping checkout directories. Lowering capacity lets running work finish.
- **Projects → Edit → Queue priority** changes which eligible project is picked up next. High precedes Normal and Low. Equal priority runs in queue order. Running work is never preempted. Sustained higher priority demand can delay lower priority jobs.
- **Workforce → agent → Project sessions** shows checkpoints and active work. Each agent and project pair has a stable Maestro session, its own last five task and result excerpts, and a checkpoint up to 4,000 characters. Return a checkpoint in the response or Maestro uses the start of the result. The worker supplies MAESTRO_SESSION plus MAESTRO_THREAD. The thread key changes when a different model profile first takes a turn. CLI adapters can map that key to their own conversation store. There is no automatic transfer of a vendor's private conversation state.
- **Assignments → Reassign** moves a queued non-leader assignment. Leaders also receive a queued list of their own delegated work and can respond with `"reassign":[{"id":"job-id","agent":"team-id"}]` for that project. When a delegated job fails or its lease expires, one diagnostic assignment goes to the project leader if allowance remains. It costs one automatic slot. The original job stays on hold. Inspect the existing work before choosing Retry or Close.
- **Workforce → agent → Settings → Role & memory → Role** changes the job type. Resolve all open work for that identity and transfer any projects it leads first. Switch away from Host inventory before leaving the administrator role.

### Switch runtime, model or reasoning level

Each choice maps to one explicit command registered locally. There is no automatic substitution between providers. On the agent machine run the following with your configuration filename:

```console
python worker.py agent.json --add-profile
python worker.py agent.json --check
python worker.py agent.json
```

Enter the runtime label, exact model ID, optional level or effort, and an argument array for a locally approved adapter. Example using an illustrative local adapter and model:

```json
["/opt/team/adapter", "--model", "model-a", "--effort", "high"]
```

Repeat for each combination, then restart that worker once. Leave the original command as the default. The executable must be installed. The adapter must actually select the named provider, model and effort through the arguments or MAESTRO_RUNTIME, MAESTRO_MODEL and MAESTRO_LEVEL. Maestro cannot verify what a provider ran from the label. Check the provider's own run evidence. File-based workers must implement the selection at the receiving end when using a file transport.

Open **Workforce → agent → Switch model**, select a registered profile and choose **Apply profile**. Changes apply to future starts on every assigned project. Active jobs retain their original command. If the selected route disappears, new jobs wait. A new provider receives the approved identity memory, shared handbook, project instructions, messages and session excerpts. Check that the project permits this before switching. Model settings are separate from team roles.


## Connecting different machines

Start the server with `python maestro.py --runtime-host 192.168.1.20`, using the server's own LAN or VPN IPv4 address. The host needs OpenSSL 3 for first-time certificate creation. The local owner console and the worker-only HTTPS listener on port 8766 are separate. Without --runtime-host only loopback is enabled. Keep this preview on a trusted network.

For Windows use the [automatic service installer](windows/README.md). For Linux use a private configuration directory, select **Connect worker → Create pairing code** on the dashboard and run:

```console
python worker.py agent.json --pair
python worker.py agent.json
```

Protect the adjacent agent.key file and agent.json. Direct pairing starts in file mode, except for the built-in administrator inventory. See the Windows guide for the same mailbox protocol on either platform. Agents may exchange messages using local outbox and inbox folders under the relay_root setting. The CLI receives MAESTRO_MAILBOX and the job includes mailbox. A shared drive is optional.

## CLI adapter contract

Codex CLI, Claude Code CLI and Qwen CLI are selectable identity labels. The local operator supplies the installed executable and arguments for a noninteractive adapter. The label alone never selects a binary, account, model, permissions or unattended mode. Manual profiles use local commands. See Runtime settings for the built-in planning adapters. If your CLI requires an interactive session, use the file transport.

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

The worker may return only result, ok, assignments, rules, reassign, checkpoint and lesson. Only the assigned leader can delegate or update project rules. Each project starts with 24 automatic slots. A batch uses one per child and one for the return review. There are at most 16 children in one response. The owner can replenish the allowance. Manual assignments are separate. These are work limits, not token or billing limits.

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
- On restart workers reconnect by key. Each run gets the current handbook, curated identity memory, project notes, team roster and up to 25 recent messages and results. Native model sessions are not restored. Switch registered profiles without discarding the identity.

## Verification

```console
python -m unittest -v
python trial.py --headless
```

Local Linux checks cover concurrency, restart, late results, access isolation, duplicate responses, setup, new workspace discovery, mailbox transport, real child processes, inventory and delegated review. Browser checks exercised creating a leader and project, queuing work, pausing, resuming, posting notes and navigating on a narrow viewport. Windows service execution, physical multi-host delivery, live model sessions, long-duration behavior and independent review are pending. Keep the preview on its feature branch until those checks are complete.

Icons are from Lucide. See LICENSE-icons.txt.
