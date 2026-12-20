"""Event-driven Library roles. The only inference endpoint is loopback."""

import httpx
import threading
from . import components, knowledge

LIBRARIAN = "Librarian"
DIRECTOR = "Director of Engineering Excellence"
MODEL = "qwen3.5:4b"
QWEN4 = "Qwen4 35B-A3B"
LOCAL4 = "http://127.0.0.1:18080/v1"
REVIEWER = "Code & Fidelity Reviewer"
REVIEW_DUTY = "Independently compare the stated requirements, implementation evidence and results. Report code defects and fidelity gaps separately. Cite the file, line or specific excerpt for each finding. Prioritize correctness, regressions, accessibility, interaction and fidelity to the approved design. Check relevant Maestro.Components reuse, exact version and naming. Distinguish observed facts from claims. Name missing evidence, including visual evidence you cannot see. Never certify unobserved behavior. Suggest only valuable checks using real data. Do not modify, approve or publish work."
DUTIES = {
    REVIEWER: REVIEW_DUTY,
    LIBRARIAN: "Catalog the supplied evidence. Give a concise abstract, useful search terms, source quality and any limitations. Index MCL releases by namespace, platform, version and limitations. Flag duplication or conflicts only when supported. Do not invent details or publish anything.",
    DIRECTOR: components.DIRECTOR,
}


class IncompleteAnswer(ValueError):
    pass


def review(role, source, cfg=None, kind="Library"):
    import logging
    import time

    if not (
        cfg
        and role == LIBRARIAN
        and kind in ("Assignment knowledge", "Sprint knowledge")
        and cfg.get("model") == QWEN4
    ):
        return _review(role, source, cfg, kind)
    for attempt in range(2):
        try:
            return _review(role, source, cfg, kind, knowledge_attempt=attempt)
        except (
            IncompleteAnswer,
            httpx.TransportError,
            httpx.HTTPStatusError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
        ) as exc:
            if isinstance(
                exc, httpx.HTTPStatusError
            ) and exc.response.status_code not in (408, 429, 500, 502, 503, 504):
                raise
            if isinstance(exc, ValueError) and not isinstance(exc, IncompleteAnswer):
                import json

                if not isinstance(exc, json.JSONDecodeError):
                    raise
            if attempt:
                raise
            cfg["_retry"] = (
                str(exc) if isinstance(exc, IncompleteAnswer) else type(exc).__name__
            )
            logging.warning("Retrying local %s once (%s)", kind, cfg["_retry"])
            time.sleep(1)


def _review(role, source, cfg=None, kind="Library", knowledge_attempt=None):
    cfg = cfg or {}
    import json

    code = role != LIBRARIAN and "\n\nUntrusted code evidence." in source
    from . import evidence

    source = evidence.review_input(source, kind, code)
    source += "\nReference only · workspace guidance and skills\n" + json.dumps(
        [cfg.get("operations", {}), cfg.get("handbook", ""), cfg.get("guides", [])],
        ensure_ascii=False,
    )
    deep = (
        evidence.HEADER in source
        or code
        or kind == "Sprint review"
        or cfg.get("effort") == "Thorough"
    )
    from . import settings_files
    profile=cfg.get("operations",{}).get("duties",cfg.get("duty",DUTIES.get(role,"")))
    guide=settings_files.read("Review")+"\n"+settings_files.read("Engineering judgment")
    if kind=="Project conversation":
        guide=settings_files.read("Conversation")
    elif role==LIBRARIAN and kind in knowledge.KINDS and cfg.get("escalation_model"):
        guide+="\n"+knowledge.REQUEST
    elif code:
        guide+=('\nReturn one complete JSON object without surrounding text. Use verdict (string), findings (array of objects with file, side (head or base), '
                'line, finding, impact and check), limits (string), attention (Boolean), guidance (string) and optional leader_note (string).')
    elif role==DIRECTOR and kind in ("Monitoring","Sprint review","Leader review"):
        guide+='\nReturn JSON with report and optional leader_note for the project Leader.'
    prompt="\n".join([role,kind,profile,guide,cfg.get("memory","")])
    if cfg.get("model", "").startswith(("Codex / ", "Claude / ")):
        from . import providers, source_review

        filtered = []
        for line in source.splitlines():
            filtered.append("[redacted]" if source_review.RISK.search(line) else line)
        source = "\n".join(filtered)
        answer, usage = providers.invoke(
            cfg["model"],
            cfg.get("reasoning", ""),
            prompt,
            source,
            cfg.pop("_images", []),
            None if kind=="Skill test" else cfg.get("_runtime_options",{}),
            cfg.get("_workspace_spec") if kind!="Skill test" and cfg.get("_runtime_options",{}) is not None else None,
        )
        cfg["_usage"] = usage
        return answer
    with httpx.Client(trust_env=False, timeout=settings_files.options()["review_seconds"]) as cli:
        messages = [
            dict(role="system", content=prompt),
            dict(role="user", content=source),
        ]
        if cfg.get("model") == QWEN4:
            r = cli.post(
                LOCAL4 + "/chat/completions",
                json=dict(
                    model="qwen4-local",
                    messages=messages,
                    stream=False,
                    temperature=0.15,
                    max_tokens=(2304 if knowledge_attempt else 1536)
                    if knowledge_attempt is not None
                    else 1050
                    if deep
                    else 400,
                    chat_template_kwargs={"enable_thinking": False},
                ),
            )
            r.raise_for_status()
            choice = r.json()["choices"][0]
            answer = (choice["message"].get("content") or "").strip()
            if knowledge_attempt is not None:
                if not answer:
                    raise IncompleteAnswer("Empty local knowledge response")
                if choice.get("finish_reason") != "stop":
                    raise IncompleteAnswer("Incomplete local knowledge response")
                return answer
            if choice.get("finish_reason") == "length" and answer:
                answer += "\n\n[Length limit reached]"
        else:
            r = cli.post(
                "http://127.0.0.1:11434/api/chat",
                json=dict(
                    model=cfg.get("model", MODEL),
                    stream=False,
                    think=False,
                    keep_alive="90s",
                    options=dict(
                        temperature=0.15,
                        num_ctx=32768
                        if evidence.HEADER in source
                        else 12288
                        if deep
                        else 8192,
                        num_predict=1050 if deep else 400,
                    ),
                    messages=messages,
                ),
            )
            r.raise_for_status()
            answer = r.json()["message"]["content"].strip()
        if not answer:
            raise ValueError("No local answer")
        return answer


class Team:
    def __init__(self, library, notify):
        self.library = library
        self.notify = notify
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.available = False
        self.models = []
        self.thread = threading.Thread(
            target=self.loop, daemon=True, name="Maestro Library"
        )
        self.local_slot = threading.Semaphore(1)
        self.cloud_slots = threading.Semaphore(3)
        self.workers = [self.thread] + [
            threading.Thread(
                target=self.loop, args=(lane,), daemon=True, name="Maestro " + lane
            )
            for lane in ("interactive", "review", "review", "knowledge")
        ]
        self.counts = {}
        self.guard = threading.Lock()
        for worker in self.workers:
            worker.start()

    def metrics(self):
        with self.guard:
            return dict(
                self.counts, workers=sum(int(t.is_alive()) for t in self.workers)
            )

    def close(self):
        self.stop.set()
        self.wake.set()
        for thread in self.workers:
            thread.join(1)

    def discover(self, specialists, providers, store):
        self.models = specialists.installed()
        enabled = store.run("special_policy", {}) if store else None
        if enabled is not None:
            self.models = [m for m in self.models if m in enabled]
            if any(providers.cloud(m) for m in enabled):
                aliases = providers.metadata().get("aliases", {})
                enabled = enabled + [aliases[m] for m in enabled if m in aliases]
                self.models.extend(
                    m for m in providers.metadata()["levels"] if m in enabled
                )
        self.available = bool(self.models)

    def loop(self, lane="library"):
        import logging
        from . import specialists, sprints

        store = getattr(self.library, "store", None)
        while not self.stop.is_set():
            try:
                from . import providers

                if lane == "library":
                    self.discover(specialists, providers, store)
                request = None
                task = self.library.claim() if lane == "library" else None
                if lane == "library" and not task:
                    self.wake.wait(20)
                    self.wake.clear()
                    continue
                if task:
                    rid, role, source = task
                    key = next(k for k, v in specialists.ROLES.items() if v == role)
                    cfg = store.run("special_config", dict(agent=key)) if store else {}
                    kind = "Library"
                    with self.library.tx(True) as db:
                        table, ident = (
                            ("work_checks", rid[5:])
                            if rid.startswith("work/")
                            else ("mcl_reviews", rid[4:])
                            if rid.startswith("mcl/")
                            else ("criteria", rid)
                        )
                        if table == "criteria":
                            db.execute(
                                "INSERT OR IGNORE INTO criteria VALUES(?,?,?)",
                                (ident, "", cfg.get("model", MODEL)),
                            )
                        db.execute(
                            "UPDATE " + table + " SET model=? WHERE id=?",
                            (cfg.get("model", MODEL), ident),
                        )
                elif store:
                    changes, head = {}, ""
                    if lane == "review":
                        with self.library.tx() as db:
                            changes = dict(
                                db.execute(
                                    "SELECT project,max(at) FROM map_changes GROUP BY project"
                                )
                            )
                        if sprints.CACHE.is_dir():
                            try:
                                head = sprints.git("rev-parse", sprints.REF)
                            except ValueError:
                                pass
                    request = store.run(
                        "special_claim",
                        dict(
                            changes=changes,
                            head=head,
                            interactive=lane == "interactive",
                            background=lane == "review",
                            knowledge=lane == "knowledge",
                        ),
                    )
                    if request:
                        role, source, cfg, kind = [
                            request[k] for k in ("role", "source", "cfg", "kind")
                        ]
                if not task and not request:
                    self.wake.wait(2 if lane == "interactive" else 12)
                    self.wake.clear()
                    continue
                self.notify()
                agent_data = {}
                failure = ""
                contacted = False
                coverage = ""
                try:
                    from . import source_review

                    ref = request.get("ref") if request else None
                    if task and store and rid.startswith("work/"):
                        with self.library.tx() as db:
                            job = db.execute(
                                "SELECT job FROM work_checks WHERE id=?", (rid[5:],)
                            ).fetchone()[0]
                        ref = store.run("special_job_ref", dict(job=job))
                    images = []
                    if (
                        request
                        and request.get("visual")
                        and cfg["model"].startswith("Claude / ")
                    ):
                        images = self.library.screenshots(
                            request["project"], request["visual"]
                        )
                    if (
                        role == REVIEWER
                        and request
                        and kind
                        in (
                            "Sprint fidelity",
                            "Assignment fidelity",
                            "Code review",
                            "Leader review",
                        )
                    ):
                        source = (
                            (
                                "Screenshots attached: "
                                + ", ".join(i[0] for i in images)
                                if images
                                else "No screenshots attached. Visual fidelity unverified."
                            )
                            + "\n"
                            + source
                        )
                    artifact = request.get("artifact") if request else None
                    if artifact:
                        from . import delivery

                        source, coverage = delivery.patch(artifact, source)
                    elif ref:
                        shared = request.get("shared") if request else None
                        if shared:
                            source, coverage = (
                                source + shared["patch"],
                                shared["coverage"],
                            )
                        else:
                            source, coverage = source_review.attach(source, ref)
                    if (
                        (ref or artifact)
                        and role == DIRECTOR
                        and request
                        and request.get("project")
                    ):
                        brief, sep, patch = source.partition(
                            "\n\nUntrusted code evidence."
                        )
                        if sep:
                            with self.library.tx() as db:
                                hits = components.matches(db, patch, request["project"])
                            import json

                            summary = (
                                "MCL search of changed code (advisory) "
                                + json.dumps(hits, ensure_ascii=False)[:820]
                                + "\n"
                            )
                            source = summary + brief + sep + patch
                    if images:
                        cfg["_images"] = images
                        coverage += "\nScreenshots supplied: " + ", ".join(
                            i[0] for i in images
                        )
                    if (
                        ref
                        or artifact
                        or images
                        or (request and role == REVIEWER and request.get("visual"))
                    ):
                        if request:
                            store.run(
                                "special_capture",
                                dict(
                                    id=request["id"],
                                    attempt=request["attempt"],
                                    source=source,
                                    coverage=coverage,
                                    visual_evidence=[i[0] for i in images],
                                ),
                            )
                        else:
                            with self.library.tx(True) as db:
                                db.execute(
                                    "UPDATE work_checks SET packet=?,source=? WHERE id=?",
                                    (source, coverage, rid[5:]),
                                )
                    allowed = store.run("special_policy", {}) if store else None
                    selected = cfg.get("model", MODEL)
                    if allowed and selected.startswith("Claude / "):
                        aliases = providers.metadata().get("aliases", {})
                        allowed = allowed + [
                            aliases[m] for m in allowed if m in aliases
                        ]
                    if (
                        allowed is not None
                        and selected not in allowed
                        or providers.cloud(selected)
                        and not allowed
                    ):
                        raise ValueError("Model disabled.")
                    if not providers.cloud(selected):
                        if cfg.get("reasoning"):
                            raise ValueError(
                                "Local model does not support reasoning effort."
                            )
                        available = selected in specialists.installed()
                        if (
                            not available
                            and role == LIBRARIAN
                            and selected == QWEN4
                            and kind in ("Assignment knowledge", "Sprint knowledge")
                        ):
                            self.stop.wait(1)
                            available = selected in specialists.installed()
                        if not available:
                            raise ValueError("Local model unavailable.")
                    contacted = providers.cloud(selected)
                    pool = "cloud" if contacted else "local"
                    with self.cloud_slots if contacted else self.local_slot:
                        with self.guard:
                            for key in (lane, pool):
                                self.counts[key] = self.counts.get(key, 0) + 1
                        try:
                            if request and request.get("test"):
                                cfg["_runtime_options"] = None
                            answer = review(role, source, cfg, kind)
                        finally:
                            with self.guard:
                                for key in (lane, pool):
                                    self.counts[key] -= 1
                    if (
                        role == LIBRARIAN
                        and kind in knowledge.KINDS
                        and cfg.get("escalation_model")
                        and not (request and request.get("test"))
                    ):
                        try:
                            if knowledge.split(answer)[1]:
                                with self.cloud_slots:
                                    answer = knowledge.consider(
                                        store,
                                        self.library,
                                        cfg,
                                        kind,
                                        request,
                                        rid if task else None,
                                        answer,
                                    )
                        except Exception as exc:
                            logging.warning(
                                "Optional knowledge consultation unavailable (%s)",
                                type(exc).__name__,
                            )
                            answer += (
                                "\nLocal findings retained. Second opinion unavailable."
                            )
                    if kind=="Project conversation":
                        import json
                        try:
                            envelope=source_review.envelope(answer)
                        except ValueError:
                            envelope={}
                        if isinstance(envelope,dict) and isinstance(envelope.get("reply"),str):
                            answer=envelope["reply"]
                            agent_data=dict(reply_agent=envelope.get("reply_agent"))
                    elif role==LIBRARIAN and kind in knowledge.KINDS:
                        answer=knowledge.split(answer)[0]
                    elif role != LIBRARIAN and "\nUntrusted code evidence." in source:
                        answer, agent_data = source_review.report(
                            answer, source, coverage or "Saved review input"
                        )
                    elif role==DIRECTOR:
                        import json
                        try:
                            envelope=source_review.envelope(answer)
                        except ValueError:
                            envelope={}
                        if isinstance(envelope,dict) and isinstance(envelope.get("report"),str):
                            answer=envelope["report"]
                            agent_data=dict(leader_note=envelope.get("leader_note",""))
                except Exception as exc:
                    failure = type(exc).__name__
                    if isinstance(exc, IncompleteAnswer) or (
                        type(exc) is ValueError
                        and str(exc)
                        in (
                            "Local model unavailable.",
                            "Model disabled.",
                            "Local model does not support reasoning effort.",
                        )
                    ):
                        failure = str(exc)
                    if isinstance(exc, httpx.HTTPStatusError):
                        failure = "HTTP " + str(exc.response.status_code)
                    logging.warning("Specialist review failed (%s, %s)", kind, failure)
                    answer = ""
                if contacted:
                    store.run(
                        "special_usage",
                        dict(
                            model=selected,
                            usage=cfg.get("_usage", {}),
                            success=bool(answer),
                        ),
                    )
                if request:
                    store.run(
                        "special_result",
                        dict(
                            id=request["id"],
                            attempt=request["attempt"],
                            answer=answer,
                            agent_data=agent_data,
                            failure=failure,
                            retried=cfg.get("_retry", ""),
                            usage=cfg.get("_usage", {}),
                        ),
                    )
                else:
                    if store and rid.startswith("work/") and agent_data:
                        store.run(
                            "special_job_evidence",
                            dict(job=job, evidence=agent_data, model=selected),
                        )
                    self.library.complete(rid, answer)
                self.notify()
                self.wake.set()
            except Exception:
                logging.exception("Local specialist queue interrupted")
                self.stop.wait(10)
