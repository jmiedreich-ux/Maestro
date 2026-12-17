window.maestroNetwork = (() => {
  async function request(method, path, data) {
    const r = await fetch("/api/v1/" + path, {
      method,
      headers: { "X-Maestro": "1", "Content-Type": "application/json" },
      body: method === "GET" ? undefined : JSON.stringify(data),
    });
    if (r.status === 401) {
      window.talk?.snapshot(); location.reload();
      throw Error("Session ended");
    }
    const body = await r.json();
    if (!r.ok) throw Error(body.error || "Request failed");
    return body;
  }
  function api(op, d) {
    const agent = "agents/" + d.id,
      project = "projects/" + (d.project || d.id),
      job = "assignments/" + d.id;
    const routes = {
      state: ["GET", "workspace"],
      agent: ["POST", "agents"],
      profile: ["PUT", agent],
      attach: ["POST", agent + "/attach"],
      control: ["POST", agent + "/runtime"],
      switch: ["PUT", agent + "/profile"],
      disable: ["POST", agent + "/disable"],
      pair: ["POST", agent + "/pair"],
      enable: ["POST", agent + "/enable"],
      project: ["POST", "projects"],
      edit: ["PUT", project],
      status: ["PUT", project + "/status"],
      refill: ["POST", project + "/refill"],
      message: ["POST", project + "/notes"],
      task: ["POST", project + "/assignments"],
      handbook: ["PUT", "handbook"],
      reassign: ["PUT", job + "/agent"],
      retry: ["POST", job + "/retry"],
      close: ["POST", job + "/close"],
      revoke: ["DELETE", "machines/" + d.id],
    };
    if (!Object.hasOwn(routes, op)) throw Error("Unsupported action");
    return request(...routes[op], d);
  }
  function account() {
    $(".owner div").innerHTML = esc(state.owner) + "<small>Captain</small>";
    if (!$("#logout"))
      $("header").insertAdjacentHTML(
        "beforeend",
        '<div id="logout">' + btn("signOut", "Sign out", "", "link") + "</div>",
      );
  }
  function machines() {
    return (
      title(
        "Machines",
        "Each machine has its own access. Workers can host multiple agents.",
        btn("inviteMachine", "Invite machine", "plus", "primary"),
      ) +
      ["console", "worker"]
        .map((role) =>
          panel(
            role === "console" ? "Consoles" : "Workers",
            state.peers
              .filter((p) => p.role === role)
              .map((p) => {
                const caption =
                  p.status === "pending"
                    ? "Invite expires " +
                      new Date((p.created + 600) * 1000).toLocaleString()
                    : p.expires
                      ? "Access until " +
                        new Date(p.expires * 1000).toLocaleString()
                      : "No expiry";
                const current = p.id === state.console;
                const names = p.agents
                  ?.map((id) => A[id]?.name)
                  .filter(Boolean)
                  .join(", ");
                return (
                  '<div class="line pad"><div class="grow"><b>' +
                  esc(p.name) +
                  (current ? " · This console" : "") +
                  "</b><small>" +
                  esc(caption) +
                  "</small><small>" +
                  esc(names || "") +
                  "</small></div>" +
                  pill(
                    p.connection || p.status,
                    p.connection && p.connection !== "offline" ? "good" : "",
                  ) +
                  (!current && ["pending", "active"].includes(p.status)
                    ? btn("removeMachine", "Revoke", "", "danger", p.id)
                    : "") +
                  "</div>"
                );
              })
              .join("") || empty("No machines enrolled."),
          ),
        )
        .join("")
    );
  }
  function assign(a) {
    if (!a.enabled)
      return show(
        "Enable agent",
        "<p>Re-enable this identity before pairing a worker.</p>",
        "Enable",
        async () => {
          await save("enable", { id: a.id });
          assign(A[a.id]);
        },
      );
    const options = state.peers
      .filter((p) => p.role === "worker" && p.status === "active")
      .map((p) => ({
        id: p.id,
        name: p.name + " · " + p.connection + " · " + p.id.slice(-6),
      }));
    show(
      "Connect " + esc(a.name),
      "<p>Run under the server account or pair with a worker machine.</p>" +
        btn("attach", "Use this server", "plug", "", a.id) +
        (options.length
          ? select("machine", "Worker machine", options, options[0].id) +
            "<small>Maestro sends a single-use agent code to this machine. It expires after ten minutes. Accepting it replaces the previous pairing.</small>"
          : "<p>Invite a worker from Machines to run this agent remotely.</p>" +
            btn("inviteMachine", "Invite worker", "plus", "primary")),
      options.length ? "Pair agent" : "",
      async (d) => {
        await save("pair", { ...d, id: a.id });
        toast("Waiting for the worker to accept pairing.");
      },
    );
  }
  function action(op, id) {
    if (op === "signOut")
      request("DELETE", "sessions/current")
        .then(() => {window.talk?.clear();location.replace("/");})
        .catch((e) => toast(e.message));
    else if (op === "inviteMachine")
      show(
        "Invite a machine",
        field("name", "Machine name") +
          select(
            "role",
            "Access",
            [
              { id: "worker", name: "Worker · assigned agents only" },
              { id: "console", name: "Console · owner login required" },
            ],
            "worker",
          ) +
          '<label>Access duration in hours<input type="number" name="hours" min="0" max="8760" value="0" required></label><small>Use 0 for permanent access. For rented machines, set a time limit.</small>',
        "Create invitation",
        async (d) => {
          const { code } = await request("POST", "machines/invitations", d);
          show(
            "Pair " + esc(d.name),
            '<p>Run <code>python -m network join</code> on the machine and paste this private code within ten minutes. It works once.</p><textarea readonly id="inviteCode">' +
              esc(code) +
              "</textarea>" +
              btn("copyInvite", "Copy invitation", "copy", "primary"),
            "",
          );
          await refresh(true);
        },
      );
    else if (op === "copyInvite") {
      const input = $("#inviteCode");
      input.select();
      navigator.clipboard
        .writeText(input.value)
        .then(() => toast("Copied"))
        .catch(() => toast("Copy the selected code."));
    } else if (op === "removeMachine")
      show(
        "Revoke machine",
        "<p>Disconnect " +
          esc(state.peers.find((p) => p.id === id).name) +
          " and end its access? Work already running and files on disk may remain.</p>",
        "Revoke",
        () => save("revoke", { id }),
      );
    else return false;
    return true;
  }
  window.addEventListener("DOMContentLoaded", () => {
    window.addEventListener("hashchange", () =>
      requestAnimationFrame(() =>
        document
          .querySelector("nav .active")
          ?.scrollIntoView({ block: "nearest", inline: "nearest" }),
      ),
    );
    let live,retry,delay=1000,sync;
    function connect(){
    clearTimeout(retry);
    if(live&&live.readyState<2)return;
    live = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/api/v1/live",
    );
    live.onopen=()=>{delay=1000;};
    live.onmessage = () => {
      clearTimeout(sync);
      sync = setTimeout(() => {
        if (!modal.open && !document.hidden) refresh();
      }, 250);
    };
    live.onclose = () => {
      retry=setTimeout(connect,delay);
      delay=Math.min(delay*2,30000);
    };
    }
    function resume(){
      if(document.hidden)return;
      connect();
      if(!modal.open)refresh(true);
    }
    connect();
    window.addEventListener("online",resume);
    document.addEventListener("visibilitychange",resume);
    window.addEventListener("pageshow",e=>{if(e.persisted)resume();});
    modal.addEventListener("close", () => {
      if ($("#inviteCode")) modal.replaceChildren();
    });
  });
  return { request, api, action, assign, machines, account };
})();
