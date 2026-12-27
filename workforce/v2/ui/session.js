/* A subscription belongs to exactly one visible room. The chat owns the
   composer and saved messages. This view owns the contents of each turn. */
window.maestroSession = (() => {
  let current;
  const escape = value => esc(String(value ?? ""));
  const seconds = ms => {
    const total = Math.floor(Math.max(0, ms) / 1000);
    return Math.floor(total / 60) + ":" + String(total % 60).padStart(2, "0");
  };
  const turnKey = (s, t) => s + ":" + t;
  const encode = encodeURIComponent;
  const api = (view, path) => window.maestroNetwork.request("GET", "rooms/" + encode(view.room) + "/" + path);
  const end = new Set(["turn.completed", "turn.stopped", "turn.failed"]);
  // A provider can repeat one warning as a notice, a failed turn and a session reason.
  // Keep it in one agent status, separate from the saved message and work history.
  function usageWarning(error) {
    const text=String(error?.message??error??"");
    if(error?.codexErrorInfo!=="usageLimitExceeded"&&!/usageLimitExceeded|\busage limit\b/i.test(text))return "";
    const reset=text.match(/(?:try again|resets?) (?:at|on) ([^'"\n}]{1,80}?)(?:\.(?:['"\s]|$)|$)/i);
    return "Usage limit reached."+(reset?" Try again at "+reset[1]+".":"");
  }
  const close = () => {
    const v = current;
    current = null;
    if (!v) return;
    clearTimeout(v.retry);
    clearInterval(v.clock);
    cancelAnimationFrame(v.frame);
    v.socket?.close();
  };

  let pending=[], revision=0;
  const rpc=(room,action,session,more={})=>window.maestroNetwork.request("POST",
    "rooms/"+encode(room)+"/control",{action,session,...more});
  const reqKey=r=>r.key||JSON.stringify([r.session,r.turn,r.data.id]);
  const reqType={
    "item/commandExecution/requestApproval":"Run this command?",
    "item/fileChange/requestApproval":"Make these edits?",
    "item/permissions/requestApproval":"Allow this extra access?",
    "mcpServer/elicitation/request":"Let this tool run?",
    "item/tool/requestUserInput":"Answer a question"
  };
  function decisions({method,params:p}) {
    if(method==="claude/canUseTool"||method==="qwen/canUseTool"){
      const choices=p.questions?[["Send answers",null]]:[["Allow once",{behavior:"allow"}]];
      if(!p.questions&&!p.autoModeUnchecked&&p.suggestions?.length){
        choices.push(["Allow for this session",{behavior:"allow",scope:"session"}]);
        if(p.persistAllowed&&p.suggestions.every(s=>s.type==="addRules"&&s.behavior==="allow"&&s.rules?.length))
          choices.push(["Always allow",{behavior:"allow",scope:"always"}]);
      }
      return [...choices,["Decline",{behavior:"deny"}],["Decline and stop",{behavior:"deny",interrupt:true}]];
    }
    if(method==="item/tool/requestUserInput") return [["Send answers",null]];
    if(method==="mcpServer/elicitation/request") return ["accept","decline","cancel"].map((action,i)=>
      [["Allow once","Decline","Decline and stop"][i],{action,content:null}]);
    if(method==="item/permissions/requestApproval") return [
      ["Allow once",{permissions:p.permissions,scope:"turn"}],
      ["Allow for this session",{permissions:p.permissions,scope:"session"}],
      ["Decline",{permissions:{},scope:"turn"}]];
    const labels={accept:"Allow once",acceptForSession:"Allow for this session",
      decline:"Decline",cancel:"Decline and stop"};
    // Only provider proposals authorize a persistent rule. A host or command
    // mentioned in the explanation is never enough to construct one.
    const command=method==="item/commandExecution/requestApproval";
    const prefix=p.proposedExecpolicyAmendment;
    const proposed=[];
    if(command&&Array.isArray(prefix)&&prefix.length)
      proposed.push({acceptWithExecpolicyAmendment:{execpolicy_amendment:prefix}});
    if(command&&Array.isArray(p.proposedNetworkPolicyAmendments))
      for(const entry of p.proposedNetworkPolicyAmendments)
        proposed.push({applyNetworkPolicyAmendment:{network_policy_amendment:entry}});
    const offered=p.availableDecisions??["accept","acceptForSession",...proposed,"decline","cancel"];
    return offered.flatMap(decision=>{
      if(typeof decision==="string")return [decision];
      return command&&decision&&Object.keys(decision).length===1?[decision]:[];
    }).flatMap(decision=>{
      const net=decision.applyNetworkPolicyAmendment?.network_policy_amendment;
      if(net&&typeof net.host==="string"&&net.host.trim()&&["allow","deny"].includes(net.action))
        return [[(net.action==="allow"?"Always allow ":"Always deny ")+net.host,{decision}]];
      const rule=decision.acceptWithExecpolicyAmendment?.execpolicy_amendment;
      if(Array.isArray(rule)&&rule.length&&rule.every(x=>typeof x==="string")&&rule[0].trim())
        return [["Always allow",{decision}]];
      return typeof decision==="string"&&Object.hasOwn(labels,decision)?[[labels[decision],{decision}]]:[];
    });
  }
  function fields(p,claude) {
    if(p.requestedSchema) return '<label>Tool input (JSON)<textarea data-answer required></textarea></label>';
    return (p.questions||[]).map(q=>'<label>'+escape(q.header)+' '+escape(q.question)+
      (q.options?.length?'<select data-answer required'+(q.multiSelect?' multiple>': '><option value="">Choose…</option>')+
        q.options.map(o=>'<option value="'+escape(o.label)+'">'+escape(o.label)+(o.description?' · '+escape(o.description):'')+'</option>').join("")+
        (q.isOther?'<option value="">Other</option>':'')+'</select>':"")+
      (claude||!q.options?.length||q.isOther?'<input data-answer type="'+(q.isSecret?"password":"text")+'" placeholder="'+(q.options?.length?"Or enter another answer":"Your answer")+'">':"")+'</label>').join("");
  }
  function card(r,link) {
    const p=r.data.params, name=participant(r.agent).name;
    const host=state.machines?.find(h=>h.id===(r.host==="local"?"server":r.host))?.name||r.host;
    const [kind,project,agent]=r.room.split(".").map(encode);
    const path=kind==="dm"?"messages/"+agent+"/"+project:kind==="group"?"messages/group/"+agent:
      project+(agent==="general"?"":"/conversation/"+agent);
    const changes=p.changes && Object.entries(p.changes).map(([key,c])=>
      (c.path||key)+"\n"+(c.diff??c.unified_diff??c.content??JSON.stringify(c,null,2))).join("\n");
    const claude=["claude/canUseTool","qwen/canUseTool"].includes(r.data.method);
    const title=claude?(p.questions?"Answer a question":p.title||p.toolName):reqType[r.data.method];
    const detail=p.command||p.diff||changes||JSON.stringify(claude?(p.questions?null:p.input):p.permissions||p.requestedSchema,null,2);
    const choices=decisions(r.data);
    const rule=choices.find(([label])=>label==="Always allow")?.[1].decision;
    const amendment=rule?.acceptWithExecpolicyAmendment?.execpolicy_amendment??p.proposedExecpolicyAmendment;
    const details=[["Folder access",p.grantRoot],["Network access",p.networkApprovalContext],
      ["URL",p.url],["Command rule",amendment],["Network rules",p.proposedNetworkPolicyAmendments],
      ["Blocked path",p.blockedPath],["Suggested rules",p.suggestions?.length?p.suggestions:null]]
      .filter(([,value])=>value!=null).map(([label,value])=>'<small>'+label+'</small><pre>'+
        escape(typeof value==="string"?value:JSON.stringify(value,null,2))+'</pre>').join("");
    const key=escape(reqKey(r));
    return '<section class="v2-request" data-stable="'+key+'" data-request="'+key+'">'+
      '<b>'+escape(title||"Needs you")+'</b>'+
      '<small>'+escape([name,host,p.cwd||r.folder,p.serverName].filter(Boolean).join(" · "))+'</small>'+
      (p.autoModeUnchecked?'<strong>Claude could not check this action automatically.</strong>':"")+
      (p.description?'<p>'+escape(p.description)+'</p>':"")+
      (detail&&!(claude&&p.questions)?'<pre>'+escape(detail)+'</pre>':"")+
      (p.reason||p.message?'<p>'+escape(p.reason||p.message)+'</p>':"")+
      details+
      (claude&&choices.some(([,d])=>d?.scope==="always")?'<small>Always allow saves these rules in this project’s local Claude settings.</small>':"")+
      fields(p,claude)+'<div class="v2-actions">'+choices.map(([label],i)=>
        '<button type="button" data-v2-choice="'+i+'">'+escape(label)+'</button>').join("")+'</div>'+
      (link?'<a href="#'+path+'" data-v2-chat>Open chat</a>':"")+
      '<small role="alert"></small></section>';
  }
  const requests=()=>pending.map(r=>card(r,true)).join("");
  function roomStatus(room){
    if(pending.some(r=>r.room===room))return "approval";
    if(current?.room!==room)return "";
    const sessions=Array.from(current.sessions.values());
    if(sessions.some(x=>x.state==="Waiting on owner"))return "approval";
    return sessions.some(x=>x.state==="Working")?"working":"";
  }
  let sidebarState="";
  function updateSidebar(){
    const next=JSON.stringify([current?.room,current&&roomStatus(current.room),pending.map(r=>r.room)]);
    if(next!==sidebarState){
      sidebarState=next;
      window.talk?.refreshList();
      window.workspaceUX?.attentionSummary();
    }
  }
  function paintRequests(){
    updateSidebar();
    const pane=document.querySelector("#tc-thread .v2-pending");
    if(pane&&current&&!pane.querySelector("[inert]")) window.livePatch(pane,pending.filter(r=>r.room===current.room).map(r=>card(r,false)).join(""));
    const inbox=document.querySelector("#ux-requests");
    if(inbox&&!inbox.querySelector("[inert]")&&!inbox.matches(":focus-within"))window.livePatch(inbox,requests());
    const total=document.querySelector("[data-v2-total]");
    if(total)total.textContent=window.leaderDesk.waiting()+pending.length;
    const list=document.querySelector("[data-v2-alerts]");
    if(list&&modal.open&&!list.querySelector("[inert]")) window.livePatch(list,requests()||"<p>All requests answered.</p>");
    document.querySelectorAll("[data-v2-count]").forEach(el=>{
      const n=pending.length+Number(el.dataset.v2Count);
      el.hidden=!n;
      el.textContent=el.matches(".tc-count")?String(n):"Needs you · "+n;
    });
  }
  async function refresh(){
    const token=++revision;
    try {
      const response=await window.maestroNetwork.request("GET","requests");
      if(token!==revision)return;
      pending=response.requests;
      paintRequests();
    } catch {
      if(token===revision&&current&&Array.from(current.sessions.values()).some(x=>x.state==="Waiting on owner"))
        toast("Couldn’t load requests. Open Needs you to retry.");
    }
  }
  // An approval in another room can leave the workspace snapshot unchanged.
  setInterval(()=>{
    if(!document.hidden&&window.maestroNetwork&&typeof state!=="undefined"&&state?.talk)refresh();
  },4000);
  function decisionFor(r,section,index) {
    const result=decisions(r.data)[index][1], p=r.data.params;
    if(result?.action==="accept"&&p.requestedSchema){
      try { return {...result,content:JSON.parse(section.querySelector("[data-answer]").value)}; }
      catch {throw Error("Enter valid JSON for this tool.");}
    }
    if(result)return result;
    const claude=["claude/canUseTool","qwen/canUseTool"].includes(r.data.method);
    const answers=Object.create(null);
    const labels=section.querySelectorAll("label");
    p.questions.forEach((q,i)=>{
      const select=labels[i].querySelector("select");
      const value=labels[i].querySelector("input")?.value.trim()||
        Array.from(select?.selectedOptions||[],o=>o.value).join(", ");
      if(!value?.trim()) throw Error("Please answer each question.");
      if(claude)answers[q.question]=value;
      else answers[q.id]={answers:[value]};
    });
    return claude?{behavior:"allow",answers}:{answers};
  }
  document.addEventListener("click",async event=>{
    if(event.target.closest("[data-v2-chat]")) modal.close();
    const button=event.target.closest("[data-v2-choice]");
    if(!button)return;
    const section=button.closest(".v2-request"), r=pending.find(x=>reqKey(x)===section.dataset.request);
    if(!r)return toast("Already answered.");
    if(section.inert)return;
    try {
      const decision=decisionFor(r,section,Number(button.dataset.v2Choice));
      section.inert=true;
      await rpc(r.room,"decide",r.session,{turn:r.turn,request:r.data.id,decision});
      section.inert=false;
      pending=pending.filter(item=>reqKey(item)!==reqKey(r));
      paintRequests();
      refresh();
    } catch(err) {
      section.inert=false;
      section.querySelector('[role="alert"]').textContent=err.message;
      if(/answered|no longer open/i.test(err.message)){toast("Already answered.");refresh();}
    }
  });

  function control(v,action,label,disabled=false) {
    return '<button type="button" data-v2-control="'+action+'" data-stable="control-'+action+'"'+
      (disabled||v.sending?" disabled":"")+'>'+label+'</button>';
  }
  async function run(v,action,session) {
    if(current!==v.view||v.session!==session||v.sending)return;
    const interrupt=action==="interrupt";
    const form=document.querySelector("#tc-form"), draft=form?.querySelector("textarea")?.value;
    if((interrupt||action==="steer")&&!draft?.trim()){
      form?.querySelector("textarea")?.focus();
      return toast("Write a message for "+v.agent.name+" first.");
    }
    function submit(){
      if(v.view.shared)form.dataset.sessionRecipient=v.agent.id;
      try {form.requestSubmit();} finally {delete form.dataset.sessionRecipient;}
    }
    if(action==="steer")return submit();
    v.sending=true;
    status(v.view);
    try {
      const result=await rpc(v.room,action,session,action==="stop"||interrupt?{turn:v.activeTurn}:{});
      if(current!==v.view)return;
      if(interrupt){
        if(v.session!==session||!form.isConnected||form.querySelector("textarea").value!==draft)
          return toast("Turn interrupted. Check your draft before sending.");
        submit();
      }
      if(action==="terminal") show("Open in terminal",'<p>Run this on the agent’s machine to resume the session.</p><pre class="v2-terminal">'+escape(result.command)+'</pre><button type="button" data-v2-copy>Copy command</button>',"");
      if(action==="new"&&v.session!==result.session){
        Object.assign(v,{session:result.session,state:"Asleep",reason:"",started:0,activeTurn:null,usage:null,model:null,effort:null,permission:null});
      }
    } catch(err){toast(err.message);}
    finally {v.sending=false;status(v.view);}
  }
  document.addEventListener("click",async event=>{
    if(event.target.closest("[data-v2-copy]")){
      try {await navigator.clipboard.writeText(modal.querySelector(".v2-terminal").textContent);toast("Command copied.");}
      catch {toast("Select the command and copy it manually.");}
      return;
    }
    const button=event.target.closest("[data-v2-control]");
    const action=button?.dataset.v2Control;
    const v=current?.sessions.get(event.target.closest("[data-session-agent]")?.dataset.sessionAgent);
    if(!action||!v?.session||button.dataset.turn&&button.dataset.turn!==v.activeTurn)return;
    const session=v.session;
    if(button.closest("#session-list"))modal.close();
    event.target.closest("details")?.removeAttribute("open");
    if(action==="new"||action==="terminal"){
      const reset=action==="new";
      show(reset?"Start a new session?":"Open in terminal?",
        reset?"<p>Chat history stays here. The agent will start with fresh context.</p>":
          "<p>This pauses the session in Maestro and shows the command to resume it on the host.</p>",
        reset?"New session":"Show command",async()=>{modal.close();await run(v,action,session);});
    }else await run(v,action,session);
  });

  const isThought=d=>d.kind==="thinking"||d.item?.type==="reasoning"||d.title==="reasoning";
  // One disclosure per response, regardless of the number of internal steps.
  function activity(turn,steps,note){
    const running=!turn.done;
    if(!steps&&!note&&!running)return "";
    const title=running?'Working<span aria-hidden="true"></span>':"Work details";
    const elapsed=turn.endedAt-turn.startedAt;
    const time=elapsed>0?" · "+seconds(elapsed*1000):"";
    return '<details class="tc-thought" data-stable="work-'+escape(turn.key)+'">'+
      '<summary'+(running?' class="tc-working"':'')+'>'+
      '<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="m6 4 4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>'+
      title+time+'</summary><div>'+(steps||(!note?"Work in progress…":""))+
      (note?'<p class="tc-work-note">'+escape(note)+'</p>':"")+'</div></details>';
  }

  function row(v, turn, it) {
    const data = it.data, obj = data.item || {};
    const kind = data.kind;
    if (kind === "text") return window.talk.agentText(obj.text ?? data.text ?? "",true);
    if (kind === "compacted") return '<small class="v2-mark">Context compacted</small>';
    if (kind === "notice") return '<p class="v2-notice">'+escape(data.text)+'</p>';
    if (obj.type === "userMessage" || obj.type === "contextCompaction") return "";
    const key = turn.key + ":" + it.id;
    let title = data.title || obj.type || kind;
    let body = "", result = "", more = false;
    if (kind === "command") {
      title = data.command || obj.command || title;
      const exit = data.exit ?? obj.exitCode;
      result = exit == null ? obj.status : exit === 0 ? "Passed" : "Exit " + exit;
      body = obj.aggregatedOutput ?? data.output ?? it.output ?? "";
      more = data.output_bytes > 65536;
    } else if (kind === "edit") {
      title = (obj.changes || []).map(c => c.path).join(", ") || title;
      body = (obj.changes || []).map(c => c.path + "\n" + (c.diff || "")).join("\n") || data.diff;
      result = obj.status;
    } else if (kind === "plan") {
      title = "Plan";
      body = data.steps.map(s => (s.status === "completed" ? "✓ " : "· ") + s.step).join("\n");
    } else if (kind === "diff") {
      title = "Changes";
      result = "+" + data.added + " −" + data.removed;
      body = data.diff;
    } else if (kind === "tool" || kind === "search" || kind === "subagent") {
      title = obj.tool || obj.query || title;
      result = obj.status;
      body = JSON.stringify(obj.result ?? obj.action ?? obj.error ?? obj.prompt ?? "", null, 2);
    } else return '<small class="v2-mark">'+escape(title)+'</small>';
    const ms = data.ms ?? obj.durationMs;
    const status = [it.done ? result || "Done" : "Running", ms != null ? seconds(ms) : ""].filter(Boolean).join(" · ");
    return '<details class="v2-step" data-kind="'+escape(kind)+'" data-stable="'+escape(key)+'"><summary><span>'+escape(title)+
      '</span><small>'+escape(status)+'</small></summary>'+
      (kind==="command"?'<code>'+escape(title)+'</code>':"")+
      '<pre>'+escape(it.full ?? body)+'</pre>'+
      (more && it.full==null?'<button type="button" class="link" data-v2-output="'+escape(it.id)+'">Last 64 KB · Load full output</button>':"")+
      '</details>';
  }

  // Merge public updates with saved messages by event time. Turn sequence
  // numbers only have meaning within a session. Never move a saved message.
  function collect(v,turn,node,events){
    const article=node.closest("article"),posted=!!article.dataset.msg;
    const items=Array.from(turn.items.values()).sort((a,b)=>a.seq-b.seq);
    if(posted)turn.live=false;
    const final=posted&&turn.done&&items.findLast(it=>it.data.kind==="text"&&it.done);
    const cuts=Array.from(turn.steers||[]).sort(([a],[b])=>a-b);
    const message=v.messages.get(article.dataset.msg);
    let steps="",last=turn.startedAt||turn.at;
    for(const it of items){
      if(it===final)continue;
      const data=it.data;
      if(isThought(data)){
        const summary=data.item?.summary;
        const text=(Array.isArray(summary)?summary.map(s=>s.text??s).join("\n"):summary)||data.text;
        if(it.done&&text)steps+='<p class="tc-work-note">'+escape(text)+'</p>';
        continue;
      }
      const html=row(v,turn,it);
      if(!html)continue;
      if(!["text","notice","compacted"].includes(data.kind)){
        steps+=html;
        continue;
      }
      let at=it.finish??it.start??last;
      // A steer can arrive between a streamed item's start and completion.
      for(const [seq,id] of cuts){
        const boundary=v.messages.get(id)?.at;
        if(!boundary)continue;
        if(it.seq<seq){at=Math.min(at,boundary-0.000001);break;}
        at=Math.max(at,boundary);
      }
      last=Math.max(last,at);
      events.push({at:message?Math.min(at,message.at):at,turn,node,html,seq:it.seq});
    }
    const note=message?.turn_note;
    const details=activity(turn,steps,note&&note!==message.text?note:"");
    events.push({at:message?.at??last,turn,node,article,details,seq:Infinity});
  }

  function paint(node,html,v){
    if(node.lastMarkup!==html){
      window.livePatch(node,html);
      node.lastMarkup=html;
    }
    if(v.expanded)for(const fold of node.querySelectorAll("details[data-stable]")){
      if(!v.expanded.has(fold.dataset.stable))continue;
      fold.open=true;
      const output=fold.querySelector("pre");
      if(output)output.scrollTop=v.expanded.get(fold.dataset.stable);
    }
  }

  function timeline(v,log){
    const events=[],old=new Map();
    for(const article of log.querySelectorAll("article[data-msg],article.v2-running,article.v2-progress")){
      if(article.classList.contains("v2-progress")){
        old.set(article.dataset.stable,article);
        continue;
      }
      const node=article.querySelector(".v2-items[data-v2-key]");
      const turn=node&&v.turns.get(node.dataset.v2Key);
      if(turn){
        if(v.dirty.has(turn.key)||!turn.rendered||turn.rendered.node!==node||
           turn.rendered.id!==article.dataset.msg){
          const entries=[];
          collect(v,turn,node,entries);
          turn.rendered={node,id:article.dataset.msg,entries};
        }
        events.push(...turn.rendered.entries);
      }else if(article.dataset.msg){
        events.push({article,at:v.messages.get(article.dataset.msg)?.at??0});
      }
    }
    events.sort((a,b)=>a.at-b.at);
    // Walk backwards from the next message. Adjacent paragraphs by the same
    // agent stay together. A different speaker splits the update at that point.
    let next=null;
    for(let i=events.length-1;i>=0;){
      const end=events[i--],{article,turn,node}=end;
      if(!turn){next=article;continue;}
      let html=end.html||"",first=end;
      while(i>=0&&events[i].turn===turn&&!events[i].article){
        first=events[i--];
        html=first.html+html;
      }
      if(article){
        paint(node,turn.done?end.details+html:html+end.details,v);
        if(!article.dataset.msg){
          if(next)placeBefore(log,article,next);
          else if(article!==log.lastElementChild)log.append(article);
        }
        next=article;
        continue;
      }
      if(!next)continue;
      const key="progress-"+turn.key+"-"+first.seq;
      let part=old.get(key);
      old.delete(key);
      if(!part){
        part=document.createElement("article");
        part.className="tc-msg from-agent v2-progress";
        part.dataset.stable=key;
        part.dataset.color=window.talk.speakerColor(turn.agent);
        part.innerHTML='<div class="grow"><div class="message-bubble">'+
          window.talk.agentByline(turn.agent,first.at)+
          '<div class="v2-items" data-v2-segment="'+escape(turn.key)+'"></div></div></div>';
      }
      const fold=node.closest(".team-fold");
      part.hidden=!!fold&&!fold.open;
      part.sourceFold=fold;
      placeBefore(log,part,next);
      paint(part.querySelector(".v2-items"),html,v);
      next=part;
    }
    for(const part of old.values())part.remove();
  }

  function placeBefore(log,part,next){
    const anchor=next.closest(".team-fold")||next;
    if(anchor.parentElement===log&&part.nextElementSibling!==anchor)anchor.before(part);
  }
  document.addEventListener("toggle",e=>{
    if(!e.target.matches?.(".team-fold"))return;
    for(const part of e.target.parentElement?.querySelectorAll(".v2-progress")||[]){
      if(part.sourceFold===e.target)part.hidden=!e.target.open;
    }
  },true);

  const participant=id=>state.agents?.[id]||state.specialists?.find(a=>a.id===id)||{id,name:id||"Agent"};
  // Conversation choices never edit the agent profile or an assignment override.
  function modelInfo(room,a) {
    const host=state.machines?.find(h=>h.cli_agents?.includes(a.id));
    const [provider,version]=String(a.model||"").split(" / ");
    const cli=provider==="Claude"?"Claude Code CLI":provider==="Codex"?"Codex CLI":a.runtime;
    const id=provider==="Claude"&&version?"claude-"+version.toLowerCase().replace(/[ .]/g,"-"):version||a.model;
    const previous=state.talk.chat_models?.[room]?.[a.id]||null;
    const choice=previous?.runtime===cli?previous:{model:id,level:a.level||a.reasoning||""};
    const models=host?.catalog?.[cli]?.models||{};
    return {cli,models,previous,choice,ready:host?.ready&&(host.id==="server"||host.desktop)};
  }
  const pretty=id=>workspaceUX.model(id||"Choose model");
  const level=v=>v==="xhigh"?"Extra high":v?v[0].toUpperCase()+v.slice(1):"Default";
  function modelButton(room,a){
    if(!a||!a.session_available||a.id==="librarian")return "";
    const {choice}=modelInfo(room,a);
    return '<button type="button" class="chat-model" aria-haspopup="dialog" data-chat-model="'+escape(a.id)+'" aria-label="Change model for '+escape(a.name)+'">'+
      '<span>'+escape(pretty(choice.model))+'</span>'+(choice.level?'<small>· '+escape(level(choice.level))+'</small>':"")+
      '<svg width="13" height="13" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg></button>';
  }
  document.addEventListener("click",e=>{
    const anchor=e.target.closest("[data-chat-model]");
    if(!anchor||!current)return;
    const v=current,agent=participant(anchor.dataset.chatModel);
    const {models,cli,previous,choice,ready}=modelInfo(v.room,agent);
    const box=document.createElement("dialog");
    box.className="chat-model-list";
    box.setAttribute("aria-label","Model for this chat");
    const names=Object.keys(models),efforts=models[choice.model]||[];
    box.innerHTML='<b>Model for this chat</b><small>'+escape(agent.name)+' · '+escape(cli)+'</small>'+
      (ready&&names.length?names.map((id,i)=>'<button type="button" data-pick="'+i+'" aria-pressed="'+(id===choice.model)+'">'+escape(pretty(id))+'</button>').join("")+
        (efforts.length?'<label>Effort<select>'+efforts.map(l=>'<option value="'+escape(l)+'" '+(choice.level===l?"selected":"")+'>'+escape(level(l))+'</option>').join("")+'</select></label>':""):
        '<p>No approved models available. Check the machine and model settings.</p>')+
      (previous?'<button type="button" data-reset>Use agent default</button>':"")+
      '<small>Applies to the next turn. Active work keeps its model.</small><div role="alert"></div>';
    document.body.append(box);
    box.addEventListener("close",()=>box.remove(),{once:true});
    box.showModal();
    const rect=anchor.getBoundingClientRect();
    box.style.left=Math.max(8,Math.min(rect.left,innerWidth-box.offsetWidth-8))+"px";
    box.style.top=Math.max(8,Math.min(rect.bottom+4,innerHeight-box.offsetHeight-8))+"px";
    async function save(id,effort,reset=false){
      if(v!==current||box.dataset.busy)return;
      box.dataset.busy="true";
      try{
        const result=await window.maestroNetwork.request("POST","rooms/"+encode(v.room)+"/model",
          {agent:agent.id,runtime:cli,model:id,level:effort,previous,reset});
        const settings=(state.talk.chat_models??={})[v.room]??={};
        if(result.choice)settings[agent.id]=result.choice;else delete settings[agent.id];
        box.close();
        if(v===current){
          for(const label of document.querySelectorAll(".tc-head [data-chat-model]"))label.outerHTML=modelButton(v.room,agent);
          status(v);
        }
      }catch(err){box.querySelector('[role="alert"]').textContent=err.message;}
      finally{delete box.dataset.busy;}
    }
    box.onclick=ev=>{
      const b=ev.target.closest("button");
      if(!b){
        const r=box.getBoundingClientRect();
        if(ev.target===box&&(ev.clientX<r.left||ev.clientX>r.right||ev.clientY<r.top||ev.clientY>r.bottom))box.close();
        return;
      }
      if(b.hasAttribute("data-reset"))return save("","",true);
      const id=names[b.dataset.pick],values=models[id];
      const effort=values.includes(choice.level)?choice.level:values.includes("medium")?"medium":values[0]||"";
      save(id,effort);
    };
    box.onchange=ev=>save(choice.model,ev.target.value);
    const dismiss=()=>box.close();
    window.addEventListener("hashchange",dismiss);
    box.addEventListener("close",()=>window.removeEventListener("hashchange",dismiss),{once:true});
  });

  function composerStop(view){
    const row=document.querySelector("#tc-form > .row");
    if(!row)return;
    const active=[...view.sessions.values()].filter(x=>x.activeTurn);
    const session=active.length===1?active[0]:null;
    let btn=row.querySelector("[data-v2-control=stop]");
    if(!session){btn?.remove();return;}
    if(!btn){
      btn=document.createElement("button");
      btn.type="button";btn.dataset.v2Control="stop";btn.className="v2-stop";
      btn.innerHTML='<span aria-hidden="true"></span>Stop response';
      row.prepend(btn);
    }
    btn.dataset.sessionAgent=session.agent.id;
    btn.dataset.turn=session.activeTurn;
    btn.setAttribute("aria-label","Stop "+session.agent.name+"’s current reply");
    btn.disabled=!!session.sending;
  }
  function showSessions(){
    if(!current?.shared)return;
    show("Agent sessions",'<div id="session-list"></div>',"");
    status(current);
  }
  function status(view) {
    if(view!==current)return;
    composerStop(view);
    const target=view.shared?modal.querySelector("#session-list"):document.querySelector("#tc-thread .v2-sessions");
    if(!target||view.shared&&!modal.open)return;
    const live=[],idle=[];
    for(const session of view.sessions.values()){
      const active=!!session.limit||!view.shared||!["Asleep","Idle"].includes(session.state);
      (active?live:idle).push(statusRow(session));
    }
    const html=live.join("")+idle.join("")||(view.shared?"<p>No agent sessions yet.</p>":"");
    if(view.statusTarget===target&&view.lastStatus===html)return;
    view.statusTarget=target;
    view.lastStatus=html;
    window.livePatch(target,html);
  }
  function statusRow(v) {
    const opts = v.agent;
    const runtime = state.machines?.find(h=>h.cli_agents?.includes(opts.id))?.runtime_settings;
    const qwen=opts.runtime==="Qwen CLI"||opts.runtime?.startsWith("Local ");
    const claude=qwen||opts.runtime==="Claude Code CLI"||opts.runtime==="Claude";
    const field=claude?"permission":"approval",cliKey=qwen?"Qwen CLI":claude?"Claude Code CLI":"Codex CLI";
    const approval = v.permission || runtime?.agents?.[opts.id]?.[cliKey]?.[field] || runtime?.defaults?.[cliKey]?.[field] || (qwen?"default":claude?"auto":"review");
    const policies=claude?{auto:"Auto",review:"Auto",default:"Manual",manual:"Manual","on-request":"Manual",
      "auto-edit":"Accept edits",acceptEdits:"Accept edits",plan:"Plan only",dontAsk:"Don’t ask",bypassPermissions:"Bypass permissions"}:
      {"review":"Auto review", "auto_review":"Auto review", "never":"Never prompt", "on-request":"Ask"};
    const policy=policies[approval]||approval;
    const used = v.usage?.context_used, size = v.usage?.context_size;
    const line = [policy, size && used!=null ? Math.round(used/size*100)+"% context" : ""].filter(Boolean);
    const picker=modelButton(v.room,opts);
    const busy = !!v.activeTurn||["Working","Waiting on owner"].includes(v.state);
    const area=document.querySelector("#tc-form textarea");
    if(area&&!v.view.shared){
      if(busy&&!area.dataset.v2Original){area.dataset.v2Original=area.placeholder;area.placeholder=(qwen?"Queue for ":claude?"Message ":"Steer ")+opts.name+"…";}
      if(!busy&&area.dataset.v2Original){area.placeholder=area.dataset.v2Original;delete area.dataset.v2Original;}
    }
    const broken=v.state==="Broken";
    const canCompact=!qwen&&/context/i.test(v.reason||"");
    const menu=v.session?'<details data-stable="v2-tools" class="v2-tools"><summary>Session<svg width="13" height="13" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg></summary><div><small>'+escape(line.join(" · "))+'</small>'+
      (qwen?"":control(v,"compact","Shorten session history",busy)+"<small>Free up context space. Your saved chat stays intact.</small>")+control(v,"new","New session",busy)+
      control(v,"terminal","Open in terminal",busy)+'</div></details>':"";
    const progress = v.view.disconnected ? "Reconnecting…" : busy && v.started ? v.state+" "+seconds(Date.now()-v.started) : !v.view.shared&&["Idle","Asleep"].includes(v.state)?"":v.state;
    return '<div class="v2-status" data-stable="session-'+escape(opts.id)+'" data-session-agent="'+escape(opts.id)+'" role="group" aria-label="'+escape(opts.name)+'">'+
      '<span>'+(v.view.shared?'<b>'+escape(opts.name)+'</b> ':"")+(v.view.shared?picker:"")+'</span><span>'+escape(progress)+'</span>'+
      (busy&&v.view.shared&&!claude&&area?control(v,"steer","Steer",!v.activeTurn):"")+
      (busy&&claude&&area?control(v,"interrupt","Send now",!v.activeTurn):"")+
      (busy&&(!area||v.view.shared&&Array.from(v.view.sessions.values()).filter(x=>x.activeTurn).length>1)?control(v,"stop","Stop",!v.activeTurn):"")+menu+
      (broken?'<div class="v2-actions">'+(canCompact?control(v,"compact","Shorten session history"):control(v,"retry","Reconnect"))+control(v,"new","New session")+'</div>':"")+
      (v.limit?'<small role="status" class="v2-limit">'+escape(v.limit)+'</small>':"")+
      (v.reason&&!usageWarning(v.reason)?'<small>'+escape(v.reason)+'</small>':"")+'</div>';
  }

  function render(v) {
    v.frame = 0;
    if (current!==v || !v.log.isConnected) return;
    status(v);
    updateSidebar();
    const log = v.log;
    const side=document.getElementById("tc-branch-log");
    const pinned=side&&side.scrollHeight-side.clientHeight-side.scrollTop<4;
    for (const key of v.dirty) {
      const turn = v.turns.get(key);
      if (!turn) continue;
      let node = v.nodes.get(key);
      if(turn.historical&&!node?.closest("[data-msg]")){
        node?.closest("article.v2-running")?.remove();
        v.nodes.delete(key);
        continue;
      }
      if(turn.limited&&turn.done&&!turn.items.size){
        turn.live=false;
        node?.closest("article.v2-running")?.remove();
        v.nodes.delete(key);
        continue;
      }
      const branch=turn.messages?.map(id=>v.parents?.get(id)).find(Boolean);
      const intoSide=branch&&side?.dataset.root===branch;
      if(!node&&branch&&!intoSide&&v.thread!==branch)continue;
      const visible = intoSide||(!v.filter.length||v.filter.includes(turn.agent))&&(!v.thread||turn.messages?.some(id =>
        id===v.thread || log.querySelector('[data-msg="'+CSS.escape(id)+'"]')));
      if(node?.closest(".v2-running")&&branch){
        if(!visible||(!intoSide&&v.thread!==branch)){
          node.closest("article").remove();v.nodes.delete(key);continue;
        }
        if(intoSide&&!side.contains(node))side.append(node.closest("article"));
      }
      if (!node && (!turn.done || turn.live) && visible) {
        const article = document.createElement("article");
        article.className = "tc-msg from-agent v2-running";
        article.dataset.stable = "turn-"+key;
        article.dataset.color = window.talk.speakerColor(turn.agent);
        article.innerHTML = '<div class="grow"><div class="message-bubble">'+
          window.talk.agentByline(turn.agent,turn.at)+'<div class="v2-items"></div></div></div>';
        node = article.querySelector(".v2-items");
        node.dataset.v2Key = key;
        (intoSide?side:log).append(article);
        v.nodes.set(key,node);
      }
    }
    timeline(v,log);
    if(side)timeline(v,side);
    // A started turn can spend time using tools before any reply is visible.
    for(const label of document.querySelectorAll(".tc-shell .from-owner .tc-working")){
      const id=label.closest("[data-msg]").dataset.msg;
      label.hidden=Array.from(v.turns.values()).some(turn=>turn.messages?.includes(id)&&
        (turn.done||v.nodes.get(turn.key)?.isConnected));
    }
    v.expanded=null;
    v.dirty.clear();
    if(pinned)side.scrollTop=side.scrollHeight;
  }

  function receive(v, events, earlier=false) {
    if (current!==v) return;
    for (const e of events) {
      if (e.room!==v.room || !Number.isSafeInteger(e.seq)) continue;
      const {session:s,turn:t,item:id,type,seq,data:d}=e;
      const key=turnKey(s,t);
      const high=v.after.get(s)||0;
      // A reconnect can send a complete in-progress text snapshot behind a usage event.
      if (!earlier && seq<=high && !d.replace) continue;
      v.after.set(s,Math.max(high,seq));
      const agent=e.agent||d.agent||v.agent?.id;
      const warning=type==="turn.failed"?usageWarning(d.error):
        type==="notice"?usageWarning(d.text):type==="session.state"?usageWarning(d.reason):"";
      if (!earlier&&agent) {
        let session=v.sessions.get(agent);
        if(!session||session.session!==s&&e.at>=session.at){
          session={session:s,room:v.room,view:v,agent:participant(agent),state:"",at:e.at,
            limit:session?.limit,limitId:session?.limitId};
          v.sessions.set(agent,session);
        }
        if(type==="request.opened"||type==="request.closed")refresh();
        if(session.session===s){
          session.at=Math.max(session.at,e.at);
          if(warning&&seq>(session.recovered||0)&&(!d.replace||seq>=high))session.limit=warning;
          if(type==="turn.completed"){
            session.limit="";
            session.recovered=seq;
          }
          if(type==="session.state")Object.assign(session,{state:d.state,reason:d.reason});
          if(type==="usage.updated")session.usage=d;
          if(type==="turn.started"&&!e.historical){
            Object.assign(session,{activeTurn:t,model:d.model,effort:d.effort,permission:d.permission,state:"Working"});
            if(!d.steered)session.started=e.at*1000;
          }
          if(end.has(type)&&session.activeTurn===t)Object.assign(session,{activeTurn:null,started:0,state:"Idle"});
          if(!t&&type==="notice"&&d.text)session.reason=d.text;
        }
      }
      if(!t)continue;
      if (!v.turns.has(key)) v.turns.set(key,{key,session:s,id:t,agent,at:e.at,items:new Map(),live:false});
      const turn=v.turns.get(key), items=turn.items;
      if(type==="turn.started"){
        if(seq>=(turn.lastStart||0)){turn.messages=d.message_ids;turn.lastStart=seq;}
        if(d.steered){
          const id=d.message_ids?.at(-1);
          if(id)(turn.steers??=new Map()).set(seq,id);
        }else turn.startedAt=e.at;
      }
      if(e.historical){turn.historical=true;turn.live=false;}
      if (!earlier && seq>high && v.initialized && !turn.done&&!turn.historical) turn.live=true;
      v.dirty.add(key);
      const old=items.get(id);
      if (type==="item.started") {
        if (d.discard_item) items.delete(d.discard_item);
        if (!old) items.set(id,{id,seq,data:d,start:e.at});
        else if(old.start==null)old.start=e.at;
      } else if (type==="item.completed") {
        if (!old?.done) items.set(id,{id,seq:old?.seq||seq,data:d,done:true,start:old?.start,finish:e.at});
      } else if (["output.delta","text.delta","thinking.delta"].includes(type)) {
        if (old?.done || turn.done) continue;
        const it=old||{id,seq,start:e.at,data:{}};
        it.data.kind=type==="output.delta"?"command":type==="text.delta"?"text":"thinking";
        if (type==="output.delta") it.output=((it.output||"")+d.text).slice(-65536);
        else it.data.text=d.replace?d.text:(it.data.text||"")+d.text;
        items.set(id,it);
      } else if (["plan.updated","diff.updated","compacted"].includes(type)) {
        const kind=type.split(".")[0];
        if (!items.has(kind)||items.get(kind).seq<seq) items.set(kind,{id:kind,seq,data:{...d,kind},done:true});
      } else if (type==="notice" && d.text) {
        if(!warning)items.set("note-"+seq,{id:"note-"+seq,seq,finish:e.at,data:{kind:"notice",text:d.text},done:true});
      } else if (end.has(type)) {
        turn.done=true;
        turn.endedAt=e.at;
        turn.limited=!!warning;
        if (!earlier && type!=="turn.completed"&&!turn.historical) turn.live=true;
        if (type!=="turn.completed"&&!warning) {
          const reason=type==="turn.stopped"?"Stopped":d.error?.message||d.error||"Turn failed";
          items.set("end",{id:"end",seq,finish:e.at,data:{kind:"notice",text:reason},done:true});
        }
      }
    }
    if (!v.frame) v.frame=requestAnimationFrame(()=>render(v));
  }

  async function page(v,before) {
    const response=await api(v,"items"+(before?"?before="+encodeURIComponent(before):""));
    if (current!==v) return;
    const rows=response.items;
    receive(v,rows,!!before);
    v.before=response.before;
    olderButton(v);
  }

  function olderButton(v) {
    v.log.querySelector(".v2-older")?.remove();
    if (!v.before) return;
    const button=document.createElement("button");
    button.type="button";
    button.className="link v2-older";
    button.textContent="Load earlier turn details";
    button.onclick=async()=>{
      const y=v.log.scrollHeight-v.log.scrollTop;
      button.disabled=true;
      try {
        await page(v,v.before);
        render(v);
        v.log.scrollTop=v.log.scrollHeight-y;
      } catch { button.textContent="Retry earlier turn details"; button.disabled=false; }
    };
    v.log.prepend(button);
  }

  function subscribe(v) {
    if (v!==current) return;
    const socket=v.socket=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/api/v1/stream");
    socket.onopen=()=>{
      if (current!==v) return socket.close();
      v.disconnected=false;
      socket.send(JSON.stringify({open:[v.room],after:Object.fromEntries(v.after)}));
      status(v);
    };
    socket.onmessage=({data})=>{
      if(current===v && v.socket===socket) receive(v, JSON.parse(data).stream);
    };
    socket.onclose=()=>{
      if(current!==v || v.socket!==socket) return;
      v.disconnected=true;
      status(v);
      v.retry=setTimeout(()=>subscribe(v),1500);
    };
  }

  function preserve(log,room,thread,messages,filter=[]) {
    if(current?.room!==room) return "";
    current.expanded=new Map(Array.from(document.querySelectorAll(".tc-shell .v2-items details[open]"),
      n=>[n.dataset.stable,n.querySelector("pre")?.scrollTop||0]));
    // Keep the keyed live article during unrelated message refreshes. Once the
    // matching saved reply arrives, livePatch updates that same article.
    if(thread!==current.thread) return "";
    const saved=new Set(messages.filter(m=>m.turn_id).map(m=>"turn-"+turnKey(m.session_id,m.turn_id)));
    return Array.from(log.querySelectorAll("article.v2-running"))
      .filter(article=>!saved.has(article.dataset.stable)&&(!filter.length||
        filter.includes(current.turns.get(article.dataset.stable.slice(5))?.agent))).map(article=>article.outerHTML).join("");
  }

  function attach(log,room,agent,thread,filter=[],limits={},messages=[]) {
    const shared=/^(group|channel)\./.test(room);
    if (!shared&&!agent?.session_available) {
      document.querySelectorAll("#tc-thread .v2-sessions,#tc-thread .v2-pending").forEach(n=>n.remove());
      return close();
    }
    if(current?.room!==room) {
      close();
      const v=current={log,room,shared,agent:shared?null:agent,sessions:new Map(),turns:new Map(),dirty:new Set(),after:new Map(),nodes:new Map()};
      if(!shared)v.sessions.set(agent.id,{agent,view:v,room,state:"",at:0});
      v.clock=setInterval(()=>status(v),1000);
      page(v).catch(()=>{if(current===v)toast("Restoring conversation…");}).finally(()=>{
        if(current===v) { v.initialized=true; subscribe(v); }
      });
    }
    const v=current;
    v.log=log;
    v.messages=new Map(messages.map(m=>[m.id,m]));
    v.parents=new Map(messages.filter(m=>m.parent).map(m=>[m.id,m.parent]));
    for(const [id,alert] of Object.entries(limits)){
      if(!v.sessions.has(id))v.sessions.set(id,{agent:participant(id),view:v,room,state:"",at:0});
      const session=v.sessions.get(id);
      if(session.limitId!==alert.id)Object.assign(session,{limitId:alert.id,limit:usageWarning(alert.reason)});
    }
    for(const session of v.sessions.values()){
      if(session.limitId&&!limits[session.agent.id])Object.assign(session,{limitId:null,limit:""});
    }
    for(const session of v.sessions.values())session.agent=participant(session.agent.id);
    v.thread=thread;
    v.filter=filter;
    const target=document.querySelector("#tc-thread");
    if(!target.querySelector(".v2-sessions"))target.insertAdjacentHTML("beforeend",'<div class="v2-sessions"></div><div class="v2-pending"></div>');
    const sessions=target.querySelector(".v2-sessions");
    sessions.hidden=shared;
    paintRequests();


    v.nodes=new Map(Array.from(document.querySelectorAll("#tc-log [data-v2-key],#tc-branch-log [data-v2-key]"),el=>[el.dataset.v2Key,el]));
    olderButton(v);
    for(const k of v.turns.keys()) v.dirty.add(k);
    render(v);
  }

  document.addEventListener("click",async event=>{
    const btn=event.target.closest("[data-v2-output]");
    const v=current;
    if (!btn || !v) return;
    const parent=btn.closest("[data-v2-key],[data-v2-segment]")?.dataset;
    const key=parent?.v2Key||parent?.v2Segment;
    const turn=v.turns.get(key),it=turn?.items.get(btn.dataset.v2Output);
    if (!it) return;
    btn.disabled=true;
    try {
      const out=await api(v,"output/"+encode(turn.id)+"/"+encode(it.id));
      if (v===current) {
        it.full=out.text;
        v.dirty.add(key);
        render(v);
      }
    } catch {
      btn.disabled=false;
      btn.textContent="Output unavailable · Retry";
    }
  });
  window.addEventListener("pageshow",()=>{
    if (current?.socket?.readyState===WebSocket.CLOSED) {clearTimeout(current.retry); subscribe(current);}
  });
  return {roomStatus,modelButton,showSessions,attach,close,preserve,refresh,requests,count:()=>pending.length,clear(){close();revision++;pending=[];}};
})();
