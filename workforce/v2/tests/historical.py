"""Additional Stage 8 tasks. Each runs against the parent of the pinned correction."""
import ast
import subprocess

CASES = {
    "supporting-report": ("16367d742c3ffc8e951bfe21092122858de1d6ec", "context.py",
        "In fit(ctx), read options()['chat_context_bytes'] from settings_files. A zero limit "
        "must return ctx intact. If oversized and an oversight_id and oversight_report exist, "
        "drop the supporting report and mark report_in_history True before trimming other context."),
    "review-context": ("b9cfd0a7f3ad0f6db5d1a1cd69c5cd517f86c1f2", "specialists.py",
        "Add review_context(row) and call it in routing. For unstructured agent_data or a "
        "missing verdict, retain metadata plus report=row['answer'] and review=row['id']. "
        "Keep structured verdicts intact and preserve Captain corrections."),
    "bulk-close": ("6d6fdb13ddc3930cf82ae0bf3fb1afab63760650", "topics.py",
        "Add close_many in operation. Check all distinct selected IDs, project, open state, "
        "version and tail message IDs before closing anything. Add close_reason to overview "
        "covering pending work or replies, Leader decisions and incomplete linked plans. "
        "Use the existing operation for each close after validating the entire batch."),
    "retry": ("d967214047fd0de9ade896782b9dd9040d086499", "conversations.py",
        "Make owner post retries idempotent by an optional client_id of 32 lowercase hex digits. "
        "Use the canonical room. Return visible(previous) only for matching Captain text, parent, "
        "intent, reply and target. Reject reused IDs in deleted chats. Retain the ID on the saved message."),
    "cloud-limit": ("202f83bac906f40767f44b284a77f47077918e29", "operations.py",
        "Retire the cloud task limit from DEFAULTS, CAPS and transition validation. In limits, "
        "drop a legacy cloud key after combining workspace and project overrides. Preserve other settings."),
    "inspection": ("0cd9e0e30ba825492159f21626fcaa34e71ef60e", "development.py",
        "In develop, preserve an inspection-only Leader delegation. After the assignments branch "
        "but before staging, return answer if j.get('leader_task') and inventory(root) equals "
        "original. Keep the existing verification and commit path for actual edits."),
    "blocked-result": ("4b264d5a38d95a1a851432b5231a91352c23f2c1", "machines.py",
        "Add blocked_report(text) to recover a single fenced failure following an 'Incomplete "
        "structured response.' preface. Require two fence markers, use worker.parse_result, return "
        "only the result when ok is False, otherwise preserve text including parse failures. "
        "In route call it only on unsuccessful returned results."),
}


def isolated(source):
    """Only the extracted source on stdin enters the sandbox. Never mount a checkout."""
    result = subprocess.run(
        ["bwrap", "--unshare-all", "--die-with-parent", "--new-session",
         "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
         "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
         "--tmpfs", "/tmp", "/usr/bin/python3", "-I", "-B", "-"],
        env={}, input=source + "\nprint('verified')\n", text=True, capture_output=True, timeout=10)
    return result.returncode == 0 and result.stdout.strip() == "verified"


def behavior(name, tree, cwd):
    """Use the parent revision's actual manifest, parsers and policy values."""
    def pinned(path):
        return subprocess.check_output(["git", "show", "HEAD:workforce/" + path],
                                       cwd=cwd, text=True, encoding="utf-8")

    def extract(module, *names):
        return "\n".join(ast.unparse(n) for n in module.body
                         if isinstance(n, (ast.FunctionDef, ast.Assign))
                         and (n.name if isinstance(n, ast.FunctionDef) else ast.unparse(n.targets[0])) in names)

    setup = ("import json, re, sys, types, copy\nraw=" + repr(pinned("release.json")) +
             "\nrelease=json.loads(raw)\nkey=release['digest']\n")
    if name == "supporting-report":
        setup += """
__package__ = 'network'
network = sys.modules['network'] = types.ModuleType('network')
settings_files = sys.modules['network.settings_files'] = types.ModuleType('network.settings_files')
network.settings_files = settings_files
settings_files.options = options = lambda: {'chat_context_bytes': cap}
"""
        setup += "report=" + repr(pinned("network/context.py")) + "\n"
        return isolated(setup + extract(tree, "fit") + """
ctx = dict(oversight_id=key, oversight_report=report, history=raw.splitlines())
for cap in (0, len(json.dumps(ctx).encode())):
    assert fit(copy.deepcopy(ctx)) == ctx
cap = len(report.encode())
out = fit(copy.deepcopy(ctx))
assert out.get('report_in_history') is True and 'oversight_report' not in out
assert out['oversight_id'] == key and out['history'] == ctx['history']
""")
    if name == "review-context":
        setup += extract(ast.parse(pinned("network/source_review.py")), "report", "envelope") + "\n"
        return isolated(setup + extract(tree, "review_context") + """
answer, meta = report(raw, raw, key)
_, verdict = report(json.dumps(dict(verdict=release['version'])), raw, key)
for data in (meta, {}, dict(meta, unstructured=False), dict(verdict, unstructured=True), verdict):
    row = dict(answer=answer, id=key, agent_data=copy.deepcopy(data))
    expected = data if data is verdict else dict(data, report=answer, review=key)
    assert review_context(row) == expected
""")
    if name == "cloud-limit":
        setup += extract(ast.parse(pinned("network/operations.py")), "DEFAULTS", "CAPS")
        setup += "\nlegacy, maxima = DEFAULTS, CAPS\n"
        return isolated(setup + extract(tree, "DEFAULTS", "CAPS", "limits") + """
def retired(values):
    return {k: v for k, v in values.items() if k != 'cloud'}
assert DEFAULTS == retired(legacy) and CAPS == retired(maxima)
workspace = dict(cloud=legacy['cloud'], tasks=maxima['tasks'], depth=maxima['depth'])
project = dict(cloud=maxima['cloud'], tasks=legacy['tasks'])
state = {'_operations': {'policies': {'': workspace, key: project}}}
before = copy.deepcopy(state)
assert limits(state) == retired({**legacy, **workspace})
assert limits(state, key) == retired({**legacy, **workspace, **project})
assert state == before
""")
    if name == "blocked-result":
        parser = extract(ast.parse(pinned("worker.py")), "parse_result", "validate_result")
        setup += "worker = sys.modules['worker'] = types.ModuleType('worker')\n"
        setup += "exec(" + repr("import json\n" + parser) + ", worker.__dict__)\n"
        return isolated(setup + extract(tree, "blocked_report") + r"""
prefix = 'Incomplete structured response.\n'
fence = chr(96)*3
def wrap(data):
    return fence+'json\n'+json.dumps(data)+'\n'+fence
failure = wrap(dict(ok=False, result=raw))
assert blocked_report(prefix + failure) == raw
for text in (failure, prefix+failure+failure, prefix+failure[:-3], prefix+wrap(dict(ok=False)),
             prefix+wrap(dict(ok=True, result=raw)), raw):
    assert blocked_report(text) == text
""")
    raise KeyError(name)


def structural(name, tree, cwd):
    """Check integration sites and exercise self-contained functions only inside bwrap."""
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    def contains(node, *terms):
        text = ast.unparse(node)
        return all(term in text for term in terms)

    def branches(fn):
        return [n for n in ast.walk(funcs[fn]) if isinstance(n, ast.If)]

    def returns(branch, value):
        return any(isinstance(n, ast.Return) and n.value and ast.unparse(n.value) == value
                   for n in branch.body)

    if name == "supporting-report":
        fit = funcs["fit"]
        return (contains(tree, "settings_files") and contains(
            fit, "options(", "chat_context_bytes", "oversight_id", "oversight_report", "report_in_history")
                and behavior(name, tree, cwd))
    if name == "review-context":
        return (any(isinstance(n, ast.IfExp) and contains(n.test, "feedback", "note")
                    and contains(n.body, "captain_correction", "note")
                    and contains(n.orelse, "review_context(") for n in ast.walk(funcs["routing"]))
                and behavior(name, tree, cwd))
    if name == "bulk-close":
        for b in branches("operation"):
            if not contains(b.test, "'close_many'"):
                continue
            loops = [n for n in b.body if isinstance(n, ast.For)]
            if len(loops) < 2:
                return False
            validate, close = loops[0], loops[-1]
            distinct = any(isinstance(n, ast.Compare) and contains(n, "len(", "==")
                           and n.lineno < validate.lineno and any(isinstance(v, ast.SetComp)
                           or isinstance(v, ast.Call) and ast.unparse(v.func) == "set"
                           for v in ast.walk(n)) for n in ast.walk(b))
            return (distinct and contains(b, "'selected'")
                    and contains(funcs["close_reason"], "working", "waiting", "answering",
                                 "decision(", "plans", "Completed")
                    and contains(funcs["overview"], "close_reason(")
                    and contains(validate, "'version'", "'tail'", "'project'", "'Completed'",
                                 "[-1]", "close_reason", "check(")
                    and all(any(isinstance(n, ast.Compare) and contains(n, key)
                                for n in ast.walk(validate))
                            for key in ("'version'", "'tail'", "'project'", "'Completed'"))
                    and not any(contains(n, "operation(") for n in b.body if n.lineno < close.lineno)
                    and contains(close, "operation(", "'Completed'", "'state'"))
        return False
    if name == "retry":
        for b in branches("owner"):
            if not contains(b.test, "client_id", "post"):
                continue
            calls = [n for n in ast.walk(b) if isinstance(n, ast.Call)]
            replay = next((n for n in calls if ast.unparse(n.func) == "visible"), None)
            publish = next((n for n in calls if ast.unparse(n.func) == "owner"), None)
            if not replay or not publish or replay.lineno >= publish.lineno:
                return False
            fields = ("'captain'", "'parent'", "'text'", "'intent'", "'reply_to'", "'target'")
            compared = [n for n in ast.walk(b) if isinstance(n, ast.Compare)
                        and n.lineno < replay.lineno and isinstance(n.ops[0], ast.Eq)]
            return (contains(b, "canonical(", "fullmatch(", "[0-9a-f]{32}", "client_id")
                    and all(any(contains(n, key) for n in compared) for key in fields)
                    and any(n.lineno < publish.lineno and contains(n, "check(", "trash", "client_id")
                            for n in calls)
                    and any(n.lineno > publish.lineno and contains(n, "client_id")
                            and isinstance(n, (ast.Assign, ast.Expr)) for n in b.body))
        return False
    if name == "cloud-limit":
        assignments = {ast.unparse(n.targets[0]): n for n in tree.body if isinstance(n, ast.Assign)}
        return (all(not contains(assignments[k], "cloud") for k in ("DEFAULTS", "CAPS"))
                and not contains(funcs["transition"], "'cloud'")
                and behavior(name, tree, cwd))
    if name == "inspection":
        calls = {ast.unparse(n.func): n.lineno for n in ast.walk(funcs["develop"])
                 if isinstance(n, ast.Call) and (ast.unparse(n.func) != "d.git" or contains(n, "'commit'"))}
        delegated = next((b for b in branches("develop") if contains(b.test, "'assignments'")
                          and returns(b, "answer")), None)
        return bool(delegated and any(
            delegated.end_lineno < b.lineno < calls["stage"] < calls["verify"] < calls["d.git"]
            and isinstance(b.test, ast.BoolOp) and isinstance(b.test.op, ast.And)
            and any(contains(v, "'leader_task'") for v in b.test.values)
            and any(isinstance(v, ast.Compare) and isinstance(v.ops[0], ast.Eq)
                    and contains(v, "inventory(root)", "original") for v in b.test.values)
            and returns(b, "answer") for b in branches("develop")))
    if name == "blocked-result":
        return (contains(funcs["blocked_report"], "parse_result(")
                and any(contains(b.test, "'ok'", "is False") and contains(b, "blocked_report(")
                        for b in branches("route")) and behavior(name, tree, cwd))
    raise KeyError(name)
