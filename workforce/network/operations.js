window.workforceOps=(()=>{
  const ops=()=>state.operations||{};
  const api=(d,path="operations")=>window.maestroNetwork.request("POST",path,d);
  const call=async d=>{
    const form=modal.querySelector("form");
    const result=await api(d);
    await refresh(true);
    if(form?.isConnected&&modal.open)modal.close();
    return result;
  };
  const button=(op,title,id="",cls="")=>'<button type="button" class="'+cls+'" data-ops="'+op+'" data-id="'+esc(id)+'">'+esc(title)+'</button>';
  const date=t=>t?new Date(t*1000).toLocaleString():"Pending";
  const name=i=>A[i]?.name||state.specialists?.find(a=>a.id===i)?.name||"Unassigned";
  const values=o=>Object.values(o||{});
  const summary=(label,body)=>'<details class="op-fold"><summary>'+esc(label)+'</summary>'+body+'</details>';
  const lines=items=>items.map(x=>'<div class="op-line">'+x+'</div>').join("");
  const note=t=>'<small>'+esc(t)+'</small>';
  const text=t=>'<p class="op-text">'+esc(t||"")+'</p>';
  const choices=p=>p.team.map(a=>A[a]).filter(a=>a?.enabled&&a.runtime!=="Host inventory");
  const timerNames={projects:"Projects per agent",parallel:"Workers per assignment",assignments:"Concurrent assignments"};
  const config=pid=>({...ops().defaults,...ops().policies?.[""],...ops().policies?.[pid]});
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
  function evidence(p,x){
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
    return (x.criteria?summary("Purpose and acceptance criteria",note(name(x.criteria.leader)+" · "+date(x.criteria.at))+text(x.criteria.purpose)+"<b>Required</b>"+text(x.criteria.required)+"<b>Limitations and blockers</b>"+text(x.criteria.limitations)):x.planning_job?note("Awaiting Leader plan"):"")+(x.limitations?.length?summary("Documented limitations",x.limitations.map(text).join("")):"")+decision(x)+(x.case?note("Leader assessment · "+(x.case.outcome||x.case.phase)+" · Server status · "+x.effective):"")+
      (x.dependency?text("Linked evidence · "+x.dependency.status+" · "+x.dependency.job)+note(x.dependency.why):"")+
      (x.staffing_note?summary("Staffing recommendation",text(x.staffing_note.Staffing)+text(x.staffing_note.Impact)):"")+
      (x.usage_counts&&x.jobs.length?summary("Evidence and usage",note(x.usage_counts.reviews+" related checks including sprint reviews · "+x.usage_counts.cloud+" cloud · "+x.usage_counts.failed+" failed · "+x.usage_counts.retries+" retried")+lines(Object.values(x.manifests||{}).map(m=>esc(m.job+" / "+m.attempt+" · "+m.runtime+" · "+m.requested_model+" · "+m.requested_effort)+note("Reported model · "+m.resolved+" · CLI "+(m.cli||"unknown")+" · handbook "+m.version)+note(m.history.length+" prior attempts · "+m.omitted+" older omitted · "+m.digest)+note(m.missing.join(" · "))))):"");
  }
  function team(p){
    const o=ops();
    const owners=Object.entries(o.owners?.[p.id]||{});
    return panel("Workload and ownership",'<div class="pad op-box">'+
      summary("Team capacity",lines((o.staffing?.[p.id]||[]).map(a=>esc(a.name+" · "+(!online(A[a.id]||vals(A).find(v=>v.name===a.name)||{})?"Offline":a.capacity==="full"?"Queue full":a.capacity==="waiting"?"Committed":"Available"))+note(a.running+" running · "+a.queued+" queued · "+a.other_running+" active elsewhere"))))+
      summary("Component ownership · "+owners.length,lines(owners.map(([k,v],i)=>button("owner",k,String(i))+note(name(v.primary)+(v.secondary?" · secondary "+name(v.secondary):"")+(v.manual?" · Captain override":""))))||note("Waiting for a mapped component"))+'</div>');
  }

  function planForm(p,job,when="Next sprint",issue=null,existing=null){
    const cfg=config(p.id),agents=choices(p);
    if(!agents.length)return toast("No available agents.");
    const version=ops().plan_versions[p.id],busy=!!ops().sprints?.[p.id]?.current;
    const rooms=[{id:"channel."+p.id+".general",name:"General"},...Object.entries(state.talk.topics||{})
      .filter(([,v])=>v.project===p.id&&v.state!=="Completed").map(([id,v])=>({id,name:v.title}))];
    const timing=["Next sprint","Backlog",{id:"Now",name:busy?"Add to current sprint now":"Start now"}];
    const savedRoom=existing?.room||existing?.origin_room;
    const savedRoute=existing?.route?.model?existing.route:job?.temporary;
    const initial=existing?window.workDesk.objective(existing):issue?.title||"";
    const setup=job?select("agent","Temporary contributor",agents,job.agent):
      (issue?note("GitHub #"+issue.number+" · The issue stays open. Its link travels with this assignment."):"")+
      field("task","What should the team deliver?",initial,true)+select("when","When",timing,when)+
      '<small id="op-when"></small>'+select("room","Conversation",rooms,savedRoom||rooms[0].id)+
      note(name(p.lead)+" leads the work and replies in this project conversation.");
    const custom='<div id="op-routes"></div>'+note("A temporary model applies only to this task. Cloud use may be billed.");
    const extras=job?custom:summary("Files and temporary model",(p.repo?field("paths","Files or folders the team can edit, one per line",existing?.paths?.join("\n")||"",true,true)+note("Leave empty for read-only work."):"")+custom);
    show(job?"Task settings":issue?"Customize issue #"+issue.number:"Add work item",'<div class="wk-form">'+setup+extras+'</div>',job?"Apply":"Save",async d=>{
        const data={action:job?"delegate":"plan",id:job?.assignment,job:job?.id,project:p.id,agent:d.agent||p.lead,task:d.task,paths:(d.paths||"").split("\n").map(x=>x.trim()).filter(Boolean),when:d.when};
        if(!job)Object.assign(data,{room:d.room,plan_version:version,work_source:"form"});
        if(d.choice&&d.choice!=="default"){
          const [runtime,model]=JSON.parse(d.choice);data.route={runtime,model,level:d.level==="default"?"":d.level||""};
        }else if(job?.temporary?.model)data.route={};
        if(issue){
          return window.githubDesk.submit({project:p.id,repository:p.repo,plan_version:version,
            when:d.when==="Now"?(busy?"Current sprint":"Start now"):d.when,
            issues:[{number:issue.number,updated:issue.updated,assignment:existing?.id||""}],
            custom:{task:data.task,room:data.room,paths:data.paths,route:data.route||{}}},null,true);
        }
        const result=await call(data);
        if(!job&&result.id){
          const plan=ops().plans[result.id];
          if(plan)location.hash=window.workDesk.url(plan);
          toast(d.when==="Now"?"Sent to "+name(p.lead)+".":"Added to "+d.when.toLowerCase()+".");
        }
      },{project:p.id});
    if(!job){
      const timing=modal.querySelector("[name=when]");
      timing.onchange=()=>{
        const now=timing.value==="Now",later=timing.value==="Backlog";
        $("#op-when").textContent=now?(busy?"This expands the current sprint and sends the work immediately.":"Starts a sprint with just this item. The rest of your plan stays queued."):later?"Saved for later. No work starts.":"Work starts when the next sprint begins.";
        modal.querySelector('[type="submit"]').textContent=now?"Start now":later?"Save to backlog":"Add to next sprint";
      };
      timing.onchange();
    }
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
      $("#op-routes").innerHTML=select("choice","Task model",routes,savedRoute?.model?JSON.stringify([savedRoute.runtime,savedRoute.model]):"default")+'<div id="op-effort"></div>';
      const pick=modal.querySelector("[name=choice]");
      if(existing&&savedRoute&&!routes.some(r=>r.id===JSON.stringify([savedRoute.runtime,savedRoute.model]))){
        pick.insertBefore(new Option("Choose a replacement for "+savedRoute.model,"",true,true),pick.firstChild);
        pick.value="";
      }
      pick.onchange=()=>{
        if(!pick.value||pick.value==="default"){$("#op-effort").innerHTML="";return;}
        const [runtime,m]=JSON.parse(pick.value);
        const available=a.control.catalog[runtime].models[m].filter(withinLimit);
        $("#op-effort").innerHTML=available.length?select("level","Reasoning effort",[{id:"default",name:"Automatic (up to medium)"},...available],savedRoute?.level||"default"):"";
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
      if(act==="policy")return location.hash=id+"/settings/work";
      if(act==="plan"||act==="delegate")return planForm(p,state.jobs[id]);
      if(act==="scope")return show("Approve write paths",text(o.plans[id].task)+field("paths","Project files or directories, one per line","",true,true)+note("Active work resumes under the same assignment. Scheduled work stays queued. Project rules still apply."),"Approve",d=>call({action:act,project:p.id,id,paths:d.paths.split("\n").map(v=>v.trim()).filter(Boolean)}));
      if(act==="extend")return call({action:act,project:p.id,id});
      if(act==="owner"){
        const [component,v]=Object.entries(o.owners[p.id])[Number(id)],agents=choices(p);
        return show("Component ownership",text(component)+select("primary","Primary owner",agents,v.primary)+select("secondary","Secondary owner",[{id:"none",name:"No secondary"},...agents],v.secondary||"none"),"Save",d=>call({action:act,project:p.id,component,primary:d.primary,secondary:d.secondary==="none"?"":d.secondary}));
      }
      if(act==="pause")return call({action:act,paused:!o.paused});
      await call({action:act,project:p?.id||""});
      if(act==="verify")toast("Context sources checked.");
      if(act==="backup")toast(o.services?.health?"Backup verified.":"Backup queued.");
    }catch(err){toast(err.message);}
  });
  return {context,evidence,team,planForm};
})();

