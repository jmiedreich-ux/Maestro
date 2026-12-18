## Network sprint reviews

A development sprint is complete once its application source is committed and pushed to feature/maestro-network and the remote commit and tree match the deployed source. Include the push and verification in the same development session. Report any outstanding differences or blocked delivery. Keep workspace data, secrets and host configuration private.

The private hub can publish selected application source to the public feature/maestro-network branch. A bare Git cache at ~/.local/share/maestro-network-live/network-sprints.git must start at the reviewed Network base. Configure a GitHub CLI login with push access for the service user. Keep deployment-specific launchers and data outside the file list in sprints.py.

Open the Maestro project → Issues → Network sprint. Inspect the changed files and submit a review. The Captain can inspect each patch and approve one commit. Refresh after an external branch change and reconcile independently before continuing. A failed or interrupted delivery requires checking GitHub before retrying. Compare the remote head, parent and tree before repairing the cache.

Restore proposes a new commit of a previous Network tree. It preserves history and changes GitHub source only. It never installs that version, replaces live files or changes the workspace database. The next sprint always reflects the deployed source. Issue changes have their own review.

The deployment launcher enables network.github_link.enabled only on the production hub. Other installations default to disabled. Source publication excludes launchers, host addresses, credentials, workspace state and generated files. Link an active project before assigning a GitHub issue. Describe the work in the review and keep the issue open until completion has been verified.

## Workspace navigation

The Captain sets the default in More → Primary Leader when multiple Leaders are enabled, or from a Leader profile in Workforce. Changing it affects general chat, new projects and proposal defaults. Current projects, drafts and explicit conversation links retain their recipients. The default conveys no additional authority. If unavailable because of a role change or revocation, another enabled Leader is selected when possible.

On mobile, tap the name to switch conversations and tap message text for actions. The project section selector opens project tools. More includes Library, Overview, theme and sign out. Pending approvals and proposed roadmap items share a badge.
