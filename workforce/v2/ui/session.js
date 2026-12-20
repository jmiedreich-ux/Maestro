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
  const close = () => {
    const v = current;
    current = null;
    if (!v) return;
    clearTimeout(v.retry);
    clearInterval(v.clock);
    cancelAnimationFrame(v.frame);
    v.socket?.close();
  };

  function row(v, turn, it) {
    const data = it.data, obj = data.item || {};
    const kind = data.kind;
    if (kind === "text") return '<p class="v2-text">'+escape(obj.text ?? data.text)+'</p>';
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
    } else if (kind === "thinking" || obj.type === "reasoning") {
      title = "Thinking";
      body = obj.summary?.join("\n") || data.text || "";
    } else if (kind === "tool" || kind === "search" || kind === "subagent") {
      title = obj.tool || obj.query || title;
      result = obj.status;
      body = JSON.stringify(obj.result ?? obj.action ?? obj.error ?? obj.prompt ?? "", null, 2);
    } else return '<small class="v2-mark">'+escape(title)+'</small>';
    const ms = data.ms ?? obj.durationMs;
    const status = [it.done ? result || "Done" : "Running", ms != null ? seconds(ms) : ""].filter(Boolean).join(" · ");
    return '<details class="v2-step" data-stable="'+escape(key)+'"><summary><span>'+escape(title)+
      '</span><small>'+escape(status)+'</small></summary>'+
      (kind==="command"?'<code>'+escape(title)+'</code>':"")+
      '<pre>'+escape(it.full ?? body)+'</pre>'+
      (more && it.full==null?'<button type="button" class="link" data-v2-output="'+escape(it.id)+'">Last 64 KB · Load full output</button>':"")+
      '</details>';
  }

  function markup(v, turn, posted) {
    const list = Array.from(turn.items.values()).sort((a,b) => a.seq-b.seq);
    const final = posted && list.findLast(it=>it.data.kind==="text" && it.done);
    return list.filter(it=>it!==final).map(it=>row(v,turn,it)).join("");
  }

  function status(v) {
    const target = document.querySelector("#tc-thread .v2-status");
    if (!target || v!==current) return;
    const opts = v.agent;
    const runtime = state.machines?.find(h=>h.cli_agents?.includes(opts.id))?.runtime_settings;
    const approval = v.permission || runtime?.agents?.[opts.id]?.[opts.runtime]?.approval || runtime?.defaults?.[opts.runtime]?.approval || "review";
    const policy = ({"review":"Auto review", "auto_review":"Auto review", "never":"Never prompt", "on-request":"Ask"})[approval] || approval;
    const used = v.usage?.context_used, size = v.usage?.context_size;
    const line = [v.model||opts.model, v.effort||opts.level, policy, size && used!=null ? Math.round(used/size*100)+"% context" : ""].filter(Boolean);
    const busy = v.started && ["Working","Waiting on owner"].includes(v.state);
    const progress = v.disconnected ? "Reconnecting…" : busy ? v.state+" "+seconds(Date.now()-v.started) : v.state;
    window.livePatch(target,'<span>'+escape(line.join(" · "))+'</span><span>'+escape(progress)+'</span>'+
      (busy?'<button type="button" disabled title="Stop is unavailable in this build" aria-label="Stop unavailable">Stop</button>':"")+
      (v.reason?'<small>'+escape(v.reason)+'</small>':""));
  }

  function render(v) {
    v.frame = 0;
    if (current!==v || !v.log.isConnected) return;
    status(v);
    const log = v.log;
    const follow = log.scrollHeight-log.clientHeight-log.scrollTop < 38;
    for (const key of v.dirty) {
      const turn = v.turns.get(key);
      if (!turn) continue;
      let node = v.nodes.get(key);
      const visible = !v.thread || turn.messages?.some(id =>
        id===v.thread || log.querySelector('[data-msg="'+CSS.escape(id)+'"]'));
      if (!node && (!turn.done || turn.live) && visible) {
        const article = document.createElement("article");
        article.className = "tc-msg from-agent v2-running";
        article.dataset.stable = "turn-"+key;
        article.innerHTML = '<div class="grow"><div class="message-bubble"><div class="tc-author"><b>'+
          escape(v.agent.name)+'</b></div><div class="v2-items"></div></div></div>';
        node = article.querySelector(".v2-items");
        node.dataset.v2Key = key;
        log.append(article);
        v.nodes.set(key,node);
      }
      if (node) {
        const posted=!!node.closest("[data-msg]");
        if(posted) turn.live=false;
        window.livePatch(node,markup(v,turn,posted));
        if(v.expanded) for(const fold of node.querySelectorAll("details[data-stable]")){
          if(!v.expanded.has(fold.dataset.stable)) continue;
          fold.open=true;
          const output=fold.querySelector("pre");
          if(output) output.scrollTop=v.expanded.get(fold.dataset.stable);
        }
      }
    }
    v.expanded=null;
    v.dirty.clear();
    if (follow) log.scrollTop=log.scrollHeight;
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
      if (!earlier) {
        if (type==="session.state") {
          v.state=d.state;
          v.reason=d.reason;
        }
        if (type==="usage.updated") v.usage=d;
        if (type==="turn.started") {
          v.model=d.model;
          v.effort=d.effort;
          v.permission=d.permission;
          v.state="Working";
          if (!d.steered) v.started=e.at*1000;
        }
        if (end.has(type)) { v.started=0; v.state="Idle"; }
      }
      if (!t) {
        if (type==="notice" && d.text) v.reason=d.text;
        continue;
      }
      if (!v.turns.has(key)) v.turns.set(key,{key,session:s,id:t,items:new Map(),live:false});
      const turn=v.turns.get(key), items=turn.items;
      if (type==="turn.started") turn.messages=d.message_ids;
      if (!earlier && seq>high && v.initialized && !turn.done) turn.live=true;
      v.dirty.add(key);
      const old=items.get(id);
      if (type==="item.started") {
        if (d.discard_item) items.delete(d.discard_item);
        if (!old) items.set(id,{id,seq,data:d});
      } else if (type==="item.completed") {
        if (!old?.done) items.set(id,{id,seq:old?.seq||seq,data:d,done:true});
      } else if (["output.delta","text.delta","thinking.delta"].includes(type)) {
        if (old?.done || turn.done) continue;
        const it=old||{id,seq,data:{}};
        it.data.kind=type==="output.delta"?"command":type==="text.delta"?"text":"thinking";
        if (type==="output.delta") it.output=((it.output||"")+d.text).slice(-65536);
        else it.data.text=d.replace?d.text:(it.data.text||"")+d.text;
        items.set(id,it);
      } else if (["plan.updated","diff.updated","compacted"].includes(type)) {
        const kind=type.split(".")[0];
        if (!items.has(kind)||items.get(kind).seq<seq) items.set(kind,{id:kind,seq,data:{...d,kind},done:true});
      } else if (type==="notice" && d.text) {
        items.set("note-"+seq,{id:"note-"+seq,seq,data:{kind:"notice",text:d.text},done:true});
      } else if (end.has(type)) {
        turn.done=true;
        if (!earlier && type!=="turn.completed") turn.live=true;
        if (type!=="turn.completed") {
          const reason=type==="turn.stopped"?"Stopped":d.error?.message||d.error||"Turn failed";
          items.set("end",{id:"end",seq,data:{kind:"notice",text:reason},done:true});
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

  function preserve(log,room,thread,messages) {
    if(current?.room!==room) return "";
    current.expanded=new Map(Array.from(log.querySelectorAll(".v2-items details[open]"),
      n=>[n.dataset.stable,n.querySelector("pre")?.scrollTop||0]));
    // Keep the keyed live article during unrelated message refreshes. Once the
    // matching saved reply arrives, livePatch updates that same article.
    if(thread) return "";
    const saved=new Set(messages.filter(m=>m.turn_id).map(m=>"turn-"+turnKey(m.session_id,m.turn_id)));
    return Array.from(log.querySelectorAll("article.v2-running"))
      .filter(article=>!saved.has(article.dataset.stable)).map(article=>article.outerHTML).join("");
  }

  function attach(log,room,agent,thread) {
    if (!agent?.session_available || !room.startsWith("dm.")) return close();
    if(current?.room!==room) {
      close();
      const v=current={log,room,agent,turns:new Map(),dirty:new Set(),after:new Map(),nodes:new Map(),state:""};
      v.clock=setInterval(()=>status(v),1000);
      page(v).catch(()=>{v.reason="Restoring conversation…";}).finally(()=>{
        if(current===v) { v.initialized=true; subscribe(v); }
      });
    }
    const v=current;
    v.log=log;
    v.agent=agent;
    v.thread=thread;
    const bar=document.createElement("div");
    bar.className="v2-status";
    document.querySelector("#tc-thread").append(bar);
    v.nodes=new Map(Array.from(log.querySelectorAll("[data-v2-key]"),el=>[el.dataset.v2Key,el]));
    olderButton(v);
    for(const k of v.turns.keys()) v.dirty.add(k);
    render(v);
  }

  document.addEventListener("click",async event=>{
    const btn=event.target.closest("[data-v2-output]");
    const v=current;
    if (!btn || !v) return;
    const key=btn.closest("[data-v2-key]").dataset.v2Key;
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
  return {attach,close,preserve};
})();
