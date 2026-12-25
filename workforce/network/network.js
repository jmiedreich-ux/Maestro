window.maestroNetwork = (() => {
  const isCloud=m=>/^(Claude|Codex) \/ /.test(m);
  const provider=m=>isCloud(m)?m.split(" / ")[0]:m==="Qwen4 35B-A3B"?"llama.cpp":"Ollama";
  const catalog=()=>window.maestroNetwork.request("GET","specialists/catalog");
  let providerInfo,loadingCatalog=false,modelError="";
  const modelDraft=()=>providerInfo?.models.some(m=>chosenModels.has(m)!==providerInfo.enabled.includes(m));
  const chosenModels=new Set();
  function settings(usage=false){
    if(!providerInfo&&!modelError&&!loadingCatalog){
      loadingCatalog=true;
      catalog().then(data=>{
        providerInfo=data;chosenModels.clear();data.enabled.forEach(m=>chosenModels.add(m));
      }).catch(e=>modelError=e.message).finally(()=>{loadingCatalog=false;if(route==="settings"||route==="health")paint();});
    }
    const head='<div class="pf-bar"><h2>'+(usage?"Cloud usage":"Available models")+'</h2><button type="button" data-catalog="refresh">'+ico("refresh-cw")+' Refresh</button></div>';
    if(!providerInfo)return head+(modelError?empty(esc(modelError)):'<p role="status">Checking connected providers…</p>');
    const d=providerInfo;
    const groups=["llama.cpp","Ollama","Codex","Claude"].map(name=>{
      const choices=d.models.map((m,i)=>provider(m)===name?check("allowed",workspaceUX.model(m),String(i),chosenModels.has(m)):"").join("");
      return '<fieldset class="wf-models"><legend>'+esc(name)+'</legend><small>'+esc(d.status[name]||"Local")+(name==="Claude"&&choices?" · Fable may use paid usage credits.":"")+'</small>'+choices+'</fieldset>';
    }).join("");
    const providerUsage=(name,windows)=>{
      const meters=windows.filter(w=>Number.isFinite(w.usedPercent)).map(w=>{
        const mins=w.windowDurationMins;
        const duration=w.label||(mins?mins%1440===0?mins/1440+" days":mins%60===0?mins/60+" hours":mins+" minutes":"Current window");
        const reset=w.resetsAt?"Resets "+new Date(w.resetsAt*1000).toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"}):"Reset time unavailable";
        const value=Number(w.usedPercent.toFixed(2));
        return '<div class="wf-meter"><div><span>'+esc(duration)+'</span><b>'+value+'% used</b></div><progress aria-label="'+esc(name+" "+duration)+'" max="100" value="'+value+'"></progress><small>'+esc(reset)+'</small></div>';
      }).join("");
      return '<section><h3>'+name+'</h3>'+(meters||'<p>Usage unavailable</p><small>'+esc(d.status[name])+'</small>')+'</section>';
    };
    const quota=panel("Cloud usage",'<div class="wf-quotas">'+providerUsage("Codex",d.windows)+providerUsage("Claude",d.claudeWindows||[])+'</div>',
      '<small>Updated '+esc(new Date(d.at*1000).toLocaleTimeString(undefined,{hour:"numeric",minute:"2-digit"}))+'</small>');
    const activity=Object.entries(d.usage).map(([m,x])=>'<div class="line"><div><b>'+esc(workspaceUX.model(m))+'</b><small>'+x.requests+(x.requests===1?' request · ':' requests · ')+x.failed+' failed · '+x.tokens.toLocaleString()+' reported tokens'+(x.measured===x.requests?'':' · '+x.measured+' measured')+'</small></div></div>').join("");
    const total=Object.values(d.usage).reduce((n,x)=>n+x.requests,0);
    if(usage)return head+'<div class="wf-settings">'+quota+
      '<section class="panel pad wf-usage"><h3>Maestro cloud activity · '+total+(total===1?' request':' requests')+'</h3>'+
      (activity||"<p>No cloud requests recorded for specialists or skill tests yet.</p>")+'<small>Includes quick Leader replies. Other chats and assignments are excluded. The limits above cover each connected account.</small></section></div>';
    const unavailable=d.savedUnavailable||[];
    const saved=unavailable.length?'<p class="pf-note">Still approved but currently unavailable · '+unavailable.map(esc).join(", ")+'</p>':"";
    return head+'<div class="wf-settings"><p>Choose which versions agents may use. Assign a model and effort on each agent’s profile. Their machine must also support it. Removing a version can stop new work for agents using it.</p>'+saved+'<div class="wf-model-sets">'+groups+'</div><div class="actions pf-commit"><small data-model-count>'+chosenModels.size+' selected</small><button type="button" class="primary" data-catalog="save">Save availability</button></div></div>';
  }
  document.addEventListener("change",e=>{
    if(e.target.matches(".wf-settings [name=allowed]")&&providerInfo){
      const model=providerInfo.models[Number(e.target.value)];
      if(e.target.checked)chosenModels.add(model);else chosenModels.delete(model);
      const count=document.querySelector("[data-model-count]");
      if(count)count.textContent=chosenModels.size+" selected · Unsaved";
    }
  });
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-catalog]");
    if(!b)return;
    b.disabled=true;
    try{
      if(b.dataset.catalog==="refresh"&&modelDraft()&&
        !confirm("Refresh models and discard unsaved selections?"))return;
      if(b.dataset.catalog==="save"){
        await request("POST","specialists/availability",{enabled:[...chosenModels],version:providerInfo.version});
        await refresh(true);toast("Model availability saved.");
      }
      providerInfo=null;modelError="";paint();
    }catch(err){toast(err.message);}finally{b.disabled=false;}
  });
  const levels=(info,m,value="")=>'<option value="">Provider default</option>'+(info.levels[m]||[]).map(x=>'<option '+(x===value?"selected":"")+' value="'+esc(x)+'">'+esc(x)+'</option>').join("");
  const consent=(ongoing=false)=>'<div id="cloud-ok" hidden>'+check("consent",ongoing?"Allow this specialist to send evidence, code, guidance and linked review screenshots to selected cloud providers for automatic reviews and consultations. Usage may be billed.":"Send this test input, including any code and guidance, to the selected cloud providers. Usage may be billed.","yes",false)+'</div>';
  function requireConsent(show){
    const box=modal.querySelector("#cloud-ok"),input=box.querySelector("input");
    box.hidden=!show;input.checked=false;input.required=show;
  }
  function librarianForm(x,info,send){
    const choices=info.enabled.filter(m=>info.knowledge_levels[m]?.length);
    const stale=x.escalation_model&&(!choices.includes(x.escalation_model)||!info.knowledge_levels[x.escalation_model].includes(x.escalation_effort));
    const history=x.opinion_history||[];
    show("Librarian settings",'<b>Local · Qwen4 35B-A3B</b><small>Knowledge advice only. Arthur and engineering reviewers decide acceptance.</small>'+
      select("effort","Review depth",["Standard","Thorough"],x.effort)+
      '<label>Second opinion for disputed sources<select name="escalation_model"><option value="">Off · local only</option>'+
      choices.map(m=>'<option value="'+esc(m)+'" '+(!stale&&m===x.escalation_model?"selected":"")+'>'+esc(workspaceUX.model(m))+'</option>').join("")+'</select></label>'+
      (stale?'<small>The saved model or effort is unavailable. Saving without a selection switches escalation off.</small>':"")+
      '<div id="knowledge-limits" hidden><label>Reasoning effort<select name="escalation_effort"></select></label>'+
      '<label>Maximum calls per rolling 24 hours<input required type="number" min="1" max="30" name="daily_limit" value="'+esc(x.daily_limit)+'"></label>'+
      '<label>Minutes between calls<input required type="number" min="1" max="1440" name="cooldown" value="'+esc(x.cooldown)+'"></label>'+
      check("consent","Allow automatic cloud review of a Qwen4 conflict summary (up to 700 characters). It may include project details. Usage may be billed.","yes",false)+'</div>'+
      '<small>'+history.length+' calls reserved in 24 hours. Failed calls count. No automatic provider fallback.</small>'+
      field("memory","Standing guidance",x.memory,true,true),"Save",d=>send("settings",{...d,version:x.version,model:"Qwen4 35B-A3B",reasoning:"",consent:d.consent==="yes"}),{agent:x.id});
    const f=modal.querySelector("form").elements;
    const update=()=>{
      const m=f.escalation_model.value;
      modal.querySelector("#knowledge-limits").hidden=!m;
      f.escalation_effort.innerHTML=(info.knowledge_levels[m]||[]).map(v=>'<option '+(v===(x.escalation_model===m?x.escalation_effort:"high")?"selected":"")+'>'+esc(v)+'</option>').join("");
      f.escalation_effort.required=!!m;
      f.consent.required=!!m;f.consent.checked=false;
    };
    f.escalation_model.onchange=update;update();
  }
  async function modelForm(x,send){
    const origin=location.hash, priorModal=modal.firstElementChild;
    const info=await catalog(),names=info.enabled;
    if(origin!==location.hash||priorModal!==modal.firstElementChild)return;
    if(x.id==="librarian")return librarianForm(x,info,send);
    if(!names.length)throw Error("Enable an available model in Settings.");
    const unavailable=[x.model,x.sprint_model].filter(m=>m&&!names.includes(m));
    const invalidEffort=[[x.model,x.reasoning],[x.sprint_model,x.sprint_reasoning]].some(([m,v])=>m&&v&&names.includes(m)&&!info.levels[m]?.includes(v));
    const warning=invalidEffort?"<p>Saved effort unavailable. Check the updated choices before saving.</p>":unavailable.length?"<p>Unavailable on this machine · "+esc(unavailable.join(", "))+". Choose a replacement explicitly.</p>":"";
    const providers=[...new Set(names.map(provider))];
    show(esc(x.name),'<small>'+esc([info.host,...Object.entries(info.versions||{}).map(([cli,v])=>cli+" "+v)].join(" · "))+'</small>'+warning+(x.id==="dee"?"<b>Engineering Oversight</b><small>Ongoing checks and consultations</small>":"")+select("provider","Provider",providers,provider(x.model))+
      '<label>Model<select required name="model"></select></label><label id="wf-effort">Reasoning effort<select name="reasoning"></select></label>'+
      (x.id==="dee"?'<label>Sprint Review<select name="sprint_model"><option value="">Same as Engineering Oversight</option>'+names.map(m=>'<option '+(m===x.sprint_model?"selected":"")+' value="'+esc(m)+'">'+esc(workspaceUX.model(m))+'</option>').join("")+'</select></label><label id="sprint-effort">Sprint reasoning effort<select name="sprint_reasoning"></select></label>':"")+
      select("effort","Review depth",["Standard","Thorough"],x.effort)+field("memory","Standing guidance",x.memory,true,true)+consent(true)+
      '<small>Applies to future requests. No automatic fallback.</small>',"Save",d=>send("settings",{...d,...(d.sprint_model==="same"?{sprint_model:""}:{}),version:x.version,consent:d.consent==="yes"}),{agent:x.id});
    const f=modal.querySelector("form").elements;
    function effort(){
      const m=f.model.value;
      f.reasoning.innerHTML=levels(info,m,x.model===m?x.reasoning:"");
      $("#wf-effort").hidden=!info.levels[m]?.length;
      requireConsent(isCloud(m)||isCloud(f.sprint_model?.value||""));
    }
    if(f.sprint_model){
      const sprintEffort=()=>{
        const m=f.sprint_model.value;
        f.sprint_reasoning.innerHTML=levels(info,m,x.sprint_model===m?x.sprint_reasoning:"");
        $("#sprint-effort").hidden=!info.levels[m]?.length;
        requireConsent(isCloud(f.model.value)||isCloud(m));
      };
      f.sprint_model.onchange=sprintEffort;sprintEffort();
    }
    function models(){
      f.model.innerHTML=names.filter(m=>provider(m)===f.provider.value).map(m=>'<option value="'+esc(m)+'" '+(m===x.model?"selected":"")+'>'+esc(workspaceUX.model(m))+'</option>').join("");
      effort();
    }
    f.provider.onchange=models;f.model.onchange=effort;models();
    if(unavailable.includes(x.model)){f.provider.selectedIndex=-1;f.model.innerHTML="";effort();}
    if(unavailable.includes(x.sprint_model)){
      f.sprint_model.insertAdjacentHTML("afterbegin",'<option disabled selected value="">Select replacement</option>');
      f.sprint_model.required=true;
      f.sprint_model.options[1].value="same";
    }
  }

  const phone=()=>matchMedia("(max-width:800px)").matches;
  document.addEventListener("change",e=>{if(e.target.id==="wf-section")location.hash=e.target.value;});
  document.addEventListener("change",e=>{
    if(e.target.id==="leader-project")location.hash="team/"+e.target.dataset.lead+"/leader-rules/"+e.target.value;
  });
  document.addEventListener("click",e=>{
    const b=e.target.closest("[data-leader-rules]");if(!b)return;
    window.maestroSettings.openFile("project."+b.dataset.leaderRules,true).catch(err=>toast(err.message));
  });
  const tabs=["Overview","Chat","Context","Skills","Knowledge","Activity","Settings"];
  const special=(a,op,label)=>'<button type="button" data-special="'+op+'" data-role="'+esc(a.id)+'">'+esc(label)+'</button>';
  const read=(r,label)=>'<button type="button" data-read-report="'+esc(r.id)+'">'+esc(label)+'</button>';
  const agentName=a=>a.id==="reviewer"?"Reviewer":a.name;
  const roleName=a=>a.id==="librarian"?"Knowledge management":a.role;
  const href=(a,section="overview")=>"#team/"+esc(a.id)+"/"+section;
  function summary(a){
    const local=!!a.history;
    const model=local?a.model:a.runtime==="Host inventory"?"Host inventory":a.model||a.control?.route?.model||(a.needsModel?"Not selected":a.runtime+" default");
    const connected=online(a);
    const status=a.providerNotice?pill(a.providerNotice,"warn"):pill(!local&&!a.enabled?"Disabled":connected?"Online":"Offline",connected?"good":"");
    const jobs=local?a.history:J.filter(j=>j.agent===a.id);
    const current=jobs.find(j=>j.state==="running"||j.status==="Running")||jobs.find(j=>j.state==="queued"||j.status==="Queued");
    const trials=testsFor(a).flatMap(t=>t.runs);
    let activity=local?(a.status==="Offline"?"Unavailable":a.status):!a.enabled?"Disabled":a.control?.blocked?"Check runtime":a.control?.mode==="stopped"?"Stopped":!connected?"Unavailable":"Idle";
    if(!local && a.enabled && connected && activity==="Idle"){
      const reviews=vals(state.operations.plans).filter(x=>P[x.project]?.lead===a.id && x.state==="Reviewing");
      if(reviews.length)activity=reviews.length===1?"1 assignment in review":reviews.length+" assignments in review";
    }
    if(current)activity=[current.status||(current.state==="running"?"Working":"Queued"),P[current.project]?.name].filter(Boolean).join(" · ");
    if(!current&&!local&&connected&&Object.entries(state.talk.rooms).some(([r,v])=>
      v.answering && r.startsWith("dm.") && r.endsWith("."+a.id)))activity="Replying";
    if(trials.some(x=>x.status==="Running"))activity="Testing skills";
    else if(trials.some(x=>x.status==="Queued"))activity="Test queued";
    if(a.needsModel&&a.enabled)activity="Choose a model";
    if(a.providerNotice)activity=a.fallbackReady?"Chat fallback available":"Reconnect in Machines";
    return {model:workspaceUX.model(model),status,activity,warning:/needs attention|check runtime|choose a model|blocked|failed/i.test(activity)};
  }
  function identity(a,profile=false){
    const {status,model,activity,warning}=summary(a);
    const tag=profile?"h1":"h2";
    return '<div class="wf-top">'+avatar(a)+status+'</div><div class="wf-identity"><'+tag+'>'+esc(agentName(a))+'</'+tag+'><div>'+esc(roleName(a)===agentName(a)?"Component development":roleName(a))+'</div></div>'+
      '<dl class="wf-info"><div><dt>'+(a.runtime==="Host inventory"?"Capability":"Model")+'</dt><dd>'+esc(model)+'</dd></div><div class="'+(activity==="No active work"?"wf-idle":"")+'"><dt>Status</dt><dd>'+(warning?workspaceUX.warning(activity):esc(activity))+'</dd></div></dl>';
  }
  function workforce(){
    const agents=[...vals(A),...(state.specialists||[])];
    const [,id,tab]=location.hash.slice(1).split("/");
    const selected=agents.find(a=>a.id===id);
    if(selected)return profile(selected,tab);
    const cards=agents=>agents.sort((a,b)=>Number(summary(b).warning)-Number(summary(a).warning)||Number(b.id===state.leadership?.primary)-Number(a.id===state.leadership?.primary))
      .map(a=>'<a class="panel wf-card" href="'+href(a)+'">'+identity(a)+'</a>').join("");
    return title("Workforce","Open a profile to see responsibilities, skills and current work.",btn("newDev","Add developer","plus","primary")+(phone()?"":btn("agent","Add non-developer","user-plus")))+
      [["Team",vals(A).filter(a=>!a.mcl)],["Workspace",[...(state.specialists||[]),...vals(A).filter(a=>a.mcl)]]]
        .map(([label,list])=>list.length?'<section class="wf-group"><h2>'+label+'<span class="ux-total">'+list.length+'</span></h2><p class="ux-caption">'+(label==="Team"?"Agents who lead projects and carry out work.":"Specialists who support all projects.")+'</p><div class="wf-grid">'+cards(list)+'</div></section>':"").join("")+
        (agents.length?"":empty("Add a developer on a connected machine or start with a Leader."));
  }
  const testsFor=a=>(state.skillTests||[]).filter(t=>t.agent===a.id);
  function testButton(a,label,extra=""){
    return '<button type="button" data-trial="'+esc(a.id)+'" '+extra+'>'+label+'</button>';
  }
  function testPanel(a){
    const rows=testsFor(a);
    return panel("Skill tests",'<div class="pad"><small>Compare text-only responses from enabled models. Your active model and proficiency ratings stay unchanged.</small>'+
      rows.map(t=>'<details id="trial-'+esc(t.id)+'"><summary>'+esc(t.label)+'<small>'+workspaceUX.when(t.at)+" · "+esc(t.runs.filter(r=>r.status==="Ready").length+" of "+t.runs.length+" ready")+'</small></summary>'+
        '<small>'+esc(t.mode)+'</small>'+(t.verification?'<p>'+esc(t.verification)+'</p>':"")+'<details id="input-'+esc(t.id)+'"><summary>Objective and evidence</summary><div class="text">'+esc(t.objective)+'</div></details>'+
        '<div class="wf-results">'+t.runs.map(r=>'<section><b>'+esc(workspaceUX.model(r.model))+'</b><small>'+esc([r.status,r.reasoning].filter(Boolean).join(" · "))+" · "+workspaceUX.when(r.at)+'</small>'+
          (r.answer?'<div class="sr-body">'+window.talk.formatted(r.answer)+'</div>'+(r.agent_data?.coverage?'<details><summary>Evidence coverage</summary>'+esc(r.agent_data.coverage)+'</details>':"")+'<button type="button" data-prefer="'+esc(t.id)+'" data-result="'+esc(r.id)+'" aria-pressed="'+(t.preferred===r.id)+'">'+(t.preferred===r.id?"✓ Preferred":"Prefer this result")+'</button>':
           r.status==="Failed"?"<p>Request failed. Check model access and try again.</p>":window.githubDesk.loading())+'</section>').join("")+'</div>'+
        testButton(a,"Replay objective",'data-test="'+esc(t.id)+'"')+'</details>').join("")+'</div>',testButton(a,"Test skills"));
  }
  async function trial(b){
    const a=A[b.dataset.trial]||state.specialists.find(a=>a.id===b.dataset.trial);
    const test=b.dataset.test,source=b.dataset.source;
    const origin=location.hash, priorModal=modal.firstElementChild;
    b.setAttribute("aria-busy","true");
    let info;
    try{info=await catalog();}
    finally{b.removeAttribute("aria-busy");}
    if(origin!==location.hash||!b.isConnected||priorModal!==modal.firstElementChild)return;
    const models=info.enabled;
    if(!models.length)throw Error("Enable an available model in Settings.");
    const guides=(state.skillBook?.assigned[a.id]||[]).filter(x=>x.active).map(x=>state.skillBook.guides[x.id]).filter(x=>x.scope==="workspace");
    const prior=a.history?.find(x=>x.id===source);
    const objective=test?"Reuse the exact saved test input.":source?(prior?.captured?"Replay the saved review input.":"This older review uses reconstructed evidence. All selected models receive the same input."):"";
    const inputs=objective?"<p>"+esc(objective)+"</p>":field("objective","Objective and evidence",b.dataset.understand?"Explain your role and authority, which evidence you require, when you must stop and how you handle a conflict with project scope. Give one example using your configured responsibilities.":"",true)+(guides.length?select("guide","Skill",[{id:"default",name:"Role and assigned guidance"},...guides.map(g=>({id:g.id,name:g.title}))],"default"):"");
    const groups=["Local","Codex","Claude"].map(name=>{
      const rows=models.map((m,i)=>{
        if((isCloud(m)?provider(m):"Local")!==name)return "";
        const caption=workspaceUX.model(m);
        const effort=info.levels[m]?.length?'<label hidden data-level="'+i+'">Effort<select aria-label="'+esc(caption)+' reasoning effort" name="level'+i+'">'+levels(info,m,a.model===m?a.reasoning:"")+'</select></label>':"";
        return '<div class="trial-choice">'+check("models",caption,String(i),m===a.model)+effort+'</div>';
      }).join("");
      return rows?'<fieldset><legend>'+name+'</legend>'+rows+'</fieldset>':"";
    }).join("");
    const left='<div class="trial-task">'+inputs+'<small>Text-only test. '+esc(agentName(a))+'’s model and ratings stay unchanged.</small><div class="trial-picks"></div></div>';
    const right='<div class="trial-options"><h3>Compare models</h3>'+groups+'</div>';
    show((test||source?"Replay objective":"Test skills")+" · "+esc(agentName(a)),
      '<div class="trial-grid">'+left+right+'</div>'+consent(),"Run test",async(d,form)=>{
        const chosen=form.getAll("models").map(i=>models[Number(i)]);
        if(!chosen.length||chosen.length>4)throw Error("Select one to four models.");
        const result=await request("POST","specialists/test",{agent:a.id,source,test,models:chosen,consent:d.consent==="yes",efforts:Object.fromEntries(chosen.map(m=>[m,d["level"+models.indexOf(m)]||""])),objective:d.objective,guide:d.guide==="default"?"":d.guide});
        modal.close();location.hash=href(a,"skills");await refresh(true);
        const row=document.getElementById("trial-"+result.id);
        if(row){row.open=true;row.scrollIntoView({block:"nearest"});}
        toast("Queued in Skills.");
      },{role:"Developer"});
    const checks=[...modal.querySelectorAll('[name=models]')];
    const submit=modal.querySelector("[type=submit]");
    submit.parentNode.insertAdjacentHTML("afterbegin",'<span id="trial-count" aria-live="polite"></span>');
    const input=modal.querySelector("[name=objective]");
    if(input){input.maxLength=5000;input.placeholder="Describe the task and include the evidence you want each model to use."; }
    const update=()=>{
      const count=checks.filter(el=>el.checked).length;
      $("#trial-count").textContent=count+" of 4 selected";
      submit.disabled=count===0;
      for(const el of checks){
        el.disabled=!el.checked&&count===4;
        const label=modal.querySelector('[data-level="'+el.value+'"]');
        if(label)label.hidden=!el.checked;
      }
      $(".trial-picks").innerHTML=checks.filter(el=>el.checked).map(el=>'<span>'+esc(models[Number(el.value)].split(" / ").pop())+'</span>').join("");
      const cloud=checks.filter(el=>el.checked&&isCloud(models[Number(el.value)]));
      requireConsent(cloud.length>0);
      if(cloud.length){
        const names=[...new Set(cloud.map(el=>provider(models[Number(el.value)])))].join(" and ");
        const label=modal.querySelector("#cloud-ok label");
        label.lastChild.textContent="Share this test’s input and guidance with "+names+". Usage may be billed.";
      }
    };
    checks.forEach(el=>el.onchange=update);update();
  }
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-trial],[data-prefer]");
    if(!b)return;
    b.disabled=true;
    try{
      if(b.dataset.trial)return await trial(b);
      await request("POST","specialists/prefer",{test:b.dataset.prefer,result:b.dataset.result});
      await refresh(true);
    }catch(error){toast(error.message);}finally{b.disabled=false;}
  });

  function history(a,rows){
    return rows.map(r=>'<details id="sp-'+esc(r.id)+'"><summary>'+esc([P[r.project]?.name,r.kind==="Monitoring"?"Engineering Oversight":r.kind,r.status].filter(Boolean).join(" · "))+'<small>'+
      workspaceUX.when(r.at)+" · "+esc([workspaceUX.model(r.model||a.model),r.reasoning].filter(Boolean).join(" · "))+'</small></summary>'+
      (r.question?'<div class="text">'+esc(r.question)+'</div>':"")+
      (r.project&&r.answer?read(r,r.kind==="Consultation"?"Read response":"View report")+testButton(a,"Replay objective",'data-source="'+esc(r.id)+'"'):'<div class="text">'+esc(r.answer||(r.status==="Failed"?"Review failed. Check local model settings.":""))+'</div>')+'</details>').join("")||empty("No activity yet.");
  }
  function profile(a,section,settingsOnly=false,settingsPanel=""){
    const local=!!a.history,primary=state.leadership?.primary===a.id;
    const available=tabs.filter(x=>x!=="Chat"||local||window.talk.canChat(a));
    if(!local && vals(P).some(p=>p.lead===a.id))available.splice(2,0,"Leader rules");
    const slug=x=>x.toLowerCase().replace(" ","-");
    const tab=available.find(x=>slug(x)===section)||tabs[0];
    const links=available.map(x=>'<a href="'+href(a,slug(x))+'"'+(tab===x?' aria-current="page"':"")+'>'+x+'</a>').join("");
    const picker='<select id="wf-section" aria-label="Profile section">'+available.map(x=>'<option value="'+href(a,slug(x))+'"'+(x===tab?' selected':'')+'>'+x+'</option>').join("")+'</select>';
    const box=(label,html)=>panel(label,'<div class="pad">'+html+'</div>');
    const text=value=>'<div class="text">'+esc(value)+'</div>';
    const actions=html=>'<div class="actions">'+html+'</div>';
    const projects=vals(P).filter(p=>local?p.status==="active":p.team.includes(a.id));
    const pair=a.history?.find(r=>r.comparison);
    const compare=pair?read(pair,"Compare reports"):"";
    const latest=a.history?.find(r=>r.kind==="Sprint review"&&r.answer&&!r.comparison);
    const replay=latest?testButton(a,"Replay latest",'data-source="'+esc(latest.id)+'"'):"";
    const experience=window.experience?.link("library/experience/"+a.id,"Experience")||"";
    let body="";
    switch(tab){
      case "Leader rules":{
        const selected=location.hash.split("/")[3];
        const choices=projects.filter(p=>p.lead===a.id);
        const p=choices.find(p=>p.id===selected)||choices[0];
        const rules=state.operations?.leader_rules?.[p.id];
        body=box("Leader rules",'<label>Project<select id="leader-project" data-lead="'+esc(a.id)+'">'+
          choices.map(v=>'<option value="'+esc(v.id)+'" '+(v===p?'selected':'')+'>'+esc(v.name)+'</option>').join("")+
          '</select></label><p>Optional instructions for '+esc(a.name)+' in this project. Changes apply on the next turn.</p>'+
          (rules?.text?window.maestroSettings.prose(rules.text):'<small>No Leader rules set.</small>')+
          (p.status==="archived"?"":actions('<button class="primary" data-leader-rules="'+esc(p.id)+'">'+(rules?.text?"Edit rules":"Add rules")+'</button>')));
        break;
      }
      case "Overview":{
        const duties=({dee:"Checks engineering standards and MCL reuse as projects change. Combines independent reviews into a sprint report in project chat.",librarian:"Catalogs sources locally, checks assigned skills and flags conflicting guidance. Knowledge findings never approve or block work.",reviewer:"Reviews completed development work and each sprint against requirements, code and linked screenshots. Reports fidelity gaps independently."})[a.id]||a.skills||"No responsibilities recorded.";
        body=box("Responsibilities",text(duties)+(primary?"<p>Primary Leader</p>":"")+
          (a.id==="dee"?"<p>Advisory only.</p>"+actions(special(a,"sprint","Sprint review")+replay+compare):a.id==="reviewer"?actions(special(a,"sprint","Review code")):""));
        if(local)body+=box("Recent activity",history(a,a.history.slice(0,2)));
        else body+=panel("Projects",projects.map(projectRow).join("")||empty("No projects yet."));
        break;
      }
      case "Chat":
        if(local)body=box("Private consultation",actions(special(a,"ask","Consult "+esc(agentName(a))))+
          history(a,a.history.filter(r=>r.kind==="Consultation")));
        else if(window.talk.canChat(a))body=box("Direct conversation",actions('<a class="link" href="#messages/'+a.id+'/all">Message '+esc(a.name)+'</a>')+
          projects.map(p=>'<a class="line" href="#messages/'+a.id+'/'+p.id+'">'+esc(p.name)+'</a>').join(""));
        else body=box("Chat unavailable",text(a.runtime==="Host inventory"?"Host inventory supports system checks only.":"Chat requires an enabled agent with a compatible runtime."));
        break;
      case "Skills":
        body=(local||a.enabled&&a.runtime!=="Host inventory"?testPanel(a):"")+window.agentSkills.profile(local?{...a,enabled:true}:a);
        if(!local)body+=box("Skills and experience",text(a.skills||"No skills recorded.")+experience);
        break;
      case "Context":body=window.workforceOps.context(a,projects);break;
      case "Knowledge":
        body=box(local?"Standing guidance":"Individual memory",window.maestroSettings.prose(a.memory||"No saved guidance yet.")+
          (!local&&a.suggestion?text(a.suggestion)+btn("profile","Review suggestion","","link",a.id):""))+
          box("Handbook",window.maestroSettings.prose(state.handbook||"No handbook saved.")+actions('<a class="link" href="#memory">View handbook</a>'));
        break;
      case "Activity":
        body=local?box("Activity history",actions(compare)+history(a,a.history)):
          panel("Work history",jobRows(J.filter(j=>j.agent===a.id)),experience)+sessions(a);
        break;
      case "Settings":{
        if(settingsPanel){body=settingsPanel;break;}
        if(a.needsModel)body+='<p role="status">Work is paused until you choose an approved model for this agent.</p>';
        if(phone()&&!local){
          const editable=a.runtime!=="Host inventory"&&Object.keys(a.control?.catalog||{}).length&&(a.control.session_host||state.now-a.control.seen<30);
          body+=box("Model and runtime",text(a.needsModel?"Choose a model":a.runtime==="Host inventory"?"Host inventory runs without a language model.":engineName(a))+
            (editable?actions(btn("mobileModel","Model settings","","",a.id)):"")+
            "<small>Pairing and access controls are available on desktop.</small>");
          break;
        }
        body+=box(a.runtime==="Host inventory"?"Inventory":"Model & effort",(a.id==="dee"?text(["Engineering Oversight",a.model,a.reasoning].filter(Boolean).join(" · "))+text(["Sprint Review",a.sprint_model||a.model,a.sprint_model?a.sprint_reasoning:a.reasoning].filter(Boolean).join(" · ")):text(local?[a.runtime,a.model,a.reasoning,a.effort].filter(Boolean).join(" · "):[engineName(a),a.machine,a.os,a.control?.session_host?"Server session":a.seen?elapsed(a.seen):"No heartbeat yet",a.service].filter(Boolean).join(" · ")))+
          actions(local?special(a,"settings","Model & guidance"):(a.runtime==="Host inventory"?"":btn("runtime","Model settings","plug","",a.id))+
            (a.local||a.control?.route?"":btn("switch","Switch model","refresh-cw","",a.id))+(a.local?"":btn("connect","Connect worker","plug","",a.id))));
        if(a.id==="librarian")body+=box("Knowledge escalation",text(a.escalation_model?[workspaceUX.model(a.escalation_model),a.escalation_effort,a.daily_limit+" calls per 24 hours",a.cooldown+" min between calls"].join(" · "):"Off · local only")+text((a.opinion_history||[]).length+" calls in the last 24 hours")+(a.opinion_history||[]).slice(0,5).map(v=>text([new Date(v.at*1000).toLocaleString(),v.model,v.category,v.status].join(" · "))).join(""));
        if(local)body+=box("Access",text("Advisory reviews and consultations. No publishing access."));
        else body+=box("Profile and access",text("Agent ID · "+a.id)+actions(btn("profile","Edit profile","pencil","",a.id)+
          (state.leadership&&a.enabled&&a.role==="Leader"&&!primary?'<button type="button" data-mc="primary" data-leader="'+a.id+'">Make primary</button>':"")+
          (a.enabled?btn("disable","Revoke worker access","","danger",a.id):btn("connect","Enable agent","","",a.id))));
    }
    }
    if(settingsOnly)return body;
    return '<div class="wf-profile"><a class="wf-back" href="#team">‹ Workforce</a><div class="panel wf-head">'+identity(a,true)+'</div>'+
      (a.providerNotice?'<a class="pa-link" href="#machines/providers">'+esc(a.providerNotice)+' · Reconnect ›</a>':"")+
      '<div class="wf-tabs" role="navigation" aria-label="Agent profile">'+links+'</div>'+picker+'<div class="wf-content">'+body+'</div></div>';
  }

  document.addEventListener("click",async e=>{
    const read=e.target.closest("[data-read-report]");
    if(read)return window.talk.openReport(state.specialists.flatMap(x=>x.history).find(x=>x.id===read.dataset.readReport));
    const button=e.target.closest("[data-special]");
    if(!button)return;
    const op=button.dataset.special;
    const x=state.specialists.find(a=>a.id===button.dataset.role);
    const send=async(action,d)=>{
      await request("POST","specialists/"+action,{...d,agent:x.id});
      modal.close();await refresh(true);
      toast(action==="settings"?"Saved for the next review.":"Queued. See "+x.name+" in Workforce.");
    };
    try{
      if(op==="settings")return await modelForm(x,send);
      const projects=vals(P).filter(p=>p.status==="active"),sprint=op==="sprint",target=(sprint&&x.sprint_model)||x.model;
      const participants=sprint&&x.id==="dee"?[target,...state.specialists.filter(a=>["reviewer","librarian"].includes(a.id)).map(a=>a.model)]:[target];
      const cloud=[...new Set(participants.filter(isCloud))];
      if(!projects.length)return toast("Open an active project first.");
      show(sprint?(x.id==="dee"?"Sprint review":"Review code"):"Consult "+esc(x.name),select("project","Project",projects,projects[0].id)+
        field("text",sprint?"Sprint scope or evidence (optional)":"Question and evidence","",true,sprint)+
        (sprint?'<details><summary>Commit range (optional)</summary>'+field("base","Base commit SHA","",false,true)+field("head","Head commit SHA","",false,true)+'</details><small>Defaults to the latest commit and its parent. For visual checks, name a published project file such as review-login.png. Claude can receive up to two linked screenshots. Sprint Review includes the Librarian and Reviewer.</small>':"<small>Private advice in Workforce. No assignment is created.</small>")+
        (cloud.length?"<b>"+esc(cloud.join(" · "))+"</b>"+consent().replace("test input","review input"):""),
        sprint?"Run review":"Ask",d=>send("ask",{...d,sprint,consent:d.consent==="yes",expected:target}));
      if(cloud.length)requireConsent(true);
    }catch(err){toast(err.message);}
  });
  async function request(method, path, data, signal) {
    const r = await fetch("/api/v1/" + path, {
      signal,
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
    if($("#logout"))return;
    const owner=$(".owner"),initial=owner.querySelector(".avatar");
    const trigger=document.createElement("button");
    trigger.type="button";
    trigger.id="account-menu";
    trigger.title="Account options";
    trigger.setAttribute("aria-label","Account options");
    trigger.setAttribute("popovertarget","logout");
    initial.replaceWith(trigger);
    trigger.append(initial);
    owner.insertAdjacentHTML("afterend",'<div id="logout" popover="auto">'+btn("signOut","Sign out","","link")+"</div>");
    const menu=$("#logout");
    menu.addEventListener("beforetoggle",e=>{
      if(e.newState==="open"){
        const bounds=trigger.getBoundingClientRect();
        menu.style.left=(bounds.right+8)+"px";
        menu.style.bottom=Math.max(12,innerHeight-bounds.bottom)+"px";
      }
    });
  }
  const codexCLI="Codex CLI",claudeCLI="Claude Code CLI",qwenCLI="Qwen CLI";
  const cliNames={[codexCLI]:"Codex",[claudeCLI]:"Claude Code",[qwenCLI]:"Qwen Code"};
  const cliName=k=>cliNames[k];
  const cliSlug=k=>k.split(" ")[0].toLowerCase();
  const agentCLI=a=>a.runtime==="Codex"?codexCLI:a.runtime==="Claude"?claudeCLI:
    a.runtime?.startsWith("Local ")&&/^qwen/i.test(a.model)?qwenCLI:a.runtime;
  const availableCLIs=h=>Object.keys(cliNames).filter(k=>h.tools.includes(k));
  const cliLink=(h,id="",k)=>{
    const tools=availableCLIs(h);
    return "#machines/"+h.id+"/runtime/"+(id||"defaults")+"/"+cliSlug(tools.includes(k)?k:tools[0]);
  };
  const agentsFor=h=>(h.cli_agents||[]).map(id=>A[id]||state.specialists?.find(a=>a.id===id)).filter(Boolean);
  const cliCount=(cfg,id)=>Object.values(id?cfg.agents[id]||{}:cfg.defaults).reduce((n,v)=>n+Object.keys(v).length,Number(Object.hasOwn(cfg.idle_minutes||{},id||"default")));
  const idleLabel=m=>m===0?"Always running":"Sleep after "+m+(m===1?" minute":" minutes");
  function sessionTimeout(h,id){
    const policy=h.runtime_settings.idle_minutes||{}, custom=Object.hasOwn(policy,id||"default");
    const origin=id?(custom?"Agent override":"From "+h.name):(custom?"Machine default":"Built-in default");
    return '<section class="panel cr-card"><div class="cr-head"><h3>Session timeout</h3>'+
      '<button type="button" class="link" data-idle-edit aria-label="Edit session timeout">Edit</button></div>'+
      '<div class="cr-line"><span>When idle</span><span class="cr-value">'+idleLabel(policy[id]??policy.default??30)+'<small>'+esc(origin)+'</small></span></div>'+
      '<p class="cr-explain">Applies across providers. Active work and requests for your decision stay open.</p></section>';
  }
  document.addEventListener("click",e=>{
    if(!e.target.closest("[data-idle-edit]"))return;
    const {h,id,a,cfg}=cliData(),policy=cfg.idle_minutes||{}, saved=policy[id||"default"];
    const mode=saved==null?"inherit":saved===0?"always":"timed";
    const inherit=id?"Use machine default · "+idleLabel(policy.default??30):"Use built-in default · 30 minutes";
    show("Session timeout",'<p>'+esc(a?agentName(a):h.name)+' · All providers</p>'+
      '<label>When idle<select name="idleMode"><option value="inherit">'+inherit+'</option><option value="timed">Sleep after inactivity</option><option value="always">Always running</option></select></label>'+
      '<label data-minutes>Minutes of inactivity<input name="minutes" type="number" required min="1" max="525600" step="1" value="'+(saved||policy.default||30)+'"></label>'+
      '<p>Sleep releases memory and resumes the same conversation on the next message. Always running keeps sessions open and reconnects them after a restart. It does not start new work.</p>',
      "Save",async d=>{
        const idle_minutes=d.idleMode==="inherit"?null:d.idleMode==="always"?0:Number(d.minutes);
        if(d.idleMode==="timed"&&(!Number.isInteger(idle_minutes)||idle_minutes<1||idle_minutes>525600))throw Error("Choose a whole number of minutes from 1 to 525600.");
        await request("POST","operations",{action:"runtime_settings",host:h.id,agent:id,revision:cfg.revision,idle_minutes});
        modal.close();
        const button=e.target.closest("[data-idle-edit]");
        button?.blur();
        await refresh(true);
        if(document.activeElement===document.body)document.querySelector("[data-idle-edit]")?.focus({preventScroll:true});
        toast("Session timeout saved.");
      });
    const pick=modal.querySelector('[name="idleMode"]'),input=modal.querySelector('[name="minutes"]');
    pick.value=mode;
    pick.onchange=()=>{input.disabled=pick.value!=="timed";input.closest("label").style.display=input.disabled?"none":"";};
    pick.onchange();
  });
  const both={on:"On",off:"Off"};
  const cliGroups={
    [codexCLI]:[
      ["Permissions",[
        ["sandbox","File access",{"read-only":"Read only","workspace-write":"Workspace write"},"Controls where Codex commands can make changes."],
        ["approval","Approvals",{"on-request":"On request",review:"Automatic review",never:"Never prompt"},"Automatic review uses the workspace sandbox. Never prompt cannot grant access outside it."],
        ["network","Command network",both,"Applies to commands in the workspace-write sandbox. Web search is separate."]
      ]],
      ["Tools",[
        ["search","Web search",{disabled:"Off",cached:"Cached",live:"Live"},"Choose whether Codex can search the web."],
        ["agents","Native subagents",both,"Controls native Codex agents. Maestro team members are separate."],
        ["shell","Shell tool",both,"Make the CLI shell tool available subject to the sandbox."],
        ["apps","Connected apps",both,"Use app integrations configured on this machine."]
      ]],
      ["Advanced",[
        ["profile","Local profile","profile","Existing Codex profile name on the host. A missing profile can prevent startup."],
        ["hooks","Hooks",both,"Use trusted hooks configured on this machine."],
        ["summary","Reasoning summary",{auto:"Automatic",concise:"Concise",detailed:"Detailed",none:"None"},"Applies to models that support summaries."]
      ]]
    ],
    [qwenCLI]:[
      ["Permissions",[
        ["permission","Approval mode",{default:"Ask for approval",plan:"Plan only","auto-edit":"Auto-approve edits",auto:"Auto review"},
          "Plan only keeps work read-only. Auto-approve edits allows file changes. Auto review lets Qwen assess actions before asking you. Qwen declines unanswered requests after 10 minutes."]
      ]]
    ],
    [claudeCLI]:[
      ["Permissions",[
        ["permission","Approval mode",{auto:"Auto",manual:"Manual",acceptEdits:"Accept edits",plan:"Plan only",dontAsk:"Don’t ask"},"Auto uses Claude’s own review. A prompt may go unanswered on an unattended machine."],
        ["tools","Built-in tools",{default:"Default tools",inspect:"Read and search",none:"None"},"Choose which built-in tools are available. Claude still checks permissions."],
        ["settings","Settings sources",{user:"User only","user,project":"User and project","user,project,local":"User, project and local",none:"None"},"Controls which settings Claude loads. Managed policies still apply."]
      ]],
      ["Integrations",[
        ["mcp","Configured MCP servers",{off:"Off"},"Use CLI default to load the machine’s configured servers."],
        ["skills","Skills and commands",{off:"Off"},"Use CLI default to allow installed skills and slash commands."],
        ["browser","Claude in Chrome",{off:"Off"},"Use CLI default to follow the host’s browser settings."]
      ]],
      ["Advanced",[
        ["prompts","Unattended prompts",{none:"Decline"},"Decline commands that would wait for a permission prompt."],
        ["budget","API budget","budget","Positive USD amount per invocation. Applies to supported API billing, not a monthly limit."]
      ]]
    ]
  };
  function cliData(){
    const [,host,,scope,key]=location.hash.slice(1).split("/");
    const h=state.machines?.find(v=>v.id===host);
    if(!h)return null;
    const agents=agentsFor(h);
    const a=agents.find(v=>v.id===scope),id=a?.id||"";
    const tools=availableCLIs(h);
    const k=tools.find(tool=>cliSlug(tool)===key);
    if(!k||(!a&&scope!=="defaults"))return null;
    const cfg=h.runtime_settings;
    const base=cfg.defaults[k]||{}, own=id?cfg.agents[id]?.[k]||{}:base;
    return {h,agents,a,id,k,tools,cfg,base,own};
  }
  function cliDefault(runtime,key,settings) {
    if(runtime===qwenCLI && key==="permission")return "Ask for approval";
    if(runtime===claudeCLI && key==="permission")return "Auto";
    if(runtime===codexCLI && key==="approval")return settings.sandbox==="read-only"?"On request":"Automatic review";
    if(runtime===codexCLI && key==="sandbox")return "Workspace write";
    return "CLI default";
  }
  const cliLabel=(field,v,runtime,settings)=>!v||v==="native"?cliDefault(runtime,field[0],settings):field[0]==="budget"?"$"+v:typeof field[2]==="string"?v:field[2][v];
  function cliPage(){
    const data=cliData();
    if(!data)return '<a class="wf-back" href="#machines">‹ Machines</a>'+empty("Connect a machine with an approved CLI.");
    const {h,agents,a,id,k,tools,cfg,base,own}=data;
    const groupRows=cliGroups[k].map(([heading,fields],index)=>{
      const rows=fields.map(f=>{
        const [key,label]=f,custom=Object.hasOwn(own,key);
        return '<div class="cr-line"><span>'+label+'</span><span class="cr-value '+(custom?'cr-own':'')+'">'+esc(cliLabel(f,custom?own[key]:base[key],k,{...base,...own}))+
          '<small>'+esc(custom?(id?own[key]==="native"?"Agent · use tool default":"Agent override":"Machine default"):id&&Object.hasOwn(base,key)?"From "+h.name:"Built-in default")+'</small></span></div>';
      }).join("");
      const block='<section class="panel cr-card"><div class="cr-head"><h3>'+heading+'</h3><button type="button" class="link" data-cli-edit="'+index+'" aria-label="Edit '+heading+'">Edit</button></div>'+rows+'</section>';
      return block;
    }).join("");
    const agentLink=v=>cliLink(h,v?.id||"",v&&tools.includes(agentCLI(v))?agentCLI(v):k);
    const side=(v)=>{
      const who=v?.id||"",n=cliCount(cfg,who),active=id===who;
      return '<a class="cr-person" '+(active?'aria-current="page"':'')+' href="'+agentLink(v)+'">'+(v?avatar(v):'<span class="cr-machine">'+ico("layers")+'</span>')+
        '<span>'+esc(v?agentName(v):"Machine defaults")+'<small>'+esc(n?n+" custom "+(n===1?"setting":"settings")+" across tools":who?"Uses machine defaults":"Uses defaults")+'</small></span></a>';
    };
    const models=a&&A[id]?'<a class="cr-model" href="'+href(a,"settings/model")+'"><span>Model & effort</span><b>'+esc([workspaceUX.model(a.model),a.level].filter(Boolean).join(" · ")||"Choose model")+' ›</b></a>':"";
    return '<div class="cr"><a class="wf-back" href="#machines">‹ Machines</a><div class="cr-top"><h1>Runtime settings</h1>'+pill(h.ready?"Online":"Offline",h.ready?"good":"")+'</div><p class="cr-sub">'+esc(h.name+" · "+h.os+" · "+h.hostname)+'</p>'+
      '<div class="cr-layout"><div role="navigation" class="cr-side" aria-label="Settings scope">'+side(null)+'<h3>Agent overrides</h3>'+agents.map(side).join("")+'</div><div class="cr-body">'+
      '<label class="cr-pick">Settings for<select id="cr-scope">'+[null,...agents].map(v=>'<option value="'+agentLink(v)+'" '+((v?.id||"")===id?"selected":"")+'>'+esc(v?agentName(v):"Machine defaults")+'</option>').join("")+'</select></label>'+
      sessionTimeout(h,id)+
      '<div class="cr-tools">'+tools.map(v=>'<a '+(k===v?'aria-current="page"':'')+' href="'+cliLink(h,id,v)+'">'+cliName(v)+'</a>').join("")+'</div>'+
      '<div class="cr-byline"><b>'+esc(a?agentName(a):h.name)+'</b><small>'+esc(cliName(k)+" "+(h.catalog[k]?.version||""))+'</small></div>'+
      '<p class="cr-explain">'+(a?"This agent starts with "+esc(h.name)+" settings. Choose Inherit to follow future machine changes. Choose a specific value to keep it for this agent.":"Changes apply to new runs on this machine. An agent’s own choices take priority.")+' CLI default lets the installed tool decide.</p>'+
      (a&&a.runtime===k?models:"")+groupRows+
      (Object.keys(own).length?'<button type="button" class="link cr-reset" data-cli-reset>'+esc(id?"Use machine defaults":"Restore defaults")+' for '+cliName(k)+'</button>':"")+
      '</div></div></div>';
  }
  document.addEventListener("change",e=>{if(e.target.id==="cr-scope")location.hash=e.target.value;});
  document.addEventListener("click",e=>{
    const b=e.target.closest("[data-cli-edit],[data-cli-reset]");if(!b)return;
    const {h,a,id,k,cfg,base,own}=cliData();
    const save=async options=>{
      await request("POST","operations",{action:"runtime_settings",host:h.id,agent:id,provider:k,revision:cfg.revision,options});
      modal.close();await refresh(true);toast("Saved for the next CLI run.");
    };
    const scope=esc((a?agentName(a):h.name)+" · "+cliName(k));
    if(b.hasAttribute("data-cli-reset")){
      show("Reset settings","<p>"+scope+"</p><p>Remove these "+(id?"agent overrides and inherit the machine settings":"machine settings and use defaults")+"? Other settings stay unchanged.</p>","Reset",()=>save({}));return;
    }
    const [heading,fields]=cliGroups[k][Number(b.dataset.cliEdit)];
    const form=fields.map(f=>{
      const [key,label,choices,help]=f;
      const value=own[key]||"";
      const first=id?"Inherit · "+cliLabel(f,base[key],k,{...base,...own}):"Default · "+cliDefault(k,key,base);
      const opts={"":first,...(id?{native:"Skip machine · "+cliDefault(k,key,{...base,...own})}:{}),...(typeof choices==="object"?choices:{custom:"Set value"})};
      // Qwen's explicit default and an empty CLI setting both ask for approval.
      if(k===qwenCLI&&id)delete opts[value==="native"?"default":"native"];
      if(k===qwenCLI&&!id&&value!=="default")delete opts.default;
      const curr=typeof choices==="string"&&value&&value!=="native"?"custom":value;
      return '<label>'+label+'<select name="'+key+'">'+Object.entries(opts).map(([v,name])=>'<option value="'+esc(v)+'" '+(v===curr?"selected":"")+'>'+esc(name)+'</option>').join("")+'</select>'+
      (typeof choices==="string"?'<input aria-label="'+label+'" name="'+key+'_custom" '+(key==="budget"?'type="number" min="0.01" step="0.01" placeholder="USD"':'maxlength="64" placeholder="Profile name"')+' value="'+esc(curr==="custom"?value:"")+'">':"")+
      '<small>'+esc(help)+'</small></label>';
    }).join("");
    show(heading,'<div class="cr-edit"><p>'+scope+'</p>'+form+'</div>',"Save changes",d=>{
      const options={...own};
      for(const [key] of fields){
        const v=d[key]==="custom"?d[key+"_custom"]?.trim():d[key];
        if(v)options[key]=v;else delete options[key];
      }
      return save(options);
    });
    modal.querySelectorAll(".cr-edit select").forEach(node=>{
      const input=node.nextElementSibling;
      if(input?.tagName!=="INPUT")return;
      node.onchange=()=>{input.hidden=input.disabled=node.value!=="custom";input.required=!input.disabled;};node.onchange();
    });
  });


  let hostSnapshot,hostRead,hostError="";
  const toolNames={git:"Git",python:"Python",node:"Node.js",dotnet:".NET",codex:"Codex",claude:"Claude Code",qwen:"Qwen Code"};
  function diskSize(bytes){
    if(!Number.isFinite(bytes)||bytes<0)return "Size unavailable";
    let i=0;
    while(bytes>=1024&&i<4){bytes/=1024;i++;}
    return bytes.toLocaleString(undefined,{maximumFractionDigits:i?1:0})+" "+["B","KiB","MiB","GiB","TiB"][i];
  }
  function treeLabel(t){
    return [P[t.project]?.name||t.project,A[t.agent]?.name||t.agent].filter(Boolean).join(" · ")||"Worktree";
  }
  function hostDetails(){
    const tools=Object.entries(toolNames).map(([key,name])=>{
      const version=hostSnapshot?.tools[key],login=hostSnapshot?.login[key];
      const status=login===true?"Signed in":login===false?"Signed out":login;
      return '<div class="host-tool"><b>'+name+'</b><span>'+esc(version||"Not detected")+
        (status?'<small>'+esc(status)+'</small>':"")+'</span></div>';
    }).join("");
    const trees=(hostSnapshot?.worktrees||[]).map(t=>
      '<div class="host-tree" data-stable="'+esc(t.session)+'"><div><b>'+esc(treeLabel(t))+'</b>'+
      '<small>'+esc([t.closed?"Closed":"Open",diskSize(t.size),t.delivered?"Delivered":"Not delivered"].join(" · "))+'</small>'+
      '<code>'+esc(t.folder)+'</code>'+(t.dirty?pill("Uncommitted changes","warn"):"")+'</div>'+
      (t.closed?'<button type="button" class="link" data-tree-remove="'+esc(t.session)+'">Remove</button>':"")+'</div>'
    ).join("");
    const section=(label,body)=>'<section class="host-observed"><h3>'+label+
      '</h3><div aria-live="polite">'+(hostSnapshot?body:'<small>'+esc(hostError||"Checking this machine…")+'</small>')+'</div></section>';
    return section("Detected tools",tools)+section("Retained worktrees",trees||"<small>No retained worktrees.</small>");
  }
  async function readHost(){
    if(hostRead)return hostRead;
    hostError="";
    hostRead=request("GET","runtime/host").then(data=>{
      hostSnapshot=data;
      const node=document.querySelector("#host-observations");
      if(node)window.livePatch(node,hostDetails());
      return data;
    }).catch(err=>{
      hostSnapshot=null;hostError=err.message;
      const node=document.querySelector("#host-observations");
      if(node)window.livePatch(node,hostDetails());
      throw err;
    }).finally(()=>{hostRead=null;});
    return hostRead;
  }
  function observations(){
    if(!hostSnapshot&&!hostRead&&!hostError)readHost().catch(()=>{});
    return '<div class="pf-bar"><h3>Workforce Server machine</h3><button type="button" data-host-retry>'+ico("refresh-cw")+' Refresh tools</button></div><div id="host-observations">'+hostDetails()+'</div>';
  }
  document.addEventListener("click",async e=>{
    if(e.target.closest("[data-host-retry]"))return readHost().catch(()=>{});
    const button=e.target.closest("[data-tree-remove]");
    if(!button)return;
    const session=button.dataset.treeRemove;
    button.disabled=true;
    try{
      const data=await readHost();
      if(!document.querySelector("#host-observations"))return;
      const tree=data.worktrees.find(t=>t.session===session&&t.closed);
      if(!tree)return toast("This worktree is no longer available for removal.");
      show("Remove worktree?",'<p>'+esc(treeLabel(tree))+' · '+diskSize(tree.size)+'</p>'+
        '<code class="host-folder">'+esc(tree.folder)+'</code>'+
        (tree.dirty?'<p role="alert"><strong>Uncommitted changes will be lost.</strong></p>':"")+
        (tree.delivered?"":"<p>This work has not been delivered.</p>")+
        '<p>This permanently removes the local worktree and its files.</p>',
        "Remove worktree",async()=>{
          await request("POST","runtime/worktrees/"+encodeURIComponent(session)+"/remove",{confirm:session});
          modal.close();
          toast("Worktree removed.");
          hostSnapshot=null;
          await readHost().catch(()=>{});
        });
    }catch(err){toast(err.message);}
    finally{button.disabled=false;}
  });

  function updateCard(h){
    const u=h.update;
    if(!u||h.os!=="Windows")return "";
    const rows=[["Service",u.service],["Worker",h.version],[h.execution==="service"?"Session host":"Companion",h.companion]];
    return '<section class="host-release"><h3>Windows software</h3>'+
      '<div class="host-versions"><small>Component</small><small>Installed</small><small>Available</small>'+
      rows.map(([name,version])=>'<span>'+name+'</span><span>'+esc(version||"Unknown")+'</span><span>'+esc(u.version||"—")+'</span>').join("")+'</div>'+
      '<p role="status">'+(u.status==="verified"?"":pill(u.status[0]?.toUpperCase()+u.status.slice(1))+" ")+esc(u.detail||"")+'</p>'+
      (u.verified?'<small>Verified '+workspaceUX.when(u.verified)+'</small>':"")+
      (u.active?'<progress aria-label="Update in progress"></progress>':"")+
      (u.can_update?btn("machineUpdate","Update when idle","refresh-cw","primary",h.id):
      ["waiting","preparing"].includes(u.status)?btn("machineCancel","Cancel update","","",h.id):"")+'</section>';
  }
  const providerCall=data=>request("POST","machines/providers",data);
  const providerLabels={connected:"Connected",signed_out:"Sign-in required",unknown:"Check unavailable",offline:"Companion offline",update:"Update runtime",missing:"Not installed",unreachable:"Service offline",no_model:"No Qwen model",checking:"Checking…"};
  const providerAgents=h=>[...vals(A),...(state.specialists||[])].filter(a=>h.cli_agents.includes(a.id));
  function providerPage(){
    const cards=state.machines.map(h=>{
      const agents=providerAgents(h);
      const rows=["Claude","Codex","llama.cpp","Ollama"].map(name=>{
        const users=agents.filter(a=>a.usesProviders?.includes(name)).map(agentName);
        const local=["llama.cpp","Ollama"].includes(name);
        const code=h.providers?.[name]||"checking";
        if(local&&h.id!=="server"&&!users.length&&code!=="connected")return "";
        const button=code==="signed_out"&&!local?'<button class="primary" data-provider="'+name+'" data-machine="'+esc(h.id)+'">Reconnect</button>':
          (h.id==="server"&&local&&code==="unreachable"?'<button data-start-local="'+name+'">Start service</button>':"");
        return '<div class="pa-row"><div><strong>'+esc(name)+'</strong><small>'+esc(users.join(", ")||(local?"Local service":"No agents assigned"))+'</small></div>'+
          '<span class="pa-status" data-status="'+code+'">'+providerLabels[code]+'</span>'+button+'</div>';
      }).join("");
      const renew=["Claude","Codex"].filter(name=>h.providers?.[name]==="connected").map(name=>
        '<button data-provider="'+name+'" data-renew data-machine="'+esc(h.id)+'">Sign in to '+name+' again</button>').join(" ");
      const backup=agents.filter(a=>["Claude","Codex"].includes(a.provider)&&a.id!=="librarian").map(a=>{
        const saved=state.providerFallbacks?.[a.id],options=[];
        for(const [runtime,entry] of Object.entries(h.catalog||{})){
          if(runtime.startsWith(a.provider+" "))continue;
          for(const model of Object.keys(entry.models||{})){
            if(model)options.push({runtime,model});
          }
        }
        const active=saved&&saved.primary===a.provider&&saved.machine===h.id;
        const available=active&&options.some(m=>m.runtime===saved.runtime&&m.model===saved.model);
        return '<label class="pa-pick"><span>'+esc(agentName(a))+'<small>'+esc(a.provider)+' is primary</small></span>'+
          '<select data-backup="'+esc(a.id)+'"><option value="">Off</option>'+
          (saved&&!available?'<option selected disabled>'+esc(saved.model)+' · unavailable</option>':"")+
          options.map(m=>'<option value="'+esc(JSON.stringify(m))+'"'+(active&&m.model===saved.model&&m.runtime===saved.runtime?" selected":"")+'>'+esc(m.runtime.split(" ")[0]+" · "+m.model)+'</option>').join("")+'</select></label>';
      }).join("");
      const note=h.id!=="server"&&!(h.execution_ready??h.desktop)?"Connect the Windows Runtime to check these accounts.":h.providers?.Claude==="update"?"Install the runtime update in Machines to sign in here.":"";
      return '<section class="panel pad" data-stable="providers-'+esc(h.id)+'"><div class="pa-top"><h2>'+esc(h.name)+'</h2><button data-recheck="'+esc(h.id)+'">Check again</button></div>'+
        (note?'<p>'+note+'</p>':"")+rows+(renew?'<details><summary>Account trouble?</summary><p>If a provider reports connected but rejects your login, sign in again. The account is shared by the agents listed above.</p>'+renew+'</details>':"")+(backup?'<details><summary>Chat fallbacks</summary><p>Optional. If the primary account is signed out, your next message and conversation context can go to another approved model on this machine. This may use paid quota. Explicit model choices, assignments and scheduled reviews stay on their assigned models. New messages return to the primary after sign-in.</p>'+backup+'</details>':"")+'</section>';
    }).join("");
    return '<div class="pa-page"><a class="wf-back" href="#machines">‹ Machines</a>'+title("AI Providers","Sign in once per machine for all agents using that account. Maestro checks every minute. Local Qwen services need no sign-in.")+cards+'</div>';
  }
  function reconnect(machine,provider,renew){
    if(document.querySelector(".pa-login"))return;
    const dialog=document.createElement("dialog");
    dialog.className="pa-login";
    const target=state.machines.find(h=>h.id===machine);
    dialog.innerHTML='<h2>Reconnect '+esc(provider)+'</h2><p>'+esc(target.name)+'</p><div class="pa-step"></div><p role="status"></p><button class="pa-close">Cancel</button>';
    document.body.append(dialog);
    dialog.showModal();
    const area=dialog.querySelector(".pa-step"),status=dialog.querySelector("[role=status]"),close=dialog.querySelector(".pa-close");
    let timer,phase="",finished=false,pending=false;
    const call=(op,code)=>providerCall({machine,provider,op,code,renew});
    close.onclick=()=>dialog.close();
    dialog.onclose=()=>{
      clearTimeout(timer);document.removeEventListener("visibilitychange",resume);
      area.replaceChildren();dialog.remove();
      if(!finished)call("cancel").catch(()=>{});
    };
    function resume(){if(!document.hidden&&!pending&&!finished)step("poll");}
    document.addEventListener("visibilitychange",resume);
    async function step(op,code){
      if(pending||finished||!dialog.open)return;
      pending=true;clearTimeout(timer);
      try{
        const r=await call(op,code);
        if(!dialog.open)return;
        if(phase!==r.state){
          phase=r.state;
          area.replaceChildren();
          if(phase==="waiting"){
            area.innerHTML=(r.device?'<p>Enter this code on the OpenAI device page.</p><strong class="pa-code">'+esc(r.device)+'</strong>':'<p>Approve in Claude, then return here and paste the code Claude gives you.</p>')+
              '<a class="pa-open" target="_blank" rel="noopener noreferrer">Open '+(r.device?"OpenAI":"Claude")+' ↗</a>'+
              (r.device?'':'<form><label>Code from Claude<input type="password" autocomplete="off" autocapitalize="none" spellcheck="false" required maxlength="2048"></label><button class="primary">Finish sign-in</button></form>')+
              '<small>Only approve a login you started. Keep the code out of chat. This request expires within 10 minutes.</small>';
            area.querySelector("a").href=r.url;
            const form=area.querySelector("form");
            if(form)form.onsubmit=e=>{
              e.preventDefault();
              const input=form.querySelector("input");
              if(pending){form.dataset.submit="yes";return;}
              const value=input.value.trim();input.value="";
              if(value)step("submit",value);
            };
          }
        }
        const text={starting:"Starting sign-in…",checking:"Confirming account…",waiting:"Waiting for approval…",connected:"Connected. You can return to chat.",failed:"The provider did not complete sign-in. Reconnect to try again.",expired:"This sign-in expired. Reconnect to start again."};
        status.textContent=text[phase]||"Sign-in ended.";
        if(["starting","waiting","checking"].includes(phase)){
          timer=setTimeout(()=>step("poll"),phase==="waiting"?2500:900);
        }else{
          finished=true;close.textContent="Done";refresh(true);
        }
      }catch(e){
        status.textContent=e.message;
        if(op==="submit"&&area.querySelector("form"))timer=setTimeout(()=>step("poll"),2500);
        else{
          area.replaceChildren();close.textContent="Close";
          finished=true;
          status.textContent+=" Reopen Reconnect to resume.";
        }
      }finally{
        pending=false;
        const queued=area.querySelector("form[data-submit]");
        if(queued&&dialog.open){delete queued.dataset.submit;queued.requestSubmit();}
      }
    }
    status.textContent="Starting sign-in…";step("start");
  }
  document.addEventListener("click",async e=>{
    const button=e.target.closest(".pa-page [data-recheck],.pa-page [data-provider],.pa-page [data-start-local]");
    if(!button)return;
    if(button.dataset.provider)return reconnect(button.dataset.machine,button.dataset.provider,button.hasAttribute("data-renew"));
    const start=button.dataset.startLocal;
    button.disabled=true;button.textContent=start?"Starting…":"Checking…";
    try{await providerCall(start?{machine:"server",op:"start_local",provider:start}:{machine:button.dataset.recheck,op:"refresh"});await refresh(true);}
    catch(err){toast(err.message);}
    finally{button.disabled=false;button.textContent=start?"Start service":"Check again";}
  });
  document.addEventListener("change",async e=>{
    const picker=e.target.closest(".pa-page [data-backup]");
    if(!picker)return;
    const fallback=picker.value?JSON.parse(picker.value):null;
    if(fallback&&!confirm("Allow "+fallback.model+" to receive your messages and conversation context when the primary is signed out? Cloud usage may be billed.")){
      await refresh(true);return;
    }
    try{await providerCall({op:"fallback",agent:picker.dataset.backup,fallback});toast("Chat fallback saved.");}
    catch(err){toast(err.message);}
    await refresh(true);
  });
  function machines(){
    if(location.hash.split("/")[1]==="providers")return providerPage();
    if(location.hash.split("/")[2]==="runtime")return cliPage();
    const cards=(state.machines||[]).map(h=>{
      const list=h.agents.map(id=>A[id]).filter(Boolean);
      const capabilities=[h.cpu?h.cpu+" logical CPUs":"",h.memory?h.memory+" GB RAM":"",h.git?"Git":"",h.dotnet?".NET "+h.dotnet:"",h.wpf?"WPF":"",h.execution==="service"?"Background execution":"",h.os==="Windows"?(h.desktop?"Desktop available"+(h.interactive_version?" · "+h.interactive_version:""):"Desktop unavailable"):""].filter(Boolean);
      return '<section class="panel pad host-card"><div class="row"><h2>'+esc(h.name)+'</h2>'+pill(h.ready?"Ready":h.online?"Connected":"Offline",h.ready?"good":"")+'</div><small>'+esc(h.os+" · "+h.hostname+" · "+(h.id==="server"?"Server ":"Runtime ")+h.version)+'</small>'+
        '<h3>Agents · '+list.length+'</h3>'+
        list.map(a=>'<a class="host-line" href="'+href(a)+'">'+avatar(a)+'<span>'+esc(a.name)+'<small>'+esc(a.name===a.role?"Component development":a.role)+'</small></span></a>').join("")+
        '<details><summary>Details</summary><p>'+esc(capabilities.join(" · "))+'</p><small>'+esc((h.tools||[]).join(" · ")||"Waiting for development tools")+'</small>'+
        (h.id==="server"&&window.maestroSettings.desktop()?observations():"")+'</details>'+updateCard(h)+
        '<div class="cr-actions">'+(h.ready?btn("newDev","Add developer","plus","",h.id):'<small>'+(h.online?"Development tools are unavailable. Check the runtime on this machine.":"Connect the Runtime Client to add developers.")+'</small>')+
        (h.tools?.some(k=>cliGroups[k])?'<a href="'+cliLink(h)+'">Runtime settings ›</a>':"")+'</div></section>';
    }).join("");
    return title("Machines","See where agents run. Choose a connected machine to add a developer.",'<a class="pa-link" href="#machines/providers">AI Providers ›</a>'+btn("inviteMachine","Add machine","plus","primary"))+'<div class="host-grid">'+cards+'</div><section class="panel pad"><h2>Network access</h2>'+accessList()+'</section>';
  }
  function developer(id){
    const hosts=(state.machines||[]).filter(x=>x.ready);
    if(!hosts.length){
      show("Add developer",'<p>Connect a development machine before choosing a model.</p><a class="link" href="#machines">Open Machines</a>');
      modal.querySelector("a").onclick=()=>modal.close();
      return;
    }
    const projects=vals(P).filter(p=>p.status!=="archived");
    show("Add developer",'<div class="host-form">'+field("name","Name")+select("host","Machine",hosts,id||hosts[0].id)+
      '<div id="dev-route"></div>'+field("skills","Responsibilities","",true,true)+
      (projects.length?'<fieldset><legend>Projects</legend>'+projects.map(p=>check("projects",p.name,p.id,false)).join("")+'</fieldset>':"")+
      '<small>Starts on the selected machine. Project permissions stay in place. Model use may be billed.</small></div>',"Create developer",async (d,form)=>{
        d.projects=form.getAll("projects");
        if(!d.model)throw Error("Choose an approved model.");
        if(d.level==="default")d.level="";
        const result=await request("POST","machines/developers",d);
        modal.close();await refresh(true);location.hash="team/"+result.id;
      });
    const input=key=>modal.querySelector('[name="'+key+'"]');
    const redraw=()=>{
      const h=hosts.find(x=>x.id===input("host").value);
      modal.querySelector("#dev-route").innerHTML=select("runtime","Provider",h.tools,h.tools[0])+'<div id="dev-model"></div>';
      const models=()=>{
        const data=h.catalog[input("runtime").value].models;
        modal.querySelector("#dev-model").innerHTML=select("model","Model",[{id:"",name:"Choose a model"},...Object.keys(data).map(m=>({id:m,name:m}))],"")+'<div id="dev-effort"></div>';
        const efforts=()=>{const levels=data[input("model").value]||[];modal.querySelector("#dev-effort").innerHTML=levels.length?select("level","Reasoning effort",levels,levels.includes("medium")?"medium":levels[0]):"";};
        input("model").onchange=efforts;efforts();
      };
      input("runtime").onchange=models;models();
    };
    input("host").onchange=redraw;redraw();
  }

  function accessList() {
    if(!Array.isArray(state.peers))return '<p>Network access details are unavailable.</p>';
    return (
      '<p>Consoles open Maestro. Workers run agents. Revoking access disconnects that device.</p>' +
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
    if(op==="machineUpdate"||op==="machineCancel"){
      const h=state.machines.find(row=>row.id===id);
      request("POST","operations",{action:"machine_update",host:id,digest:h.update.digest,
        cancel:op==="machineCancel"?h.update.request:""}).then(()=>refresh(true)).catch(e=>toast(e.message));
      return true;
    }
    if(op==="newDev"){developer(id);return true;}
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
        !document.body.classList.contains("ms-open") && document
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
      if(!modal.open)refresh();
    }
    connect();
    window.addEventListener("online",resume);
    document.addEventListener("visibilitychange",resume);
    window.addEventListener("pageshow",e=>{if(e.persisted)resume();});
    modal.addEventListener("close", () => {
      if ($("#inviteCode")) modal.replaceChildren();
    });
  });
  return {summary,settings,modelDraft,observations,cliPage,cliData,cliGroups,cliLabel,idleLabel,cliLink,agentCLI,availableCLIs,cliCount,workforce,profile, request, api, action, assign, machines, account };
})();
