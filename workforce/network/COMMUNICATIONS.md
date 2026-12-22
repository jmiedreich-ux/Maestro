# Conversations in Maestro Network

Open an agent’s conversation or address a teammate in project chat. A separate session keeps each participant’s history in that conversation. The preview supports Codex, Claude Code and local Qwen Code. A paired Windows developer also needs the updated service and signed-in companion.

## Desktop project chat

Every project opens to its shared Project chat. Messages without a specific conversation stay there. Use the pencil for a new shared discussion. New discussions are pinned on this browser. Pin or unpin other conversations with the pin beside the name. Deferred and resolved discussions remain accessible. Team and Workspace entries open private project conversations. The project chat never receives those replies automatically. A private group is available in Project chat options.

Drag the divider or focus it and use the arrow keys. The toggle beside the title collapses or restores the list. List width, visibility and pins are stored with this browser's workspace preferences. The sidebar searches conversations and people. Search in the top bar filters loaded messages. The details button opens project links and participants. More actions on a message includes threads and decisions where available.

## Reading General

A folded row shows who spoke, a short summary, the message count and the time of the last message. Open the row to see the originals. **Earlier question** means a newer version replaced it. **Follow discussion** keeps a team exchange expanded. **Show team replies** expands all loaded exchanges on this device.

**AI** marks a summary written by local Qwen4. Check the original messages before acting on it. **Excerpt** quotes a message while the summary is pending or unavailable. The summary itself never marks messages read.

Select the counts below the title to see what’s outside the current view.

- **Folded** counts collapsed discussions. Each one can contain several messages.
- **Earlier** counts messages outside the loaded history. General opens with up to 60 recent messages. Load earlier messages to read further back. Messages do not expire with age.
- **Filtered out** counts loaded messages excluded by a search or a participant filter. Choose **Clear filters** to show them again.
- **Hidden** counts messages removed with **Hide read history**. Choose **Restore hidden messages** to bring them back across devices.

## Phone chat

Tap the conversation title or swipe right across the messages. One sheet contains reading actions, conversation settings, project navigation, search, the conversation list and the agent lists. Use the pencil for a new conversation.

Press and hold a message or tap its dots for message actions. Drafts and reading positions are saved separately for each conversation and thread on this device.

## Live updates

Desktop and mobile keep the current controls in place when data changes on the same screen. You can keep typing, leave sections expanded, and read older messages as replies arrive. Use New messages to jump to the latest reply. Changing projects or conversations opens the selected context with its own draft.

## Choose an audience

- Chat opens a private conversation with your primary Leader. Tap the name to change recipients or start a group. Use + and Conversation settings to switch between General and project conversations. Use + to invite participants to a separate group or add a Captain reference document to a selected project. Each scope keeps its own draft. Changing the default Leader keeps existing conversations and project leads intact.
- Open a project for **Project chat**, including sprint reports and existing discussion. Select **New conversation** for an independent objective. On a phone, tap the conversation title to switch discussions or open Project sections. Use the title menu to summarize or change filters.
- A group includes the Captain and the chosen agents. It can be general or project-specific. Choose two or more agents. If project membership changes and someone leaves the team, the group becomes read-only. Start a new group to change participants. No previous conversation is copied into a new group.
- Existing project channels are combined chronologically. Legacy planning history stays private with the original Leader in the corresponding project chat. Private chat content stays out of shared feeds. Only publish material you mean to share when submitting assignments, decisions or milestones.

## Project conversations

The first message supplies an editable title and objective. Choose participants to identify the people and agents involved. Project conversations are shared. Renaming a discussion protects the new title from automatic changes. Specialist reports and independent reviews still run through their own workers.

Open **Conversation settings** and **Conversation details** for the objective, participants, decisions and work. Close a named conversation when work, pending replies and open requests have finished. Deferring a conversation leaves its work alone.

Agents publish shared updates through project_message. Assignment histories hold technical details. Linked work, recipient IDs and explicit reply flags direct communication. Free text never controls project permissions, launches a task, resolves a decision or assigns a verdict. See [Decisions and delivery](AUTHORITY.md).

## Work and decisions

Type @ to identify a participant. Reply quotes the original message. Use the assignment controls to start work or schedule a sprint.

Only the project Leader can flag **Needs you**. A single request links to the question. Open **Review requests** to select several, close them without approving work, or reopen them. Reading, quoting, reminding and recording a decision leave a request open. Historical flags remain available without generating alerts. Sprint results stay in their conversations.

Use **Mark all as read** for this room or choose a broader scope under Project actions or Projects. Private chats and groups have a separate control. Undo restores only the changes from that action. Incoming messages after the cutoff remain unread.

The browser saves drafts, filters, threads and reading positions on this device. Explicit sign-out clears them. Saved state expires after seven days.

Model calls can incur usage. Inventory workers do not support live chat.

The Leader can ask for a decision in the conversation. Use a choice or Answer to resolve the question. Reply asks for clarification and leaves the decision open. If the question changes, refresh before answering. The first confirmed answer wins.

## Context boundaries

The CLI keeps the native session on its host. Maestro saves completed items and restores the partial reply when the browser reconnects. New session keeps the chat history and opens a fresh provider thread.

Codex can accept direction during a turn. Claude and Qwen queue messages when the CLI cannot steer. Use Send now to interrupt the current turn first. Qwen Code 0.30.8 supports one-time decisions and expires approvals after ten minutes. Its shell results appear when the tool finishes.

**Generate fresh summary** runs local Qwen4 privately for the selected room or the project's shared conversations. Choose unread messages, one day, a week, or the time since the last successful summary in this session. The result links to original messages and identifies any omitted older material. Regenerate takes a new snapshot. Summaries expire after fifteen minutes and never send an agent message.

Privacy is enforced by the hub. Paired consoles sharing a Captain login have the same access. The configured host and provider process the conversation. Keep credentials out of messages. Use Workforce to check runtime availability.

## Finishing conversations and finding work history

Choose **Close conversation** after the work and replies finish. Find it under **Closed** and select **Reopen conversation** to continue.

In General choose **Hide read history**. This applies across devices. Unread messages, pending replies, open requests and their threads remain. Select **Restore hidden messages** to bring back the original discussion.

Under **Assignments**, expand a task and choose **Execution history** for attempts, evidence, findings and delivery. **Sprint history** groups associated assignments and reviews. **Independent reviews** holds reports outside assignments. Routine events stay out of project conversations and their unread counts. Existing original records, decisions and private chats are retained.

## Message actions and Deferred

Open ••• for Reply, Remind me, Copy text and Create. Reply offers a thread. Create opens a draft assignment, GitHub issue, conversation or a decision record. Review the destination before sharing private text. Choose when an assignment starts. Next sprint waits for scheduling.

Remind me saves a private reminder. Existing scheduled Leader follow-ups remain available in Deferred.

Open the project and choose Deferred. For a general conversation, choose the project to file the private reminder under. The original chat and recipient stay unchanged. Original returns to the message. Follow-up opens the reply when available. Change or clear unsent reminders there. Clearing a delivered reminder leaves the chat intact.

Timed reminders use device local time and appear under Deferred. Later today adds up to two hours, capped at day end. Tomorrow and next Monday use 9 AM. Custom accepts a future time. Next sprint items surface for manual review on the project roadmap and Network sprint page. Someday stays parked. Use Bring forward or Ask now to activate either, or Change to schedule a date.

## Issues

Issues reads open and closed GitHub issues directly. Choose Issues in a linked project. To link a repository, edit the project repository reference. GitHub stores issue state. Manual changes still use the review flow. Scheduling creates a linked assignment. The [Leader’s verified outcome](OPERATIONS.md#github-updates-from-the-leader) updates GitHub automatically.

## Leader routing and GitHub drafts

Create assignment asks for a project and objective. The project Leader coordinates it. The server rejects stale recipients. A Leader weighs component familiarity, demonstrated skills, model capabilities and availability. The Leader can execute work, coordinate a team, or call one independent text specialist. An unavailable recipient can put work in attention. A capability gap calls for a staffing or training recommendation. A Leader cannot assign DEE.

Choose Create → GitHub issue on a message or from an execution record. Review the repository and its visibility, title and description before proceeding. Only the selected text pre-fills the draft. Review creates a pending proposal. Approve sends the reviewed fields to GitHub. Open the result in Issues.

Desktop message actions open next to the selected message. Use the arrow keys to move, Enter to choose and Escape to close. On phones, the same actions open in a touch sheet.

### Project report feedback

Close the menu without changing anything, or choose **No action needed** to acknowledge a linked specialist report. Find the report under Assignments in the associated history. **Undo dismissal** restores its previous attention state. **Correct record** adds a project-visible Captain correction. Edit or clear it later. Original evidence and earlier corrections are retained. Future project context uses the correction and omits dismissed findings. Neither action approves work, creates an assignment or changes a GitHub issue.

The sprint history retains the full review and related evidence. Acknowledging a finding keeps the original available there.

## Agent replies

Assignment messages retain their recipient and link to the work. A request for the Leader can reach an active assignment in the matching conversation. An unavailable reply is marked as failed.

Individual and bulk close preserve work history. A conversation can be reopened.

### Engineering Oversight

DEE sends material findings to the Leader through the original project discussion or review session. Team exchanges are folded by default and remain available in the conversation. Follow a discussion to include new replies in your unread count. Use Show all team messages to see all exchanges. Only a Leader decision triggers an alert.
