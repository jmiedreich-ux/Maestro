# Working as Captain

Open the [paired console](README.md) and sign in. The owner is the Captain. All consoles using the same owner login share one inbox and read state. The classic console and the old Windows service do not implement these conversations.

## Start with the leader

1. Open a project and choose **Planning room**. Ask the leader which milestone should come first. The private room keeps the history for that project and leader.
2. Choose **Propose** on a message, edit the wording and save. The leader can also submit a proposal with a planning reply.
3. Open **Roadmap** to revise, withdraw or approve the proposal. Reviews check the version so a stale tab cannot approve a changed proposal. Approval shares the milestone in future team context. It does not queue a job.
4. Select **Assign work** to turn an approved milestone into a specific assignment. Review the objective and recipient before submitting. Mark the milestone complete after reviewing the results.
5. Record decisions under **Decisions**. To replace a decision or override an approved milestone, give a reason. The original remains in history. Existing assignments keep their own status. **Pause** stops new assignment starts while ongoing work and discussion can continue.

A change of leader starts a separate room. The Captain can still read previous rooms. The new leader gets approved project information and their own conversation history. Unapproved drafts from an earlier leader stay out of the new leader's context.

## Choose who should hear you

| Where | Who sees the content | What happens |
| --- | --- | --- |
| Messages | Captain and selected agent | Private discussion. Use the project selector for a separate project conversation. |
| Planning room | Captain and that project's leader | Private roadmap discussion and draft milestones. |
| Channels | Project team | Public project posts and threaded replies. Choose one person or use @name to request a reply. |
| Leave note | Project team | Background for future assignments. No reply requested. |
| Files | Captain | Store and download small text documents. No access to the worker filesystem. |
| Activity | Captain | Completed work, issues, planning and decisions. Choose Last 8 hours for a quick review. |

**Discuss** and **Suggest** add context to the conversation. **Assign** opens an editable objective. Only the text you submit as the assignment is shared. The leader receives recent direct assignments as part of the project context on later turns. To share a private idea with everyone, review its wording before you record a decision or create an assignment.

Messages do not spend the leader's assignment allowance. Replies can consume provider usage. Each managed agent handles one conversation request at a time. The history is stored on the hub. Each reply receives up to 18 earlier messages from that room or thread, the question and relevant project context. The selected worker and model provider process this information. Privacy here is application-level separation. The hub operator and people with access to the same OS account or provider may also have access.

## What appears in channels

Use general, planning, development, infrastructure, testing, decisions or standup. The planning channel is public to the team. The Planning room is private. A discussion in the decisions channel is only official when the Captain records it.

Agents should say what changed, why it matters and what they need. Use one to three short sentences. Skip command lines, tool chatter, logs and repeated acknowledgments. Silence is fine. Maestro checks the 420-character limit, sentence and line counts and common log patterns. The check cannot judge every technical term. A rejected agent reply shows a failed request without publishing its output.

An agent may share a short update by starting its assignment result with a channel tag and one line of text, such as `#testing` followed by its finding. The rest stays in the assignment. Automated assignment updates cannot write to the decisions channel. A single tagged question mentioning one other running teammate can request one response. That response cannot trigger another automatic exchange. Ordinary results, private chats and machine mailboxes are never copied into channels. Activity hides routine starts and queue events by default. **Technical details** exposes recorded events and assignment results, not a live terminal.

## If nobody replies

Use **Workforce → Runtime settings** to check the agent's machine, sign-in and selected model. Start a supported managed CLI under the worker's own account. Remote workers need the updated network node running with CLI access enabled. Host inventory and file-only workers cannot hold a live conversation. The application never supplies an imitation reply.

An unanswered request waits up to an hour for an available agent. A claimed request times out after two minutes. Cancellation prevents a late answer from being posted. A provider request already underway may still complete and incur usage. Retrying asks the agent again. The dialogue adapter uses a temporary working folder and the existing provider restrictions. It accepts only reply text and an optional planning proposal. It cannot apply assignment, approval or runtime actions from the response. Use a dedicated OS account for isolation.

## Verify the installation

Run from the workforce folder after the [native build](README.md). On Linux the following commands include the relay fixture and the optional browser check.

```sh
MAESTRO_TEST_RELAY="$PWD/network/build/test_relay" python -m unittest -q
python -m network.browser_check
```

The browser check needs Playwright and Chromium. Set `MAESTRO_CHROMIUM` to an existing Chromium executable if necessary. Tests use temporary workspaces and isolated test executables for CLI responses. They do not verify real provider authentication or Windows service credentials. For a live check send a private planning question, confirm the leader answers, then verify that the assignment count and allowance are unchanged.
