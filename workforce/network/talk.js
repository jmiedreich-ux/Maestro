window.talk = (() => {
  const request = window.maestroNetwork.request;
  let room = "",
    projectId = "",
    thread = "",
    history = [],
    more = false,
    revision = "",
    generation = 0,
    watch,
    focus,
    loaded = false;
  const drafts = new Map(),
    busy = new Set();
  const data = () => state.talk;
  const info = (r) => data().rooms[r] || {};
  const parts = () => location.hash.slice(1).split("/");
  const dm = (a, p = "all") => "dm." + p + "." + a;
  const channel = (p, c) => "channel." + p.id + "." + c;
  const groupList=()=>Object.values(data().groups||{});
  const filters=new Map();
  const members=()=>filters.get(room)||[];
  const filterButton=()=>action("filterAgents", members().length?"Filter ("+members().length+")":"All agents");
  const groupLinks=()=>groupList().map(g=>link("messages/group/"+g.id,esc(g.name)+badge("group."+g.project+"."+g.id),parts()[2]===g.id)).join("");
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
  const badge = (r) => count(info(r).unread);
  const total = (prefix) =>
    Object.entries(data().rooms).reduce(
      (sum, [k, v]) => sum + (k.startsWith(prefix) ? v.unread : 0),
      0,
    );
  const mark = (s) =>
    esc(s).replace(
      /(^|\s)(@[\w.-]+)/g,
      '$1<strong class="tc-mention">$2</strong>',
    );
  const key = () => room + "|" + thread;
  const docPath = (pid, suffix) => "projects/" + pid + "/" + suffix;
  const apiPath = (r, suffix) => "conversations/" + r + "/" + suffix;
  const canChat = (a) =>
    a.enabled &&
    ["Codex CLI", "Claude Code CLI", "Qwen CLI"].includes(a.runtime);
  const ready = (a) =>
    canChat(a) &&
    a.control?.mode === "running" &&
    state.now - a.control.seen < 35;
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
            name = kind==="channel"?topicAt(r)?.title||"Project chat":kind==="group"?data().groups[k].name:agentName(k);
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
          !e.text.startsWith("Started ·") &&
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
    const events = state.events.filter((e) =>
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
        "Decisions, completed work and anything that needs your attention.",
      ) +
      '<div class="tc-tabs">' +
      [
        ["all", "All updates"],
        ["overnight", "Last 8 hours"],
        ["today", "Last 24 hours"],
        ["review", "Needs review"],
        ["decisions", "Planning & direction"],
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
  const destination=(pid,k)=>k==="general"?pid:pid+"/conversation/"+k;
  const topicCall=(p,x,action,fields={})=>request("POST","conversations/topics",{project:p.id,id:x?.id||"",version:x?.version||0,action,...fields});
  function topicList(p,selected){
    const list=Object.values(data().topics||{}).filter(x=>x.project===p.id).sort((a,b)=>b.last-a.last);
    const item=x=>link(destination(p.id,x.id),'<div class="topic-caption"><b>'+esc(x.title)+'</b><small>'+esc(x.working[0]||x.members.map(agentName).join(", "))+'</small></div>'+badge(channel(p,x.id)),selected===x.id);
    const sections=["Needs attention","Working","Active","Waiting","Deferred","Completed"].map(status=>{
      const rows=list.filter(x=>x.status===status);
      if(!rows.length)return "";
      const links=rows.map(item).join("");
      return ["Deferred","Completed"].includes(status)?'<details '+(rows.some(x=>x.id===selected)?"open":"")+'><summary>'+status+" · "+rows.length+count(rows.reduce((n,x)=>n+(info(channel(p,x.id)).unread||0),0))+'</summary>'+links+'</details>':"<h3>"+status+"</h3>"+links;
    });
    return '<div class="topic-list">'+(p.status==="archived"?"":action("topicNew","＋ New conversation",p.id,"topic-new"))+
      link(p.id,"Project chat"+badge(channel(p,"general")),selected==="general")+sections.join("")+
      '<details><summary>Private messages & groups</summary>'+p.team.map(a=>personLink(a,p.id)).join("")+
      groupList().filter(g=>g.project===p.id).map(g=>link("messages/group/"+g.id,esc(g.name))).join("")+action("group","New group")+'</details></div>';
  }
  function topicForm(p,x){
    const selected=x?.members||[p.lead];
    const choices=topicPeople(p).map(a=>check("members",agentName(a.id)+(a.history?" · "+a.model:canChat(a)?"":" · inventory only"),a.id,selected.includes(a.id))).join("");
    const body=x?field("title","Title",x.title)+field("objective","Objective",x.objective,true):'<label>What do you want to discuss?<textarea name="text" required rows="4" maxlength="3000" placeholder="Start with a message…"></textarea></label>';
    show(x?"Conversation settings":"New conversation",body+
      '<details class="topic-pick" '+(x?"open":"")+'><summary>Participants · '+esc(selected.map(agentName).join(", "))+'</summary>'+choices+'</details>'+
      '<small>Shared with the project. '+esc(agentName(p.lead))+' has oversight. Replies use the selected models and may incur charges.</small>',
      x?"Save":"Send",async(d,f)=>{
        const ids=f.getAll("members");
        if(!ids.length)throw Error("Choose someone to respond.");
        const result=await topicCall(p,x,x?"edit":"create",{...d,members:ids});
        modal.close();await refresh(true);location.hash=destination(p.id,result.room.split(".")[2]);
      });
    modal.querySelectorAll("[name=members]").forEach(el=>{
      const a=person(el.value);el.disabled=!a.history&&!canChat(a);
      el.onchange=()=>modal.querySelector(".topic-pick summary").textContent="Participants · "+Array.from(modal.querySelectorAll("[name=members]:checked"),i=>agentName(i.value)).join(", ");
    });
    const area=modal.querySelector("textarea");
    if(!x){
      area.insertAdjacentHTML("afterend",'<small id="topic-existing"></small>');
      area.oninput=()=>{
        const text=area.value.toLowerCase().trim();
        const existing=text.length>12&&Object.values(data().topics||{}).find(row=>row.project===p.id&&row.state!=="Completed"&&(row.objective.toLowerCase().startsWith(text)||text.startsWith(row.title.toLowerCase())));
        $("#topic-existing").innerHTML=existing?link(destination(p.id,existing.id),"Continue · "+esc(existing.title)):"";
        const a=$("#topic-existing a");if(a)a.onclick=()=>modal.close();
      };
    }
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

  function projectPage(p, overview) {
    let [, tab = "conversation", topic] = parts();
    if(tab==="channels")tab="conversation";
    if(tab==="planning"){
      const id=P[p.id].team.includes(topic)||data().rooms[dm(topic,p.id)]?topic:p.lead;
      window.history.replaceState(null,"","#messages/"+id+"/"+p.id);
      route="messages";
      return messages();
    }
    const issueRepo=(p.repo||"").trim().replace(/\/$/,"").replace(/\.git$/i,"").match(/^(?:(?:https:\/\/github\.com\/)?jmiedreich-ux\/)?([a-z0-9_.-]+)$/i);
    const jobs = J.filter((j) => j.project === p.id);
    const tabs = [
      ["conversation","Conversations"+count(total("channel."+p.id+"."))],
      ["overview","Overview"],
      ["roadmap", "Roadmap" + count(plansPending(p).length)],
      ["assignments", "Assignments"],
      ...(issueRepo?[["issues","Issues"]]:[]),
      ["decisions", "Decisions"],
      ["team", "Team"],
      ["deferred","Deferred"+count(later().filter(x=>x.project===p.id&&x.attention).length)],
      ["architecture","Architecture"],
      ["files", "Files"],
      ["activity", "Activity"],
    ];
    const section=tabs.find(([key])=>key===tab)||tabs[0];
    const nav =
      '<div class="mc-sections"><button data-mc="sections" type="button">'+section[1]+'<span aria-hidden="true">⌄</span></button>'+
      link("messages/"+p.lead+"/"+p.id,ico("message-square")+" "+esc(A[p.lead].name))+"</div>"+
      '<div class="tc-tabs mc-project-tabs">' +
      tabs
        .map(([id, name]) =>
          link(p.id + (id === "conversation" ? "" : "/" + id), name, tab === id),
        )
        .join("") +
      "</div>";
    const head = title(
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
        const sidebar='<div class="tc-side">'+topicList(p,selected)+'</div>';
        body=chat(channel(p,selected),p,sidebar,x?.title||"Project chat",x?[x.status,...x.members.map(agentName)].join(" · "):p.name+" · Shared with the project");
        break;
      }
      case "roadmap":
        body = sprintNotice(p.id)+roadmap(p);
        break;
      case "issues":body=issueRepo?window.githubDesk.screen(p,issueRepo[1]):empty("Link a repository in project settings.");break;
      case "assignments":
        body = window.workforceOps.board(p)+panel(
          "Task history",
          jobRows(jobs),
          btn("task", "Assign work", "plus", "primary", p.id),
        );
        break;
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
          btn("edit", "Edit team", "pencil", "link", p.id),
        );
        const others=p.team.filter(id=>id!==p.lead);
        if(others.length)body+=panel("Project team",others.map(id=>'<div class="line">'+avatar(A[id])+link(id,esc(A[id].name))+" · "+esc(A[id].role)+link("messages/"+id+"/"+p.id,"Message")+"</div>").join(""));

        break;
      case "activity":
        body =
          '<div class="panel">' +
          feed(state.events.filter((e) => e.project === p.id)) +
          "</div>";
        break;
      case "decisions":
        body = decisions(p);
        break;
      case "deferred":body=deferredPage(p.id);break;
      case "architecture":
        body=window.experience.screen();break;
      case "files":
        body = files(p);
        break;
      default:
        return overview.replace(
          '<div class="grid">',
          nav + '<div class="grid">',
        );
    }
    return head + nav + body;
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
  function messages() {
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
    const a = people.find((x) => x.id === aid) ||
      people.find(x=>x.id===state.leadership?.primary) || people.find(canChat) || people[0];
    // Pin the visible recipient, even if the default changes while typing.
    if (!aid && state.leadership?.primary===a.id)
      window.history.replaceState(null,"","#messages/"+a.id+"/all");
    const projects = vals(P).filter(
      (p) => p.team.includes(a.id) || data().rooms[dm(a.id, p.id)],
    );
    const p = projects.find((p) => p.id === pid);
    const r = dm(a.id, p?.id);
    const side =
      '<div class="tc-side">'+action("group","New group")+groupLinks()+'<h3>Direct messages</h3>' +
      people.map((x) => personLink(x.id, "all", a.id)).join("") +
      "<h3>Project conversations</h3>" +
      Object.keys(data().rooms)
        .filter((k) => k.startsWith("dm.") && !k.startsWith("dm.all."))
        .map((k) => {
          const [, id, who] = k.split(".");
          return link(
            "messages/" + who + "/" + id,
            '<div class="grow truncate">' +
              esc(agentName(who)) +
              '<small class="tc-project-name">' +
              esc(P[id]?.name) +
              "</small></div>" +
              badge(k),
            k === r,
          );
        })
        .join("") +
      "</div>";
    if(aid==="group"){
      const g=data().groups?.[pid];
      if(!g)return title("Group unavailable","Select a conversation from Chat.");
      const project=P[g.project];
      return title("Group chat","Selected participants only.")+
        chat("group."+g.project+"."+g.id,project,side,g.name,(project?.name||"General")+" · "+g.members.map(agentName).join(", "));
    }
    const scopes =
      '<select id="tc-scope" aria-label="Conversation context"><option value="all">General</option>' +
      projects
        .map(
          (x) =>
            `<option value="${x.id}" ${x === p ? "selected" : ""}>${esc(x.name)}</option>`,
        )
        .join("") +
      "</select>";
    return (
      title("Messages", "Private conversations with your agents.") +
      chat(
        r,
        p,
        side,
        a.name,
        a.role + " · " + (ready(a) ? "Available" : "Unavailable"),
        "",
        scopes,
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
          "Discuss milestones in Conversation or privately with your Leader.",
        ),
      action("propose", "Propose milestone", "", "primary"),
    );
  }
  function decisions(p) {
    return panel(
      "Decision record",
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
              ? action("replace", "Override", x.id)
              : "") +
            "</div>",
        )
        .join("") ||
        empty("Decisions and milestone approvals will appear here."),
      action("decision", "Record decision", "", "primary"),
    );
  }
  function files(p) {
    return panel(
      "Project documents",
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
          "Keep short text documents here. Files are stored for the Captain and are never run.",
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
      const saved=JSON.parse(localStorage.getItem(cache));
      if(saved?.at>Date.now()-7*86400000){
        shelf=saved;paused=true;
        for(const [map,items] of [[drafts,saved.drafts],[threads,saved.threads],[positions,saved.positions],[filters,saved.filters]])
          for(const [k,v] of items||[])map.set(k,v);
      }
    }catch{}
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
    shelf.pages[path]={y:window.scrollY,filter,review:window.leaderDesk?.reading(),open:Array.from(view.querySelectorAll("details"),(el,i)=>el.open?i:-1).filter(i=>i>=0)};
    const log=$("#tc-log"),area=$("#tc-form textarea");
    if(!room||!log)return;
    threads.set(room,thread);
    if(area){
      if(area.value||reply)drafts.set(key(),{text:area.value,intent:area.form.elements.intent.value,reply});
      else drafts.delete(key());
    }
    if(!loaded||paused||log.hasAttribute("aria-busy"))return;
    const top=log.getBoundingClientRect().top;
    const rows=[...log.querySelectorAll("[data-msg]")];
    const first=rows.find(x=>x.getBoundingClientRect().bottom>top);
    if(first)positions.set(key(),{id:first.dataset.msg,y:first.getBoundingClientRect().top-top,
      bottom:log.scrollHeight-log.scrollTop-log.clientHeight<35,last:rows.at(-1).dataset.msg,notify});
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
  document.addEventListener("visibilitychange",()=>{if(document.hidden)hide();});

  function restore(){
    const initial=!path;
    const changed=path!==location.hash;
    path=location.hash;
    const saved=shelf.pages[path];
    if(changed&&saved) view.querySelectorAll("details").forEach((el,i)=>el.open=saved.open.includes(i));
    if(jump?.activity&&jump.room===room&&$(".tc-activity"))$(".tc-activity").open=true;
    if(changed)window.scrollTo(0,saved?.y||0);
    if(initial&&saved?.review)window.leaderDesk?.resume(saved.review);
    persist();
  }
  function position(log){
    if(!loaded)return;
    const pos=positions.get(key());
    const rows=Array.from(log.querySelectorAll("[data-msg]"));
    const target=jump?.room===room&&!jump.activity?jump:null;
    const row=rows.find(x=>x.dataset.msg===(target?.id||pos?.id));
    const fresh=pos?.last&&pos.last!==rows.at(-1)?.dataset.msg;
    notify=!!(pos?.notify||fresh&&(paused||!pos?.bottom));
    if(row&&(target||!pos.bottom||notify)){
      log.scrollTop+=row.getBoundingClientRect().top-log.getBoundingClientRect().top-(target?20:pos.y);
      if(target)row.classList.add("tc-highlight");
    }else log.scrollTop=log.scrollHeight;
    if(target)jump=null;
    if(!document.hidden)paused=false;
    const latest=$("#tc-latest");
    function checkBottom(){
      if(log.scrollHeight-log.clientHeight-log.scrollTop<20)notify=false;
      latest.hidden=!notify;
    }
    checkBottom();
    log.onscroll=checkBottom;
  }
  function replyBar(){
    const bar=$("#tc-reply");
    if(!bar)return;
    const ref=findMessage(reply);
    bar.innerHTML=reply?action("cancelReply","↩ "+(ref?esc((ref.system?"Project update":agentName(ref.author))+" · "+ref.text.slice(0,45)):"Reply to message")+" ×"):"";
  }
  function suggest(area){
    const menu=$("#tc-suggest");
    const [kind,,id]=room.split(".");
    const ids=kind==="group"?data().groups[id].members:kind==="channel"?topicPeople(P[projectId]).map(a=>a.id):[id];
    const people=ids.map(person).filter(Boolean).map(a=>({name:agentName(a.id),disabled:!a.history&&!canChat(a)})).concat({name:"Captain"});
    let start,index,choices;
    function close(){menu.hidden=true;area.setAttribute("aria-expanded","false");area.removeAttribute("aria-activedescendant");}
    function pick(i){
      const entry=choices[i];
      if(!entry||entry.disabled||area.value.length-area.selectionStart+start+entry.name.length+2>area.maxLength)return;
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
    area.oninput=()=>{match();snapshot();};
    return e=>{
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
      return action("jump",esc(agentName(x.author)+" · "+label+" · "+stamp(x.at)),x.id);
    }).join("");
  }
  const timeline=(r,before="")=>apiPath(r,r.startsWith("channel.")
    ?"feed/discussion"+(before?"/"+before:"")
    :before?"before/"+before:"messages");

  let activityState={room:"",rows:[],more:false,top:0,sequence:0};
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
  function reportCard(m){
    if(!m.system)return "";
    const parts=m.text.match(/^(DEE|Librarian|Code & Fidelity Reviewer) · (Sprint review|Code review|Engineering Oversight|Monitoring|Leader review|Knowledge audit|Assignment knowledge|Assignment fidelity)\n([\s\S]+)/);
    if(!parts)return "";
    const row=reports().find(x=>m.report_id?x.id===m.report_id:x.answer===parts[3]);
    const model=m.report_model||row?.model||"";
    const flag=/^[\s*#_>!]*attention\b/i.test(parts[3]);
    const summary=parts[3].replace(/^[\s*#_>!]*attention[\s*:!-]*/i,"").replace(/[*#\x60]/g,"").replace(/\s+/g," ").trim();
    return '<section class="sr-card"><b>'+esc(parts[1]+" · "+jobName(parts[2]))+'</b> '+(flag&&!m.feedback?.dismissed?pill("Attention","warn"):"")+feedbackNote(m.feedback)+
      '<small>'+esc(model)+'</small><div class="sr-excerpt">'+(m.feedback?.note?"Original available in report":esc(summary.slice(0,148)+(summary.length>148?"…":"")))+'</div>'+
      '<button class="link" type="button" data-talk="report" data-value="'+esc(m.id)+'">View report</button></section>';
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
  const findMessage=id=>history.find(x=>x.id===id)||(activityState.room===room&&activityState.rows.find(x=>x.id===id))||(threadSource?.room===room&&threadSource.message.id===id?threadSource.message:null);
  let threadSource=null;
  function quick(m,anchor){
    if(!m)return;
    const activity=activityState.room===room&&activityState.rows.some(x=>x.id===m.id)&&!thread;
    const replies=history.some(x=>x.parent===m.id);
    const active=vals(P).some(p=>p.status==="active");
    const controls=($("#tc-form")?action(activity?"discuss":"reply","Reply",m.id,""):"")+
      (!thread? action("thread",replies||m.parent?"Open thread":"Start thread",m.parent||m.id,""):"")+
      (active?action("convert","Create assignment",m.id,"")+action("draft","Propose milestone",m.id,""):"")+
      action("createIssue","Create issue",m.id,"")+action("defer","Defer",m.id,"")+
      (m.report_id&&!m.text.includes("Review failed. Check model access in Workforce.")?
        action(m.feedback?.dismissed?"restore":"dismiss",m.feedback?.dismissed?"Undo dismissal":"No action needed",m.id,"")+
        action("correct",m.feedback?.note?"Edit correction":"Correct record",m.id,""):"")+
      (topicAt(room)?action((m.attention||m.status==="failed")&&!m.resolved?"resolve":"flag",(m.attention||m.status==="failed")&&!m.resolved?"Mark resolved":"Needs attention",m.id,"")+action("decision",m.decision?"Unmark decision":"Mark decision",m.id,""):"")+
      action("copyMessage","Copy text",m.id,"");
    window.chatView.sheet("Message actions",controls,"sheet",anchor);
  }
  function sprintNotice(project=""){
    const n=later().filter(x=>!x.sent&&x.when==="sprint"&&(!project||x.project===project)).length;
    return n?'<a class="line" href="#'+(project?esc(project)+'/':'')+'deferred"><b>Review for next sprint</b>'+count(n)+'</a>':"";
  }
  function deferredPage(project=""){
    const rows=later().filter(x=>!project||x.project===project);
    const groups=[["Needs attention",x=>x.attention],["With Leader",x=>!x.attention&&x.sent],
       ["Scheduled",x=>!x.attention&&!x.sent&&x.due],["Next sprint",x=>!x.attention&&!x.sent&&x.when==="sprint"],
       ["Someday",x=>!x.attention&&!x.sent&&x.when==="someday"]];
    function card(x){
      const [kind,,who]=x.room.split(".");
      const where=[P[x.project]?.name,kind==="group"?data().groups[who]?.name:kind==="dm"?"Direct · "+agentName(who):"Project",x.parent?"Thread":""].filter(Boolean).join(" · ");
      const owner=x.leader?agentName(x.leader):"Me";
      return '<article class="df-card"><small>'+esc(where)+'</small><b>'+esc(owner+" · "+(x.status==="Saved"?laterName(x):x.status))+'</b>'+
        '<p>'+esc((x.system?"Update":agentName(x.author))+" · "+x.preview)+'</p><small>'+esc(day(x.at)+" · "+stamp(x.at))+'</small>'+
        '<div class="actions">'+action("dfOpen","Original",x.id)+
        (x.sent?action("dfReply","Follow-up",x.id):action("dfEdit","Change",x.id)+
         (!x.attention?action("dfNow",x.leader?"Ask now":"Bring forward",x.id):""))+
        action("dfDone",x.sent?"Clear":"Done",x.id)+'</div></article>';
    }
    return (project?"":title("Deferred","Reminders and private Leader follow-ups."))+
      (rows.length?groups.map(([label,test])=>{const items=rows.filter(test);
        return items.length?panel(label+(label==="Next sprint"?" · Review at planning":""),items.map(card).join("")):"";}).join(""):empty("Nothing deferred here. Choose Defer from a message’s ••• menu."));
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
    if(available)owners.push({id:lead,name:"Ask "+agentName(lead)+" to follow up"});
    const now=new Date();
    const times=[["today","Later today"],["tomorrow","Tomorrow at 9 AM"],["week","Next Monday at 9 AM"],["sprint","Next sprint"],["someday","Someday"],["custom","Custom date and time"]].map(([id,name])=>({id,name}));
    const folders=vals(P).filter(x=>x.status!=="archived");
    if(!p&&!folders.length)throw Error("Create a project to file this reminder.");
    const folder=p?"":select("folder","File privately under",[{id:"none",name:"Choose project"},...folders],old?.folder||"none");
    show("Defer",'<div class="df-preview">'+esc(m.text)+'</div>'+folder+select("owner","For",owners,old?.leader||"me")+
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
    jump={room:r,id:entry.id,parent:entry.parent,activity:entry.activity};
    const [kind,pid,who]=r.split(".");
    location.hash=kind==="channel"?destination(pid,who):kind==="group"?"messages/group/"+who:"messages/"+who+"/"+pid;
  }
  function activityPanel(r){
    if(!r.startsWith("channel.")||thread)return "";
    const n=info(r).activity||0;
    if(!n)return "";
    if(activityState.room!==r)activityState={room:r,rows:[],more:false,top:0,sequence:0};
    return '<details class="tc-activity" id="activity-'+esc(r.split(".")[1])+'">'+
      '<summary>Project activity <span>'+n+'</span></summary>'+
      '<div class="tc-feed" role="region" aria-label="Routine project updates" tabindex="0"></div></details>';
  }
  function drawActivity(){
    const list=$(".tc-feed");
    if(!list||activityState.room!==room)return;
    const rows=activityState.rows.filter(x=>!members().length||members().includes(x.author));
    list.innerHTML=(rows.map(x=>
      '<div class="tc-event" data-activity="'+esc(x.id)+'"><div class="grow"><small>'+esc(day(x.at)+" · "+stamp(x.at))+'</small><div>'+
      (reportCard(x)||mark(x.text))+'</div></div>'+(moreActions(x.id))+'</div>'
    ).join("")||empty("No activity matches the current filter."))+
      (activityState.more?action("olderActivity","Earlier activity"):"");
    list.scrollTop=activityState.top;
    if(activityState.mark)list.querySelector('[data-activity="'+CSS.escape(activityState.mark)+'"]')?.classList.add("tc-highlight");
    if(jump?.activity&&jump.room===room){
      const node=list.querySelector('[data-activity="'+CSS.escape(jump.id)+'"]');
      if(node){activityState.mark=jump.id;node.classList.add("tc-highlight");list.scrollTop+=node.getBoundingClientRect().top-list.getBoundingClientRect().top;jump=null;}
      else if(activityState.more)loadActivity(true);
      else jump=null;
    }
    list.onscroll=()=>{if(list.isConnected)activityState.top=list.scrollTop;};
  }
  async function loadActivity(older=false){
    const box=$(".tc-activity"),list=$(".tc-feed"),current=activityState;
    if(!box?.open||current.room!==room||!list)return;
    const seq=++current.sequence;
    const before=older?current.rows.at(-1)?.id:"";
    if(!current.rows.length)list.textContent="Loading activity…";
    try{
      const page=await request("GET",apiPath(room,"feed/activity"+(before?"/"+before:"")));
      if(current!==activityState||seq!==activityState.sequence||!box.isConnected)return;
      const rows=page.messages.reverse();
      if(before)current.rows.push(...rows);
      else{
        const cut=current.rows.findIndex(x=>x.id===rows.at(-1)?.id);
        if(cut>=0&&current.rows.length>cut+1){
          current.rows=rows.concat(current.rows.slice(cut+1));
          drawActivity();return;
        }
        current.rows=rows;
      }
      current.more=page.more;
      drawActivity();
    }catch(e){
      if(box.isConnected)list.innerHTML=empty(esc(e.message))+action("refreshActivity","Retry");
    }
  }
  function bindActivity(){
    const box=$(".tc-activity");
    if(!box)return;
    if(jump?.room===room&&jump.activity)box.open=true;
    box.ontoggle=()=>{
      if(!box.isConnected)return;
      if(box.open){
        if(activityState.rows.length&&!jump?.activity)drawActivity();
        loadActivity();
      }
      snapshot();
    };
  }
  function chat(r, p, left, name, sub, right = "", extra = "") {
    if (room !== r) {
      room = r;
      thread = threads.get(r)||"";
      focus=null;
      history = [];
      if(activityState.room!==r)activityState={room:"",rows:[],more:false,top:0,sequence:0};
      revision = "";
      loaded = false;
      more = false;

    }
    if(jump?.room===r){thread=jump.parent;filters.delete(r);revision="";}
    const [kind, , key] = r.split("."),
      publicRoom = kind === "channel" || kind==="group",
      group=kind==="group"?data().groups[key]:null,
      roster=group?.members||p?.team||[],
      agent = A[key];
    const topic=topicAt(r);
    const blocked =
      p?.status === "archived" ||
      (group && p && roster.some(id=>!p.team.includes(id))) ||
      (!publicRoom && (!canChat(agent) || (p && !p.team.includes(key))));
    const hint = publicRoom
      ? "Type @ to mention a participant."
      : !ready(agent)
        ? "The agent is unavailable. Your message will wait up to an hour for a reply."
        : "Replies use your model account. Your assignment allowance stays the same.";
    const form = topic?.state==="Completed"?'<div class="tc-block">Completed · '+action("topicState","Reopen conversation","Active")+'</div>':blocked
      ? '<div class="tc-block">Read only · ' +
        (p?.status === "archived"
          ? "Archived project"
          : group
            ? "Project membership changed. Start a new group."
            : "A current member with an enabled CLI is required.") +
        "</div>"
      : `<div id="tc-reply"></div><form id="tc-form"><div id="tc-suggest" role="listbox" aria-label="Participants" hidden></div><textarea aria-controls="tc-suggest" aria-autocomplete="list" aria-expanded="false" aria-label="Message" rows="2" maxlength="3000" required placeholder="${thread ? "Reply in thread" : publicRoom ? (group?"Message group":topic?"Message "+esc(agentName(topic.members[0])):"Message project") : "Write to " + esc(agent.name)}"></textarea><div class="row"><div class="actions"><select name="intent" aria-label="Intent"><option>Discuss</option><option>Suggest</option></select></div><button class="primary" type="submit">Send</button></div><small>${hint}</small></form>`;
    const toolbar=publicRoom?(topic?action("topicSummary","Summary",topic.id):"")+filterButton()+(p&&!topic?action("catchup","Catch up"):"")+(group?action("participants","Members"):""):"";
    return `<div class="tc-shell" data-kind="${kind}">${left}<div class="tc-chat"><div class="tc-head"><div class="grow"><h2>${esc(name)}</h2><small>${esc(sub)}</small></div>${extra}${toolbar}</div><div id="topic-live" role="status">${topic?.working?.length?esc(topic.working.filter(v=>!v.includes("reply queued")&&!v.includes("is responding")).join(" · ")):""}</div>${activityPanel(r)}<div id="tc-thread"></div><div class="tc-new"><button id="tc-latest" type="button" data-talk="latest" hidden>New messages ↓</button></div><div id="tc-log" aria-label="Messages" role="log"></div>${form}</div>${right}</div>`;
  }
  function drawLog() {
    const log = $("#tc-log");
    if (!log) return;
    const root = thread&&findMessage(thread);
    $("#tc-thread").innerHTML = thread ? action("back", "← All messages") : "";
    const selected=members();
    const inside=history.filter(x=>{
      if(thread)return x.id===thread||x.parent===thread;
      if(selected.length)return selected.includes(x.author);
      return !x.parent||!history.some(y=>y.id===x.parent);
    });
    if(root&&!inside.some(x=>x.id===root.id))inside.unshift(root);
    let prev;
    log.innerHTML =
      (more ? action("older", "Load earlier messages") : "") +
      (inside
        .map((m) => {
          const date = day(m.at);
          const grouped =
            prev && !m.activity_quote &&
            !prev.system && !m.system && prev.author === m.author &&
            m.at - prev.at < 240 &&
            date === day(prev.at) &&
            prev.intent === m.intent;
          const head =
            !prev || date !== day(prev.at)
              ? '<div class="tc-day">' + date + "</div>"
              : "";
          const adjacent=prev?.id===m.reply_to;
          prev = m;
          const captain = m.author === "captain" && !m.system;
          const replies = history.filter((x) => x.parent === m.id);
          const status = {
            waiting: "Waiting for " + agentName(m.target),
            answering: agentName(m.target) + " is responding",
            failed: "No reply received",
            cancelled: "Reply cancelled",
          }[m.status];
          const who = m.system ? "" : captain
            ? '<span class="avatar tc-cap">' +
              esc(state.owner.slice(0, 1).toUpperCase()) +
              "</span>"
            : avatar(person(m.author));
          const ref=m.reply_to&&history.find(x=>x.id===m.reply_to);
          const controls=(!thread&&replies.length?action("thread",replies.length+(replies.length===1?" reply":" replies")+count(replies.filter(x=>!x.seen).length),m.id):"")+moreActions(m.id);
          return (
            head +
            `<article class="tc-msg ${m.system?"tc-update":""} ${captain ? "from-owner" : "from-agent"} ${grouped ? "grouped" : ""}" data-msg="${m.id}">${grouped ? "<time>" + stamp(m.at) + "</time>" : who}<div class="grow">${m.system ? '<div class="tc-author"><b>'+(m.followup?"Deferred follow-up":"Project update")+'</b><time>'+stamp(m.at)+'</time></div>' : grouped ? "" : '<div class="tc-author"><b>' + esc(agentName(m.author)) + "</b><small>" + esc(captain ? "Captain" : person(m.author)?.role||"Project member") + "</small><time>" + stamp(m.at) + "</time>" + (m.intent === "Suggest" ? pill("Suggestion") : "") + "</div>"}${m.activity_quote?'<div class="tc-quote">↩ Project update · '+esc(m.activity_quote)+"</div>":ref&&(captain||!adjacent)?'<div class="tc-quote">↩ '+esc(agentName(ref.author)+" · "+ref.text.slice(0,65))+"</div>":""}${m.decision?pill("Decision","good"):""}${m.attention&&!m.resolved&&!m.feedback?.dismissed?pill("Needs attention","warn"):""}${m.linked_job?pill("Assigned","good"):""}${reportCard(m)||"<p>"+mark(m.text)+"</p>"}${window.leaderDesk?.inline(m.review) || ""}${status ? '<div class="tc-status">' + esc(status) + (m.status === "failed" ? action("retry", "Retry", m.id) + action("cancel", "Dismiss", m.id) : m.status === "cancelled" ? "" : action("cancel", "Cancel reply", m.id)) + "</div>" : ""}<div class="tc-tools ${replies.length ? "shown" : ""}">${controls}</div></div></article>`
          );
        })
        .join("") || empty(loaded ? (selected.length?"No matching messages in this view.":"No messages yet.") : "Loading messages…"));
    if (thread && !root && more)
      $("#tc-thread").insertAdjacentHTML(
        "beforeend",
        "<small>Load earlier messages to see the original post.</small>",
      );
    window.chatView.decorate(loaded);
    log.removeAttribute("aria-busy");replyBar();position(log);
    watch?.disconnect();
    const unread = inside.filter((x) => !x.seen);
    if (unread.length) {
      const r = room;
      watch = new IntersectionObserver(
        (entries) => {
          if (document.hidden || modal.open || r !== room) return;
          const ids = entries
            .filter((e) => e.isIntersecting && e.target.isConnected)
            .map((e) => e.target.dataset.msg);
          if (ids.length)
            request("PUT", apiPath(r, "seen"), { ids })
              .then(() => {
                if (r === room)
                  for (const x of history)
                    if (ids.includes(x.id)) x.seen = true;
              })
              .catch(() => {});
        },
        { root: log },
      );
      for (const m of unread) {
        const el = log.querySelector('[data-msg="' + m.id + '"]');
        if (el) watch.observe(el);
      }
    }
  }
  function remember() {
    snapshot();
    const area=$("#tc-form textarea");
    focus=area&&area===document.activeElement?[area.selectionStart,area.selectionEnd]:null;
    watch?.disconnect();
    generation++;
  }
  async function update() {
    const token = ++generation;
    if (!$("#tc-log")) {
      paused=false;
      window.chatView.setup();
      room = "";
      thread = "";
      history = [];
      return;
    }
    const form = $("#tc-form"),
      draft = drafts.get(key());
    if (form) {
      const area = form.querySelector("textarea");
      if (draft) {
        area.value = draft.text;
        form.elements.intent.value = draft.intent;
      }
      reply=draft?.reply||"";
      const choosing=suggest(area);
      if (focus) {
        area.focus({ preventScroll: true });
        area.setSelectionRange(...focus);
      }
      form.onsubmit = send;
      form.querySelector("button[type=submit]").disabled = busy.has(key());
      area.onkeydown = (e) => {
        if(choosing(e))return;
        if (!window.chatView.isChat() && e.key === "Enter" && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          form.requestSubmit();
        }
      };
    }
    if ($("#tc-scope"))
      $("#tc-scope").onchange = (e) =>
        (location.hash =
          "messages/" + room.split(".")[2] + "/" + e.target.value);
    bindActivity();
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
    const cut = history.findIndex((m) => m.id === page.messages[0]?.id);
    if (cut > 0) history = history.slice(0, cut).concat(page.messages);
    else {
      history = page.messages;
      more = page.more;
    }
    if(thread&&!history.some(x=>x.id===thread)){
      const entry=await request("GET",apiPath(room,"entry/"+thread));
      if(token!==generation)return;
      if(entry.activity)threadSource={room,message:entry};
    }
    const wanted=[jump?.room===room&&!jump.activity?jump.id:positions.get(key())?.id,threadSource?.room===room&&threadSource.message.id===thread?"":thread,activityState.room===room&&activityState.rows.some(x=>x.id===reply)?"":reply].filter(Boolean);
    while(more&&history.length&&wanted.some(id=>!history.some(m=>m.id===id))){
      const older=await request("GET",timeline(room,history[0].id));
      if(token!==generation)return;
      if(!older.messages.length)break;
      history=older.messages.concat(history);more=older.more;
    }
    loaded = true;
    revision = signature;
    drawLog();
  }
  // A heartbeat must not replace the textarea while the phone keyboard is open.
  function refreshFocused() {
    const log = $("#tc-log");
    if (!log || !room || !loaded ||
        document.activeElement !== $("#tc-form textarea")) return false;
    capture();
    window.chatView.dock();
    if(topicAt(room)&&$("#topic-live"))$("#topic-live").textContent=topicAt(room).working.filter(v=>!v.includes("reply queued")&&!v.includes("is responding")).join(" · ");
    if(room.startsWith("channel.")&&$(".tc-side")&&P[projectId]){
      const side=$(".tc-side"),open=Array.from(side.querySelectorAll("details[open]"),v=>v.querySelector("summary").textContent.split(" · ")[0]);
      side.innerHTML=topicList(P[projectId],room.split(".")[2]);
      side.querySelectorAll("details").forEach(v=>{if(open.includes(v.querySelector("summary").textContent.split(" · ")[0]))v.open=true;});
    }
    if($(".tc-activity")?.open)loadActivity();
    syncLog(++generation).catch((e) => toast(e.message));
    return true;
  }
  let lastAlert;
  function after() {
    const newest=data().alerts?.[0];
    if(lastAlert!==undefined&&newest&&newest.at>lastAlert&&newest.room!==room&&!document.hidden)
      toast(agentName(newest.author)+" · New reply or mention");
    lastAlert=Math.max(lastAlert||0,newest?.at||0);
    projectId = Object.hasOwn(P, route) ? route : "";
    if (route === "messages" && room && P[room.split(".")[1]])
      projectId = room.split(".")[1];
    $('nav a[href="#deferred"]')?.insertAdjacentHTML("beforeend",count(dueCount()));
    const nav = $('nav a[href="#messages"]');
    if(data().alerts?.length)nav?.insertAdjacentHTML("afterend",action("alerts","Replies · "+data().alerts.length));
    if (nav) nav.insertAdjacentHTML("beforeend", count(total("dm.")+total("group.")));
    for (const p of vals(P))
      document
        .querySelector('.rail a[href="#' + p.id + '"]')
        ?.insertAdjacentHTML(
          "beforeend",
          count(total("channel." + p.id + ".")),
        );
    $(".owner .avatar").textContent = state.owner.slice(0, 1).toUpperCase();
    update().catch((e) => toast(e.message));
  }
  async function send(e) {
    e.preventDefault();
    const form = e.target,
      area = form.querySelector("textarea"),
      text = area.value.trim(),
      draftKey = key(),
      r = room;
    if (!text || busy.has(draftKey)) return;
    const data = {
      ...Object.fromEntries(new FormData(form)),
      text,
      parent: thread,reply_to:reply,
    };
    busy.add(draftKey);
    form.querySelector("button[type=submit]").disabled = true;
    try {
      await request("POST", apiPath(r, "messages"), data);
      if (key() === draftKey) {
        const current = $("#tc-form textarea");
        if (current?.value.trim() === text) {
          reply="";replyBar();
          current.value = "";
          current.focus();
          $("#tc-log").scrollTop = $("#tc-log").scrollHeight;
        }
      }
      if (drafts.get(draftKey)?.text.trim() === text) drafts.delete(draftKey);
      positions.delete(draftKey);
      persist();revision = "";
    } catch (err) {
      toast(err.message);
    } finally {
      busy.delete(draftKey);
      await refresh(true);
    }
  }
  function finish(path, method = "POST", extra = {}) {
    return async (d) => {
      await request(method, path, { ...d, ...extra });
      modal.close();
      await refresh(true);
    };
  }
  async function click(op, id, anchor) {
    const p = P[projectId],
      m = findMessage(id),
      item = p && currentPlan(p).find((x) => x.id === id);
    const path = (s) => docPath(projectId, s);
    const x=topicAt(room);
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
        if(room===source){revision="";drawActivity();drawLog();}
        await refresh(true);
        if(room===source)await loadActivity();
        toast(action==="dismiss"?"No action needed. Undo from the report menu.":action==="restore"?"Report restored.":action==="clear"?"Correction removed.":"Correction saved.");
      }
      if(op!=="correct")return save(op);
      return show("Correct record",'<small>Describe what the report got wrong and the correct cause. Project members and future reviews will see your correction. The original stays available.</small><label>Captain correction<textarea name="note" maxlength="1200" '+(m.feedback?.note?"":"required")+'>'+esc(m.feedback?.note||"")+'</textarea></label>'+(m.feedback?.note?"<small>Clear the text to remove your correction.</small>":""),"Save",async d=>{await save(d.note.trim()?"correct":"clear",d.note.trim());modal.close();});
    }
    if(op==="quick")return quick(m,anchor);
    if(op==="defer")return deferForm(room,m);
    const markHandled=async()=>{if(x&&m?.attention&&!m.resolved)await topicCall(p,x,"resolve",{message:m.id});};
    if(op==="createIssue")return window.githubDesk.fromMessage(m.feedback?.note||m.text,P[room.split(".")[1]],markHandled);
    if(op==="copyMessage"){
      try{await navigator.clipboard.writeText(m.text);toast("Copied.");}
      catch{show("Copy text",'<textarea readonly>'+esc(m.text)+'</textarea>',"");modal.querySelector("textarea").select();}
      return;
    }
    if(op==="olderActivity"||op==="refreshActivity")return loadActivity(op==="olderActivity");
    if(op==="discuss"){
      const panel=$(".tc-activity");
      if(!panel||activityState.room!==room||!activityState.rows.some(x=>x.id===id))return;
      panel.open=false;
      return click("reply",id);
    }
    if(op==="latest"){const log=$("#tc-log");log.scrollTop=log.scrollHeight;notify=false;$("#tc-latest").hidden=true;snapshot();return;}
    if(op==="reply"||op==="cancelReply"){
      reply=op==="reply"?id:"";replyBar();$("#tc-form textarea")?.focus();snapshot();return;
    }
    if(op==="alerts")return show("Replies and mentions",alerts()||"<p>All caught up.</p>","");
    if(op==="jump"){
      modal.close();jump=data().alerts.find(x=>x.id===id);
      if(!jump)return;
      const [kind,pid,who]=jump.room.split(".");
      const hash="#"+(kind==="channel"?destination(pid,who):kind==="group"?"messages/group/"+who:"messages/"+who+"/"+pid);
      if(location.hash===hash)paint();else location.hash=hash;
      return;
    }
    if(op==="group"){
      const projects=vals(P).filter(x=>x.status!=="archived");
      const start=p&&p.status!=="archived"?p.id:"all";
      const choices=pid=>vals(A).filter(a=>a.enabled&&(pid==="all"||P[pid]?.team.includes(a.id))).map(a=>check("members",a.name+(canChat(a)?"":" · read only"),a.id,false)).join("");
      show("New group",field("name","Group name")+select("project","Context",[{id:"all",name:"General"},...projects],start)+
        '<small>Select at least two agents. Membership is fixed. Only selected agents can receive this history.</small><div id="group-members">'+choices(start)+'</div>',"Create group",async(d,form)=>{
        const g=await request("POST","conversations/groups",{name:d.name,project:d.project,members:form.getAll("members")});
        modal.close();await refresh(true);location.hash="messages/group/"+g.id;
      });
      modal.querySelector("[name=project]").onchange=e=>$("#group-members").innerHTML=choices(e.target.value);
      return;
    }
    if(op==="participants"){
      const g=data().groups[room.split(".")[2]];
      return show("Group members","<p>You · Captain</p>"+g.members.map(id=>"<p>"+esc(agentName(id))+(canChat(A[id])?"":" · read only")+"</p>").join(""),"");
    }
    if(op==="filterAgents"){
      const ids=data().groups?.[room.split(".")[2]]?.members||topicPeople(p).map(a=>a.id);
      const r=room;
      return show("Show messages from",'<small>Leave all unchecked to show everyone. Opening a thread shows the entire discussion.</small>'+
        ["captain",...ids].map(a=>check("authors",a==="captain"?"You":agentName(a),a,members().includes(a))).join(""),"Apply",(_,form)=>{
          filters.set(r,form.getAll("authors"));modal.close();remember();thread="";view.innerHTML="";paint();
        });
    }
    if(op==="catchup"&&p){
      const lead=p.lead;
      return show("Private catch-up","<p>Ask "+esc(agentName(lead))+" to summarize shared work, decisions and blockers for "+esc(p.name)+" in your private project chat.</p>","Ask Leader",async()=>{
        await request("POST",path("catchup/"+lead),{});
        modal.close();location.hash="messages/"+lead+"/"+p.id;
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
    if (op === "thread" || op === "back") {
      remember();
      thread = op === "thread" ? id : "";threads.set(room,thread);revision="";
      $("#tc-log").scrollTop = $("#tc-log").scrollHeight;
      view.innerHTML = "";
      paint();
      $("#tc-form textarea")?.focus();
      return;
    }
    if (op === "older") {
      const r = room,
        head = history[0]?.id;
      const page = await request("GET", timeline(r,head));
      if (room !== r || head !== history[0]?.id) return;
      const log = $("#tc-log"),
        height = log.scrollHeight;
      history = page.messages.concat(history);
      more = page.more;
      drawLog();
      log.scrollTop = log.scrollHeight - height;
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
      );
    if (op === "decision" || op === "replace")
      return show(
        op === "decision" ? "Record decision" : "Override decision",
        field("text", "Decision", "", true) +
          (id ? field("reason", "Why is this changing?", "", true) : ""),
        "Record decision",
        finish(path("decisions"), "POST", { prior: id }),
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
      );
    if (op === "direct" || op === "convert") {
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
    if(b?.closest("#mc-panel"))$("#mc-panel").close();
    if (b)
      click(b.dataset.talk, b.dataset.value,b).catch((err) => toast(err.message));
  });
  return { formatted,canChat, openReport, boot, restore, alerts, snapshot,clear(){try{localStorage.removeItem(cache)}catch{}cache=null;},
    savedFilter:()=>shelf.pages[location.hash]?.filter||"all",
    projectPage, activity, messages, feed, inbox, remember, after, refreshFocused, sprintNotice, deferredPage,dueCount };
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
    const active=Object.hasOwn(P,route)?"projects":route;
    const plans=Object.values(state.talk.plans).flat().filter(x=>x.status==="Proposed").length;
    const n=(window.leaderDesk?.pending()||0)+plans;
    const item=(key,name,symbol,badge="")=>'<a href="#'+key+'"'+(active===key?' aria-current="page"':'')+'>'+ico(symbol)+name+badge+'</a>';
    const unread=find('#nav a[href="#messages"] .tc-count')?.outerHTML||"";
    const notices=state.talk.alerts?.length||0;
    const projectUnread=Object.entries(state.talk.rooms).reduce((n,[r,v])=>n+(r.startsWith("channel.")?v.unread:0),window.talk.dueCount());
    const html=item("messages","Chat","message-square",unread)+item("projects","Projects","folder-kanban",projectUnread?'<span class="tc-count">'+projectUnread+'</span>':"")+
      item("team","Workforce","users")+item("approvals","Approvals","list-checks",n?'<span class="tc-count">'+n+'</span>':"")+
      '<button type="button" data-mc="menu" aria-haspopup="dialog"'+(!["messages","projects","team","approvals"].includes(active)?' aria-current="page"':'')+'>'+icon("more")+'More'+(notices?'<span class="tc-count">'+notices+'</span>':"")+'</button>';
    if(bar.innerHTML!==html)bar.innerHTML=html;
  }
  function primaryButton(){
    return workspaceLeaders().length>1?'<button data-mc="leaders">Primary Leader · '+esc(A[state.leadership.primary]?.name)+'</button>':"";
  }
  function more(){
    const links=["library","home","settings"].map(key=>find('#nav a[href="#'+key+'"]')?.outerHTML||"").join("");
    sheet("More",(state.talk.alerts?.length?'<button data-talk="alerts">Replies and mentions · '+state.talk.alerts.length+'</button>':"")+'<div class="mc-links">'+links+'</div>'+primaryButton()+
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
      const glyphs={flag:"circle-alert",resolve:"list-checks",decision:"list-checks",reply:"message-square",discuss:"message-square",thread:"layers",convert:"list-checks",draft:"folder-plus",createIssue:"circle-alert",defer:"timer",dismiss:"list-checks",restore:"rotate-ccw",correct:"pencil",copyMessage:"copy"};
      for(const el of panel.querySelectorAll("button[data-talk]")){
        const op=el.dataset.talk;
        if(op==="convert"||op==="defer")el.insertAdjacentHTML("beforebegin","<hr>");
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
    const kind=find(".tc-shell")?.dataset.kind;
    const shared=kind==="channel"||kind==="group";
    const direct=narrow.matches && (shared || route==="messages"&&!!find("#tc-scope"));
    doc.classList.toggle("mc-shared",!!shared&&direct);
    doc.classList.toggle("mc-active", direct);
    if(!direct)doc.classList.remove("mc-keyboard");
    dock();
    if (!find('header [data-mc="theme"]')) find("header").insertAdjacentHTML("beforeend",themeButton());
    if (!direct) return;
    if (find(".mc-title")) return;
    const head = find(".tc-head");
    const title = find(".tc-head h2").textContent;
    const scope = find("#tc-scope");
    const indicator=find('.tc-head [data-talk="filterAgents"]')?.textContent;
    const context = shared?(kind==="group"?"Group · "+(P[state.talk.groups?.[location.hash.split("/")[2]]?.project]?.name||"General"):(P[route]?.name||"Project conversation")):(scope.value === "all" ? "General" : scope.selectedOptions[0].textContent);
    head.insertAdjacentHTML("afterbegin",
      '<button type="button" class="mc-title" data-mc="'+(kind==="channel"?"topics":"chats")+'" aria-label="Switch conversation">' +
      '<span>' + esc(title) + icon("down") + '</span>' +
      (context ? '<small>' + esc(context+(indicator?.startsWith("Filter")?" · "+indicator:"")) + '</small>' : '') + '</button>' + (shared?button("shared","Conversation options","more"):"") );
    const form = find("#tc-form");
    if (!form && find(".tc-block")?.textContent.includes("enabled CLI")) {
      find(".tc-block").textContent = "Read only · " + title + " isn’t set up for chat.";
    }
    if (form) {
      const area = form.querySelector("textarea");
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
      form.classList.toggle("mc-suggest",form.elements.intent.value === "Suggest");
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
        '<h1>How can I help?</h1>';
    }
    for(const tools of log.querySelectorAll(".tc-tools")){
      const row=tools.closest("article"),text=row.querySelector("p");
      if(!tools.children.length||!text)continue;
      text.tabIndex=0;
      text.setAttribute("role","button");
      text.setAttribute("aria-haspopup","dialog");
      text.setAttribute("aria-description","Open message actions");
      const open=()=>{
        if(window.getSelection()?.toString())return;
        tools.querySelector(".tc-quick")?.click();
      };
      text.onclick=open;
      text.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();open();}};
    }
  }
  function settings() {
    const scope=find("#tc-scope"), intent=find('#tc-form [name="intent"]');

    sheet("Chat options", '<label>Project<select id="mc-project">' + scope.innerHTML + '</select></label>' +
      '<label>Intent<select id="mc-intent">' + intent.innerHTML + '</select></label>' +
      '<p>' + esc(find("#tc-form small").textContent) + '</p>' +

      '<button type="button" class="primary" data-mc="apply">Done</button>');
    find("#mc-project").value=scope.value;
    find("#mc-intent").value=intent.value;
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
      case "menu": more();break;
      case "topics":{
        panel.close();
        sheet("Conversations",find(".tc-side").innerHTML+'<button data-mc="sections">Project sections</button>');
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
        sheet("Conversations",'<div class="mc-links mc-people">'+find(".tc-side").innerHTML+'</div>'+primaryButton()+
          (find("#tc-form") ? '<button data-mc="options">Chat options</button>' : ''));
        break;
      case "shared":
      case "options":{
        panel.close();
        if(b.dataset.mc==="options"){
          const hasProject=!!P[route]||!!P[find("#tc-scope")?.value]||!!P[state.talk.groups?.[location.hash.split("/")[2]]?.project];
          sheet("Chat options",'<button data-talk="group">Invite to a new group</button>'+
            (hasProject?'<button data-talk="upload">Add project document</button>':'')+
            '<button data-mc="shared">Conversation settings</button>');
          break;
        }
        if(!doc.classList.contains("mc-shared")){settings();break;}
        const controls=Array.from(document.querySelectorAll(".tc-head > [data-talk],.tc-side [data-talk=group]"));
        sheet("Conversation options",
          controls.map(x=>x.outerHTML).join("")+(route!=="messages"?'<button data-mc="topics">Conversations</button><button data-mc="sections">Project sections</button>':"")+
          '<button data-mc="close">Done</button>');
        break;
      }
      case "apply": {
        const scope=find("#tc-scope"), form=find("#tc-form");
        const target=find("#mc-project").value, intent=find("#mc-intent").value;
        panel.close();
        if (!scope || !form) break;
        if (scope.value !== target) {
          scope.value=target;
          scope.dispatchEvent(new Event("change"));
          window.addEventListener("hashchange",()=>{
            const next=find("#tc-form");
            if (next) {
              next.elements.intent.value=intent;
              next.classList.toggle("mc-suggest",intent==="Suggest");
            }
          },{once:true});
        } else {
          form.elements.intent.value=intent;
          form.classList.toggle("mc-suggest",intent==="Suggest");
        }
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
