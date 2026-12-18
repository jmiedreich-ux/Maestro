# Maestro Library

Open More → Library on a phone, or Library on the desktop. Add a file, select the audience and choose its collection. An agent contribution or upload stays pending until a Captain publishes it. A personal collection is visible to the Captain and its agent. The workspace audience includes every enabled, compatible client. Project access follows current team membership. Archiving stops future distribution and removes the entry from active retrieval. It cannot recall a copy already delivered.

## Learning from evidence

Use Ask Librarian for cataloging or Ask Director for engineering, UX, testing and design feedback. Both are event-driven services. Adding a named agent with either role is optional and follows normal pairing and runtime selection. Changing a role confers no additional permission.

These two review services run in the Maestro Workforce Server using local inference by default, with a separate model for each role. An operator enables this on an existing installation with a marker named local.enabled in the hub's library folder after provisioning that local model. No automatic cloud fallback. Library file reviews use the selected file name and an excerpt up to 6,500 characters plus the role guidance. Private messages, other files and agent memory are excluded. Keep sensitive material out of submissions. A local model can be wrong. Check the cited source before using Draft lesson. Edit the lesson, save the draft and approve it separately in Library. The draft retains its source audience and review ID.

Knowledge and Lesson text and skill descriptions can be retrieved by matching terms in the current question or assignment. The index uses the first 16,000 bytes of UTF-8 text, returning at most three excerpts of 850 characters each. File entries are transfer only. Personal references enter only that agent's private general chat. Project references stay within the selected project. Published excerpts can reach the assigned agent's configured model, including a remote model. Reference documents never authorize actions or install executable skills.

Component ownership is set per project. Assign a member, component and source paths under Library and update the assignment there when responsibilities change. These entries inform project conversations and assignments. They do not change repository or operating system permissions.

## Maestro Fabric transfers

Both clients verify SHA-256 on each 96 KiB chunk and the complete file. The browser uses Web Crypto on HTTPS or localhost. Files may be up to 64 MiB. Interrupted uploads resume when the same source is selected again. Repeated offers for the same content, name, collection and audience reuse verified data. Incomplete server uploads expire after 24 hours of inactivity. The Captain can cancel earlier. Runtime downloads resume from a partial copy and become visible by atomic rename. Browser downloads verify in memory and restart if interrupted.

Upgrade the Maestro Runtime Client on each paired host to enable synchronization. The original Windows service needs the one-time 0.3.0 upgrade. Its paired HTTPS listener must allow the worker-only fabric operation. A verified copy of this guide and a sync receipt confirm connectivity. Inventory agents stay inventory-only. Each supported agent has a library directory alongside work. index.json lists current files and their digests. received holds verified content by audience and digest. Only files deliberately placed in outbox/personal/AGENT_ID or outbox/project/PROJECT_ID enter the submission queue. Use complete regular files with portable names. The client ignores links and hidden files. A duplicate submission receipt prevents repeated uploads. Sync runs every minute while the runtime client is running. No external share or new public listener is required.

The hub stores the Library separately in library/catalog.db. Include the entire hub in a stopped-service backup. Published versions remain in the catalog after replacement. Changed concurrent drafts require a fresh review. Local cache cleanup is the host operator's responsibility.

## Experience and review

Open Library → Experience or open Workforce → an agent → Skills → Experience. Assignment history uses recorded attempts, runtime, duration and available model settings. New supported assignments also capture the skill description, source revision and retrieved Library versions. An unidentified model is excluded from model and pairing ratings. Scores are descriptive and depend on the mix of work. They cannot isolate causal model effects.

Open a completed assignment → Review & feedback. Optional Captain observations tie a skill to a real outcome, evidence, complexity and optionally a component. Repeated assessments of a skill replace the current assessment for that attempt. Corrections remain in the local audit history. Repeated attempts count once per assignment. Blocked work is recorded separately. Completion, ownership, reading files and model opinions confer no proficiency by themselves. See How ratings work in Experience for the initial thresholds.

Code & Fidelity Reviewer is available as a named role and as an on-demand Library reviewer. Submit a real text artifact with requirements, or select a project text artifact or paste evidence under Review & feedback. Assignment review sends up to 1,450 characters of objective, 1,250 of reported result and 3,600 of evidence to the selected model. Text cannot confirm visual fidelity, execute tests or establish that a claim is true. Check references and missing evidence. Findings do not assign work, change scores or authorize changes. A reviewed finding can become a pending project lesson. Agent suggestions can become personal drafts. Publish deliberately.

## Architecture

Open a project → Architecture. Read GitHub branch establishes a committed baseline for a linked owned repository. The server checks that branch every five minutes while the project is active. A failed refresh retains the previous baseline. Working observations come from supported non-inventory clients with assigned checkouts. Select the checkout to compare. The observations are reports from the worker, not proof of authorship. Use matching repository roots. Line endings and generated files may cause differences.

By default directories define components. Library ownership paths override this by longest matching repository-relative path prefix. Component knowledge records describe purpose, interfaces, decisions, secondary coverage and linked published project references. Change history stores counts and a sample of up to 40 paths. File lists show up to 60 paths. Confirm a specific revision only with evidence. A source or direct dependency change leaves historical evidence intact. Reviewed outcomes and code observations are separate.

Runtime Client 0.4.0 sends only supported paths, Git blob identities, detected reference pairs and completeness via Fabric. It does not execute repository code. Each scan covers up to 850 files, 1 MiB per file and approximately 32 MiB total. Hidden, generated and selected sensitive paths are excluded. Python imports and selected static relative references, including project references, provide partial dependency coverage. Dynamic dependencies and semantic C# call graphs are outside this scanner. Branch trees above 12,000 supported files or truncated results are rejected. No source text is uploaded by the scanner.

## Maestro Component Library

Open Library → Components on desktop, or More → Library → Components on a phone. Search by name, namespace, platform or responsibility. Package links require access to the private Maestro-Components GitHub repository. Compare the downloaded package SHA-256 to its release record before using it.

GitHub main holds catalog.json. Releases use a numbered version, immutable tag, package digest, source path, target framework, dependency list, usage notes and status. Use Maestro.Components as the root, with technology and responsibility below it. For .NET, match the package ID and assembly name. Keep application-specific policy local. Components must work without a Workforce Server or Runtime Client.

The Workforce Server reads the manifest and validates release metadata and GitHub asset digests before replacing its cached catalog. Use Sync GitHub for immediate refresh. The active linked MCL project's background check runs every five minutes. Keep old versions in the manifest and change their status explicitly. Source, usage instructions and package links point to the chosen release. Selecting Manage versions records the version a consuming project uses. It does not install dependencies or edit project files. Review compatibility and upgrade deliberately. The project version history records additions, changes and removals.

The MCL is a development project with its own architecture and experience records. Match the owned component name to the full type name. Use the component source directory for the ownership path. The Librarian catalogs references. Leaders and developers receive up to three matching components in scoped context, respecting the project's recorded versions. The Code & Fidelity Reviewer checks naming, version and behavior. Metadata never grants permission to install or publish.

Finding reuse is a core responsibility of the Director of Engineering Excellence. The server compares mapped source file identities across active projects and recognizes names matching the catalog. These signals need engineering judgment. The Captain can request a local Director assessment of the listed paths. Only local paths from the current project are included in a named Director's project briefing. Use Ask Director on an authorized Library text artifact to review actual implementation details. Evaluate whether reuse, extraction, consolidation, retirement or a project-specific solution is appropriate. Check namespace, theming, accessibility, compatibility, meaningful tests and ownership before adoption.

## Agent skills

Open Workforce → an agent → Skills → Add skill, or Library → Skills → a published guide → Assign to agent. The profile and Experience show the same assignments. Expand a skill to open the source record, see its version and provenance, or remove it. Declared specialties in the identity profile remain independent.

A Captain assigns an exact published text revision. A newer edition requires an explicit update. Superseded or archived guides remain visible as inactive and stop entering agent context. Removing a skill preserves its source and past assessments. The Library can still retrieve unassigned published guides as general references. Assignment changes neither the runtime nor its permissions. Inventory workers remain inventory only.

Agents receive a bounded list of active assignments for the current scope. Relevant assigned guides receive search priority. Personal guides are confined to that agent's general private chat. Project guides require current membership and that project's context. All skills persist through model changes.

To record evidence open a completed assignment → Review & feedback → Skill evidence → Add. Select an assigned workspace or relevant project skill or enter another specialty. Personal guides stay out of project feedback. Proficiency and confidence use only assessments explicitly linked to that revision. Completion, assignment and unrelated ratings are insufficient. With no qualifying evidence, the status is Unproven and confidence is unset.

## Workspace specialists

Open Workforce and select the Director of Engineering Excellence (DEE), Librarian and Code & Fidelity Reviewer. Chat → Consult sends a private question with the project goal. Read the response under Chat or Activity. Settings → Model & guidance selects an enabled provider, model, effort where supported, response depth and standing guidance for future requests. Changing models retains history and skill assignments. Add published workspace guides under Skills. Reviews include a handbook excerpt and up to four recent guide excerpts. Keep standing guidance appropriate for every project.

The local specialist queue uses the server's Library and project records. These identities have advisory permissions and no shell, GitHub credentials or independent host pairing. The Librarian and Reviewer can accept a Leader referral. It consumes two delegation units including the return to the Leader. The Director accepts consultations and monitors project evidence independently.

Completed assignments, project decisions, milestone updates and architecture map changes trigger monitoring for active projects. Routine responses appear under Project activity. A flagged concern goes to project discussion. The Leader receives recent oversight reports in the next assignment context.

A verified Maestro Network publication triggers a deeper review for linked active projects. For other sprint boundaries use Workforce → DEE → Sprint review. Supply the relevant goals and evidence. The review uses bounded recent project records, assessment excerpts, map changes and MCL matches. Check missing evidence before acting. A text review cannot certify unseen source, screenshots or test results.

### Proactive specialist reviews

The Librarian reviews verified new and revised workspace and project text, including pending revisions. Personal files stay outside automatic review. Each week it compares active project teams and assigned guides with a rotating sample of published knowledge. It recommends updates, leaving publication and skill changes to the Captain.

Finished assignment attempts, including those needing attention, trigger a knowledge review. Work in linked repositories, developer assignments and tasks with implementation indicators also trigger independent fidelity review. Include the full delivered commit SHA in the result to attach the patch. Without a delivery reference, the Reviewer can assess the objective and reported outcome but cannot verify code changes. A linked review uses excerpts, never a full checkout.

For visual evidence publish a project File named review-login.png or similar, then include its exact filename in the objective, reported outcome or review scope. Use review- followed by letters, numbers, hyphens or underscores and a lowercase .png, .jpg or .jpeg extension. The Claude Reviewer receives at most two matching published files up to 2 MB each. Only publish screenshots suitable for the configured cloud provider. Text replays omit image bytes.

For each sprint the Librarian and Reviewer work independently. The sprint brief or published change summary identifies the work under review. Project constraints remain visible. Older goals, unrelated assignments and milestones do not define the sprint deliverable. DEE waits for both, receives bounded summaries, searches the MCL using changed code and reuses the captured patch when available. Read each independent report inside the main sprint report. A failed check is called out. No findings grant permission to change code or delegate work. DEE communicates through project posts and the Leader's assignment context. It cannot initiate private chats.

## Reading a specialist report

Choose View report on a project update or in Workforce → an agent → Activity. The report reader formats headings, lists, inline code and tables as text. For paired evaluations, switch between the original and each comparison run with the model buttons. The same input can produce different findings. Verify any proposed change against the source.

Qwen4 35B-A3B uses the qwen4-local llama.cpp service over loopback on port 18080. Other local models use Ollama. A failed provider does not send the request elsewhere.

## Workforce navigation

Open Workforce from the sidebar or the phone dock. Each card opens a profile. Use tabs on desktop or the section picker on a phone. Overview summarizes responsibilities. Chat opens direct conversations or specialist consultations when supported. Skills lists assigned guides. Knowledge shows memory and the shared handbook. Activity holds assignments and reports. Settings contains model controls. Use a desktop for pairing, diagnostics, access changes and adding agents.

Workforce groups shared specialists under Workspace and named agents under Team. Connection and activity are independent. The desktop sidebar keeps Overview, Chat, Projects, Workforce and Approvals visible. Expand More for Library, Activity, Handbook and Machines. Open the project for Issues, Deferred and Assignments.

## Private skill tests

Open an agent’s Skills section, choose Test skills, supply an objective with evidence, and select up to four enabled models. Optionally select an assigned workspace guide. The selected model responds as the chosen role with text only. This tests reasoning with the supplied material. It cannot verify tool use or system administration. Host inventory has no model to test.

On DEE’s overview use Replay latest, or open a completed review in Activity and choose Replay objective. New project reviews preserve their input. Older reviews use reconstructed evidence, labeled before running. Each test holds its input fixed for additional replays. Expand a test under Skills to compare responses. Prefer this result saves your choice for that test. Changing the production model is a separate action in Settings. Tests do not create assignments, reviews in project chat or proficiency ratings.

## Project source reviews

Use Workforce → DEE → Sprint review or Workforce → Reviewer → Review code. Select a project. For a multi-commit sprint, enter the full base and head commit IDs under Commit range. By default the review covers the newest commit and its parent. Automated Network publication uses the prior observed head and the published head. The server reads the Network Git cache or a linked owned repository through GitHub. It never checks out or executes reviewed code.

The Captain report summarizes the verdict, up to three findings, checks and limitations. Evidence coverage identifies the range and sampling. The project Leader receives structured findings with project and review IDs, model, file, line, side, matched excerpts, impact, checks and limitations on subsequent assignments. Treat model output as unverified. A matched citation establishes line presence only.

Reviews use bounded text excerpts. Unavailable patches, non-code files, very large lines and potentially sensitive data can be omitted. Redaction is best effort. Avoid secrets in project data. Review inputs are retained for private replay. Older inputs retain their original evidence.

## Models and usage

Open More → Settings. Check the models available for specialists and skill tests, then save. Current specialist models must remain enabled. This list does not reconfigure existing worker runtime profiles. Local models are available by default. Cloud models require opt-in and a separate confirmation to send evidence. Specialist model changes apply to future automated work as well. A cloud provider may receive project source, handbook and skill excerpts, objectives and standing guidance. Use local models for private-only material.

More → Settings shows Cloud usage first, with the Codex and Claude quota windows and reset times each provider reports. Maestro cloud activity shows specialist and test requests by model below the account limits. Codex supplies its model catalog and reasoning efforts. Claude Code requires installation and sign-in on the server. Maestro reads the versioned Claude model picker and per-model effort levels from Claude Code. Refresh Settings to update the list. Fable can require usage credits. Enable only the versions you intend to use. Review depth is separate from provider reasoning effort. Refresh checks availability. The cloud activity counters cover specialist and test requests from this update onward. They exclude ordinary chat and assignment usage. Reported tokens do not establish a bill.

### Engineering Oversight and Sprint Review

DEE uses the Engineering Oversight model for event-driven checks and consultations. Manual and published sprint evaluations use Sprint Review, which can inherit the first model or select its own version and effort. The Code and Fidelity Reviewer has independent settings. Skill tests retain their explicit choices. Cloud models receive scoped evidence and guidance and may consume quota.

The specialist host discovers local models and queries installed CLIs. Managed Fabric workers report their own CLI versions, model IDs and supported effort levels. CLI default leaves both version and effort to the provider. Unsupported explicit choices block work until restored or changed. Inventory-only hosts have no model picker.
