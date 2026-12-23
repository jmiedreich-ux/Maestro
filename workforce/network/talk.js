window.talk = (() => {
  const request = window.maestroNetwork.request;
  let room = "",
    projectId = "",
    thread = "",
    history = [], kept = [],
    more = false,
    messageTotal = 0,
    revision = "",
    generation = 0,
    watch,
    focus,
    loaded = false;
  const drafts = new Map(),
    outgoing = new Map(), sending = new Set();
  const data = () => state.talk;
  const info = (r) => data().rooms[r] || {};
  const parts = () => location.hash.slice(1).split("/");
  const dm = (a, p = "all") => "dm." + p + "." + a;
  const channel = (p, c) => "channel." + p.id + "." + c;
  const groupList=()=>Object.values(data().groups||{});
  const filters=new Map();
  const members=()=>filters.get(room)||[];
  const filterButton=()=>action("filterAgents", members().length?"Filter ("+members().length+")":"All agents");
  const groupLinks=()=>groupList().filter(g=>g.project==="all").map(g=>link("messages/group/"+g.id,esc(g.name)+badge("group."+g.project+"."+g.id),parts()[2]===g.id)).join("");
  const agentName = (id) =>
    id === "captain" ? state.owner : id==="reviewer"?"Reviewer":person(id)?.name || "Former member";
  const stamp = (t) =>
    new Date(t * 1000).toLocaleTimeString([], {
      hour: "numeric",
      minute: "2-digit",
    });
  const day = (t) =>
    new Date(t * 1000).toLocaleDateString([], {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  const action = (op, label, id = "", cls = "link") =>
    `<button type="button" class="${cls}" data-talk="${op}" data-value="${esc(id)}">${label}</button>`;
  const link = (hash, label, active = false) =>
    `<a href="#${esc(hash)}" class="${active ? "selected" : ""}">${label}</a>`;
  const count = (n) => (n ? '<span class="tc-count">' + n + "</span>" : "");
  let restorePlace;
  const showingAll=r=>!!shelf?.teamMessages?.[r];
  const reading=window.conversationReading({
    action,agentName,showingAll,getRoom:()=>room,
    invalidate(){revision="";},
    toggleAll(r){snapshot();(shelf.teamMessages??={})[r]=!showingAll(r);persist();drawLog()},
    savePlace(){
      snapshot();
      return {hash:location.hash,room,thread,filter:members(),position:positions.get(key()),
        folds:Array.from(document.querySelectorAll("#tc-log details[open][data-stable]"),el=>el.dataset.stable)};
    },
    jumpTo(r,id,parent,previous){
      snapshot();const [kind,pid,k]=r.split(".");
      if(previous)restorePlace=previous;
      const hash=previous?.hash||"#"+(kind==="channel"?destination(pid,k):kind==="group"?"messages/group/"+k:"messages/"+k+"/"+pid);
      if(id){jump={room:r,id,parent:parent||""};filters.delete(r)}
      revision="";if(location.hash===hash)paint();else location.hash=hash;
    }
  });
  function requestActions(m){
    const q=m.request;
    if(!q)return "";
    if(q.state==="earlier")return "";
    if(q.state!=="open")return "<small>"+({superseded:"Updated below",closed:"Closed without action",answered:"Answered",withdrawn:"Withdrawn"}[q.state]||"")+"</small>";
    const choices=m.v2_question&&Array.isArray(m.options)?m.options.map((option,i)=>
      action("answerChoice",esc(option),m.id+"."+q.version+"."+i)).join(""):"";
    const respond=m.v2_question?
      action("answerChoice",choices?"Other answer":"Answer",m.id+"."+q.version,"primary")+
      action("reply","Ask for clarification",m.id,"link"):
      action("reply","Reply to "+esc(agentName(m.author)),m.id,"primary");
    return '<div class="request-commands">'+choices+respond+
      action("defer","Remind me",m.id,"link")+reading.cmd("close","Close without action",m.id,"link")+'</div>';
  }
  function projectControls(p){
    if(!p)return P[room.split(".")[1]]?reading.cmd("read","Mark project as read","project"):reading.cmd("read","Mark outside chats as read","private");
    const asks=(data().requests||[]).filter(q=>q.project===p.id&&q.room!==room);
    return reading.cmd("fresh","Summarize project","project")+reading.cmd("read","Mark project as read","project")+
      (asks.length?reading.cmd("requests",asks.some(q=>q.state==="open")?"Review requests":"Earlier requests",p.id):"");
  }
  const badge = (r) => count(info(r).unread);
  const updates=pid=>Object.entries(data()?.rooms||{}).reduce((n,[r,v])=>
    n+(r.split(".")[1]===pid&&!data().trash?.[r]?v.unread||0:0),0);
  const projectLabel=p=>p.name+(updates(p.id)?" · "+updates(p.id)+" new":"");
  function linked(r){
    const rank=x=>x.state==="Completed"?3:x.state==="Backlog"?2:x.state==="Next sprint"?1:0;
    return Object.values(state.operations?.plans||{}).filter(x=>x.room===r||!x.room&&x.origin_room===r)
      .sort((a,b)=>rank(a)-rank(b)||b.created-a.created)[0];
  }
  const cue=r=>data().signals?.[r];
  function projectCue(pid){
    const order={"Needs you":0,Completed:1,Working:2,Closed:3};
    return Object.entries(data().signals||{}).filter(([r,v])=>v.project===pid)
      .sort(([,a],[,b])=>order[a.label]-order[b.label]||b.at-a.at)[0];
  }
  function statusBadge(v){
    return v?'<span class="outcome-tag" data-status="'+esc(v.label)+'">'+esc(v.label)+'</span>':"";
  }
  function chatPath(r){
    const [,pid,k]=r.split("."),v=cue(r);
    return v?.id&&v.label!=="Closed"?pid+"/conversation/"+k+"/focus/"+v.id:destination(pid,k);
  }
  function workLabel(r){
    const v=cue(r), x=linked(r), p=P[r.split(".")[1]];
    if(!p||!r.startsWith("channel."))return "";
    if(v?.label==="Needs you")return "Needs you · "+agentName(p.lead);
    if(v&&["Closed","Completed"].includes(v.label))return v.label;
    if(!x)return "";
    if(["Next sprint","Backlog"].includes(x.state))return x.state;
    const ss=state.operations.sprints?.[x.project];
    const label=x.sprint&&x.sprint===ss?.current?"Sprint "+ss.number:"Assignment";
    return label+" · "+workspaceUX.stage(x);
  }
  function workHeader(r){
    const label=workLabel(r);
    const job=linked(r);
    const target=cue(r)?.label==="Needs you"?"#"+chatPath(r):
      job?window.workDesk.url(job):"#"+r.split(".")[1]+"/assignments";
    return label?'<a class="chat-work" href="'+esc(target)+'">'+esc(label)+'</a>':"";
  }
  function options(p,r){
    const x=topicAt(r),job=linked(r),channelRoom=r.startsWith("channel."),active=job&&job.state!=="Completed";
    const btn=(op,label,icon,id="")=>action(op,glyph(icon)+label,id,"chat-action");
    const actions=[];
    if(!r.endsWith(".general"))actions.push(btn("pinConversation",deskPrefs().pins.includes(r)?"Unpin conversation":"Pin conversation","pin",r));
    if(x)actions.push(btn("topicSummary","Conversation details","info",x.id),btn("topicEdit","Edit conversation","write",x.id));
    if(channelRoom&&p?.status==="active"&&x?.state!=="Completed")
      actions.push(btn("chatWork","Create assignment","list"));
    if(job&&wide())actions.push(link(window.workDesk.url(job).slice(1),glyph("list")+"View work"));
    if(job&&!wide())actions.push(btn("viewWork","View work","list",job.id));
    if(active&&p.repo&&!job.paths.length&&["Active","Reviewing","Attention","Next sprint"].includes(job.state))
      actions.push('<button data-ops="scope" data-id="'+esc(job.id)+'">'+glyph("write")+'Approve write paths</button>');
    if(x&&!active&&x.state!=="Completed")actions.push(btn("topicState","Close conversation","list-checks","Completed"));
    if(!data().trash?.[r]&&!r.endsWith(".general")&&!active&&(x||r.startsWith("group.")||info(r).last))actions.push(btn("trashChat","Delete chat","trash-2",r));
    if(Object.keys(data().trash||{}).some(k=>k.split(".")[1]===r.split(".")[1]))actions.push(btn("trashList","Recently deleted","rotate-ccw"));
    return actions.join("");
  }
  function bulkClose(p){
    const rows=Object.entries(data().topics||{}).filter(([,x])=>x.project===p.id&&x.state!=="Completed")
      .sort((a,b)=>b[1].last-a[1].last)
      .map(([r,x])=>({r,x,tail:info(r).tail||"",unread:info(r).unread||0}));
    const html=rows.map(({r,x,unread},i)=>{
      const note=[x.close_reason||cue(r)?.label||x.state,unread?unread+" unread":"",day(x.last)].filter(Boolean).join(" · ");
      return '<label><input type="checkbox" name="chat" value="'+i+'" '+(x.close_reason?"disabled":"")+'><span><strong>'+esc(x.title)+'</strong><small>'+esc(note)+'</small></span></label>';
    }).join("");
    show("Close conversations",'<div class="bulk-top"><strong>'+esc(p.name)+'</strong><button type="button" class="link" id="bulk-all">Select all</button></div>'+
      '<div class="bulk-chats">'+html+'</div><small>Selected chats will be marked read and moved to Closed. You can reopen them anytime. Work history stays intact.</small>',
      "Close selected",async(_,form)=>{
        const chosen=form.getAll("chat").map(i=>rows[Number(i)]);
        if(!chosen.length)throw Error("Select at least one conversation.");
        if(chosen.some(v=>Array.from(outgoing.values()).some(item=>item.room===v.r&&!item.saved)))throw Error("Finish sending your messages first.");
        const selected=chosen.map(({x,tail})=>({id:x.id,version:x.version,tail}));
        const result=await topicCall(p,null,"close_many",{selected});
        modal.close();
        if(chosen.some(v=>v.r===room))location.hash=p.id;
        await refresh(true);
        toast(result.closed+" conversation"+(result.closed===1?"":"s")+" closed");
      },{project:p.id});
    const boxes=Array.from(modal.querySelectorAll("[name=chat]:enabled"));
    const all=$("#bulk-all"),submit=modal.querySelector("button[type=submit]");
    const sync=()=>{
      const n=boxes.filter(el=>el.checked).length;
      submit.disabled=!n;submit.textContent=n?"Close selected ("+n+")":"Close selected";
      all.disabled=!boxes.length;all.textContent=n&&n===boxes.length?"Deselect all":"Select all";
    };
    all.onclick=()=>{const checked=!boxes.every(el=>el.checked);boxes.forEach(el=>el.checked=checked);sync();};
    modal.querySelector(".bulk-chats").onchange=sync;
    sync();
  }
  function workForm(p,m){
    const r=room,x=topicAt(r),busy=state.operations.sprints?.[p.id]?.current;
    const initial=m?.feedback?.note||m?.text||x?.objective||"";
    const choices=[{id:"",name:"Choose timing…"},{id:"Now",name:busy?"Add to current sprint now":"Start now"},"Next sprint","Backlog"];
    show("Create assignment",field("text","What should the team deliver?",initial,true)+
      select("state","When",choices,"")+'<small>Next sprint puts it in the plan. Backlog saves it for later.</small>'+
      (p.repo?field("paths","Files or folders the team can edit, one per line","",true,true)+"<small>Leave blank for read-only work.</small>":"")+
      "<p>"+esc(agentName(p.lead))+" will coordinate the team and reply in this conversation.</p>","Confirm",async d=>{
        if(room!==r)throw Error("Return to the original chat.");
        await topicCall(p,x||{id:"general"},"work",{text:d.text,state:d.state,message:m?.id||"",paths:(d.paths||"").split(/\r?\n/).map(v=>v.trim()).filter(Boolean)});
        modal.close();await refresh(true);toast(d.state==="Now"?"Sent to "+agentName(p.lead)+".":"Added to "+d.state.toLowerCase()+".");
      },{project:p.id});
  }
  document.addEventListener("toggle",e=>{
    const el=e.target;
    if(!el.matches?.("details[data-fold]")||!el.isConnected||sideSearch||$("#ph-search")?.value)return;
    const prefs=deskPrefs();(prefs.folds??={})[el.dataset.fold]=el.open;saveSidebar();
  },true);
  const mark = (s) =>
    esc(s).replace(
      /(^|\s)(@[\w.-]+)/g,
      '$1<strong class="tc-mention">$2</strong>',
    );
  const key = () => room + "|" + thread;
  const docPath = (pid, suffix) => "projects/" + pid + "/" + suffix;
  const apiPath = (r, suffix) => "conversations/" + r + "/" + suffix;
  const canChat = a=>window.maestroSession?!!a?.session_available:
    !!a?.enabled&&["Codex CLI","Claude Code CLI","Qwen CLI"].includes(a.runtime);
  const ready = a=>canChat(a)&&!a.needsModel&&
    (!!window.maestroSession||(a.control?.mode==="running"&&state.now-a.control.seen<35));
  const currentPlan = (p) => data().plans[p.id] || [];
  const plansPending = (p) =>
    currentPlan(p).filter((x) => x.status === "Proposed");
  function inbox() {
    const items = Object.entries(data().rooms)
      .filter(([, v]) => v.unread || v.failed)
      .sort((a, b) => b[1].last - a[1].last);
    const plans = vals(P).filter(
      (p) => p.status !== "archived" && plansPending(p).length,
    );
    const reviewCount = window.leaderDesk?.pending() || 0;
    const reviews = reviewCount ? '<a class="line" href="#approvals">' + ico("list-checks") + '<b class="grow">Review proposals</b>' + pill(reviewCount, "warn") + ico("chevron-right") + '</a>' : "";
    if (!items.length && !plans.length && !reviewCount) return "";
    return panel(
      "For the Captain",
      reviews + items
        .map(([r, v]) => {
          const [kind, pid, k] = r.split("."),
            p = P[pid],
            name = kind==="channel"?topicAt(r)?.title||"General":kind==="group"?data().groups[k].name:agentName(k);
          const dest=kind==="channel"?destination(pid,k):kind==="group"?"messages/group/"+k:"messages/"+k+"/"+pid;
          return `<a class="line" href="#${dest}"><b>${esc(name)}</b><span class="grow muted">${esc(p?.name || "Direct message")}</span><small>${v.mentions ? v.mentions + " mentions · " : ""}${v.failed ? v.failed + " failed replies" : ""}</small>${badge(r)}</a>`;
        })
        .join("") +
        plans
          .map(
            (p) =>
              `<a class="line" href="#${p.id}/roadmap"><b>${esc(p.name)}</b><span class="grow">Milestones awaiting review</span>${count(plansPending(p).length)}</a>`,
          )
          .join(""),
    );
  }
  function feed(items, limit = 0) {
    const rows = items
      .filter(
        (e) =>
          !e.project && !e.job && !e.text.startsWith("Started ·") &&
          !e.text.startsWith("Queued for ") &&
          !e.text.startsWith("Runtime ·") &&
          e.kind !== "relay",
      )
      .reverse();
    let date = "";
    return (
      rows
        .slice(0, limit || rows.length)
        .map((e) => {
          const d = day(e.at),
            head = date !== d ? '<div class="tc-day">' + d + "</div>" : "";
          date = d;
          const j = state.jobs[e.job];
          let text = e.text;
          if (e.kind === "result")
            text = e.summary || "Completed an assignment";
          if (e.kind === "alert") text = "Needs your review";
          if (e.kind === "message") text = "Added a project note";
          const details =
            ["result", "alert", "message"].includes(e.kind) ||
            e.text.length > 140;
          if (!e.summary && text === e.text && details) text = "Project update";
          if (
            !e.summary &&
            j &&
            j.task &&
            !j.task.includes("\n") &&
            !j.task.startsWith("Review these completed") &&
            j.task.length < 100 &&
            !/[{}|`]/.test(j.task) &&
            !/(?:command|stdout|stderr|tool call|git diff|python -m|npm run)/i.test(
              j.task,
            )
          )
            text += " · " + j.task;
          return (
            head +
            `<div class="tc-event ${e.kind === "alert" ? "warning" : ""}"><time>${stamp(e.at)}</time><div class="grow">${e.agent ? "<b>" + esc(agentName(e.agent)) + "</b> · " : ""}${esc(text)}${e.project ? '<a class="muted" href="#' + e.project + '">' + esc(P[e.project]?.name) + "</a>" : ""}</div>${details ? action("details", e.kind === "message" ? "Read note" : "View technical details", e.id) : ""}</div>`
          );
        })
        .join("") || empty("No updates yet.")
    );
  }
  function activity() {
    const f = parts()[1] || "all";
    const events = state.events.filter(e=>!e.project&&!e.job).filter((e) =>
      f === "review"
        ? e.kind === "alert" && !e.dismissed &&
          (!e.job || state.jobs[e.job]?.state === "attention")
        : f === "decisions"
          ? ["planning", "direction"].includes(e.kind)
          : f === "overnight"
            ? state.now - e.at < 28800
            : f === "today"
              ? state.now - e.at < 86400
              : true,
    );
    return (
      title(
        "Activity",
        "Workspace events only. For assignments and sprint results, open Work in a project.",
      ) +
      '<div class="tc-tabs">' +
      [
        ["all", "All updates"],
        ["overnight", "Last 8 hours"],
        ["today", "Last 24 hours"],
        ["review", "Alerts"],
        ["logs", "Technical details"],
      ]
        .map(([id, label]) => link("activity/" + id, label, f === id))
        .join("") +
      '</div><div class="panel">' +
      (f === "logs"
        ? events
            .slice()
            .reverse()
            .map(
              (e) =>
                '<details class="tc-item"><summary>' +
                day(e.at) +
                " · " +
                stamp(e.at) +
                " · " +
                esc(A[e.agent]?.name || P[e.project]?.name || "Workspace") +
                " · " +
                esc(e.kind) +
                "</summary><pre>" +
                esc(e.text) +
                "</pre></details>",
            )
            .join("") || empty("No technical details yet.")
        : feed(events)) +
      "</div>"
    );
  }
  const topicAt=r=>data().topics?.[r];
  const person=id=>A[id]||(state.specialists||[]).find(a=>a.id===id);
  const topicPeople=p=>[...p.team.map(person).filter(a=>a?.enabled),...(state.specialists||[])];
  function defaultRecipient(r){
    const [kind,pid,id]=r.split("."),lead=P[pid]?.lead||state.leadership?.primary;
    if(kind==="dm")return id;
    if(kind==="channel")return lead;
    const ids=data().groups?.[id]?.members||[];
    return ids.includes(lead)?lead:ids[0];
  }
  const destination=(pid,k)=>k==="general"?pid:pid+"/conversation/"+k;
  const topicCall=(p,x,action,fields={})=>request("POST","conversations/topics",{project:p.id,id:x?.id||"",version:x?.version||0,action,...fields});
  function topicList(p,selected){
    const list=Object.values(data().topics||{}).filter(x=>x.project===p.id).sort((a,b)=>b.last-a.last);
    const item=x=>link(destination(p.id,x.id),'<div class="topic-caption"><b>'+esc(x.title)+'</b><small>'+esc(x.working.find(v=>!v.toLowerCase().endsWith("queued"))||x.members.map(agentName).join(", "))+'</small></div>'+badge(channel(p,x.id)),selected===x.id);
    const sections=["Needs you","Working","Active","Waiting","Deferred","Completed"].map(status=>{
      const rows=list.filter(x=>x.status===status);
      if(!rows.length)return "";
      const links=rows.map(item).join("");
      return ["Deferred","Completed"].includes(status)?'<details '+(rows.some(x=>x.id===selected)?"open":"")+'><summary>'+status+" · "+rows.length+count(rows.reduce((n,x)=>n+(info(channel(p,x.id)).unread||0),0))+'</summary>'+links+'</details>':"<h3>"+status+"</h3>"+links;
    });
    return '<div class="topic-list">'+(p.status==="archived"?"":action("topicNew","＋ New conversation",p.id,"topic-new"))+
      link(p.id,"General"+badge(channel(p,"general")),selected==="general")+sections.join("")+
      '<details><summary>Private messages & groups</summary>'+p.team.map(a=>personLink(a,p.id)).join("")+
      groupList().filter(g=>g.project===p.id).map(g=>link("messages/group/"+g.id,esc(g.name))).join("")+action("group","New group")+'</details></div>';
  }
  function topicForm(p,x,seed=""){
    const selected=x?.members||[p.lead];
    const choices=topicPeople(p).map(a=>check("members",agentName(a.id)+(canChat(a)?"":" · unavailable"),a.id,selected.includes(a.id))).join("");
    const body=x?field("title","Title",x.title)+field("objective","Objective",x.objective,true):'<label>What do you want to discuss?<textarea name="text" required rows="4" maxlength="3000" placeholder="Start with a message…"></textarea></label>';
    show(x?"Conversation settings":"New conversation",body+
      '<details class="topic-pick" '+(x?"open":"")+'><summary>Participants · '+esc(selected.map(agentName).join(", "))+'</summary>'+choices+'</details>'+
      '<small>Shared with the project. '+esc(agentName(p.lead))+' has oversight. Replies use the selected models and may incur charges.</small>',
      x?"Save":"Send",async(d,f)=>{
        const ids=f.getAll("members");
        if(!ids.length)throw Error("Choose someone to respond.");
        const result=await topicCall(p,x,x?"edit":"create",{...d,members:ids});
        if(!x)pinRoom(result.room,true);
        modal.close();await refresh(true);location.hash=destination(p.id,result.room.split(".")[2]);
      });
    modal.querySelectorAll("[name=members]").forEach(el=>{
      el.disabled=!canChat(person(el.value))&&!el.checked;
      el.onchange=()=>modal.querySelector(".topic-pick summary").textContent="Participants · "+Array.from(modal.querySelectorAll("[name=members]:checked"),i=>agentName(i.value)).join(", ");
    });
    const area=modal.querySelector("textarea");
    if(seed)area.value=seed.slice(0,3000);
    area.focus();
  }
  async function topicSummary(p,x){
    const b=await topicCall(p,x,"summary");
    const entries=(title,rows)=>rows.length?'<h3>'+title+'</h3>'+rows.map(v=>'<p><b>'+esc(v.speaker)+'</b> · '+esc(v.text)+'</p>').join(""):"";
    show("Conversation summary",'<div class="topic-summary"><h3>'+esc(x.title)+'</h3><p>'+esc(b.objective)+'</p><small>'+esc(x.status+" · "+b.participants.join(", "))+'</small>'+
      entries("Decisions",b.decisions)+entries("Open questions & attention",b.open)+
      entries("Related work",b.work.map(j=>({speaker:j.agent,text:j.state+" · "+j.objective})))+
      entries("Recent discussion",b.latest)+'</div><div class="actions">'+action("topicEdit","Edit conversation",x.id,"")+
      (x.state==="Completed"?"":action("topicState","Defer","Deferred","")+action("topicState","Complete","Completed",""))+'</div>'+
      select("state","Conversation state",["Active","Waiting","Deferred","Completed"],x.state),"Save",async d=>{
        await topicCall(p,x,"state",{state:d.state});modal.close();await refresh(true);
      });
  }

  // Desktop project conversations reuse the same room IDs, transcript and composer.
  const wide=()=>matchMedia("(min-width:801px)").matches;
  const deskPrefs=()=>shelf.desktop??={pins:[],width:314,closed:false};
  let sideSearch="",sideProject="",sideOffset=0;
  const paths={
    "trash-2":"M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7",
    pin:"M9 3h6l-1 6 4 4v2H6v-2l4-4-1-6M12 15v7",
    list:"M3 4h18v16H3zM9 4v16",
    unread:"M3 6h11M3 12h18M3 18h11M19 4a2 2 0 1 0 0 4a2 2 0 1 0 0-4",
    search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    send:"M12 20V4M5 11l7-7 7 7",
    write:"M14 5H4v15h15V10M10 14l1-4 9-9 3 3-9 9-4 1",
    info:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6M12 7v.4",
    more:"M5 12h.2M12 12h.2M19 12h.2",
    down:"M6 9l6 6 6-6",
    gear:"M9 3l1-2h4l1 2 3 1 2 0 2 4-2 2v4l2 2-2 4-3-1-2 2-1 2h-4l-1-2-3-2-2 1-2-4 2-2v-4L2 8l2-4h3zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0"
  };
  const glyph=k=>paths[k]?'<svg aria-hidden="true" viewBox="0 0 24 24" class="icon"><path stroke-width="'+(k==="more"?3.6:1.7)+'" d="'+paths[k]+'"/></svg>':ico(k);
  const dbtn=(op,label,i,value="",extra="")=>'<button type="button" class="ds-icon" data-desk="'+op+'" data-ref="'+esc(value)+'" title="'+esc(label)+'" aria-label="'+esc(label)+'" '+extra+'>'+glyph(i)+'</button>';
  let inboxTab="Recent",onlyUnread=false;
  const sidebarKey=()=>cache+".sidebar";
  function restoreSidebar(){
    try{
      const saved=JSON.parse(localStorage.getItem(sidebarKey()));
      if(!saved)return;
      const d=deskPrefs();
      d.inbox=saved.inbox===true;
      d.roles=saved.roles!==false;
      d.previews=saved.previews!==false;
      d.closed=saved.closed===true;
      if(Number.isFinite(saved.width))d.width=Math.max(240,Math.min(520,saved.width));
      if(Array.isArray(saved.pins))d.pins=saved.pins.filter(x=>typeof x==="string");
      if(saved.folds&&typeof saved.folds==="object")d.folds=saved.folds;
    }catch{}
  }
  function saveSidebar(){
    try{localStorage.setItem(sidebarKey(),JSON.stringify(deskPrefs()));}catch{}
    persist();
  }
  const sidebarProject=()=>P[$(".ds-layout")?.dataset.project];
  function sideMenu(p){
    const d=deskPrefs();
    const option=(id,label,yes)=>'<button type="button" data-desk="'+id+'" aria-pressed="'+!!yes+'">'+
      label+'<span aria-hidden="true">'+(yes?"✓":"")+'</span></button>';
    const select=p.status!=="archived"&&vals(data().topics||{}).some(x=>x.project===p.id&&x.state!=="Completed");
    return '<details class="ds-picker"><summary aria-label="Project sidebar options" title="Project sidebar options">'+glyph("more")+
      '</summary><div><strong>Sidebar view</strong>'+option("quiet","Quiet list",!d.inbox)+option("inbox","Pinned inbox",d.inbox)+
      '<strong>Display</strong>'+option("roles","Show agent roles",d.roles!==false)+
      (d.inbox?option("previews","Show message previews",d.previews!==false):"")+
      option("unread","Unread only",d.inbox?inboxTab==="Unread":onlyUnread)+
      (select?action("bulkClose","Select conversations",p.id):"")+'</div></details>';
  }
  function projectList(p,main,list,directs,q,matches){
    const d=deskPrefs(),inbox=d.inbox,unreadOnly=inbox?inboxTab==="Unread":onlyUnread;
    const unique=new Map([...list,...directs].map(x=>[x.r,x]));
    const items=[...unique.values()].filter(x=>!data().trash?.[x.r]);
    const isPinned=x=>x.r===main||d.pins.includes(x.r)&&x.status!=="Completed";
    const pinOrder=x=>x.r===main?-1:d.pins.indexOf(x.r);
    const recent=(a,b)=>(info(b.r).last||0)-(info(a.r).last||0);
    const active=x=>Object.hasOwn(P,route)&&!["conversation","channels",undefined].includes(parts()[1])?false:room===x.r;
    const target=x=>"#"+esc(x.r.startsWith("channel.")?chatPath(x.r):x.href);
    const fullTitle=x=>x.title.endsWith("…")&&x.sub?.replace(/\s+/g," ").startsWith(x.title.slice(0,-1))?x.sub:x.title;
    const face=x=>x.a?avatar(x.a):glyph(x.icon||"message-square");
    const dot=x=>info(x.r).unread?'<span class="ds-dot" role="img" aria-label="'+Number(info(x.r).unread)+' unread"></span>':"";
    const pins=items.filter(isPinned).sort((a,b)=>pinOrder(a)-pinOrder(b));
    function row(x,preview=false){
      const m=info(x.r),selected=active(x),pinned=isPinned(x),signal=cue(x.r);
      const text=signal&&signal.label!=="Working"?statusBadge(signal):
        esc(workLabel(x.r)||(preview&&d.previews!==false?m.preview:"")||"");
      const meta=preview&&m.last?(day(m.last)===day(Date.now()/1000)?stamp(m.last):new Date(m.last*1000).toLocaleDateString([],{month:"short",day:"numeric"})):
        x.a&&d.roles!==false&&!preview?({dee:"Engineering",librarian:"Knowledge",reviewer:"Code & fidelity"}[x.a.id]||x.sub):"";
      return '<div class="ds-entry'+(selected?" chosen":"")+(m.unread?" has-new":"")+'" data-stable="'+esc(x.r)+'">'+
        '<a href="'+target(x)+'" '+(selected?'aria-current="page"':'')+'>'+face(x)+
        '<span><b title="'+esc(fullTitle(x))+'">'+esc(x.title)+'</b>'+(text?'<small>'+text+'</small>':"")+'</span>'+
        '<span class="ds-meta"><span title="'+esc(x.a?.role||meta||"")+'">'+esc(meta||"")+'</span>'+dot(x)+'</span></a>'+
        (x.r===main||x.status==="Completed"?"":dbtn("pin",(pinned?"Unpin ":"Pin ")+x.title,"pin",x.r,'aria-pressed="'+pinned+'"'))+'</div>';
    }
    function section(label,rows,fold=false){
      if(!rows.length)return "";
      const k=p.id+"."+label.split(" ")[0],open=d.folds?.[k]??!fold;
      const unread=rows.reduce((n,x)=>n+(info(x.r).unread||0),0);
      return '<details data-fold="'+esc(k)+'" data-stable="'+esc(k)+'" '+(open?'open':'')+'><summary>'+label+
        (fold?'<span>'+rows.length+'</span>':"")+count(unread)+'</summary>'+rows.map(x=>row(x)).join("")+'</details>';
    }
    const msg=t=>'<p class="ds-none" role="status">'+t+'</p>';
    const visible=items.filter(x=>matches(x)&&(!unreadOnly||info(x.r).unread));
    if(q)return visible.sort(recent).map(x=>row(x,inbox)).join("")||msg("No matching conversations or agents.");
    const people=items.filter(x=>x.a&&(inbox||!isPinned(x)));
    const agents=()=>section("Team agents",people.filter(x=>!x.a.history&&!x.a.mcl))+
      section("Workspace agents",people.filter(x=>x.a.history||x.a.mcl));
    const other=items.filter(x=>!isPinned(x)&&!["Completed","Deferred"].includes(x.status)).sort(recent);
    const history=section("Deferred",items.filter(x=>x.status==="Deferred"&&!isPinned(x)).sort(recent),true)+
      section("Closed",items.filter(x=>x.status==="Completed").sort(recent),true);
    const unread=items.filter(x=>info(x.r).unread).sort(recent);
    const unreadRows=()=>unread.map(x=>row(x,inbox)).join("")||msg("You’re caught up.");
    if(!inbox){
      if(onlyUnread)return '<button class="link ds-clear" data-desk="unread">Unread only · Show all</button>'+unreadRows();
      return section("Conversations",[...pins,...other.filter(x=>!x.a)])+agents()+history;
    }
    const shortcuts='<div class="ds-pins">'+pins.map(x=>'<div><a href="'+target(x)+'" aria-label="'+esc(fullTitle(x))+'" '+
      (active(x)?'aria-current="page"':'')+'><span>'+face(x)+dot(x)+'</span><b>'+esc(x.title)+'</b></a>'+
      (x.title.length>10?'<span class="pin-title" aria-hidden="true">'+esc(fullTitle(x))+'</span>':"")+
      (x.r===main?"":dbtn("pin","Unpin "+x.title,"pin",x.r))+'</div>').join("")+'</div>';
    const tabs='<div class="ds-filters" role="group" aria-label="Show conversations">'+["Recent","Unread","Agents"].map(name=>
      '<button type="button" data-desk="filter" data-ref="'+name+'" aria-pressed="'+(inboxTab===name)+'">'+name+
      (name==="Unread"?count(unread.length):"")+'</button>').join("")+'</div>';
    const rows=other.filter(x=>!x.a||info(x.r).last||active(x)).map(x=>row(x,true)).join("");
    return shortcuts+tabs+(unreadOnly?unreadRows():inboxTab==="Agents"?agents():(rows||msg("No other recent conversations."))+history);
  }
  function sideFilter(){
    return deskPrefs().inbox?"":dbtn("unread","Unread only","unread","","aria-pressed="+onlyUnread);
  }
  function refreshSidebar(){
    const p=sidebarProject();
    if(!p)return;
    const list=$("#ds-list");
    list.innerHTML=deskList(p);
    $(".ds-picker").outerHTML=sideMenu(p);
    $(".ds-search [data-desk=unread]")?.remove();
    $(".ds-search").insertAdjacentHTML("beforeend",sideFilter());
    $(".ds-picker summary").focus({preventScroll:true});
  }
  function pinRoom(r,yes){
    const prefs=deskPrefs();
    prefs.pins=prefs.pins.filter(id=>id!==r);
    if(yes)prefs.pins.unshift(r);
    saveSidebar();
  }
  function deskList(p,query=sideSearch,phone=false){
    const main=channel(p,"general"), pins=deskPrefs().pins;
    const list=[{r:main,title:"General",href:p.id,sub:"Everyone in this project",icon:"users"}];
    for(const x of vals(data().topics||{}).filter(x=>x.project===p.id))
      list.push({r:channel(p,x.id),href:destination(p.id,x.id),title:x.title,sub:x.objective,status:x.state});
    for(const g of groupList().filter(g=>g.project===p.id))
      list.push({r:"group."+p.id+"."+g.id,href:"messages/group/"+g.id,title:g.name,sub:"Private group",icon:"users"});
    const people=[...p.team.map(person).filter(Boolean),...(p.id==="all"?[]:state.specialists||[])];
    for(const r of Object.keys(data().rooms)){
      if(!r.startsWith("dm."+p.id+".")||data().trash?.[r])continue;
      const a=person(r.split(".")[2]);
      if(a&&!people.some(x=>x.id===a.id))people.push(a);
    }
    const directs=people.map(a=>({a,r:dm(a.id,p.id),href:"messages/"+a.id+"/"+p.id,title:agentName(a.id),sub:a.role}));
    list.push(...directs.filter(x=>pins.includes(x.r)));
    const q=query.trim().toLowerCase();
    const matches=x=>!q||[x.title,x.sub,info(x.r).preview].join(" ").toLowerCase().includes(q);
    if(!phone)return projectList(p,main,list,directs,q,matches);
    const row=x=>{
      const m=info(x.r),active=room===x.r,pinned=pins.includes(x.r);
      const preview=workLabel(x.r)||(x.a&&!pinned?(x.a.history?"":x.sub):m.preview?(m.speaker==="captain"?"You":agentName(m.speaker))+": "+m.preview:x.sub);
      return '<div class="ds-entry'+(m.unread?" has-new":"")+(active?" chosen":"")+'" data-stable="'+esc(x.r)+'"><a href="#'+esc(x.r.startsWith("channel.")?chatPath(x.r):x.href)+'" '+(active?'aria-current="page"':'')+'>'+
        (pinned?glyph("pin"):x.a?avatar(x.a):glyph(x.icon||"message-square"))+
        '<span><b>'+esc(x.title)+'</b><small>'+(cue(x.r)&&cue(x.r).label!=="Working"?statusBadge(cue(x.r)):esc(preview))+'</small></span><span class="ds-meta">'+badge(x.r)+'</span></a></div>';
    };
    const section=(label,items,fold=false)=>{
      const visible=items.filter(matches);
      if(!visible.length)return "";
      const body=visible.map(row).join("");
      if(["Team","Workspace"].includes(label)){
        const k=p.id+"."+label,open=q||deskPrefs().folds?.[k]!==false;
        const n=visible.reduce((sum,x)=>sum+(info(x.r).unread||0),0);
        return '<details data-fold="'+esc(k)+'" data-stable="'+esc(k)+'" '+(open?"open":"")+'><summary>'+label+' agents '+count(n)+'</summary>'+body+'</details>';
      }
      return fold?'<details data-stable="'+label+'" '+(q||visible.some(x=>x.r===room)?"open":"")+'><summary>'+label+" · "+visible.length+'</summary>'+body+'</details>':'<section data-stable="'+label+'"><h3>'+label+'</h3>'+body+'</section>';
    };
    const regular=list.slice(1).filter(x=>!pins.includes(x.r)||x.status==="Completed").sort((a,b)=>(info(b.r).last||0)-(info(a.r).last||0));
    const pinned=pins.map(r=>list.find(x=>x.r===r)).filter(x=>x&&x.status!=="Completed");
    const groups=section("Conversations",[...(p.id==="all"?[]:[list[0]]),...pinned,...regular.filter(x=>!["Completed","Deferred"].includes(x.status))])+
      section("Team",directs.filter(x=>!x.a.history&&!x.a.mcl&&!pins.includes(x.r)))+
      section("Workspace",directs.filter(x=>(x.a.history||x.a.mcl)&&!pins.includes(x.r)))+
      section("Deferred",regular.filter(x=>x.status==="Deferred"),true)+
      section("Closed",regular.filter(x=>x.status==="Completed"),true);
    const canSelect=p.status!=="archived"&&Object.values(data().topics||{}).some(x=>x.project===p.id&&x.state!=="Completed");
    const selectChats=canSelect?action("bulkClose","Select",p.id,"bulk-select"):"";
    return selectChats+groups||'<p class="ds-none">No matching conversations or agents.</p>';
  }
  function mobileRows(query){
    const p=P[projectId];
    return deskList(p||{id:"all",team:Object.keys(A)},query,true);
  }
  function mobilePicker(){
    const p=P[projectId];
    const picker=p?'<label class="ph-project">'+glyph("layers")+'<strong>'+esc(p.name)+'</strong>'+glyph("down")+
      '<select id="ph-project" aria-label="Switch project">'+vals(P).filter(x=>x.status!=="archived"||x===p).map(x=>'<option value="'+esc(x.id)+'" '+(x===p?"selected":"")+'>'+esc(projectLabel(x))+'</option>').join("")+'</select></label>':'<strong>Outside projects</strong>';
    const compose=p?.status==="archived"?"":'<button type="button" data-talk="'+(p?"topicNew":"group")+'" data-value="'+esc(projectId)+'" aria-label="'+(p?"New conversation":"New group")+'">'+glyph("write")+'</button>';
    const tools=Array.from(document.querySelectorAll(".tc-head > [data-talk],.tc-head > [data-ops]")).map(el=>el.outerHTML).join("");
    const extra=(room.startsWith("dm.")?'<button data-mc="shared">Private chat settings</button>':"");
    const actions='<div class="read-mobile">'+reading.controls(room,"quick")+
      '<details><summary>More chat actions</summary>'+reading.controls(room,"more")+tools+extra+
      projectControls(room.startsWith("channel.")?p:null)+'</details></div>';
    return '<div class="ph-caption"><button type="button" data-mc="close" aria-label="Back to chat">'+ico("chevron-right")+'</button><h2 id="mc-panel-title">Conversations</h2>'+compose+'</div>'+
      '<div class="ph-content">'+picker+mobileLinks()+actions+'<label class="ph-search">'+glyph("search")+'<input type="search" id="ph-search" aria-label="Find a conversation or agent" placeholder="Find a conversation or agent"></label>'+
      '<div id="ph-rows">'+mobileRows("")+'</div></div>';
  }
  function mobileLinks(){
    const p=P[projectId];
    if(!p)return "";
    const tabs=[["assignments","Work"],...(window.githubDesk.repoOf(p)?[["issues","Issues"]]:[]),["files","Files"]];
    return '<div class="mc-links ph-links">'+tabs.map(([id,name])=>link(p.id+"/"+id,name)).join("")+
      (route===projectId?'<button data-mc="sections">More</button>':link(p.id,"General"))+'</div>';
  }
  function mobileRefresh(){
    const root=$("#mc-panel[open] #ph-rows");
    if(root)window.livePatch(root,mobileRows($("#ph-search").value));
  }
  document.addEventListener("input",e=>{
    if(e.target.id==="ph-search")$("#ph-rows").innerHTML=mobileRows(e.target.value);
  });
  document.addEventListener("change",e=>{
    if(e.target.id!=="ph-project")return;
    $("#mc-panel").close();
    location.hash=e.target.value==="all"?"messages":e.target.value;
  });
  function mobilePin(){
    if(!room||room.endsWith(".general"))return "";
    return action("pinConversation",deskPrefs().pins.includes(room)?"Unpin conversation":"Pin conversation",room,"");
  }

  function mount(host,markup){
    const current=host.querySelector(".ds-layout");
    if(!current||!markup.startsWith('<div class="ds-layout"')){host.innerHTML=markup;return;}
    const source=document.createElement("template");
    source.innerHTML=markup;
    const next=source.content.firstElementChild;
    if(current.dataset.project!==next.dataset.project){host.replaceChildren(next);return;}
    // Keep search, list position and the resize handle mounted across project tabs.
    window.livePatch(current.querySelector("#ds-side"),next.querySelector("#ds-side").innerHTML);
    current.querySelector(".ds-center").replaceWith(next.querySelector(".ds-center"));
    current.querySelector(".ds-info")?.remove();
    if(next.querySelector(".ds-info"))current.append(next.querySelector(".ds-info"));
  }
  function deskFrame(p,tabs,body,head,tab="conversation"){
    const pref=deskPrefs();
    if(sideProject!==p.id){sideProject=p.id;sideSearch="";sideOffset=0;onlyUnread=false;inboxTab="Recent";}
    const tabLink=(id,label)=>link(p.id+"/"+id,label);
    const more=tabs.filter(([id])=>!["conversation","assignments","issues","files","settings"].includes(id)).map(([id,label])=>tabLink(id,label)).join("");
    const people=room.startsWith("dm.")?[person(room.split(".")[2])].filter(Boolean):
      (topicAt(room)?.members||data().groups?.[room.split(".")[2]]?.members||p.team).map(person).filter(Boolean);
    const infoPanel='<div class="ds-info" id="ds-info" hidden><div class="row"><h2>Details</h2>'+dbtn("info","Close details","x")+'</div><h3>'+esc(p.name)+'</h3>'+
      '<p>'+esc(topicAt(room)?.objective||(room.startsWith("channel.")?"Shared with the project":room.startsWith("dm.")?"Private conversation":"Private group"))+'</p>'+
      people.map(a=>'<a href="#team/'+esc(a.id)+'/overview">'+avatar(a)+esc(agentName(a.id))+'</a>').join("")+
      '<h3>Project</h3>'+more+'<div class="ds-manage">'+head+'</div></div>';
    const tools=window.workDesk.navigation(p,tabs,tab,tab!=="conversation"?'<span class="grow"></span>':'<span class="grow"></span>'+
      dbtn("find","Search messages in this conversation","search")+dbtn("info","Conversation details","info","","aria-controls=ds-info"));
    return '<div class="ds-layout" data-project="'+esc(p.id)+'" data-closed="'+pref.closed+'">'+
      '<div id="ds-side"><div class="ds-project"><label>'+ico("layers")+'<strong>'+esc(p.name)+'</strong>'+glyph("down")+'<select aria-label="Switch project" id="ds-project">'+vals(P).filter(v=>v.status!=="archived"||v.id===p.id).map(v=>'<option value="'+esc(v.id)+'" '+(v===p?"selected":"")+'>'+esc(projectLabel(v))+'</option>').join("")+'</select></label>'+
      sideMenu(p)+(p.status==="archived"?"":dbtn("compose","New conversation","write",p.id))+'</div><div class="ds-search">'+glyph("search")+'<input id="ds-query" type="search" placeholder="Find a conversation" aria-label="Find a conversation or agent" value="'+esc(sideSearch)+'">'+sideFilter()+'</div>'+
      '<div id="ds-list">'+deskList(p)+'</div></div>'+
      '<div role="separator" aria-label="Conversation list width" aria-orientation="vertical" tabindex="0" id="ds-resize" aria-valuemin="240" aria-valuemax="520" aria-valuenow="'+Number(pref.width)+'"></div>'+
      '<div class="ds-center">'+tools+(tab==="conversation"?'<input id="ds-find" type="search" placeholder="Search loaded messages" aria-label="Search loaded messages" hidden>'+body:
        tab==="settings"?body:'<div class="ds-page">'+body+'</div>')+'</div>'+(tab==="conversation"?infoPanel:"")+'</div>';
  }
  function deskHeader(p,toolbar){
    const who=room.split(".")[2],dmRoom=room.startsWith("dm.");
    const ids=dmRoom?[who]:topicAt(room)?.members||data().groups?.[who]?.members||p.team;
    return '<div class="ds-faces">'+ids.map(person).filter(Boolean).slice(0,4).map(avatar).join("")+'</div>'+
      '<details id="ds-options"><summary aria-label="Conversation options" title="Conversation options">'+glyph("more")+'</summary><div>'+
      reading.controls(room)+'<details class="read-nested"><summary>Conversation settings</summary>'+(dmRoom?link("team/"+who+"/overview","Agent profile"):"")+toolbar+
      (room===channel(p,"general")&&p.status!=="archived"?action("group","New private group"):"")+
      '</details><details class="read-nested"><summary>'+(room.startsWith("channel.")?"Project actions":"Private chats")+'</summary>'+
      projectControls(dmRoom||room.startsWith("group.")?null:p)+'</details></div></details>';
  }

  const isGeneral=()=>room.startsWith("channel.")&&room.endsWith(".general");
  // Older followed discussions and open decisions can outlive the ordinary page.
  function loadedMessages(){
    const ids=new Set(history.map(m=>m.id));
    return kept.filter(m=>!ids.has(m.id)).concat(history);
  }
  const earlierCount=()=>more?Math.max(0,messageTotal-loadedMessages().length):0;
  const searchTerm=()=>$("#ds-find")?.value.trim().toLowerCase()||"";
  function scopeCounts(){
    const log=$("#tc-log"),authors=members();
    const excluded=authors.length?loadedMessages().filter(m=>!m.completion&&m.author!=="captain"&&!authors.includes(m.author)).length:0;
    return {folded:log.querySelectorAll(".team-fold:not([open]):not([hidden])").length,
      filtered:excluded+log.querySelectorAll("article[data-msg][hidden]").length,
      hidden:info(room).cleared||0,earlier:earlierCount()};
  }
  function describeView(){
    const bar=$("#tc-visibility");
    if(!bar)return;
    const {folded,filtered,hidden,earlier}=scopeCounts();
    const filteredView=members().length||searchTerm();
    if(!filteredView)reading.labelTopics($("#tc-log"));
    const pieces=[filteredView&&filtered+" filtered out",folded&&folded+" folded",
      earlier&&earlier+" earlier",hidden&&hidden+" hidden"].filter(Boolean);
    const team=history.some(m=>m.discussion_state==="resolved");
    const past=info(room).past||0,topics=reading.topicCount();
    bar.hidden=!pieces.length&&!team&&!past&&!topics;
    const extra='<div class="view-links">'+(filteredView?action("clearView","Clear filters"):
      (topics?action("topics",'<span class="fold-ai">AI</span> Topics · '+topics):"")+
      (past?reading.cmd("past","History · "+past,"","link"):""))+'</div>';
    const label=pieces.join(" · ")||(team?"Resolved replies shown":"Message view");
    window.livePatch(bar,action("visibility",glyph("info")+esc(label),"","view-count")+extra);
    const button=bar.querySelector(".view-count");
    button.title="What’s visible in General";
    button.setAttribute("aria-label",button.title+" · "+label);
  }
  function explainView(){
    const {folded,filtered,hidden,earlier}=scopeCounts();
    const filter=members().length||searchTerm();
    const authors=members().map(id=>id==="captain"?"You":agentName(id)).join(", ");
    const loaded=loadedMessages().length;
    const groups=folded===1?"1 folded discussion":folded+" folded discussions";
    const help=(label,text,button="")=>'<section><b>'+label+'</b><p>'+text+'</p>'+button+'</section>';
    show("What’s visible in General",'<div class="view-help">'+
      (filter?help(filtered+" filtered out",esc([authors&&"People · "+authors,searchTerm()&&"Search · "+searchTerm()].filter(Boolean).join(" / "))+
        ". Filters apply to loaded messages.",action("clearView","Clear filters")):"")+
      help(loaded+(loaded===1?" message loaded":" messages loaded")+(earlier?" · "+earlier+" earlier":""),
        "General shows the latest 60 messages plus older discussions you follow or that need your attention.",
        earlier?action("loadEarlier","Load "+Math.min(60,earlier)+(earlier===1?" earlier message":" earlier messages")):"")+
      help(groups,"Resolved discussions fold immediately and move to History after 48 hours without activity. Followed discussions and anything needing your attention stay in General.",
        history.some(m=>m.discussion_state==="resolved")?reading.cmd("all",showingAll(room)?"Fold resolved discussions":"Show all team messages","","link"):"")+
      help("AI topics","Local AI links recent exchanges about the same subject. Choose a subject beside an agent’s name to read them together. The original messages stay in order.")+
      help("General history","Search resolved discussions or bring one back. A new reply brings it back automatically.",reading.cmd("past","Browse history","","link"))+
      help(hidden+(hidden===1?" hidden message":" hidden messages"),"When you hide read history, those messages stay hidden on all your devices until you restore them.",
        hidden&&P[projectId]?.status!=="archived"?action("restoreChat","Restore hidden messages"):"")+
      '<small>Local Qwen4 groups related messages under Topics and writes summaries. Check the originals for details. An excerpt quotes a message directly.</small></div>',"");
    modal.querySelector('[aria-label="Close"]').textContent="×";
  }
  document.addEventListener("toggle",event=>{
    if(event.target.matches?.("#tc-log .team-fold")&&event.target.isConnected)describeView();
  },true);
  const searchOpen=new WeakMap();
  function filterLog(){
    const log=$("#tc-log");
    if(!log)return;
    const q=searchTerm();
    for(const row of log.querySelectorAll("article[data-msg]"))
      row.hidden=!!q&&!row.textContent.toLowerCase().includes(q);
    for(const fold of log.querySelectorAll(".team-fold")){
      fold.hidden=!!q&&!fold.querySelector("article:not([hidden])");
      if(q){
        if(!searchOpen.has(fold))searchOpen.set(fold,fold.open);
        if(!fold.hidden)fold.open=true;
      }else if(searchOpen.has(fold)){
        fold.open=searchOpen.get(fold);searchOpen.delete(fold);
      }
    }
    let visible=false;
    for(const el of Array.from(log.children).reverse()){
      if(el.matches(".tc-day")){el.hidden=!!q&&!visible;visible=false;}
      else if(el.matches("article,.team-fold")&&!el.hidden)visible=true;
    }
    describeView();
  }
  function resizeList(w){
    const pref=deskPrefs(),el=$(".ds-layout");
    pref.width=Math.max(240,Math.min(520,Math.round(w),window.innerWidth-540));
    const log=$("#tc-log"),pinned=log&&log.scrollHeight-log.clientHeight-log.scrollTop<4;
    el.style.setProperty("--ds-width",pref.width+"px");
    if(pinned)log.scrollTop=log.scrollHeight;
    $("#ds-resize").setAttribute("aria-valuenow",pref.width);
  }
  document.addEventListener("pointerdown",e=>{
    const handle=e.target.closest("#ds-resize");
    if(!handle||e.button!==0)return;
    handle.setPointerCapture(e.pointerId);
    const origin=$("#ds-side").getBoundingClientRect().left;
    document.body.classList.add("resizing-chat");e.preventDefault();
    handle.onpointermove=ev=>resizeList(ev.clientX-origin);
    handle.onlostpointercapture=()=>{handle.onpointermove=null;document.body.classList.remove("resizing-chat");saveSidebar();};
  });
  document.addEventListener("keydown",e=>{
    if(e.target.id==="ds-resize"&&["ArrowLeft","ArrowRight"].includes(e.key)){
      e.preventDefault();resizeList($("#ds-side").offsetWidth+(e.key==="ArrowLeft"?-16:16));saveSidebar();
    }
    if(e.key==="Escape"&&$(".ds-layout")&&!document.querySelector("dialog[open]")){
      if($(".ds-picker")?.open){$(".ds-picker").open=false;$(".ds-picker summary").focus();return;}
      if(!$("#ds-options"))return;
      $("#ds-options").open=false;
      $("#ds-info").hidden=true;
      $("#ds-find").value="";$("#ds-find").hidden=true;filterLog();
    }
  });
  document.addEventListener("change",e=>{
    if(e.target.id==="ds-project")location.hash=e.target.value;
  });
  document.addEventListener("input",e=>{
    if(e.target.id==="outside-search")filterOutside();
    if(e.target.id==="ds-query"){
      sideSearch=e.target.value;
      $("#ds-list").innerHTML=deskList(P[projectId]);
    }
    if(e.target.id==="ds-find")filterLog();
    if(e.target.matches(".ds-layout #tc-form textarea"))sizeComposer();
  });
  function sizeComposer(){
    const el=$(".ds-layout #tc-form textarea");
    if(el){el.rows=1;el.style.height="auto";el.style.height=Math.min(160,el.scrollHeight)+"px";}
  }
  document.addEventListener("click",e=>{
    const picker=$(".ds-picker");
    if(picker&&(!picker.contains(e.target)||e.target.closest("[data-talk]")))picker.open=false;
    const opt=$("#ds-options");
    if(opt&&!e.target.closest("#ds-options"))opt.open=false;
    const el=e.target.closest("[data-desk]");
    if(!el)return;
    const pref=deskPrefs(),id=el.dataset.ref;
    switch(el.dataset.desk){
      case "compose":topicForm(P[id]);break;
      case "quiet":case "inbox":
        pref.inbox=el.dataset.desk==="inbox";onlyUnread=false;inboxTab="Recent";
        saveSidebar();refreshSidebar();break;
      case "roles":case "previews":
        pref[el.dataset.desk]=pref[el.dataset.desk]===false;saveSidebar();refreshSidebar();break;
      case "filter":case "unread":
        if(pref.inbox)inboxTab=id||(inboxTab==="Unread"?"Recent":"Unread");
        else onlyUnread=!onlyUnread;
        refreshSidebar();
        if(id)document.querySelector('.ds-filters [aria-pressed=true]')?.focus({preventScroll:true});
        break;
      case "pin":
        pinRoom(id,!pref.pins.includes(id));
        refreshSidebar();
        break;
      case "list":
        if(!pref.closed)sideOffset=$("#ds-list").scrollTop;
        pref.closed=!pref.closed;
        $(".ds-layout").dataset.closed=pref.closed;
        el.setAttribute("aria-expanded",String(!pref.closed));
        if(!pref.closed)$("#ds-list").scrollTop=sideOffset;
        saveSidebar();break;
      case "info":{
        const panel=$("#ds-info");panel.hidden=!panel.hidden;break;
      }
      case "find":{
        const box=$("#ds-find");box.hidden=!box.hidden;
        if(box.hidden){box.value="";filterLog();}else box.focus();
        break;
      }
      case "mention":{
        const area=$("#tc-form textarea"),i=area.selectionStart;
        area.setRangeText(i&&!/\s/.test(area.value[i-1])?" @":"@",i,area.selectionEnd,"end");
        area.focus();area.dispatchEvent(new Event("input",{bubbles:true}));break;
      }
    }
  });


  function projectPage(p, overview, direct=null,settingsMarkup="") {
    let [, tab = "conversation", topic] = parts();
    if(direct)tab="conversation";
    if(tab==="channels")tab="conversation";
    if(["activity","sprint","queue","backlog","work","planning-work"].includes(tab)){
      const target=({queue:"queue",work:"queue",backlog:"backlog","planning-work":"next"})[tab]||"now";
      window.history.replaceState(null,"","#"+p.id+"/assignments/"+target);
      tab="assignments";
    }
    if(tab==="planning"){
      const id=P[p.id].team.includes(topic)||data().rooms[dm(topic,p.id)]?topic:p.lead;
      window.history.replaceState(null,"","#messages/"+id+"/"+p.id);
      route="messages";
      return messages();
    }
    const issueRepo=(p.repo||"").trim().replace(/\/$/,"").replace(/\.git$/i,"").match(/^(?:(?:https:\/\/github\.com\/)?jmiedreich-ux\/)?([a-z0-9_.-]+)$/i);
    const tabs = [
      ["conversation","Conversations"+count(updates(p.id))],
      
      ["overview","Overview"],
      ["roadmap", "Roadmap" + count(plansPending(p).length)],
      ["assignments","Work"],
      ...(issueRepo?[["issues","Issues"]]:[]),
      ["decisions", "Decisions"],
      ["team", "Team"],
      ["deferred","Deferred"+count(later().filter(x=>x.project===p.id&&x.attention).length)],
      ["architecture","Architecture"],
      ["files", "Files"],
      ...(window.maestroSettings.desktop()?[["settings","Settings"]]:[]),
    ];
    const section=tabs.find(([key])=>key===tab)||tabs[0];
    const nav = tab!=="conversation"?window.workDesk.navigation(p,tabs,tab):
      '<div class="mc-sections"><button data-mc="sections" type="button">'+section[1]+'<span aria-hidden="true">⌄</span></button>'+
      link("messages/"+p.lead+"/"+p.id,ico("message-square")+" "+esc(A[p.lead].name))+"</div>"+
      '<div class="tc-tabs mc-project-tabs">' +
      tabs
        .map(([id, name]) =>
          link(p.id + (id === "conversation" ? "" : "/" + id), name, tab === id),
        )
        .join("") +
      "</div>";
    const head = tab!=="conversation"?"":title(
      p.name,
      "Led by " + A[p.lead].name + " · " + p.status,
      link(
        "messages/" + p.lead + "/" + p.id,
        ico("message-square") + " Message leader",
      ) +
        (p.status !== "archived"
          ? btn(
              p.status === "paused" ? "active" : "paused",
              p.status === "paused" ? "Resume" : "Pause",
              p.status === "paused" ? "play" : "pause",
              "",
              p.id,
            )
          : ""),
    );
    let body;
    switch (tab) {
      case "conversation":{
        const x=topicAt(channel(p,topic)),selected=x?.id||"general";
        if(wide()){
          const r=direct?.r||channel(p,selected);
          const body=chat(r,p,null,direct?.title||x?.title||"General",direct?.sub||"Shared with the project");
          return deskFrame(p,tabs,body,head);
        }
        const sidebar='<div class="tc-side">'+topicList(p,selected)+'</div>';
        body=chat(channel(p,selected),p,sidebar,x?.title||"General",x?[x.status,...x.members.map(agentName)].join(" · "):p.name+" · Shared with the project");
        break;
      }
      case "roadmap":
        body = sprintNotice(p.id)+roadmap(p);
        break;
      case "issues":body=issueRepo?window.githubDesk.screen(p,issueRepo[1]):empty("Link a repository in project settings.");break;
      case "assignments":body=window.workDesk.board(p);break;
      case "team":
        body = panel(
          "Leader",
          [p.lead]
            .map(
              (a) =>
                '<div class="line">' +
                avatar(A[a]) +
                '<div class="grow">' +
                link(a, esc(A[a].name)) +
                "<small>" +
                esc(A[a].role) +
                "</small></div>" +
                presence(A[a]) +
                link("messages/" + a + "/" + p.id, "Message") +
                "</div>",
            )
            .join(""),
          link("team/"+p.lead+"/leader-rules/"+p.id,"Leader Rules")+" "+btn("edit", "Edit team", "pencil", "link", p.id),
        );
        const others=p.team.filter(id=>id!==p.lead);
        if(others.length)body+=panel("Project team",others.map(id=>'<div class="line">'+avatar(A[id])+link(id,esc(A[id].name))+" · "+esc(A[id].role)+link("messages/"+id+"/"+p.id,"Message")+"</div>").join(""));
        body+=window.workforceOps.team(p);

        break;
      case "decisions":
        body = decisions(p);
        break;
      case "deferred":body=deferredPage(p.id);break;
      case "architecture":
        body=window.experience.screen();break;
      case "settings": body=settingsMarkup||window.maestroSettings.project(p);break;
      case "files":
        body = files(p);
        break;
      default:
        body=overview();break;
    }
    return wide()&&tab!=="conversation"?deskFrame(p,tabs,body,head,tab):head + nav + body;
  }
  function personLink(id, pid = "all", selectedId = vals(A)[0]?.id) {
    const a = A[id];
    return link(
      "messages/" + id + "/" + pid,
      avatar(a) +
        '<div class="grow truncate">' +
        esc(a.name) +
        "<small>" +
        esc(a.role) + (id===state.leadership?.primary && workspaceLeaders().length>1?" · Primary":"") +
        "</small></div>" +
        badge(dm(id, pid)),
      parts()[0] === "messages" &&
        (parts()[1] || selectedId) === id &&
        (parts()[2] || "all") === pid,
    );
  }
  function filterOutside(){
    const input=$("#outside-search");
    if(input)for(const a of input.parentElement.querySelectorAll("a"))
      a.hidden=!a.textContent.toLowerCase().includes(input.value.trim().toLowerCase());
  }
  function messages() {
    if(!parts()[1]&&shelf.outside){
      const [kind,scope,id]=shelf.outside.split(".");
      if(scope==="all"&&!data().trash?.[shelf.outside]&&
         (kind==="dm"&&A[id]||kind==="group"&&data().groups?.[id]?.project==="all"))
        window.history.replaceState(null,"","#messages/"+(kind==="group"?"group/"+id:id+"/all"));
    }
    const [, aid, pid] = parts();
    const people = vals(A).sort(
      (a, b) => (info(dm(b.id)).last || 0) - (info(dm(a.id)).last || 0),
    );
    if (!people.length)
      return title(
        "Messages",
        "Private conversations with your workforce.",
        btn("agent", "Add agent", "plus", "primary"),
      );
    const specialist=(state.specialists||[]).find(x=>x.id===aid);
    if(specialist&&!P[pid])return title("Select a project","Workspace conversations require a project.")+link("projects","Projects");
    if(aid&&aid!=="group"&&!specialist&&!A[aid])return title("Chat unavailable","Choose another conversation.")+link("messages","Chat");
    const a = specialist || people.find((x) => x.id === aid) ||
      people.find(x=>x.id===state.leadership?.primary) || people.find(canChat) || people[0];
    // Pin the visible recipient, even if the default changes while typing.
    if (!aid)
      window.history.replaceState(null,"","#messages/"+a.id+"/all");
    const projects = vals(P).filter(
      (p) => (specialist?p.id===pid:p.team.includes(a.id)) || data().rooms[dm(a.id, p.id)],
    );
    const p = projects.find((p) => p.id === pid);
    if(aid!=="group"&&pid&&pid!=="all"&&!p)return title("Project chat unavailable","Choose an available project.")+link("projects","Projects");
    const r = dm(a.id, p?.id);
    const side = '<div class="tc-side tc-outside">'+action("group","New group")+
      '<input type="search" id="outside-search" aria-label="Find a chat outside projects" placeholder="Find a chat">'+
      groupLinks()+'<h3>Direct messages</h3>'+people.map(x=>personLink(x.id,"all",a.id)).join("")+'</div>';
    if(aid==="group"){
      const g=data().groups?.[pid];
      if(!g)return title("Group unavailable","Select a conversation from Chat.");
      const project=P[g.project];
      if(project&&wide())return projectPage(project,"",{r:"group."+g.project+"."+g.id,title:g.name,sub:"Private group"});
      return title("Group chat","Selected participants only.")+
        chat("group."+g.project+"."+g.id,project,side,g.name,(project?.name||"General")+" · "+g.members.map(agentName).join(", "));
    }
    if(wide()&&p)return projectPage(p,"",{r,title:agentName(a.id),sub:"Private · "+(specialist?a.model:a.needsModel?"Choose a model in agent settings":a.role)});
    return (
      title("Chat", "Private conversations with your agents.") +
      chat(
        r,
        p,
        side,
        a.name,
        a.role + " · " + (ready(a) ? "Available" : "Unavailable"),
      )
    );
  }
  function roadmap(p) {
    return panel(
      "Roadmap",
      currentPlan(p)
        .map((x, i) => {
          const active = x.status === "Proposed",
            approved = x.status === "Approved";
          return `<div class="tc-item"><div class="row"><small>Milestone ${i + 1} · ${esc(agentName(x.author))} · ${day(x.at)}</small>${pill(x.status, approved ? "good" : "")}</div><p>${esc(x.text)}</p><div class="actions">${active ? action("Approve", "Approve", x.id, "primary") + action("Revise", "Revise", x.id) + action("Withdraw", "Withdraw", x.id) : approved ? action("direct", "Assign work", x.id) + action("Complete", "Mark complete", x.id) + action("Override", "Override", x.id) : ""}</div>${x.history.length ? "<details><summary>Earlier versions</summary>" + x.history.map((h) => "<p>" + esc(h.status + " · " + agentName(h.author)) + "</p>" + esc(h.text)).join("") + "</details>" : ""}</div>`;
        })
        .join("") ||
        empty(
          "Propose a milestone to agree on an outcome. Once approved, you can assign the work here.",
        ),
      action("propose", "Propose milestone", "", "primary"),
    );
  }
  function decisions(p) {
    return panel(
      "Decisions",
      (data().decisions[p.id] || [])
        .slice()
        .reverse()
        .map(
          (x) =>
            '<div class="tc-item"><small>' +
            day(x.at) +
            " · Captain · " +
            esc(x.kind) +
            (x.superseded ? " · Superseded" : "") +
            "</small><p>" +
            esc(x.text) +
            "</p>" +
            (x.reason ? "<p>" + esc(x.reason) + "</p>" : "") +
            (!x.milestone && !x.superseded
              ? action("replace", "Replace decision", x.id)
              : "") +
            "</div>",
        )
        .join("") ||
        empty("Record choices the team should keep in mind. Milestone approvals also appear here."),
      action("decision", "Record decision", "", "primary"),
    );
  }
  function files(p) {
    return panel(
      "Project files",
      (data().files[p.id] || [])
        .map(
          (x) =>
            '<div class="line"><b class="grow">' +
            esc(x.name) +
            "</b><small>" +
            day(x.at) +
            "</small>" +
            action("download", "Download", x.id) +
            "</div>",
        )
        .join("") ||
        empty(
          "Save text files here for your own reference. To share guidance with agents, use the Library.",
        ),
      action("upload", "Add document", "", "primary"),
    );
  }
  let shelf, cache, path="", jump, reply="", paused=false, notify=false;
  const positions=new Map(), threads=new Map();
  function boot(){
    if(cache)return;
    cache="maestro.resume."+JSON.stringify([state.console,state.owner]);
    shelf={pages:{}};
    try{
      for(const item of JSON.parse(sessionStorage.getItem(cache+".outgoing")||"[]")){
        if(/^[a-f0-9]{32}$/.test(item?.body?.client_id)&&typeof item.room==="string"&&typeof item.body.text==="string"){
          item.error="Delivery unconfirmed";
          outgoing.set(item.body.client_id,item);
        }
      }
    }catch{}
    try{
      const saved=JSON.parse(localStorage.getItem(cache));
      if(saved?.at>Date.now()-7*86400000){
        shelf=saved;paused=true;
        for(const [map,items] of [[drafts,saved.drafts],[threads,saved.threads],[positions,saved.positions],[filters,saved.filters]])
          for(const [k,v] of items||[])map.set(k,v);
      }
    }catch{}
    restoreSidebar();
    if(!location.hash){
      const start=shelf.hash||(matchMedia("(max-width:800px)").matches?"#messages":"");
      if(start)window.history.replaceState(null,"",start);
    }
  }
  function persist(){
    if(!cache||!path)return;
    try{
      localStorage.setItem(cache,JSON.stringify({...shelf,hash:path,at:Date.now(),
        drafts:[...drafts],positions:[...positions],threads:[...threads],filters:[...filters]}));
    }catch{}
  }
  function capture(){
    if(!cache||!path||!view.firstChild)return;
    shelf.pages[path]={panel:$(".ds-page")?.scrollTop,y:window.scrollY,filter,review:window.leaderDesk?.reading(),open:Array.from(view.querySelectorAll("details[open]"),liveKey)};
    const log=$("#tc-log"),area=$("#tc-form textarea");
    if(!room||!log)return;
    threads.set(room,thread);
    if(area){
      if(area.value||reply)drafts.set(key(),{text:area.value,reply});
      else drafts.delete(key());
    }
    if(!loaded||paused||log.hasAttribute("aria-busy"))return;
    const top=log.getBoundingClientRect().top;
    const rows=[...log.querySelectorAll("[data-msg],.v2-running[data-stable],.team-fold:not([open])>summary")];
    const first=rows.find(x=>x.getClientRects().length&&x.getBoundingClientRect().bottom>top);
    if(first)positions.set(key(),{stable:first.dataset.stable,id:first.dataset.msg||first.parentElement.querySelector("[data-msg]")?.dataset.msg,
      y:first.getBoundingClientRect().top-top,bottom:log.classList.contains("follow-latest")||log.scrollHeight-log.scrollTop-log.clientHeight<4,
      last:rows.at(-1).dataset.msg,tail:history.at(-1)?.id,notify});
  }
  function snapshot(){capture();persist();}
  let saveTimer;
  document.addEventListener("scroll",e=>{
    if(e.target!==document&&e.target.id!=="tc-log")return;
    clearTimeout(saveTimer);
    saveTimer=setTimeout(()=>{if(!paused)snapshot()},250);
  },true);
  function hide(){if(!paused)snapshot();paused=true;}
  window.addEventListener("pagehide",hide);
  document.addEventListener("visibilitychange",()=>{if(document.hidden)hide();else paused=false;});

  function restore(){
    const initial=!path;
    const changed=path!==location.hash;
    path=location.hash;
    const saved=shelf.pages[path];
    if(document.body.classList.contains("ms-open")){persist();return;}
    if(changed&&saved) view.querySelectorAll("details").forEach((el,i)=>{if(!el.closest("#ds-side"))el.open=saved.open.includes(liveKey(el))||saved.open.includes(i)});
    if(changed){window.scrollTo(0,saved?.y||0);if($(".ds-page"))$(".ds-page").scrollTop=saved?.panel||0;}
    if(initial&&saved?.review)window.leaderDesk?.resume(saved.review);
    persist();
  }
  let stopWatchingLog=()=>{}, scrollingUntil=0;
  // Track intent separately from layout. A streamed paragraph can change the
  // distance from the bottom before the browser dispatches its scroll event.
  function watchLayout(log,follow,latest,target){
    stopWatchingLog();
    let lastTop=log.scrollTop, frame=0;
    const nearEnd=()=>log.scrollHeight-log.clientHeight-log.scrollTop<=3;
    const report=()=>{if(nearEnd())notify=false;latest.hidden=!notify;};
    const adjust=()=>{
      frame=0;
      if(!log.isConnected)return;
      if(follow)log.scrollTop=log.scrollHeight;
      else if(target?.isConnected)log.scrollTop+=target.getBoundingClientRect().top-log.getBoundingClientRect().top-20;
      lastTop=log.scrollTop;report();
    };
    const layout=()=>{if(!frame&&(follow||target))frame=requestAnimationFrame(adjust);};
    const pin=on=>{follow=on;log.classList.toggle("follow-latest",follow);};
    pin(follow);
    const cancel=()=>{target=null;pin(false);};
    const scroll=()=>{
      if(log.scrollTop<lastTop-1||(!nearEnd()&&Math.abs(log.scrollTop-lastTop)>1))cancel();
      if(nearEnd())pin(true);
      lastTop=log.scrollTop;report();
      scrollingUntil=performance.now()+220;
    };
    // Reading a disclosure takes priority over staying pinned to the newest turn.
    const disclose=e=>{
      const head=e.target.closest(".team-fold>summary");
      if(!head)return;
      cancel();
      requestAnimationFrame(()=>{
        if(!head.isConnected)return;
        const offset=head.getBoundingClientRect().top-log.getBoundingClientRect().top;
        if(head.parentElement.open&&offset>log.clientHeight/2)log.scrollTop+=offset-12;
        snapshot();
      });
    };
    log.addEventListener("click",disclose,true);
    const wheel=e=>{if(e.deltaY<0)cancel();};
    const observer=new ResizeObserver(layout);
    const observe=()=>{observer.disconnect();observer.observe(log);for(const child of log.children)observer.observe(child);};
    const changes=new MutationObserver(()=>{observe();layout();});
    changes.observe(log,{childList:true});
    observe();report();layout();
    log.addEventListener("scroll",scroll,{passive:true});
    log.addEventListener("wheel",wheel,{passive:true});
    stopWatchingLog=()=>{
      observer.disconnect();changes.disconnect();cancelAnimationFrame(frame);
      log.removeEventListener("click",disclose,true);
      log.removeEventListener("scroll",scroll);log.removeEventListener("wheel",wheel);
      stopWatchingLog=()=>{};
    };
  }
  function position(log){
    if(!loaded)return;
    const pos=positions.get(key());
    if(restorePlace?.room===room){
      for(const fold of log.querySelectorAll("details[data-stable]"))fold.open=restorePlace.folds.includes(fold.dataset.stable);
      restorePlace=null;
    }
    const rows=Array.from(log.querySelectorAll("[data-msg]"));
    const target=jump?.room===room&&!jump.activity?jump:null;
    const article=rows.find(x=>x.dataset.msg===(target?.id||pos?.id))||
      (!target&&pos?.stable&&log.querySelector('article[data-stable="'+CSS.escape(pos.stable)+'"]'));
    const row=article?.closest(".team-fold:not([open])")?.querySelector("summary")||article;
    const fresh=pos?.last&&pos.last!==rows.at(-1)?.dataset.msg&&pos.tail!==history.at(-1)?.id;
    notify=!!(pos?.notify||fresh&&(paused||!pos?.bottom));
    if(row&&(target||!pos.bottom||notify)){
      log.scrollTop+=row.getBoundingClientRect().top-log.getBoundingClientRect().top-(target?20:pos.y);
      if(target)row.classList.add("tc-highlight");
    }else log.scrollTop=log.scrollHeight;
    if(target)jump=null;
    if(!document.hidden)paused=false;
    const latest=$("#tc-latest");
    watchLayout(log,!(row&&(target||!pos.bottom||notify)),latest,target?row:null);
  }
  function replyBar(){
    const bar=$("#tc-reply");
    if(!bar)return;
    const ref=findMessage(reply);
    const [,pid,k]=room.split("."),shared=!room.startsWith("dm.");
    const recipient=shared&&ref?.author!=="captain"&&!ref?.system?ref?.author:defaultRecipient(room);
    bar.innerHTML=reply?action("cancelReply","↩ "+esc((recipient?"Reply to "+agentName(recipient):"Reply")+
      (shared?" · Shared with "+(data().groups?.[k]?.name||P[pid]?.name):" · Private")+" · "+(ref?.text||"").slice(0,38))+" ×")+
      (!thread&&!ref?.parent?action("thread","Reply in thread",reply,"link"):""):"";
  }
  function suggest(area){
    const menu=$("#tc-suggest");
    const [kind,,id]=room.split(".");
    const ids=kind==="group"?data().groups[id].members:kind==="channel"?topicPeople(P[projectId]).map(a=>a.id):[id];
    const people=ids.map(person).filter(Boolean).map(a=>({name:agentName(a.id),disabled:!canChat(a)}));
    const signature=JSON.stringify(people);
    if(area._roster===signature)return area._choose;
    area._roster=signature;
    let start,index,choices;
    function close(){menu.hidden=true;area.setAttribute("aria-expanded","false");area.removeAttribute("aria-activedescendant");}
    function pick(i){
      const entry=choices[i];
      if(!entry||entry.disabled||(area.maxLength>=0&&area.value.length-area.selectionStart+start+entry.name.length+2>area.maxLength))return;
      area.setRangeText("@"+entry.name+" ",start,area.selectionStart,"end");
      area.focus();area.dispatchEvent(new Event("input",{bubbles:true}));close();
    }
    function draw(){
      menu.innerHTML=choices.map((a,i)=>'<button type="button" role="option" aria-selected="'+(index===i)+'" id="tc-opt-'+i+'" data-index="'+i+'" '+(a.disabled?"disabled":"")+'>'+esc("@"+a.name)+(a.disabled?" · Read only":"")+'</button>').join("");
      menu.hidden=false;area.setAttribute("aria-expanded","true");
      if(index>=0)area.setAttribute("aria-activedescendant","tc-opt-"+index);
    }
    function match(){
      const m=area.value.slice(0,area.selectionStart).match(/(?:^|\s)@([^@\n]*)$/);
      if(!m||area.selectionStart!==area.selectionEnd)return close();
      start=area.selectionStart-m[1].length-1;
      choices=people.filter(a=>a.name.toLowerCase().startsWith(m[1].toLowerCase()));
      if(!choices.length)return close();
      index=choices.findIndex(a=>!a.disabled);draw();
    }
    menu.onpointerdown=e=>e.preventDefault();
    menu.onclick=e=>pick(Number(e.target.dataset.index));
    area.onblur=close;area.onclick=match;
    area.oninput=()=>{sendState(area.form);match();snapshot();};
    if(!menu.hidden)match();
    return area._choose=e=>{
      if(menu.hidden||e.isComposing)return false;
      if(["ArrowDown","ArrowUp"].includes(e.key)){
        do{index=(index+(e.key==="ArrowUp"?-1:1)+choices.length)%choices.length;}while(choices[index].disabled&&choices.some(a=>!a.disabled));
        draw();menu.children[index]?.scrollIntoView({block:"nearest"});
      }else if(e.key==="Escape")close();
      else if(["Tab","Enter"].includes(e.key)&&index>=0)pick(index);
      else return false;
      e.preventDefault();return true;
    };
  }
  function alerts(){
    return (data().alerts||[]).map(x=>{
      const [kind,pid,id]=x.room.split(".");
      const label=kind==="channel"?topicAt(x.room)?.title||P[pid]?.name:kind==="group"?data().groups[id]?.name:"Direct";
      return action("read-source",esc(agentName(x.leader)+" · "+label+" · "+stamp(x.at)+" · "+x.text),x.message);
    }).join("");
  }
  const timeline=(r,before="")=>apiPath(r,r.startsWith("channel.")
    ?"feed/discussion"+(before?"/"+before:"")
    :before?"before/"+before:"messages");

  const later=()=>data().deferred||[];
  const dueCount=()=>later().filter(x=>x.attention).length;
  const laterName=x=>x.when==="sprint"?"Next sprint":x.when==="someday"?"Someday":new Date(x.due*1000).toLocaleString();
  const reports=()=> (state.specialists||[]).flatMap(a=>a.history);
  function formatted(text){
    const inline=s=>esc(s).replace(/\x60([^\x60]+)\x60/g,"<code>$1</code>").replace(/\*\*([^*]+)\*\*/g,"<strong>$1</strong>");
    let html="",list="",table=false;
    function close(){if(list)html+="</"+list+">";list="";}
    for(const line of text.split(/\r?\n/).map(s=>s.trim())){
      if(/^\|.*\|$/.test(line)){
        close();
        if(/^[| :\-]+$/.test(line))continue;
        const cell=table?"td":"th";
        if(!table)html+='<table>';
        table=true;
        html+="<tr>"+line.slice(1,-1).split("|").map(x=>"<"+cell+">"+inline(x.trim())+"</"+cell+">").join("")+"</tr>";
        continue;
      }
      if(table){html+="</table>";table=false;}
      if(!line)continue;
      const item=line.match(/^([-*•]|\d+[.)])\s+(.+)/);
      if(item){
        const next=/^\d/.test(item[1])?"ol":"ul";
        if(next!==list){close();list=next;html+="<"+list+">";}
        html+="<li>"+inline(item[2])+"</li>";
      }else{
        close();
        if(/^#{1,6}\s/.test(line)||/^\*\*[^*]+\*\*:?$/.test(line))html+="<h3>"+inline(line.replace(/^#+\s*/,""))+"</h3>";
        else if(!/^[-*]{3,}$/.test(line))html+="<p>"+inline(line)+"</p>";
      }
    }
    close();return html+(table?"</table>":"");
  }
  const jobName=kind=>kind==="Monitoring"?"Engineering Oversight":kind;
  function feedbackNote(f){
    return (f?.dismissed?"<small>No action needed</small>":"")+(f?.note?'<p><b>Captain correction</b><br>'+esc(f.note)+'</p>':"");
  }
  const privateProjectChat=()=>room.startsWith("dm.")&&room.split(".")[1]!=="all";
  // Streamed and saved replies share a small, escaped subset of Markdown.
  function agentText(text,live=false){
    const inline=line=>(live?esc(line):mark(line)).replace(/\*\*([^*\n]+)\*\*/g,"<strong>$1</strong>");
    const paragraph=body=>'<p'+(live?' class="v2-text"':'')+'>'+inline(body)+'</p>';
    if(!privateProjectChat())return paragraph(text);
    const blocks=[];
    let prose=[],list="",fence="";
    function flush(){
      if(list){blocks.push("</"+list+">");list="";}
      const body=prose.join("\n").replace(/^\n+|\n+$/g,"");
      if(body)blocks.push(paragraph(body));
      prose=[];
    }
    for(const line of String(text).split(/\r?\n/)){
      const marker=line.match(/^\s*(`{3,}|~{3,})/);
      if(marker){
        if(!fence)fence=marker[1];
        else if(marker[1].startsWith(fence))fence="";
      }
      const match=!marker&&!fence&&line.match(/^ {0,3}(?:[-+*•]|(\d{1,9})[.)])\s+(.+)$/);
      if(!match){
        if(list&&!line.trim())continue;
        if(list)flush();
        prose.push(line);
        continue;
      }
      const type=match[1]?"ol":"ul";
      if(type!==list){
        flush();list=type;
        blocks.push("<"+type+' class="chat-list"'+(match[1]&&Number(match[1])!==1?' start="'+Number(match[1])+'"':"")+">");
      }
      blocks.push("<li>"+inline(match[2])+"</li>");
    }
    flush();
    return blocks.join("");
  }
  function working(m,last){
    if(!privateProjectChat()||m!==last||m.author!=="captain"||m.error||
      !(m.local||["waiting","delivering","answering"].includes(m.status)))return "";
    return '<div class="tc-working" role="status"><span aria-hidden="true"></span>'+
      esc(agentName(room.split(".")[2]))+' is working…</div>';
  }
  function sendState(form){
    const submit=form?.querySelector('[type="submit"]');
    if(submit)submit.disabled=privateProjectChat()&&!form.querySelector("textarea").value.trim();
  }
  function messageBody(m){
    if(m.oversight&&m.text.length>3000){
      return '<details data-stable="oversight-'+esc(m.id)+'"><summary>Read full note to the Leader</summary><p>'+mark(m.text)+'</p></details>';
    }
    return reportCard(m)||(m.author==="captain"?"<p>"+mark(m.text)+"</p>":agentText(m.text));
  }
  function reportCard(m){
    if(!m.system)return "";
    const row=reports().find(x=>m.report_id&&x.id===m.report_id);
    if(!row)return "";
    const parts=["",agentName(row.agent||m.author),row.kind,row.answer];
    const model=m.report_model||row.model||"";
    const flag=false;
    const summary=(row.answer||"").trim();
    return '<section class="sr-card"><b>'+esc(parts[1]+" · "+jobName(parts[2]))+'</b> '+(flag&&!m.feedback?.dismissed?pill("Attention","warn"):"")+feedbackNote(m.feedback)+
      '<small>'+esc(model)+'</small><div class="sr-excerpt">'+(m.feedback?.note?"Original available in report":esc(summary.slice(0,148)+(summary.length>148?"…":"")))+'</div>'+
      '<button class="link" type="button" data-talk="report" data-value="'+esc(m.id)+'">View report</button>'+
      (m.report_id&&m.report_status!=="Failed"?action(m.feedback?.dismissed?"restore":"dismiss",m.feedback?.dismissed?"Restore":"No action needed",m.id)+action("correct","Correct record",m.id):"")+'</section>';
  }
  function openReport(row){
    const group=row.comparison||row.id;
    const options=reports().filter(x=>x.id===group||x.comparison===group);
    const switcher=options.length>1?'<div class="sr-tabs">'+options.map(x=>'<button type="button" data-sr="'+esc(x.id)+'" aria-pressed="'+(x.id===row.id)+'">'+esc(x.model+(x.id===group?" · Original":""))+'</button>').join("")+'</div>':"";
    show(esc(jobName(row.kind)),'<div class="sr-body">'+switcher+'<small>'+esc([P[row.project]?.name,row.model,row.reasoning,new Date(row.at*1000).toLocaleString()].filter(Boolean).join(" · "))+'</small>'+
      (row.comparison?'<small>Same sprint evidence · comparison run</small>':"")+feedbackNote(row.feedback)+(row.feedback?.note?"<b>Original report</b>":"")+formatted(row.answer)+(row.contributors||[]).map(c=>'<details><summary>'+esc(c.role+" · "+c.status)+'</summary><small>'+esc(c.model)+'</small>'+formatted(c.answer||"No independent report available.")+'</details>').join("")+(row.coverage?'<details><summary>Evidence coverage</summary><p>'+esc(row.coverage)+'</p><small>Matched line references do not confirm a defect.</small></details>':"")+'</div>',"");
    modal.querySelectorAll("[data-sr]").forEach(b=>b.onclick=()=>openReport(options.find(x=>x.id===b.dataset.sr)));
  }
  const moreActions=id=>'<button type="button" class="link tc-quick" aria-label="Message actions" aria-haspopup="dialog" data-talk="quick" data-value="'+esc(id)+'">•••</button>';
  const findMessage=id=>history.find(x=>x.id===id)||kept.find(x=>x.id===id)||Array.from(outgoing.values()).find(v=>v.room===room&&v.saved?.id===id)?.saved||(threadSource?.room===room&&threadSource.message.id===id?threadSource.message:null);
  let threadSource=null;
  function quick(m,anchor,create=false){
    if(!m)return;
    const p=P[room.split(".")[1]],canWork=vals(P).some(x=>x.status==="active");
    const choice=(op,label)=>action(op,label,m.id,"");
    const menu=create?
      (canWork?choice("convert","Assignment")+choice("createIssue","GitHub issue"):"")+
      (canWork?choice("splitTopic","Conversation"):"")+
      choice(m.decision?"read-unrecord":"read-record",m.decision?"Remove decision marker":"Decision record"):
      (m.usage_failure&&m.status==="failed"?choice("retry","Retry unanswered message")+choice("cancel","Dismiss failed request"):"")+
      ($("#tc-form")?choice("reply","Reply"):"")+
      (!thread&&!m.parent&&!m.system&&$("#tc-form")?choice("thread",loadedMessages().some(x=>x.parent===m.id)?"Open thread":"Start thread"):"")+reading.discussionActions(m)+choice("defer","Remind me")+choice("copyMessage","Copy text")+choice("other","Create…");
    window.chatView.sheet(create?"Create from message":"Message actions",menu,"sheet",anchor);
  }
  function sprintNotice(project=""){
    const n=later().filter(x=>!x.sent&&x.when==="sprint"&&(!project||x.project===project)).length;
    return n?'<a class="line" href="#'+(project?esc(project)+'/':'')+'deferred"><b>Review for next sprint</b>'+count(n)+'</a>':"";
  }
  function deferredPage(project=""){
    const rows=later().filter(x=>!project||x.project===project);
    const groups=[["Due now",x=>x.attention],["With Leader",x=>!x.attention&&x.sent],
       ["Scheduled",x=>!x.attention&&!x.sent&&x.due],["Next sprint",x=>!x.attention&&!x.sent&&x.when==="sprint"],
       ["Someday",x=>!x.attention&&!x.sent&&x.when==="someday"]];
    function card(x){
      const [kind,,who]=x.room.split(".");
      const where=[P[x.project]?.name,kind==="group"?data().groups[who]?.name:kind==="dm"?"Direct · "+agentName(who):"Project",x.parent?"Thread":""].filter(Boolean).join(" · ");
      const owner=x.leader?agentName(x.leader):"Me";
      return '<article class="df-card"><small>'+esc(where)+'</small><b>'+esc(owner+" · "+(x.status==="Saved"?laterName(x):x.status))+'</b>'+
        '<p>'+esc((x.system?"Update":agentName(x.author))+" · "+x.preview)+'</p><small>'+esc(day(x.at)+" · "+stamp(x.at))+'</small>'+
        '<div class="actions">'+action("dfOpen","Open original",x.id)+
        (x.sent?action("dfReply","Follow-up",x.id):action("dfEdit","Change",x.id)+
         (!x.attention?action("dfNow",x.leader?"Ask now":"Bring forward",x.id):""))+
        action("dfDone",x.sent?"Clear":"Done",x.id)+'</div></article>';
    }
    return (project?'<h2 class="ux-section-title">Deferred</h2>':title("Deferred","Reminders and private Leader follow-ups."))+
      (rows.length?groups.map(([label,test])=>{const items=rows.filter(test);
        return items.length?panel(label+(label==="Next sprint"?" · Review at planning":""),items.map(card).join("")):"";}).join(""):empty("Nothing deferred here. Choose Remind me from a message’s ••• menu."));
  }
  async function saveLater(d){
    await request("POST","deferred",d);
    modal.close();await refresh(true);
    toast(d.action==="done"?"Cleared from Deferred.":"Saved in Deferred.");
  }
  function deferForm(r,m,old){
    const pid=r.split(".")[1],p=P[pid];
    const lead=p?.lead||state.leadership.primary;
    const available=lead&&A[lead]?.enabled&&canChat(A[lead])&&(!p||p.status==="active");
    const owners=[{id:"me",name:"Remind me"}];
    if(available&&old?.leader)owners.push({id:lead,name:"Ask "+agentName(lead)+" to follow up"});
    const now=new Date();
    const times=[["today","Later today"],["tomorrow","Tomorrow at 9 AM"],["week","Next Monday at 9 AM"],["sprint","Next sprint"],["someday","Someday"],["custom","Custom date and time"]].map(([id,name])=>({id,name}));
    const folders=vals(P).filter(x=>x.status!=="archived");
    if(!p&&!folders.length)throw Error("Create a project to file this reminder.");
    const folder=p?"":select("folder","File privately under",[{id:"none",name:"Choose project"},...folders],old?.folder||"none");
    show("Remind me",'<div class="df-preview">'+esc(m.text)+'</div>'+folder+
      (owners.length>1?select("owner","For",owners,old?.leader||"me"):'<input type="hidden" name="owner" value="me"><small>Private reminder only. No work will start.</small>')+
      select("when","When",times,old?.due?"custom":old?.when||"tomorrow")+
      '<label id="df-date">Local date and time<input type="datetime-local" name="date"></label><small id="df-time"></small>'+
      '<div id="df-share">'+check("share","Share this message with "+agentName(lead)+" in private chat for a reply. No assignment will start.","yes",false)+'</div>',
      "Save",async d=>{
        const leader=d.owner==="me"?"":d.owner;
        await saveLater({action:"save",id:old?.id||"",version:old?.version||0,room:r,message:m.id,folder:p?.id||d.folder,leader,share:!!leader&&d.share==="yes",when:d.when,due:due()});
      });
    const f=modal.querySelector("form").elements;
    if(old?.due){
      const t=new Date(old.due*1000);
      f.date.value=new Date(t.getTime()-t.getTimezoneOffset()*60000).toISOString().slice(0,16);
    }
    function due(){
      const t=new Date(now);
      switch(f.when.value){
        case "custom":return Date.parse(f.date.value)/1000||0;
        case "today":return Math.floor(Math.min(t.getTime()+7200000,t.setHours(23,59,59,0))/1000);
        case "tomorrow":t.setDate(t.getDate()+1);break;
        case "week":t.setDate(t.getDate()+((8-t.getDay())%7||7));break;
        default:return 0;
      }
      return t.setHours(9,0,0,0)/1000;
    }
    function update(){
      const share=f.owner.value!=="me",custom=f.when.value==="custom";
      $("#df-date").hidden=!custom;f.date.required=custom;
      $("#df-share").hidden=!share;f.share.required=share;
      const at=due();
      $("#df-time").textContent=at?new Date(at*1000).toLocaleString():custom?"Uses this device’s local time.":f.when.value==="sprint"?"Review in Deferred at sprint planning.":"Keep for later until you bring it forward.";
    }
    f.when.onchange=f.owner.onchange=f.date.oninput=update;update();
  }
  async function deferredAction(op,id){
    const x=later().find(x=>x.id===id);
    if(!x)throw Error("Reminder changed. Reopen Deferred.");
    if(op==="dfDone"||op==="dfNow"){
      const done=op==="dfDone";
      return show(done?"Clear reminder":"Bring forward",'<p>'+esc(done?(x.sent?"Clear this reminder? A follow-up already sent stays in chat.":"Remove this reminder and cancel any scheduled follow-up?"):x.leader?"Send the selected message to "+agentName(x.leader)+" now?":"Mark this reminder due now?")+'</p>',done?"Clear":"Continue",()=>saveLater({id,version:x.version,action:done?"done":"now"}));
    }
    const r=op==="dfReply"?x.dest:x.room;
    const entry=await request("GET",apiPath(r,"entry/"+(op==="dfReply"?(x.response||x.sent):x.message)));
    if(op==="dfEdit")return deferForm(r,entry,x);
    if(entry.discussion_state==="history")return reading.readPast(r,entry.id);
    if(entry.activity||entry.cleared)return show("Saved original",'<p class="op-text">'+esc(entry.text)+'</p>',"");
    jump={room:r,id:entry.id,parent:entry.parent};
    const [kind,pid,who]=r.split(".");
    location.hash=kind==="channel"?destination(pid,who):kind==="group"?"messages/group/"+who:"messages/"+who+"/"+pid;
  }
  function chat(r, p, left, name, sub) {
    if(/^(dm|group)\.all\./.test(r))shelf.outside=r;
    if (room !== r) {
      stopWatchingLog();
      room = r;
      thread = threads.get(r)||"";
      focus=null;
      history = [];kept = [];
      revision = "";
      loaded = false;
      more = false;

    }
    const segments=parts();
    if(restorePlace?.room===r){
      thread=restorePlace.thread;
      threads.set(r,thread);
      filters.set(r,restorePlace.filter);
      if(restorePlace.position)positions.set(room+"|"+thread,restorePlace.position);
      jump=null;
    }else if(segments[3]==="focus"&&segments[4]&&location.hash!==path&&/^[a-f0-9]{12}$/.test(segments[4])){
      jump={room:r,id:segments[4],parent:data().requests?.find(q=>q.message===segments[4])?.parent||cue(r)?.parent||""};
    }
    if(jump?.room===r){
      thread=jump.parent;
      if(wide()&&thread){
        (shelf.branches??={})[r]=thread;
        jump={...jump,child:jump.id,id:thread,parent:""};thread="";
      }
      filters.delete(r);revision="";
    }
    if(thread&&wide()){
      (shelf.branches??={})[r]=thread;
      threads.delete(r);thread="";
    }
    const [kind, , key] = r.split("."),
      publicRoom = kind === "channel" || kind==="group",
      group=kind==="group"?data().groups[key]:null,
      roster=group?.members||p?.team||[],
      agent = person(key);
    const topic=topicAt(r);
    const unavailable=!publicRoom&&!canChat(agent);
    const blocked =
      unavailable ||
      p?.status === "archived" ||
      (group && p && roster.some(id=>!topicPeople(p).some(a=>a.id===id))) ||
      (!publicRoom && p && !topicPeople(p).some(a=>a.id===key));
    const hint = publicRoom
      ? esc(agentName(defaultRecipient(r)))+" replies by default. Type @ to ask someone else."
      : agent?.history ? "Private reply using "+esc(agent.model) : !ready(agent)
        ? "The agent is unavailable."
        : "Replies use your model account.";
    const desktop=left===null;
    const form = topic?.state==="Completed"?'<div class="tc-block">Completed · '+action("topicState","Reopen conversation","Active")+'</div>':blocked
      ? '<div class="tc-block">Read only · ' +
        (unavailable ? "This agent is unavailable in this build." : p?.status === "archived"
          ? "Archived project"
          : group
            ? "Project membership changed. Start a new group."
            : "A current member with an enabled CLI is required.") +
        "</div>"
      : `<div id="tc-reply"></div><form id="tc-form" data-stable="${esc(thread)}"><div id="tc-suggest" role="listbox" aria-label="Participants" hidden></div>${desktop&&publicRoom?dbtn("mention","Mention a participant","message-square"):""}<textarea aria-controls="tc-suggest" aria-autocomplete="list" aria-expanded="false" aria-label="${topic ? "Message conversation" : "Message"}" rows="2" required placeholder="${thread ? "Reply in thread" : publicRoom ? (group?"Message group":topic?"Message conversation":"Message project") : "Write to " + esc(agent.name)}"></textarea><div class="row"><button class="primary" aria-label="Send" type="submit">${desktop?glyph("send"):"Send"}</button></div><small>${hint}</small></form>`;
    const toolbar=options(p,r)+(publicRoom?filterButton()+(group?action("participants","Members"):""):"")+
      (r.endsWith(".general")?action("tidy","Hide read history"):"");
    return `<div class="tc-shell" data-stable="${esc(r)}" data-kind="${kind}">${left||""}<div class="tc-chat"><div class="tc-head"><div class="grow"><h2>${esc(name)}</h2>${!publicRoom&&!blocked?window.maestroSession?.modelButton(r,agent)||"":""}<small>${esc(sub)}</small>${desktop?workHeader(r):""}</div>${desktop?deskHeader(p,toolbar):'<details class="read-wide"><summary aria-label="Chat actions">Chat actions</summary><div>'+reading.controls(room)+projectControls(p)+(wide()?toolbar:"")+'</div></details>'+(wide()?"":toolbar)}</div><div id="topic-live" role="status">${topic?.working?.length?esc(topic.working.filter(v=>!v.toLowerCase().endsWith("queued")&&!v.includes("is responding")).join(" · ")):""}</div><div id="tc-thread"></div><div class="tc-new"><button id="tc-latest" type="button" data-talk="latest" hidden>New messages ↓</button></div><div id="tc-log" aria-label="Messages" role="log"></div>${form}</div><div id="tc-branch" role="complementary" aria-label="Follow-up" hidden></div></div>`;
  }
  function speakerColor(id){
    const a=person(id);
    if(a?.role==="Leader")return 0;
    const roster=[...vals(A).filter(v=>v.role==="Developer"),
      ...(state.specialists||[]),...vals(A).filter(v=>v.role!=="Developer"&&v.role!=="Leader"&&v.runtime!=="Host inventory")];
    return 1+Math.max(0,roster.indexOf(a))%4;
  }
  function agentByline(id,at,actions=""){
    const face=privateProjectChat()&&person(id)?avatar(person(id)):"";
    return '<div class="tc-author">'+face+'<b>'+esc(agentName(id))+'</b>'+actions+'</div>';
  }
  function completionCard(m){
    const v=m.completion,close=topicAt(room)?"Close conversation":"Acknowledge";
    const team=v.team.map(esc).join(" · ");
    const link=v.url?'<a href="'+esc(v.url)+'" target="_blank" rel="noopener noreferrer">View changes ↗</a>':"";
    return '<article class="done-card" data-msg="'+esc(m.id)+'" aria-label="Sprint completed">'+
      '<div class="done-top"><span aria-hidden="true">✓</span><b>Sprint '+v.number+' completed</b><time>'+esc(day(v.at))+'</time></div>'+
      '<h3>'+esc(v.title)+'</h3><p>'+esc(v.summary)+'</p>'+
      (v.notes.length?'<section><b>Deferred or unverified</b><p>'+esc(v.notes.join(" "))+'</p></section>':"")+
      '<div class="done-meta">'+(team?'<div>Delivered by <strong>'+team+'</strong></div>':"")+
      (v.signed?'<div>Approved by <strong>'+esc(agentName(m.author))+'</strong></div>':"")+
      '<div>'+esc(v.delivery)+(v.commit?" · "+esc(v.commit.slice(0,7)):"")+'</div></div>'+
      '<div class="done-links">'+link+'<button data-talk="outcomeReport" data-value="'+esc(m.id)+'">Sprint report</button></div>'+
      (v.closed?'<small>✓ Closed</small>':action("closeOutcome",close,m.id,"done-close"))+'</article>';
  }
  // A branch uses the room's existing parent link and has its own draft.
  const branchId=()=>wide()&&!thread?shelf?.branches?.[room]||"":"";
  const branchKey=id=>room+"|"+id;
  function openBranch(id,respond=""){
    snapshot();
    (shelf.branches??={})[room]=id;
    if(respond)drafts.set(branchKey(id),{text:"",...drafts.get(branchKey(id)),reply:respond});
    persist();drawLog();
    if(id)$("#tc-branch textarea")?.focus({preventScroll:true});
    else $("#tc-form textarea")?.focus({preventScroll:true});
  }
  function branchBar(panel,id){
    const ref=drafts.get(branchKey(id))?.reply,source=ref&&findMessage(ref);
    panel.querySelector(".branch-reply").innerHTML=source?action("cancelBranch","↩ "+esc(source.text.slice(0,48))+" ×"):"";
  }
  function drawBranch(messages){
    const panel=$("#tc-branch");
    if(!panel)return;
    const id=branchId(),root=id&&(messages.find(m=>m.id===id)||findMessage(id));
    if(!id||!root){panel.hidden=true;panel.replaceChildren();delete panel.dataset.root;return;}
    const editable=!!$("#tc-form");
    const fresh=panel.dataset.root!==id||!!panel.querySelector("form")!==editable;
    if(fresh){
      panel.hidden=false;
      panel.dataset.root=id;
      panel.innerHTML='<div class="branch-head"><strong>Follow-up</strong>'+action("closeBranch","×")+'</div>'+
        '<button type="button" class="branch-root" data-talk="original" data-value="'+esc(id)+'"></button>'+
        '<div id="tc-branch-log" data-root="'+esc(id)+'" role="log" aria-label="Follow-up replies"></div>'+
        (editable?'<div class="branch-reply"></div><form id="branch-form"><textarea rows="1" aria-label="Reply in thread" placeholder="Reply in thread" required></textarea><button type="submit" aria-label="Send reply">'+glyph("send")+'</button></form>':"");
      panel.querySelector("[data-talk=closeBranch]").setAttribute("aria-label","Close follow-up");
      if(editable){
        const form=panel.querySelector("form"),area=form.querySelector("textarea"),k=branchKey(id);
        area.value=drafts.get(k)?.text||"";
        sendState(form);
        area.oninput=()=>{
          sendState(form);
          drafts.set(k,{...drafts.get(k),text:area.value});
          area.style.height="auto";area.style.height=Math.min(145,area.scrollHeight)+"px";persist();
        };
        area.onkeydown=e=>{
          if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit();}
        };
        form.onsubmit=send;
      }
    }
    const origin=panel.querySelector(".branch-root");
    if(origin.textContent!==root.text)origin.textContent=root.text;
    if(editable)branchBar(panel,id);
    const log=panel.querySelector("#tc-branch-log"),rows=messages.filter(m=>m.parent===id);
    const pin=fresh||log.scrollHeight-log.clientHeight-log.scrollTop<5;
    const html=rows.map((m,i)=>{
      const mine=m.author==="captain",ref=m.reply_to&&m.reply_to!==id&&m.reply_to!==rows[i-1]?.id&&findMessage(m.reply_to);
      const actions=m.local?"":moreActions(m.id);
      const quoted=ref?action("branchJump","↩ "+esc(ref.text.slice(0,90)),ref.id,"tc-quote"):"";
      const stream=m.turn_id?'<div class="v2-items" data-v2-key="'+esc(m.session_id+":"+m.turn_id)+'"></div>':"";
      const pending=m.local&&m.error?esc(m.error)+action("retrySend","Retry",m.client_id)+action("discardSend","Dismiss",m.client_id):
        m.status==="failed"&&!m.usage_failure?esc(m.failure||"No reply received")+action("retry","Retry",m.id):"";
      return '<article class="tc-msg '+(mine?"from-owner":"from-agent")+'" data-msg="'+esc(m.id)+'" data-color="'+speakerColor(m.author)+'" '+
        (m.turn_id?'data-stable="turn-'+esc(m.session_id+":"+m.turn_id)+'"':"")+'><div class="grow"><div class="message-bubble">'+
        (mine?actions:agentByline(m.author,m.at,actions))+quoted+stream+messageBody(m)+requestActions(m)+pending+'</div>'+working(m,rows.at(-1))+'</div></article>';
    }).join("");
    window.livePatch(log,html+(window.maestroSession?.preserve(log,room,"",rows)||""));
    const target=jump?.room===room&&jump.child&&log.querySelector('[data-msg="'+CSS.escape(jump.child)+'"]');
    if(target)target.scrollIntoView({block:"center"});
    else if(pin)log.scrollTop=log.scrollHeight;
  }

  function drawLog() {
    const log = $("#tc-log");
    if (!log) return;
    const root = thread&&findMessage(thread);
    const header=$("#tc-thread");
    const general=loaded&&isGeneral()&&!thread;
    reading.trackTopics(general?room:"",describeView);
    for(const el of Array.from(header.children)){
      if(!el.matches(".v2-sessions,.v2-pending")&&!(general&&el.id==="tc-visibility"))el.remove();
    }
    if(thread)header.insertAdjacentHTML("afterbegin",action("back","← Back to conversation"));
    $("#tc-thread").insertAdjacentHTML("beforeend",reading.back());
    if(general&&!$("#tc-visibility"))header.insertAdjacentHTML("afterbegin",'<div id="tc-visibility" hidden></div>');
    const selected=members();
    const messages=loadedMessages();
    for(const item of outgoing.values()){
      if(item.room!==room)continue;
      const id=item.body.client_id;
      if(history.some(m=>m.client_id===id||m.id===item.saved?.id)){
        outgoing.delete(id);saveOutgoing();continue;
      }
      messages.push(item.saved||{...item.body,id:"local-"+id,author:"captain",seen:true,at:item.at,local:true,error:item.error});
    }
    const inside=messages.filter(x=>{
      if(thread)return x.id===thread||x.parent===thread;
      if(x.parent&&x.parent===branchId())return false;
      if(x.completion)return true;
      if(selected.length)return x.author==="captain"||selected.includes(x.author);
      return x.following||x.discussion_protected||!x.parent||!history.some(y=>y.id===x.parent);
    });
    if(root&&!inside.some(x=>x.id===root.id))inside.unshift(root);
    const internal=m=>!!(m?.discussion_id&&!m.following&&!thread&&!selected.length&&!showingAll(room)&&
      (!isGeneral()||m.discussion_state==="resolved"));
    const same=(a,b)=>internal(a)&&internal(b)&&a.discussion_id===b.discussion_id&&day(a.at)===day(b.at);
    const firstNew=inside.find(m=>!m.seen&&!internal(m));
    let prev;
    const rendered =
      (earlierCount() ? action("older", "Load earlier messages ("+earlierCount()+" remaining)") : "") +
      (inside
        .map((m,i) => {
          const date = day(m.at);
          const grouped =
            prev && (!internal(m)&&!internal(prev)||same(m,prev)) && !m.activity_quote &&
            !prev.system && !m.system && prev.author === m.author &&
            m.at - prev.at < 240 &&
            date === day(prev.at) &&
            prev.intent === m.intent;
          let head =
            !prev || date !== day(prev.at)
              ? '<div class="tc-day">' + (!wide()&&date===day(Date.now()/1000)?"Today":date) + "</div>"
              : "";
          if(m.completion){prev=null;return head+completionCard(m);}
          const fold=internal(m),start=fold&&!same(m,inside[i-1]),end=fold&&!same(m,inside[i+1]);
          let close="";
          if(start){
            let n=1;
            while(same(m,inside[i+n]))n++;
            const items=inside.slice(i,i+n),last=items.at(-1);
            const names=[...new Set(items.map(v=>agentName(v.author)))].join(", ");
            const issue=items.some(v=>v.status==="failed"&&!v.usage_failure)?'<b class="fold-failed">Delivery failed</b>':"";
            const label=isGeneral()?"Resolved":m.request?"Earlier question":"Team discussion";
            const countLabel=n+(n===1?" message":" messages");
            head+='<details class="team-fold" data-stable="team-'+esc(m.id)+'"><summary>'+
              '<span class="fold-who"><strong title="'+esc(names)+'">'+esc(names)+'</strong>'+
              (isGeneral()?'<span class="fold-old">Resolved</span>':"")+issue+'</span>'+
              (isGeneral()?reading.caption(items):'<span class="fold-copy">'+label+'</span>')+
              '<span class="fold-meta"><span title="'+label+' · '+countLabel+'" aria-label="'+countLabel+'">'+glyph("message-square")+n+'</span>'+
              '<time title="'+esc(day(last.at))+'">'+esc(stamp(last.at))+'</time></span></summary>'+
              (isGeneral()?'<div class="resolved-actions"><small>Moves to History '+esc(day(m.history_at)+" · "+stamp(m.history_at))+'</small>'+
                reading.discussionActions(m)+'</div>':m.request?"":reading.cmd("follow","Follow discussion",m.discussion_id,"link"));
          }
          if(end)close="</details>";
          if(firstNew===m)head+='<div class="chat-unread">New messages</div>';

          prev = m;
          const captain = m.author === "captain" && !m.system;
          const replies = messages.filter((x) => x.parent === m.id);
          const turn=info(room).leader_turns?.[m.id];
          const status = turn?(turn==="running"?agentName(m.target)+" is working on this":""):{
            answering: person(m.target)?.session_available ? "" : agentName(m.target) + " is responding",
            failed: m.usage_failure?"":m.failure || "No reply received",
            cancelled: "Reply cancelled",
          }[m.status];
          const job=m.spoken_for&&state.jobs[m.spoken_for[0]];
          const linkedReply=job?.reply_ids?.find(id=>history.some(v=>v.id===id));
          const sourceId=m.reply_to||m.parent||linkedReply;
          const ref=sourceId&&findMessage(sourceId);
          const quote=m.activity_quote?'<div class="tc-quote">↩ Earlier record · '+esc(m.activity_quote)+'</div>':
            sourceId&&sourceId!==inside[i-1]?.id&&sourceId!==thread&&m.id!==thread?action("original",'<b>↩ '+esc(ref?agentName(ref.author):"Original message")+'</b>'+
              (ref?'<span>'+esc(ref.text.length<=132?ref.text:ref.text.slice(0,131).replace(/\s+\S*$/,"")+"…")+'</span>':""),sourceId,"tc-quote"):"";
          const last=replies.at(-1);
          const controls=!thread&&last?action("thread",'<span class="branch-mark" aria-hidden="true"></span><b>'+
            replies.length+(replies.length===1?" reply":" replies")+'</b>'+count(replies.filter(x=>!x.seen&&(!x.discussion_id||x.following)).length)+
            '<span class="branch-preview">'+esc(agentName(last.author)+" · "+last.text.slice(0,80))+'</span>',m.id,"branch-link"):"";
          const failed=m.local&&m.error?'<div class="tc-status" role="alert">'+esc(m.error)+
            action("retrySend","Retry",m.client_id)+action("discardSend","Dismiss",m.client_id)+'</div>':"";
          const actions=(m.local?'<span class="local-send" aria-label="'+(m.error?"Unconfirmed":"Sending")+'">'+(m.error?"!":"◷")+'</span>':moreActions(m.id));
          const byline=captain?actions:!m.system?agentByline(m.author,m.at,actions):
            '<div class="tc-author"><b>'+(m.followup?"Deferred follow-up":"Project update")+
            '</b><time>'+stamp(m.at)+'</time>'+actions+'</div>';
          return (
            head +
            `<article class="tc-msg ${m.system?"tc-update":""} ${captain ? "from-owner" : "from-agent"} ${grouped ? "grouped" : ""}" ${m.turn_id?'data-stable="turn-'+esc(m.session_id+":"+m.turn_id)+'"':""} data-msg="${m.id}" data-color="${speakerColor(m.author)}"><div class="grow"><div class="message-bubble">${byline}${quote}${m.decision?pill("Decision","good"):""}${m.request?.state==="open"?pill("Needs you","warn"):""}${m.linked_job?pill("Assigned","good"):""}${m.turn_id?'<div class="v2-items" data-v2-key="'+esc(m.session_id+":"+m.turn_id)+'"></div>':""}${messageBody(m)}${requestActions(m)}${m.following?reading.cmd("unfollow","Unfollow discussion",m.discussion_id,"link"):""}${window.leaderDesk?.inline(m.review) || ""}${status ? '<div class="tc-status">' + esc(status) + (m.status === "failed" ? action("retry", "Retry", m.id) + action("cancel", "Dismiss", m.id) : turn || m.status === "cancelled" ? "" : action("cancel", "Cancel reply", m.id)) + "</div>" : ""}${failed}</div>${working(m,inside.at(-1))}${controls}</div></article>`+close
          );
        })
        .join("") || (loaded && !selected.length && !thread && room.startsWith("channel.") && room.endsWith(".general") && Object.values(state.operations?.plans||{}).some(x=>x.project===projectId&&x.state==="Attention")
          ? '<div class="empty">No messages yet.<br>'+link(projectId+"/assignments","View work queue")+'</div>'
          : empty(loaded ? (selected.length?"No matching messages in this view.":"No messages yet.") : "Loading messages…")));
    const running=window.maestroSession?.preserve(log,room,thread,inside,selected)||"";
    if(log.lastMessages!==rendered||running||log.querySelector(".v2-running")){
      window.livePatch(log,rendered+running);
      log.lastMessages=rendered;
    }
    drawBranch(messages);
    for(const fold of log.querySelectorAll(".team-fold")){
      if(jump&&Array.from(fold.querySelectorAll("[data-msg]")).some(el=>el.dataset.msg===jump.id))fold.open=true;
    }
    filterLog();
    reading.watchCaptions(log);
    if (thread && !root && more)
      $("#tc-thread").insertAdjacentHTML(
        "beforeend",
        "<small>Load earlier messages to see the original post.</small>",
      );
    window.chatView.decorate(loaded);
    window.maestroSession?.attach(log,room,person(room.split(".")[2]),thread,selected,info(room).limits,messages);
    log.removeAttribute("aria-busy");replyBar();position(log);
    watch?.disconnect();
    const unread=inside.concat(branchId()?messages.filter(x=>x.parent===branchId()):[]).filter(x=>!x.seen);
    if (unread.length) {
      const r = room;
      watch = new IntersectionObserver(
        (entries) => {
          if (document.hidden || modal.open || $("#mc-panel")?.open || r !== room) return;
          const ids = entries
            .filter((e) => e.isIntersecting && e.target.isConnected)
            .map((e) => e.target.dataset.msg);
          if (ids.length)
            request("PUT", apiPath(r, "seen"), { ids })
              .then(() => {
                if (r === room)
                  for (const x of loadedMessages())
                    if (ids.includes(x.id)) x.seen = true;
              })
              .catch(() => {});
        },
        { root: branchId()?null:log },
      );
      for (const m of unread) {
        const el = document.querySelector('#tc-log [data-msg="'+m.id+'"],#tc-branch-log [data-msg="'+m.id+'"]');
        if (el) watch.observe(el);
      }
    }
  }
  function remember() {
    if($("#ds-list")&&!deskPrefs().closed)sideOffset=$("#ds-list").scrollTop;
    snapshot();
    const area=$("#tc-form textarea");
    focus=area&&area===document.activeElement?[area.selectionStart,area.selectionEnd]:null;
    watch?.disconnect();
    generation++;
  }
  async function update() {
    const token = ++generation;
    if (!$("#tc-log")) {
      reading.watchCaptions(null);
      reading.trackTopics(null);
      stopWatchingLog();
      window.maestroSession?.close();
      paused=false;
      window.chatView.setup();
      room = "";
      thread = "";
      history = [];kept = [];
      return;
    }
    const form = $("#tc-form"),
      draft = drafts.get(key());
    if (form) {
      const area = form.querySelector("textarea");
      if (draft) {
        if(area.value!==(draft.text||""))area.value=draft.text||"";
      }
      reply=draft?.reply||"";
      const choosing=suggest(area);
      if (focus && document.activeElement!==area) {
        area.focus({ preventScroll: true });
        area.setSelectionRange(...focus);
      }
      form.onsubmit = send;
      sendState(form);
      area.onkeydown = (e) => {
        if(choosing(e))return;
        if (!window.chatView.isChat() && e.key === "Enter" && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          form.requestSubmit();
        }
      };
    }
    window.chatView.setup(thread);
    if(!loaded||revision===JSON.stringify(info(room)))drawLog();
    else $("#tc-log").setAttribute("aria-busy","true");
    return syncLog(token);
  }
  async function syncLog(token) {
    const signature = JSON.stringify(info(room));
    if (loaded && revision === signature) return;
    let page;
    try{page=await request("GET", timeline(room));}
    catch(e){
      if(token===generation&&loaded)drawLog();
      throw e;
    }
    if (token !== generation) return;
    messageTotal=page.total??page.messages.length;
    kept=page.kept||[];
    const cut = room.startsWith("channel.")&&revision&&JSON.parse(revision).cleared!==info(room).cleared?-1:history.findIndex((m) => m.id === page.messages[0]?.id);
    const prior=revision&&JSON.parse(revision);
    if(cut>0&&prior&&prior.view_revision===info(room).view_revision&&
       prior.discussions===info(room).discussions&&prior.feedback===info(room).feedback)
      history=history.slice(0,cut).concat(page.messages);
    else {
      history = page.messages;
      more = page.more;
    }
    if(thread&&!history.some(x=>x.id===thread)){
      const entry=await request("GET",apiPath(room,"entry/"+thread));
      if(token!==generation)return;
      if(entry.activity||entry.cleared)threadSource={room,message:entry};
    }
    const wanted=[branchId(),jump?.room===room&&!jump.activity?jump.id:positions.get(key())?.id,threadSource?.room===room&&threadSource.message.id===thread?"":thread,reply].filter(Boolean);
    while(more&&history.length&&wanted.some(id=>!history.some(m=>m.id===id)&&!kept.some(m=>m.id===id))){
      const older=await request("GET",timeline(room,history[0].id));
      if(token!==generation)return;
      if(!older.messages.length)break;
      history=older.messages.concat(history);more=older.more;
    }
    loaded = true;
    revision = signature;
    if(isGeneral()&&jump?.room===room&&jump.id&&!jump.activity&&!findMessage(jump.id)){
      const entry=await request("GET",apiPath(room,"entry/"+jump.id)).catch(()=>null);
      if(token!==generation)return;
      if(entry?.discussion_state==="history"){
        jump=null;thread="";threads.delete(room);
        drawLog();reading.readPast(room,entry.id);return;
      }
    }
    drawLog();
  }
  // A heartbeat must not replace the textarea while the phone keyboard is open.
  function refreshFocused() {
    const interacting=!!document.querySelector(".tc-shell .v2-running,#tc-branch:focus-within,.chat-model-list[open]")||performance.now()<scrollingUntil||document.body.classList.contains("resizing-chat")||
      window.getSelection()?.anchorNode&&$("#tc-log")?.contains(window.getSelection().anchorNode)&&!window.getSelection().isCollapsed;
    if(interacting||document.activeElement===$("#tc-form textarea"))window.maestroSession?.refresh();
    const log = $("#tc-log");
    if (path!==location.hash || !log || !room || !loaded ||
        (!interacting&&document.activeElement !== $("#tc-form textarea"))) return false;
    capture();
    window.chatView.dock();
    mobileRefresh();
    const liveCaption=$(".mc-title small");
    if(liveCaption&&room.startsWith("channel.")&&P[projectId])liveCaption.textContent=[P[projectId].name,workLabel(room)].filter(Boolean).join(" · ");
    const desktopTitle=$(".ds-layout .tc-head .grow");
    if(desktopTitle){
      desktopTitle.querySelector(".chat-work")?.remove();
      desktopTitle.insertAdjacentHTML("beforeend",workHeader(room));
    }
    if(topicAt(room)&&$("#topic-live"))$("#topic-live").textContent=topicAt(room).working.filter(v=>!v.toLowerCase().endsWith("queued")&&!v.includes("is responding")).join(" · ");
    if($("#ds-list")&&P[projectId])window.livePatch($("#ds-list"),deskList(P[projectId]));
    if(room.startsWith("channel.")&&$(".tc-side")&&P[projectId]){
      const side=$(".tc-side"),open=Array.from(side.querySelectorAll("details[open]"),v=>v.querySelector("summary").textContent.split(" · ")[0]);
      window.livePatch(side,topicList(P[projectId],room.split(".")[2]));
      side.querySelectorAll("details").forEach(v=>{if(open.includes(v.querySelector("summary").textContent.split(" · ")[0]))v.open=true;});
    }
    syncLog(++generation).catch((e) => toast(e.message));
    return true;
  }
  let lastAlert;
  function after() {
    filterOutside();
    reading.sync();
    const alerts=data().alerts||[];
    const newest=lastAlert&&alerts.find(x=>!lastAlert.has(x.alert)&&x.room!==room);
    if(newest&&!document.hidden)toast(agentName(newest.leader)+" needs your decision.");
    lastAlert=new Set(alerts.map(x=>x.alert));
    projectId = Object.hasOwn(P, route) ? route : "";
    if (route === "messages" && room && P[room.split(".")[1]])
      projectId = room.split(".")[1];
    $('nav a[href="#deferred"]')?.insertAdjacentHTML("beforeend",count(dueCount()));
    const nav = $('nav a[href="#messages"]');
    const n=alerts.length+(window.maestroSession?.count()||0);
    nav?.insertAdjacentHTML("afterend",'<button type="button" class="link" data-talk="alerts" data-v2-count="'+alerts.length+'"'+(n?'':' hidden')+'>Needs you · '+n+'</button>');
    window.maestroSession?.refresh();
    if (nav) nav.insertAdjacentHTML("beforeend", count(updates("all")));
    for (const p of vals(P))
      document
        .querySelector('.rail a[href="#' + p.id + '"]')
        ?.insertAdjacentHTML(
          "beforeend",
          count(updates(p.id)),
        );
    $(".owner .avatar").textContent = state.owner.slice(0, 1).toUpperCase();
    update().catch((e) => toast(e.message));
    mobileRefresh();
    if($("#ds-list")&&$(".ds-layout")){
      $(".ds-layout").style.setProperty("--ds-width",(Number(deskPrefs().width)||314)+"px");
      $("#ds-list").scrollTop=sideOffset;
      sizeComposer();
    }
  }
  function saveOutgoing(){
    try{
      const pending=Array.from(outgoing.values()).filter(item=>!item.saved);
      if(pending.length)sessionStorage.setItem(cache+".outgoing",JSON.stringify(pending));
      else sessionStorage.removeItem(cache+".outgoing");
    }catch{}
  }
  async function deliver(r){
    if(sending.has(r))return;
    sending.add(r);
    try{
      for(;;){
        const item=Array.from(outgoing.values()).find(v=>v.room===r&&!v.error&&!v.saved);
        if(!item)break;
        const controller=new AbortController();
        const timeout=setTimeout(()=>controller.abort(),30000);
        try{
          const receipt=await request("POST",apiPath(r,"messages"),item.body,controller.signal);
          if(!receipt?.id)throw Error("Delivery unconfirmed");
          item.saved=receipt;
          if(receipt.confirmation&&r===room)toast(receipt.confirmation);
        }catch(err){
          item.error=err.name==="AbortError"?"Delivery unconfirmed":err.message||"Delivery unconfirmed";
        }finally{clearTimeout(timeout);}
        saveOutgoing();
        if(r===room&&$("#tc-log")){
          capture();
          revision="";
          drawLog();
        }
      }
    }finally{
      sending.delete(r);
      refresh();
    }
  }
  function send(e){
    e.preventDefault();
    const form=e.target,area=form.querySelector("textarea"),text=area.value;
    if(!text.trim()||!room)return;
    const client_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
    const side=form.id==="branch-form",parent=side?branchId():thread;
    if(side&&!parent)return;
    const body={...Object.fromEntries(new FormData(form)),text,parent,
      reply_to:side?drafts.get(branchKey(parent))?.reply||parent:reply,client_id};
    const [kind,,channel]=room.split(".");
    if(kind==="channel"||kind==="group"){
      const people=kind==="group"?data().groups[channel].members:topicPeople(P[projectId]).map(a=>a.id);
      // Translate the composer's explicit @address syntax to stable participant IDs.
      const tags=people.map(id=>{
        const label=agentName(id).replace(/[.*+?^$()|[\]{}\\]/g,"\\$&");
        return [id,text.search(new RegExp("(?<![\\w@])@"+label+"(?!\\w)","iu"))];
      }).filter(([,i])=>i!==-1).sort((a,b)=>a[1]-b[1]);
      body.targets=form.dataset.sessionRecipient?[form.dataset.sessionRecipient]:tags.map(([id])=>id);
    }
    outgoing.set(client_id,{room,body,at:Date.now()/1000});
    if(side){capture();drafts.delete(branchKey(parent));}
    else{drafts.delete(key());positions.delete(key());notify=false;reply="";}
    area.value="";
    area.dispatchEvent(new Event("input",{bubbles:true}));
    area.focus({preventScroll:true});
    drawLog();
    const log=$(side?"#tc-branch-log":"#tc-log");
    log.scrollTop=log.scrollHeight;
    saveOutgoing();persist();
    deliver(room);
  }
  function finish(path, method = "POST", extra = {}) {
    return async (d) => {
      await request(method, path, { ...d, ...extra });
      modal.close();
      await refresh(true);
    };
  }
  async function tidy(r,action,message=""){
    const result=await request("POST",apiPath(r,"tidy"),{action,message});
    if(modal.open)modal.close();
    if(room===r){
      capture();++generation;revision="";history=[];kept=[];loaded=false;more=false;
      if(action==="clear"){thread="";threads.delete(r);reply="";positions.delete(key());}
    }
    await refresh(true);
    if(action==="clear")toast(result.count?"Read messages hidden. Select the hidden count to restore them.":"No read messages to hide.");
  }
  async function click(op, id, anchor) {
    const p = P[projectId],
      m = findMessage(id),
      item = p && currentPlan(p).find((x) => x.id === id);
    const path = (s) => docPath(projectId, s);
    const x=topicAt(room);
    if(op.startsWith("read-"))return reading.handle(op.slice(5),id);
    if(op==="splitTopic"&&m){
      if(p?.status==="active"&&room.startsWith("channel."))return topicForm(p,null,m.text);
      const projects=vals(P).filter(v=>v.status==="active");
      return show("Create shared conversation",select("project","Project",projects,projects[0].id)+
        "<small>Review what to share before sending. Only the selected text moves to the project draft.</small>","Review draft",d=>topicForm(P[d.project],null,m.text));
    }
    if(op==="outcomeReport"&&m?.completion){
      const results=await request("GET","projects/"+p.id+"/execution/sprint/"+m.completion.id);
      return show("Sprint report",'<div class="op-box execution-history"><h3>'+esc(m.completion.title)+'</h3>'+
        results.rows.map(v=>'<details class="op-fold"><summary>'+esc(v.label)+'</summary><p class="op-text">'+esc(v.text||"")+'</p></details>').join("")+'</div>',"");
    }
    if(op==="closeOutcome"&&m?.completion){
      const r=room,topic=topicAt(r);
      await request("POST",apiPath(r,"close/"+id),{});
      revision="";
      if(room===r&&topic)location.hash=p.id;
      await refresh(true);return;
    }
    if(op==="bulkClose")return bulkClose(P[id]);
    if(op==="chatWork")return workForm(p);
    if(op==="viewWork"&&state.operations.plans[id])return location.hash=window.workDesk.url(state.operations.plans[id]);
    if(op==="trashChat"&&room===id){
      const tail=info(id).tail||"",pid=id.split(".")[1];
      return show("Delete chat?","<p>Move this conversation to Recently deleted on all your devices. You can restore it later. Work records stay available.</p>","Delete chat",async()=>{
        await request("POST",apiPath(id,"tidy"),{action:"trash",message:tail});
        pinRoom(id,false);threads.delete(id);modal.close();location.hash=P[pid]?pid:"messages";await refresh(true);
      });
    }
    if(op==="trashList"){
      const pid=room.split(".")[1];
      return show("Recently deleted",Object.entries(data().trash||{}).filter(([r])=>r.split(".")[1]===pid)
        .map(([r,name])=>'<div class="row"><span class="grow">'+esc(name)+'</span>'+action("recoverChat","Restore",r)+'</div>').join(""),"");
    }
    if(op==="recoverChat"){
      await request("POST",apiPath(id,"tidy"),{action:"recover"});modal.close();await refresh(true);
      const [kind,pid,k]=id.split(".");
      location.hash=kind==="channel"?destination(pid,k):kind==="group"?"messages/group/"+k:"messages/"+k+"/"+pid;return;
    }
    if(op==="tidy"&&p&&room===channel(p,"general")){
      const r=room,hidden=info(r).cleared||0;
      return show("Hide read history",'<p>Hide read messages across devices. Unread messages, open requests and pending replies stay visible. Assignments and execution history are unchanged.</p>'+
        (hidden?'<div class="actions">'+action("restoreChat","Restore hidden messages ("+hidden+")")+'</div>':""),"Hide read messages",()=>tidy(r,"clear"));
    }
    if(op==="restoreChat"&&p)return tidy(room,"restore");
    if(op==="handled"&&p)return tidy(room,"resolve",id);
    if(op==="pinConversation"&&id===room){
      const add=!deskPrefs().pins.includes(room);
      pinRoom(room,add);if(sidebarProject())refreshSidebar();toast(add?"Conversation pinned":"Conversation unpinned");return;
    }
    if(op==="topicNew")return topicForm(P[id]);
    if(op==="topicSummary"&&x)return topicSummary(p,x);
    if(op==="topicEdit"&&x)return topicForm(p,x);
    if(x&&(op==="topicState"||["decision","resolve","flag"].includes(op))){
      await topicCall(p,x,op==="topicState"?"state":op,op==="topicState"?{state:id}:{message:id});
      if(modal.open)modal.close();
      revision="";await refresh(true);
      if(op==="topicState"&&["Completed","Deferred"].includes(id))location.hash=p.id;
      return;
    }
    if(op.startsWith("df"))return deferredAction(op,id);
    if(op==="report"&&m){
      const [label,...lines]=m.text.split("\n"),answer=lines.join("\n");
      return openReport(reports().find(x=>m.report_id?x.id===m.report_id:x.answer===answer)||{id:m.id,contributors:m.contributors,feedback:m.feedback,kind:label,model:m.report_model,at:m.at,project:room.split(".")[1],answer});
    }
    if(m?.report_id&&["dismiss","restore","correct"].includes(op)){
      const source=room;
      async function save(action,note=""){
        const updated=await request("POST","report-feedback",{room:source,message:m.id,version:m.feedback?.version||0,action,note});
        Object.assign(m,updated);
        if(room===source){revision="";drawLog();}
        await refresh(true);
        toast(action==="dismiss"?"No action needed. Undo from the report menu.":action==="restore"?"Report restored.":action==="clear"?"Correction removed.":"Correction saved.");
      }
      if(op!=="correct")return save(op);
      return show("Correct record",'<small>Describe what the report got wrong and the correct cause. Project members and future reviews will see your correction. The original stays available.</small><label>Captain correction<textarea name="note" maxlength="1200" '+(m.feedback?.note?"":"required")+'>'+esc(m.feedback?.note||"")+'</textarea></label>'+(m.feedback?.note?"<small>Clear the text to remove your correction.</small>":""),"Save",async d=>{await save(d.note.trim()?"correct":"clear",d.note.trim());modal.close();});
    }
    if(op==="other")return quick(m,Array.from(document.querySelectorAll(".tc-shell .tc-quick")).find(b=>b.dataset.value===id),true);
    if(op==="retrySend"||op==="discardSend"){
      const item=outgoing.get(id);
      if(!item?.error||item.room!==room)return;
      if(op==="retrySend")delete item.error;
      else outgoing.delete(id);
      saveOutgoing();drawLog();
      if(op==="retrySend")deliver(room);
      return;
    }
    if(op==="original"){
      const r=room;
      const source=m||await request("GET",apiPath(r,"entry/"+id));
      if(r!==room)return;
      if(source.discussion_state==="history")return reading.readPast(r,id);
      if(source.activity||source.cleared)return show("Earlier message","<p>"+esc(source.text)+"</p>","");
      snapshot();filters.delete(r);
      jump={room:r,id,parent:source.parent||""};
      if(wide()&&source.parent){
        (shelf.branches??={})[room]=source.parent;
        jump={room:r,id:source.parent,child:id,parent:""};thread="";
      }else if(thread!==id)thread=source.parent||"";
      threads.set(r,thread);revision="";
      await syncLog(++generation);
      return;
    }
    if(op==="quick")return quick(m,anchor);
    if(op==="defer")return deferForm(room,m);
    const markHandled=async()=>{};
    if(op==="createIssue")return window.githubDesk.fromMessage(m.feedback?.note||m.text,P[room.split(".")[1]],markHandled);
    if(op==="copyMessage"){
      try{await navigator.clipboard.writeText(m.text);toast("Copied.");}
      catch{show("Copy text",'<textarea readonly>'+esc(m.text)+'</textarea>',"");modal.querySelector("textarea").select();}
      return;
    }
    if(op==="latest"){const log=$("#tc-log");log.scrollTop=log.scrollHeight;notify=false;$("#tc-latest").hidden=true;snapshot();return;}
    if(op==="answerChoice"){
      const [source,version,index]=id.split("."), question=findMessage(source);
      const sourceRoom=room;
      if(!question?.v2_question||question.request?.state!=="open"||String(question.request.version)!==version)
        throw Error("This question changed. Check the latest message.");
      function answer(text){
        if(room!==sourceRoom)throw Error("Return to the original conversation.");
        if(typeof text!=="string"||!text.trim())throw Error("Enter an answer.");
        if(Array.from(outgoing.values()).some(item=>item.room===room&&item.body.reply_to===source&&
            item.body.answer_version===Number(version)&&!item.error))
          throw Error("An answer is already pending.");
        const client_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
        const body={text,reply_to:source,answer_version:Number(version),parent:question.parent||"",intent:"Discuss",client_id};
        outgoing.set(client_id,{room,body,at:Date.now()/1000});
        if(reply===source)reply="";
        saveOutgoing();snapshot();drawLog();
        return deliver(room);
      }
      if(index!==undefined)return answer(question.options?.[index]);
      return show("Answer "+esc(agentName(question.author)),"<p>"+esc(question.text)+
        '</p><label>Your answer<textarea name="text" required></textarea></label>',"Send answer",d=>{
          const sent=answer(d.text);
          modal.close();
          return sent;
        });
    }
    if(op==="reply"&&wide()&&m?.parent&&!thread)return openBranch(m.parent,id);
    if(op==="reply"||op==="cancelReply"){
      reply=op==="reply"?id:"";replyBar();$("#tc-form textarea")?.focus();snapshot();return;
    }
    if(op==="alerts"){
      window.maestroSession?.refresh();
      const existing=alerts();
      return show("Needs you",existing+'<div data-v2-alerts>'+(window.maestroSession?.requests()||(existing?"":"<p>All caught up.</p>"))+'</div>',"");
    }
    if(op==="jump"){
      modal.close();jump=data().alerts.find(x=>x.id===id);
      if(!jump)return;
      const [kind,pid,who]=jump.room.split(".");
      const hash="#"+(kind==="channel"?destination(pid,who):kind==="group"?"messages/group/"+who:"messages/"+who+"/"+pid);
      if(location.hash===hash)paint();else location.hash=hash;
      return;
    }
    if(op==="group"){
      if(p?.status==="archived")return toast("Reopen this project before starting a group.");
      const start=p?.id||"all";
      const choices=pid=>(pid==="all"?vals(A).filter(a=>a.enabled):topicPeople(P[pid]))
        .map(a=>check("members",a.name+(canChat(a)?"":" · unavailable"),a.id,false)).join("");
      show("New group",field("name","Group name")+"<p>"+esc(p?.name||"Outside projects")+"</p>"+
        '<small>Select at least two agents. Membership is fixed. Only selected agents can receive this history.</small><div id="group-members">'+choices(start)+'</div>',"Create group",async(d,form)=>{
        const g=await request("POST","conversations/groups",{name:d.name,project:start,members:form.getAll("members")});
        if(!wide()||P[g.project])pinRoom("group."+g.project+"."+g.id,true);
        modal.close();await refresh(true);location.hash="messages/group/"+g.id;
      });
      return;
    }
    if(op==="participants"){
      const g=data().groups[room.split(".")[2]];
      return show("Group members","<p>You · Captain</p>"+g.members.map(id=>"<p>"+esc(agentName(id))+(canChat(person(id))?"":" · unavailable")+"</p>").join(""),"");
    }
    if(op==="visibility")return explainView();
    if(op==="topics")return reading.topicList(history,id);
    if(op==="clearView"){
      if(modal.open)modal.close();
      const search=$("#ds-find");
      if(search){search.value="";search.hidden=true;}
      if(members().length){filters.delete(room);remember();paint();}
      else{filterLog();snapshot();}
      return;
    }
    if(op==="loadEarlier")modal.close();
    if(op==="filterAgents"){
      const ids=data().groups?.[room.split(".")[2]]?.members||topicPeople(p).map(a=>a.id);
      const r=room;
      return show("Show messages from",'<small>Leave all unchecked to show everyone. Opening a thread shows the entire discussion.</small>'+
        ["captain",...ids].map(a=>check("authors",a==="captain"?"You":agentName(a),a,members().includes(a))).join(""),"Apply",(_,form)=>{
          filters.set(r,form.getAll("authors"));modal.close();remember();thread="";view.innerHTML="";paint();
        });
    }
    if (op === "details") {
      const event = state.events.find((x) => x.id === id);
      return show(
        event.kind === "message" ? "Project note" : "Technical details",
        "<pre>" +
          esc(
            state.jobs[event.job]?.attempt === event.attempt && event.job
              ? state.jobs[event.job].result
              : event.text,
          ) +
          "</pre>",
        "",
      );
    }
    if(op==="closeBranch")return openBranch("");
    if(op==="thread"&&wide()&&!thread){
      if(reply===id)reply="";
      return openBranch(id);
    }
    if(op==="branchJump"){
      $("#tc-branch-log")?.querySelector('[data-msg="'+CSS.escape(id)+'"]')?.scrollIntoView({block:"center"});
      return;
    }
    if(op==="cancelBranch"){
      const k=branchKey(branchId());
      drafts.set(k,{...drafts.get(k),reply:""});
      branchBar($("#tc-branch"),branchId());persist();return;
    }
    if (op === "thread" || op === "back") {
      remember();
      if(op==="back"&&thread){jump={room,id:thread,parent:""};if(shelf.branches)delete shelf.branches[room];}
      thread = op === "thread" ? id : "";threads.set(room,thread);revision="";
      $("#tc-log").scrollTop = $("#tc-log").scrollHeight;
      view.innerHTML = "";
      paint();
      $("#tc-form textarea")?.focus();
      return;
    }
    if (op === "older"||op==="loadEarlier") {
      if(!more)return;
      const r = room,
        head = history[0]?.id;
      const page = await request("GET", timeline(r,head));
      if (room !== r || head !== history[0]?.id) return;
      const log = $("#tc-log"),
        height = log.scrollHeight;
      history = page.messages.concat(history);
      more = page.more;
      drawLog();
      log.scrollTop = op==="loadEarlier"?0:log.scrollHeight-height;
      watchLayout(log,false,$("#tc-latest"),null);
      snapshot();
      return;
    }
    if (op === "retry" || op === "cancel") {
      await request(
        op === "retry" ? "POST" : "DELETE",
        apiPath(
          room,
          "messages/" + id + (op === "retry" ? "/retry" : "/request"),
        ),
      );
      revision = "";
      return refresh(true);
    }
    if(op==="draft"){
      const choices=vals(P).filter(x=>x.status==="active");
      return show("Propose milestone",select("project","Project",choices,p?.status==="active"?p.id:choices[0].id)+
        field("text","What should be true when this is complete?",m.feedback?.note||m.text,true)+
        "<small>Only this text will be shared with the selected project for roadmap review.</small>","Save proposal",async d=>{
          await request("POST",docPath(d.project,"milestones"),{text:d.text});
          await markHandled();modal.close();await refresh(true);toast("Milestone proposed.");
        });
    }
    if (op === "propose")
      return show(
        "Propose milestone",
        field(
          "text",
          "What should be true when this is complete?",
          m?.text,
          true,
        ) +
          "<small>The proposal stays on the roadmap for Captain review.</small>",
        "Save proposal",
        finish(path("milestones")),
        {project:p.id},
      );
    if (op === "decision" || op === "replace")
      return show(
        op === "decision" ? "Record decision" : "Override decision",
        field("text", "Decision", "", true) +
          (id ? field("reason", "Why is this changing?", "", true) : ""),
        "Record decision",
        finish(path("decisions"), "POST", { prior: id }),
        {project:p.id},
      );
    if (["Approve", "Revise", "Complete", "Override", "Withdraw"].includes(op))
      return show(
        op + " milestone",
        op === "Revise"
          ? field("text", "Milestone", item.text, true)
          : "<p>" +
              esc(item.text) +
              "</p>" +
              (op === "Override"
                ? field("reason", "Reason for overriding", "", true)
                : "") +
              "<small>This updates the roadmap. Assignments are managed separately.</small>",
        op,
        finish(path("milestones/" + id), "PUT", {
          action: op,
          version: item.version,
        }),
        {project:p.id},
      );
    if (op === "direct" || op === "convert") {
      if(op==="convert"&&room.startsWith("channel.")&&p)return workForm(p,m);
      if(op==="convert"){
        const options=vals(P).filter(v=>v.status==="active");
        if(!options.length)throw Error("Open a project first.");
        return show("Create assignment",select("project","Share objective with",options,options.find(v=>v.id===p?.id)?.id||options[0].id)+
          field("text","Objective",m.text,true)+select("state","Start",[{id:"",name:"Choose timing…"},{id:"Now",name:"Start now"},"Next sprint","Backlog"],"")+
          "<small>Only the objective goes to the selected project’s General conversation. The rest of this chat stays private.</small>",
          "Create assignment",async d=>{
            const dest=P[d.project];
            await topicCall(dest,{id:"general"},"work",{state:d.state,text:d.text});
            modal.close();await refresh(true);toast("Assignment created.");
          });
      }
      return createAssignment(P[room.split(".")[1]]?.id,m?.feedback?.note||m?.text||item?.text||"",vals(P),null,x&&m?{room,message:m.id}:{});
    }
    if (op === "upload")
      return show(
        "Add document",
        '<label>Text document, up to 32 KB<input type="file" name="file" accept=".txt,.md,.json,.csv" required></label><small>For Captain reference. Do not include credentials.</small>',
        "Save document",
        async (d) => {
          if (d.file.size > 32000) throw Error("Choose a file under 32 KB.");
          await finish(docPath(p.id, "files"))({
            name: d.file.name,
            body: await d.file.text(),
          });
        },
      );
    if (op === "download") {
      const f = await request("GET", path("files/" + id));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([f.body], { type: "text/plain" }));
      a.download = f.name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    }
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-talk]");
    if(e.target.closest("#mc-panel [data-ops]"))$("#mc-panel").close();
    if(b?.closest("#mc-panel"))$("#mc-panel").close();
    if(b?.matches("a[data-talk]"))e.preventDefault();
    if(b&&b.closest("#ds-options"))b.closest("#ds-options").open=false;
    if(b)click(b.dataset.talk, b.dataset.value,b).catch(err=>{
      if(modal.open&&modal.querySelector("#err"))modal.querySelector("#err").textContent=err.message;
      else toast(err.message);
    });
  });
  return { agentByline,agentText,speakerColor,reading, updates,projectCue,statusBadge,chatPath,workLabel,currentRoom:()=>room,mobilePicker,mobileLinks,mobilePin,formatted,canChat, openReport, boot, restore, alerts, snapshot,clear(){window.maestroSession?.clear();lastAlert=undefined;reading.clear();outgoing.clear();try{sessionStorage.removeItem(cache+".outgoing");localStorage.removeItem(cache)}catch{}cache=null;},
    savedFilter:()=>shelf.pages[location.hash]?.filter||"all",
    projectPage, mount, sidebarToggle:()=>dbtn("list","Toggle project conversation list","list","","aria-controls=ds-side aria-expanded="+!deskPrefs().closed),
    refreshList(){if(sidebarProject())window.livePatch($("#ds-list"),deskList(sidebarProject()));},
    activity, messages, feed, inbox, remember, after, refreshFocused, sprintNotice, deferredPage,dueCount };
})();

// Direct messages on small screens use the same conversation, draft and send logic.
window.chatView = (() => {
  const narrow = matchMedia("(max-width: 800px)");
  const doc = document.documentElement;
  const find = (s) => document.querySelector(s);
  const icons = {
    menu: '<path d="M3 7h18M3 16h12"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
    moon: '<path d="M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z"/>',
    up: '<path d="M12 20V4M5 11l7-7 7 7"/>',
    more: '<path stroke-width="3.4" d="M5 12h.01M12 12h.01M19 12h.01"/>',
    plus: '<path d="M12 4v16M4 12h16"/>',
    close: '<path d="M6 6l12 12M6 18 18 6"/>',
  };
  const icon = (name) => '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24">' + icons[name] + '</svg>';
  const button = (op, name, symbol) =>
    '<button type="button" class="mc-icon" data-mc="' + op + '" aria-label="' + name + '" title="' + name + '">' + icon(symbol) + '</button>';
  const themeButton = () => doc.dataset.theme === "dark"
    ? button("theme","Use light mode","sun") : button("theme","Use dark mode","moon");
  let preferred;
  try { preferred = localStorage.getItem("maestro.theme"); } catch {}
  function applyTheme() {
    doc.dataset.theme = preferred || (narrow.matches ? "dark" : "light");
    document.querySelectorAll('[data-mc="theme"]').forEach(b => b.outerHTML = themeButton());
  }
  applyTheme();

  const bar=document.createElement("div");
  bar.id="mc-bar";
  bar.setAttribute("role","navigation");
  bar.setAttribute("aria-label","Main");
  document.body.append(bar);
  function dock(){
    if (!narrow.matches) return;
    const active=Object.hasOwn(P,route)||route==="messages"&&P[window.talk.currentRoom().split(".")[1]]?"projects":route;
    const n=(window.leaderDesk?.waiting()||0)+(state.talk.alerts?.length||0);
    const item=(key,name,symbol,badge="")=>'<a href="#'+key+'"'+(active===key?' aria-current="page"':'')+'>'+ico(symbol)+name+badge+'</a>';
    const unread=find('#nav a[href="#messages"] .tc-count')?.outerHTML||"";
    const projectUnread=Object.keys(P).reduce((n,id)=>n+window.talk.updates(id),0);
    const html=item("messages","Chat","message-square",unread)+item("projects","Projects","folder-kanban",projectUnread?'<span class="tc-count">'+projectUnread+'</span>':"")+
      item("team","Workforce","users")+
      '<button type="button" data-mc="menu" aria-haspopup="dialog"'+(!["messages","projects","team"].includes(active)?' aria-current="page"':'')+'>'+icon("more")+'More<span class="tc-count" data-v2-count="'+n+'"'+(n?'':' hidden')+'>'+n+'</span></button>';
    if(bar.innerHTML!==html)window.livePatch(bar,html);
    const nav=find("#mc-panel[open] .ph-nav");
    if(nav)window.livePatch(nav,html);
  }
  function primaryButton(){
    return workspaceLeaders().length>1?'<button data-mc="leaders">Primary Leader · '+esc(A[state.leadership.primary]?.name)+'</button>':"";
  }
  function iphoneButton(){
    return window.isSecureContext&&narrow.matches?'<button data-mc="iphone">iPhone notifications</button>':"";
  }
  async function iphoneSetup(){
    panel.close();
    const standalone=matchMedia("(display-mode: standalone)").matches||navigator.standalone;
    if(!standalone||!("PushManager" in window)||!("serviceWorker" in navigator)||!("Notification" in window)){
      sheet("iPhone notifications","<p>In Safari, tap Share → Add to Home Screen. Open Maestro from that icon and return to More → iPhone notifications.</p>");
      return;
    }
    const api=window.maestroNetwork.request;
    const key=await api("GET","iphone");
    await navigator.serviceWorker.register("/maestro-sw.js");
    const reg=await navigator.serviceWorker.ready;
    let sub=await reg.pushManager.getSubscription();
    const on=sub&&(await api("POST","iphone",{subscription:sub})).enabled;
    sheet("iPhone notifications","<p>Get notified about approvals and questions that need your answer. Your lock screen may show the project name.</p>"+
      '<button id="toggle-alerts" class="primary">'+(on?"Turn off notifications":"Enable notifications")+'</button>');
    find("#toggle-alerts").onclick=async function(){
      this.disabled=true;
      try{
        if(!on){
          if(await Notification.requestPermission()!=="granted")throw Error("Enable notifications for Maestro in iPhone Settings.");
          const raw=atob(key.key.replace(/-/g,"+").replace(/_/g,"/")+"=");
          sub=sub||await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:Uint8Array.from(raw,c=>c.charCodeAt(0))});
        }
        const result=await api("POST","iphone",{enabled:!on,subscription:sub});
        if(on)await sub.unsubscribe();
        panel.close();toast(result.enabled?"Notifications enabled":"Notifications off");
      }catch(e){this.disabled=false;toast(e.message);}
    };
  }
  navigator.serviceWorker?.addEventListener("message",e=>{
    if(typeof e.data?.route==="string"&&(/^[a-f0-9]+(?:\/conversation\/(general|[a-f0-9]+)(?:\/focus\/[a-f0-9]+)?)?$/.test(e.data.route)||/^messages\/(?:group\/[a-f0-9]+|[a-z0-9_-]+\/(all|[a-f0-9]+))(?:\/focus\/[a-f0-9]+)?$/.test(e.data.route)))location.hash=e.data.route;
  });
  function more(){
    const links=["home","approvals","library","machines","health","activity"].map(key=>find('#nav a[href="#'+key+'"]')?.outerHTML||"").join("");
    const n=(state.talk.alerts?.length||0)+(window.maestroSession?.count()||0);
    sheet("More",iphoneButton()+(n?'<button data-talk="alerts">Needs you · '+n+'</button>':"")+'<div class="mc-links">'+links+'</div>'+primaryButton()+
      '<button data-mc="theme-mode">'+(doc.dataset.theme==="dark"?"Use light mode":"Use dark mode")+'</button><button data-mc="logout">Sign out</button>');
  }
  const panel = document.createElement("dialog");
  panel.id = "mc-panel";
  panel.setAttribute("aria-labelledby","mc-panel-title");
  document.body.append(panel);
  panel.addEventListener("keydown",e=>{
    if(!panel.classList.contains("quick-menu"))return;
    const items=Array.from(panel.querySelectorAll("button[data-talk]"));
    const i=items.indexOf(document.activeElement);
    const next={ArrowDown:(i+1)%items.length,ArrowUp:(i+items.length-1)%items.length,Home:0,End:items.length-1};
    if(Object.hasOwn(next,e.key)){e.preventDefault();items[next[e.key]].focus();}
  });
  window.addEventListener("resize",()=>{if(panel.open&&panel.classList.contains("quick-menu"))panel.close();});
  function sheet(title, html, kind="sheet",anchor) {
    panel.style.removeProperty("left");
    panel.style.removeProperty("top");
    if(anchor&&!narrow.matches){
      const rect=anchor.getBoundingClientRect();
      panel.className="quick-menu";
      panel.innerHTML='<h2 id="mc-panel-title">'+esc(title)+'</h2>'+html;
      const glyphs={"read-follow":"message-square","read-unfollow":"message-square","read-resolve":"list-checks","read-resume":"rotate-ccw","read-record":"list-checks","read-unrecord":"list-checks",splitTopic:"message-square",retry:"rotate-ccw",cancel:"x",other:"chevron-right",handled:"list-checks",flag:"circle-alert",resolve:"list-checks",decision:"list-checks",reply:"message-square",discuss:"message-square",thread:"layers",convert:"list-checks",draft:"folder-plus",createIssue:"circle-alert",defer:"timer",dismiss:"list-checks",restore:"rotate-ccw",correct:"pencil",copyMessage:"copy"};
      for(const el of panel.querySelectorAll("button[data-talk]")){
        const op=el.dataset.talk;
        if(op==="other")el.insertAdjacentHTML("beforebegin","<hr>");
        el.insertAdjacentHTML("afterbegin",ico(glyphs[op]));
      }
      anchor.focus({preventScroll:true});
      panel.showModal();
      const w=panel.offsetWidth,h=panel.offsetHeight,pad=8;
      const left=rect.right-w>=pad?rect.right-w:rect.left;
      const top=rect.bottom+4+h<=innerHeight-pad?rect.bottom+4:rect.top-h-4;
      panel.style.left=Math.max(pad,Math.min(left,innerWidth-w-pad))+"px";
      panel.style.top=Math.max(pad,Math.min(top,innerHeight-h-pad))+"px";
      panel.scrollTop=0;
      return;
    }
    panel.className = kind;
    panel.innerHTML = '<div class="mc-caption"><h2 id="mc-panel-title">' + title +
      '</h2>' + button("close","Close","close") + '</div>' + html;
    panel.showModal();
    panel.scrollTop = 0;
  }
  function conversations(){
    if(panel.open)panel.close();
    window.talk.snapshot();
    panel.className="ph-picker";
    panel.style.removeProperty("left");
    panel.style.removeProperty("top");
    panel.innerHTML=window.talk.mobilePicker()+'<div class="ph-nav">'+bar.innerHTML+'</div>';
    panel.showModal();
    panel.scrollTop=0;
  }
  // Horizontal swipes open the list. Vertical scrolling, links and the iOS back edge stay native.
  let contact,hold;
  function endTouch(){
    clearTimeout(hold);contact=null;
  }
  document.addEventListener("touchstart",e=>{
    endTouch();
    if(!narrow.matches||!doc.classList.contains("mc-active")||e.touches.length!==1||
       !e.target.closest("#tc-log")||e.target.closest("button,a,input,textarea,select,summary,pre"))return;
    const t=e.touches[0], row=e.target.closest("[data-msg]");
    contact={x:t.clientX,y:t.clientY,at:Date.now()};
    if(row)hold=setTimeout(()=>{
      if(row.isConnected&&!panel.open&&contact){
        contact.held=true;
        row.querySelector(".tc-quick")?.click();
      }
    },500);
  },{passive:true});
  document.addEventListener("touchmove",e=>{
    if(!contact||contact.held)return;
    if(e.touches.length!==1)return endTouch();
    const dx=e.touches[0].clientX-contact.x,dy=e.touches[0].clientY-contact.y;
    if(Math.hypot(dx,dy)>10)clearTimeout(hold);
    if(Math.abs(dy)>22&&Math.abs(dy)>Math.abs(dx))endTouch();
  },{passive:true});
  document.addEventListener("touchend",e=>{
    if(!contact)return;
    const t=e.changedTouches[0],dx=t.clientX-contact.x,dy=t.clientY-contact.y;
    const swipe=!contact.held&&contact.x>26&&dx>66&&dx>Math.abs(dy)*2&&Date.now()-contact.at<750;
    // Suppress the synthetic tap that would otherwise activate or dismiss the new sheet.
    if((contact.held||swipe)&&e.cancelable)e.preventDefault();
    endTouch();
    if(swipe&&!panel.open)conversations();
  },{passive:false});
  document.addEventListener("touchcancel",endTouch);
  document.addEventListener("contextmenu",e=>{
    if(contact&&e.target.closest("#tc-log [data-msg]"))e.preventDefault();
  });
  window.addEventListener("pagehide",endTouch);

  function resize() {
    const v = window.visualViewport;
    if (!v || v.scale !== 1 || !doc.classList.contains("mc-active")) return;
    const log = find("#tc-log");
    const bottom = log && log.scrollHeight - log.scrollTop - log.clientHeight < 55;
    doc.classList.toggle("mc-keyboard",window.innerHeight-v.height>120);
    doc.style.setProperty("--chat-height", v.height + "px");
    doc.style.setProperty("--chat-top", v.offsetTop + "px");
    if (bottom) log.scrollTop = log.scrollHeight;
  }
  window.visualViewport?.addEventListener("resize",resize);
  window.visualViewport?.addEventListener("scroll",resize);
  narrow.addEventListener("change", () => {
    panel.close();
    applyTheme();
    if (state) paint();
  });
  function setup(thread) {
    if(!preferred&&doc.dataset.theme!==(narrow.matches?"dark":"light"))applyTheme();
    const kind=find(".tc-shell")?.dataset.kind;
    const shared=kind==="channel"||kind==="group";
    const direct=narrow.matches && (shared || route==="messages"&&kind==="dm");
    doc.classList.toggle("mc-shared",!!shared&&direct);
    doc.classList.toggle("mc-active", direct);
    if(!direct){
      doc.classList.remove("mc-keyboard");
      const form=find("#tc-form");
      if(form?._desktop){
        form._desktop();
        delete form._desktop;
      }
    }
    dock();
    if (!find('header [data-mc="theme"]')) find("header").insertAdjacentHTML("beforeend",themeButton());
    if (!direct) return;
    if (find(".mc-title")) return;
    const head = find(".tc-head");
    const title = find(".tc-head h2").textContent;
    const model=head.querySelector(".grow .chat-model");
    if(model&&!head.querySelector(":scope>.chat-model"))head.append(model.cloneNode(true));
    const project=P[window.talk.currentRoom().split(".")[1]];
    const indicator=find('.tc-head [data-talk="filterAgents"]')?.textContent;
    const work=window.talk.workLabel(window.talk.currentRoom());
    const context = (shared?(kind==="group"?"Group · "+(P[state.talk.groups?.[location.hash.split("/")[2]]?.project]?.name||"General"):(P[route]?.name||"Project conversation")):(project?"Private · "+project.name:"Private chat"))+(work?" · "+work:"");
    head.insertAdjacentHTML("afterbegin",
      '<button type="button" class="mc-title" data-mc="switch" aria-label="Conversation actions and list" aria-haspopup="dialog"><span>'+esc(title)+icon("down")+'</span>'+
      (context?'<small>'+esc(context+(indicator?.startsWith("Filter")?" · "+indicator:""))+'</small>':"")+'</button>');
    const form = find("#tc-form");
    if (!form && find(".tc-block")?.textContent.includes("enabled CLI")) {
      find(".tc-block").textContent = "Read only · " + title + " isn’t set up for chat.";
    }
    if (form && !form.querySelector("[data-mc=options]")) {
      const area = form.querySelector("textarea");
      const original={rows:area.rows,placeholder:area.placeholder};
      form.insertAdjacentHTML("beforeend",button("options","Chat options","plus"));
      const send = form.querySelector('[type="submit"]');
      send.innerHTML = icon("up");
      send.setAttribute("aria-label","Send message");
      area.rows = 1;
      area.enterKeyHint = "enter";
      if (!thread && !shared) area.placeholder = "Message " + title;
      function sizeInput() {
        const log = find("#tc-log");
        const bottom = log.scrollHeight-log.clientHeight-log.scrollTop < 45;
        area.style.height = "auto";
        area.style.height = Math.min(area.scrollHeight,145) + "px";
        form.classList.toggle("mc-typed", !!area.value.trim());
        if (bottom) log.scrollTop=log.scrollHeight;
      }
      area.addEventListener("input", sizeInput);
      form._desktop=()=>{
        area.removeEventListener("input",sizeInput);
        area.rows=original.rows;
        area.placeholder=original.placeholder;
        area.style.removeProperty("height");
        area.removeAttribute("enterkeyhint");
        form.querySelector("[data-mc=options]")?.remove();
        send.textContent="Send";
        form.classList.remove("mc-typed");
      };
      sizeInput();
    }
    resize();
  }
  function decorate(loaded) {
    if (!doc.classList.contains("mc-active")) return;
    const log = find("#tc-log");
    const empty = log?.querySelector(".empty");
    if (!doc.classList.contains("mc-shared") && empty && loaded && find("#tc-form") && !find("#tc-thread button")) {
      empty.className="mc-welcome";
      empty.innerHTML = find(".brand svg").outerHTML +
        '<h1>Start a conversation</h1>';
    }
  }

  document.addEventListener("click",e => {
    if (e.target===panel) {
      const r=panel.getBoundingClientRect();
      if (e.clientY<r.top || e.clientY>r.bottom || e.clientX>r.right || e.clientX<r.left) panel.close();
    }
    if (e.target.closest("#mc-panel a, #mc-panel [data-action], #mc-panel [data-talk]")) panel.close();
    const b=e.target.closest("[data-mc]");
    if (!b) return;
    switch (b.dataset.mc) {
      case "close": panel.close(); break;
      case "theme-mode": panel.close();
      case "theme":
        preferred = doc.dataset.theme === "dark" ? "light" : "dark";
        try { localStorage.setItem("maestro.theme",preferred); } catch {}
        applyTheme();
        break;
      case "iphone":iphoneSetup().catch(e=>toast(e.message));break;
      case "menu": panel.close();more();break;
      case "switch": conversations();break;
      case "topics":{
        conversations();
        break;
      }
      case "sections":{
        panel.close();
        sheet("Project",'<div class="mc-links">'+find(".mc-project-tabs").innerHTML+
          '</div><div class="mc-manage">'+find("#view > .heading .actions").innerHTML+'</div>');
        break;
      }
      case "leaders":
        panel.close();
        sheet("Primary Leader","<p>Default for general chat and new projects. Current projects keep their assigned Leader.</p>"+
          workspaceLeaders().map(a=>'<button data-mc="primary" data-leader="'+esc(a.id)+'"'+(a.id===state.leadership.primary?' disabled':'')+'>'+esc(a.name)+(a.id===state.leadership.primary?' · Current':'')+'</button>').join(""));
        break;
      case "primary":{
        const id=b.dataset.leader;
        b.disabled=true;
        window.maestroNetwork.request("PUT","leader/primary/"+encodeURIComponent(id),{}).then(async()=>{
          panel.close();
          await refresh(true);
          toast("Primary Leader updated");
        }).catch(err=>{b.disabled=false;panel.close();toast(err.message);});
        break;
      }
      case "logout":
        panel.close();
        find("#logout button").click();
        break;
      case "chats":
        conversations();
        break;
      case "shared":
      case "options":{
        panel.close();
        if(b.dataset.mc==="options"){
          const hasProject=!!P[window.talk.currentRoom().split(".")[1]];
          sheet("Chat options",'<button data-talk="group">Invite to a new group</button>'+
            (hasProject?'<button data-talk="upload">Add project document</button>':'')+
            (doc.classList.contains("mc-shared")?'<button data-mc="shared">Conversation settings</button>':""));
          break;
        }
        if(!doc.classList.contains("mc-shared")){find(".tc-head [data-chat-model]")?.click();break;}
        const controls=Array.from(document.querySelectorAll(".tc-head > [data-talk],.tc-side [data-talk=group]"));
        sheet("Conversation options",
          controls.map(x=>x.outerHTML).join("")+(route!=="messages"?'<button data-mc="topics">Conversations</button><button data-mc="sections">Project sections</button>':"")+
          '<button data-mc="close">Done</button>');
        break;
      }


    }
  });
  window.addEventListener("hashchange",()=>{
    panel.close();
    if(narrow.matches&&!location.hash){history.replaceState(null,"","#messages");if(state)paint();}
  });
  return {setup, decorate, dock, sheet, isChat:()=>doc.classList.contains("mc-active")};
})();
