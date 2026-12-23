// Reading and requests are owner actions. Nothing here posts into a conversation.
window.conversationReading = function({action, agentName, getRoom, jumpTo, savePlace, invalidate, toggleAll, showingAll}) {
  const api = window.maestroNetwork.request;
  const token = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b=>b.toString(16).padStart(2,"0")).join("");
  // The server derives the text from the current General view. Only opaque source
  // keys travel back up. Never write generated captions to drafts or chat history.
  const captions=new Map(), nearby=new Set();
  let observer, captionTimer, busy=false;
  function captionLabel(text){
    return '<span class="fold-ai" title="AI summary by local Qwen4">AI</span><span>'+esc(text)+'</span>';
  }
  function caption(items){
    const last=items.findLast(m=>!m.feedback?.dismissed);
    const keys=items.map(m=>m.fold_key);
    const key=keys.length<=60&&keys.every(Boolean)?keys.join("."):"";
    const entry=captions.get(key);
    const ready=entry?.text&&entry.until>Date.now();
    const sample=(last?.feedback?.note||last?.text||"").replace(/\s+/g," ").trim();
    const preview=sample?'<span class="fold-preview">Excerpt</span><span>'+
      esc(sample.length<=100?sample:sample.slice(0,99).replace(/\s+\S*$/,"")+"…")+'</span>':"Report dismissed";
    return '<span class="fold-copy" data-source="'+esc(key)+'">'+(ready?captionLabel(entry.text):preview)+'</span>';
  }
  function queueCaptions(delay=120){
    if(!busy&&!captionTimer&&nearby.size&&!document.hidden)captionTimer=setTimeout(fetchCaptions,delay);
  }
  async function fetchCaptions(){
    captionTimer=0;
    if(busy||document.hidden)return;
    const r=getRoom();
    const wanted=[...nearby].filter(el=>el.isConnected&&!el.closest("[hidden]")&&
      !(captions.get(el.dataset.source)?.until>Date.now())).reverse().slice(0,12);
    if(!wanted.length)return;
    busy=true;
    const groups=wanted.map(el=>el.dataset.source.split("."));
    try{
      const result=await api("POST","conversations/"+r+"/headlines",{groups});
      if(getRoom()!==r)return;
      for(const [key,text] of Object.entries(result)){
        if(text===null)continue;
        captions.set(key,{text,until:Date.now()+(text?86400000:120000)});
        if(captions.size>512)captions.delete(captions.keys().next().value);
      }
      for(const el of nearby)applyCaption(el);
    }catch{
      // Excerpts stay readable during a connection failure.
      if(getRoom()===r)for(const el of wanted)captions.set(el.dataset.source,{until:Date.now()+30000});
    }finally{
      busy=false;
      queueCaptions(1800);
    }
  }
  function applyCaption(el){
    const entry=captions.get(el.dataset.source);
    if(entry?.text&&entry.until>Date.now()&&el.isConnected&&!el.querySelector(".fold-ai"))el.innerHTML=captionLabel(entry.text);
  }
  function watchCaptions(log){
    observer?.disconnect();
    observer=null;
    nearby.clear();
    if(!log){clearTimeout(captionTimer);captionTimer=0;return;}
    const lines=log.querySelectorAll(".fold-copy[data-source]:not([data-source=''])");
    if(!lines.length)return;
    observer=new IntersectionObserver((entries,source)=>{
      if(source!==observer)return;
      for(const item of entries){
        if(item.isIntersecting){nearby.add(item.target);applyCaption(item.target);}
        else nearby.delete(item.target);
      }
      queueCaptions();
    },{root:log,rootMargin:"420px 0px"});
    for(const line of lines)observer.observe(line);
  }
  document.addEventListener("visibilitychange",()=>queueCaptions());
  const operation = d => api("POST","conversations/inbox",{operation:token(),...d});
  const time = seconds => new Date(seconds*1000).toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
  const qlist = () => state.talk.requests || [];
  const active = q => q.state==="open" || q.state==="earlier";
  const cmd = (op,label,id="",cls="")=>action("read-"+op,label,id,cls);
  const title = r => {
    const [kind,,key]=r.split(".");
    return kind==="dm"?agentName(key):kind==="group"?state.talk.groups?.[key]?.name||"Private group":
      state.talk.topics?.[r]?.title||"General";
  };
  const selected = (scope,room,project) => Object.entries(state.talk.rooms).filter(([r,v])=>{
    if(!v.tail)return false;
    if(scope==="room")return r===room;
    if(scope==="private")return /^(dm|group)\.all\./.test(r);
    const pid=r.split(".")[1];
    return !!P[pid]&&(scope==="projects"||pid===project);
  });
  let timer, returnTo, generation=0, pending, saved, opened;
  const last = new Map();
  function announce(text,undo){
    clearTimeout(timer);
    let status=document.querySelector("#read-result");
    if(!status){
      status=document.createElement("div");status.id="read-result";status.setAttribute("role","status");
      document.body.append(status);
    }
    status.innerHTML="<span>"+esc(text)+"</span>"+(undo?cmd("undo","Undo",undo):"");
    status.hidden=false;
    timer=setTimeout(()=>status.hidden=true,undo?15000:4800);
  }
  async function update(input, label){
    const result=await operation(input);
    if(modal.open)modal.close();
    invalidate();await refresh(true);
    const text=result.changed?label:"Nothing changed.";
    announce(text+(result.skipped?" "+result.skipped+" changed or unavailable.":""),result.changed&&result.undo);
  }
  function mark(scope,id){
    const room=getRoom(),project=id||room.split(".")[1];
    const list=selected(scope,room,project);
    const tails=Object.fromEntries(list.map(([r,v])=>[r,v.tail]));
    const label=scope==="room"?title(room):scope==="project"?P[project].name:scope==="projects"?"All projects":"Private chats";
    const submit=()=>update({action:"read",scope,room,project,tails},label+" marked as read. Requests unchanged.");
    if(scope==="room")return submit();
    const count=list.reduce((n,[,v])=>n+(v.unread||0)+(v.team_unread||0),0);
    show("Mark all as read",'<p><b>'+esc(label)+'</b> · '+count+' unread, including team discussions.</p><small>'+
      (scope==="private"?"Chats outside projects only.":"Includes shared and private chats in the selected projects.")+
      ' Open decisions and work will stay as they are.</small>',"Mark all as read",submit);
  }
  function review(pid,closed=false,picked=new Set(),r=""){
    const items=qlist().filter(q=>q.project===pid && (!r||q.room===r) && active(q)!==closed).sort((a,b)=>b.at-a.at);
    const noun=closed?"Reopen":"Close";
    const rows=items.map(q=>'<div class="request-row"><label><input type="checkbox" name="request" value="'+esc(q.id)+'" '+
      (picked.has(q.id)?"checked":"")+'><span><small>'+esc(title(q.room))+' · '+esc(time(q.at))+
      (q.state==="earlier"?" · Earlier flag":"")+'</small>'+esc(q.text)+'</span></label>'+
      cmd("source","View message",q.message,"link")+'</div>').join("");
    show(closed?"Closed requests":items.length&&items.every(q=>q.state==="earlier")?"Earlier requests":"Review requests",
      '<small>'+esc(P[pid]?.name||"Private chats")+(r?" · "+esc(title(r)):"")+' · '+(closed?"Reopening won’t send an alert.":"Closing grants no permission and keeps the work unchanged.")+'</small>'+
      '<div class="read-line">'+(items.length?'<button type="button" class="link" id="request-all">Select all</button>':'')+
      cmd(closed?"requests":"closed",closed?"Open requests":"Closed requests",r?"room":pid,"link")+'</div>'+
      (rows||"<p>Nothing here.</p>"),items.length?noun+" selected":"",async(_,form)=>{
        const ids=new Set(form.getAll("request"));
        const targets=Object.fromEntries(items.filter(q=>ids.has(q.id)).map(q=>[q.id,q.version]));
        show(noun+" "+ids.size+(ids.size===1?" request?":" requests?"),
          '<p>Assignments, issues, approvals and unread counts stay unchanged.</p><button type="button" id="requests-back" class="link">Back to selection</button>',
          closed?"Reopen requests": "Close requests only",
          ()=>update({action:closed?"reopen":"close",project:pid,scope:r?"room":"project",room:r,selected:targets},closed?"Requests reopened.":"Requests closed. Work unchanged."));
        modal.querySelector("#requests-back").onclick=()=>review(pid,closed,ids,r);
      });
    if(!items.length)return;
    const all=modal.querySelector("#request-all"), boxes=Array.from(modal.querySelectorAll("[name=request]"));
    const sync=()=>{
      const n=boxes.filter(el=>el.checked).length;
      const submit=modal.querySelector('[type="submit"]');
      submit.disabled=!n;submit.textContent=n?noun+" selected ("+n+")":noun+" selected";
      all.textContent=boxes.length===n?"Select none":"Select all";
    };
    all.onclick=()=>{const on=boxes.some(b=>!b.checked);boxes.forEach(b=>b.checked=on);sync()};
    boxes.forEach(b=>b.onchange=sync);sync();
  }
  const scopeKey = d => d.scope==="project"?"project."+d.project:d.room;
  const signature = d => JSON.stringify(selected(d.scope,d.room,d.project).map(([r,v])=>[r,v.tail,v.cleared,v.feedback]));
  function picker(shared=false,previous=null){
    const room=previous?.room||getRoom(), project=previous?.project||room.split(".")[1];
    const scopes=[{id:"room",name:title(room)+" only"}];
    if(room.startsWith("channel."))scopes.push({id:"project",name:P[project].name+" · Shared chats"});
    const scope=previous?.scope||(shared&&scopes.length>1?"project":"room");
    const d={scope,room,project};
    const windows=[{id:"unread",name:"Unread messages"},{id:"day",name:"Last 24 hours"},{id:"week",name:"Last 7 days"},{id:"since",name:"Since last summary"}];
    show("Generate fresh summary",select("scope","Include",scopes,scope)+select("window","Time range",windows,previous?.window||"day")+
      '<small>Only you can see this summary. Local Qwen4 reads the selected messages, including team discussions. Nothing is posted or marked as read.</small>',
      "Generate",fields=>run({...d,...fields}));
    const f=modal.querySelector("form").elements;
    const sync=()=>{const off=!last.has(scopeKey({...d,scope:f.scope.value}));
      f.window.querySelector('[value="since"]').disabled=off;if(off&&f.window.value==="since")f.window.value="day";};
    f.scope.onchange=sync;sync();
  }
  function stop(){
    generation++;
    if(pending)api("DELETE","conversations/summaries/"+pending).catch(()=>{});
    pending=null;
  }
  async function run(d){
    stop();const version=generation, start=signature(d);
    const stay=()=>version===generation&&modal.open&&!!modal.querySelector("#summary-busy");
    show("Your summary",'<div id="summary-busy" role="status"><progress aria-label="Generating"></progress><p>Reading the conversation with local Qwen4…</p>'+
      cmd("stop","Cancel")+'</div>',"");
    try{
      const job=await api("POST","conversations/summaries",{...d,since:last.get(scopeKey(d))||0,operation:token()});
      if(!stay()){await api("DELETE","conversations/summaries/"+job.id);return}
      pending=job.id;
      while(stay()){
        const result=await api("GET","conversations/summaries/"+job.id);
        if(!stay())break;
        if(result.state==="ready"){
          pending=null;last.set(scopeKey(d),result.cutoff);
          saved={d,key:job.id,start};return renderSummary(result);
        }
        if(result.state==="failed")throw Error("Local Qwen4 could not produce a verified summary. Try again or use a shorter range.");
        await new Promise(resolve=>setTimeout(resolve,1150));
      }
      if(version===generation)stop();
    }catch(e){
      if(!stay())return;
      stop();
      show("Summary unavailable",'<p>'+esc(e.message)+'</p>'+cmd("retry","Try again")+cmd("range","Change range"),"");
      modal.querySelector('[data-talk="read-retry"]').onclick=event=>{event.stopPropagation();run(d)};
      modal.querySelector('[data-talk="read-range"]').onclick=event=>{event.stopPropagation();picker(false,d)};
    }
  }
  function renderSummary(result){
    const {d}=saved, name=d.scope==="room"?title(d.room):P[d.project].name;
    const open=result.open, total=open+result.earlier;
    const label={unread:"Unread",day:"Last 24 hours",week:"Last 7 days",since:"Since last summary"}[d.window];
    let html='<div class="private-recap"><small>'+esc(name)+' · Private · Qwen4<br>'+esc(label)+' · '+esc(time(result.generated))+'</small>'+
      '<small>'+result.included+' message'+(result.included===1?'':'s')+' through '+esc(time(result.cutoff))+
      (result.rooms>1?' · '+result.rooms+' conversations':'')+'</small>'+
      '<p id="recap-new" '+(!result.newer&&signature(d)===saved.start?"hidden":"")+'>The conversation changed. Regenerate for the latest.</p>';
    if(result.skipped)html+='<p>Partial coverage. '+result.skipped+' older messages did not fit.</p>';
    if(total)html+='<section class="read-line"><b>'+(open?"Needs you":"Earlier flags")+'</b>'+
      cmd("requests","Review requests ("+total+")",d.scope==="room"?"room":d.project,"link")+'</section>';
    if(!result.included)html+='<p>No messages in this range. Try another time range.</p>';
    const labels={change:"What changed",next:"Who’s handling it",result:"Result"};
    for(const [kind,label] of Object.entries(labels)){
      const points=result.points.filter(x=>x.kind===kind);
      if(points.length)html+='<section><b>'+label+'</b>'+points.map(p=>'<p>'+esc(p.text)+'</p><div class="read-sources">'+p.sources.map(src=>
        cmd("cite",esc(src.name+" · "+time(src.at)),src.id,"link")).join("")+'</div>').join("")+'</section>';
    }
    show("Your summary",html+'<div class="read-line">'+cmd("regenerate","Regenerate","","primary")+cmd("range","Change range")+"</div></div>","");
    const marker=modal.querySelector("#recap-new"), key=saved.key;
    async function checkSources(){
      if(!modal.open||!marker.isConnected||saved?.key!==key)return;
      try{
        const current=await api("GET","conversations/summaries/"+key);
        if(!modal.open||!marker.isConnected||saved?.key!==key)return;
        if(current.newer||current.open!==open||current.earlier!==result.earlier)marker.hidden=false;
        setTimeout(checkSources,9000);
      }catch(e){
        if(marker.isConnected&&modal.open)show("Summary unavailable","<p>"+esc(e.message)+"</p>"+cmd("regenerate","Regenerate"),"");
      }
    }
    setTimeout(checkSources,9000);
  }
  function sync(){
    const el=document.querySelector("#recap-new");
    if(el&&saved&&signature(saved.d)!==saved.start)el.hidden=false;
  }
  // Topic suggestions are a reading aid. Never change the original reply chains.
  let liveTopics=[], topicRun, archiveRoom="", archiveRows=[];
  async function collectTopics(room,past,valid){
    const path="conversations/"+room+"/topics/"+(past?"history":"general");
    while(valid()){
      const data=await api("POST",path,{});
      if(!data.pending)return data.topics;
      await new Promise(resolve=>setTimeout(resolve,1900));
    }
    return [];
  }
  function trackTopics(r,onchange){
    if(!r){topicRun=null;liveTopics=[];return;}
    const v=state.talk.rooms[r]||{};
    const signature=JSON.stringify([r,v.tail,v.discussions,v.feedback,v.cleared,v.pending,v.answering,v.failed,v.view_revision]);
    if(topicRun?.signature===signature)return;
    if(topicRun?.room!==r)liveTopics=[];
    const run=topicRun={signature,room:r};
    const valid=()=>topicRun===run&&getRoom()===r;
    collectTopics(r,false,valid).then(result=>{
      if(!valid())return;
      liveTopics=result;onchange();
    }).catch(()=>{if(valid())topicRun=null;});
  }
  function openReader(title,body){
    show(title,body,"");
    if(title==="General history"||title==="Topics in General"){
      modal.classList.add("ux-drawer");
      modal.addEventListener("close",()=>modal.classList.remove("ux-drawer"),{once:true});
    }
    modal.querySelector('[aria-label="Close"]').textContent="×";
  }
  function labelTopics(log){
    // One unobtrusive link per subject, beside its most recent visible agent.
    const agents=new Map([...log.querySelectorAll("article.from-agent[data-msg]")]
      .filter(el=>!el.hidden&&!el.closest(".team-fold")).map(el=>[el.dataset.msg,el]));
    const labels=new Map();
    for(const topic of liveTopics){
      const id=topic.ids.findLast(mid=>agents.has(mid));
      if(id)labels.set(id,topic.title);
    }
    for(const link of log.querySelectorAll(".topic-link")){
      if(labels.get(link.dataset.value)!==link.textContent)link.remove();
    }
    for(const [id,title] of labels){
      const author=agents.get(id).querySelector(".tc-author");
      if(!author||author.querySelector(".topic-link"))continue;
      const button=document.createElement("button");
      button.type="button";button.className="link topic-link";button.dataset.talk="topics";
      button.dataset.value=id;button.textContent=title;button.title="AI topic · "+title;
      button.setAttribute("aria-label","Read related messages about "+title);
      author.querySelector("b")?.after(button);
    }
  }
  function topicList(rows,focus){
    const r=getRoom();
    openReader("Topics in General",'<div class="chat-reader"><small>Local AI groups recent messages by subject as they arrive. Open a message to see it in General.</small>'+
      '<div id="current-topics"></div></div>');
    const out=modal.querySelector("#current-topics");
    const valid=()=>out.isConnected&&modal.open&&r===getRoom();
    const display=(topics,messages)=>{
      const byId=new Map(messages.map(m=>[m.id,m]));
      const html=topics.map(t=>{
        const items=t.ids.map(id=>byId.get(id)).filter(Boolean).sort((a,b)=>a.at-b.at);
        if(items.length<2)return "";
        return '<details data-stable="topic-'+esc(items[0].id)+'"><summary><b>'+esc(t.title)+'</b><small>'+items.length+' messages · '+esc(time(items.at(-1).at))+'</small></summary>'+
          items.map(m=>cmd("find",'<strong>'+esc(agentName(m.author))+'</strong> · '+esc(time(m.at))+
            '<span>'+esc(m.feedback?.note||m.text)+'</span>',m.id,"topic-message")).join("")+'</details>';
      }).join("");
      window.livePatch(out,html||"<p>No related messages in the latest exchanges.</p>");
    };
    display(liveTopics,rows);
    if(focus){
      const item=[...out.querySelectorAll(".topic-message")].find(b=>b.dataset.value===focus);
      if(item){
        item.closest("details").open=true;
        item.closest("details").querySelector("summary").scrollIntoView({block:"nearest"});
      }
    }
    // The regular page refresh pauses for dialogs. Keep this reader live without moving the chat.
    const signature=ms=>JSON.stringify(ms.slice(-60).map(m=>[m.id,m.text,m.following,m.discussion_protected,m.status,m.feedback]));
    let previous=signature(rows);
    const poll=async()=>{
      if(!valid())return;
      try{
        if(document.hidden)return;
        const page=await api("GET","conversations/"+r+"/feed/discussion");
        const next=signature(page.messages);
        if(!valid()||previous===next)return;
        const topics=await collectTopics(r,false,valid);
        if(!valid())return;
        previous=next;
        display(topics,page.messages);
      }catch{/* Leave the last good reading view in place while reconnecting. */}
      finally{if(valid())setTimeout(poll,5000);}
    };
    setTimeout(poll,5000);
  }
  function discussionActions(m){
    if(!m.discussion_state)return "";
    if(m.following)return cmd("unfollow","Unfollow discussion",m.discussion_id);
    const follow=cmd("follow","Follow discussion",m.discussion_id);
    if(m.discussion_protected||P[getRoom().split(".")[1]]?.status==="archived")return follow;
    const resolved=m.discussion_state!=="active";
    return follow+cmd(resolved?"resume":"resolve",resolved?"Reopen discussion":"Resolve discussion",
      m.discussion_id+"."+m.discussion_tail);
  }
  async function changeDiscussion(op,id){
    const past=op.startsWith("past-");
    const room=past?archiveRoom:getRoom();
    const [message,tail]=id.split(".");
    const restored=past&&archiveRows.find(m=>m.discussion_id===message);
    if(past&&!restored)return;
    if(op.endsWith("follow")){
      const follow=op!=="unfollow";
      await update({action:"follow",room,message,follow},follow?"Following discussion.":"No longer following.");
    }else{
      const resolve=op==="resolve";
      await update({action:resolve?"resolve_discussion":"resume_discussion",room,message,tails:{[room]:tail}},
        resolve?"Resolved. Moves to History after 48 quiet hours.":"Discussion reopened in General.");
    }
    if(restored&&room===getRoom())jumpTo(room,restored.id,restored.parent);
  }
  function readPast(r=getRoom(),focus=""){
    archiveRows=[];archiveRoom=r;
    openReader("General history",'<div class="chat-reader"><small>Resolved discussions move here after 48 hours without activity. Follow or reopen one to return it to General.</small>'+
      ((state.talk.rooms[r]?.cleared||0)?'<div class="ux-restore">'+state.talk.rooms[r].cleared+' hidden messages'+
        (P[r.split(".")[1]]?.status==="archived"?"":' <button type="button" data-talk="restoreChat">Restore hidden messages</button>')+'</div>':"")+
      '<input type="search" id="past-query" aria-label="Search history" placeholder="Search messages, people or topics">'+
      '<div id="past-results" aria-live="off"></div><small id="past-status" role="status">Loading history…</small></div>');
    const input=modal.querySelector("#past-query"),out=modal.querySelector("#past-results"),status=modal.querySelector("#past-status");
    const valid=()=>input.isConnected&&modal.open;
    let topics=[],scrollTo=focus,complete=false;
    const display=()=>{
      if(!valid())return;
      const query=input.value.trim().toLowerCase(),groups=new Map(),sections=new Map();
      const byId=new Map(topics.flatMap(t=>t.ids.map(id=>[id,t.title])));
      for(const m of archiveRows){
        if(!groups.has(m.discussion_id))groups.set(m.discussion_id,[]);
        groups.get(m.discussion_id).push(m);
      }
      for(const items of groups.values()){
        const m=items[0];
        items.reverse();
        const label=items.map(v=>byId.get(v.id)).find(Boolean)||"";
        const names=[...new Set(items.map(v=>agentName(v.author)))].join(", ");
        if(query&&![label,names,...items.map(v=>v.text)].some(v=>v.toLowerCase().includes(query)))continue;
        const target=items.some(v=>v.id===focus);
        const button=cmd("past-follow","Follow discussion",m.discussion_id,"link")+
          (P[r.split(".")[1]]?.status==="archived"?"":cmd("past-resume","Reopen discussion",m.discussion_id+"."+m.discussion_tail,"link"));
        const html='<details data-stable="past-'+esc(m.discussion_id)+'" '+(target?'open data-focus="true"':'')+'><summary><b>'+esc(names)+'</b> <small>'+
          esc(time(m.at))+'</small>'+caption(items)+'</summary><div class="past-actions">'+button+'</div>'+
          items.map(v=>'<article class="past-message'+(v.id===focus?" selected":"")+'"><b>'+esc(agentName(v.author))+'</b> <small>'+esc(time(v.at))+
            '</small><p>'+esc(v.feedback?.note||v.text)+'</p></article>').join("")+'</details>';
        sections.set(label,(sections.get(label)||"")+html);
      }
      const grouped=sections.size>1||!sections.has("");
      const html=[...sections].map(([name,rows])=>(grouped?'<h3>'+esc(name||"Other discussions")+'</h3>':"")+rows).join("");
      window.livePatch(out,html||(!complete?"":"<p>No matching discussions.</p>"));
      if(scrollTo&&out.querySelector("[data-focus]")){
        out.querySelector("[data-focus]").scrollIntoView({block:"nearest"});scrollTo="";
      }
      if(r===getRoom())watchCaptions(out);
    };
    input.oninput=display;
    modal.addEventListener("close",()=>{
      archiveRoom="";archiveRows=[];watchCaptions(document.querySelector("#tc-log"));
    },{once:true});
    (async()=>{
      let before="";
      do{
        const page=await api("GET","conversations/"+r+"/feed/history"+(before?"/"+before:""));
        if(!valid())return;
        before=page.more?page.messages[0]?.id:"";
        archiveRows.push(...page.messages.filter(m=>m.discussion_state==="history").reverse());
      }while(before);
      complete=true;status.textContent="";display();
      try{topics=await collectTopics(r,true,valid);}catch{return;}
      if(topics.length&&valid()&&!out.querySelector("details[open]"))display();
    })().catch(e=>{if(valid())status.textContent=e.message;});
  }
  function search(){
    const r=getRoom();
    show("Find in conversation",'<input id="read-query" aria-label="Find text" placeholder="Find a message…" type="search"><div id="read-hits"></div>',"");
    const input=modal.querySelector("#read-query"),out=modal.querySelector("#read-hits");
    let hits=[],more=true;
    const display=()=>{
      const q=input.value.toLowerCase().trim();
      out.innerHTML=hits.filter(m=>q&&m.text.toLowerCase().includes(q)).slice(0,50).map(m=>
        cmd("find",esc((m.discussion_state==="history"?"History · ":"")+agentName(m.author)+" · "+m.text.slice(0,110)),m.id,"link")).join("")+
        (more?"<small>Reading history…</small>":out.textContent===""?"":"");
      if(q&&!more&&!out.innerHTML)out.textContent="No matching messages.";
    };
    input.oninput=display;input.focus();
    (async()=>{
      const path="conversations/"+r+"/";
      let before="";
      while(input.isConnected&&modal.open&&more){
        const feed=r.endsWith(".general")?"feed/history":"feed/discussion";
        const page=await api("GET",path+(r.startsWith("channel.")?feed+(before?"/"+before:""):before?"before/"+before:"messages"));
        more=page.more&&page.messages.length>0;before=page.messages[0]?.id;
        hits.push(...page.messages.reverse());display();
      }
    })().catch(e=>out.textContent=e.message);
  }
  async function handle(op,id){
    const room=getRoom(), pid=room.split(".")[1];
    if(op==="read")return mark(id||"room");
    if(op==="undo"){document.querySelector("#read-result").hidden=true;return update({action:"undo",operation:id},"Restored.")}
    if(op==="requests"||op==="closed"){await refresh(true);return review(id==="room"?pid:id||pid,op==="closed",new Set(),id==="room"?room:"");}
    if(op==="close") {
      const q=qlist().find(v=>v.message===id&&active(v));if(!q)return;
      return show("Close without action?","<p>This grants no approval. Assignments and issues stay open.</p>","Close request",
        ()=>update({action:"close",scope:"room",room,selected:{[q.id]:q.version}},"Request closed. Work unchanged."));
    }
    if(op==="fresh")return picker(id==="project");
    if(op==="stop"){stop();modal.close();return}
    if(op==="range")return picker(false,saved.d);
    if(op==="regenerate")return run(saved.d);
    if(op==="search")return search();
    if(op==="all"){if(modal.open)modal.close();toggleAll(room);return}
    if(op==="source"||op==="cite"||op==="find"){
      let r=room;
      if(op==="cite"){
        const result=await api("GET","conversations/summaries/"+saved.key);
        r=result.points.flatMap(p=>p.sources).find(s=>s.id===id)?.room;
      }
      if(op==="source")r=qlist().find(q=>q.message===id)?.room;
      if(!r)throw Error("Source unavailable.");
      const source=await api("GET","conversations/"+r+"/entry/"+id);
      if(source.discussion_state==="history")return readPast(r,id);
      if(source.cleared||source.activity)return show("Earlier message","<p>"+esc(source.text)+"</p>","");
      if(op==="cite")returnTo=savePlace();
      modal.close();jumpTo(r,id,source.parent);return;
    }
    if(op==="return"&&returnTo&&saved){
      const result=await api("GET","conversations/summaries/"+saved.key);
      const dest=returnTo;returnTo=null;
      jumpTo(dest.room,"","",dest);renderSummary(result);return;
    }
    if(op==="past")return readPast();
    if(["resolve","resume","follow","unfollow","past-resume","past-follow"].includes(op))return changeDiscussion(op,id);
    if(op==="record"||op==="unrecord")return update({action:"record",room,message:id,record:op==="record"},op==="record"?"Decision recorded.":"Decision marker removed.");
  }
  function controls(r,part="all"){
    const items=qlist().filter(q=>q.room===r);
    const n=items.filter(q=>q.state==="open").length;
    const essential=cmd("fresh",part==="quick"?"Summarize":"Generate fresh summary")+cmd("read","Mark all as read","room");
    const other=(items.length?cmd(items.some(active)?"requests":"closed",n?"Open requests ("+n+")":items.some(active)?"Earlier requests":"Request history","room"):"")+
      cmd("search","Find in conversation")+(r.endsWith(".general")?cmd("past","General history"):"")+
      (r.startsWith("channel.")?cmd("all",showingAll(r)?(r.endsWith(".general")?"Fold resolved discussions":"Fold team discussions"):"Show all team messages"):"");
    return part==="quick"?essential:part==="more"?other:essential+other;
  }
  return {handle,controls,sync,cmd,caption,watchCaptions,readPast,trackTopics,topicList,labelTopics,discussionActions,
    topicCount:()=>liveTopics.length,clear(){trackTopics(null);watchCaptions(null);captions.clear();stop();saved=null;returnTo=null;last.clear()},
    back:()=>returnTo?cmd("return","← Back to summary","","link"):""};
};
