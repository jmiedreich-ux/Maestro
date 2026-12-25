# Workforce Server operations

## Workforce Server 2.30.0

In Machines, open Runtime settings and choose Machine defaults or an agent. Edit Session timeout above the provider tabs. The default is 30 minutes. Choose a whole number of minutes or Always running. An agent override applies across providers. Select Use machine default to follow future changes.

Sleep disconnects the idle provider session and keeps the conversation and files. The timer starts when work ends and stays off during work or a decision request. Existing rooms pick up changes on the next check-in, normally within 30 seconds. Elapsed idle time counts toward a shorter timeout.

Always running keeps existing eligible sessions available and resumes their threads when the Runtime restarts. It does not create a conversation, replay work, sign in to a provider or override a pause. The machine must stay awake. Open sessions use memory.

## Workforce Server 2.29.0

Machines reports Runtime availability separately from an interactive desktop. After [one-time setup](../windows/README.md), Windows development and provider sign-in run in Runtime Sessions. The desktop_status command reports display readiness and size without capturing or controlling the screen. Linux continues to host sessions directly.

## Workforce Server 2.28.0

Each agent has a separate checkout for its project session. On Linux and Windows the host refreshes the reference to the project branch. The agent checks the current revision, brings its own branch up to date and preserves unfinished edits. Refreshing never resets a working branch.

The Leader can assign parallel work on the same file. File notes from older clients are suggestions. They have no effect on permissions or scheduling. Project membership, the project read-only switch, host identity and repository checks still apply.

For code delivery, commit the changes and use `report` with `status=done` and `include_changes=true`. For a report without code, omit the flag. The Leader can see commits and files in `work_details`, sign off on revisions and choose the delivery target. Git combines compatible changes. If a merge conflicts, the Leader receives the affected filenames and can assign a correction, review it and retry.

## Workforce Server 2.27.0

On desktop, open **Settings → Tool access** for workspace defaults, **Workforce → an agent → Settings → Tool access** for that agent across projects, or **Project settings → Tool access** to adjust a participant in one project. Search by action or tool name. Choose **Allow**, **Block** or **Inherit**, then save. A project choice takes precedence over the agent choice for project operations. Existing project exclusions remain in place.

Role defaults give the project Leader access to planning and coordination. Grant individual permissions to delegate them. A grant takes effect on the next call. It does not change membership, source access, sprint state or the need for a genuine Captain request where indicated. Workspace operations can affect all projects. Use a private workspace conversation for those operations.

Grant console actions only to a trusted agent on its profile. The signed-in console supplies the connection for device settings, provider recovery, live subscriptions and sign-out. Signing out, session expiry or restarting the server ends that connection. Re-save the agent grant to reconnect. See [the shared catalog](LEADER-CONTROL.md#shared-tool-catalog).

## Workforce Server 2.26.0

Use **Work → Current** to pause, stop or resume a sprint. Pause holds new attempts and lets active turns finish. Stop also requests cancellation of sprint turns and clears automatic continuation. Check any unconfirmed stops on the host. Resume retains the original scope and recorded work. Reopening the project alone leaves a stopped sprint stopped.

Use **Project settings → Tool access** on desktop to view or disable tools per agent. Restoring a tool keeps its project and role permissions. See [who makes each decision](LEADER-CONTROL.md) for API and MCP access, recovery and verification.

## Workforce Server 2.25.5

Scroll up in chat to reveal **Jump to latest**. It changes to **New messages** when a reply arrives. Use either button to return to the bottom and follow incoming replies.

In shared chat, open **Conversation settings → Agent sessions** from the conversation menu. On a phone, tap the title and open **More chat actions → Agent sessions**. Direct chats keep their own model controls. Open decisions stay visible.

Project agents are asked to give the result first and skip repeating the issue. Expand a handoff to read the full text. Work keeps the assignment and review records. General shows one completion card for the sprint. Open **Sprint report** to see the evidence and limitations.

## Workforce Server 2.25.4

Chat shows one **Working** line per active reply. Expand **Work details** to inspect the saved steps. Updates from the same reply have a paragraph gap. When someone else speaks, their message stays between the earlier and later updates, including after reopening chat.

A report delivers the result to the Leader. A return message to the sender is informational by default. Set `expect_reply` to true for a new question or action. The Leader’s signed completion closes the work in General. The sprint report remains available. Closing a separate topic is optional and independent of acceptance. Use **Needs you** for open decisions.

## Workforce Server 2.25.3

Install the paired 0.10.1 update from Machines while the Windows desktop is signed in. Wait for the service and companion to check in. Verify that project workspaces still report revisions and that background checks and Claude sessions no longer open terminal windows. User-initiated terminal sessions remain interactive.

## Workforce Server 2.25.2

In a project’s **General** conversation, choose `@everyone` from the mention list or type it to request replies from all enabled project and workspace chat agents. Each reply stays in General or the original thread. Select the reply count to see who responded, who is still working and which requests failed.

An ordinary message in General still goes to the Leader by default. Private chats, named groups, separate topics, targeted session controls and approval answers keep their own recipients. Existing messages are never rebroadcast.

## Workforce Server 2.25.1

Choose **Stop** beside Send to interrupt a running reply. When several agents are responding, use Stop beside the individual agent. Typing a follow-up sends guidance to the agent. Earlier progress stays above the follow-up.

In a project's private Leader chat, ask to start now, schedule for the next sprint or add work to the backlog. Immediate work sends the objective to General where the team can coordinate review and delivery. Private chat history stays private. Scheduling does not grant source or publication access. Existing project settings still apply.

## Workforce Server 2.25.0

Open **More → Machines → AI Providers** in a signed-in, private Maestro session. Check the machine name. The AI Box and Windows use separate accounts, even when they use the same provider. A Windows desktop session must be signed in with its paired 0.10.0 or later companion connected. The phone can be elsewhere.

- For Claude, tap **Reconnect**, open Claude, approve, then paste the returned code into the Maestro dialog on the same device. For Codex, enter the displayed code on OpenAI’s device page and approve. Device sign-in must be enabled for your OpenAI account. Never share codes in chat.
- Only the initiating session can retrieve a sign-in prompt. The CLI runs on the selected machine and handles the credentials. Cancel closes the attempt. Unfinished attempts expire within ten minutes. If a provider still reports connected after rejecting your credentials, open **Account trouble?** to sign in again.
- Home groups sign-in alerts by machine and provider. Health refreshes every minute. **Check again** requests a fresh reading. The local Qwen endpoints use no cloud account. **Start service** asks the AI Box to start an unreachable service with its existing permissions.
- **Chat fallbacks** are off by default. A backup receives new Captain chat messages and conversation context when the primary reports a lost login. The model must be approved and available on the same machine. Switching providers opens a separate provider session. Saved settings, explicit model choices, scheduled reviews, assignments and the local Librarian remain unchanged. Messages already sent are never replayed automatically. Retry failed work after checking the previous result.

For verification, use a private workspace copy and real installed CLIs. Check signed-out and connected accounts, challenge isolation between two sessions, cancellation, the phone dialog, affected profiles, fallback selection and removal. Verify the signed-in CLI and refreshed account state after the owner completes authorization.

## Workforce Server 2.24.4

Open a project and message its Leader to list work or add items to Backlog. Scheduling requires a Captain message in that turn. Workspace chat has no project scope. The Leader can see the saved objectives under Work without posting private chat messages to the team.

For a recorded backlog batch, run `python -m v2.tests.project_backlog PATH_TO_HUB` from workforce on an idle server. The check reads the source databases in read-only mode and exercises the request in a temporary hub.

## Workforce Server 2.24.3

Architecture → Map shows every scanned component. Components without detected connections appear below the diagram. Arrows point to dependencies, and arrows at both ends mean each component references the other. Select a component to highlight its connections, follow a neighbor or open component details. The Connections list retains the underlying evidence. Intended designs remain separate from observed source.

## Workforce Server 2.24.2

Work → Issues shows open and closed repository issues across stages. The badge counts open issues. Use Issues here to filter one stage. Issue details return to the originating issue list.

## Workforce Server 2.24.1

Project pages share the Overview tab’s starting edge, including when the conversation sidebar is collapsed. The change is scoped to desktop project layouts.

## Workforce Server 2.24.0

Architecture now contains Decisions, Changes, source and sprint comparisons, and Ask the Leader. Missing revision pairs are unknown. Proposals stay separate from accepted guidance. Specialist evidence reaches the Leader as project context. Questions open a private project conversation only on Send.

## Workforce Server 2.23.0

Project context is shared by session introductions, resumed turns and What the agent gets. The Leader can propose an intended design once and set component owners and backups. Existing assignments and explicit overrides remain in place. Read-only lookups use the active conversation's project. Team links to component ownership.

## Workforce Server 2.22.0

Architecture now starts scans on its own. The map distinguishes committed code, agent observations and intended design. Source evidence includes directional references and scan coverage. Missing evidence in earlier manifests cannot establish deletion. Choose the tracked branch under Scan details. The scanner uses approved GitHub access and never runs project code.

## Workforce Server 2.21.0

Project pages share Overview, Conversations, Work, Architecture, Files and Project settings. Chat on the rail is for conversations outside projects. Home and Overview share action links and agent presence. Unknown scan differences are withheld pending verified coverage. Work retains its source filters and sprint history.

## Workforce Server 2.20.0

Use **Approvals** for agent requests, proposals and milestones. In **Library → Pending**, use Select pending to include every pending file matching the filters. Review selected opens a read-only preview until you check files and choose Publish checked files. Only one version of a file can be published per batch. If a file has changed, review it individually. A failed batch stops at the first error and reports how many files were published.

The desktop project sidebar groups open conversations by Project and Agents. Search includes closed conversations and agents you have not contacted yet. Unread narrows the list. An amber label indicates a pending decision.

Chat uses the same reading column for direct, group and project conversations. Expand a timed row to see the saved thinking summary when one is available. “About” marks an estimate based on the previous recorded update in the same reply.

Select the model beside an agent’s name in private chat or under Agent sessions in shared chat. The choice takes effect on the next chat turn for that agent in that conversation. The menu uses the approved models and effort levels reported for the current CLI on that machine. Choose **Use agent default** to return to the profile. Active work and assignment overrides keep their own settings.

A usage limit appears once in the agent’s chat status. The reset time comes from the provider. A successful turn by the same agent in that conversation clears it. The original message remains unanswered unless retried. Choose **Message actions → Retry unanswered message** to send it again. Earlier failures remain in the session records.

### Following a project

[General](COMMUNICATIONS.md#reading-general) computes discussion state across the room before paging. It uses recorded resolutions, request outcomes, feedback and completed assignments. The 48-hour clock starts at the latest recorded activity, including linked replies and the resolution itself when dated. A follow or open request takes precedence. Reading, generating a summary and browsing History leave this clock alone. Moving to History changes the view and preserves the original records. No cleanup job is required.

With General open, the server can ask local Qwen4 to group up to 16 eligible exchanges drawn from the latest 60 messages in that view. History has its own topic list. The model sees excerpts from that project only. The server checks the message references, a shared subject word and a 48-hour span before displaying a group. Suggestions can miss or mislabel a subject. They never resolve work, change the conversation or decide whether to alert the Captain. If local AI is disabled or unavailable, chronological chat and History still work.

The signed-in view requests short summaries for nearby discussions. The hub checks the current messages and local Qwen4 setting, then runs one exchange at a time outside the workspace transaction. A summary stays in memory for up to a day. A correction or a different set of messages changes the summary key. If the model is unavailable or disabled, or its supporting phrase cannot be found in the exchange, the row shows an excerpt. A matching phrase does not guarantee an accurate summary. No cloud model, agent turn or chat post is involved.

Home groups Leader questions, failures, approvals and pending reviews in Needs you. Use the project name to open Overview or select an alert to open its destination. Earlier flags remain available through the chat actions menu. The project count comes from the assignment list. Repeated attempts do not add assignments.

The desktop rail keeps project navigation separate from workspace tools. **Jump to** searches available destinations in the loaded workspace. It does not send search text to providers. Returning to Chat from within a project restores the most recent shared topic in this tab if it is still open. Private conversations are never used for that route.

The Library shows a brief subject for generated engineering decisions with a Problem section. This is derived for the Captain's view. It does not change the document, filename, visibility, agent manifest or approval state.

### Leadership

Workspace defaults apply first. A personal exception follows the agent across projects. A project exception applies last and only to its own team. Workspace standards determine which overrides apply. Required choices cannot be replaced. Can tighten accepts stricter limits only. Defaults have separate Agent and Project permissions. Clearing an exception restores its parent. Restricting overrides preserves earlier saved values for inspection.

The current project Leader receives the selected sentences on the next project turn. A project override follows the Leader role when the team changes. The separate Leader Rules file belongs to that person and project.

The Workforce Server saves explicit choices in the workspace and generates the effective Markdown in the Leader’s project folder. Use Settings to change the generated preferences. They guide the model and leave scheduling, permissions, approvals, model selection and the project brief unchanged. Clearing preferences removes the additional guidance on subsequent turns.

### Protected instructions and Markdown

The release contains one [mission file](MISSION.md). Only product development changes this file and its matching digest in mission.py. A missing or damaged copy blocks new model requests with an explanation. The original workspace files remain editable. The mission is always in the model instructions, separate from selected sources. Writing results and approvals must match the current mission revision.

In **Settings → Review guidance**, choose **Distinct contents** to review one example of each text. A separate local review can place draft labels in the private hub’s guidance-drafts directory. A draft only appears for a matching document, owner, project, content version, passage boundaries and mission revision. A shared suggestion needs a separate decision for each source. Review any conflicts and select the passages to approve, reject or defer. Unapproved suggestions have no effect on agents.

The desktop guidance inventory lists workspace, agent and project documents, saved skills and Library Markdown. A derived combined report is read-only. Approval records store the original owner, project, content hash and exact character ranges. The system checks the current version and wording on approval. Changed sources require review again. Published Library guidance stays within the original audience. Private project instructions never become workspace defaults through a review.

From the workforce directory, run **python -m network.verify_settings OFFICE_DB** against a trusted private snapshot alongside its agents directory. This compares rendered instructions against the agent preview and exercises required choices in a temporary copy. It never dispatches assignments.

### Writing assistance

**Help with AI** defaults to Qwen4 on the AI Box. The owner can change its model and effort separately from agents. Help checks model availability and workspace approval on each request. Cloud providers use a one-off session with tools disabled and require confirmation for each request. Aggregate provider usage includes these calls.

The editor previews the role, project brief, applicable Leader Rules and preferences, handbook, assigned guides, active lessons and saved decisions. It excludes superseded decisions, private chats and unrelated projects. Only messages marked as decisions in the selected project are eligible. Long sources may be excerpted and the editor shows the number omitted. The server rechecks the preview before sending the chosen sources with the field, request and prior review. Possible conflicts cite those sources. The owner decides which edits to keep.

Requests run outside the workspace database. Closing writing help discards the pending result. A provider may finish an already submitted request. Using a suggestion changes only the open form, which keeps its existing save and validation behavior.

### Schedule GitHub issues

Open **Work → Backlog → Issues** to see unscheduled issues. Use a row menu to move work. Use **Select** to move several issues from the same source page. A linked assignment keeps its original objective, conversation, scope and model when moved between planned stages.

**Backlog** saves for later. **Next sprint** waits for the Captain to start the sprint. **Undo** in the confirmation restores the last planning change, including queue order, while the plan is unchanged. **Current sprint** is available during an active sprint and sends only the selected items to its Leader immediately. A dispatched assignment cannot be recalled with Undo. Started issues link to their work. To adjust an individual issue before dispatch, choose **Customize assignment**.

The server checks the project, open issue versions and plan again before saving a batch together. A changed or closed issue requires a refresh. Scheduling does not update GitHub. The Leader receives the link and a snapshot of GitHub text as reference material. Work shows it separately from the objective. When a discussion exceeds 100 comments or 16,000 characters, the reference links to the full thread. Issue text grants no source permissions.

### GitHub updates from the Leader

Choose **Schedule** on an issue to link it to an assignment. The project Leader owns the decision. No additional approval is needed for the following updates.

- When the Leader reports partial progress or a blocker, the issue stays open. The Leader supplies a short public explanation of what remains.
- To close the issue, the Leader accepts the result and records what was checked and what passed. The assignment must finish. For signed source changes, publication must succeed and GitHub must confirm the commit. The Leader can provide a full commit SHA for a direct delivery. The issue gets a resolution and a link to the verified revision when one applies.
- A limited result, deferred work, outstanding verification or local-only code stays open. A teammate’s report alone cannot close an issue. An issue already closed on GitHub is left alone.

Work refreshes issues while open. An issue changed during work requires a new scope check. Closing an issue does not retroactively verify an assignment. Find closed issues under **Done**.

Only the Leader’s separate public note, a short status, a published commit when applicable and an opaque retry marker go into the GitHub comment. Keep private evidence and internal details in the summary and verification fields. If the public note is absent or looks sensitive, the server uses the status alone. The server saves pending updates with the assignment, checks the linked repository and issue again, and retries interrupted updates without repeating an acknowledged comment. No older assignments are replayed.

### Plan a sprint

Work opens on Current. Use Add for a work item or issue. The row menu changes stage or owner. A stopped attempt appears separately from the assignment’s status. Running tasks must finish before deferral or manual completion.

Search by title, owner or issue number. The sprint review includes the whole plan. The Done count covers this sprint only. Older work and closed issues remain searchable. Both creation forms default to Backlog.

In the project, open **Work → Next sprint**. Add an objective or select items in **Backlog** and move them to the next sprint. Use the position controls to order work. **Review & start** shows the queue and asks whether to continue after this sprint. The default is to stop and report. An open sprint stays separate while you plan the next one. **Start now** sends only the selected assignment to the Leader.

If someone changes the plan while you are editing it, review the latest list before trying again. Assignment counts include each objective once. Open **Execution history** for individual attempts. For the Maestro repository, **History → Source releases** shows the GitHub publishing tools.

### Project status and cloud use

Each project counts assignment records once, including completed work and future work. Individual attempts, reviews and delegation stay in history. An open question from the current Leader takes precedence over an obstacle or live work. Opening the question leaves it pending. Review findings never sign off a sprint. Only the Leader can sign off with an explicit disposition.

There is no Maestro cloud task counter. Check **System Health → Cloud usage** for provider activity and available cost data. Provider quotas, approved models, host availability, owner decisions, project source permissions, conflicting paths and configured work capacity can still affect delivery. A specialist review timeout applies to its own request.

### Service health

System Health → Services checks the session journal, team tools, reminders, phone alerts, architecture monitor, daily backups and context checks. When local Library services are enabled it also checks Library reviews and requested specialist work. Back up now completes after the database copies pass integrity checks and the agent documents are copied.

## Finding a setting

Workspace settings live in Settings, project settings in each project, and agent settings on each profile. Only the agent preview combines all three. Choose a section from the side list. Workspace settings open on Standards. The browser stores destination identifiers per owner and console. Draft text stays in the tab. System Health holds services, cloud usage and the generated settings report. For machine diagnostics, open Machines and expand Details.

- **Work & reviews** separates shared rules from assignment defaults. An individual project choice can equal its parent and still be an exception. Inheriting removes only that choice.
- **Brief & team** holds the project roster, objective and notes. **Team instructions** goes to the project team. **Leader rules** goes to the named Leader. **Source access** displays the project instructions alongside the technical read-only switch. An off switch confers no authority.
- **Role & memory** applies across projects. Changing the role replaces the guide after comparison. **Machine settings** shows the host defaults and agent exceptions. Using a tool default skips that machine setting.
- **Handbook** identifies the audience for each guide. Use **Formatted** to read and **Write** to edit the original text. Structured settings stay in their existing storage format with surrounding notes intact.
- **What [agent name] gets** calls the same introduction and tool resolution as a new session. It uses saved profile and project data. Unsaved Leadership choices are validated separately and applied to a copy for comparison. The preview excludes chat history and does not inspect a running process or dispatch work.

Run `python -m network.verify_settings /path/to/office.db` from the workforce directory against a trusted snapshot with its sibling agents folder. It opens the database read-only, copies the needed guides into a temporary directory and compares the preview with the session introduction and tool settings. It never contacts a model.

The Leader coordinates assignments, review and delivery through sessions. Library and component reviews, skill tests and explicitly requested reports run separately. Their results cannot start a job or hold a sprint. The server does not run the earlier dispatch scheduler, watchdog, ownership reassignment or automatic publication queue.

For current controls, transport, sign-off, and Markdown editing, see [Decisions and delivery](AUTHORITY.md). The earlier orchestration reference below documents historical releases.

## Leader sessions from 0.9.0

The project Leader owns engineering decisions. Assignments and team returns use the Leader CLI in the selected project and conversation. Session identity follows the Leader, project, conversation, runtime thread and model route across file revisions. The next turn gets current team, source, messages, reports and the assignment handoff. The Leader can delegate, work personally, ask for independent review, wait, continue or sign off. A developer returning incomplete results does not trigger another coding attempt. A pending human check goes back to the Leader through the conversation.

Project → Team → Leader Rules and Workforce → Leader → Leader Rules open the same optional Markdown settings. An empty file adds no instructions. Only the Captain edits these settings through the UI. The latest saved rules apply on the next turn. The server still checks authorization, model permissions, host availability, concurrency, spending and signed task receipts. Delivery uses the previously authorized branch and scope.

The AI Box keeps private UTF-8 documents under ~/.maestro-network/live/hub/agents/<agent-id>/. Profile.md, Skills.md, Role.md and Memory.md are loaded at dispatch. Under projects/<project-id>/, Project.md is generated from the active project, Notes.md holds agent-specific notes, and Leader Rules.md belongs to that project's Leader. Each assignment has a separate handoffs/<assignment-id>.md. Project.md and handoffs are generated files. The database retains work history, messages and receipts. No workspace documents belong in the source repository.

## Earlier orchestration reference

The earlier automatic planning, correction and verification paths below describe older records. New assignments use the Leader session above.

## Source handoff

The Leader reviews a temporary source snapshot from the task commit, with one directory per revision when several exist. The server supplies the commit IDs and parents. A blocked Windows return may preserve a private checkpoint for correction. It cannot be integrated on its own. A corrected return starts at that checkpoint, and review covers the cumulative diff. CLI result envelopes may be plain JSON or fenced JSON with a trailing project message. An explicit false completion flag takes precedence over successful process exit.

## Model availability

Settings → Available models controls workspace agents, specialists, skill tests and temporary overrides. Workforce → agent → Settings lists only approved versions reported by that machine. Select a version explicitly. A blank version or a disabled selection pauses new work and replies until a valid model is selected. Existing settings are retained, and a running call can finish. Inventory requires no language model.

Project and workspace execution limits can narrow temporary choices further. Overrides require a valid permanent selection and are checked again at dispatch. Changing available models does not rewrite saved profiles or override lists.

## Earlier scheduler deployments (before 2.5)

The private Network user service starts the Hub, local Runtime Clients, Library and architecture monitor. It does not need cron or an open SSH connection. Office SQLite serializes state transitions. Runtime tasks, review dependencies, timers, work limits and due events persist. A scheduler checks due events approximately every three seconds, checks progress every 15 seconds, refreshes ownership every five minutes and queues daily context checks and SQLite backups. External Git and backup work runs outside the database transaction on the scheduler thread. Long operations can delay its next tick. Inspect failed receipts before retrying. The two database snapshots are individually verified. Take a stopped-service copy for a coordinated restore. Monitor available disk for backups and Git caches.

Settings → Server operations shows scheduler, specialist and map health, timers, limits, queue and recent events. Pause holds new assignment dispatch and pending integrations. It does not kill in-flight work, chat or independent reviews. The specialist team has separate Library, knowledge and review workers with one local inference slot and three cloud slots. The specialist review timeout applies to reviews and skill tests. Live Codex conversations use the provider’s context window and can continue while the agent works. Development capacity is governed separately. Scheduled DEE monitoring is off by default and uses the existing evidence collection when enabled.

## 1–2. Starting context

The versioned role instructions live in handbooks.py. The Captain's workspace handbook, published skill assignments and existing memories retain their own authority and provenance. Scope narrows from identity and role to project, component, active conversation and task. Do not treat old plans or messages as new instructions. Inspect Workforce → agent → Context. Verify context checks required sources. Verify understanding opens a separate private skill test where supported. The dispatch fingerprint records metadata, not a transcript or proof of comprehension. Oliver remains inventory-only unless expressly configured otherwise.

## 3–4. Scope and scheduling

Use Assignments → Plan work. Now creates a Leader task immediately. Next sprint waits for Captain start. Backlog stays unscheduled. A standalone “let’s implement that” in a project topic uses its objective, “add that to the next sprint” queues it and “put that in the backlog” defers it. A command is not general natural-language classification. The project read-only setting applies to the whole team.

Start next sprint selects the scheduled set. Stop and report is the default. You can opt into one additional sprint or continue until the scheduled queue empties, and revoke continuation. Explicit immediate work can join an active sprint. Scope ends after assignment checks, independent sprint inputs, DEE review and any necessary integration. The sprint review goes to project chat.

## 5–6. Boundaries

Workspace limits can be overridden in a project. Defaults include three corrections per finding, two identical failures for repeated-failure escalation, three correction cycles, two reassignments, depth three, twenty delegated tasks, 15 idle minutes and 120 assignment minutes. A failed task can pause earlier. The Captain can extend a held assignment. Review the additional allowances listed in that dialog. Only verified in-scope head findings are eligible for an automatic correction. Missing evidence and scope questions need attention.

Temporary model and effort requests must fit the configured allowlist, enabled workspace models and fresh local host capabilities. Explicit routes apply to one task. Default routing retains the agent configuration. Local preference is advisory. Controlled source work uses host Codex or Claude CLI. The cloud counter counts task starts, not billed tokens or specialist calls.

## 7–9. Ownership and execution

Ownership guides the Leader when choosing a developer. A Captain override pins the primary and optional secondary owner. Delegating a task leaves those owners in place. An agent handles one assignment at a time in each project. Different agents can work in parallel on any part of the project.

The MCL Engineer reports to the Director of Engineering Excellence, maintains Maestro.Components in its own project and protects existing consumer versions. The Director advises and reviews independently. Existing component pins take precedence.

## 10. Review and delivery

Each agent works in an isolated Git checkout. See [source and merges](#workforce-server-2280).

Verification checks Git whitespace and applicable syntax. A repository may supply .maestro/verify.sh in the approved base revision. The AI Box runs this check against the proposed and integrated trees with a read-only checkout at /src, scratch space in /tmp, no network and no user home. Write build output under /tmp. A syntax check is not evidence of a successful build, a Windows test or Narrator behavior. The Reviewer must receive evidence from the actual commit. Review packets are bounded excerpts. Integration checks commit ancestry and runs the checks again.

## Team communication and recovery

Agents use the team tools to send messages in their conversation. A request for a reply starts a turn. A note is available with the recipient’s next message. A message alone grants no access to code.

A failed source attempt goes to the current Leader before a general investigation. The Leader may order a specific retry, move work to an eligible project developer or stop for a decision. The original paths, host restrictions, time, cost, repetition and reassignment limits still apply. Earlier attempts stay in history. Never use a planning-only project to run source work.

Integration records local refs under refs/maestro/integrated in the private delivery cache. An explicit sprint publication choice creates codex/sprint-<scope> and verifies its remote revision. This does not merge a branch or deploy an application. Standalone source integration remains local. Existing Network release publication is independent of this switch.

### Managed sprint review handoff

After the independent reports and DEE finish, the scheduler assigns one read-only disposition to the current project Leader. A flagged report returns the Leader's response to independent review within the assignment's limits. Missing reviews, exhausted limits and unresolved decisions stay on hold. A clean review still receives a Leader closeout unless the Leader already reconciled this sprint. The original task and any explicitly referenced completed jobs from the same project and conversation provide the evidence. Server receipt times are distinct from observation times.

### Assignment investigation (Workforce Server 0.5.1)

Before requesting Captain input, the scheduler routes unresolved assignment evidence to the project Leader. Returned constraints, failed tasks, a repeated structured schema on a referenced correction and specialist alerts can trigger review. These are signals to investigate, not proof of a particular cause. Existing verified source fixes retain their bounded correction path. No runtime upgrade or remote inspection is granted.

The Leader compares scoped results, reported runtime metadata, available documentation and the server distribution's reference implementation. An unknown host version stays unverified. The Reviewer and DEE check this diagnosis independently before the Leader reconciles it. Analysis jobs cannot dispatch new work or submit changes. Findings appear in project activity and the disposition in the originating discussion. Only resolved deliverables with successful underlying jobs proceed to sprint review. Unresolved decisions, missing evidence, unavailable reviews and hard execution limits stop the affected work. The investigation consumes the existing assignment budgets. Any recommended issue is advisory.

### Engineering judgment (Workforce Server 0.5.2)

The Leader's first investigation uses assignment evidence, role guidance and relevant published precedents. The server stores the initial assessment before requesting independent review. DEE challenges the trade-offs. The Leader reconciles the evidence and separately classifies the cause, present delivery outcome, recommended next step and revisit conditions. Classification is multi-label. Keep, monitor and propose are recommendations only. Missing labels stay unclassified.

Expand an investigation under Assignments to compare both recommendations, open the Library record or record an evidence-based evaluation. Assess Engineering Judgment and Product Improvement using the normal assigned-skill workflow. Never treat a label or issue count as proof of proficiency. A proposal can be a false positive and a decision to keep a design can miss a useful change.

The Library saves a project-scoped decision draft from the investigation and queues the Librarian's review. This draft captures the decision at that point in time. Sprint acceptance remains separate. Only published decisions can become precedents, with workspace or same-project scope. A recommendation alone cannot schedule work or authorize a repository write. Eligible linked projects can open an issue draft through the existing review flow. The server links exact-title repeats within a project. Review scope and search for related open issues before publication.

### Execution evidence and recovery (Workforce Server 0.5.3)

See [knowledge fidelity and code review](FIDELITY.md) for control paths, known limits and the read-only regression check. A managed review includes full task instructions, job and attempt metadata, approved baseline links and worker results. Server receipt times and client observation times are distinct. A Leader review retry is a separate action from repeating a measurement.

### Acceptance and limitations (Workforce Server 0.5.4)

Judge delivery against the approved objective. ACCEPTED means the required outcome is supported. LIMITED means the outcome is usable with an explicit qualification. BLOCKED identifies an unmet essential condition, missing required proof or a decision outside authority. A future enhancement does not itself prevent completion.

The Leader reconciles investigation findings and the independent reviewers assess the latest deliverable. Missing or ambiguous required verdicts cannot clear a managed gate. A Leader response to a flagged report must return through independent review. Required receipts, source controls, budgets, reviewer availability and publication checks still apply. Successful work remains in Completed with its qualifications visible on the assignment and in the sprint history.

### Planning before execution

For new managed work the project Leader first records the purpose, required outcomes and observable evidence, and the distinction between acceptable unknowns and blockers. This read-only planning turn starts when work is launched. The server holds execution until it accepts the Leader's response. Missing or invalid plans require attention. Planning cannot delegate, change rules, or submit work products. Existing work is not retroactively replanned.

Expand Purpose and acceptance criteria on the assignment to compare the dated plan with the original request. Execution and review share that same plan. Independent reviewers and the Leader must check every criterion against evidence and flag omissions or scope changes. The Captain's approved objective controls. A plan is never evidence of delivery. A documented limitation is acceptable only if all mandatory outcomes are supported.

### Leader submissions after delegation

When a planned batch returns, the Workforce Server asks the Leader for the actual deliverable, including the supported portion of any blocked work. The Leader's return goes to the Code & Fidelity Reviewer and Engineering Oversight. The Librarian receives an advisory copy separately. The evidence packet records the routing time and review IDs. Reviewers judge the content separately from routing. An unsuccessful return remains unsuccessful. Investigation receives the findings and cannot close over a missing required engineering check.

For local Qwen4 assignment and sprint knowledge checks, empty or incomplete replies and transient inference errors get one retry on the same model. Failed checks remain visible with a diagnostic category. The retry only reviews the same evidence. It never repeats a worker action.

### Leader continuity and review quality

Managed assignments keep a scoped evidence history including unsuccessful attempts. Local Codex and Claude Leader turns resume the same provider session within an assignment, conversation, Leader identity and model route. The service stores the session reference and developer folders privately under ~/.local/share/maestro-crew. Planning and recovery use restricted tools. Independent assessments stay separate. Workers also receive this history, the current authorization, applicable decisions, published precedents and capability references. A server reference alone cannot prove the client version. An ambiguous project command asks for a specific reply. Only a new approved scope may replace an earlier one.

The assignment display separates the effective hold from the Leader recommendation. Sprint display derives the blocking state from the entire cohort. Per-attempt manifests preserve source IDs and versions, history omissions, CLI version, requested settings and unreported defaults. Review counts include related sprint checks and are separate from the execution call limit. The project Context view groups pending engineering decisions by the recorded problem. Conflicting records remain pending. Published decisions cited by ID take priority in retrieval.

New plans number independently verifiable claims. Independent gated checks must report each claim as MET, PENDING or UNMET. MET requires a non-planning job ID with a server receipt in that assignment. Missing or conflicting evidence prevents clean acceptance. A citation establishes traceability only. The Leader and reviewers must judge whether the evidence actually supports the conclusion. Earlier plans retain their original contract.

The read-only compare_leader module validates historical inventory pairs and prints input hashes by default. Explicit --run requests two Leader assessments from the specified permitted Codex model with the same draft and observation. Only one receives a separate advisory opinion. No operational API, worker dispatch, model tools or approval authority is available to the adviser. Keep outputs private. Count four provider calls per pair separately from the live budget.

### Capacity and related work

The project assignment board shows Team capacity. Execution limits set the number of queued delegations per agent per project (default two, range one to twenty). This is separate from the running task and project limits. Work already accepted is preserved when a limit is lowered. Within the same project, an agent works on one task at a time. Active delegated jobs for that worker are served oldest first. Other project work contributes to the capacity summary without exposing its contents.

The Leader can plan while a different worker executes. Planning remains read-only and respects the Leader's own concurrency, assignment and time limits. Execution waits behind conflicting commitments. Waiting for other work does not consume the idle allowance while waiting, but the overall execution deadline remains. A qualification gap should produce useful preliminary work, a staffing recommendation, impact and evidence needed before accepting a specialist result. Only the Captain changes membership.

A Leader can request one older compatible read-only delegation's evidence in the same project and conversation. The return contains one assignments entry with agent, link (offered job ID) and task (justification). No other action may accompany that request. The server reserves a Leader follow-up, leaves the original job unchanged and checks its recipient, originating Leader, assignment, scope, task and attempt. A matching return while the Leader considers the link is valid. A missing, changed, paused, failed or retried source triggers a hold. A matching receipt creates one separate Leader review. The Leader and independent checks still assess purpose and freshness. Linkage never satisfies a requirement for a distinct new action by itself.

Use network.verify_evidence with an existing read-only assignment citing a completed managed delegation for the in-memory return, duplicate, scope-change and missing-source checks. No host inventory is dispatched.

### Librarian knowledge boundaries in 0.5.9

The Librarian uses local Qwen4 35B-A3B for routine work. It indexes evidence, describes provenance, flags conflicts and identifies missing sources. A separate queue handles automatic knowledge reports. DEE may use completed knowledge findings as context. A late, missing or failed Librarian report cannot veto an assignment, delay the sprint gate or replace a required engineering review. The Leader owns project disposition. DEE and the Code and Fidelity Reviewer retain their independent checks. Historical reports are preserved.

Workforce → Librarian → Settings → Model & guidance controls optional second opinions. Off is the default. Select an enabled cloud model and supported higher reasoning effort, set a rolling 24-hour limit and a cooldown in minutes, then explicitly consent. The default limits are three reservations and sixty minutes between them. They apply across projects. Failures count and changing the model does not reset usage. The profile shows recent reservations. Workspace and project limits still apply. No automatic provider substitution occurs.

Only a material source conflict or disputed authority identified by Qwen4 can trigger a second opinion on automatic knowledge reports or shared published Library reviews. Only the local conflict question of at most 700 characters is sent with the advisory instructions. It may contain project details. The service excludes private conversations, manual consultations and skill tests from automatic escalation. Explicitly selected skill tests retain their own consent flow. A failed second opinion leaves the local report intact and grants no authority to change work or publish guidance.

### Leader-led verification

A developer can return a saved revision with outstanding checks. The Leader decides whether to correct it, send it for independent review, ask the Captain for observations, or report a blocker. Review does not spend a coding retry. A saved revision stays ineligible for delivery until the Leader verifies the evidence and the usual review and delivery checks pass.

Reply directly to the Leader's question in the project conversation. The reply is recorded against that revision and returned with the independent findings. Waiting for a person pauses the assignment clock once other work has finished. A reply by itself never approves a change.

## Git access and integration

An agent can request a pull with a structured recovery action named pull and a revision chosen from git_access.private_revisions or head. Its runtime fetches through the project's Git transport and opens an isolated read-only checkout. Private commits stay on the AI Box and travel to a paired Windows runtime through Fabric. Project identity and current membership are rechecked. No credentials are passed to agents. Editing uses a separate authorized worktree.

The Leader coordinates integration and handles conflicts. An explicit merge requires a target branch and the exact list of current task tips. Every assignment included in the operation must have matching Leader sign-off. The Git transport verifies ancestry, refuses a changed target or a conflicting patch, and uses a non-forced atomic push of the integrated revision to the sprint and default branches. GitHub branch protections still apply. An ordinary complete action does not update the default branch. Repository errors and conflicts return to the Leader for resolution. Respect narrower project instructions, including branch-only delivery.

## Native CLI settings in 0.9.1

Machines → Runtime settings selects the machine and CLI. Machine defaults apply to new CLI runs. Individual settings on an agent can inherit, explicitly use the CLI default, or override one option. Reset removes only the selected scope and provider. Agent profiles retain their model and effort choices. Host inventory and local inference do not use CLI settings.

CLI default omits the corresponding launch option. The host CLI, installed configuration and operating system decide permissions. An unattended command can still be denied. Auto and Automatic review are provider-specific choices. Neither grants unconditional access. This page does not forward interactive prompts to a phone.

Codex settings cover the sandbox, approvals, workspace network, web search, subagents, shell, apps, hooks, profile and reasoning summaries. Claude Code settings cover permission mode, tool set, settings sources, MCP, skills, browser integration, unanswered prompts and API budget. Only use installed profiles and options supported by the selected model. Isolation for skill comparisons and host capability discovery remains separate.

The server stores per-machine and per-agent values in workspace operations. Both adapters validate a typed set of options. Model, effort, credentials, project repositories, session identifiers and transport arguments are separate. An options change can start a fresh CLI session. Project handoffs and agent files remain available. User settings do not change running commands.

### Project workspaces

Development uses a private working folder per agent and project. On the server it is under the agent's work/<project>/workspace/code directory. Windows uses DesktopCompanion/agents/<agent>/work/<project>/workspace/code. The runtime obtains a filtered source tree from the project repository or the saved assignment revision. It keeps prior trees in workspace/history when switching revisions. Local edits and generated files can persist. The checkout marker identifies the baseline, not a clean working tree. Private chat outside a project stays separate.

The Leader sees reported tools, desktop availability, permissions and checkout status. A verified unchanged baseline lets Windows return build or check results without a source edit. It does not certify a manual test. Claude Auto is selected per developer under Machines / Runtime. The native CLI still evaluates requests.

Cloud task counts are for usage reporting only. Maestro does not stop an assignment at a call count. Provider quotas, billing, approved models and escalation settings still apply.


### Conversations and sprints

General is the shared project room. A named conversation keeps a separate subject and its own history. Use Plan sprint here on a message or in the conversation menu to choose an objective and timing. Queued work stays queued until the Captain starts it. Work links back to the discussion and retains execution history. Assignment updates stay linked to the conversation.

Delete chat moves an inactive conversation to Recently deleted across devices. Restore it from the conversation menu in the same project or private context. General can be cleared but stays available. Finish active work and pending replies before deleting. This action does not erase execution records or backups.


### Leader availability

Project delegation credits and refill actions have been retired. Task counts remain usage records. Provider billing and account quotas, configured models, project read-only settings and concurrency settings still apply.

A receipt confirms the action actually saved. For a live reply, open a direct conversation with a running local Codex agent. Project discussion and independent reviews retain their own records.


### Sprint closeout

Successful delivery produces one card per affected project conversation. A failed integration returns to the Leader without a completion. Published cards use the verified GitHub receipt. Read status does not acknowledge completion. Closing preserves the card, report and execution records. General stays available. Agent exchanges can be expanded in place.

On iPhone, open the Home Screen app and choose More → iPhone notifications. Permission is per device. Only new sprint completions and outstanding Leader decisions after subscription are eligible. Notifications show the project name and a link to the private conversation. Apple receives encrypted Web Push traffic. The Workforce Server stores device subscriptions separately from the chat and keeps the signing key in the private hub folder. Removing notifications in the same menu unsubscribes the phone.


Use Select in a project's conversation list to close multiple named conversations. Select all includes eligible conversations in the current project. Running work and pending replies keep their conversations available. Closing a conversation does not cancel or complete its assignments. If a selected conversation changes before submission, the entire request is rejected. Closed conversations retain their messages and work records.
