// Shared views of the existing workspace. No workflow or agent state lives here.
window.workspaceUX = (() => {
  const path = () => location.hash.slice(1).split("/");
  const short = (text, limit=125) => {
    const line = String(text||"").replace(/\s+/g," ").trim();
    return esc(line.length > limit ? line.slice(0,limit).trimEnd()+"…" : line);
  };
  const lead = p => A[p.lead]?.name || "Leader";
  const routeFor = r => {
    const [kind,pid,k]=r.split(".");
    if(kind==="group") return "messages/group/"+k;
    if(kind==="dm") return "messages/"+k+"/"+pid;
    return pid+(k==="general"?"":"/conversation/"+k);
  };
  const nameFor = r => {
    const [kind,,id]=r.split(".");
    if(kind==="channel") return state.talk.topics?.[r]?.title || "General";
    if(kind==="group") return state.talk.groups?.[id]?.name || "Group";
    return A[id]?.name || state.specialists?.find(x=>x.id===id)?.name || "Private chat";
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
  function stage(x) {
    if(x.state==="Completed") return x.disposition==="LIMITED"?"Completed with limitations":"Complete";
    if(["Backlog","Next sprint"].includes(x.state)) return x.state;
    const step=attempt(x);
    if(step==="Running")return "Working";
    if(x.state==="Reviewing")return "In review";
    if(["Attention","Blocked"].includes(x.state))return "Blocked";
    if(step==="Queued")return "Queued";
    if(step==="Stopped" && x.state==="Active")return "Blocked";
    return x.state==="Active"?"In progress":x.state;
  }
  function summary(p) {
    const plans=projectPlans(p), asks=decision(p);
    const current=plans.filter(x=>!["Backlog","Next sprint","Completed"].includes(x.state));
    const latest = items=>items.sort((a,b)=>(b.updated||b.started||b.created)-(a.updated||a.started||a.created))[0];
    const hold=latest(current.filter(x=>stage(x)==="Blocked"));
    const running=latest(current.filter(x=>stage(x)==="Working"));
    const item=hold||running||latest(current);
    const answering=Object.entries(state.talk.rooms).some(([r,v])=>r.startsWith("channel."+p.id+".")&&v.answering);
    const status=p.status==="archived"?"Archived":p.status==="paused"?"Paused":
      asks.length?"Needs you":hold?"Blocked":running||answering?"Working":"Active";
    return {plans,asks,item,status,current};
  }
  const assigned=(n)=>n+" assignment"+(n===1?"":"s");
  function projectRow(p) {
    const {plans,asks,item,status}=summary(p), n=vals(P).indexOf(p)%5;
    const unread=window.talk.updates(p.id);
    const due=(state.talk.deferred||[]).filter(x=>x.project===p.id&&x.attention).length;
    const target=status==="Needs you"?decisionUrl(asks[0]):item&&p.status==="active"?workDesk.url(item):"";
    const detail=status==="Active"&&item?" · "+esc(stage(item)):"";
    const tag=window.talk.statusBadge({label:status});
    const action=target?`<a class="project-question" href="${esc(target)}" aria-label="${esc(status)} · ${status==="Needs you"?"Open the question from "+esc(lead(p)):"Open work for "+esc(p.name)}">${tag}${ico("chevron-right")}</a>`:tag;
    return `<div class="line project-row" data-stable="project-${esc(p.id)}">
      <a class="project-open" href="#${esc(p.id)}">${square(["layers","timer","panels-top-left","box","orbit"][n],n)}
        <div class="grow"><h3 class="project-chat-title"><span>${esc(p.name)}</span>
        ${unread?`<span class="tc-count" aria-label="${unread} unread messages">${unread}</span>`:""}</h3>
        <small>${esc(lead(p))} leads · ${assigned(plans.length)}${detail}</small></div></a>
      ${due?`<a class="link" href="#${p.id}/deferred">${due} due</a>`:""}${action}
      ${asks.length>1?`<button type="button" class="link" data-talk="read-requests" data-value="${p.id}" aria-label="Review all requests">+${asks.length-1}</button>`:""}</div>`;
  }
  const row=(href,icon,label,sub,aside="")=>`<a class="ux-row" href="${esc(href)}">${ico(icon)}
    <div><b>${label}</b>${sub?"<small>"+sub+"</small>":""}</div>${aside}${ico("chevron-right")}</a>`;
  function projectWork(p) {
    const {plans,current}=summary(p), sprint=state.operations.sprints?.[p.id];
    const next=plans.filter(x=>x.state==="Next sprint").length;
    const list=current.map(x=>row(workDesk.url(x),"layers",short(x.task),esc(lead(p))+" · "+esc(stage(x))+
      (attempt(x)==="Stopped"?" · Last attempt stopped":""))).join("");
    const finished=plans.filter(x=>x.state==="Completed").sort((a,b)=>(b.ended||b.created)-(a.ended||a.created))[0];
    return panel(sprint?.current?"Sprint "+sprint.number:"Current work",
      (list||empty("No work in progress."))+
      (next?row("#"+p.id+"/assignments/next","list-checks","Next sprint",assigned(next)+" planned"):"")+
      (finished?row(workDesk.url(finished),"archive","Last completed",short(finished.task)):""),
      `<a class="link" href="#${p.id}/assignments">Open work</a>`);
  }
  function overview(p) {
    const text=(label,value,open=false)=>value?`<details class="ux-prose" ${open?"open":""}><summary>${label}</summary>${maestroSettings.prose(value)}</details>`:"";
    const edit=p.status==="archived"?"":btn("edit","Edit brief","pencil","link",p.id);
    const who=p.team.map(id=>A[id]).filter(Boolean);
    const controls=p.status==="active"?'<button type="button" data-work="add">'+ico("plus")+'Add work</button>':"";
    return `<div class="ux-columns"><div>${projectWork(p)}
      ${panel("Project brief",`<div class="pad">${text("Objective",p.goal,true)}
      ${text("Team instructions",p.rules)}${text("Project notes",p.notes)}
      <details class="ux-prose"><summary>Project details</summary><p>${esc(p.repo||"No repository linked")}</p>
      <small>Project ID · ${esc(p.id)} · ${esc(p.priority||"Normal")} priority</small></details>
      <div class="actions">${btn("message","Leave note","message-square","",p.id)}${controls}</div></div>`,edit)}</div>
      <div>${panel("Project team",roster(who),`<a class="link" href="#${p.id}/team">Open team</a>`)}
      ${p.status!=="archived"?btn("archived","Archive project","archive","link",p.id):btn("active","Reopen project","play","",p.id)}</div></div>`;
  }

  function home() {
    const projects=vals(P).filter(p=>p.status!=="archived"), active=projects.filter(p=>p.status==="active");
    const asks=active.flatMap(p=>decision(p).map(q=>row(decisionUrl(q),"message-square",
      esc(lead(p))+" · "+esc(p.name),short(q.text||"Open the question in "+nameFor(q.room)))));
    const reviews=leaderDesk.pending();
    const milestones=active.filter(p=>state.talk.plans[p.id]?.some(x=>x.status==="Proposed"));
    const reviewLinks=(reviews?row("#approvals","list-checks","Approvals",reviews+" pending"):"")+
      milestones.map(p=>row("#"+p.id+"/roadmap","layers",esc(p.name),"Review proposed milestones")).join("");
    const rooms=Object.entries(state.talk.rooms).filter(([r,v])=>{
      const [kind,pid,k]=r.split(".");
      return !state.talk.trash?.[r] && (v.last||v.failed||v.unread) && (pid==="all"||P[pid]?.status==="active") &&
        (kind!=="group"||state.talk.groups[k]) && (kind!=="channel"||k==="general"||state.talk.topics?.[r]?.state!=="Completed");
    }).sort(([,a],[,b])=>Number(!!b.unread)-Number(!!a.unread)||b.last-a.last);
    const chats=rooms.map(([r,v])=>{
      const [kind,pid]=r.split(".");
      const info=[P[pid]?.name,kind!=="channel"?"Private":"",v.failed?v.failed+" failed "+(v.failed===1?"reply":"replies"):"",v.last?elapsed(v.last):""].filter(Boolean);
      return row("#"+routeFor(r),"message-square",esc(nameFor(r)),esc(info.join(" · ")),v.unread?`<span class="tc-count">${Number(v.unread)}</span>`:"");
    });
    const work=active.flatMap(p=>summary(p).current.map(x=>row(workDesk.url(x),"layers",short(x.task,108),
      esc(p.name)+" · "+esc(stage(x))+" · "+esc(lead(p))+(attempt(x)==="Stopped"?" · Last attempt stopped":""))));
    const leader=workspaceLeaders()[0];
    const begin=leader?row("#messages/"+leader.id+"/all","message-square","Message "+esc(leader.name),"Private chat"):"";
    return title("Home","Pick up where you left off.",leader?btn("project","New project","plus","primary"):btn("leader","Add Leader","user-plus","primary"))+
      (asks.length?panel("Needs you",asks.join("")):"")+
      `<div class="ux-columns"><div>${projects.length?panel("Projects",projects.map(projectRow).join(""),more("projects")):
        panel("Get started",empty(leader?"Create a project to share a goal with your team.":"Add a Leader to coordinate your first project."))}
      ${work.length?panel("Current work",work.join("")):""}</div><div>
      ${reviewLinks?panel("Ready to review",reviewLinks):""}
      ${panel("Recent conversations",chats.slice(0,5).join("")||begin||empty("Your chats will appear here."),
        `<a href="#messages" class="link">Chat</a>`)}
      ${panel("Workspace",row("#team","users","Workforce",vals(A).filter(a=>a.enabled&&online(a)).length+" team agents online")+
        row("#health","activity","System Health","Workforce Server "+esc(state.operations?.version||""))+
        row("#library","book-open","Library","Files, skills and components"))}</div></div>`;
  }

  const sections = {conversation:"Conversations",assignments:"Work",issues:"Issues",files:"Files",overview:"Overview",
    roadmap:"Roadmap",team:"Team",decisions:"Decisions",deferred:"Deferred",architecture:"Architecture",settings:"Settings"};
  const areas = {home:"Home",messages:"Chat",projects:"Projects",team:"Workforce",approvals:"Approvals",
    machines:"Machines",library:"Library",memory:"Handbook",activity:"Activity",health:"System Health",settings:"Settings"};
  const caption = {standards:"Standards",reviewmd:"Review guidance",leadership:"Leadership",work:"Work & reviews",
    models:"Models",source:"Source checks",guidance:"Written guidance",writing:"Help with AI",handbook:"Workspace handbook",
    access:"Source access",leader:"Leader Rules",brief:"Brief & team",instructions:"Team instructions",
    receives:"What this agent gets",exceptions:"Work preferences",profile:"Role & memory",model:"Model & tools",
    machine:"Machine settings",usage:"Cloud usage",machines:"Machines & tools",report:"Settings report",lessons:"Guidance",
    goal:"Objective",notes:"Project notes",role:"Role",memory:"Memory",common:"Common standards",next:"Next sprint",now:"Current",history:"History",backlog:"Backlog","leader-rules":"Leader Rules"};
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
  const branch=(p,k)=>k!=="issues"||githubDesk.repoOf(p);
  function trail(current) {
    const [k,sub,tab,section]=path();
    const p=activeProject(),agent=agency().find(a=>a.id===(k==="team"?sub:k));
    const items=[];
    const add=(title,href)=>items.push([title,href]);
    if(p) {
      add("Projects","#projects");
      add(p.name,"#"+p.id);
      if(k==="messages") add("Private chat");
      else if(sub&&sub!=="conversation") {
        add(sections[sub]||"Conversations",navTo(p,sub));
        if((sub==="settings"||sub==="assignments")&&caption[tab])add(caption[tab]);
      }
    } else if(agent) {
      add("Workforce","#team");
      add(agent.name,"#team/"+agent.id+"/overview");
      if(tab&&tab!=="overview")add(friendly(tab),"#team/"+agent.id+"/"+tab);
      if(tab==="settings"&&caption[section])add(caption[section]);
    } else {
      add(areas[current]||pages[current]?.[0]||"Home","#"+current);
      if(current==="machines"&&tab==="runtime")add((state.machines||[]).find(h=>h.id===sub)?.name||"Runtime settings");
      if(sub&&["settings","approvals","health"].includes(current))add(friendly(sub));
      if(current==="library"&&sub)add(["experience","skills","components"].includes(sub)?friendly(sub):"File");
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
    for(const pr of vals(P))add(pr.name,pr.status==="archived"?"Archived project":"Project","#"+pr.id,"folder-kanban");
    for(const a of agency())add(a.name,a.role,"#team/"+a.id+"/overview","users");
    for(const [k,label] of Object.entries(areas))if(desktop||!["settings","memory"].includes(k))add(label,"Workspace","#"+k,pages[k][1]);
    for(const [key,label] of Object.entries(caption)){
      if(desktop&&["standards","reviewmd","leadership","work","models","source","guidance","writing","handbook"].includes(key))
        add(label,"Workspace settings","#settings/"+key,"layers");
    }
    for(const k of ["skills","components","experience"])add(friendly(k),"Library","#library/"+k,"book-open");
    for(const k of ["machines","usage",...(desktop?["report"]:[])])add(caption[k],"System Health","#health/"+k,"activity");
    for(const h of state.machines||[]) {
      if(desktop&&h.tools?.length&&maestroNetwork.availableCLIs(h).length)
        add(h.name,"Runtime settings",maestroNetwork.cliLink(h),"plug");
    }
    for(const [r,t] of Object.entries(state.talk.topics||{})){
      const pr=P[r.split(".")[1]];
      if(pr&&t.title&&!state.talk.trash?.[r])add(t.title,pr.name+" · "+(t.state==="Completed"?"Closed conversation":"Conversation"),"#"+routeFor(r),"message-square");
    }
    for(const x of vals(state.operations.plans))if(P[x.project])add(x.task,P[x.project].name+" · "+stage(x),workDesk.url(x),"list-checks");
    return entries;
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
      list.innerHTML=matches.map(({label,meta,url,icon})=>row(url,icon,short(label,80),esc(meta))).join("")||empty("No results. Try a project name, agent or page.");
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
    lastPage=location.hash;
  }
  let lastPage;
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
  return {home,projectRow,overview,sync,conversation,dialog,summary,stage,attempt,decision,routeFor,openJump};
})();
