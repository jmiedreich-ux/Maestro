window.workforceOps=(()=>{
  const ops=()=>state.operations||{};
  const api=(d,path="operations")=>window.maestroNetwork.request("POST",path,d);
  const call=async d=>{const result=await api(d);if(modal.open)modal.close();await refresh(true);return result;};
  const button=(op,title,id="",cls="")=>'<button type="button" class="'+cls+'" data-ops="'+op+'" data-id="'+esc(id)+'">'+esc(title)+'</button>';
  const date=t=>t?new Date(t*1000).toLocaleString():"Pending";
  const name=i=>A[i]?.name||state.specialists?.find(a=>a.id===i)?.name||"Unassigned";
  const values=o=>Object.values(o||{});
  const summary=(label,body)=>'<details class="op-fold"><summary>'+esc(label)+'</summary>'+body+'</details>';
  const lines=items=>items.map(x=>'<div class="op-line">'+x+'</div>').join("");
  const note=t=>'<small>'+esc(t)+'</small>';
  const text=t=>'<p class="op-text">'+esc(t||"")+'</p>';
  const choices=p=>p.team.map(a=>A[a]).filter(a=>a?.enabled&&a.runtime!=="Host inventory");
  const timerNames={minutes:"Minutes per work session",projects:"Projects per agent",parallel:"Workers per assignment",assignments:"Concurrent assignments"};
  const number=(k,label,value,max,min=0)=>'<label>'+esc(label)+'<input type="number" required min="'+min+'" '+(max?'max="'+max+'"':'')+' value="'+value+'" name="'+k+'"></label>';
  const config=pid=>({...ops().defaults,...ops().policies?.[""],...ops().policies?.[pid]});
  function policy(pid){
    const cfg=config(pid),rev=ops().revision;
    const models=new Set();
    values(A).filter(a=>(a.local||a.host_id)&&(!pid||P[pid].team.includes(a.id))).forEach(a=>values(a.control?.catalog).forEach(c=>Object.keys(c.models).forEach(m=>models.add(m))));
    show(pid?"Project execution limits":"Execution limits",note(pid?P[pid].name+" · Overrides workspace defaults":"Workspace defaults · New runs and tasks")+
      note("Zero means no additional limit. Each agent also has a project capacity in its profile.")+
      '<div class="op-inputs">'+Object.entries(timerNames).map(([k,v])=>number(k,v,cfg[k])).join("")+'</div>'+
      summary("Dynamic model routing",check("routing","Permit task-only overrides","yes",cfg.routing)+check("escalate","Permit provider changes","yes",cfg.escalate)+check("prefer_local","Prefer a local route when suitable","yes",cfg.prefer_local)+
        select("effort","Maximum override effort",["low","medium","high","xhigh","max"],cfg.effort)+
        note("Select permitted overrides. Each host must also report the model. The permanent runtime is unchanged. Cloud calls may be billed.")+
        [...models].map(m=>check("allowed",m,m,cfg.allowed.includes(m))).join(""))+
      (pid?check("inherit","Return to workspace defaults","yes",false):""),"Save",async(d,f)=>{
        const settings=Object.fromEntries(Object.keys(timerNames).map(k=>[k,Number(d[k])]));
        Object.assign(settings,{routing:!!d.routing,prefer_local:!!d.prefer_local,escalate:!!d.escalate,effort:d.effort,allowed:[...cfg.allowed.filter(m=>!models.has(m)),...f.getAll("allowed")]});
        await call({action:"policy",project:pid,version:rev,settings:d.inherit?{}:settings});
      });
  }
  async function documents(key="System"){
    const doc=await api({key},"operations/document");
    const readOnly=key==="Effective",system=key==="System";
    const choices=select("document","Document",Object.entries(doc.names).map(([id,name])=>({id,name})),key);
    const fence=String.fromCharCode(96).repeat(3);
    const cfg=system?JSON.parse(doc.body.split(fence)[1].slice(5)):null;
    const titles={schedule:"Queue new work",defer:"Move existing work",begin:"Begin work",resume:"Resume work",relay:"Pass instructions to a session",start_sprint:"Start the next sprint",close:"Close a conversation"};
    const list=(items,k)=>Object.entries(items).map(([id,name])=>check(k,name,id,cfg[k].includes(id))).join("");
    const controls=system?'<div id="rules-controls"><h3>Leader actions</h3>'+note("Available in a project conversation with the Captain.")+
      '<div class="rules-checks">'+list(Object.fromEntries(doc.actions.map(id=>[id,titles[id]])),"leader_actions")+'</div>'+
      '<h3>Read-only projects</h3>'+note("Checked projects have no source write access. Other projects still require approved paths.")+list(doc.projects,"read_only_projects")+
      '<h3>Assignments and reviews</h3><div class="op-inputs">'+number("review_seconds","Specialist review timeout · seconds",cfg.review_seconds,null,1)+number("assignments_per_project","Assignments per project",cfg.assignments_per_project)+'</div>'+
      check("automatic_ownership","Sync recorded architecture owners","yes",cfg.automatic_ownership)+
      field("advisory_roles","Advisory roles, one per line",cfg.advisory_roles.join("\n"),true,true)+'</div>':"";
    const tools=readOnly?"":'<div class="actions rules-tabs">'+(system?'<button type="button" data-tab="controls">Controls</button>':'')+
      '<button type="button" data-tab="preview">Preview</button><button type="button" data-tab="edit">Markdown</button></div>';
    let area,view=system?"controls":"preview";
    function source(){
      if(view!=="controls")return area.value;
      const f=new FormData(modal.querySelector("form"));
      const next={...cfg};
      for(const [k,v] of Object.entries(cfg)){
        if(k==="advisory_roles")next[k]=String(f.get(k)).split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
        else if(Array.isArray(v)){
          const selected=f.getAll(k);
          next[k]=[...v.filter(id=>selected.includes(id)),...selected.filter(id=>!v.includes(id))];
        }
        else if(typeof v==="boolean")next[k]=f.has(k);
        else next[k]=Number(f.get(k));
      }
      const pieces=area.value.split(fence);
      if(JSON.stringify(JSON.parse(pieces[1].slice(5)))===JSON.stringify(next))return area.value;
      pieces[1]="json\n"+JSON.stringify(next,null,2)+"\n";
      return pieces.join(fence);
    }
    show("Rules & Markdown",'<div class="rules-editor">'+choices+tools+controls+
      '<div class="sr-body" id="rules-view"></div><div id="rules-body">'+field("markdown","Markdown file",doc.body,true,true)+'</div>'+
      '<small>'+esc(doc.path)+'</small></div>',readOnly?"":"Save file",async()=>{
        const saved=await api({action:"save_document",key,version:doc.version,body:source()});
        if(saved.key!==key)throw Error("Save not confirmed.");
        modal.close();toast("Saved to "+saved.path.split("/").pop());await refresh(true);
      });
    area=modal.querySelector("[name=markdown]");
    const preview=modal.querySelector("#rules-view"),panel=modal.querySelector("#rules-controls");
    function open(tab){
      if(view==="controls"&&tab!=="controls")area.value=source();
      if(tab==="controls"&&view!=="controls"){
        let next;
        try{next=JSON.parse(area.value.split(fence)[1].slice(5));if(Object.keys(cfg).some(k=>typeof next[k]!==typeof cfg[k]))throw Error();}
        catch{toast("Check the JSON settings block first.");return;}
        for(const [k,v] of Object.entries(cfg))for(const el of panel.querySelectorAll('[name="'+k+'"]')){
          if(el.type==="checkbox")el.checked=Array.isArray(v)?next[k].includes(el.value):next[k];
          else el.value=Array.isArray(v)?next[k].join("\n"):next[k];
        }
      }
      view=tab;
      preview.hidden=tab!=="preview";
      if(!preview.hidden)preview.innerHTML=window.talk.formatted(area.value);
      area.parentElement.parentElement.hidden=tab!=="edit";
      if(panel){panel.hidden=tab!=="controls";panel.querySelectorAll("input,textarea").forEach(el=>el.disabled=panel.hidden);}
      modal.querySelectorAll("[data-tab]").forEach(el=>el.setAttribute("aria-pressed",String(el.dataset.tab===view)));
      if(tab==="edit")area.focus({preventScroll:true});
    }
    modal.querySelectorAll("[data-tab]").forEach(el=>el.onclick=()=>open(el.dataset.tab));
    modal.querySelector("[name=document]").onchange=async e=>{
      const next=e.target.value;e.target.value=key;
      if(source()!==doc.body&&!confirm("Discard unsaved changes to this file?"))return;
      try{await documents(next);}catch(err){toast(err.message);}
    };
    open(view);
  }
  function operations(){
    const services=ops().services;
    if(services?.health){
      const checks=Object.entries(services.health), failed=checks.filter(([,ok])=>!ok);
      const ready=checks.length>0&&!failed.length;
      const detail=lines(checks.map(([label,ok])=>esc(label)+" · "+(ok?"Running":"Needs attention")))+
        (!services.library_enabled?note("Library reviews and skill tests are off on this server."):"")+
        note("Last verified backup · "+date(services.last_backup))+
        note("Last scheduled context check · "+date(services.last_audit));
      return panel("Server operations",'<div class="pad op-box">'+
        '<div class="op-row"><b>Workforce Server '+esc(ops().version)+'</b>'+pill(ready?"Running":"Check services",ready?"good":"warn")+'</div>'+
        (ready?"":text(failed.map(([label])=>label).join(", ")||"Waiting for service status"))+
        '<div class="actions">'+button("backup","Back up now")+button("documents","Rules & Markdown")+'</div>'+
        summary("Service status",detail)+'</div>');
    }
    const o=ops(),ready=Object.values(o.health||{}).every(Boolean)&&o.last&&!o.error;
    const detail=lines(Object.entries(o.health||{}).map(([k,v])=>esc(k)+" · "+(v?"Running":"Stopped")))+
      note("Last scheduler check · "+date(o.last))+
      text(Object.entries(o.pools||{}).map(([k,v])=>k+" "+v).join(" · "))+
      note("Pending events · "+(Object.entries(o.queue||{}).map(([k,v])=>k+" "+v).join(", ")||"None"));
    return panel("Server operations",'<div class="pad op-box">'+
      '<div class="op-row"><b>Workforce Server '+esc(o.version)+'</b>'+pill(o.paused?"Paused":ready?"Running":"Check services",ready&&!o.paused?"good":"warn")+'</div>'+
      '<div class="actions">'+button("pause",o.paused?"Resume dispatch":"Pause dispatch")+button("policy","Execution limits")+button("schedule","Schedule")+button("documents","Rules & Markdown")+'</div>'+
      summary("Workers and timers",detail+lines(Object.entries(o.timers||{}).map(([n,v])=>esc(n+" · "+date(v))))+button("backup","Back up now"))+
      summary("Recent operations",lines((o.events||[]).map(x=>'<b>'+esc(x.kind)+'</b> · '+esc(x.detail)+note(date(x.at))))||note("No events yet"))+'</div>');
  }
  function context(a,projects){
    const audit=ops().audit?.[a.id];
    const choices=[{id:"all",name:"Workspace"},...projects];
    const saved=window.workforceScope?.[a.id]||{};
    const html='<div class="pad op-box">'+select("opProject","Context scope",choices,choices.some(v=>v.id===saved.project)?saved.project:"all")+'<div id="op-scope"></div><div id="op-preview" aria-live="polite">Reading context…</div>'+
      '<div class="actions">'+button("verify","Verify context",a.id)+
      (a.runtime==="Host inventory"?"":'<button type="button" data-trial="'+esc(a.id)+'" data-understand="yes">Verify understanding</button>')+
      '</div>'+note("Verification checks the configured sources. Verify understanding opens a private model test.")+'</div>';
    setTimeout(()=>{
      const el=document.querySelector("[name=opProject]"),target=$("#op-preview");
      if(!el||!target||location.hash.split("/")[1]!==a.id)return;
      target.turn??=0;
      async function render(){
        const n=++target.turn;
        window.workforceScope??={};
        window.workforceScope[a.id]={project:el.value,room:$("#op-scope select")?.value};
        try{
          const d=await api({agent:a.id,project:el.value==="all"?"":el.value,room:$("#op-scope select")?.value==="none"?"":$("#op-scope select")?.value||""},"operations/context");
          if(!target.isConnected||n!==target.turn)return;
          const l=d.layers;
          const preview='<div class="op-row"><b>'+esc(l.role)+'</b>'+note("Handbook "+l.version)+'</div>'+
          (audit?.version===l.version?note("Checked "+date(audit.at)+" · "+(audit.warnings.join(" · ")||"Configured sources found")):note("Verification pending"))+
          (d.decisions?.length?summary("Pending decision groups",lines(d.decisions.map(g=>note(g.conflict?"Conflicting outcomes · review before use":"Pending review")+g.items.map(i=>'<a href="#library/'+esc(i.id)+'">'+esc(i.outcome+" · "+i.status+" · "+date(i.at))+'</a>').join("<br>")))):"")+
          (a.mcl?text("Reports to the Director of Engineering Excellence"):"")+
          summary("Agent files",Object.entries(l.files||{}).map(([k,v])=>summary(k,text(v||"Empty"))).join(""))+
          summary("Role handbook",text(l.duties))+summary("Workspace and Captain guidance",text(l.workspace)+text(l.handbook))+
          summary("Runtime and skills",text(l.identity.runtime)+text(l.identity.skills)+lines(l.guides.map(g=>esc(g.name+" · v"+g.version))))+
          (l.project?summary("Project and ownership",text(l.project.goal)+text(l.project.rules)+note("Leader · "+l.project.lead)+lines(l.ownership.map(x=>esc(x.paths.join(", ")))) )+summary("Execution limits",lines(Object.keys(timerNames).map(k=>esc(timerNames[k]+" · "+l.limits[k])))):"")+
          (l.conversation?summary("Conversation",text(l.conversation.objective)+lines([...l.conversation.decisions,...l.conversation.open].map(v=>esc(v.speaker+" · "+v.text)))+lines(l.conversation.work.map(v=>esc(v.objective+" · "+v.state)))):"")+
          (d.last?summary("Last dispatch · "+d.last.kind,note(date(d.last.at)+" · "+d.last.digest)+text(d.last.sections.join(" · "))):note("No recorded model dispatch since this update."));
          window.livePatch(target,preview);
        }catch(e){if(n===target.turn&&!target.firstElementChild)target.textContent=e.message;}
      }
      el.onchange=()=>{
        const rooms=Object.entries(state.talk.topics||{}).filter(([,v])=>v.project===el.value).map(([id,v])=>({id,name:v.title}));
        const scope=$("#op-scope");
        if(scope.dataset.project!==el.value){
          scope.replaceChildren();
          scope.dataset.project=el.value;
        }
        window.livePatch(scope,rooms.length?select("opRoom","Conversation",[{id:"none",name:"Project only"},...rooms],rooms.some(v=>v.id===saved.room)?saved.room:"none"):"");
        if($("#op-scope select"))$("#op-scope select").onchange=render;
        render();
      };
      el.onchange();
    },0);
    return panel("Context",html);
  }
  function board(p){
    const o=ops(),list=values(o.plans).filter(x=>x.project===p.id),ss=o.sprints?.[p.id]||{};
    const decision=x=>{
      const c=x.case,d=c?.judgment;
      if(!d)return "";
      return summary("Engineering judgment",text((d.labels.join(" · ")||"Unclassified"))+
        note("First assessment · "+(c.first?.choice||"Unclassified")+" → Final · "+d.choice)+text(d.title)+
        (d.revisit?text("Revisit · "+d.revisit):"")+note(c.issue_status||"")+
        (c.evaluation?text(c.evaluation.status+" · "+c.evaluation.note):"")+button("evaluation","Evaluate recommendation",x.id)+
        (c.record?'<p><a href="#library/'+esc(c.record)+'">Decision record</a></p>':"")+
        (c.issue_status==="Draft available"?button("draftIssue","Review issue draft",x.id):""));
    };
    const rows=items=>items.map(x=>'<details class="op-fold" data-stable="'+esc(x.id)+'"><summary>'+esc(x.task.slice(0,110))+' '+note((x.disposition==="LIMITED"?"Completed with limitations":x.state)+" · "+name(x.agent))+'</summary>'+
      text(x.task)+(x.jobs.length?button("assignmentHistory","Execution history",x.id):"")+(x.criteria?summary("Purpose and acceptance criteria",note(name(x.criteria.leader)+" · "+date(x.criteria.at))+text(x.criteria.purpose)+"<b>Required</b>"+text(x.criteria.required)+"<b>Limitations and blockers</b>"+text(x.criteria.limitations)):x.planning_job?note("Awaiting Leader plan"):"")+(x.limitations?.length?summary("Documented limitations",x.limitations.map(text).join("")):"")+decision(x)+(x.case?note("Leader assessment · "+(x.case.outcome||x.case.phase)+" · Server status · "+x.effective):"")+text(x.reason||x.receipt)+note(x.jobs.length+" tasks · "+x.cycles+" corrections · "+x.calls+" cloud task calls")+
      (x.dependency?text("Linked evidence · "+x.dependency.status+" · "+x.dependency.job)+note(x.dependency.why):"")+
      (x.staffing_note?summary("Staffing recommendation",text(x.staffing_note.Staffing)+text(x.staffing_note.Impact)):"")+
      (x.usage_counts?summary("Evidence and usage",note(x.usage_counts.reviews+" related checks including sprint reviews · "+x.usage_counts.cloud+" cloud · "+x.usage_counts.failed+" failed · "+x.usage_counts.retries+" retried")+lines(Object.values(x.manifests||{}).map(m=>esc(m.job+" / "+m.attempt+" · "+m.runtime+" · "+m.requested_model+" · "+m.requested_effort)+note("Reported model · "+m.resolved+" · CLI "+(m.cli||"unknown")+" · handbook "+m.version)+note(m.history.length+" prior attempts · "+m.omitted+" older omitted · "+m.digest)+note(m.missing.join(" · "))))):"")+
      (x.paths.length?text("Write scope · "+x.paths.join(", ")):p.repo&&["Active","Next sprint","Backlog","Attention","Reviewing"].includes(x.state)?button("scope","Approve write paths",x.id):note("Read-only"))+
      ((x.room||x.origin_room)&&!state.talk.trash?.[x.room||x.origin_room]?'<p><a href="#'+p.id+((x.room||x.origin_room).endsWith(".general")?"":"/conversation/"+esc((x.room||x.origin_room).split(".")[2]))+'">Open conversation</a></p>':"")+
      (["Next sprint","Backlog"].includes(x.state)?'<div class="actions">'+["Now","Next sprint","Backlog"].filter(w=>w!==x.state).map(w=>button("move",w==="Now"?"Start now":w,x.id)).join("")+'</div>':"")+
      lines(x.jobs.map(i=>state.jobs[i]).filter(Boolean).map(j=>esc(name(j.agent)+" · "+j.state+" · "+j.task.slice(0,90))+note([j.engine?.model,j.engine?.level,j.artifact?.commit?.slice(0,10)].filter(Boolean).join(" · "))+
        (!j.planning&&["queued","attention"].includes(j.state)?button("delegate","Task settings",j.id):"")))+
      (x.state==="Attention"?button("extend","Resume with Leader",x.id):"")+'</details>').join("");
    const sections=[["Current work",list.filter(x=>x.jobs.length&&!["Completed","Backlog","Next sprint"].includes(x.state))],["Next sprint",list.filter(x=>x.state==="Next sprint")],["Backlog",list.filter(x=>x.state==="Backlog")]];
    const owners=Object.entries(o.owners?.[p.id]||{});
    return panel(ss.current?"Sprint "+ss.number+" · "+(ss.display||ss.state):"Work",'<div class="pad op-box">'+
      '<div class="actions">'+(ss.current?button("stopAfter","Stop after sprint",p.id):sections[1][1].length?button("start","Start next sprint",p.id,"primary"):"")+button("plan","Plan work",p.id)+button("policy","Limits",p.id)+'</div>'+
      summary("Team capacity",lines((o.staffing?.[p.id]||[]).map(a=>esc(a.name+" · "+(!a.ready?"Offline or unavailable":a.capacity==="full"?"Queue full":a.capacity==="waiting"?"Committed":"Available"))+note(a.running+" running · "+a.queued+" queued · "+a.other_running+" active elsewhere"))))+
      sections.map(([label,v])=>'<h3>'+label+' · '+v.length+'</h3>'+(rows(v)||note("No assignments"))).join("")+
      ((ss.current||ss.history?.length)?summary("Sprint history",lines([...(ss.current?[button("sprintHistory","Sprint "+ss.number+" · "+(ss.display||ss.state),ss.current)]:[]),...(ss.history||[]).map((v,i)=>button("sprintHistory","Sprint "+(i+1)+" · "+date(v.at),v.id)).reverse()])):"")+
      ((o.reviews||[]).some(v=>v.project===p.id)?summary("Independent reviews",lines(o.reviews.filter(v=>v.project===p.id).reverse().map(v=>button("reviewHistory",v.kind+" · "+date(v.at),v.id)))):"")+
      summary("Completed",rows(list.filter(x=>x.state==="Completed"))||note("Nothing completed yet"))+
      summary("Component ownership · "+owners.length,lines(owners.map(([k,v],i)=>button("owner",k,String(i))+note(name(v.primary)+(v.secondary?" · secondary "+name(v.secondary):"")+(v.manual?" · Captain override":""))))||note("Waiting for a mapped component"))+'</div>');
  }

  function planForm(p,job){
    const cfg=config(p.id),agents=choices(p);
    if(!agents.length)return toast("No available agents.");
    const setup=job?"":field("task","Deliverable","",true)+select("when","Schedule",["Now","Next sprint","Backlog"],"Now")+
      field("paths","Approved write paths, one per line (optional)","",true,true)+note("Leave paths blank for discussion or planning. Only allow specific project files or directories. Editing uses an isolated AI Box checkout.");
    show(job?"Task settings":"Plan work",setup+(job?select("agent","Temporary contributor",agents,job.agent):note("Leader · "+name(p.lead)))+
      '<div id="op-routes"></div>'+note("A temporary model applies to this task only. Cloud use may be billed."),job?"Apply":"Save",async d=>{
        const data={action:job?"delegate":"plan",id:job?.assignment,job:job?.id,project:p.id,agent:d.agent||p.lead,task:d.task,paths:(d.paths||"").split("\n").map(x=>x.trim()).filter(Boolean),when:d.when};
        if(d.choice&&d.choice!=="default"){
          const [runtime,model]=JSON.parse(d.choice);data.route={runtime,model,level:d.level==="default"?"":d.level||""};
        }else if(job?.temporary?.model)data.route={};
        await call(data);
      });
    const agent=modal.querySelector("[name=agent]");
    function options(){
      const a=A[agent?.value||p.lead];
      const routes=[{id:"default",name:"Permanent configuration"}];
      const levels=["minimal","low","medium","high","xhigh","max"];
      const withinLimit=level=>levels.includes(level)&&levels.indexOf(level)<=levels.indexOf(cfg.effort);
      if(cfg.routing&&(a.local||a.host_id)&&!a.needsModel){
        for(const [runtime,c] of Object.entries(a.control?.catalog||{})){
          if(!cfg.escalate&&runtime!==a.runtime)continue;
          for(const [m,efforts] of Object.entries(c.models)){
            if(cfg.allowed.includes(m)&&(efforts.some(withinLimit)||(runtime==="Qwen CLI"&&!efforts.length)))
              routes.push({id:JSON.stringify([runtime,m]),name:m});
          }
        }
      }
      $("#op-routes").innerHTML=select("choice","Task model",routes,job?.temporary?.model?JSON.stringify([job.temporary.runtime,job.temporary.model]):"default")+'<div id="op-effort"></div>';
      const pick=modal.querySelector("[name=choice]");
      pick.onchange=()=>{
        if(pick.value==="default"){$("#op-effort").innerHTML="";return;}
        const [runtime,m]=JSON.parse(pick.value);
        const available=a.control.catalog[runtime].models[m].filter(withinLimit);
        $("#op-effort").innerHTML=available.length?select("level","Reasoning effort",[{id:"default",name:"Automatic (up to medium)"},...available],job?.temporary?.level||"default"):"";
      };
      pick.onchange();
    }
    if(agent)agent.onchange=options;options();
  }
  document.addEventListener("click",async e=>{
    const el=e.target.closest("[data-ops]");if(!el)return;
    const {ops:act,id}=el.dataset,o=ops(),p=P[route];
    try{
      if(["assignmentHistory","sprintHistory","reviewHistory"].includes(act)){
        const scope=act.replace("History","");
        const result=await window.maestroNetwork.request("GET","projects/"+p.id+"/execution/"+scope+"/"+id);
        if(route!==p.id)return;
        const html=result.rows.map((r,i)=>{
          const tools=(r.reference?button("feedback",r.feedback?.dismissed?"Undo dismissal":"No action needed",i)+button("correction","Correct record",i):"")+
            (p.repo&&r.text&&window.githubDesk?button("historyIssue","Create issue",i):"");
          return summary(r.label,note(date(r.at)+(r.model?" · "+r.model:""))+
            (r.feedback?.note?text("Captain correction · "+r.feedback.note):"")+
            (r.report?'<div class="sr-body">'+window.talk.formatted(r.text||"")+'</div>':text(r.text))+
            (r.commit?note(r.commit):"")+(tools?'<div class="actions">'+tools+'</div>':""));
        }).join("");
        show(scope==="sprint"?"Sprint history":"Execution history",'<div class="op-box execution-history">'+(html||note("No work recorded yet."))+'</div>',"");
        modal.querySelectorAll("[data-ops]").forEach(b=>b.onclick=async event=>{
          event.stopPropagation();
          const r=result.rows[Number(b.dataset.id)],op=b.dataset.ops;
          async function save(action,note=""){
            await api({...r.reference,action,note},"report-feedback");
            modal.close();await refresh(true);
          }
          try{
            if(op==="historyIssue")return await window.githubDesk.fromMessage(r.feedback?.note||r.text,p,async()=>{});
            if(op==="feedback")return await save(r.feedback?.dismissed?"restore":"dismiss");
            show("Correct record",'<label>Captain correction<textarea name="note" maxlength="1200" '+(r.feedback?.note?"":"required")+'>'+esc(r.feedback?.note||"")+'</textarea></label>'+note("The original stays available. Clear the text to remove a correction."),"Save",d=>save(d.note.trim()?"correct":"clear",d.note.trim()));
          }catch(err){toast(err.message);}
        });
        return;
      }
      if(act==="evaluation"){
        const x=o.plans[id],ev=x.case.evaluation;
        return show("Engineering judgment",select("status","Outcome",["Inconclusive","Useful","False positive","Missed opportunity"],ev?.status||"Inconclusive")+field("note","Evidence",ev?.note||"",true,true),"Save",d=>call({action:act,id,project:x.project,status:d.status,note:d.note}));
      }
      if(act==="draftIssue"){
        const x=o.plans[id];
        if(!x||x.project!==p.id||x.case?.issue_status!=="Draft available")return;
        const d=x.case.judgment;
        return window.githubDesk.fromMessage([d.title||"Engineering follow-up",d.revisit,"Source assignment "+id].join("\n\n"),p);
      }
      if(act==="resumeDelegation")return call({action:act,project:p.id,id});
      if(act==="documents")return documents();
      if(act==="policy")return policy(id);
      if(act==="schedule")return show("Recurring checks",number("hours","Engineering review interval in hours",o.review_hours,720)+note("Zero turns off recurring engineering review. Event-driven checks continue. Scheduled reviews use the configured model and may be billed."),"Save",d=>call({action:act,hours:Number(d.hours)}));
      if(act==="start")return show("Start next sprint",select("count","After this sprint",[{id:"1",name:"Stop and report"},{id:"2",name:"Continue for one more sprint"},{id:"-1",name:"Continue until scheduled work runs out"}],"1")+check("publish","Publish verified source to a new GitHub sprint branch on completion","yes",false)+note("Only scheduled work is included. Backlog remains untouched."),"Start",d=>call({action:act,project:id,count:Number(d.count),publish:!!d.publish}));
      if(act==="plan"||act==="delegate")return planForm(p,state.jobs[id]);
      if(act==="scope")return show("Approve write paths",text(o.plans[id].task)+field("paths","Project files or directories, one per line","",true,true)+note("Active work resumes under the same assignment. Scheduled work stays queued. Project rules still apply."),"Approve",d=>call({action:act,project:p.id,id,paths:d.paths.split("\n").map(v=>v.trim()).filter(Boolean)}));
      if(act==="extend")return call({action:act,project:p.id,id});
      if(act==="owner"){
        const [component,v]=Object.entries(o.owners[p.id])[Number(id)],agents=choices(p);
        return show("Component ownership",text(component)+select("primary","Primary owner",agents,v.primary)+select("secondary","Secondary owner",[{id:"none",name:"No secondary"},...agents],v.secondary||"none"),"Save",d=>call({action:act,project:p.id,component,primary:d.primary,secondary:d.secondary==="none"?"":d.secondary}));
      }
      if(act==="pause")return call({action:act,paused:!o.paused});
      if(act==="move")return call({action:act,id,project:p.id,when:el.textContent==="Start now"?"Now":el.textContent});
      await call({action:act,project:p?.id||""});
      if(act==="verify")toast("Context sources checked.");
      if(act==="backup")toast(o.services?.health?"Backup verified.":"Backup queued.");
    }catch(err){toast(err.message);}
  });
  return {operations,context,board};
})();

