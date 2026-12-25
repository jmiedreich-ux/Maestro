const $ = (q) => document.querySelector(q),
  modal = $("#modal"),
  view = $("#view"),
  esc = (x) =>
    String(x ?? "").replace(
      /[<>&"']/g,
      (c) =>
        ({
          "<": "&lt;",
          ">": "&gt;",
          "&": "&amp;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const ico = (n) => n==="gear"?'<svg aria-hidden="true" class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M10 2h4l.7 2.6 2 .9 2.5-1.1 2 3.5-2 1.9v4.4l2 1.9-2 3.5-2.5-1.1-2 .9L14 22h-4l-.7-2.6-2-.9-2.5 1.1-2-3.5 2-1.9V9.8l-2-1.9 2-3.5 2.5 1.1 2-.9Z"/><circle cx="12" cy="12" r="3.4"/></svg>':
  `<svg aria-hidden="true" class="icon"><use href="/icons.svg#${n}"/></svg>`;
const btn = (action, text, icon = "", cls = "", id = "") =>
  `<button type="button" class="${cls}" data-action="${action}" data-id="${id}">${icon ? ico(icon) : ""}${text}</button>`;
const square = (i, n = 0) => `<span class="square t${n}">${ico(i)}</span>`;
const pages = {
  home: ["Overview", "layout-dashboard"],
  projects: ["Projects", "folder-kanban"],
  ...(window.talk ? { messages: ["Messages", "message-square"] } : {}),
  team: ["Workforce", "users"],
  work: ["Assignments", "list-checks"],
  activity: ["Activity", "timer"],
  memory: ["Handbook", "book-open"],
};
let state,
  A,
  P,
  J,
  route,
  filter = "all",
  timer,
  epoch = 0;
if(window.maestroNetwork){
  pages.home[0]="Home";
  pages.messages[0]="Chat";
  pages.settings=["Settings","gear"];
  pages.health=["System Health","activity"];
}
if (window.maestroNetwork) pages.machines = ["Machines", "plug"];
if(window.libraryDesk)pages.library=["Library","book-open"];
if (window.talk) pages.deferred=["Deferred","timer"];
if (window.githubDesk) pages.issues=["Issues","circle-alert"];
if (window.githubDesk) pages.github = ["GitHub","folder"];
if (window.leaderDesk) pages.approvals = ["Approvals", "list-checks"];
if (!window.maestroNetwork && /^#[A-Za-z0-9_-]{43}$/.test(location.hash)) {
  sessionStorage.setItem("key", location.hash.slice(1));
  history.replaceState(null, "", "/");
}
async function api(op, d = {}) {
  if (window.maestroNetwork) return window.maestroNetwork.api(op, d);
  const r = await fetch("/api/" + op, {
    method: "POST",
    headers: {
      Authorization: "Bearer " + sessionStorage.getItem("key"),
      "Content-Type": "application/json",
    },
    body: JSON.stringify(d),
  });
  if (op === "bootstrap" && r.ok) return r.blob();
  const data = await r.json();
  if (!r.ok) throw Error(data.error || "Request failed");
  return data;
}
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").hidden = true), 4200);
}
const vals = Object.values;
const avatar = (a) =>
  `<span class="avatar t${[...vals(A),...(state.specialists||[])].indexOf(a) % 5}" title="${esc(a.name)}">${esc(
    ((a.name.split(/\s+/).length===1&&[...vals(A),...(state.specialists||[])].some(v=>v.id!==a.id&&v.name[0]?.toLowerCase()===a.name[0]?.toLowerCase())?a.name.slice(0,2):"")|| (a.id==="reviewer"?"Reviewer":a.name)
      .split(/\s+/)
      .slice(0, 2)
      .map((w) => w[0])
      .join("")
      .toUpperCase()),
  )}</span>`;
const pill = (v, c = "") =>
  `<span class="pill ${c}"><i class="dot"></i>${esc(v)}</span>`;
const elapsed = (t) => {
  let n = Math.max(0, Math.floor(state.now - t));
  return n < 60
    ? "Just now"
    : n < 3600
      ? Math.floor(n / 60) + "m ago"
      : n < 86400
        ? Math.floor(n / 3600) + "h ago"
        : new Date(t*1000).toLocaleDateString([],{month:"short",day:"numeric",...(new Date(t*1000).getFullYear()!==new Date().getFullYear()?{year:"numeric"}:{})});
};
const busy = (a) => J.some((j) => j.agent === a.id && j.state === "running");
const online = a=>!a.providerNotice&&!!(a.history?a.online:a.enabled&&a.control?.mode!=="stopped"&&(a.control?.session_host?a.session_available&&!a.needsModel:a.seen&&state.now-a.seen<35));
function presence(a) {
  if(window.maestroNetwork)return window.maestroNetwork.summary(a).status;
  if (a.enabled && a.control?.mode === "stopped" && !busy(a))
    return pill("Stopped");
  return !a.enabled
    ? pill("Disabled")
    : busy(a)
      ? pill("Working", "run")
      : online(a)
        ? pill("Online", "good")
        : pill(a.seen ? "Offline" : "Unpaired");
}
function title(name, sub, buttons = "") {
  return `<div class="heading"><div class="grow"><h1>${esc(name)}</h1><p>${esc(sub)}</p></div><div class="actions">${buttons}</div></div>`;
}
function panel(name, content, more = "") {
  return `<div class="panel"><div class="section"><h2>${name}</h2>${more}</div>${content}</div>`;
}
const empty = (t) => `<div class="empty">${t}</div>`;
const more = (n) =>
  `<a class="link" href="#${n}">View all ${ico("arrow-up-right")}</a>`;
const badge = (j) =>
  pill(
    {
      attention: window.workspaceUX?"Stopped":"Needs review",
      done: "Completed",
      running: "Running",
      queued: "Queued",
      closed: "Closed",
    }[j.state],
    { attention: j.state==="attention"&&(!window.workspaceUX||workspaceUX.needsJob(j))?"warn":"", done: "good", running: "run", queued: "warn" }[j.state],
  );
function projectRow(p) {
  if (window.workspaceUX) return workspaceUX.projectRow(p);
  const unread=window.talk?.updates(p.id)||0;
  const plans=Object.values(state.operations?.plans||{}).filter(x=>x.project===p.id);
  const total=new Set(plans.map(x=>x.id)).size;
  const workCount=total+(total===1?" assignment":" assignments");
  const asks=p.status!=="active"?[]:(state.talk?.requests||[]).filter(q=>q.project===p.id&&q.state==="open"&&
    q.author===p.lead&&q.room.startsWith("channel."+p.id+".")).sort((a,b)=>b.at-a.at);
  const newest=asks[0];
  const blocked=plans.some(x=>x.state==="Attention"||x.state==="Blocked"||
    (["Active","Reviewing"].includes(x.state)&&x.reason&&!x.needs_decision&&!x.jobs?.some(id=>state.jobs[id]?.state==="running")));
  const busy=J.some(j=>j.project===p.id&&j.state==="running")||
    Object.entries(state.talk?.rooms||{}).some(([r,v])=>r.startsWith("channel."+p.id+".")&&v.answering);
  const status=p.status!=="active"?(p.status==="paused"?"Paused":"Archived"):
    newest?"Needs you":blocked?"Blocked":busy?"Working":"Active";
  const direct=newest&&p.id+"/conversation/"+newest.room.split(".")[2]+"/focus/"+newest.message;
  const badge=window.talk?.statusBadge({label:status})||pill(status);
  const action=newest?'<a class="project-question" href="#'+esc(direct)+'" aria-label="Needs you · Open the latest question from '+esc(A[p.lead].name)+'">'+badge+'</a>':badge;
  const other=asks.length>1?'<button type="button" class="link" data-talk="read-requests" data-value="'+esc(p.id)+'" aria-label="Review all requests">+'+(asks.length-1)+'</button>':"";
  const due=(state.talk?.deferred||[]).filter(x=>x.project===p.id&&x.attention).length;
  const n = vals(P).indexOf(p),
    jobs = J.filter((j) => j.project === p.id),
    pending = jobs.filter((j) => j.state === "queued").length;
  return `<div class="line project-row"><a class="project-open" href="#${esc(p.id)}">${square(["layers", "timer", "panels-top-left", "box", "orbit"][n % 5], n % 5)}<div class="grow"><h3 class="project-chat-title"><span class="truncate">${esc(p.name)}</span>${unread?'<span class="tc-count" aria-label="'+unread+' unread messages">'+unread+'</span>':""}</h3><small class="truncate">${esc(A[p.lead].name)} leads · ${due?due+" deferred due · ":""}${window.talk?workCount:jobs.length+" assignments"}</small></div><div class="stack">${p.team
    .slice(0, 4)
    .map((x) => avatar(A[x]))
    .join(
      "",
    )}</div></a>${action}${other}<a class="project-arrow" href="#${esc(p.id)}" aria-label="Open ${esc(p.name)}" tabindex="-1">${ico("chevron-right")}</a></div>`;
}
function roster(people) {
  return (
    people
      .map(
        (a) =>
          `<a class="line" href="#${a.id}">${avatar(a)}<div class="grow"><h3 class="truncate">${esc(a.name)}</h3><small class="truncate">${esc(a.role)} · ${esc(a.runtime)}</small></div>${presence(a)}</a>`,
      )
      .join("") || empty("Add a leader to get started.")
  );
}
function feed(items, limit = 0) {
  if (window.talk) return window.talk.feed(items, limit);
  if (limit) items = items.slice(-limit);
  return (
    items
      .slice()
      .reverse()
      .map(
        (e) =>
          `<div class="feed">${e.agent ? avatar(A[e.agent]) : square(e.kind === "message" ? "message-square" : "activity", 3)}<div class="grow"><div class="truncate">${e.agent ? "<b>" + esc(A[e.agent].name) + "</b> · " : ""}${esc(e.text)}</div><small>${e.project ? '<a href="#' + e.project + '">' + esc(P[e.project].name) + "</a> · " : ""}${elapsed(e.at)}</small>${e.text.length > 65 || e.text.includes("\n") ? btn("event", "Read more", "", "link", e.id) : ""}</div></div>`,
      )
      .join("") || empty("Activity will appear here.")
  );
}
function engineName(a) {
  return [a.runtime, window.workspaceUX?workspaceUX.model(a.model):a.model || "Worker default", a.level]
    .filter(Boolean)
    .join(" · ");
}
function sessions(a) {
  const current = J.filter((j) => j.agent === a.id && j.state === "running");
  const cap = a.role === "Leader" ? a.parallel || 3 : 1;
  const list = vals(state.sessions || {}).filter((x) => x.agent === a.id);
  return panel(
    "Project sessions",
    `<div class="pad"><b>${current.length} of ${cap} slots in use</b><small>One active assignment per project</small></div>` +
      list
        .map((x) => {
          const active = current.find((j) => j.project === x.project);
          return `<details id="session-${x.id}"><summary>${active ? pill("Running", "run") : pill("Saved", "good")} ${esc(P[x.project].name)} · ${x.turns} completed</summary><p>${esc(engineName(x.engine))}</p><small>Session ${x.id}</small>${active ? '<p class="text">' + esc(active.task) + "</p>" : ""}<div class="text">${esc(x.checkpoint || "Waiting for the first result.")}</div></details>`;
        })
        .join(""),
  );
}
function queueHint(j) {
  if (j.state !== "queued") return "";
  const a = A[j.agent];
  if (a.control?.mode === "stopped") return " · Agent stopped";
  const reason =
    P[j.project].status !== "active"
      ? "Project paused"
      : !a.enabled
        ? "Worker disabled"
        : !online(a)
          ? "Waiting for worker"
          : a.matched === false
            ? "Model unavailable"
            : !a.ready?.includes(j.project)
              ? "Workspace missing"
              : J.some(
                    (x) =>
                      x.agent === a.id &&
                      x.state === "running" &&
                      x.project === j.project,
                  ) ||
                  J.filter((x) => x.agent === a.id && x.state === "running")
                    .length >= (a.role === "Leader" ? a.parallel || 3 : 1)
                ? "Worker busy"
                : "Awaiting pickup";
  return " · " + reason;
}
function jobRows(jobs) {
  return (
    jobs
      .map(
        (j) =>
          `<details id="job-${j.id}"><summary>${badge(j)} ${window.workspaceUX?workspaceUX.jobHeading(j):esc(j.task)}<small>${esc(P[j.project].name)} · ${esc(A[j.agent].name)} · ${window.workspaceUX?workspaceUX.when(j.created):elapsed(j.created)}${queueHint(j)}</small></summary><p class="text">${esc(j.task)}</p>${j.result ? "<pre>" + esc(j.result) + "</pre>" : ""}<small>${j.attempt} attempts · ${j.id} ${j.engine ? " · " + esc(engineName(j.engine)) : ""}</small><div class="actions">${window.experience && j.result && ["done","attention","closed"].includes(j.state) ? window.experience.jobLink(j) : ""}${j.state === "queued" && j.agent !== P[j.project].lead ? btn("reassign", "Reassign", "users", "", j.id) : ""}${j.state === "attention" ? btn("retry", "Retry", "rotate-ccw", "", j.id) : ""}${["attention", "queued"].includes(j.state) ? btn("close", "Close assignment", "", "danger", j.id) : ""}</div></details>`,
      )
      .join("") || empty("No assignments in this view.")
  );
}
function tabs(list) {
  return (
    '<div class="filter">' +
    list
      .map((x) =>
        btn(
          "filter",
          x[0].toUpperCase() + x.slice(1),
          "",
          filter === x ? "selected" : "",
          x,
        ),
      )
      .join("") +
    "</div>"
  );
}
function home() {
  if (window.workspaceUX) return workspaceUX.home();
  const projects = vals(P).filter((p) => p.status !== "archived"),
    agents = vals(A);
  const data = [
    [
      "Active projects",
      projects.filter((p) => p.status === "active").length,
      "folder-kanban",
    ],
    ["Online agents", agents.filter(online).length, "users"],
    ["Running", J.filter((j) => j.state === "running").length, "play"],
    [
      "Needs review",
      J.filter((j) => j.state === "attention").length,
      "circle-alert",
    ],
  ];
  const metrics =
    '<div class="metrics">' +
    data
      .map(
        ([k, n, i], j) =>
          `<div class="metric">${square(i, [0, 1, 3, 2][j])}<div><small>${k}</small><b>${n}</b></div></div>`,
      )
      .join("") +
    "</div>";
  const hasLead = agents.some((a) => a.role === "Leader");
  const hero = `<div class="hero"><svg class="art" viewBox="0 0 400 220" preserveAspectRatio="none">${Array.from({ length: 28 }, (_, i) => `<path fill="none" stroke="${i % 4 === 0 ? "#704ac7" : "#9676de"}" stroke-width="1.2" d="M -10 ${165 - i * 1.7} C 130 ${240 - i * 6} 210 ${-128 + i * 13} 420 ${90 + i * 3}"/>`).join("")}</svg><h2>${hasLead ? "Give your team a project" : "Start with a leader"}</h2><p>${hasLead ? "Set a goal and choose who can work on it. Your leader can decide how to divide the work." : "Create a permanent identity for your lead agent. Pair it with a worker on Windows or Linux, then add your developers."}</p>${hasLead ? btn("project", "New project", "plus", "primary") : btn("leader", "Add leader", "user-plus", "primary")}</div>`;
  return (
    title(
      "Overview",
      state.demo
        ? "Sample workspace · Isolated from your live projects"
        : "Your projects, people and recent activity.",
      projects.length ? btn("project", "New project", "plus", "primary") : "",
    ) +
    (projects.length ? "" : hero) +
    (window.talk?.inbox() || "") +
    metrics +
    `<div class="grid"><div>${projects.length ? panel("Projects", projects.slice(0, 6).map(projectRow).join(""), more("projects")) : ""}${window.talk?"":panel("Recent activity", feed(state.events, 5), more("activity"))}</div><div>${panel("Workforce", roster(agents.slice(0, 7)), btn("agent", "Add agent", "plus", "link"))}${agents.length ? more("team") : ""}</div></div>`
  );
}
function project(p) {
  if (window.workspaceUX) return workspaceUX.overview(p);
  const jobs = J.filter((j) => j.project === p.id);
  const act = (id, t, icon) => btn(id, t, icon, "", p.id);
  return (
    title(
      p.name,
      p.status.toUpperCase() +
        " · " +
        (p.priority || "Normal") +
        " priority · Led by " +
        A[p.lead].name,
      (window.talk
        ? '<a href="#' +
          'messages/' + p.lead + '/' + p.id +
          '">Message ' +
          esc(A[p.lead].name) +
          "</a>"
        : "") +
        act("edit", "Edit", "pencil") +
        act(
          p.status === "active" ? "paused" : "active",
          p.status === "active" ? "Pause" : "Resume",
          p.status === "active" ? "pause" : "play",
        ) +
        (p.status !== "archived"
          ? btn("task", "Assign work", "plus", "primary", p.id)
          : ""),
    ) +
    `<div class="grid"><div>${panel("Project brief", `<div class="pad"><div class="text">${esc(p.goal)}</div><small>${esc(p.repo)} · Project ID ${p.id}</small>${p.rules ? '<h3>Team rules</h3><p class="text">' + esc(p.rules) + "</p>" : ""}${p.notes ? '<h3>Project memory</h3><p class="text">' + esc(p.notes) + "</p>" : ""}</div>`, act("message", "Leave note", "message-square"))}${window.talk?"":panel("Assignments", jobRows(jobs))}</div><div>${panel("Project team", roster(p.team.map((x) => A[x])))}${window.talk?"":panel(
      "Activity",
      feed(
        state.events.filter((e) => e.project === p.id),
        12,
      ),
    )}${p.status !== "archived" ? act("archived", "Archive project", "archive") : ""}</div></div>`
  );
}
function runtimeUpdates(a) {
  if (window.maestroNetwork) return "";
  if (a.local || (!a.installed && a.os !== "Windows")) return "";
  const current = a.installed,
    release = state.release,
    u = a.update || {};
  const version = release?.version;
  let body = "";
  if (!current) {
    body =
      "<p>One-time setup required. Pause this worker’s projects and wait for running assignments to finish. On the Windows machine, extract the upgrade and run <b>Upgrade.cmd</b> as administrator. It keeps the existing pairing and settings.</p>";
    if (release)
      body += btn(
        "bootstrap",
        "Download upgrade",
        "arrow-up-right",
        "primary",
        a.id,
      );
  } else {
    body = `<div class="row"><b>Installed · ${esc(current.version)}</b><small>Server · ${esc(version || "Unavailable")}</small></div>`;
    if (u.status === "waiting") {
      body +=
        "<p>Waiting for the worker to connect and finish active assignments. New assignments are held.</p>" +
        btn("cancelUpdate", "Cancel update", "", "", a.id);
    } else if (u.status === "applying") {
      body += "<p>Installing and checking the connection…</p>";
    } else {
      if (["failed", "rolled back"].includes(u.status))
        body +=
          "<p>Last update " +
          esc(u.status) +
          ". Check the service log before retrying.</p>";
      if (
        release &&
        current.digest === release.digest &&
        version === current.version
      )
        body += "<p>Up to date with this server.</p>";
      else if (
        release &&
        version.localeCompare(current.version, undefined, { numeric: true }) > 0
      )
        body += btn(
          "queueUpdate",
          "Update to " + esc(version),
          "refresh-cw",
          "primary",
          a.id,
        );
      else if (release)
        body += "<p>Check the server release. A newer version is required.</p>";
    }
  }
  if (!release)
    body += "<p>No verified worker package is available from this server.</p>";
  return panel(
    "Windows runtime",
    '<div class="pad release">' + body + "</div>",
  );
}

function workspaceLeaders() {
  const primary=state.leadership?.primary;
  return vals(A).filter(a=>a.enabled && a.role==="Leader")
    .sort((a,b)=>Number(b.id===primary)-Number(a.id===primary));
}
function person(a) {
  if(window.maestroNetwork)return window.maestroNetwork.profile(a);
  const projects = vals(P).filter((p) => p.team.includes(a.id));
  return (
    title(
      a.name,
      a.role + " · " + engineName(a) + (state.leadership?.primary===a.id?" · Primary Leader":""),
      (window.talk ? '<a href="#messages/' + a.id + '">Message</a>' : "") +
        (state.leadership && a.enabled && a.role==="Leader" && a.id!==state.leadership.primary
          ? '<button type="button" data-mc="primary" data-leader="'+esc(a.id)+'">Make primary</button>' : "") +
        btn("runtime", "Runtime settings", "plug", "primary", a.id) +
        (a.local || a.control?.route
          ? ""
          : btn("switch", "Switch model", "refresh-cw", "", a.id)) +
        btn("profile", "Edit profile", "pencil", "", a.id) +
        btn("connect", "Connect worker", "plug", "", a.id),
    ) +
    `<div class="grid"><div>${panel("Identity", `<div class="pad">${presence(a)}<p>${esc(a.skills || "No specialties recorded.")}</p><p>${esc([a.machine, a.os, a.seen ? elapsed(a.seen) : "No heartbeat yet"].filter(Boolean).join(" · "))}</p><small>Agent ID ${a.id} ${a.service ? " · " + esc(a.service) : ""}</small></div>`)}${window.agentSkills?.profile(a)||""}${runtimeUpdates(a)}${sessions(a)}${panel("Individual memory", `<div class="pad text">${esc(a.memory || "No saved lessons yet.")}${a.suggestion ? "<p>Suggested lesson</p>" + esc(a.suggestion) + btn("profile", "Review suggestion", "", "link", a.id) : ""}</div>`)}${panel("Work history", jobRows(J.filter((j) => j.agent === a.id)),window.experience?.link("library/experience/"+a.id,"Experience")||"")}</div><div>${panel("Projects", projects.map(projectRow).join("") || empty("No projects yet."))}${a.enabled ? btn("disable", "Revoke worker access", "", "danger", a.id) : ""}</div></div>`
  );
}
// Same-page updates keep the actual controls, including native picker and undo state.
let paintedHash;
const edited = new WeakSet();
for (const event of ["input","change"]) document.addEventListener(event,e=>{
  if (e.target.matches("input,textarea,select")) edited.add(e.target);
},true);

function liveKey(el) {
  if (el.nodeType!==1) return el.nodeName;
  const d=el.dataset;
  let key=d.stable||el.id||d.msg||el.getAttribute("href");
  if (!key && el.matches("input,select,textarea,option"))
    key=(el.name||"")+ (el.matches("option,[type=checkbox],[type=radio]")?":"+el.value:"");
  if (!key && el.matches("label") && el.querySelector("input,select,textarea"))
    key=liveKey(el.querySelector("input,select,textarea"));
  if (!key && el.matches("details"))
    key=el.querySelector("summary")?.textContent.split(" · ")[0].trim();
  if (!key && el.matches("button")) key=[d.action,d.talk,d.mc,d.id,d.op,d.gh,d.lib,d.item,d.desk,d.ref].join("/");
  return el.nodeName+":"+(key||el.classList[0]||"");
}

function livePatch(root,markup) {
  const template=document.createElement("template");
  template.innerHTML=markup;
  const active=document.activeElement;
  const anchor=window.scrollY && root.getBoundingClientRect().top<0 &&
    (root.contains(active)&&active.getBoundingClientRect().bottom>0 ? active :
      Array.from(root.querySelectorAll("summary,article,a[href],h2,h3,p,li,label,tr,pre"))
        .find(el=>el.getBoundingClientRect().bottom>64));
  const top=anchor && anchor.getBoundingClientRect().top;
  function sync(el,next) {
    if(el.isEqualNode(next))return;
    if(el.nodeType!==1){el.nodeValue=next.nodeValue;return;}
    // Independently rendered children are maintained by their owning views.
    if(el.matches("#tc-log,#tc-thread,#tc-reply,#tc-latest,#tc-form,#tc-branch,.v2-items[data-v2-key],#op-preview,#op-scope,#lib-page,#mcl-page,#exp-view"))return;
    const keep=el===active||edited.has(el);
    if(keep && el.matches("input,textarea"))return;
    if(keep && el.matches("select") && (el===active ||
        Array.from(next.options).some(o=>o.value===el.value)))return;
    const keepAttr=name=>name==="hidden"&&el.matches("#ds-info,#ds-find")||name==="open"&&el.matches("details")||
      name==="hidden"&&el.matches("[data-match],[data-search],#mcl-empty,#lib-empty");
    for(const attr of Array.from(el.attributes))
      if(!keepAttr(attr.name)&&!next.hasAttribute(attr.name))el.removeAttribute(attr.name);
    for(const attr of next.attributes)
      if(!keepAttr(attr.name)&&el.getAttribute(attr.name)!==attr.value)
        el.setAttributeNS(attr.namespaceURI,attr.name,attr.value);
    children(el,next);
  }
  function children(parent,next) {
    const groups=new Map();
    for(const node of parent.childNodes){
      const k=liveKey(node);
      if(!groups.has(k))groups.set(k,[]);
      groups.get(k).push(node);
    }
    let cursor=parent.firstChild;
    for(const wanted of Array.from(next.childNodes)){
      const node=groups.get(liveKey(wanted))?.shift();
      if(!node){parent.insertBefore(wanted,cursor);continue;}
      if(node!==cursor){
        if(parent.moveBefore && node.isConnected)parent.moveBefore(node,cursor);
        else if(node.contains(active)){
          while(cursor!==node){
            const other=cursor;
            cursor=cursor.nextSibling;
            parent.insertBefore(other,node.nextSibling);
          }
        }else parent.insertBefore(node,cursor);
      }
      sync(node,wanted);
      cursor=node.nextSibling;
    }
    for(const rest of groups.values())for(const node of rest)node.remove();
  }
  children(root,template.content);
  if(anchor?.isConnected){
    const delta=anchor.getBoundingClientRect().top-top;
    if(delta)window.scrollBy({top:delta,behavior:"instant"});
  }
}
window.livePatch=livePatch;


function paint() {
  window.talk?.boot();
  window.maestroSettings?.checkRoute();
  window.talk?.remember();
  window.maestroNetwork?.account();
  window.githubDesk?.redirect();
  const here =
    (window.talk
      ? location.hash.slice(1).split("/")[0]
      : location.hash.slice(1)) || "home";
  if (here !== route) filter = window.talk?.savedFilter()||"all";
  route = here;
  const current = Object.hasOwn(P, route)
    ? "projects"
    : Object.hasOwn(A, route)
      ? "team"
      : Object.hasOwn(pages, route)
        ? route
        : "home";
  const navLink=id=>{
    const [name,icon]=pages[id];
    return '<a href="#'+id+'" aria-label="'+esc(id==="messages"?"Chat":name)+'"'+(current===id?' class="active" aria-current="page"':'')+'>'+ico(icon)+(id==="messages"?"Chat":name)+(id==="home"?'<span class="ux-alert-count tc-count" hidden></span>':"")+'</a>';
  };
  if(window.maestroNetwork){
    const primary=["home","messages","projects","team","approvals",...(window.maestroSettings.desktop()?["settings"]:[])].filter(id=>pages[id]);
    const extra=["health","machines","library","activity"].filter(id=>pages[id]);
    const openMore=$("#wf-more")?.open;
    livePatch($("#nav"),primary.map(navLink).join("")+
      '<details id="wf-more"'+(openMore?' open':'')+'><summary'+(extra.includes(current)?' class="wf-active"':'')+'>'+ico("chevron-right")+
      'More</summary>'+extra.map(navLink).join("")+'</details>');
  }else $("#nav").innerHTML=Object.keys(pages).map(navLink).join("");
  window.leaderDesk?.nav();
  const projectNews=window.talk?vals(P).reduce((n,p)=>n+window.talk.updates(p.id),0):0;
  if(projectNews)$('#nav a[href="#projects"]')?.insertAdjacentHTML("beforeend",'<span class="tc-count">'+projectNews+'</span>');
  livePatch($("#rail"),
    '<div class="kicker">Shortcuts</div>' +
    vals(P)
      .filter((p) => p.status !== "archived")
      .map(
        (p, i) =>
          `<a href="#${p.id}/overview" class="${route === p.id ? "active" : ""}">${ico("folder")}<span class="truncate">${esc(p.name)}</span></a>`,
      )
      .join("") +
    (window.maestroNetwork?"":'<a href="#projects">'+ico("folder-plus")+"Manage projects</a>"));
  if (!window.workspaceUX) $("#crumb").innerHTML =
    "Workspace " + ico("chevron-right") + "<b>" + pages[current][0] + "</b>";

  const screens = {
    settings:()=>window.maestroSettings.workspace(),
    health:()=>window.maestroSettings.health(),
    machines: () => window.maestroNetwork.machines(),
    library: () => window.libraryDesk.screen(),
    github: () => window.githubDesk.screen(),
    issues: () => window.githubDesk.screen(),
    deferred: () => window.talk.deferredPage(),
    approvals: () => window.leaderDesk.screen(),
    home,
    messages: () => window.talk.messages(),
    projects: () =>
      title(
        "Projects",
        "Open a project to see its team, chats and work.",
        btn("project", "New project", "plus", "primary"),
      ) +
      tabs(window.workspaceUX?["all",...new Set([...vals(P).map(p=>workspaceUX.summary(p).status.toLowerCase()),"paused","archived"])]:["all","active","paused","archived"]) +
      (window.talk&&projectNews?'<div class="read-projects">'+window.talk.reading.cmd("read","Mark all projects as read","projects","link")+'</div>':"") +
      '<div class="panel">' +
      (vals(P)
        .filter((p) => filter === "all" || (window.workspaceUX?workspaceUX.summary(p).status.toLowerCase():p.status) === filter)
        .map(projectRow)
        .join("") || empty(filter==="all"?"Create your first project to give the team an objective.":"No "+filter+" projects. Choose All to see the rest.")) +
      "</div>",
    team: () => window.maestroNetwork ? window.maestroNetwork.workforce() :
      title(
        "Workforce",
        "Permanent identities across projects and machines.",
        btn("agent", "Add agent", "user-plus", "primary"),
      ) +
      '<div class="teamgrid">' +
      (vals(A)
        .map(
          (a) =>
            `<a class="panel pad" href="#${a.id}"><div class="row">${avatar(a)}${presence(a)}</div><h2>${esc(a.name)}</h2><p>${esc(a.role)}</p><small>${esc(a.runtime)} · ${esc(a.os || "Awaiting worker")}</small><small class="truncate">${esc(a.skills || "No specialties listed")}</small></a>`,
        )
        .join("") || empty("Add your first agent.")) +
      "</div>",
    work: () =>
      title("Assignments", "Expand any assignment to see its result.") +
      tabs(["all", "queued", "running", "attention", "done", "closed"]) +
      '<div class="panel">' +
      jobRows(J.filter((j) => filter === "all" || j.state === filter)) +
      "</div>",
    activity: () =>
      window.talk
        ? window.talk.activity()
        : title("Activity", "Latest 500 events across projects.") +
          '<div class="panel">' +
          feed(state.events) +
          "</div>",
    memory: () => window.maestroSettings?window.maestroSettings.handbook():
      title(
        "Handbook",
        "Shared with every agent at the start of each assignment.",
        btn("handbook", "Edit handbook", "pencil", "primary"),
      ) +
      '<div class="panel pad text">' +
      esc(
        state.handbook ||
          "Add working agreements, quality expectations and boundaries for the whole team.",
      ) +
      "</div>",
  };
  if(window.settingsDesk?.render(view)){
    paintedHash=location.hash;
    window.talk.after();
    window.talk.restore();
    window.workspaceUX?.sync(current);
    return;
  }
  const markup = Object.hasOwn(P, route)
    ? window.talk
      ? window.talk.projectPage(P[route], () => project(P[route]))
      : project(P[route])
    : Object.hasOwn(A, route)
      ? person(A[route])
      : screens[current]();
  if(paintedHash===location.hash)livePatch(view,markup);
  else if(window.talk)window.talk.mount(view,markup);
  else view.innerHTML=markup;
  paintedHash=location.hash;
  window.talk?.after();
  window.talk?.restore();
  window.workDesk?.restore();
  window.workspaceUX?.sync(current);
}

const field = (key, label, value = "", area = false, optional = false) =>
  `<label>${label}${area ? `<textarea name="${key}" rows="4" ${optional ? "" : "required"}>${esc(value)}</textarea>` : `<input name="${key}" value="${esc(value)}" ${optional ? "" : "required"}>`}</label>`;
const select = (key, label, items, value) =>
  `<label>${label}<select name="${key}" required>${items.map((x) => `<option value="${esc(x.id ?? x)}" ${value === (x.id || x) ? "selected" : ""}>${esc(x.name || x)}</option>`).join("")}</select></label>`;
const check = (key, label, v, yes) =>
  `<label class="check"><input type="checkbox" name="${key}" value="${v}" ${yes ? "checked" : ""}>${esc(label)}</label>`;
function createAssignment(project,objective="",choices=vals(P),review,origin={}){
  const projects=choices.filter(p=>p.status==="active");
  if(!projects.length)return toast("Open an active project first.");
  const current=projects.find(p=>p.id===project)||projects[0];
  const leads=new Map(projects.map(p=>[p.id,p.lead]));
  show("Create assignment",select("project","Project",projects,current.id)+
    field("task","Objective",objective,true)+'<small id="leader-note"></small>',
    review?"Review":"Create assignment",async d=>{
      const agent=leads.get(d.project);
      if(!agent||!A[agent]?.enabled||P[d.project]?.lead!==agent)throw Error("Check the project Leader and reopen this form.");
      if(review)return review({...d,agent});
      return save("task",{...d,agent,...(project===d.project?origin:{})});
    });
  const pick=modal.querySelector("[name=project]");
  const update=()=>{
    const a=A[leads.get(pick.value)];
    $("#leader-note").textContent=a?.enabled?a.name+" will coordinate this assignment. Only the objective is shared.":"Enable the project Leader first.";
    modal.querySelector("[type=submit]").disabled=!a?.enabled;
  };
  pick.onchange=update;update();
}
function show(name, body, submit, fn, writingScope = {}) {
  modal.innerHTML = `<div class="row"><h2>${name}</h2>${btn("dismiss", "", "x", "link").replace("<button", '<button aria-label="Close"')}</div><form>${body}<div id="err" role="alert"></div>${submit ? `<div class="actions">${btn("dismiss", "Cancel")}<button class="primary" type="submit">${submit}</button></div>` : ""}</form>`;
  window.workspaceUX?.dialog(name, submit);
  window.maestroSettings?.watchForm(modal.querySelector("form"));
  window.settingsDesk?.prepareDialog(modal,writingScope);
  if (submit) window.maestroWriting?.attach(modal, writingScope);
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  modal.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    const data = new FormData(e.target),
      d = Object.fromEntries(data);
    if (!fn || e.target.getAttribute("aria-busy")==="true") return;
    e.target.setAttribute("aria-busy","true");
    if (e.submitter) e.submitter.disabled = true;
    try {
      await fn(d, data);
    } catch (ex) {
      const err = e.target.querySelector("#err");
      if (modal.open && err?.isConnected) {
        err.textContent = ex.message;
        err.scrollIntoView({block:"nearest"});
      } else toast(ex.message);
    } finally {
      e.target.removeAttribute("aria-busy");
      if (e.submitter?.isConnected) e.submitter.disabled = false;
    }
  };
}
function runtimeSettings(a,compact=false) {
  const c = a.control || {},
    id = a.id;
  const verified=!!window.maestroNetwork;
  const tools = Object.keys(c.tools || {}).filter(k=>!verified||c.catalog?.[k]?.version);
  const recent = c.session_host || state.now - c.seen < 30;
  const local = a.local;
  const host = local ? "This server" : a.machine || "No worker connected";
  const move = !local ? btn("attach", "Use this server", "plug", "", id) : "";
  const picked = c.route || a;
  const available = tools.length && recent;
  let body = `<div class="runtime-host"><b>${esc(host)}</b> <small>${esc(a.machine)} ${esc(a.os)} ${esc(a.service)}</small><p>${esc(recent ? c.actual || "Connecting" : local ? "Waiting for worker heartbeat" : "To use the CLI installed on the Maestro server, attach this identity here.")}</p></div>`;
  if (!available) {
    show(
      "Runtime settings",
      body +
        `<p>${recent ? "No approved model available. Check Settings and this machine’s CLI sign-in." : local ? "Refresh in a moment." : "An existing remote worker needs the upgraded runtime to report its CLIs."}</p><div class="actions">${move}${btn("runtimeRefresh", "Refresh", "refresh-cw", "primary", id)}</div>` +
        (c.route ? btn("stopAgent", "Stop agent", "", "danger", id) : ""),
    );
    return;
  }
  const modelFields =
    select("runtime", "Provider CLI", tools, picked.runtime) +
    '<small id="toolPath"></small>' +
    (verified?'<label>Model version<select name="model"></select></label>':field(
      "model",
      "Model ID (blank uses the CLI default)",
      picked.model,
      false,
      true,
    )) +
    '<label>Reasoning effort<select name="level"></select></label><small id="policy"></small>';
  body += modelFields +
    ' <div class="actions">' +
    btn("verifyAuth", "Check login") +
    btn("verifyLive", "Test connection") +
    '</div><small>Test connection sends a short prompt and may use your model allowance.</small><div id="rtResult" role="status"></div>' +
    '<div class="actions">' +
    btn("saveRoute", "Apply settings", "", "", id) +
    btn("runRoute", "Apply & start", "play", "primary", id) +
    "</div>" +
    "<small>Changing providers shares future assignment context with the selected provider. Active assignments finish first.</small>" +
    '<div class="actions">' +
    (c.route
      ? btn("startAgent", "Start") +
        btn("restartAgent", "Restart", "refresh-cw")
      : "") +
    btn("stopAgent", "Stop agent", "", "danger", id) +
    "</div>";
  if (!local)
    body +=
      "<details><summary>Worker options</summary>" +
      move +
      btn("restoreAgent", "Restore local configuration") +
      "</details>";
  if(c.session_host){
    body=modelFields+'<small>New work uses these settings on the AI Box. The provider receives the assignment context.</small><div class="actions">'+
      btn("saveRoute","Apply settings","","primary",id)+(c.mode==="running"?btn("stopAgent","Stop agent","","danger",id):btn("runRoute","Apply & start","play","",id))+'</div><div id="rtResult" role="status"></div>';
  }
  if(compact){
    body=modelFields+"<small>Changes apply to future work. The provider receives the assignment context.</small>"+'<div class="actions">'+btn("saveRoute","Apply settings","","primary",id)+'</div><div id="rtResult" role="status"></div>';
  }
  show(compact||c.session_host?"Model settings":"Runtime settings", body);
  const form = modal.querySelector("form");
  const provider = form.elements.runtime;
  function update(first) {
    const name = provider.value;
    if(verified){
      const item=c.catalog[name],model=form.elements.model,level=form.elements.level;
      const selected=first&&name===picked.runtime;
      const options=Object.keys(item.models);
      model.innerHTML='<option value="" disabled selected>Choose a model</option>'+options.map(v=>'<option value="'+esc(v)+'">'+esc(v)+'</option>').join("");
      function updateLevel(initial){
        const values=item.models[model.value]||[];
        level.innerHTML='<option value="">CLI default</option>'+values.map(v=>'<option>'+esc(v)+'</option>').join("");
        if(initial&&picked.level)level.value=picked.level;
        level.disabled=!model.value||!values.length;
        $("#policy").textContent=initial&&((picked.model&&!model.value)||(picked.level&&level.selectedIndex<0))?"Saved selection unavailable. Choose a replacement.":model.value?(values.length?"":"This version has no adjustable effort."):"Choose a version to set effort.";
      }
      if(selected&&options.includes(picked.model))model.value=picked.model;
      model.onchange=()=>updateLevel(false);
      updateLevel(selected);
      $("#toolPath").textContent=host+" · "+name+" "+item.version;
      return;
    }
    const levels =
      name === "Qwen CLI"
        ? []
        : [
            "low",
            "medium",
            "high",
            "xhigh",
            ...(name === "Claude Code CLI" ? ["max"] : []),
          ];
    form.elements.level.innerHTML =
      '<option value="">CLI default</option>' +
      levels.map((v) => `<option>${v}</option>`).join("");
    if (first && name === picked.runtime)
      form.elements.level.value = picked.level || "";
    else form.elements.model.value = "";
    form.elements.level.disabled = !levels.length;
    $("#toolPath").textContent = compact?"":c.tools[name];
    $("#policy").textContent =
      {
        "Codex CLI": "Read-only sandbox",
        "Claude Code CLI": "Built-in tools disabled",
        "Qwen CLI": "Plan mode",
      }[name] || "";
  }
  update(true);
  if(verified&&picked.runtime&&!tools.includes(picked.runtime)){
    provider.selectedIndex=-1;
    form.elements.model.innerHTML="";
    $("#policy").textContent="Previous provider unavailable. Choose a replacement.";
  }
  provider.onchange = () => update(false);
  const submit = async (action) => {
    const output = $("#rtResult");
    const buttons = [...form.querySelectorAll("button")];
    buttons.forEach((b) => (b.disabled = true));
    try {
      if(verified&&["apply","applyStart","test"].includes(action)&&(!form.elements.model.value||form.elements.level.selectedIndex<0))throw Error("Choose an available model and effort.");
      const payload = {
        id,
        action,
        runtime: provider.value,
        model: form.elements.model.value.trim(),
        level: form.elements.level.value,
      };
      output.textContent = "Waiting for the runtime…";
      const response = await api("control", payload);
      if (response.request) {
        for (let i = 0; i < 100 && output.isConnected; i++) {
          await new Promise((r) => setTimeout(r, 1000));
          const t = (await api("state")).agents[id]?.control?.check;
          if (t?.id !== response.request) throw Error("Request superseded");
          if (t.state === "complete") {
            output.textContent = t.result;
            return;
          }
          if (t.state === "expired") break;
        }
        throw Error("No test result yet. Check worker availability.");
      }
      if (action === "applyStart") output.textContent = "Start requested.";
      modal.close();
      await refresh(true);
      toast(
        action === "stop"
          ? "Agent will stop after active work finishes."
          : "Runtime settings updated",
      );
    } catch (e) {
      output.textContent = e.message;
    } finally {
      buttons.forEach((b) => (b.disabled = false));
    }
  };
  for (const [key, op] of Object.entries({
    verifyAuth: "auth",
    verifyLive: "test",
    saveRoute: "apply",
    runRoute: "applyStart",
    startAgent: "start",
    restartAgent: "restart",
    stopAgent: "stop",
    restoreAgent: "original",
  })) {
    const button = form.querySelector('[data-action="' + key + '"]');
    if (button)
      button.onclick = (e) => {
        e.stopPropagation();
        submit(op);
      };
  }
}

function connect(a, key) {
  if (window.maestroNetwork) return window.maestroNetwork.assign(a);
  const projects = Object.fromEntries(
    vals(P)
      .filter((p) => p.team.includes(a.id))
      .map((p) => [p.id, { workspace: "/path/to/" + p.id }]),
  );
  const config = { server: location.origin, runtime: a.runtime, projects };
  if (a.runtime !== "Host inventory")
    config.command = ["/absolute/path/to/your-cli-adapter"];
  show(
    "Connect " + esc(a.name),
    `<h3>Windows service</h3>${state.endpoint ? "<p>" + esc(state.endpoint) + "</p><p>Copy a one-time code, then run Setup.cmd on the Windows PC. Pairing replaces the existing worker key. Stop the previous worker first.</p>" + btn("ticket", "Create pairing code", "plug", "primary", a.id) : "<p>Start the server with its LAN address to enable remote workers.</p><pre>python maestro.py --runtime-host YOUR_LAN_IP</pre>"}<details><summary>Manual worker setup</summary>${key ? "<p>Save this pairing key now. It is shown once. Enter it when the worker prompts you.</p><pre>" + esc(key) + "</pre>" + btn("copy", "Copy pairing key", "copy") : "<p>Use your existing pairing key or rotate it to replace this worker.</p>" + btn("key", "Rotate key", "refresh-cw", "", a.id)}<p>On the worker machine, open the workforce folder and run these commands. For local workers only.</p><pre>python worker.py ${a.id}.json --setup
python worker.py ${a.id}.json --check
python worker.py ${a.id}.json</pre><p>The setup wizard asks for this key. Keep it available for future starts. Add a directory named with the project ID under the workspace root to enable new work.</p><details><summary>Manual configuration</summary><pre>${esc(JSON.stringify(config, null, 2))}</pre></details><small>${Object.keys(projects).length ? "Use a separate checkout per developer." : "Add this agent to a project, then reopen Connect worker for its workspace mapping."}</small></details>${btn("runtime", "Runtime settings", "plug", "", a.id)}${btn("dismiss", "Done", "", "primary")}`,
  );
  if (key)
    modal.querySelector("[data-action=copy]").onclick = async (e) => {
      e.stopPropagation();
      const control = e.currentTarget;
      try {
        await navigator.clipboard.writeText(key);
        control.textContent = "Copied";
      } catch {
        e.target.textContent = "Select the key above to copy";
      }
    };
}
async function save(op, d) {
  const res = await api(op, d);
  modal.close();
  await refresh(true);
  return res;
}
function action(op, id) {
  if (window.maestroNetwork?.action(op, id)) return;
  if (op === "dismiss") return modal.close();
  if(op==="mobileModel")return runtimeSettings(A[id],true);
  if (op === "filter") {
    filter = id;
    return paint();
  }
  const a = A[id],
    p = P[id];
  if(window.settingsDesk?.redirectEdit(op,a,p))return;
  if (op === "bootstrap") {
    return api("bootstrap")
      .then((blob) => {
        const el = document.createElement("a");
        el.href = URL.createObjectURL(blob);
        el.download = "Maestro-Upgrade.zip";
        el.click();
        setTimeout(() => URL.revokeObjectURL(el.href), 30000);
      })
      .catch((err) => toast(err.message));
  }
  if (op === "queueUpdate") {
    const release = state.release;
    return show(
      "Update Windows runtime",
      "<p>Install " +
        esc(release.version) +
        " on " +
        esc(a.machine) +
        " for " +
        esc(a.name) +
        "? Maestro will stop new starts, finish active work and verify the new worker before switching.</p><small>SHA-256 · " +
        esc(release.digest) +
        "</small>",
      "Update when idle",
      () => save("queue_update", { id, digest: release.digest }),
    );
  }
  if (op === "cancelUpdate")
    return save("cancel_update", { id }).catch((e) => toast(e.message));
  if (op === "event") {
    const e = state.events.find((x) => x.id === id);
    return show("Activity", `<div class="text">${esc(e.text)}</div>`);
  }
  if (op === "ticket") {
    return show(
      "Runtime pairing",
      "<p>Use this only on a trusted machine. The new registration will replace this agent’s previous key.</p>",
      "Generate code",
      async () => {
        const { code } = await api("ticket", { id });
        show(
          "Pair " + esc(a.name),
          '<p>Expires in ten minutes and works once. Copy on the Windows PC or transfer securely. Run Setup.cmd and approve installation. Clear clipboard history afterward.</p><textarea id="code" readonly aria-label="Pairing code">' +
            esc(code) +
            "</textarea>" +
            btn("copyPair", "Copy code", "copy", "primary") +
            "<small>Linux · python worker.py agent.json --pair</small>" +
            btn("dismiss", "Done"),
        );
      },
    );
  }
  if (op === "copyPair") {
    const el = $("#code");
    el.select();
    navigator.clipboard
      .writeText(el.value)
      .then(
        () =>
          (modal.querySelector("[data-action=copyPair]").textContent =
            "Copied"),
      )
      .catch(() => el.select());
    return;
  }
  if (op === "runtime") return runtimeSettings(a);
  if (op === "runtimeRefresh")
    return refresh(true).then(() => runtimeSettings(A[id]));
  if (op === "stopAgent") return save("control", { id, action: "stop" });
  if (op === "attach") {
    return show(
      "Use this server",
      "<p>Run " +
        esc(a.name) +
        " under the account that started Maestro. This replaces any earlier pairing for this agent and keeps its existing history. The agent starts stopped.</p>",
      "Attach agent",
      async () => {
        await api("attach", { id });
        for (let i = 0; i < 10; i++) {
          await refresh(true);
          if (A[id].control?.tools) break;
          await new Promise((r) => setTimeout(r, 250));
        }
        runtimeSettings(A[id]);
      },
    );
  }
  if (op === "connect") return connect(a);
  if (op === "switch") {
    const options = (a.engines || []).filter(
      (r) =>
        a.role === "System administrator" || r.runtime !== "Host inventory",
    );
    const cmd = `<p>To add another runtime, model or effort level, run this on the worker and restart it. Use your own configuration filename.</p><pre>python worker.py ${id}.json --add-profile</pre>`;
    if (!options.length)
      return show(
        "Switch model",
        "<p>Connect the worker first to see its approved profiles.</p>" +
          cmd +
          btn("connect", "Connect worker", "plug", "primary", id),
      );
    return show(
      "Switch model",
      select(
        "choice",
        "Worker profiles",
        options.map((r, i) => ({ id: String(i), name: engineName(r) })),
        String(options.findIndex((r) => engineName(r) === engineName(a))),
      ) +
        "<p>Applies to the next assignment across all projects. Running jobs finish on their current model. The new provider receives your shared instructions, agent memory and project context.</p>" +
        cmd,
      "Apply profile",
      (d) => save("switch", { id, ...options[Number(d.choice)] }),
    );
  }
  if (op === "reassign") {
    const j = state.jobs[id];
    return show(
      "Reassign queued work",
      select(
        "agent",
        "Team member",
        P[j.project].team
          .map((x) => A[x])
          .filter((x) => x.enabled && x.id !== j.agent && !state.operations?.advisory_roles?.includes(x.role)),
      ),
      "Reassign",
      (d) => save(op, { ...d, id }),
    );
  }
  if (["agent", "profile", "leader"].includes(op)) {
    const admin = "System administrator";
    show(
      a ? "Edit agent" : "Add agent",
      (a
        ? select("role", "Role", ["Developer", "Leader", admin, "Librarian", "Director of Engineering Excellence", "Code & Fidelity Reviewer","MCL Engineer"], a.role)
        : field("name", "Agent name") +
          select(
            "role",
            "Role",
            ["Developer", "Leader", admin, "Librarian", "Director of Engineering Excellence", "Code & Fidelity Reviewer"],
            op === "leader" ? "Leader" : "Developer",
          )) +
        select(
          "parallel",
          "Concurrent projects",
          ["1", "2", "3", "4", "5", "6", "7", "8"],
          String(a?.parallel || 3),
        ) +
        (a?.engines?.length || a?.local || a?.control?.route
          ? `<input type="hidden" name="runtime" value="${esc(a.runtime)}"><small>${esc(engineName(a))} · Change the provider from the agent page.</small>`
          : select(
              "runtime",
              "Runtime",
              [
                "Codex CLI",
                "Claude Code CLI",
                "Qwen CLI",
                "Custom CLI",
                "Host inventory",
              ],
              a?.runtime,
            )) +
        field("skills", "Skills and experience", a?.skills, false, true) +
        field("memory", "Individual memory", a?.memory, true, true) +
        (a?.suggestion
          ? "<p>" +
            esc(a.suggestion) +
            "</p>" +
            check("clear", "Dismiss suggestion after saving", "yes", false)
          : ""),
      a ? "Save changes" : "Create agent",
      async (d) => {
        const res = await save(a ? "profile" : "agent", { ...d, id });
        if (!a) {
          location.hash = res.id;
          connect(A[res.id], res.key);
        }
      },
      {agent:a?.id, profile:true},
    );
    const parallel = modal.querySelector("[name=parallel]").parentElement;
    const role = modal.querySelector("[name=role]");
    const display = () => (parallel.hidden = role.value !== "Leader");
    display();
    role.addEventListener("change", display);
    if (!a)
      modal.querySelector("[name=role]").onchange = (e) => {
        const s = modal.querySelector("[name=runtime]");
        if (e.target.value === admin) s.value = "Host inventory";
        else if (s.value === "Host inventory") s.value = "Codex CLI";
      };
    return;
  }
  if (op === "project" || op === "edit") {
    const leaders = state.leadership ? workspaceLeaders() : vals(A).filter(x=>x.role==="Leader");
    if (p && A[p.lead] && !leaders.some(a=>a.id===p.lead)) leaders.push(A[p.lead]);
    if (!leaders.length)
      return show(
        "Add a leader first",
        "<p>Every project needs a leader. You can use the same leader across multiple projects.</p>" +
          btn("leader", "Add leader", "user-plus", "primary"),
      );
    return show(
      p ? "Edit project" : "New project",
      field("name", "Project name", p?.name) +
        field("goal", "Objective", p?.goal, true) +
        field("repo", "Repository reference (optional)", p?.repo, false, true) +
        select("lead", "Project leader", leaders, p?.lead || state.leadership?.primary) +
        select(
          "priority",
          "Queue priority",
          ["High", "Normal", "Low"],
          p?.priority || "Normal",
        ) +
        "<div><b>Available team</b><small>The leader is automatically included.</small>" +
        vals(A)
          .map((x) =>
            check(
              "team",
              x.name + " · " + x.role,
              x.id,
              p?.team.includes(x.id),
            ),
          )
          .join("") +
        "</div>" +
        field("rules", "Team instructions (optional)", p?.rules, true, true) +
        field("notes", "Project notes (optional)", p?.notes, true, true) +
        (p
          ? ""
          : check("start", "Queue the objective for the leader", "yes", true)),
      p ? "Save changes" : "Create project",
      async (d, data) => {
        let r = await save(op, { ...d, id, team: data.getAll("team") });
        if(!location.hash.startsWith("#"+r.id+"/settings"))location.hash = r.id;
      },
      {project:p?.id, editingProject:true},
    );
  }
  if(op==="handbook"&&window.maestroSettings)return window.maestroSettings.editHandbook();
  if (op === "handbook")
    return show(
      "Edit handbook",
      field(
        "text",
        "Organization-wide instructions",
        state.handbook,
        true,
        true,
      ),
      "Save",
      (d) => save(op, d),
    );
  if (op === "task")return createAssignment(id);
  if (op === "message")
    return show(
      "Leave a note",
      field("text", "Shared with the team on their next assignment", "", true),
      "Post note",
      (d) => save(op, { ...d, project: id }),
    );
  const messages = {
    paused: "Pause new starts? Running assignments will finish.",
    active: "Resume work on this project?",
    archived: "Move this project to the archive?",
    key: "Replace the pairing key? The old worker will lose access.",
    disable:
      "Revoke access? Stop the local worker first. This does not terminate running processes.",
    retry:
      "Confirm the previous process ended and inspect any changes before retrying.",
    close:
      "Close without retrying? A closed delegation will need manual follow-up.",
  };
  if (messages[op])
    show(
      "Confirm action",
      "<p>" + messages[op] + "</p>",
      "Confirm",
      async () => {
        const r = await save(
          ["paused", "active", "archived"].includes(op) ? "status" : op,
          { id, project: id, status: op },
        );
        if (r.key) connect(A[id], r.key);
      },
    );
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-action]");
  if (b) action(b.dataset.action, b.dataset.id);
});
async function refresh(force = false) {
  const current = ++epoch;
  try {
    const next = await api("state");
    if (current !== epoch || (!force && $("#mc-panel.quick-menu[open]"))) return;

    const changed =
      !state ||
      JSON.stringify({ ...state, now: 0 }) !==
        JSON.stringify({ ...next, now: 0 }) ||
      next.now - state.now > 30;
    document.documentElement.classList.remove("mc-lost");
    $("#connection").innerHTML =
      '<span class="dot live"></span>' +
      (next.demo ? "Sample data" : "Connected");
    if (force || changed) {
      state = next;
      A = state.agents;
      P = state.projects;
      J = vals(state.jobs).reverse();
      if (force || !window.talk?.refreshFocused()) paint();
    }
  } catch (e) {
    document.documentElement.classList.add("mc-lost");
    $("#connection").textContent = "Disconnected";
    if (!state) view.textContent = e.message;
    else if (force) toast(e.message);
  }
}
window.onhashchange = () => {
  if (state) paint();
  if(!window.talk) window.scrollTo(0, 0);
};
refresh();
setInterval(() => {
  if (!modal.open && !document.hidden) refresh();
}, 5000);
