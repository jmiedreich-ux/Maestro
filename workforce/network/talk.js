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
    scroll,
    loaded = false;
  const drafts = new Map(),
    busy = new Set();
  const data = () => state.talk;
  const info = (r) => data().rooms[r] || {};
  const parts = () => location.hash.slice(1).split("/");
  const dm = (a, p = "all") => "dm." + p + "." + a;
  const channel = (p, c) => "channel." + p.id + "." + c;
  const planning = (p) => "plan." + p.id + "." + p.lead;
  const agentName = (id) =>
    id === "captain" ? state.owner : A[id]?.name || "Former member";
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
            name =
              kind === "channel"
                ? "#" + k
                : kind === "plan"
                  ? "Planning with " + agentName(k)
                  : agentName(k);
          const dest =
            kind === "channel"
              ? pid + "/channels/" + k
              : kind === "plan"
                ? pid + "/planning/" + k
                : "messages/" + k + "/" + pid;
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
        ? e.kind === "alert" &&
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
  function projectPage(p, overview) {
    const [, tab = "overview", topic] = parts();
    const jobs = J.filter((j) => j.project === p.id);
    const tabs = [
      ["overview", "Overview"],
      ["channels", "Channels" + count(total("channel." + p.id + "."))],
      ["planning", "Planning room" + badge(planning(p))],
      ["roadmap", "Roadmap" + count(plansPending(p).length)],
      ["assignments", "Assignments"],
      ["decisions", "Decisions"],
      ["team", "Team"],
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
          link(p.id + (id === "overview" ? "" : "/" + id), name, tab === id),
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
      case "channels": {
        const c = data().channels.includes(topic) ? topic : "general";
        const sidebar =
          '<div class="tc-side"><h3>Channels</h3>' +
          data()
            .channels.map((k) =>
              link(
                p.id + "/channels/" + k,
                "<span>#</span>" + k + badge(channel(p, k)),
                k === c,
              ),
            )
            .join("") +
          "<h3>Team</h3>" +
          p.team.map((a) => personLink(a, p.id)).join("") +
          "</div>";
        body = chat(
          channel(p, c),
          p,
          sidebar,
          "# " + c,
          "Visible to the project team",
        );
        break;
      }
      case "planning": {
        const rooms = Object.keys(data().rooms).filter(
          (k) => k.startsWith("plan." + p.id + ".") && k !== planning(p),
        );
        const previous = rooms.find((k) => k.split(".")[2] === topic);
        const links = rooms
          .map((k) =>
            link(
              p.id + "/planning/" + k.split(".")[2],
              "History with " + esc(agentName(k.split(".")[2])),
            ),
          )
          .join("");
        body = chat(
          previous || planning(p),
          p,
          "",
          "Planning room",
          previous
            ? "History with " + agentName(topic)
            : "Private with " +
                A[p.lead].name +
                " · Only approved milestones go to the team",
          '<div class="tc-side tc-plan"><h3>Awaiting review</h3>' +
            plansPending(p)
              .map((x) => "<p>" + esc(x.text) + "</p>")
              .join("") +
            action("propose", "Propose milestone") +
            link(p.id + "/roadmap", "Open roadmap " + ico("chevron-right")) +
            (previous
              ? link(p.id + "/planning", "Current planning room")
              : "") +
            links +
            "</div>",
        );
        break;
      }
      case "roadmap":
        body = roadmap(p);
        break;
      case "assignments":
        body = panel(
          "Assignments",
          jobRows(jobs),
          btn("task", "Assign work", "plus", "primary", p.id),
        );
        break;
      case "team":
        body = panel(
          "Project team",
          p.team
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
      '<div class="tc-side"><h3>Direct messages</h3>' +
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
    const scopes =
      '<select id="tc-scope" aria-label="Conversation context"><option value="all">No project</option>' +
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
          "Discuss the next milestone in the planning room or propose one here.",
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
  function chat(r, p, left, name, sub, right = "", extra = "") {
    if (room !== r) {
      room = r;
      thread = "";
      history = [];
      revision = "";
      loaded = false;
      more = false;
      scroll = null;
    }
    const [kind, , key] = r.split("."),
      publicRoom = kind === "channel",
      agent = A[key];
    const blocked =
      p?.status === "archived" ||
      (kind === "plan" && key !== p.lead) ||
      (!publicRoom && (!canChat(agent) || (p && !p.team.includes(key))));
    const targets = publicRoom
      ? '<select aria-label="Request a reply" name="target"><option value="">Post to channel</option>' +
        p.team
          .map((id) => A[id])
          .filter(canChat)
          .map(
            (a) =>
              '<option value="' + a.id + '">Ask ' + esc(a.name) + "</option>",
          )
          .join("") +
        "</select>"
      : "";
    const hint = publicRoom
      ? "Keep it short and plain. Use @name to request a reply."
      : !ready(agent)
        ? "The agent is unavailable. Your message will wait up to an hour for a reply."
        : "Replies use your model account. Your assignment allowance stays the same.";
    const form = blocked
      ? '<div class="tc-block">Read only · ' +
        (p?.status === "archived"
          ? "Archived project"
          : kind === "plan" && key !== p.lead
            ? "Previous planning room"
            : "A current member with an enabled CLI is required.") +
        "</div>"
      : `<form id="tc-form"><textarea aria-label="Message" rows="2" maxlength="${publicRoom ? 420 : 3000}" required placeholder="${thread ? "Reply in thread" : publicRoom ? "Message #" + esc(key) : "Write to " + esc(agent.name)}"></textarea><div class="row"><div class="actions"><select name="intent" aria-label="Intent"><option>Discuss</option><option>Suggest</option></select>${targets}</div><button class="primary" type="submit">Send</button></div><small>${hint}</small></form>`;
    return `<div class="tc-shell">${left}<div class="tc-chat"><div class="tc-head"><div class="grow"><h2>${esc(name)}</h2><small>${esc(sub)}</small></div>${extra}${p && p.status === "active" ? action("direct", "Direct work") : ""}</div><div id="tc-thread"></div><div id="tc-log" aria-label="Messages" role="log"></div>${form}</div>${right}</div>`;
  }
  function drawLog() {
    const log = $("#tc-log");
    if (!log) return;
    const root = history.find((x) => x.id === thread);
    $("#tc-thread").innerHTML = thread ? action("back", "← All messages") : "";
    const inside = history.filter((x) =>
      thread
        ? x.id === thread || x.parent === thread
        : !x.parent || !history.some((y) => y.id === x.parent),
    );
    let prev;
    log.innerHTML =
      (more ? action("older", "Load earlier messages") : "") +
      (inside
        .map((m) => {
          const date = day(m.at);
          const grouped =
            prev &&
            prev.author === m.author &&
            m.at - prev.at < 240 &&
            date === day(prev.at) &&
            prev.intent === m.intent;
          const head =
            !prev || date !== day(prev.at)
              ? '<div class="tc-day">' + date + "</div>"
              : "";
          prev = m;
          const captain = m.author === "captain";
          const replies = history.filter((x) => x.parent === m.id);
          const status = {
            waiting: "Waiting for " + agentName(m.target),
            answering: agentName(m.target) + " is responding",
            failed: "No reply received",
            cancelled: "Reply cancelled",
          }[m.status];
          const who = captain
            ? '<span class="avatar tc-cap">' +
              esc(state.owner.slice(0, 1).toUpperCase()) +
              "</span>"
            : avatar(A[m.author]);
          const controls =
            (thread
              ? ""
              : action(
                  "thread",
                  replies.length
                    ? replies.length +
                        " " +
                        (replies.length === 1 ? "reply" : "replies") +
                        count(replies.filter((x) => !x.seen).length)
                    : "Reply",
                  m.parent || m.id,
                )) +
            ((
              projectId
                ? P[projectId]?.status === "active"
                : room.startsWith("dm.") &&
                  vals(P).some(
                    (p) =>
                      p.status === "active" &&
                      p.team.includes(room.split(".")[2]),
                  )
            )
              ? action("convert", "Assign", m.id)
              : "") +
            (room.startsWith("plan.") ? action("draft", "Propose", m.id) : "");
          return (
            head +
            `<article class="tc-msg ${captain ? "from-owner" : "from-agent"} ${grouped ? "grouped" : ""}" data-msg="${m.id}">${grouped ? "<time>" + stamp(m.at) + "</time>" : who}<div class="grow">${grouped ? "" : '<div class="tc-author"><b>' + esc(agentName(m.author)) + "</b><small>" + esc(captain ? "Captain" : A[m.author].role) + "</small><time>" + stamp(m.at) + "</time>" + (m.intent === "Suggest" ? pill("Suggestion") : "") + "</div>"}<p>${mark(m.text)}</p>${window.leaderDesk?.inline(m.review) || ""}${status ? '<div class="tc-status">' + esc(status) + (m.status === "failed" ? action("retry", "Retry", m.id) + action("cancel", "Dismiss", m.id) : m.status === "cancelled" ? "" : action("cancel", "Cancel reply", m.id)) + "</div>" : ""}<div class="tc-tools ${replies.length ? "shown" : ""}">${controls}</div></div></article>`
          );
        })
        .join("") || empty(loaded ? "No messages yet." : "Loading messages…"));
    if (thread && !root && more)
      $("#tc-thread").insertAdjacentHTML(
        "beforeend",
        "<small>Load earlier messages to see the original post.</small>",
      );
    window.chatView.decorate(loaded);
    if (scroll === null || scroll === undefined)
      log.scrollTop = log.scrollHeight;
    else log.scrollTop = scroll;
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
    const form = $("#tc-form");
    focus = null;
    if (form) {
      const area = form.querySelector("textarea");
      drafts.set(key(), {
        text: area.value,
        intent: form.elements.intent.value,
        target: form.elements.target?.value,
      });
      if (area === document.activeElement)
        focus = [area.selectionStart, area.selectionEnd];
    }
    const log = $("#tc-log");
    scroll =
      log && log.scrollHeight - log.clientHeight - log.scrollTop > 38
        ? log.scrollTop
        : null;
    watch?.disconnect();
    generation++;
  }
  async function update() {
    const token = ++generation;
    if (!$("#tc-log")) {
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
        if (draft.target && form.elements.target)
          form.elements.target.value = draft.target;
      }
      if (focus) {
        area.focus({ preventScroll: true });
        area.setSelectionRange(...focus);
      }
      form.onsubmit = send;
      form.querySelector("button").disabled = busy.has(key());
      area.onkeydown = (e) => {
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
    window.chatView.setup(thread);
    drawLog();
    return syncLog(token);
  }
  async function syncLog(token) {
    const signature = JSON.stringify(info(room));
    if (loaded && revision === signature) return;
    const page = await request("GET", apiPath(room, "messages"));
    if (token !== generation) return;
    const cut = history.findIndex((m) => m.id === page.messages[0]?.id);
    if (cut > 0) history = history.slice(0, cut).concat(page.messages);
    else {
      history = page.messages;
      more = page.more;
    }
    loaded = true;
    revision = signature;
    drawLog();
  }
  // A heartbeat must not replace the textarea while the phone keyboard is open.
  function refreshFocused() {
    const log = $("#tc-log");
    if (!log || !room || !loaded || !window.chatView.isChat() ||
        document.activeElement !== $("#tc-form textarea")) return false;
    scroll = log.scrollHeight - log.clientHeight - log.scrollTop > 38 ? log.scrollTop : null;
    window.chatView.dock();
    syncLog(++generation).catch((e) => toast(e.message));
    return true;
  }
  function after() {
    projectId = Object.hasOwn(P, route) ? route : "";
    if (route === "messages" && room && P[room.split(".")[1]])
      projectId = room.split(".")[1];
    const nav = $('nav a[href="#messages"]');
    if (nav) nav.insertAdjacentHTML("beforeend", count(total("dm.")));
    for (const p of vals(P))
      document
        .querySelector('.rail a[href="#' + p.id + '"]')
        ?.insertAdjacentHTML(
          "beforeend",
          count(total("channel." + p.id + ".") + total("plan." + p.id + ".")),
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
      parent: thread,
    };
    busy.add(draftKey);
    form.querySelector("button").disabled = true;
    try {
      await request("POST", apiPath(r, "messages"), data);
      if (key() === draftKey) {
        const current = $("#tc-form textarea");
        if (current?.value.trim() === text) {
          current.value = "";
          current.focus();
          $("#tc-log").scrollTop = $("#tc-log").scrollHeight;
        }
      }
      if (drafts.get(draftKey)?.text.trim() === text) drafts.delete(draftKey);
      revision = "";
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
  async function click(op, id) {
    const p = P[projectId],
      m = history.find((x) => x.id === id),
      item = p && currentPlan(p).find((x) => x.id === id);
    const path = (s) => docPath(projectId, s);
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
      thread = op === "thread" ? id : "";
      $("#tc-log").scrollTop = $("#tc-log").scrollHeight;
      view.innerHTML = "";
      paint();
      $("#tc-form textarea")?.focus();
      return;
    }
    if (op === "older") {
      const r = room,
        head = history[0]?.id;
      const page = await request("GET", apiPath(r, "before/" + head));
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
    if (op === "propose" || op === "draft")
      return show(
        "Propose milestone",
        field(
          "text",
          "What should be true when this is complete?",
          m?.text,
          true,
        ) +
          "<small>The proposal stays in planning until you approve it.</small>",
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
      const target = room.split(".")[2];
      const destinations = vals(P).filter(
        (x) => x.status === "active" && x.team.includes(target),
      );
      const options = (p ? p.team : [target])
        .map((a) => A[a])
        .filter((a) => a.enabled);
      if (!options.length) throw Error("Enable a team member first.");
      return show(
        "Direct work",
        (p
          ? "<small>" + esc(p.name) + "</small>"
          : select("project", "Project", destinations, destinations[0].id)) +
          select(
            "agent",
            "Assign to",
            options,
            options.find((a) => a.id === target)?.id || p.lead,
          ) +
          field("text", "Objective", m?.text || item?.text || "", true) +
          "<small>This creates a team assignment. Only the objective above is shared. The rest of the conversation stays private.</small>",
        "Create assignment",
        async (d) => {
          await request("POST", docPath(p?.id || d.project, "directions"), d);
          modal.close();
          await refresh(true);
          toast("Assignment created.");
        },
      );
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
    if (b)
      click(b.dataset.talk, b.dataset.value).catch((err) => toast(err.message));
  });
  return { projectPage, activity, messages, feed, inbox, remember, after, refreshFocused };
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
  if (narrow.matches && !location.hash) history.replaceState(null, "", "#messages");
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
    const html=item("messages","Chat","message-square",unread)+item("projects","Projects","folder-kanban")+
      item("approvals","Approvals","list-checks",n?'<span class="tc-count">'+n+'</span>':"")+
      '<button type="button" data-mc="menu" aria-haspopup="dialog"'+(!["messages","projects","approvals"].includes(active)?' aria-current="page"':'')+'>'+icon("more")+'More</button>';
    if(bar.innerHTML!==html)bar.innerHTML=html;
  }
  function primaryButton(){
    return workspaceLeaders().length>1?'<button data-mc="leaders">Primary Leader · '+esc(A[state.leadership.primary]?.name)+'</button>':"";
  }
  function more(){
    const links=["github","work","team","activity","memory","machines","home"].map(key=>find('#nav a[href="#'+key+'"]')?.outerHTML||"").join("");
    sheet("More",'<div class="mc-links">'+links+'</div>'+primaryButton()+
      '<button data-mc="theme-mode">'+(doc.dataset.theme==="dark"?"Use light mode":"Use dark mode")+'</button><button data-mc="logout">Sign out</button>');
  }
  const panel = document.createElement("dialog");
  panel.id = "mc-panel";
  panel.setAttribute("aria-labelledby","mc-panel-title");
  document.body.append(panel);
  function sheet(title, html, kind="sheet") {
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
    const direct = narrow.matches && route === "messages" && !!find("#tc-scope");
    doc.classList.toggle("mc-active", direct);
    if(!direct)doc.classList.remove("mc-keyboard");
    dock();
    if (!find('header [data-mc="theme"]')) find("header").insertAdjacentHTML("beforeend",themeButton());
    if (!direct) return;
    if (find(".mc-title")) return;
    const head = find(".tc-head");
    const title = find(".tc-head h2").textContent;
    const scope = find("#tc-scope");
    const context = scope.value === "all" ? "" : scope.selectedOptions[0].textContent;
    head.insertAdjacentHTML("afterbegin",
      '<button type="button" class="mc-title" data-mc="chats" aria-label="Switch conversation">' +
      '<span>' + esc(title) + icon("down") + '</span>' +
      (context ? '<small>' + esc(context) + '</small>' : '') + '</button>' );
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
      if (!thread) area.placeholder = "Message " + title;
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
    if (empty && loaded && find("#tc-form") && !find("#tc-thread button")) {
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
        actionMessage=row.dataset.msg;
        const actions=Array.from(tools.querySelectorAll("[data-talk]"));
        sheet("Message actions",actions.map((a,i)=>'<button data-mc="choose" data-index="'+i+'">'+esc(a.textContent)+'</button>').join(""));
      };
      text.onclick=open;
      text.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();open();}};
    }
  }
  function settings() {
    const scope=find("#tc-scope"), intent=find('#tc-form [name="intent"]');
    const direct=find('.tc-head [data-talk="direct"]');
    sheet("Chat options", '<label>Project<select id="mc-project">' + scope.innerHTML + '</select></label>' +
      '<label>Intent<select id="mc-intent">' + intent.innerHTML + '</select></label>' +
      '<p>' + esc(find("#tc-form small").textContent) + '</p>' +
      (direct ? '<button data-mc="direct">Direct work</button>' : '') +
      '<button type="button" class="primary" data-mc="apply">Done</button>');
    find("#mc-project").value=scope.value;
    find("#mc-intent").value=intent.value;
  }
  let actionMessage;
  document.addEventListener("click",e => {
    if (e.target===panel) {
      const r=panel.getBoundingClientRect();
      if (e.clientY<r.top || e.clientX>r.right || e.clientX<r.left) panel.close();
    }
    if (e.target.closest("#mc-panel a, #mc-panel [data-action]")) panel.close();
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
      case "sections":{
        const repo=(P[route]?.repo||"").trim().replace(/\/$/,"").replace(/\.git$/i,"");
        const match=repo.match(/^(?:https:\/\/github\.com\/)?jmiedreich-ux\/([a-z0-9_.-]+)$/i);
        const github=match?'<a href="#github/'+esc(match[1])+'">GitHub issues</a>':"";
        sheet("Project",'<div class="mc-links">'+find(".mc-project-tabs").innerHTML+github+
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
      case "options": panel.close(); settings(); break;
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
      case "direct": panel.close();find('.tc-head [data-talk="direct"]')?.click();break;
      case "choose": {
        panel.close();
        const row=find('[data-msg="'+CSS.escape(actionMessage)+'"]');
        row?.querySelectorAll(".tc-tools [data-talk]")[Number(b.dataset.index)]?.click();
        break;
      }
    }
  });
  window.addEventListener("hashchange",()=>{
    panel.close();
    if(narrow.matches&&!location.hash){history.replaceState(null,"","#messages");if(state)paint();}
  });
  return {setup, decorate, dock, isChat:()=>doc.classList.contains("mc-active")};
})();
