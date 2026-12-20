# Decisions and delivery in Workforce Server 0.13

## Findings and changes

| Area | Review finding | Current behavior |
| --- | --- | --- |
| Project chat | Matching an English phrase could create a sprint. Other wording could produce a promise with no work record. | Every message goes through normal delivery. The Leader receives the current conversation, linked work and available operations. The server records a request only after checking the signed-in sender, agent lease, project, Leader and current work revision. |
| Fabric | Prefixes and punctuation changed routing, visibility and alerts. | Messages carry recipient IDs and an explicit reply request. Fabric keeps the supplied text. The composer turns an explicit address into a participant ID. Only a Leader decision flag requests Captain attention. |
| Scheduling | A legacy assessment could prevent closing a conversation indefinitely. | A Leader can defer the existing assignment and retain the original work and receipts. Closing a conversation preserves execution history. A running task or pending reply remains visible. |
| Execution | A report starting with a status word could override an explicit success. Older controllers enforced plans, correction counts and acceptance tests. | Workers return execution status. The Leader directs continuations and signs off. The scheduler delivers worker results, review callbacks and authorized Git operations. It never grades answers. |
| Review | The server inferred urgency, commits, questions and verdicts from reports. | Commit evidence comes from validated artifacts. Reviewers supply structured findings and optional handoffs. Version 0.13.1 decodes a complete object, including a Markdown-fenced one, before presentation. If a review has no valid envelope, its original text stays available as Text only without triggering a handoff. The Librarian explicitly requests a second opinion within its configured limits. |
| Project settings | Words in project instructions changed source permissions. | Read-only project IDs are selected in System. Project instructions are delivered verbatim. A write still needs a source grant and an authorized host. |
| Chat and GitHub | The server scanned for repository names, issues, and trigger words. | A private Leader can request an explicit GitHub read. Write proposals retain the owner's approval flow and revision checks. |

## Leader handoffs in 0.13.2

The Leader receives the addressed note and its report ID. Long internal notes expand inside the conversation. Supporting evidence remains available in review history when the context window fills. A text-only review supplies the original report alongside its metadata. Ordinary Librarian reports use Markdown. An optional second-opinion request uses a complete JSON envelope.

## Chat context in 0.13.3

System settings include an optional chat size limit in bytes. Zero leaves capacity to the transport and provider. If a configured limit is reached, the supporting report stays in history before other context is shortened. The Leader keeps the report ID and the addressed note. An oversized note carries an explicit partial flag. Marked project decisions remain intact. An envelope that cannot fit the configured limit fails visibly and can be retried.

The server includes the resolved byte limit in each chat turn. From 0.13.4 the peer reuses it after adding checkout metadata or retrieving GitHub data. The dispatch record describes the successfully fitted server packet. Later additions local to the peer are outside that record.

## How to inspect and change the rules

Open **Settings → Server operations → Rules & Markdown**. Choose a document, preview it, edit the Markdown and save. The editor shows the actual path. A stale revision fails without replacing the current file. Disk files are private and included in the workspace backup. Never commit live workspace documents.

- **System** controls Leader operations, advisory roles, project source restrictions, concurrency and response timeouts. A fenced JSON block supplies the values. Prose outside it is guidance for the reader.
- **Source check** controls patch limits, verification and runtime output size.
- **Workspace execution** and project execution files edit the same overrides as Execution limits. The database is authoritative for these overrides. Save through the editor. Zero removes an additional execution limit. Machine capacity and per-checkout locking still apply.
- **Common**, **Conversation**, **Workspace**, **Worker**, **Messages**, **Review**, **Leader**, **Second opinion** and **Engineering judgment** supply instructions to agents. Agent Role files and project Leader Rules override the corresponding saved documents. Changes affect subsequent calls.
- **Effective settings** shows the current read-only report on disk. Machine settings, model approvals, agent profiles and Librarian escalation are maintained in their respective controls. Authentication, project isolation, secret and path protections, release integrity, transport bounds and provider limits remain enforced.

## Transport contract

A chat response includes reply and can include reply_agent, needs_decision and action. The available project operations are schedule, defer, begin, resume, relay, start_sprint and close. Existing work uses an assignment ID from the current conversation. An action cannot grant write paths, change a project Leader or enable Git publishing. A work receipt identifies the actor, original message, room and operation. An invalid or stale action returns an error without claiming success. A response containing only text is a message.

Workers report result and ok. Optional project_message publishes the exact message. Addressed messages include to, text and reply_requested. The Leader can include recovery.action for explicit review, continued work or sign-off. Optional recovery.disposition records the Leader's assessment. Provider output that violates the JSON contract is a transport error. Only a confirmed delivery receipt creates a Git link on a completion card.

## Checking a deployment

Run python -m network.verify_evidence OFFICE_DB ASSIGNMENT from workforce. This reads existing records, checks assignment and message lineage, and verifies that worker result text survives the protocol intact. A read-only replay must never send historical instructions to live agents.
