# Maestro V2 sprint delivery

## Workforce Server 2.33.1

The project Leader owns integration and release. The [team handbook](../v2/Team.md) asks the Leader to check assumptions, research consequential unknowns and share a brief plan before implementation, including work the Leader performs directly. The current project appointment selects the Leader guidance. These instructions add no approval step or scheduling rule.

## Workforce Server 2.33.0

Stopping or pausing a sprint affects its own assignments, reviews, team messages and follow-ups. The project stays open. A new independent request can be completed and released while a sprint is stopped. Explicit additions to the held sprint still require a resume. Only the Captain who stopped a sprint can resume it.

The server follows assignment and sprint references through handoffs, replies, reminders and reconnections. New messages in General can be independent of the sprint. Existing permissions and private audiences still apply. The project brief uses the same roster as the conversation. Windows Runtime 0.17.0 is unchanged.

## Workforce Server 2.31.0

Use the paired 0.16.0 package for Windows. Keep one live CLI per agent and project. The host stores a project slot and switches provider checkpoints at conversation boundaries. Saved threads, worktrees and delivery addresses stay intact. A private request may share an explicit task through a restricted handoff. The original conversation and tool output are never appended to shared prompts. Keep sensitive files outside shared OS access. The provider and OS account remain trust boundaries.

The team uses Git directly. Verify source, remotes and revision independently. Old proposal records remain available for history only. See [Team guidance](../v2/Team.md) for planning, delegation, review and releases. The Leader chooses a reviewer and sets reminders. The server delivers events and honors pauses and stops.

## Workforce Server 2.30.0

Update the paired Windows host to 0.15.0. Verify the machine default, override and inheritance in Runtime settings. On a private copy, check the timed and always-running sessions together, including an expired timer during work. After restart compare provider thread IDs and delivery counts. Reconnecting a session must never create a turn.

## Workforce Server 2.29.0

Deploy the server first, then the paired Windows update. Follow [Windows background sessions](../windows/README.md) once per machine. Check session and message counts, branch revisions, local edits, provider availability and separate desktop status. Preserve the machine pairing and do not start a sprint during migration.

## Workforce Server 2.28.0

Update Windows Runtime and Desktop Companion together to 0.13.0. Use isolated copies of recorded assignments and Git history to check two developers working on the same file, a clean integration, a genuine conflict returned to the Leader, and refresh with unfinished changes. Confirm the project branch stays unchanged during replay. Check Work, chat and Project settings for obsolete file approvals.

## Workforce Server 2.27.0

Update both Windows components to 0.12.0. Check [Tool access](OPERATIONS.md#workforce-server-2270) at all three levels. Compare the registered application schemas against session discovery. Exercise a scoped read and write, a previously disabled operation, revocation on a running session, and rejection of an unrelated project. Keep external writes and model dispatch off during replay.

## Workforce Server 2.26.0

The Captain starts a sprint in Work or through the project Leader. One handoff gives the Leader the full scope. The Leader signs off individual results and explicitly finishes the sprint. Work that includes source changes uses `deliver`. A sprint without source delivery uses `complete_sprint`. See the [control review and repeatable checks](LEADER-CONTROL.md).

Update the Windows service and Desktop Companion together to 0.11.0 for the matching team tools. Keep stopped sprints stopped during upgrades.

## Workforce Server 2.25.5

[Project chat and sprint summaries](OPERATIONS.md#workforce-server-2255) keep assignment copies out of the main conversation and move shared session controls into the menu. Reconnecting no longer presents completed turns as live replies. The Windows Runtime and Desktop Companion are unchanged.

Isolated desktop and phone browser checks covered the latest-message shortcut, session controls, saved history and the sprint report. Replaying a completed sprint checked that a second delivery adds no duplicate card.

## Workforce Server 2.25.4

[Team replies and sign-off](OPERATIONS.md#workforce-server-2254) keep progress in chronological order across agents and group the steps of each reply. A signed completion in General closes automatically. The Windows Runtime and Desktop Companion are unchanged.

Isolated browser checks replayed overlapping agent updates at desktop and phone widths, including earlier history. The handoff replay checked delivery to the Leader, duplicate prevention, automatic closure and a genuine decision alert.

## Workforce Server 2.25.3

[Windows Runtime and Desktop Companion 0.10.1](OPERATIONS.md#workforce-server-2253) prevent console windows from appearing during background Git checks and Claude session starts and resumes.

## Workforce Server 2.25.2

[General mentions](OPERATIONS.md#workforce-server-2252) now include `@everyone`. Each project and workspace agent in the conversation gets one reply request. Expand the count under the message to see each agent’s status.

## Workforce Server 2.25.1

[Chat and Work](OPERATIONS.md#workforce-server-2251) now keep interruptions in order, put Stop beside the composer for a single active reply and show one tooltip per Work control. Project Leaders can schedule immediate work from their project direct chat. The team receives the assignment in General.

## Workforce Server 2.25.0

[AI Providers](OPERATIONS.md#workforce-server-2250) groups affected agents by account and machine. Reconnect Claude or Codex from the phone, check local Qwen services and optionally select a backup model for new chats. Windows Runtime and Desktop Companion 0.10.0 handle sign-in on the paired computer.

## Workforce Server 2.24.4

Project Leader direct chats can list project work and queue backlog items. The session project must match the room. Channel-only dispatch and sprint operations remain unchanged.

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

Finish each development sprint by pushing the reviewed source to GitHub and updating the live installations in the same session. Use the [current handoff](../../ai/handoffs/current.md) for the release line. Do not wait for a separate request to publish or deploy a completed sprint.

1. Check the actual GitHub branch and the installed source. Preserve unrelated changes. Bump each changed component’s version and run the checks that cover the affected behavior.
2. Commit the reviewed source on `feature/maestro-workforce-v2` and push the branch and matching `vX.Y.Z` release tag. Check the remote commit. Keep private workspace records, credentials and local launchers out of Git.
3. Preserve a rollback point and the current configuration. Stage the Workforce Server from that commit. Keep the existing private network address and service identity. Switch when the affected machines are idle. Update the Windows service, worker and desktop companion together when their release changes.
4. Verify the deployed source, service version, private HTTPS response and agent connections. Keep the release cache aligned with the verified GitHub commit. If a check fails, restore the working installation as needed and report the outstanding work.
5. Record the result in the sprint history. Leave unrelated backlog items and the decision to start another sprint with the Captain.

## Source review in Maestro

Use Git directly for branch pushes, integration, release and recovery. Work shows revision history. The server reads from its bare cache and preserves previous delivery records. Never publish workspace records or local credentials. Link projects to their GitHub repositories for [verified issue closure](OPERATIONS.md#github-updates-from-the-leader).

## Workspace navigation

The Captain sets the default in More → Primary Leader when multiple Leaders are enabled, or from a Leader profile in Workforce. Changing it affects general chat, new projects and proposal defaults. Current projects, drafts and explicit conversation links retain their recipients. The default conveys no additional authority. If unavailable because of a role change or revocation, another enabled Leader is selected when possible.

Tap the conversation title on mobile to switch conversations or go to Work, Issues, Files or More. Tap a message to act on it. The bottom More menu includes Library, Home, theme and sign out. The Approvals count includes proposed milestones.

## Workforce Server 2.18.1

Private project chat uses one column for the header, history, messages and composer. Agent replies show the sender’s avatar, render lists and signal pending work. Project navigation clarifies the scope of each action. The account menu contains Sign out. The Windows package is unchanged.

Browser checks covered the Arthur conversation at 1900 and 1280 pixels, including recorded messages, both list types, working and idle states, sidebar controls and keyboard access to the account menu.

## Workforce Server 2.18.0

Open conversation shows the agent name above the reply and keeps the owner's message on the right. Replies to earlier messages carry a short link. Choose **Start thread** to follow up alongside the chat on desktop or in a dedicated view on a phone. Main and thread drafts are independent.

Live replies and saved messages share the same place in the conversation. The model picker saves an approved choice per agent and conversation. Windows packages are unchanged.

Browser checks replayed a recorded turn through refresh and final delivery in both panes. The reader stayed at the same offset when scrolled up. Checks also covered drafts, mobile navigation, typography and the next turn’s model and effort on a disposable workspace copy.

## Workforce Server 2.17.1

Show one usage warning per affected agent in a conversation. Clear it and the related failure count after recovery. Keep previous requests and session evidence intact. Replaying earlier events must leave a recovered conversation clear. Windows packages are unchanged.

## Workforce Server 2.17.0

Chat opens conversations outside projects. Private project messages, groups, shared conversations and their unread counts stay with their projects. Updating the same Leader question counts it once. More contains Approvals and System Health on desktop and phone.

The desktop conversation list stays in place across project tabs. Quiet list is the default. Choose Pinned inbox under the sidebar options. The preference follows this account across projects and sessions in this browser. Workspace, Project and Agent Settings share a section picker. The agent preview keeps the project context selector.

Checks covered all 19 settings sections, draft restoration, both views, navigation and mobile layouts. The guidance review runs separately. The Windows package is unchanged.

## Workforce Server 2.16.2

Desktop agent replies start 20 pixels from the conversation divider, aligned with the message box. A curved tab holds the agent’s initial, name, local time and date. The same header is used during live replies and when reading saved messages. The phone layout and the Captain’s bubbles keep their existing headers.

Browser checks covered both themes, short and long replies, quotes, the message menu and AI topic links. Seven widths from 320 to 1888 pixels were checked against recorded conversations.

## Workforce Server 2.16.1

Desktop agent replies expand with their text and the available chat space. On wide screens, long replies line up with the right edge of the Captain’s messages. Short replies stay compact. Phone and Captain bubble widths are unchanged.

Browser checks used recorded conversations and seven screen widths from 320 to 1905 pixels. The checks covered quoted replies, narrow panes, the message menu and horizontal overflow.

## Workforce Server 2.16.0

[General](COMMUNICATIONS.md#reading-general) links related exchanges by subject using local Qwen4. Resolved discussions fold into summaries and move to searchable History after 48 hours without activity. New replies bring them back. Followed discussions and open requests stay visible even outside the recent page. The original messages, delivery routes, assignments and decision records are preserved.

A replay of actual project conversations checked the cutoff, protected messages, follow and unfollow, reopening and manual resolution. Run `python -m network.verify_conversation_view PATH_TO_OFFICE_DB --general` for the read-only cutoff and paging checks. Desktop and phone browser checks covered live topic updates, jumping back to a message and finding a discussion in History. The Windows Runtime and Desktop Companion remain at 0.9.0.

## Workforce Server 2.15.0

[General](COMMUNICATIONS.md#reading-general) pairs participants with short local AI summaries and explains which messages are outside the current view. You can load earlier messages, restore hidden history and clear filters from the counts under the title. Agent bubbles use a readable width with left-aligned quotes. Hovering leaves the row unchanged.

Browser checks used a disposable copy of real discussions in light and dark themes. They covered keyboard access, opening the original, search, filtering, loading older messages, restoring hidden history and widths from 320 to 1885 pixels. Checks also covered disabled local AI, private chats and cross-project access. The Windows Runtime and Desktop Companion remain at 0.9.0.

## Workforce Server 2.14.0

The project Leader can [update linked issues](OPERATIONS.md#github-updates-from-the-leader) without another approval. Runtime and Desktop Companion 0.9.0 add separate tool fields for a repository-safe note, private verification and a direct delivery commit. The live V2 service handles retries independently of agent work.

Checks in a disposable workspace covered partial, blocked, limited and unverified work, a verified resolution with a published commit, an already-closed issue, restart recovery and the linked issue state in Work. GitHub reads used real project issues. The checks stopped before sending comments or changing issue state.

## Workforce Server 2.13.0

Open **Project → Issues** to schedule one or several issues without leaving the list. The project Leader receives one assignment per issue. **Current sprint** hands the work over immediately. Backlog and Next sprint are reversible planning changes. See [Schedule GitHub issues](OPERATIONS.md#schedule-github-issues).

Verified in an isolated workspace with real GitHub reads and agent execution disabled. The checks covered issue details, desktop keyboard navigation, narrow phone layouts, filtered selection, reusing assignments, preserving custom settings, undo, a stale retry and handing selected work to the active sprint without launching the rest of the queue. The Windows Runtime and Desktop Companion stay at 0.8.0.

## Workforce Server 2.12.0

The UX sprint followed a developer returning to a project, investigating work and changing the instructions a team uses. The starting point was 2.11.0.

| Task | What got in the way | Change and check |
| --- | --- | --- |
| Decide what needs attention | Old execution attempts inflated the review count. The same assignment appeared to be blocked, running and in review. | Home separates decisions, approvals and work. Compare the project count with Work and follow the current assignment to its last attempt. |
| Keep a conversation going | Project links varied by section. Phone actions displaced the conversation list. | Use one set of project destinations and a compact phone picker. Go from a shared topic to Work and back. Check that a private chat cannot become the shared destination. |
| Move from an issue to work | Similar actions opened forms with different timing choices. | Check the linked issue, scope, conversation and explicit start choice before saving. Opening the form starts nothing. |
| Understand an agent | Jobs from past attempts could signal a present problem. A slow skill dialog could appear on another page. | Compare online state, current work and history. Leave the profile during loading and check the next page stays usable. |
| Set instructions | Ownership and the way back were easy to lose. | Follow project instructions to the selected agent’s effective context and back, with an unsaved draft. Verify that system settings stay on desktop. |
| Review knowledge | Generated filenames hid the subject. Files and skills shared filters. | Search the problem, read the source and return. Check that the file query stays with Files. |
| Check a machine | Service names lacked purpose. Two invitation controls appeared together. | Trace a service to workspace alerts or a machine to its runtime. Keep a single invitation action. |
| Recover and keep working | Narrow forms, distant actions and unclear feedback slowed recovery. | Check login after reconnect, the primary action in a short viewport, keyboard focus and edits during refresh. |

The review used an isolated workspace copy and Chromium at desktop and phone sizes. Physical iPhone behavior and native assistive technology require separate device verification. The matching Windows Runtime and Companion remain at 0.8.0.

## Workforce Server 2.18.2

Direct, group and project chats share a centered reading column, a full-width header and a gap above the composer. Thinking rows show available timing and saved summaries. Project conversation titles use the opening message to suggest a short subject. Existing names and messages are preserved. The Windows package is unchanged.

Browser checks at 1900 and 1280 pixels use recorded chat history and replay an existing turn in isolation. They cover header controls, pinned and unpinned titles, history, waiting and completed states, expanded rows, the rail and the composer.

## Workforce Server 2.18.3

The desktop project sidebar uses one list grouped by Project, Agents and Closed. All and Unread stay above the scrolling rows. Each row shows the latest message, active work or a pending approval. Search includes closed conversations. Existing mobile pins and chat history are preserved.

Browser checks at 1900 and 1280 pixels covered sorting, filters, search, long lists, empty states and replayed work and approval events in isolation.

## Workforce Server 2.19.0

Home brings work interruptions, failed replies, agent warnings, approvals and pending files together. Projects open on Overview. Chat shares its conversation controls across project and workspace views. Work distinguishes status from source, and Issues shows GitHub assignees. Display titles leave source text and identifiers available in the original records.

Settings open on Standards and use visible section lists across workspace, project and profile. Inherited Leadership choices show the effective value. The workspace Chat section controls tool visibility. Machines consolidates host diagnostics. Library groups same-subject files by audience and collection and supports batch review. Activity filters time and type independently.

Fidelity checks used isolated browser sessions with a workspace snapshot, recorded agent events and read-only GitHub issue listings. The Windows Runtime Client and companion remain on 0.9.0.

## Workforce Server 2.20.0

Work combines assignments, chat follow-ups and issues in four stages. Open issues without a current assignment appear in Backlog. The Done count uses active sprint membership. Older work, closed issues and work without a recorded sprint remain separate. Owner changes keep the project Leader in charge of coordination.

Browser review covered every stage in dark and light modes, the Issues filter, narrow layouts, row actions, search and history. Checks used an isolated copy of real workspace data and read-only issue records. No public issue was created or closed during verification. Runtime Client and companion versions are unchanged.
