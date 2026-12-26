"""Workspace maintenance with no assignment or sprint authority."""
import asyncio
import logging
import threading
import time


class Services:
    def __init__(self, hub):
        self.hub = hub
        self.task = asyncio.current_task()
        self.lock = threading.Lock()
        self.last_backup = 0
        self.last_audit = 0
        self.failures = set()
        self.issues = None
        self.library_enabled = (hub.library.root / "local.enabled").is_file()

    def status(self):
        hub = self.hub
        sessions = hub.sessions
        listener = sessions.tools.listener
        running = not self.task.done()
        health = {
            "Agent messages": not sessions.journal.done() and not sessions.link_failed,
            "Team tools": bool(listener and listener.is_serving()),
            "Reminders": not sessions.reminder_task.done() and not sessions.reminder_failed,
            "Phone alerts": hub.iphone.worker.is_alive(),
            "Architecture and components": hub.monitor.is_alive(),
            "Backups": running and "backup" not in self.failures,
            "Context checks": running and "audit" not in self.failures,
        }
        if self.issues:
            health["GitHub issue updates"] = not self.issue_task.done() and not self.issues.failed
        if self.library_enabled:
            team = hub.library.team
            health["Library reviews"] = bool(team and team.thread.is_alive() and "library" not in team.errors)
            health["Skill tests and consultations"] = bool(
                team and team.workers[1].is_alive() and "requests" not in team.errors)
        return dict(health=health, last_backup=self.last_backup, last_audit=self.last_audit,
                    library_enabled=self.library_enabled)

    def backup(self):
        from network.operations import backup
        if not self.lock.acquire(blocking=False):
            raise ValueError("A backup is already in progress.")
        try:
            result = backup(self.hub)
            self.last_backup = time.time()
            self.failures.discard("backup")
            return result
        except Exception:
            self.failures.add("backup")
            raise
        finally:
            self.lock.release()
            self.hub.changed()

    def audit(self):
        self.hub.store.run("ops_audit", {})
        self.last_audit = time.time()
        self.failures.discard("audit")
        self.hub.changed()

    async def run(self):
        from network import github_link, issue_sync
        if not github_link.enabled:
            return await self.maintain()
        self.issues = self.hub.store.issue_worker = issue_sync.Worker(self.hub.store)
        self.issue_task = asyncio.create_task(self.issues.run())
        try:
            await self.maintain()
        finally:
            self.hub.store.issue_worker = None
            self.issue_task.cancel()
            await asyncio.gather(self.issue_task, return_exceptions=True)

    async def maintain(self):
        from network import maintenance
        hub = self.hub
        hub.library.services = self
        hub.library.start(hub.store.notify, advisory=True)
        hub.monitor.start()
        previous = None
        while True:
            for key, action in (("backup", self.backup), ("audit", self.audit)):
                if time.time() - getattr(self, "last_" + key) < 86400 and key not in self.failures:
                    continue
                try:
                    await asyncio.to_thread(action)
                except Exception:
                    self.failures.add(key)
                    logging.exception("Workspace %s failed", key)
            try:
                hub.sessions.manager.files.expire()
            except Exception:
                logging.exception("Session output cleanup failed")
            due = min(self.last_backup, self.last_audit) + 86400
            delay = 3600 if self.failures else max(1, due - time.time())
            deadline = time.monotonic() + delay
            while True:
                try:
                    await asyncio.to_thread(maintenance.process_local, hub.store)
                except Exception:
                    logging.exception("Local maintenance failed")
                health = self.status()["health"]
                if health != previous:
                    failed = [name for name, ok in health.items() if not ok]
                    if failed:
                        logging.warning("Workforce services need attention: %s", ", ".join(failed))
                    else:
                        logging.info("Workforce services running: %s", ", ".join(health))
                    previous = health
                    hub.changed()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(30, remaining))
