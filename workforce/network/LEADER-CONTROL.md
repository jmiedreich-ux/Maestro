# Who controls a sprint

Workforce Server 2.27.0 · Runtime Client 0.12.0

The Captain sets the objective and authorizes the scope. The Leader owns the engineering decisions. The server records decisions, carries messages, protects access and reports execution results. A tool receipt confirms what the server recorded. Only the Leader can say whether the engineering result meets the objective.

## Control review

| Path | Decision owner | What the server does |
| --- | --- | --- |
| Intake and planning | Captain and Leader | Resolve the current room and membership. A private project request can read work, queue multiple items, edit planned work or start a sprint. A private chat without a project cannot acquire one by guessing. Shared execution continues in the project. |
| Kickoff | Leader | Send one scope handoff. Opening nine items creates zero implementation jobs. Historical assignment caps have no role in the handoff. |
| Delegation | Leader | Choose the worker and task. Each session uses a separate checkout. Teammates can edit the same file. The Leader directs integration and resolves Git conflicts. |
| Communication | Sender | Carry a question and its reply in the same thread. A requested answer goes back once. One announcement can name multiple recipients. Informational messages remain available as context without waking each person. |
| Reporting | Worker or reviewer | Bind evidence to the actual assignment and room. A partial report ends the attempt, leaving the assignment open. An ended turn without a report releases the worker slot and retains the record for follow-up. |
| Review and correction | Leader | Return findings to the Leader. The server cannot accept a result from a status label, text excerpt or a host disconnect. A review that ends without a report can be requested again. |
| Idle work | Leader | Send one handoff per changed work record when no attempt or reply is pending. Suppress repeated handoffs for unchanged work and wait for open decisions. No elapsed-time escalation or automatic choice of the next worker. |
| Pause, stop and resume | Captain | Preserve work. Hold dispatch, cancel stale waiting handoffs and distinguish active sprint turns from unrelated conversations. Stop requests cancellation on the host. A remote cancellation may remain unconfirmed. Resume checks the sprint ID and reuses its scope. |
| Sign-off and delivery | Leader | Record the assessment. Deferring one item cannot authorize delivery of the rest. The Leader explicitly selects completion or delivery. Validate signed work, source and revision evidence. Publish one sprint card. Keep incomplete GitHub issues open. |
| Decisions | Captain | A Leader decision request raises an alert. Returning a report, posting a card and recovering a slot need no Captain acknowledgment. |
| Recovery | Runtime and host | Match session, turn, agent and conversation against ended host records before repairing a running slot. Preserve incomplete work. Interrupted integration still requires checking the actual revision before retry. |

Trace entry through `network/control.py`, `network/parity.py`, `v2/team_tools.py`, `v2/routing.py` and `v2/commands.py`. Follow changes through `network/authority.py`, `network/governance.py`, `v2/assignments.py` and `v2/sprint_control.py`. Check delivery and recovery in `v2/runtime.py`, `v2/store.py`, `network/closeout.py` and `network/delivery.py`.

## Shared tool catalog

The server builds the application tools from its authenticated routes at startup. The Captain's private console and the session hosts receive identical names and input schemas for all 157 tools covering 99 method/path pairs. The 41 conversation commands including `desktop_status` remain available in agent sessions alongside them. They cover session-specific actions such as handing off work and reporting evidence. Sign-in and the underlying live streams are transport functions.

The Captain uses MCP at `/api/v1/mcp` with a signed-in console. Codex, Qwen and Claude receive the application schemas from the server through the bound session. `tools/list` exposes the definitions. `api_catalog` reports which operations the current conversation can use. Both the session API and MCP use the same dispatcher and check saved permissions again on each call. Specify path and query arguments by name and use `body` for JSON input.

The host binds the agent, project, room and turn. Application handlers receive the actual agent identity in process. A private chat cannot borrow another project's identity. Scoped collections are filtered to the current project. An agent post carries its own author. Explicitly delegated console actions need a current signed-in connection. The runtime never receives the Captain's credentials. See [Tool access](OPERATIONS.md#workforce-server-2270) for defaults and overrides.

Review `v2/tool_policy.py` for grants, `network/delegation.py` for resource scope and `network/parity.py` for operation mapping. Do not add an independent provider tool list.

## Verification before shipping

Run `python -m v2.tests.api_parity PATH_TO_HUB` from `workforce` with an idle, authorized local hub containing a completed project Leader session. The test uses a disposable copy. It checks registered routes and tool schemas, compares paired session reads, and replays kickoff, stop and resume when a current scope is available. A skipped replay is missing evidence.

For an integration review, replay recorded reports, explicit replies, independent jobs, sign-off, deferral and recovery on a private copy. Check the persisted work, the alert count and what reaches the recipient. Check project isolation, rejected stale writes and permissions. Verify Work controls at desktop and phone widths. Keep agent dispatch disabled during these checks. Route coverage proves a mapping exists. It does not exercise every external mutation or predict a model's judgment.

For each new command, identify the decision owner, follow both transports through the write and follow-up, and inspect recovery after interruption. Remove any server branch that makes an engineering choice. Preserve access checks, actual resource conflicts and explicit Captain decisions. Keep private records out of source control.
