# Maestro V2 sprint delivery

Finish each development sprint by pushing the reviewed source to GitHub and updating the live installations in the same session. Use the [current handoff](../../ai/handoffs/current.md) for the release line. Do not wait for a separate request to publish or deploy a completed sprint.

1. Check the actual GitHub branch and the installed source. Preserve unrelated changes. Bump each changed component’s version and run the checks that cover the affected behavior.
2. Commit the reviewed source on `feature/maestro-workforce-v2` and push the branch and matching `vX.Y.Z` release tag. Check the remote commit. Keep private workspace records, credentials and local launchers out of Git.
3. Preserve a rollback point and the current configuration. Stage the Workforce Server from that commit. Keep the existing private network address and service identity. Switch when the affected machines are idle. Update the Windows service, worker and desktop companion together when their release changes.
4. Verify the deployed source, service version, private HTTPS response and agent connections. Keep the release cache aligned with the verified GitHub commit. If a check fails, restore the working installation as needed and report the outstanding work.
5. Record the result in the sprint history. Leave unrelated backlog items and the decision to start another sprint with the Captain.

## Source review in Maestro

The private hub can publish selected application source to the same V2 branch. Its bare Git cache is at `~/.local/share/maestro-network-live/network-sprints.git`. The hub checks the current GitHub branch against the cache and compares only the paths listed in `sprints.py`. If a release was pushed from another checkout, fetch the remote branch and verify ancestry before advancing the cache.

Open the Maestro project → Work → History → Source releases. Inspect the changed files and submit a review. The Captain can inspect each patch and approve one commit. Refresh after an external branch change and reconcile independently before continuing. A failed or interrupted delivery requires checking GitHub before retrying. Compare the remote head, parent and tree before repairing the cache.

Restore proposes a new commit of a previous Network tree. It preserves history and changes GitHub source only. It never installs that version, replaces live files or changes the workspace database. The next sprint always reflects the deployed source. Issue changes have their own review.

The deployment launcher enables network.github_link.enabled only on the production hub. Other installations default to disabled. Source publication excludes launchers, host addresses, credentials, workspace state and generated files. Link an active project before assigning a GitHub issue. Describe the work in the review and keep the issue open until completion has been verified.

## Workspace navigation

The Captain sets the default in More → Primary Leader when multiple Leaders are enabled, or from a Leader profile in Workforce. Changing it affects general chat, new projects and proposal defaults. Current projects, drafts and explicit conversation links retain their recipients. The default conveys no additional authority. If unavailable because of a role change or revocation, another enabled Leader is selected when possible.

On mobile, tap the name to switch conversations and tap message text for actions. The project section selector opens project tools. More includes Library, Overview, theme and sign out. Pending approvals and proposed roadmap items share a badge.
