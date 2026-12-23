// Each assignment appears once. Jobs are attempts inside an assignment, never additional scope.
window.workDesk=(()=>{
  const scopes={backlog:"Backlog",next:"Next sprint",now:"Current",history:"History"};
  const pending={next:"Next sprint",backlog:"Backlog"};
  const prefs=new Map(),searches=new Map();
  const query=p=>searches.get(p.id)||"";
  function search(p,value){
    searches.set(p.id,value);
    for(const tab of ["queue",...Object.keys(scopes)]){
      const v=view(p,tab);
      v.offset=0;
      if(tab==="queue")v.tops={};
    }
  }
  function matches(p,list){
    const q=query(p).trim().toLowerCase();
    return q?list.filter(x=>describe(x).includes(q)):list;
  }
  function startLabel(p,list){
    return matches(p,list).length<list.length?"Review all "+list.length:"Review & start";
  }
  const ops=()=>state.operations;
  const plans=p=>Object.values(ops().plans).filter(x=>x.project===p.id);
  const sprint=p=>ops().sprints[p.id]||{number:0,history:[]};
  const leader=p=>A[p.lead]?.name||"Leader";
  const stamp=t=>t?new Date(t*1000).toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}):"";
  const group=x=>({"Next sprint":"next",Backlog:"backlog",Completed:"history"})[x.state]||"now";
  const path=(pid,tab,id="")=>"#"+pid+"/assignments/"+tab+(id?"/"+id:"");
  const url=x=>path(x.project,group(x),x.id);
  const scope=()=>{
    const [,,tab,id]=location.hash.split("/"),x=ops().plans[id];
    return x&&x.project===route?group(x):Object.hasOwn(scopes,tab)?tab:"queue";
  };
  const link=(href,label,cls="wk-link")=>'<a class="'+cls+'" href="'+esc(href)+'">'+esc(label)+'</a>';
  const button=(cmd,label,id="",cls="")=>'<button type="button" data-work="'+cmd+'" data-key="'+esc(id)+'" class="'+cls+'">'+esc(label)+'</button>';
  const op=(cmd,label,id,cls="link")=>'<button type="button" data-ops="'+cmd+'" data-id="'+esc(id)+'" class="'+cls+'">'+esc(label)+'</button>';
  const small=v=>'<small>'+esc(v)+'</small>';
  const status=x=>workspaceUX.stage(x);
  const badge=x=>'<span class="wk-status" data-state="'+esc(x.state)+'">'+esc(status(x))+'</span>';
  function objective(x){
    if(!x.source_issue)return x.task;
    const ref="https://github.com/"+x.source_repo+"/issues/"+x.source_issue;
    return x.task.toLowerCase().endsWith("\n"+ref.toLowerCase())?x.task.slice(0,-ref.length).trimEnd():x.task;
  }
  const titleOf=x=>x.task.trim().split("\n")[0].replace(/^#+\s+|^\*\*|\*\*$/g,"");
  const jobs=x=>x.jobs.map(k=>state.jobs[k]).filter(Boolean);
  const roomOf=x=>x.room||x.origin_room||jobs(x).find(j=>j.room)?.room||"";
  const describe=x=>[titleOf(x),x.task,A[x.agent]?.name,status(x),x.source_issue?"#"+x.source_issue:"",...jobs(x).map(j=>A[j.agent]?.name)].join(" ").toLowerCase();
  const searchBox=(value,label)=>'<label class="wk-search"><svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><input type="search" data-work-filter placeholder="'+esc(label)+'" aria-label="'+esc(label)+'" value="'+esc(value)+'"></label>';
  const byRank=(a,b)=>(a.queue_rank??Infinity)-(b.queue_rank??Infinity);
  function rows(p,tab){
    const list=plans(p).filter(x=>group(x)===tab);
    if(pending[tab])return list.sort(byRank);
    if(tab==="history")return list.sort((a,b)=>(b.ended||b.created)-(a.ended||a.created));
    const active=sprint(p).current;
    return list.sort((a,b)=>Number(b.sprint===active)-Number(a.sprint===active)||Number(!!b.needs_decision)-Number(!!a.needs_decision));
  }
  function view(p,tab){
    const key=p.id+"/"+tab;
    if(!prefs.has(key))prefs.set(key,{picks:new Set(),selecting:false,offset:0});
    return prefs.get(key);
  }
  function linkedIssue(p,number){
    const repo=window.githubDesk.repoOf(p)?.toLowerCase();
    if(!repo)return null;
    const ref="github.com/jmiedreich-ux/"+repo+"/issues/"+number;
    return plans(p).filter(x=>x.source_issue===number&&x.source_repo==="jmiedreich-ux/"+repo||
      !x.source_issue&&x.task.toLowerCase().split(/[\s#?)]/).some(part=>part.endsWith("/"+ref)))
      .sort((a,b)=>Number(a.state==="Completed")-Number(b.state==="Completed")||b.created-a.created)[0];
  }
  function navigation(p,tabs,active,tools=""){
    const compact=matchMedia("(max-width:800px)").matches;
    const main=compact?["conversation","assignments","issues"]:["conversation","assignments","issues","files","settings"];
    const url=k=>k==="conversation"?workspaceUX.conversation(p):"#"+p.id+"/"+k;
    const links=main.filter(id=>tabs.some(([key])=>key===id)).map(id=>{
      const name=({conversation:"Conversations",assignments:"Work",issues:"Issues",files:"Files",settings:"Project settings"})[id];
      return '<a href="'+esc(url(id))+'" '+(id===active?'aria-current="page" class="selected"':'')+'>'+name+'</a>';
    });
    const secondary=tabs.filter(([id])=>!main.includes(id));
    const more=secondary.map(([id,name])=>'<a href="'+esc(url(id))+'" '+(id===active?'aria-current="page"':'')+'>'+name+ico("chevron-right")+'</a>').join("");
    const selected=secondary.find(([id])=>id===active);
    const paused=p.status==="paused";
    const change=p.status==="archived"?"":btn(paused?"active":"paused",paused?"Resume project":"Pause project",paused?"play":"pause","",p.id);
    const heading='<div class="wk-title"><h1>'+esc(p.name)+'</h1>'+(p.status!=="active"?small(p.status):"")+
      link("#messages/"+p.lead+"/"+p.id,"Message "+leader(p))+'</div>';
    const menu='<button type="button" data-work="more" data-project="'+esc(p.id)+'" aria-haspopup="dialog" class="link ux-project-more"'+
      (selected?' aria-current="page"':'')+'>'+(selected?selected[1]:compact?'More':'More project tools')+ico("chevron-right")+'</button>';
    return (tools?"":heading)+'<div class="wk-project'+(tools?' ds-tabs':'')+'" role="navigation" aria-label="Project">'+(tools?window.talk.sidebarToggle():"")+links.join("")+
      menu+'<template id="wk-more">'+more+change+'</template>'+tools+'</div>';
  }
  const steps=[["backlog","Backlog"],["next","Next sprint"],["now","Current"],["history","Done"]];
  function lifecycle(x){
    const active=x?group(x):"";
    return '<div class="wk-life"><b>'+(x?"In Work":"Not yet in Work")+'</b><div>'+
      steps.map(([key,label])=>'<span '+(active===key?'aria-current="step"':'')+'>'+label+'</span>').join("")+'</div></div>';
  }
  function queueCard(p,x,tab,n){
    const movable=p.status==="active"&&!!pending[tab];
    const next=tab==="next",tag=x.source_issue?"GitHub #"+x.source_issue:roomOf(x)?"From chat":"Assignment";
    const first=jobs(x).at(-1);
    const extra=tab==="now"&&workspaceUX.attempt(x)==="Stopped"?"Last attempt stopped":"";
    const label=pending[tab]?(n+1)+" · "+tag:status(x)+(x.source_issue?" · "+tag:"");
    return '<article class="wk-card" data-card="'+esc(x.id)+'" data-stable="card-'+esc(x.id)+'"'+
      (movable?' draggable="true"':'')+'><a draggable="false" href="'+url(x)+'">'+
      '<span>'+esc(label)+'</span><b>'+esc(titleOf(x))+'</b>'+small(extra||A[first?.agent]?.name||leader(p))+'</a>'+
      (movable?button("shift",next?"← Backlog":"Next sprint →",x.id,"link"):"")+'</article>';
  }
  function initialLane(p) {
    return rows(p,"now").length?"now":rows(p,"next").length?"next":"backlog";
  }
  function queue(p){
    const v=view(p,"queue"),ss=sprint(p),q=query(p).trim(),can=p.status==="active";
    const labels={backlog:"Saved for later",next:"Plan sprint "+((ss.number||0)+1),
      now:ss.current?"Sprint "+ss.number:"No active sprint",history:"History & reviews"};
    const empty={backlog:"Save an idea here.",next:"Move work here to plan your sprint.",now:"No current work.",history:"Completed work appears here."};
    const lists=steps.map(([key])=>rows(p,key));
    const filtered=lists.map(list=>matches(p,list));
    const nav=steps.map(([key,label],i)=>'<button data-work="lane" data-key="'+key+'" type="button" aria-pressed="'+((v.lane||initialLane(p))===key)+'">'+
      label+'<span>'+filtered[i].length+'</span></button>').join("");
    const columns=steps.map(([key,label],i)=>{
      const list=lists[i],shown=filtered[i];
      const cards=shown.map(x=>queueCard(p,x,key,list.indexOf(x))).join("");
      const start=key==="next"&&list.length&&can&&!ss.current?button("start",startLabel(p,list),"","link"):"";
      return '<section class="wk-lane" data-lane="'+key+'" aria-label="'+label+'"><a class="wk-lane-head" href="'+path(p.id,key)+'">'+
        '<span>'+label+'<b>'+(q?shown.length+" of "+list.length:list.length)+'</b>'+ico("chevron-right")+'</span>'+small(labels[key])+'</a>'+start+
        '<div class="wk-cards" data-stable="lane-'+key+'">'+(cards||'<div class="wk-blank">'+(q?"No matches":empty[key])+'</div>')+'</div></section>';
    });
    return '<section class="wk-board wk-visual"><div class="wk-queue-head"><h2>Work queue</h2>'+
      searchBox(query(p),"Find work, agent or issue #")+(can?button("add","Add work","","primary"):"")+'</div>'+
      '<div class="wk-jump" role="group" aria-label="Show a stage">'+nav+'</div>'+
      '<div class="wk-lanes" data-stable="queue-'+esc(p.id)+'">'+columns.join("")+'</div></section>';
  }
  function showLane(key){
    const row=$(".wk-lanes"),lane=row?.querySelector('[data-lane="'+key+'"]');
    if(!lane)return;
    row.scrollLeft=lane.offsetLeft;
    selectLane(row);
  }
  function selectLane(row){
    if(!P[route]||row.scrollWidth<=row.clientWidth)return;
    const lane=[...row.children].reduce((a,b)=>Math.abs(b.offsetLeft-row.scrollLeft)<Math.abs(a.offsetLeft-row.scrollLeft)?b:a);
    const key=lane.dataset.lane;
    view(P[route],"queue").lane=key;
    for(const b of document.querySelectorAll(".wk-jump button"))b.setAttribute("aria-pressed",String(b.dataset.key===key));
  }
  async function shift(p,x,to,version,before){
    const from=group(x);
    if(!pending[from]||!pending[to]||before===x.id)return;
    let ids=[x.id];
    if(from===to){
      ids=rows(p,from).map(row=>row.id).filter(id=>id!==x.id);
      ids.splice(before?ids.indexOf(before):ids.length,0,x.id);
    }
    await mutate(p,{action:"organize",stage:pending[from],target:pending[to],ids,before},version);
    toast(from===to?"Order saved.":"Moved to "+pending[to].toLowerCase()+".");
  }
  let drag;
  document.addEventListener("dragstart",e=>{
    const card=e.target.closest('.wk-card[draggable="true"]');
    if(!card||!P[route])return;
    drag={project:route,item:ops().plans[card.dataset.card],version:ops().plan_versions[route]};
    e.dataTransfer.effectAllowed="move";
    e.dataTransfer.setData("text/plain",card.dataset.card);
  });
  function clearDrop(){
    document.querySelectorAll(".wk-drop").forEach(el=>el.classList.remove("wk-drop"));
  }
  function dropTarget(e){
    const lane=e.target.closest(".wk-lane");
    if(!drag||route!==drag.project||!pending[lane?.dataset.lane])return;
    const cards=lane.querySelector(".wk-cards");
    const before=[...cards.querySelectorAll(".wk-card")].find(c=>{
      const rect=c.getBoundingClientRect();
      return c.dataset.card!==drag.item.id&&e.clientY<rect.top+rect.height/2;
    });
    return {cards,before,to:lane.dataset.lane};
  }
  document.addEventListener("dragover",e=>{
    if(!drag)return;
    clearDrop();
    const d=dropTarget(e);
    if(d){
      e.preventDefault();
      (d.before||d.cards).classList.add("wk-drop");
    }
  });
  document.addEventListener("dragend",()=>{drag=null;clearDrop();});
  document.addEventListener("drop",e=>{
    if(!drag)return;
    const d=dropTarget(e),source=drag;
    drag=null;clearDrop();
    if(!d)return;
    e.preventDefault();
    shift(P[route],source.item,d.to,source.version,d.before?.dataset.card).catch(err=>toast(err.message));
  });
  function tabs(p,tab){
    return '<div class="wk-tabs" role="navigation" aria-label="Work">'+link(path(p.id,"queue"),"Queue","wk-home")+Object.entries(scopes).map(([id,label])=>{
      const n=matches(p,rows(p,id)).length;
      return '<a href="'+path(p.id,id)+'" '+(id===tab?'aria-current="page"':'')+'>'+label+
        (query(p).trim()||n&&id!=="history"?'<span>'+n+'</span>':"")+'</a>';
    }).join("")+'</div>';
  }
  function header(p,tab,list){
    const ss=sprint(p),active=!!ss.current,can=p.status==="active",planned=rows(p,"next");
    const current=list.filter(x=>active&&x.sprint===ss.current);
    let title=scopes[tab],info="",tools="",secondary="";
    if(tab==="now"){
      title=active?"Sprint "+ss.number:list.length?"Current work":"No active sprint";
      const counts=new Map();
      for(const item of current)counts.set(status(item),(counts.get(status(item))||0)+1);
      const summary=[...counts].map(([k,n])=>n+" "+k.toLowerCase()).join(" · ");
      info=active?[summary||ss.display||ss.state,ss.started?"Started "+stamp(ss.started):""].filter(Boolean).join(" · "):
        list.length?"These assignments are running outside a sprint.":planned.length?planned.length+" planned for the next sprint. Review the list before starting.":"Plan the next sprint or save an idea for later.";
      if(active){
        tools+=op("sprintHistory","Sprint details",ss.current);
        secondary=ss.continuation?'<div class="wk-notice">'+esc(ss.continuation<0?"Continues while planned work remains.":"Additional sprints approved · "+ss.continuation)+
          op("stopAfter","Stop after this sprint",p.id)+'</div>':"";
      }else tools+=link(path(p.id,"next"),"Review plan");
    }else if(tab==="next"){
      title="Plan sprint "+((ss.number||0)+1);
      info=active?"Sprint "+ss.number+" is still open. Arrange the next sprint here.":leader(p)+" receives the work in this queue when you start the sprint.";
      if(active)tools+=link(path(p.id,"now"),"View sprint "+ss.number);
      else if(can&&list.length)tools+=button("start",startLabel(p,list),"","primary");
      const reminders=window.talk.sprintNotice(p.id);
      if(reminders)secondary='<div class="wk-notice">'+link("#"+p.id+"/deferred","Review saved reminders")+" · These are separate from the queue.</div>";
    }else if(tab==="backlog"){
      info="Saved for later. Move an item to Next sprint when you want to include it.";
      tools+=link(path(p.id,"next"),"View plan");
    }else{
      info="Past sprints, completed assignments and review records.";
      if(window.githubDesk.repoOf(p)?.toLowerCase()==="maestro")tools+=link("#"+p.id+"/issues/sprint","Source releases");
    }
    if(can&&tab!=="history")tools+=button("add","Add work","",tools.includes('class="primary"')?"":"primary");
    return '<div class="wk-heading"><div><h2>'+esc(title)+'</h2>'+small(info)+'</div><div class="wk-actions">'+tools+'</div></div>'+secondary;
  }
  function record(p,x,i,chosen,v,tab){
    const team=[...new Set(jobs(x).map(j=>A[j.agent]?.name).filter(Boolean))];
    const meta=[x.source_issue?"#"+x.source_issue:"",tab==="now"?status(x):"",...(team.length?team:[leader(p)]),stamp(x.ended||x.created)].filter(Boolean);
    const content=(pending[tab]?'<span class="wk-pos">'+(i+1)+'</span>':"")+
      '<span class="wk-subject"><b>'+esc(titleOf(x))+'</b>'+small(meta.join(" · "))+'</span>';
    if(v.selecting)return '<label class="wk-record"><input type="checkbox" data-pick="'+esc(x.id)+'" '+(v.picks.has(x.id)?"checked":"")+'>'+content+'</label>';
    return '<a class="wk-record" data-stable="'+esc(x.id)+'" href="'+url(x)+'" '+(chosen===x?'aria-current="true"':'')+'>'+content+ico("chevron-right")+'</a>';
  }
  function listPane(p,tab,list,shown,chosen,v){
    const plan=!!pending[tab]&&p.status==="active";
    const tools='<div class="wk-controls">'+searchBox(query(p),"Find work, agent or issue #")+
      (plan?button("multi",v.selecting?"Cancel":"Select","","link"):"")+'</div>';
    const allShown=shown.length&&shown.every(x=>v.picks.has(x.id));
    const multiple=v.selecting?'<div class="wk-bulk">'+button("all",allShown?"Clear visible":"Select visible","","link")+small(v.picks.size+" selected")+
      (v.picks.size?button("transfer",tab==="next"?"To backlog":"To next sprint","","primary"):"")+'</div>':"";
    let previous="";
    const ss=sprint(p);
    const body=shown.map(x=>{
      const section=tab==="now"&&ss.current&&x.sprint!==ss.current?"Outside this sprint":"";
      const divider=section&&section!==previous?'<h4>'+section+'</h4>':"";
      previous=section;
      return divider+record(p,x,list.indexOf(x),chosen,v,tab);
    }).join("");
    const summary=query(p).trim()?'<small class="wk-matches" role="status">'+shown.length+' of '+list.length+' matching</small>':"";
    return '<section class="wk-list">'+tools+summary+multiple+'<div class="wk-scroll">'+
      (body||'<p class="wk-empty">No matches. Try another title, issue number or agent.</p>')+'</div></section>';
  }
  function references(p,x){
    const room=roomOf(x),links=[];
    if(room&&room.startsWith("channel."+p.id+".")&&!state.talk.trash?.[room]){
      const ask=workspaceUX.decision(p,room).find(q=>q.assignment===x.id);
      const dest=ask?room.replace("channel.","").replace(".","/conversation/")+"/focus/"+ask.message:workspaceUX.routeFor(room);
      links.push(link("#"+dest,ask?"Answer "+leader(p):"Open conversation"));
    }else if(!room&&p.status!=="archived")links.push(link("#"+p.id,"Project chat"));
    if(x.source_issue){
      const same=x.source_repo==="jmiedreich-ux/"+window.githubDesk.repoOf(p)?.toLowerCase();
      links.push(link(same?"#"+p.id+"/issues/issue/"+x.source_issue:"https://github.com/"+x.source_repo+"/issues/"+x.source_issue,"GitHub #"+x.source_issue)+(same?window.githubDesk.workStatus(x):""));
    }
    return links.length?'<div class="wk-refs">'+links.join("")+'</div>':"";
  }
  function detail(p,x,tab,list){
    if(!x)return "";
    const planning=!!pending[tab],active=p.status==="active",index=list.indexOf(x);
    const toolbar=planning&&active?'<div class="wk-actions wk-direct">'+
      button("transfer",tab==="next"?"Move to backlog":"Add to next sprint",x.id,tab==="next"?"":"primary")+
      button("begin","Start now",x.id)+button("revise","Edit",x.id,"link")+'</div>':"";
    const order=planning&&active&&list.length>1?'<div class="wk-order">'+
      (index>1?button("top","Move to top",x.id,"link"):"")+(index?button("up","Move up",x.id,"link"):"")+
      (index<list.length-1?button("down","Move down",x.id,"link"):"")+'</div>':"";
    const files=x.paths?.length?'<p class="wk-files">Can edit · '+esc(x.paths.join(", "))+'</p>':
      active&&p.repo&&["Next sprint","Backlog","Reviewing","Active","Attention"].includes(x.state)?
      '<div class="wk-access">'+small("Read-only assignment")+op("scope","Allow file changes",x.id)+'</div>':"";
    const tasks=jobs(x).reverse(),live=tasks.filter(j=>["queued","running"].includes(j.state));
    const stopped=tab==="now"&&!live.length&&tasks[0]?.state==="attention";
    const outcome=planning?"":x.reason||x.receipt;
    const note=stopped?"Last attempt stopped":x.reason?"What happened":"Outcome";
    const historyLink=tasks.length?op("assignmentHistory","Execution history",x.id,"link"):"";
    const context=stopped||outcome?'<div class="wk-result'+(stopped?" wk-stopped":"")+'"><h4>'+note+'</h4>'+
      (outcome?(stopped&&outcome.length<60?small("Recorded detail · "+outcome):window.maestroSettings.prose(outcome)):"")+
      (stopped?small("The assignment is still "+status(x).toLowerCase()+". Open the conversation to follow up with "+leader(p)+".")+historyLink:"")+'</div>':"";
    const activity=live.length&&tab==="now"?'<h4>Working and queued</h4>'+live.map(j=>'<p>'+esc(A[j.agent]?.name+" · "+j.state)+small(j.task)+'</p>').join(""):"";
    const taskRows=tasks.map(j=>'<div class="wk-task"><b>'+esc((A[j.agent]?.name||"Team")+" · "+(j.state==="attention"?"Stopped":j.state))+'</b>'+small(j.task)+
      small([j.engine?.model,j.engine?.level,j.artifact?.commit?.slice(0,10)].filter(Boolean).join(" · "))+
      (active&&tab==="now"&&!j.planning&&["queued","attention"].includes(j.state)?op("delegate","Task settings",j.id):"")+'</div>').join("");
    return '<article class="wk-detail" data-stable="'+esc(x.id)+'"><div class="wk-detail-top">'+
      (tab==="now"&&list.length===1&&!query(p).trim()?"":link(path(p.id,tab),"‹ Back to list","wk-back"))+(planning?small("Position "+(index+1)+" of "+list.length):badge(x))+small("Leader · "+leader(p))+'</div>'+toolbar+
      references(p,x)+(tab==="now"?context:"")+'<h4>Objective</h4>'+window.maestroSettings.prose(objective(x))+order+
      (x.route?.model?small("Temporary model · "+x.route.model):"")+(tab==="history"?context:"")+activity+
      '<div class="wk-actions">'+(stopped?"":historyLink)+
      (active&&x.state==="Attention"?button("resume","Resume with "+leader(p),x.id,"primary"):"")+'</div>'+
      (x.issue_reference?.text?'<details class="wk-extra" data-stable="github-'+x.id+'"><summary>GitHub description and comments · '+esc(stamp(Date.parse(x.issue_reference.updated)/1000))+'</summary><div class="gh-reference">'+esc(x.issue_reference.text)+'</div></details>':"")+
      files+window.workforceOps.evidence(p,x)+
      (tasks.length?'<details class="wk-extra" data-stable="tasks-'+x.id+'"><summary>Task records · '+tasks.length+'</summary>'+taskRows+'</details>':"")+'</article>';
  }
  function archive(p){
    const ss=sprint(p),log=ss.history||[],older=J.filter(j=>j.project===p.id&&!j.assignment);
    const reviews=ops().reviews.filter(v=>v.project===p.id).reverse();
    return (log.length?'<section class="wk-archive"><h3>Sprints</h3>'+log.map((v,i)=>
      '<div class="wk-past"><div><b>Sprint '+(v.number||i+1)+'</b>'+small([stamp(v.at),v.count+" completed",v.limitations?.length?"With limitations":""].filter(Boolean).join(" · "))+
      '</div>'+op("sprintHistory","View results",v.id)+'</div>').reverse().join("")+'</section>':"")+
      (reviews.length?'<details class="wk-extra" data-stable="reviews"><summary>Independent reviews · '+reviews.length+'</summary>'+
        reviews.map(v=>op("reviewHistory",v.kind+" · "+stamp(v.at)+" · "+v.status,v.id)).join("")+'</details>':"")+
      (older.length?'<details class="wk-extra" data-stable="older"><summary>Earlier tasks · '+older.length+'</summary>'+jobRows(older)+'</details>':"");
  }
  function board(p){
    const id=location.hash.split("/")[3],selected=plans(p).find(x=>x.id===id);
    const tab=scope();
    if(tab==="queue")return queue(p);
    const list=rows(p,tab),v=view(p,tab);
    for(const key of v.picks)if(!list.some(x=>x.id===key))v.picks.delete(key);
    if(selected&&!matches(p,[selected]).length)search(p,"");
    const shown=matches(p,list);
    const chosen=selected&&shown.includes(selected)?selected:shown[0];
    const single=tab==="now"&&list.length===1&&!query(p).trim();
    const mobile=!!selected&&!v.selecting&&!single;
    const none={now:"No assignments in progress.",next:"The queue is empty. Add work here or choose items from the backlog.",
      backlog:"No unscheduled work. Save an idea here when you want to revisit it.",history:"No completed assignments yet."};
    const prompt=tab==="next"?link(path(p.id,"backlog"),"Browse backlog"):tab==="now"?link("#"+p.id,"Open conversation"):"";
    const panel=single?'<div class="wk-single">'+detail(p,list[0],tab,list)+'</div>':list.length||query(p).trim()?'<div class="wk-split'+(!chosen||v.selecting?" wk-only":"")+'">'+listPane(p,tab,list,shown,chosen,v)+
      (!v.selecting?detail(p,chosen,tab,list):"")+'</div>':'<div class="wk-empty">'+esc(none[tab])+prompt+'</div>';
    return '<section class="wk-board'+(mobile?" wk-focus":"")+'">'+tabs(p,tab)+header(p,tab,list)+
      (tab==="history"?archive(p):"")+panel+'</section>';
  }
  async function mutate(p,data,version){
    const form=modal.querySelector(".wk-confirm");
    const result=await window.maestroNetwork.request("POST","operations",{...data,project:p.id,plan_version:version});
    await refresh(true);
    if(form?.isConnected&&modal.open)modal.close();
    return result;
  }
  function reviewSprint(p,list,version){
    const ss=sprint(p);
    if(!list.length||ss.current)return toast("Review the current sprint first.");
    const total=list.length===1?"one assignment":list.length+" assignments";
    const body='<div class="wk-confirm"><p>'+esc(leader(p))+' will receive '+total+'. The backlog stays put.</p><ol>'+
      list.map(x=>'<li>'+esc(objective(x))+(x.source_issue?small("GitHub #"+x.source_issue):"")+'</li>').join("")+'</ol>'+
      select("count","After this sprint",[{id:"1",name:"Stop and report"},{id:"2",name:"Continue for one more sprint"},{id:"-1",name:"Continue while work is planned"}],"1")+
      (p.repo?check("publish","Publish verified changes to a new sprint branch","yes",false):"")+'</div>';
    show("Start sprint "+((ss.number||0)+1)+"?",body,"Start sprint",async d=>{
      await mutate(p,{action:"start",count:Number(d.count),publish:!!d.publish},version);
      location.hash=path(p.id,"now");
    });
  }
  async function command(cmd,id,p){
    if(cmd==="more"){
      show(esc(p.name),'<div class="wk-menu">'+$("#wk-more").innerHTML+'</div>');
      modal.querySelectorAll(".wk-menu a,.wk-menu button").forEach(a=>a.onclick=()=>modal.close());
      return;
    }
    const tab=scope(),v=view(p,tab),list=rows(p,tab);
    const version=ops().plan_versions[p.id],x=tab==="queue"?plans(p).find(row=>row.id===id):list.find(row=>row.id===id),ss=sprint(p);
    if(cmd==="lane")return showLane(id);
    if(cmd==="shift"&&x)return shift(p,x,group(x)==="backlog"?"next":"backlog",version);
    if(cmd==="add"){
      const compact=tab==="queue"&&document.querySelector(".wk-jump")?.getClientRects().length;
      const stage=tab==="queue"?(compact?v.lane||initialLane(p):"backlog"):tab;
      // Opening a form should never imply approval to start work immediately.
      return window.workforceOps.planForm(p,null,stage==="next"||stage==="now"?"Next sprint":"Backlog");
    }
    if(cmd==="start")return reviewSprint(p,rows(p,"next"),version);
    if(cmd==="multi"){v.selecting=!v.selecting;v.picks.clear();return paint();}
    if(cmd==="all"){
      const visible=matches(p,list);
      const all=visible.every(x=>v.picks.has(x.id));
      visible.forEach(x=>all?v.picks.delete(x.id):v.picks.add(x.id));
      return paint();
    }
    if(id&&!x)throw Error("This work moved. Reopen the list.");
    if(cmd==="resume"){
      return show("Resume assignment",'<div class="wk-confirm"><p>'+esc(titleOf(x))+'</p>'+small("Send the objective back to "+leader(p)+" in the project conversation.")+'</div>',"Resume",()=>mutate(p,{action:"extend",id},version));
    }
    if(!pending[tab])return;
    if(cmd==="revise"){
      return show("Edit planned work",'<div class="wk-confirm">'+field("task","Objective",objective(x),true)+small("This changes only the planned assignment. Original messages and GitHub issues stay unchanged.")+'</div>',"Save changes",async d=>{
        await mutate(p,{action:"revise",id,task:d.task},version);
        toast("Objective updated.");
      },{project:p.id});
    }
    if(cmd==="begin"){
      return show(ss.current?"Add to this sprint?":"Start one assignment?",'<div class="wk-confirm"><p>'+esc(x.task)+'</p>'+
        small("Send this work to "+leader(p)+" now. Other planned work stays in place.")+'</div>',"Start now",async()=>{
          await mutate(p,{action:"move",id,when:"Now"},version);
          location.hash=path(p.id,"now",id);
        });
    }
    if(cmd==="transfer"){
      const ids=id?[id]:[...v.picks];
      const dest=tab==="next"?"backlog":"next";
      if(!ids.length)return;
      await mutate(p,{action:"organize",stage:pending[tab],target:pending[dest],ids},version);
      v.picks.clear();v.selecting=false;
      if(location.hash.split("/")[2]===tab&&route===p.id){location.hash=path(p.id,tab);paint();}
      toast((ids.length===1?"Moved one item":"Moved "+ids.length+" items")+" to "+pending[dest].toLowerCase()+".");
      return;
    }
    if(["top","up","down"].includes(cmd)){
      const ids=list.map(x=>x.id),i=ids.indexOf(id);
      ids.splice(i,1);ids.splice(cmd==="top"?0:i+(cmd==="up"?-1:1),0,id);
      await mutate(p,{action:"organize",stage:pending[tab],target:pending[tab],ids},version);
      if(route===p.id&&scope()===tab)location.hash=url(x);
    }
  }
  document.addEventListener("input",e=>{
    if(!e.target.matches(".wk-board [data-work-filter]"))return;
    const p=P[route],tab=scope();
    search(p,e.target.value);
    if(location.hash.split("/")[3]){
      const start=e.target.selectionStart;
      history.replaceState(null,"",path(p.id,tab));
      paint();
      const input=$(".wk-list input[type=search]");
      input?.focus({preventScroll:true});input?.setSelectionRange(start,start);
    }else paint();
  });
  document.addEventListener("change",e=>{
    if(!e.target.matches("[data-pick]"))return;
    const v=view(P[route],scope()),key=e.target.dataset.pick;
    if(e.target.checked)v.picks.add(key);else v.picks.delete(key);
    paint();
  });
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-work]");
    const project=b?.dataset.work==="more"?P[b.dataset.project]:P[route];
    if(!b||!project)return;
    b.disabled=true;
    try{await command(b.dataset.work,b.dataset.key,project);}
    catch(err){toast(err.message);}
    finally{b.disabled=false;}
  });
  document.addEventListener("scroll",e=>{
    if(e.target.matches?.(".wk-scroll")&&P[route])view(P[route],scope()).offset=e.target.scrollTop;
    if(e.target.matches?.(".wk-lanes"))selectLane(e.target);
    if(e.target.matches?.(".wk-cards")&&P[route]){
      const q=view(P[route],"queue");
      (q.tops??={})[e.target.parentNode.dataset.lane]=e.target.scrollTop;
    }
  },true);
  function restore(){
    const el=$(".wk-scroll");
    if(el&&P[route])el.scrollTop=view(P[route],scope()).offset;
    if($(".wk-lanes")&&P[route]){
      const q=view(P[route],"queue");
      showLane(q.lane||initialLane(P[route]));
      document.querySelectorAll(".wk-cards").forEach(c=>c.scrollTop=q.tops?.[c.parentNode.dataset.lane]||0);
    }
  }
  return {board,lifecycle,navigation,url,linkedIssue,objective,searchBox,restore};
})();
