/* Captain controls. The hub calculates the preview and applies the reviewed version. */
window.leaderDesk = (() => {
  const request = (method,path,data) => window.maestroNetwork.request(method,path,data);
  const labels = {github_sprint:"Source release",github_issue:"GitHub issue",create_project:"Create project",edit_project:"Edit project",project_status:"Change project status",create_agent:"Create agent",runtime:"Manage runtime",assign:"Assign work",reassign:"Reassign work",retry:"Retry assignment",close:"Close assignment",milestone:"Propose milestone",decision:"Record decision",note:"Add project note",learn:"Save guidance"};
  const fields={repo:"Repository reference",job:"Assignment",level:"Effort",team:"Team members",goal:"Objective",runtime:"Runtime",text:"Text",action:"Action",model:"Model ID"};
  const scopeLabels={preference:"Workspace preference",practice:"Leader practice",project:"Project convention"};
  const label=k=>fields[k]||k[0].toUpperCase()+k.slice(1).replaceAll("_"," ");
  const person=id=>A[id]?.name||"Former Leader";
  const project=id=>P[id]?.name||"Workspace";
  const leadOptions=()=>workspaceLeaders();
  const cmd=(op,text,id="",cls="")=>'<button type="button" data-lp="'+op+'" data-ref="'+esc(id)+'" class="'+cls+'">'+esc(text)+'</button>';
  const stamp=t=>new Date(t*1000).toLocaleString([], {month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
  const queue=()=>state.leadership;
  const pending=()=>queue()?.pending?.length||0;
  const waiting=()=>pending()+Object.values(state.talk.plans).flat().filter(x=>x.status==="Proposed").length;
  function badge(){
    const n=waiting(),count=n+(window.maestroSession?.count()||0);
    return '<span class="tc-count" data-v2-count="'+n+'" '+(count?"":"hidden")+'>'+count+'</span>';
  }
  function chatButton(){
    return '<a class="lp-short" href="#approvals" aria-label="Approvals, '+waiting()+' pending" title="Approvals">'+ico("list-checks")+badge()+'</a>';
  }
  function inline(id){
    if(!id)return "";
    const r=[...queue().pending,...queue().recent].find(x=>x.id===id);
    return '<button type="button" class="lp-inline" data-lp="read" data-ref="'+esc(id)+'">'+ico("list-checks")+'<span><b>'+esc(r?.summary||"View proposal")+'</b><small>'+esc(r?.status==="Pending"?"Review proposal":r?.status||"Open record")+'</small></span>'+ico("chevron-right")+'</button>';
  }
  function nav(){
    const a=document.querySelector('nav a[href="#approvals"]');
    if(a)a.insertAdjacentHTML("beforeend",badge());

  }
  function row(r){
    return '<button type="button" class="lp-row" data-lp="read" data-ref="'+esc(r.id)+'"><div class="grow"><b>'+esc(r.summary)+'</b><small>'+esc(person(r.leader))+' · '+esc(project(r.scope))+' · '+workspaceUX.when(r.updated)+'</small></div>'+pill(r.status,r.status==="Applied"?"good":r.status==="Pending"?"warn":"")+ico("chevron-right")+'</button>';
  }
  function screen(){
    const tab=location.hash.split("/")[1]||"pending", q=queue();
    const tabs=[["pending",'Pending (<span data-v2-total>'+(waiting()+(window.maestroSession?.count()||0))+'</span>)'],["history","History"],["lessons","Guidance"]];
    const head=title("Approvals","Review agent requests, Leader proposals and milestones.","")+
      '<div class="tc-tabs lp-tabs">'+tabs.map(([k,t])=>'<a class="'+(tab===k?"selected":"")+'" '+(tab===k?'aria-current="page"':'')+' href="#approvals/'+k+'">'+t+'</a>').join("")+'</div>';
    if(tab==="lessons"){
      return head+panel("Approved guidance",q.lessons.slice().reverse().map(x=>
        '<button type="button" class="lp-row" data-lp="lesson" data-ref="'+esc(x.id)+'"><div class="grow"><b>'+esc(scopeLabels[x.scope])+'</b><p>'+esc(x.preview)+'</p><small>'+esc(project(x.project))+' · '+esc(person(x.leader))+'</small></div>'+ico("chevron-right")+'</button>').join("")||empty("Approved lessons will appear here."),cmd("learn","Add guidance","","link"));
    }
    if(tab==="history")return head+panel("Recent decisions",q.recent.map(row).join("")||empty("No proposals decided yet."));
    const plans=Object.values(P).flatMap(p=>(state.talk.plans[p.id]||[]).filter(x=>x.status==="Proposed").map(x=>
      '<a class="line" href="#'+esc(p.id)+'/roadmap"><div class="grow"><b>'+esc(x.text)+'</b><small>'+esc(p.name)+' · Review on Roadmap</small></div>'+ico("chevron-right")+'</a>'));
    return head+'<div id="ux-requests">'+(window.maestroSession?.requests()||"")+'</div>'+(q.pending.length?panel("Proposals",q.pending.map(row).join("")):"")+
      (plans.length?panel("Roadmap proposals",plans.join("")):"")+
      (!waiting()?panel("No pending proposals",'<div class="pad">Changes that need your approval will appear here. <a class="link" href="#approvals/history">View past decisions</a></div>'):"");
  }
  const value=v=>esc(Array.isArray(v)?v.join(", ")||"None":v===""?"Empty":String(v));
  function effect(e,i){
    const before=e.before, after=e.after;
    return '<section class="lp-step"><h3>'+ (i+1)+'. '+esc(labels[e.op])+'</h3><small>'+esc(e.target)+'</small><dl>'+
      Object.entries(after).filter(([k,v])=>v!==""||k in before).map(([k,v])=>'<dt>'+esc(label(k))+'</dt><dd>'+
        (k in before && JSON.stringify(before[k])!==JSON.stringify(v)?'<del>'+value(before[k])+'</del> → ':'')+value(v)+'</dd>').join("")+
      Object.entries(before).filter(([k])=>!(k in after)).map(([k,v])=>'<dt>'+esc(label(k))+'</dt><dd>'+value(v)+'</dd>').join("")+
      '</dl>'+(e.warning?'<p class="lp-warning">'+esc(e.warning)+'</p>':"")+'</section>';
  }
  let current, catalog, editing, nonce=0;
  function showPanel(title,html){
    show(title,'<div class="lp-body">'+html+'</div>',"");
    modal.querySelector("form").onsubmit=e=>e.preventDefault();
  }
  function details(r){
    current=r;
    const open=r.status==="Pending";
    const sprint=open&&r.actions[0].op==="github_sprint";
    const links=(r.results||[]).map(x=>x.commit?'<a class="link" target="_blank" rel="noopener noreferrer" href="https://github.com/jmiedreich-ux/Maestro/commit/'+esc(x.commit)+'">View commit '+esc(x.commit.slice(0,10))+'</a>':x.repository?'<a class="link" href="#issues/'+esc(x.repository.split('/')[1])+'/issue/'+x.number+'">Open GitHub issue #'+x.number+'</a>':x.project?'<a class="link" href="#'+esc(x.project)+'">Open project</a>':x.agent?'<a class="link" href="#'+esc(x.agent)+'">Open agent</a>':x.job?'<a class="link" href="#'+esc(state.jobs[x.job]?.project||"projects")+'/assignments">Open assignments</a>':x.lesson?'<a class="link" href="#approvals/lessons">View guidance</a>':"");
    const history=(r.revisions||[]).map(x=>'<details><summary>Version '+x.version+' · '+esc(x.summary)+'</summary>'+x.actions.map(a=>'<p>'+esc(labels[a.op])+' · '+Object.entries(a).filter(([k,v])=>k!=="op" && v!=="").map(([k,v])=>esc(label(k))+' '+value(v)).join(' · ')+'</p>').join("")+'</details>').join("");
    showPanel(open?"Review proposal":r.status,
      '<h3>'+esc(r.summary)+'</h3><p>'+esc(person(r.leader))+' · '+esc(r.source)+' · Version '+r.version+'</p>'+
      (open?'<small>Review '+r.effects.length+' '+(r.effects.length===1?'step':'steps')+'. Actions appear below the changes.</small>':'')+
      r.effects.map(effect).join("")+history+
      (sprint?'<div id="gh-files">'+window.githubDesk.loading()+'</div>':"")+
      (open?'<div class="lp-buttons">'+cmd("reject","Reject","","danger")+(sprint?'':cmd("edit","Modify"))+cmd("approve",sprint?"Approve & push":"Approve & apply","","primary")+'</div>':
       '<p>'+esc(r.status==="Sending"||r.status==="Check GitHub"?"Verify on GitHub before retrying. Approved":r.status)+' by '+esc(r.reviewed_by)+' · '+esc(stamp(r.updated))+'</p><div class="actions">'+[...new Set(links)].join("")+'</div>'));
    modal.querySelector(".lp-body").dataset.review=r.id;
    if(sprint)inspectSprint(r);
  }
  async function inspectSprint(r){
    const root=modal.querySelector("#gh-files"),apply=modal.querySelector('[data-lp="approve"]');
    const read=i=>request("GET","github/network/review/"+r.id+"/"+r.version+"/"+i);
    apply.disabled=true;
    try{
      const {files}=await read(-1);
      root.innerHTML='<b>'+files.length+' changed files</b>'+files.map(f=>'<details><summary>'+esc(f)+'</summary><pre class="gh-patch"></pre></details>').join("");
      root.querySelectorAll("details").forEach((el,i)=>el.ontoggle=async()=>{
        const pre=el.querySelector("pre");
        if(!el.open||pre.dataset.ready)return;
        pre.innerHTML=window.githubDesk.loading();
        try{pre.textContent=(await read(i)).patch;pre.dataset.ready="1";}catch(e){pre.textContent=e.message;}
      });
      apply.disabled=false;
    }catch(e){root.textContent=e.message;}
  }
  function options(items,selected,blank){
    return (blank?'<option value="">Select…</option>':'')+items.map(([k,v])=>'<option value="'+esc(k)+'"'+(k===selected?' selected':'')+'>'+esc(v)+'</option>').join("");
  }
  function fieldFor(k,spec,d,i){
    const v=d[k]??"", must=spec.required?" required":"", title=label(k), max=spec.maxLength?' maxlength="'+spec.maxLength+'"':"";
    const agents=Object.values(A).filter(a=>a.enabled);
    const earlier=editing.actions.slice(0,i);
    const projects=Object.values(P).filter(p=>p.lead===editing.leader && p.status!=="archived" && (!editing.scope||p.id===editing.scope));
    const projectList=projects.map(p=>[p.id,p.name]).concat(earlier.filter(x=>x.op==="create_project"&&x.name).map(x=>[x.name,x.name+" (new)"]));
    const agentList=agents.map(a=>[a.id,a.name]).concat(earlier.filter(x=>x.op==="create_agent"&&x.name).map(x=>[x.name,x.name+" (new)"]));
    let list=spec.enum?.map(x=>[x,k==="scope"?scopeLabels[x]:x||"Default"]);
    if(k==="project") list=projectList;
    if(k==="agent"&&d.op==="assign")return '<input type="hidden" name="agent" value="'+esc(v)+'"><small>Project Leader</small>';
    if(k==="agent")list=d.op==="reassign"?agentList.filter(([id])=>A[id]?.role!=="Director of Engineering Excellence"):agentList;
    if(k==="job")list=Object.values(state.jobs).filter(j=>["queued","attention"].includes(j.state)).map(j=>[j.id,project(j.project)+" · "+j.task.slice(0,85)]);
    const normalize=(raw,items)=>items.find(([id,name])=>id===raw||name.toLowerCase()===String(raw).toLowerCase())?.[0]||raw;
    if(k==="updated"&&v)return '<input type="hidden" name="updated" value="'+esc(v)+'">';
    if(k==="team"){
      const selected=new Set((v||[]).map(x=>normalize(x,agentList)));
      const optional=d.op==="edit_project";
      const team=agentList.filter(([id])=>id!==editing.leader).map(([id,name])=>'<label class="check"><input type="checkbox" name="team" value="'+esc(id)+'"'+(selected.has(id)?' checked':'')+'>'+esc(name)+'</label>').join("");
      return '<fieldset class="lp-team"><legend>Team members</legend>'+
        (optional?'<label class="check"><input type="checkbox" name="replaceTeam"'+(Array.isArray(d.team)?' checked':'')+'>Replace current team</label>':'')+
        '<small>The Leader stays on the team.</small>'+team+'</fieldset>';
    }
    let control;
    if(list){
      let sel=normalize(v,list);
      if(sel&&!list.some(x=>x[0]===sel))list.unshift([sel,sel]);
      control='<select name="'+k+'"'+must+'>'+options(list,sel,!spec.required||!sel)+'</select>';
    }else if(["body","goal","text","rules","notes","skills","task"].includes(k)){
      control='<textarea rows="2" name="'+k+'"'+must+max+'>'+esc(v)+'</textarea>';
    }else control='<input name="'+k+'" value="'+esc(v)+'"'+must+max+'>';
    return '<label>'+esc(title)+(spec.required?"":" (optional)")+control+'</label>';
  }
  function renderEdit(){
    const who=editing.id?'<small>Leader · '+esc(person(editing.leader))+'</small>':
      '<label>Leader<select name="leader" required>'+options(leadOptions().map(a=>[a.id,a.name]),editing.leader,false)+'</select></label>';
    showPanel(editing.id?"Modify proposal":editing.actions.length===1&&editing.actions[0].op==="learn"?"Add guidance":"New proposal",
      who+'<label>Summary<input required maxlength="180" name="summary" value="'+esc(editing.summary)+'"></label>'+
      editing.actions.map((d,i)=>'<section class="lp-step lp-editor" data-step="'+i+'"><div class="row"><h3>Step '+(i+1)+'</h3>'+
        (editing.actions.length>1?cmd("remove","Remove",i,"link"):"")+'</div><label>Operation<select class="lp-type">'+options(Object.keys(catalog).map(k=>[k,labels[k]]),d.op,false)+'</select></label>'+
        Object.entries(catalog[d.op]).map(([k,spec])=>fieldFor(k,spec,d,i)).join("")+'</section>').join("")+
      '<div class="lp-add"><label>Add a step<select name="operation">'+options(Object.keys(catalog).map(k=>[k,labels[k]]),"",true)+'</select></label>'+cmd("add","Add")+'</div>'+
      '<small>Save to preview the exact changes. Nothing runs until you approve.</small>'+
      '<div class="lp-buttons">'+cmd("save",editing.id?"Save and review":"Review changes","","primary")+'</div>');
    modal.querySelectorAll(".lp-editor").forEach(section=>{
      const apply=()=> {
        const op=editing.actions[section.dataset.step].op;
        const hide=(k,flag)=>{const el=section.querySelector('[name="'+k+'"]');if(el){el.disabled=flag;el.closest('label').hidden=flag;}};
        const get=k=>section.querySelector('[name="'+k+'"]');
        if(op==="learn")hide("project",get("scope").value!=="project");
        if(op==="runtime")["runtime","model","level"].forEach(k=>hide(k,get("action").value!=="apply"));
        if(get("replaceTeam"))section.querySelectorAll('[name="team"]').forEach(x=>x.disabled=!get("replaceTeam").checked);
      };
      section.querySelector(".lp-type").onchange=event=>{
        collect();
        const index=Number(section.dataset.step);
        editing.actions[index]={op:event.target.value};
        renderEdit();
        modal.querySelector('[data-step="'+index+'"]').scrollIntoView({block:"nearest"});
      };
      section.addEventListener('change',apply);apply();
    });
    const lead=modal.querySelector('[name="leader"]');
    if(lead)lead.onchange=()=>{collect();renderEdit();};
  }
  function collect(){
    editing.leader=modal.querySelector('[name="leader"]')?.value||editing.leader;
    editing.summary=modal.querySelector('[name="summary"]').value;
    editing.actions=Array.from(modal.querySelectorAll(".lp-editor"),(section,i)=>{
      const old=editing.actions[i], d={op:old.op};
      if(old.work_project)Object.assign(d,{work_project:old.work_project,work_stage:old.work_stage,work_sprint:old.work_sprint});
      for(const el of section.querySelectorAll('[name]')){
        const k=el.name;
        if(el.disabled||k==="replaceTeam"||k==="team")continue;
        if(el.value || (k in old && ["notes","rules","repo","skills"].includes(k)))d[k]=el.value;
      }
      if(d.op==="assign")d.agent=editing.leader;
      if(d.op==="create_project"||section.querySelector('[name="replaceTeam"]')?.checked)
        d.team=Array.from(section.querySelectorAll('[name="team"]:checked'),x=>x.value);
      return d;
    });
  }
  async function handle(op,id){
    const n=++nonce;
    if(op==="read"){
      const r=await request("GET","leader/reviews/"+id);
      if(n===nonce)details(r);
      return;
    }
    if(op==="lesson"){
      const x=await request("GET","leader/lessons/"+id);
      if(n===nonce)showPanel(scopeLabels[x.scope],'<p>'+esc(project(x.project))+' · '+esc(person(x.leader))+'</p><div class="text">'+esc(x.text)+'</div><p>Retiring this guidance removes it from future Leader context. The decision record stays in History.</p>'+cmd("retire","Retire guidance",id,"danger"));
      return;
    }
    if(op==="retire"){
      await request("DELETE","leader/lessons/"+id);
      modal.close(); await refresh(true);toast("Guidance retired.");return;
    }
    if(["edit","new","learn"].includes(op)){
      catalog ||= await request("GET","leader/catalog");
      if(n!==nonce)return;
      if(op!=="edit"&&!leadOptions().length)throw Error("Enable a Leader in Workforce first.");
      editing=op==="edit"?structuredClone(current):{leader:leadOptions()[0].id,summary:"",actions:[op==="learn"?{op:"learn",scope:"preference"}:{op:"create_project",priority:"Normal"}]};
      renderEdit(); return;
    }
    if(op==="add"||op==="remove"){
      collect();
      if(op==="remove") editing.actions.splice(Number(id),1);
      else {
        const value=modal.querySelector('[name="operation"]').value;
        if(!value)throw Error("Choose the next step first.");
        if(editing.actions.length>=12)throw Error("Use another proposal for more than 12 steps.");
        editing.actions.push({op:value});
      }
      renderEdit();
      modal.querySelector(".lp-add").scrollIntoView({block:"end"});return;
    }
    if(op==="save"){
      if(!modal.querySelector("form").reportValidity())return;
      collect();
      const proposal={summary:editing.summary,actions:editing.actions};
      const r=editing.id?await request("PUT","leader/reviews/"+editing.id,{version:editing.version,action:"revise",proposal}):
        await request("POST","leader/reviews",{leader:editing.leader,proposal});
      await refresh(true);
      if(n===nonce)details(r);return;
    }
    if(op==="reject"||op==="approve"){
      const r=await request("PUT","leader/reviews/"+current.id,{action:op,version:current.version});
      if(r.actions?.[0]?.op==="github_issue")window.workDesk?.invalidate();
      if(r.placement_error)toast(r.placement_error);
      await refresh(true);
      if(n===nonce)details(r);
    }
  }
  document.addEventListener("click",async e=>{
    if(e.target.closest('.lp-body a'))modal.close();
    const b=e.target.closest("[data-lp]");
    if(!b||b.disabled)return;
    const controls=modal.open?Array.from(modal.querySelectorAll('[data-lp]')):[b];
    controls.forEach(x=>x.disabled=true);
    try { await handle(b.dataset.lp,b.dataset.ref); }
    catch(error) {
      if(modal.open) {
        const err=modal.querySelector("#err");err.textContent=error.message;err.scrollIntoView({block:"nearest"});
      } else toast(error.message);
    } finally {controls.forEach(x=>x.disabled=false);}
  });
  async function draft(leader,summary,step){
    const r=await request("POST","leader/reviews",{leader,proposal:{summary:summary.slice(0,180),actions:[step]}});
    await refresh(true);details(r);
  }
  function reading(){
    const id=modal.open&&modal.querySelector(".lp-body")?.dataset.review;
    if(id)return {id,y:modal.scrollTop,version:current.version,expanded:[...modal.querySelectorAll("details[open]")].map(x=>x.querySelector("summary")?.textContent)};
  }
  async function resume(saved){
    const hash=location.hash;
    const n=++nonce;
    try{
      const r=await request("GET","leader/reviews/"+encodeURIComponent(saved.id));
      if(n!==nonce||hash!==location.hash||modal.open)return;
      details(r);
      if(r.version!==saved.version)return;
      const restore=()=>{
        if(modal.querySelector(".lp-body")?.dataset.review!==r.id)return;
        for(const el of modal.querySelectorAll("details"))
          if(saved.expanded.includes(el.querySelector("summary")?.textContent))el.open=true;
        modal.scrollTop=saved.y;
      };
      restore();
      const files=modal.querySelector("#gh-files");
      if(files){
        const observer=new MutationObserver(()=>{observer.disconnect();restore()});
        observer.observe(files,{childList:true});
      }
    }catch(e){toast(e.message);}
  }
  return {screen,nav,inline,chatButton,pending,waiting,draft,reading,resume};
})();
