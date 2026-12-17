# Maestro Library

Open More → Library on a phone, or Library on the desktop. Add a file, select the audience and choose its collection. An agent contribution or upload stays pending until a Captain publishes it. A personal collection is visible to the Captain and its agent. The workspace audience includes every enabled, compatible client. Project access follows current team membership. Archiving stops future distribution and removes the entry from active retrieval. It cannot recall a copy already delivered.

## Learning from evidence

Use Ask Librarian for cataloging or Ask Director for engineering, UX, testing and design feedback. Both are event-driven services. Adding a named agent with either role is optional and follows normal pairing and runtime selection. Changing a role confers no additional permission.

These two review services run in the Maestro Workforce Server using local Ollama on loopback with qwen3.5:4b. An operator enables this on an existing installation with a marker named local.enabled in the hub's library folder after provisioning that local model. No automatic cloud fallback. The service reads only the selected file name and a text excerpt up to 6,500 characters. Private messages, other files and agent memory are excluded. Keep sensitive material out of submissions. A local model can be wrong. Check the cited source before using Draft lesson. Edit the lesson, save the draft and approve it separately in Library. The draft retains its source audience and review ID.

Knowledge and Lesson text and skill descriptions can be retrieved by matching terms in the current question or assignment. The index uses the first 16,000 bytes of UTF-8 text, returning at most three excerpts of 850 characters each. File entries are transfer only. Personal references enter only that agent's private general chat. Project references stay within the selected project. Published excerpts can reach the assigned agent's configured model, including a remote model. Reference documents never authorize actions or install executable skills.

Component ownership is set per project. Assign a member, component and source paths under Library and update the assignment there when responsibilities change. These entries inform project conversations and assignments. They do not change repository or operating system permissions.

## Maestro Fabric transfers

Both clients verify SHA-256 on each 96 KiB chunk and the complete file. The browser uses Web Crypto on HTTPS or localhost. Files may be up to 64 MiB. Interrupted uploads resume when the same source is selected again. Repeated offers for the same content, name, collection and audience reuse verified data. Incomplete server uploads expire after 24 hours of inactivity. The Captain can cancel earlier. Runtime downloads resume from a partial copy and become visible by atomic rename. Browser downloads verify in memory and restart if interrupted.

Upgrade the Maestro Runtime Client on each paired host to enable synchronization. The original Windows service needs the one-time 0.3.0 upgrade. Its paired HTTPS listener must allow the worker-only fabric operation. A verified copy of this guide and a sync receipt confirm connectivity. Inventory agents stay inventory-only. Each supported agent has a library directory alongside work. index.json lists current files and their digests. received holds verified content by audience and digest. Only files deliberately placed in outbox/personal/AGENT_ID or outbox/project/PROJECT_ID enter the submission queue. Use complete regular files with portable names. The client ignores links and hidden files. A duplicate submission receipt prevents repeated uploads. Sync runs every minute while the runtime client is running. No external share or new public listener is required.

The hub stores the Library separately in library/catalog.db. Include the entire hub in a stopped-service backup. Published versions remain in the catalog after replacement. Changed concurrent drafts require a fresh review. Local cache cleanup is the host operator's responsibility.
