// Shared views of the existing workspace. No workflow or agent state lives here.
window.workspaceUX = (() => {
  const path = () => location.hash.slice(1).split("/");
  const short = (text, limit=125) => {
    const line = String(text||"").replace(/\s+/g," ").trim();
    return esc(line.length > limit ? line.slice(0,limit).replace(/\s+\S*$/,"").trimEnd()+"…" : line);
  };
  const clean=value=>String(value||"").replace(/\b(?:[a-f\d]{8}-[a-f\d-]{27,}|[a-f\d]{10,64})\b/gi,"")
    .replace(/(?:[A-Za-z]:)?[./\w-]+\/[\w./-]+\.\w+(?::\d+)?/g,"").replace(/[*#\x60_]+/g," ").replace(/\s+/g," ").trim().replace(/^[\s·:–-]+|[\s·:–-]+$/g,"");
  function subject(value,fallback="Project work update"){
    const s=clean(value).replace(/^(?:(?:ok(?:ay)?|yes|please|let['’]s|i want to|can we|we need to|i agree|discuss|open(?:ing)? a new thread of work|that focuses on|captain|decision|sent to the leader session)\b[\s.,:·-]*)+/i,"");
    // Keep the risk qualifier. Removing "could" can turn a finding into a harmful instruction.
    const phrase=s.replace(/^conversation message from \S+[\s:·]+/i,"")
      .replace(/^(?:the reported (?:behavior|change)|this|it) (could|may|might)\s+/i,"$1 ")
      .replace(/^(?:(?:the|a|an|this|just|we should|we need|i think|i found|please|lets|it seems|ok so|i would like to|new)\b[ ,]+)+/i,"")
      .replace(/^(?:visible |proposed )?changes (?:support|include|cover) (?:the )?(?:sprint['’]s )?/i,"")
      .replace(/\s+(?:so (?:that )?|because |before |has (?:one |a )?|which |when |and (?:I |make|show|have|traced|we )).*$/i,"")
      .split(/[.!?]\s|,\s+(?:but|and|which)\b/)[0];
    const words=phrase.match(/[\p{L}\p{N}]+(?:['’.-][\p{L}\p{N}]+)*/gu)||[];
    if(!words.length||/^(?:are you doing it|now|ok|no|yes|get going|do it|continue|go ahead|deploy the fix|proceed)$/i.test(words.join(" ")))return clean(fallback);
    const pick=words.slice(0,7);
    if(words.length===1&&/^\w+(-\w+)*\.md$/i.test(pick[0]))return pick[0].slice(0,-3).replaceAll("-"," ")+(pick[0].split("-").length<3?" notes":"");
    while(pick.length>2&&(/^(a|an|the|to|with|for|by|that|and|can|or|in|from|of|on|we|as|is)$/i.test(pick.at(-1))||pick.join(" ").length>62))pick.pop();
    if(pick.length===2)pick.push("update");
    if(pick.length===1)pick.push("work","update");
    const name=pick.join(" ");
    return name[0].toUpperCase()+name.slice(1)+(pick.length<words.length||s.endsWith("…")||phrase.length<s.length&&s.length>=96?"…":"");
  }
  const heading=(value,fallback)=>'<span title="'+esc(clean(value))+'">'+esc(subject(value,fallback))+'</span>';
  function jobHeading(job){
    const plan=projectPlans(P[job.project]).find(x=>x.jobs?.includes(job.id));
    const generic=/^(?:team return from|conversation message from|independent reports returned|resumed this sprint|source paths approved)/i.test(job.task);
    const source=plan&&generic?plan.task:job.task;
    const fallback=plan?subject(plan.task):P[job.project].name+" work update";
    return heading(source,fallback);
  }
  const model=id=>String(id||"").replace(/^(Codex|Claude)\s*\/\s*/i,(_,p)=>p==="Claude"?"Claude ":"")
    .replace(/^gpt-(\d+(?:\.\d+)?)-(.+)$/i,(_,v,n)=>"GPT-"+v+" "+n[0].toUpperCase()+n.slice(1))
    .replace(/^claude-(\w+)-(\d+)-(\d+).*$/i,(_,n,v,d)=>"Claude "+n[0].toUpperCase()+n.slice(1)+" "+v+"."+d)
    .replace(/^qwen([\d.]+):?([\d]+b(?:-a\d+b)?)$/i,(_,v,n)=>"Qwen"+v+" "+n.toUpperCase());
  const when=value=>{
    const t=typeof value==="string"&&!/^\d+(\.\d+)?$/.test(value)?Date.parse(value)/1000:Number(value);
    return t?'<time datetime="'+new Date(t*1000).toISOString()+'" title="'+esc(new Date(t*1000).toLocaleString())+'">'+esc(elapsed(t))+'</time>':"";};
  const emptyCard=(label,description,action="")=>'<div class="ux-blank"><b>'+esc(label)+'</b><p>'+esc(description)+'</p>'+action+'</div>';
  const warning=label=>'<span class="ux-warning">'+esc(label)+'</span>';
  function serviceStatus(){
    const checks=Object.values(state.operations.services?.health||state.operations.health||{});
    const bad=checks.filter(x=>!x).length;
    return bad?warning(bad+" to check"):checks.length?"All "+checks.length+" running":"Waiting for status";
  }
  function attention(scope){
    const rows=[],add=(href,name,detail,count=1)=>rows.push({href,name,detail,count});
    for(const p of vals(P).filter(p=>p.status==="active"&&(!scope||scope.id===p.id))){
      for(const q of decision(p))add(decisionUrl(q),p.name,"Decision for "+lead(p));
      for(const x of summary(p).current){
        const stopped=attempt(x)==="Stopped";
        if(stopped||stage(x)==="Blocked")add(workDesk.url(x),subject(x.task),p.name+" · "+(stopped?"Last attempt stopped":"Blocked"));
      }
    }
    for(const [r,v] of Object.entries(state.talk.rooms)){
      if((!scope||scope.id===r.split(".")[1])&&v.failed&&!state.talk.trash?.[r]&&(r.split(".")[1]==="all"||P[r.split(".")[1]]?.status==="active"))
        add("#"+routeFor(r),[P[r.split(".")[1]]?.name,nameFor(r)].filter(Boolean).join(" · "),v.failed+" failed "+(v.failed===1?"reply":"replies"),v.failed);
    }
    if(scope)return rows;
    for(const h of state.machines||[]){
      for(const [name,status] of Object.entries(h.providers||{})){
        if(status!=="signed_out")continue;
        const users=agency().filter(a=>h.cli_agents.includes(a.id)&&a.usesProviders?.includes(name));
        if(users.length)add("#machines/providers",h.name+" · "+users.map(a=>a.name).join(", "),name+" sign-in required");
      }
    }
    for(const a of agency()){
      if(a.providerNotice)continue;
      const info=maestroNetwork.summary(a);
      if(info.warning)add("#team/"+a.id+"/overview",a.name,info.activity);
    }
    if(state.pendingFiles)add("#library/pending","Library",state.pendingFiles+" pending review",state.pendingFiles);
    const pending=leaderDesk.waiting();
    if(pending)add("#approvals","Approvals",pending+" pending",pending);
    const requests=window.maestroSession?.count()||0;
    if(requests)add("#approvals","Agent requests",requests+" pending",requests);
    return rows;
  }
  function attentionSummary(){
    const rows=attention(),n=rows.reduce((sum,r)=>sum+r.count,0);
    const badge=document.querySelector('#nav a[href="#home"] .ux-alert-count');
    if(badge){badge.hidden=!n;badge.textContent=String(n);badge.setAttribute("aria-label",n+" need you");}
    const list=document.querySelector("#ux-attention");
    if(list)window.livePatch(list,notices(rows));
  }
  function notices(rows){
    return rows.length?'<section class="ux-needs"><h3>Needs you · '+rows.reduce((n,r)=>n+r.count,0)+'</h3>'+rows.map(r=>'<a href="'+esc(r.href)+'">'+warning(r.detail)+'<span>'+esc(r.name)+'</span><b>Open ›</b></a>').join("")+'</section>':"";
  }
  const statusPill=(label,tone="grey")=>'<span class="work-status '+tone+'">'+esc(label)+'</span>';
  const switcher=(name,options,key,attribute)=>'<div class="ux-local" role="group" aria-label="'+esc(name)+'">'+options.map(([id,label])=>'<button type="button" '+attribute+'="'+esc(id)+'" aria-pressed="'+(key===id)+'">'+esc(label)+'</button>').join("")+'</div>';
  function listRow({key,title,source,status,owner,date,action=""}){
    return '<tr class="work-item" data-stable="item-'+esc(key)+'"><td>'+title+'</td><td><span class="work-source">'+esc(source)+'</span></td><td>'+status+'</td><td class="'+(owner==="Unassigned"?"dim":"")+'">'+esc(owner)+'</td><td>'+esc(date)+'</td><td>'+action+'</td></tr>';
  }
  const split=(list,detail,show)=>'<div class="ux-split" data-detail="'+!!show+'"><div class="ux-parts">'+list+'</div><div class="ux-content">'+detail+'</div></div>';
  const scanBar=(text,details)=>'<details class="ux-scan"><summary>'+text+'<span>Scan details</span></summary>'+details+'</details>';
  const lead = p => A[p.lead]?.name || "Leader";
  const routeFor = r => {
    const [kind,pid,k]=r.split(".");
    if(kind==="group") return "messages/group/"+k;
    if(kind==="dm") return "messages/"+k+"/"+pid;
    return pid+(k==="general"?"":"/conversation/"+k);
  };
  const nameFor = r => {
    const [kind,,id]=r.split(".");
    if(kind==="channel") return state.talk.topics?.[r]?.short_title || "General";
    if(kind==="group") return state.talk.groups?.[id]?.name || "Group";
    return A[id]?.name || state.specialists?.find(x=>x.id===id)?.name || "Chat";
  };
  const projectPlans = p => vals(state.operations.plans).filter(x=>x.project===p.id);
  const decisionUrl = q => "#"+q.room.split(".")[1]+"/conversation/"+q.room.split(".")[2]+"/focus/"+q.message;
  const decision = (p,r) => (state.talk.requests||[]).filter(q=>q.project===p.id &&
    q.author===p.lead && q.state==="open" && q.room.startsWith("channel."+p.id+".") &&
    (!r || q.room===r) && state.talk.signals?.[q.room]?.label==="Needs you").sort((a,b)=>b.at-a.at);

  function attempt(x) {
    const jobs=(x.jobs||[]).map(id=>state.jobs[id]).filter(Boolean);
    if(jobs.some(j=>j.state==="running"))return "Running";
    if(jobs.some(j=>j.state==="queued"))return "Queued";
    return jobs.at(-1)?.state==="attention"?"Stopped":"";
  }
  function needsJob(j){
    if(j.closed||j.resolved)return false;
    return !!P[j.project]&&summary(P[j.project]).current.some(x=>x.jobs?.at(-1)===j.id&&attempt(x)==="Stopped");
  }
  function stage(x) {
    if(x.state==="Completed") return x.disposition==="LIMITED"?"Completed with limitations":"Complete";
    if(["Backlog","Next sprint"].includes(x.state)) return x.state;
    if(x.stop_pending)return "Stop pending";
    if(x.stopped)return "Stopped";
    if(x.work_status)return x.work_status;
    if(x.state==="Reviewing")return "In review";
    if(["Attention","Blocked"].includes(x.state))return "Blocked";

    return x.state==="Active"?"In progress":x.state;
  }
  const workStatus=x=>attempt(x)==="Stopped"?warning("Last attempt stopped"):stage(x)==="Blocked"?warning(stage(x)):pill(stage(x));
  function summary(p) {
    const plans=projectPlans(p), asks=decision(p);
    const current=plans.filter(x=>!["Backlog","Next sprint","Completed"].includes(x.state));
    const latest = items=>items.sort((a,b)=>(b.updated||b.started||b.created)-(a.updated||a.started||a.created))[0];
    const board=state.operations.sprints?.[p.id], held=board && ["Stopped","Paused"].includes(board.state);
    const available=held?current.filter(x=>!x.sprint||x.sprint!==board.current):current;
    const hold=latest(available.filter(x=>stage(x)==="Blocked"));
    const running=latest(available.filter(x=>!x.stopped&&attempt(x)==="Running"));
    const item=hold||running||latest(available);
    const answering=Object.entries(state.talk.rooms).some(([r,v])=>r.startsWith("channel."+p.id+".")&&v.answering);
    const status=p.status==="archived"?"Archived":p.status==="paused"?"Paused":
      asks.length?"Needs you":hold?"Blocked":running||answering?"Working":item&&stage(item)==="In review"?"In review":"Active";
    return {plans,asks,item,status,current};
  }
  const assigned=(n)=>n+" assignment"+(n===1?"":"s");
  function projectRow(p) {
    const {plans,status}=summary(p), unread=talk.updates(p.id);
    const ss=state.operations.sprints?.[p.id];
    const at=Math.max(0,...Object.entries(state.talk.rooms).filter(([r])=>r.split(".")[1]===p.id).map(([,x])=>x.last||0));
    return '<a class="line project-row project-open" href="#'+esc(p.id)+'/overview">'+square("folder")+
      '<div class="grow"><h3 class="project-chat-title">'+esc(p.name)+(unread?' <span class="tc-count">'+unread+'</span>':"")+'</h3>'+
      '<small>'+esc(lead(p))+' leads'+(ss?.number?" · Sprint "+ss.number:"")+(at?" · "+when(at):"")+'</small></div>'+
      (["Blocked","Needs you"].includes(status)?warning(status):pill(status))+ico("chevron-right")+'</a>';
  }
  const row=(href,icon,label,sub,aside="")=>`<a class="ux-row" href="${esc(href)}">${ico(icon)}
    <div><b>${label}</b>${sub?"<small>"+sub+"</small>":""}</div>${aside}${ico("chevron-right")}</a>`;
  function projectWork(p) {
    const {plans,current}=summary(p), sprint=state.operations.sprints?.[p.id];
    const next=plans.filter(x=>x.state==="Next sprint").length;
    const list=current.map(x=>row(workDesk.url(x),"list-checks",heading(x.task),esc(lead(p)),workStatus(x))).join("");
    const finished=plans.filter(x=>x.state==="Completed").sort((a,b)=>(b.ended||b.created)-(a.ended||a.created))[0];
    return panel(sprint?.current?"Sprint "+sprint.number:"Work",
      (list||empty("No work in progress."))+
      (next?row("#"+p.id+"/assignments/next","list-checks","Next sprint",assigned(next)+" planned"):"")+
      (finished?row(workDesk.url(finished),"archive","Last completed",heading(finished.task)):""),
      `<a class="link" href="#${p.id}/assignments">Open work</a>`);
  }
  function overview(p) {
    const text=(label,value,open=false)=>value?`<details class="ux-prose" ${open?"open":""}><summary>${label}</summary>${maestroSettings.prose(value)}</details>`:"";
    const edit=p.status==="archived"?"":btn("edit","Edit brief","pencil","link",p.id);
    const who=p.team.map(id=>A[id]).filter(Boolean);
    const controls=p.status==="active"?'<button type="button" data-work="add">'+ico("plus")+'Add work</button>':"";
    return `<header class="ux-over"><h2>${esc(p.name)}</h2>${pill(summary(p).status)}<small>${esc(lead(p))} leads</small></header>${notices(attention(p))}<div class="ux-columns"><div>${projectWork(p)}
      ${panel("Project brief",`<div class="pad">${text("Objective",p.goal,true)}
      ${text("Team instructions",p.rules)}${text("Project notes",p.notes)}
      <details class="ux-prose"><summary>Project details</summary><p>${esc(p.repo||"No repository linked")}</p>
      <small>Project ID · ${esc(p.id)} · ${esc(p.priority||"Normal")} priority</small></details>
      <div class="actions">${btn("message","Leave note","message-square","",p.id)}${controls}</div></div>`,edit)}</div>
      <div>${panel("Project team",roster(who),`<a class="link" href="#${p.id}/team">Open team</a>`)}
      <div id="ux-architecture">${panel("Architecture",'<div class="pad">'+(p.repo?experience.compact(p):'No repository linked yet.')+'</div>','<a class="link" href="#'+p.id+'/architecture">Open map ›</a>')}</div>
      ${!maestroSettings.desktop()?(p.status!=="archived"?btn("archived","Archive project","archive","link",p.id):btn("active","Reopen project","play","",p.id)):""}</div></div>`;
  }

  function home() {
    const projects=vals(P).filter(p=>p.status!=="archived"), active=projects.filter(p=>p.status==="active");
    const rooms=Object.entries(state.talk.rooms).filter(([r,v])=>{
      const [kind,pid,k]=r.split(".");
      return !state.talk.trash?.[r] && (v.last||v.failed||v.unread) && (pid==="all"||P[pid]?.status==="active") &&
        (kind!=="group"||state.talk.groups[k]) && (kind!=="channel"||k==="general"||state.talk.topics?.[r]?.state!=="Completed");
    }).sort(([,a],[,b])=>Number(!!b.unread)-Number(!!a.unread)||b.last-a.last);
    const chats=rooms.map(([r,v])=>{
      const [kind,pid]=r.split(".");
      const info=[P[pid]?.name,kind!=="channel"?"Private":"",].filter(Boolean);
      return row("#"+routeFor(r),"message-square",esc(nameFor(r)),esc(info.join(" · "))+(v.last?" · "+when(v.last):"")+(v.failed?" "+warning(v.failed+" failed "+(v.failed===1?"reply":"replies")):""),v.unread?`<span class="tc-count">${Number(v.unread)}</span>`:"");
    });
    const work=active.flatMap(p=>summary(p).current.map(x=>row(workDesk.url(x),"list-checks",heading(x.task),
      esc(p.name)+" · "+esc(lead(p)),workStatus(x))));
    const leader=workspaceLeaders()[0];
    const begin=leader?row("#messages/"+leader.id+"/all","message-square","Message "+esc(leader.name),"Chat"):"";
    return title("Home","Pick up where you left off.",leader?btn("project","New project","plus"):btn("leader","Add Leader","user-plus","primary"))+
      '<div id="ux-attention"></div>'+
      `<div class="ux-columns"><div>${projects.length?panel("Projects",projects.map(projectRow).join(""),more("projects")):
        panel("Get started",empty(leader?"Create a project to share a goal with your team.":"Add a Leader to coordinate your first project."))}
      ${work.length?panel("Work",work.join("")):""}</div><div class="ux-secondary">
      ${panel("Recent chats",chats.slice(0,5).join("")||begin||empty("Your chats will appear here."),
        `<a href="#messages" class="link">View all</a>`)}
      ${panel("Workspace",row("#team","users","Workforce",agency().filter(online).length+" agents online")+
        row("#health","activity","System Health",serviceStatus())+
        row("#library","book-open","Library","Files, skills and components"))}</div></div>`;
  }

  const sections = {conversation:"Conversations",assignments:"Work",issues:"Work",files:"Files",overview:"Overview",
    roadmap:"Roadmap",team:"Team",deferred:"Deferred",architecture:"Architecture",settings:"Project settings"};
  const areas = {home:"Home",messages:"Chat",projects:"Projects",team:"Workforce",approvals:"Approvals",
    machines:"Machines",library:"Library",memory:"Handbook",activity:"Activity",health:"System Health",settings:"Settings"};
  const caption = {standards:"Standards",reviewmd:"Review guidance",leadership:"Leadership",work:"Work & reviews",
    chat:"Chat",models:"Models",guidance:"Handbook",writing:"Help with AI",handbook:"Handbook",
    access:"Source access",leader:"Leader rules",brief:"Brief & team",instructions:"Team instructions",
    receives:"What this agent gets",exceptions:"Work preferences",profile:"Role & memory",model:"Model & tools",
    machine:"Machine settings",usage:"Cloud usage",machines:"Machines & tools",report:"Settings report",lessons:"Guidance",
    goal:"Objective",notes:"Project notes",role:"Role",memory:"Memory",common:"Common standards",next:"Next sprint",now:"Current",history:"Done",backlog:"Backlog","leader-rules":"Leader rules"};
  const agency=()=>[...vals(A),...(state.specialists||[])];
  const friendly=k=>caption[k]||k?.[0]?.toUpperCase()+k?.slice(1).replaceAll("-"," ");
  const activeProject=()=>{
    const [k,id,pid]=path();
    if(Object.hasOwn(P,k))return P[k];
    if(k==="messages")return P[id==="group"?state.talk.groups[pid]?.project:pid];
  };
  // Only remember shared rooms. A private conversation must never become
  // the destination of a shared project link or a team message.
  const recentRoom=new Map();
  function conversation(p) {
    const r=recentRoom.get(p.id);
    const t=state.talk.topics?.[r];
    return r && t && !state.talk.trash?.[r] && t.state!=="Completed" ? "#"+routeFor(r) : "#"+p.id;
  }
  const navTo=(p,k)=>k==="conversation"?conversation(p):"#"+p.id+"/"+k;
  const branch=(p,k)=>k!=="issues";
  function trail(current) {
    const [k,sub,tab,section]=path();
    const p=activeProject(),agent=agency().find(a=>a.id===(k==="team"?sub:k));
    const items=[];
    const add=(title,href)=>items.push([title,href]);
    if(p) {
      add("Projects","#projects");
      add(p.name,"#"+p.id+"/overview");
      if(k==="messages") add("Conversations");
      else if(sub&&sub!=="conversation") {
        add(sections[sub]||"Chat",navTo(p,sub==="issues"?"assignments":sub));
        if((sub==="settings"||sub==="assignments")&&caption[tab])add(caption[tab]);
      }
    } else if(agent) {
      add("Workforce","#team");
      add(agent.name,"#team/"+agent.id+"/overview");
      if(tab&&tab!=="overview")add(friendly(tab),"#team/"+agent.id+"/"+tab);
      if(tab==="settings"&&caption[section])add(section==="receives"?"What "+agent.name+" gets":caption[section]);
    } else {
      add(areas[current]||pages[current]?.[0]||"Home","#"+current);
      if(current==="machines"&&tab==="runtime")add((state.machines||[]).find(h=>h.id===sub)?.name||"Runtime settings");
      if(sub&&["settings","approvals","health"].includes(current))add(friendly(sub));
      if(current==="library"&&sub)add(["experience","skills","components","pending"].includes(sub)?friendly(sub):"File");
      if(current==="messages")add("Private");
    }
    document.title=items.map(([t])=>t).reverse().join(" · ")+" · Maestro";
    return items.map(([text,href],i)=>href&&i<items.length-1?
      `<a href="${esc(href)}">${esc(text)}</a>`:`<b>${esc(text)}</b>`).join(ico("chevron-right"));
  }
  function destinations(){
    const p=activeProject();
    const entries=[];
    const add=(label,meta,url,icon)=>entries.push({label,meta,url,icon});
    const desktop=maestroSettings.desktop();
    if(p) for(const [k,name] of Object.entries(sections)){
      if(branch(p,k)&&(desktop||k!=="settings"))add(name,p.name,navTo(p,k),"folder");
    }
    for(const pr of vals(P))add(pr.name,pr.status==="archived"?"Archived project":"Project","#"+pr.id+"/overview","folder-kanban");
    for(const a of agency())add(a.name,a.role,"#team/"+a.id+"/overview","users");
    for(const [k,label] of Object.entries(areas))if(k!=="memory"&&(desktop||k!=="settings"))add(label,"Workspace","#"+k,pages[k][1]);
    for(const [key,label] of Object.entries(caption)){
      if(desktop&&["standards","reviewmd","leadership","work","models","source","guidance","writing","chat"].includes(key))
        add(label,"Workspace settings","#settings/"+key,"layers");
    }
    for(const k of ["skills","components","experience"])add(friendly(k),"Library","#library/"+k,"book-open");
    for(const k of ["usage",...(desktop?["report"]:[])])add(caption[k],"System Health","#health/"+k,"activity");
    for(const h of state.machines||[]) {
      if(desktop&&h.tools?.length&&maestroNetwork.availableCLIs(h).length)
        add(h.name,"Runtime settings",maestroNetwork.cliLink(h),"plug");
    }
    for(const [r,t] of Object.entries(state.talk.topics||{})){
      const pr=P[r.split(".")[1]];
      if(pr&&t.title&&!state.talk.trash?.[r])add(t.short_title||t.title,pr.name+" · "+(t.state==="Completed"?"Closed conversation":"Conversation"),"#"+routeFor(r),"message-square");
    }
    for(const x of vals(state.operations.plans))if(P[x.project])add(subject(x.task),P[x.project].name+" · "+stage(x),workDesk.url(x),"list-checks");
    for(const item of entries)item.group=({"folder-kanban":"Projects",folder:"Projects",users:"Agents","message-square":"Chats","list-checks":"Work"})[item.icon]||"Settings & tools";
    return [...new Map(entries.map(x=>[x.url,x])).values()];
  }
  function openJump() {
    if(document.querySelector("dialog[open]")||!state)return;
    const box=document.createElement("dialog");
    box.className="ux-jump";
    box.setAttribute("aria-label","Jump to");
    box.innerHTML=`<div class="ux-query"><input type="search" aria-label="Jump to" placeholder="Find a project, agent, conversation or setting" autofocus autocomplete="off"><button type="button" aria-label="Close">${ico("x")}</button></div><div class="ux-results"></div><small id="ux-count" role="status"></small>`;
    document.body.append(box);
    const input=box.querySelector("input"),list=box.querySelector(".ux-results");
    const options=destinations();
    function filter(){
      const words=input.value.toLowerCase().trim().split(/\s+/);
      const matches=options.filter(({label,meta})=>words.every(w=>(label+" "+meta).toLowerCase().includes(w)));
      const recent=recentPages.map(url=>matches.find(x=>x.url===url)).filter(Boolean);
      const group=(name,items)=>items.length?'<h3>'+name+'</h3>'+items.map(({label,meta,url,icon})=>row(url,icon,short(label,80),esc(meta))).join(""):"";
      list.innerHTML=group("Recent",recent)+["Projects","Agents","Chats","Work","Settings & tools"].map(name=>
        group(name,matches.filter(x=>x.group===name&&!recent.includes(x)))).join("")||empty("No results. Try a project name, agent or page.");
      list.scrollTop=0;
      box.querySelector("#ux-count").textContent=matches.length+" destinations · ↑ ↓ to move · Enter to open";
    }
    input.oninput=filter;
    box.onclick=e=>{if(e.target.closest("a,button"))box.close();};
    box.onkeydown=e=>{
      const links=[...list.querySelectorAll("a")];
      if(e.target===input&&e.key==="Enter"){e.preventDefault();links[0]?.click();return;}
      if(!["ArrowUp","ArrowDown"].includes(e.key))return;
      e.preventDefault();
      const index=links.indexOf(e.target)+(e.key==="ArrowDown"?1:-1);
      (index===-2?links.at(-1):links[index]||input)?.focus();
    };
    box.onclose=()=>box.remove();
    filter();box.showModal();
  }
  document.addEventListener("keydown",e=>{
    if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==="k"&&!e.isComposing&&!document.querySelector("dialog[open]")){
      e.preventDefault();openJump();
    }
  });

  function sync(current) {
    const doc=document.documentElement;
    doc.classList.toggle("ux-hide-tools",!state.operations?.show_tools);
    if(!doc.classList.contains("ux-ready")){
      doc.classList.add("ux-ready");
      const header=$("main > header");
      header.insertAdjacentHTML("afterbegin",`<button id="ux-expand" aria-label="Toggle workspace navigation rail" aria-controls="nav" type="button" title="Toggle workspace navigation rail">${ico("panels-top-left")}</button>`);
      $("#crumb").insertAdjacentHTML("afterend",`<button id="ux-open" type="button" aria-haspopup="dialog">Jump to… <kbd>Ctrl K</kbd></button>`);
      $("#ux-open").onclick=openJump;
      const expand=wide=>{
        doc.classList.toggle("ux-wide",wide);
        $("#ux-expand").setAttribute("aria-expanded",String(wide));
      };
      expand(false);
      try{expand(localStorage.getItem("maestro.nav")==="wide");}catch{}
      $("#ux-expand").onclick=()=>{
        expand(!doc.classList.contains("ux-wide"));
        try{localStorage.setItem("maestro.nav",doc.classList.contains("ux-wide")?"wide":"compact");}catch{}
      };
      $("#nav").setAttribute("aria-label","Workspace");
      const brand=$(".brand");
      brand.setAttribute("aria-label","Maestro home");
      brand.title="Maestro home";
      const label=document.createElement("span");
      label.textContent=brand.textContent.trim();
      brand.replaceChildren(brand.querySelector("svg"),label);
      $("#connection").setAttribute("role","status");
      $("#view").setAttribute("tabindex","-1");
      document.body.insertAdjacentHTML("afterbegin",'<a href="#view" class="ux-skip">Skip to content</a>');
      $(".ux-skip").onclick=e=>{e.preventDefault();view.focus({preventScroll:true});};
    }
    attentionSummary();
    $("#ux-expand").innerHTML=ico("layout-dashboard");
    const theme=document.querySelector("main>header button:last-child");
    if(theme&&!theme.textContent.trim()&&!theme.getAttribute("aria-label"))theme.setAttribute("aria-label","Switch light or dark theme");
    const crumbs=trail(current);
    if($("#crumb").innerHTML!==crumbs)$("#crumb").innerHTML=crumbs;
    const more=$("#wf-more");
    if(more?.querySelector('a[aria-current="page"]')&&doc.classList.contains("ux-wide"))more.open=true;
    const project=activeProject();
    const room=window.talk.currentRoom();
    if(project&&$(".tc-shell")&&room?.startsWith("channel."+project.id+"."))recentRoom.set(project.id,room);
    if(project&&path()[0]==="messages"){
      const a=$('#nav a.active');
      a?.removeAttribute("aria-current");a?.classList.remove("active");
      const projectLink=$('#nav a[href="#projects"]');
      projectLink.classList.add("active");projectLink.setAttribute("aria-current","page");
    }
    const scope=project?"project":current;
    doc.dataset.area=scope;
    const q=$(".wk-project [aria-current],.wf-tabs [aria-current],.tc-tabs .selected");
    if(q&&q.parentElement.clientWidth<q.parentElement.scrollWidth&&location.hash!==lastPage){
      const strip=q.parentElement;
      strip.scrollLeft=q.offsetLeft-strip.offsetLeft-16;
    }
    if(lastPage!==location.hash)recentPages=[location.hash,...recentPages.filter(x=>x!==location.hash)].slice(0,6);
    lastPage=location.hash;
  }
  let lastPage,recentPages=[];
  const menus="details.ds-picker,details.ux-switch,details.ux-tools,details.v2-tools,details#ds-options,details.read-wide,details.ux-issue";
  function dismiss(except){
    for(const el of document.querySelectorAll(menus))if(el.open&&!el.contains(except))el.open=false;
  }
  function position(el){
    const panel=el.querySelector(":scope > .ux-fly");
    if(!panel||!el.open)return;
    const b=el.querySelector("summary").getBoundingClientRect();
    panel.style.left=Math.max(8,Math.min(innerWidth-panel.offsetWidth-12,b.left))+"px";
    panel.style.top=Math.max(8,Math.min(innerHeight-panel.offsetHeight-10,b.bottom+6))+"px";
  }
  document.addEventListener("click",e=>{
    const el=e.target.closest(menus);
    dismiss(el);
    if(el&&e.target.closest("button,a")&&!e.target.closest("summary"))el.open=false;
  },true);
  document.addEventListener("toggle",e=>{
    if(e.target.matches(menus)&&e.target.open){dismiss(e.target);position(e.target);}
  },true);
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"){
      const el=[...document.querySelectorAll(menus)].find(x=>x.open);
      if(el){dismiss();el.querySelector("summary").focus({preventScroll:true});e.stopImmediatePropagation();}
      hideTip();
    }
  },true);
  window.addEventListener("hashchange",()=>{dismiss();hideTip();});
  window.addEventListener("resize",()=>dismiss());
  let tip,timer,anchor;
  function hideTip(){
    clearTimeout(timer);tip?.remove();tip=null;anchor=null;
  }
  function showTip(e){
    const target=e.target.closest?.("button,summary,a,[role=button]");
    if(!target||target===anchor)return;
    hideTip();
    // Use a single tooltip owner. The browser handles native titles.
    if(target.title)return;
    const label=target.dataset.uxTip||target.getAttribute("aria-label");
    if(!label||target.textContent.trim().length>3&&!target.dataset.uxTip)return;
    anchor=target;
    timer=setTimeout(()=>{
      if(!target.isConnected)return;
      tip=document.createElement("div");tip.className="ux-tip";tip.role="tooltip";tip.textContent=label;
      (target.closest("dialog")||document.body).append(tip);
      const b=target.getBoundingClientRect();
      tip.style.left=Math.max(8,Math.min(innerWidth-tip.offsetWidth-8,b.x+(b.width-tip.offsetWidth)/2))+"px";
      tip.style.top=(b.bottom+tip.offsetHeight+12>innerHeight?b.top-tip.offsetHeight-7:b.bottom+7)+"px";
    },360);
  }
  document.addEventListener("pointerover",showTip);
  document.addEventListener("focusin",showTip);
  document.addEventListener("pointerout",e=>{if(anchor&&!anchor.contains(e.relatedTarget))hideTip()});
  for(const name of ["focusout","pointerdown","scroll"])document.addEventListener(name,hideTip,true);

  function dialog(name,submit) {
    const heading=modal.querySelector("h2");
    heading.id="ux-form-title";
    modal.setAttribute("aria-labelledby",heading.id);
    const form=modal.querySelector("form");
    const help={
      "New project":"Name the outcome and choose a Leader. You can refine the brief and team in project settings.",
      "Add agent":"Choose a role and how this agent will run. To use a registered machine, choose Add developer in Workforce.",
      "Add developer":"Choose a machine and a model it can run, then describe what this developer owns.",
      "Invite a machine":"Choose the access this device needs. You’ll receive an invitation to use on that device.",
      "Record decision":"Save the choice and why it matters. The project team can refer back to it.",
      "New conversation":"Give the discussion a specific goal so related replies stay together.",
      "New issue":"Review the issue with the Leader before it goes to GitHub.",
      "New group":"Only the people you select can see this conversation.",
      "Add work":"Describe the outcome. Choose when to start and where the team should reply.",
      "Propose milestone":"Describe the result that would mark progress toward the project goal.",
      "Component ownership":"Choose who maintains this component and the source it covers."
    };
    if(submit&&help[name])form.insertAdjacentHTML("afterbegin",`<p class="ux-help">${esc(help[name])}</p>`);
    const err=form.querySelector("#err");
    if(err)form.addEventListener("input",()=>{err.textContent="";});
  }
  document.addEventListener("click",event=>{
    const open=$(".read-wide[open],#ds-options[open]");
    if(open&&(!open.contains(event.target)||event.target.closest("button,a")))open.open=false;
  });
  document.addEventListener("keydown",event=>{
    if(event.key!=="Escape"||document.querySelector("dialog[open]"))return;
    const open=$(".read-wide[open],#ds-options[open]");
    if(open){open.open=false;open.querySelector("summary").focus();}
  });
  return {statusPill,switcher,listRow,split,scanBar,jobHeading,needsJob,emptyCard,attentionSummary,clean,subject,heading,model,warning,when,home,projectRow,overview,sync,conversation,dialog,summary,stage,attempt,decision,routeFor,openJump};
})();
