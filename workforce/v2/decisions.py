"""Validate owner replies against the active provider request."""
def validate(request, result):
    if not isinstance(result, dict):
        raise ValueError("Choose an answer.")
    params = request["params"]
    method = request["method"]
    if method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
        choices = params.get("availableDecisions")
        if choices is None:
            choices = ["accept", "acceptForSession", "decline", "cancel"]
            if method == "item/commandExecution/requestApproval":
                if params.get("proposedExecpolicyAmendment"):
                    choices.append({"acceptWithExecpolicyAmendment":{
                        "execpolicy_amendment":params["proposedExecpolicyAmendment"]}})
                for proposal in params.get("proposedNetworkPolicyAmendments") or []:
                    choices.append({"applyNetworkPolicyAmendment":{"network_policy_amendment":proposal}})
        valid = set(result) == {"decision"} and result["decision"] in choices
    elif method == "item/permissions/requestApproval":
        grant = result.get("permissions")
        valid = (isinstance(grant, dict) and grant in ({}, params.get("permissions"))
                 and result.get("scope", "turn") in ("turn", "session")
                 and set(result) <= {"permissions", "scope"})
    elif method == "mcpServer/elicitation/request":
        valid = (result.get("action") in ("accept", "cancel", "decline")
                 and set(result) <= {"action", "content", "_meta"})
    elif method == "item/tool/requestUserInput":
        answers = result.get("answers")
        valid = (isinstance(answers, dict)
                 and set(answers) == {q["id"] for q in params["questions"]}
                 and all(isinstance(v, dict) and isinstance(v.get("answers"), list)
                         and all(isinstance(a, str) for a in v["answers"]) for v in answers.values()))
    elif method in ("claude/canUseTool","qwen/canUseTool"):
        valid = result.get("behavior") in ("allow","deny")
    else:
        valid = False
    if not valid:
        raise ValueError("Choose one of the options offered by the agent.")
