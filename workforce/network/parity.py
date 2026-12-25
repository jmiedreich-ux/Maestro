"""Private Captain MCP transport. Bind tools to the existing authenticated API at startup.

No agent token is accepted here. Session tools use v2.routing with the runtime's
bound agent, room and project. The console retains its own peer and session.
"""
import json
import re
from fastapi import Request, Depends
from fastapi.responses import Response
from model import check

ROOT = "/api/v1"
ACTIONS = {
    "/library/{operation}": "assignSkill mcl mclPin mclSync mclDirector baseline annotate map assess profiles checkwork work lessonwork catalog owner offer lesson detail get manifest put finish cancel review rebase publish archive",
    "/specialists/{action}": "availability settings test ask prefer",
    "/operations": ("chat_display document save_document machine_update runtime_settings "
                    "inheritance agent_override classify leadership leader_rules verify backup policy engineer "
                    "organize revise work_owner work_complete work_defer evaluation plan start stopAfter owner "
                    "resumeDelegation extend scope move delegate"),
}


def catalog(app):
    # Render independent MCP schemas rather than leaking dangling OpenAPI references.
    spec = app.openapi()
    def expand(value, seen=()):
        if isinstance(value,list):
            return [expand(i,seen) for i in value]
        if not isinstance(value,dict):
            return value
        if "$ref" in value:
            name = value["$ref"].split("/")[-1]
            return {} if name in seen else expand(spec["components"]["schemas"][name], (*seen,name))
        return {k:expand(v,seen) for k,v in value.items() if k!="discriminator"}

    result = {}
    for path, methods in spec["paths"].items():
        short = path.removeprefix(ROOT)
        if short in ("/sessions","/mcp"):
            continue  # Login is transport authentication. Never send passwords through a model.
        for method, op in methods.items():
            if method not in ("get","post","put","delete"):
                continue
            actions = ACTIONS[short].split() if short in ACTIONS and method=="post" else [""]
            for action in actions:
                fixed = action if short=="/operations" else ""
                template = path
                if action and not fixed:
                    template = re.sub(r"{[^}]+}",action,path)
                fields, required = {}, []
                for arg in op.get("parameters",[]):
                    key = arg["name"]
                    if arg["in"]=="path" and "{"+key+"}" not in template:
                        continue
                    if arg["in"] not in ("path","query"):
                        continue
                    fields[key] = expand(arg["schema"])
                    if arg.get("required"):
                        required.append(key)
                if "requestBody" in op:
                    body = op["requestBody"]
                    fields["body"] = expand(body["content"]["application/json"]["schema"])
                    if body.get("required"):
                        required.append("body")
                name = method+"_"+re.sub("[^a-zA-Z0-9]+","_",template[len(ROOT):]).strip("_")
                if fixed:
                    name += "_action_"+fixed
                check(name not in result and len(name)<=64,"Check API tool naming.")
                entry = dict(name=name,description=op.get("summary",name)+" · "+method.upper()+" "+template+
                             (" · "+fixed if fixed else ""),
                             inputSchema=dict(type="object",properties=fields,required=required,additionalProperties=False))
                result[name] = (entry,method.upper(),template,fixed)
    return result


def resolve(registry, name, args):
    check(isinstance(name,str) and name in registry and isinstance(args,dict),"Unknown operation.")
    entry,method,template,fixed = registry[name]
    schema = entry["inputSchema"]
    check(set(schema["required"])<=args.keys()<=schema["properties"].keys(),"Check operation arguments.")
    args = dict(args)
    for key in re.findall(r"{([^}]+)}",template):
        value = args.pop(key)
        check(isinstance(value,(str,int)) and re.fullmatch(r"[A-Za-z0-9_.-]+",str(value))
              and ".." not in str(value) and str(value)!=".", "Invalid path value.")
        template = template.replace("{"+key+"}",str(value))
    data = args if method=="GET" else args.get("body",{})
    if fixed:
        check(isinstance(data,dict) and data.get("action",fixed)==fixed,"Choose the matching operation.")
        data = dict(data,action=fixed)
    return dict(method=method,path=template,data=data)


def mount(app, hub, auth, bearer):
    @app.post(ROOT+"/mcp", dependencies=[Depends(auth)])
    async def mcp(req: Request, packet: dict, cred=Depends(bearer)):
        key = packet.get("id")
        response = dict(jsonrpc="2.0",id=key)
        method = packet.get("method")
        params = packet.get("params",{})
        if packet.get("jsonrpc")!="2.0" or not isinstance(params,dict):
            response["error"] = dict(code=-32600,message="Invalid request")
        elif "id" not in packet:
            return Response(status_code=202)
        elif method=="initialize":
            response["result"] = dict(protocolVersion="2025-06-18",capabilities={"tools":{}},
                                      serverInfo={"name":"maestro-console","version":app.version})
        elif method=="ping":
            response["result"] = {}
        elif method=="tools/list":
            response["result"] = dict(tools=[row[0] for row in app.state.captain_tools.values()])
        elif method=="tools/call":
            try:
                request = resolve(app.state.captain_tools,params.get("name"),params.get("arguments",{}))
                receipt = await hub.handle(req.headers["X-Peer"], dict(request,token=cred.credentials))
                response["result"] = dict(isError=receipt["status"]>=400,
                    content=[dict(type="text",text=json.dumps(receipt,ensure_ascii=False))])
            except ValueError as exc:
                response["error"] = dict(code=-32602,message=str(exc))
        else:
            response["error"] = dict(code=-32601,message="Unknown method")
        return response
    app.state.captain_tools = catalog(app)
    from v2 import tool_policy
    tool_policy.bind(app.state.captain_tools)
    app.state.console_grants = {}
