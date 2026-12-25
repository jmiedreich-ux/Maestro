# Decisions and delivery in Workforce Server

## Findings and changes

| Area | Review finding | Current behavior |
| --- | --- | --- |
| Project chat | A message could imply a change without a work record. | Use the assignment controls to start or schedule work. Saved project discussion remains available. |
| Fabric | Prefixes and punctuation changed routing, visibility and alerts. | Messages carry recipient IDs and an explicit reply request. Fabric keeps the supplied text. The composer turns an explicit address into a participant ID. Only a Leader decision flag requests Captain attention. |
| Scheduling | A legacy assessment could prevent closing a conversation indefinitely. | A Leader can defer the existing assignment and retain the original work and receipts. Closing a conversation preserves execution history. A running task or pending reply remains visible. |
| Execution | A report starting with a status word could override an explicit success. Older controllers enforced plans, correction counts and acceptance tests. | Workers return execution status. The Leader directs continuations and signs off. The scheduler delivers worker results, review callbacks and authorized Git operations. It never grades answers. |
| Review | The server inferred urgency, commits, questions and verdicts from reports. | Commit evidence comes from validated artifacts. Reviewers supply structured findings and optional handoffs. Version 0.13.1 decodes a complete object, including a Markdown-fenced one, before presentation. If a review has no valid envelope, its original text stays available as Text only without triggering a handoff. The Librarian explicitly requests a second opinion within its configured limits. |
| Project settings | Words in project instructions changed source permissions. | Read-only project IDs are selected in System. Project instructions are delivered verbatim. The project repository and authorized host define the checkout. File notes are advisory. |
| Chat and GitHub | The server scanned messages for repository names and trigger words. | Use project controls for GitHub proposals. Check the repository and revision before approval. |

## Leader handoffs in 0.13.2

The Leader receives the addressed note and its report ID. Long internal notes expand inside the conversation. Supporting evidence remains available in review history when the context window fills. A text-only review supplies the original report alongside its metadata. Ordinary Librarian reports use Markdown. An optional second-opinion request uses a complete JSON envelope.

## Live chat context

Each participant has a separate provider session in each conversation. The CLI resumes its history. The project and role files supply current instructions.

## How to inspect and change the rules

On desktop, open **Settings** for workspace standards, the project for its team instructions, or the agent profile for personal guidance. Choose **Review guidance** to classify saved passages. **What [agent name] gets** shows the result. A stale revision fails without replacing the current file. Disk files are private and included in the workspace backup. Never commit live workspace documents.

- **System** controls Leader operations, advisory roles, project source restrictions, assignment concurrency and the specialist review timeout. Opening System removes the old chat limits and retains other preferences and custom notes. A fenced JSON block supplies the values. Prose outside it is guidance for the reader.
- **Source check** controls patch limits, verification and runtime output size.
- **Workspace execution** and project execution files edit the same overrides as Execution limits. The database is authoritative for these overrides. Save through the editor. Zero removes an additional execution limit. Machine capacity and per-checkout locking still apply.
- **Common**, **Review**, **Second opinion** and **Engineering judgment** supply guidance for their respective work. Agent Role files and project Leader Rules provide additional context.
- **Effective settings** shows the current read-only report on disk. Machine settings, model approvals, agent profiles and Librarian escalation are maintained in their respective controls. Authentication, project isolation, secret and path protections, release integrity, transport bounds and provider limits remain enforced.

## Transport contract

Live direct replies arrive through the agent’s Codex thread. The hub records completed items and publishes the last completed answer in the conversation. A chat reply has no special JSON format.

A project Leader may use `schedule_many` for a list of distinct objectives requested in one Captain message. Each item specifies `now`, `next_sprint` or `backlog`. The server validates the owner message, room, role and permitted operation for every item. An invalid item prevents the batch from creating work. Matching retries return earlier assignment receipts. A single `schedule` uses the same receipt check. Scheduling work in Maestro grants no additional source access and creates no external GitHub issues.

Agents use the team tools to delegate work, report evidence and request review. The Leader signs off and asks the owner for decisions. A delivery receipt supplies the Git link.

## Checking a deployment

Run python -m network.verify_evidence OFFICE_DB ASSIGNMENT from workforce. This reads existing records, checks assignment and message lineage, and verifies that worker result text survives the protocol intact. A read-only replay must never send historical instructions to live agents.
