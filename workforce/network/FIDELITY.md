# Workforce Server 0.5.3 knowledge fidelity and code review

## Scope and method

The review starts with the Captain's approved behavior and published role guidance, then traces the server code from work intake through closure. It covers managed assignments in the Network service. It does not certify every Maestro product surface. Historical records were examined without editing them or sending them to a model. The regression tool uses existing assignments and detached state. This document contains no private task content.

The knowledge baseline included the published Leader coordination and API guides, role coordination handbook, System administrator and Fabric verification, Developer implementation and verification, Librarian provenance, Director and reuse, Code and fidelity review, GitHub sprint delivery, real-evidence testing, context drift and handoff, and engineering judgment. Role-specific UI and component guidance applies to a source change where relevant. Generated findings and unpublished lessons are advisory. A pending assessment cannot change project authority.

**Principal finding.** The accepted result survived in the office database. The server omitted the actual delegated instructions when converting jobs to review text. The investigation, specialist, code attachment and model preparation paths then imposed different excerpt limits. The reviewers could correctly say that proof was missing from their packet even though the server had more evidence. A second problem was that project-wide monitoring deduplication could discard a task's dedicated oversight.

## Trace of expected behavior

| Expected path from guidance | Code reviewed | Finding or control | Verification boundary |
|---|---|---|---|
| Discussion, explicit action and scheduling | conversations.owner, topics, governance.command / plan / launch / start | Keep room-linked work scoped. Only explicit commands schedule work. New plans must go to the project Leader. Clear last sprint review identifiers on a new start. | Code trace. No new sprint started. |
| Private and shared context | conversations.Workspace, investigation.source, evidence.packet | Include explicitly referenced completed baselines only in the same project and conversation. Exclude unrelated chat, prior recommendations from the first assessment and unapproved Library guidance. | Recorded project isolation and job membership checked. No new direct messages. |
| Component ownership and recovery | governance.scoped_writer / eligible, coordination.order / resolve, machines.route | The map recommends contacts. An existing scoped assignment grants temporary responsibility. Check project membership, approved paths and host again at dispatch. Serialize overlapping edits. Keep the permanent owners and prior receipts. A reported investigation cannot by itself stop a new recovery. |
| Delegation, eligibility and limits | governance.eligible / claim / attach, model.dispatch, worker.perform | Full task, initiator, batch, parent when available, job and attempt, execution mode, UTC dispatch, server acceptance and full returned text. Leader follow-up receives the assignment history. Existing runtime and ownership constraints remain. | Recorded returns checked, including identical values from distinct jobs. No host command run. |
| Handoff and recovery | evidence.capture / attempts, conversations.Workspace, leadership.execute | Snapshot attempts separately. Preserve prior results before retry. Both API paths enforce the hold and reassignment limits. Ignore stale specialist returns. Review retry targets Leader work only in a reported case. | In-memory state transition on a real held case. No live lease expiry, restart during an active job or forced failure. |
| Review coverage | specialists.completed / add / evidence / run, governance.reconcile | Unique oversight per job attempt. Every delegated batch gets a fidelity check. Require current review IDs, reject closed work or missing receipts. Managed monitoring uses the job's artifact where present. | Checked deduplication and required routes with completed jobs in memory. |
| Capability investigation and independent checks | investigation, judgment, handbooks, agent_skills, Library | Preserve the independent first assessment, distinguish observed runtime from reference implementation, retain full investigation evidence and findings, and keep draft decisions pending. Unavailable required reviews block completion. | Rebuilt investigation and review inputs. Judgment and acceptance remain separate. No new assessment or publication of lessons. |
| Corrections and decision boundaries | governance.reconcile / watchdog / leader_review, operations, leadership | Verified in-scope edits retain their bounded path. Other findings enter Leader review. No review delegation to another agent. No inference that a recommendation grants permission. Hold when limits or evidence prevent closure. | Code trace and recorded clean and flagged report envelopes. Model judgment is untested in this release. |
| Review, re-review and sprint closure | specialists.sprint / findings, stewards.review, governance.complete / finish | The managed cohort has one evidence snapshot. Both specialist inputs and the Leader handoff preserve it. Complete independent responses reach the Leader. No implicit approval from missing records. | Compared actual saved tasks and results against rebuilt role inputs. Historical model replies were not regenerated. |
| Source review and integration | delivery.patch / payload / execute, source_review.attach, stewards.Team | Preserve assignment evidence when adding code. Patch excerpts remain bounded. Commit and branch checks stay separate from model opinion. Read-only assignments have no source delivery. | Static review. No integration, merge, publication of test work or runtime upgrade. |
| Findings, feedback and continuation | conversations.progress, operations.js, network review controls, governance.finish | Activity and review holds are distinct. Owner can review a held Leader closeout without rerunning a worker. Completion defaults to stop. | JavaScript syntax and Python transitions checked. No live UI acceptance test. |

## Evidence contract and remaining risks

A matching accepted response proves that the Workforce Server received a result for a specific authenticated job attempt. Dispatch and finish are server timestamps. They do not certify a newly sampled device value, client clock, exact volume, deployed binary, tool usability or a successful build. Current host information is labeled separately. Historical dispatch identity and prior attempts cannot be retroactively manufactured. No authentication material is included in the evidence fields.

The goal is completeness of safe assignment records, not unrestricted transmission of secrets or whole repositories. Sensitive lines are visibly redacted. Managed text is no longer silently cut at the old limits. Oversized evidence is rejected at the review boundary. Model-specific context windows may still reject input. A blocked large assignment needs smaller review scopes. Source evidence can be sampled or redacted and still requires independent checks where consequential.

The release does not change existing reports. The next authorized live test should verify actual role inputs, whether the Leader separates observations from inference, whether independent checks address the current correction and whether the sprint stops or escalates with a precise reason. Test outcomes must not be preselected.

## Repeatable check

Run from the workforce directory with local read access to an existing Network office and adjacent Library. Choose a managed assignment with a completed delegated return.

    python -m network.verify_evidence /path/to/office.db ASSIGNMENT_ID

The check reads historical records, rebuilds review text and exercises queue logic only on detached objects. It does not dispatch work, call a model, change project state or contact GitHub.

