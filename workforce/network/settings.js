// The settings screens use the same operations and version checks as the agent tools.
window.maestroSettings=(()=>{
  const network=window.maestroNetwork;
  const ops=()=>state.operations||{};
  const desktops=matchMedia("(min-width:801px) and (pointer:fine), (min-width:1024px)");
  const desktop=()=>desktops.matches;
  const parts=()=>location.hash.slice(1).split("/");
  const entries=Object.entries;
  const navigate=(url,text)=>'<a class="pf-go" href="'+esc(url)+'">'+esc(text)+ico("chevron-right")+'</a>';
  const action=(name,text,id="",cls="link")=>'<button type="button" class="'+cls+'" data-pref="'+name+'" data-key="'+esc(id)+'">'+esc(text)+'</button>';
  const row=(label,detail,end="",icon="")=>'<div class="pf-row">'+(icon?'<span class="pf-icon">'+ico(icon)+'</span>':"")+
    '<div><b>'+esc(label)+'</b>'+(detail?'<small>'+esc(detail)+'</small>':"")+'</div>'+end+'</div>';
  const card=(label,content,end="")=>'<section class="pf-card">'+(label?'<div class="pf-bar"><h3>'+esc(label)+'</h3>'+end+'</div>':"")+content+'</section>';
  const intro=(name,sub)=>'<h2>'+esc(name)+'</h2><p>'+esc(sub)+'</p>';
  const note=t=>'<p class="pf-note">'+esc(t)+'</p>';
  const api=(data,path="operations")=>network.request("POST",path,data);
  const documentFor=key=>api({key},"operations/document");
  async function finish(message){
    const form=modal.querySelector("form");
    await refresh(true);
    if(form?.isConnected&&modal.open)modal.close();
    toast(message);
  }
  function checkRoute(){
    if(desktop())return;
    const [page,sub]=parts();
    if(page==="settings"||(Object.hasOwn(P,page)&&sub==="settings")){
      history.replaceState(null,"",page==="settings"?"#messages":"#"+page);
    }
  }
  let hiddenForm;
  desktops.addEventListener("change",()=>{
    if(!desktop()&&document.querySelector('#modal[open] .pf-system')){
      hiddenForm=modal.querySelector("form");
      modal.close();
    }else if(desktop()&&hiddenForm?.isConnected&&!modal.open){
      modal.showModal();
      hiddenForm=null;
    }
    if(typeof state!=="undefined"&&state)paint();
  });
  function layout(root,sections,current,label,footer=""){
    const active=sections.find(([id])=>id===current)||sections[0];
    return '<div class="pf"><nav class="pf-nav" aria-label="'+esc(label)+'"><h3>'+esc(label)+'</h3>'+
      sections.map(([id,text,icon])=>'<a href="'+esc(root+(id?"/"+id:""))+'" '+(id===active[0]?'aria-current="page"':'')+'>'+ico(icon)+esc(text)+'</a>').join("")+footer+
      '</nav><div class="pf-content">'+active[3]()+'</div></div>';
  }
  // The desktop settings frame is shared by all three entry points.
  function workspace(){return note("Open Settings from the desktop menu.");}
  function project(){return note("Open project settings on desktop.");}
  const handbookHelp="Your shared notes for the workspace. Specialist reviews can use the opening section. For instructions a project team needs in chat, use the project’s team instructions.";
  function handbook(){
    return title("Workspace handbook",handbookHelp,desktop()?btn("handbook","Edit Markdown","pencil","primary"):"")+
      card("",prose(state.handbook||"Add working agreements or quality expectations for the team."));
  }
  function editHandbook(){
    if(desktop())location.hash="settings/handbook";
  }
  function writing(){
    const helper=ops().writing;
    if(!helper)return note("Refresh Maestro to see your writing model.");
    const provider=helper.cloud?"Cloud":"Local on the AI Box";
    return intro("Help with AI","Choose the model that helps you write and review text. Your agents keep their own models.")+
      card("Writing model",row(helper.model,[provider,helper.effort&&helper.effort+" effort"].filter(Boolean).join(" · "),
        action("writing","Change model","","primary"),"orbit")+
        row("Available models","Only approved models available on the AI Box appear in the picker.",navigate("#settings/models","Manage models")))+
      card("What the helper reads",row("The text you choose","Select a passage or use the entire field. The helper sees your request and the text you ask it to work on.")+
        row("Relevant guidance","Open Sources to see the actual text. A project can add its team instructions, Leader Rules and current decisions. Roles, handbooks and assigned guides depend on what you edit.")+
        row("Possible conflicts","Check for conflicts to compare your draft with selected sources. Review any differences and decide which wording to keep."))+
      note("Cloud models receive your request and selected material only when you confirm. Usage may be billed. Use in draft lets you review the change before saving.");
  }
  async function editWriting(){
    const previous=ops().writing;
    const info=await network.request("GET","specialists/catalog");
    if(!desktop()||parts()[1]!=="writing")return;
    const models=info.enabled;
    if(!models.length)throw Error("Enable an available model in Settings first.");
    const available=models.includes(previous.model);
    const sections=[["AI Box",m=>info.local.includes(m)],["Codex",m=>m.startsWith("Codex / ")],["Claude",m=>m.startsWith("Claude / ")]];
    const options=sections.map(([name,filter])=>{
      const items=models.filter(filter);
      return items.length?'<optgroup label="'+name+'">'+items.map(m=>'<option value="'+esc(m)+'" '+(m===previous.model?"selected":"")+'>'+esc(m)+'</option>').join("")+'</optgroup>':"";
    }).join("");
    show("Writing model",'<p>Used only by Help with AI.</p>'+
      (!available?'<p>'+esc(previous.model)+' is unavailable. Choose a replacement.</p>':"")+
      '<label>Model<select name="model" required>'+(!available?'<option value="">Choose a model</option>':"")+options+'</select></label>'+
      '<label id="mw-effort">Reasoning effort<select name="effort"></select></label><small id="mw-advice"></small>',"Save model",async d=>{
        await api({action:"model",model:d.model,effort:d.effort||"",version:previous.version},"operations/writing");
        await finish("Writing model saved.");
      });
    const {model,effort}=modal.querySelector("form").elements;
    function sync(){
      const m=model.value,levels=info.levels[m]||[],old=m===previous.model?previous.effort:"";
      const stale=old&&!levels.includes(old);
      effort.closest("label").hidden=!levels.length&&!stale;
      effort.innerHTML='<option value="">Model default</option>'+levels.map(v=>'<option '+(v===old?"selected":"")+'>'+esc(v)+'</option>').join("");
      modal.querySelector("#mw-advice").textContent=(stale?"The saved effort is unavailable. Check the new effort before saving. ":"")+
        (!m?"":info.local.includes(m)?"Your writing stays on the AI Box.":"You’ll confirm before sending text and selected sources to this provider. Usage may be billed.");
    }
    model.onchange=sync;sync();
  }
  function leadershipValues(def,pid,local){
    const inherited=pid?def.choices[""]||{}:{};
    return entries(def.fields).map(([id,f])=>{
      const key=pid?(window.maestroGuidance.canEdit(id,"project")&&local[id]||window.maestroGuidance.inherit(id,P[pid],inherited)):local[id];
      const [label,instruction]=f.choices[key]||["Leader decides",""];
      const from=local[id]&&(!pid||window.maestroGuidance.canEdit(id,"project"))?(pid?"This project":"Workspace"):pid?"Inherited":"No preference";
      return {id,f,label,instruction,from};
    });
  }
  function leadershipPreview(def,values){
    const active=values.filter(v=>v.instruction);
    if(!active.length)return note("No extra instructions. Existing team instructions and Leader Rules still apply.");
    return '<div class="pf-lead-preview"><b>'+esc(def.heading)+'</b><p>'+esc(def.intro)+'</p><ul>'+
      active.map(v=>'<li>'+esc(v.instruction)+'</li>').join("")+'</ul></div>';
  }
  const policies={
    projects:["Projects per agent","How many projects an agent can work on at once. Its profile can also limit this."],
    parallel:["Workers per assignment","How many agents can work on one assignment at the same time."],
    assignments:["Concurrent assignments","Checks how many assignments are running across the workspace when this project starts work."],
    routing:["Temporary model changes","Allow a different approved model for a single task. The saved profile stays the same."],
    allowed:["Models for a task","Only these models can be selected temporarily. Each must be available on the machine."],
    escalate:["Switch providers","Allow a task to use a different provider. Cloud providers may charge for use."],
    effort:["Maximum effort","The highest reasoning effort allowed for a temporary model."],
  };
  function resolved(pid,key){
    const {defaults,policies,standards}=ops(),local=policies[pid]||{},base=pid?policies[""]||{}:{};
    const custom=Object.hasOwn(local,key);
    const actual=standards.projects?.[pid]?.[key];
    if(pid&&actual)return {...actual,custom,from:"From "+actual.owner.toLowerCase()+(actual.varies?" · Varies by agent":"")};
    return {value:custom?local[key]:base[key]??defaults[key],parent:base[key]??defaults[key],
      from:custom?(pid?"Project override":"Workspace setting"):pid?"From workspace":"Built-in default",custom};
  }
  const display=x=>Array.isArray(x)?x.join(", ")||"None":typeof x==="boolean"?x?"On":"Off":x===0?"No limit":x||"Default";
  function work(pid){
    const cfg=ops().system;
    const group=keys=>keys.map(key=>{
      const {value,parent,from,custom,conflicts=[],varies}=resolved(pid,key);
      const detail=[policies[key][1],custom?"Clearing this exception restores "+display(parent)+".":"",
        varies?"Showing the Leader’s value. Check each profile for individual values.":"",...conflicts].filter(Boolean).join(" ");
      return row(policies[key][0],ops().standards.modes[window.maestroGuidance.rule(key).mode]+" · "+detail,'<div class="pf-value"><b>'+esc(display(value))+'</b><small>'+from+'</small></div>'+
        (!pid||P[pid].status!=="archived"&&(custom||window.maestroGuidance.canEdit(key,"project"))?action("policy",custom?"Edit":"Change",key):""));
    }).join("");
    return intro("Work & reviews",pid?"This project inherits each agent’s settings. Project exceptions apply to this project only.":"Set shared limits and choose the starting values for new work. These limits do not apply to ordinary chat.")+
      (cfg?card("Workspace only",row("Assignments per project","Counts distinct assignments running inside each project.",'<b>'+display(cfg.assignments_per_project)+'</b>')+
        row("Review timeout","Applies to independent reviews and skill tests.",'<b>'+(cfg.review_seconds%60===0?cfg.review_seconds/60+' minutes':cfg.review_seconds+' seconds')+'</b>')+
        row("Advisory roles",cfg.advisory_roles.join(", ")||"None")+
        row("Leader actions","Commands available in conversations with the Captain.",'<b>'+cfg.leader_actions.length+' enabled</b>'),
        pid?navigate("#settings/work","Workspace rules"):action("system","Edit rules")):note("Workspace rules are unavailable. No values were reset."))+
      card("Assignment capacity · "+(pid?"Project choices":"Workspace choices"),group(["projects","parallel","assignments"]))+
      card("Temporary models · "+(pid?"Project choices":"Workspace choices"),group(["routing","allowed","escalate","effort"]));
  }
  const numeric=(name,label,value,min=0)=>'<label>'+esc(label)+'<input type="number" step="1" name="'+name+'" required min="'+min+'" value="'+Number(value)+'"></label>';
  function changePolicy(key){
    const pid=route==="settings"?"":route, o=ops(), scope=pid?P[pid].name:"Workspace";
    const {value,parent,custom}=resolved(pid,key);
    const [title,help]=policies[key],inherit=pid?"the agent":"built-in default";
    const fixed=pid&&!window.maestroGuidance.canEdit(key,"project");
    let input;
    if(typeof value==="number")input=numeric("value","Limit",value)+'<small>Zero removes this limit.</small>';
    else if(typeof value==="boolean")input=select("value","Setting",[{id:"true",name:"On"},{id:"false",name:"Off"}],String(value));
    else if(key==="effort"){
      input=select("value","Effort",["default","minimal","low","medium","high","xhigh","max"],value||"default");
    }else{
      const supported=new Set(vals(A).flatMap(a=>Object.values(a.control?.catalog||{}).flatMap(t=>Object.keys(t.models))));
      const models=new Set([...supported,...value]);
      input=Array.from(models,m=>check("model",m+(supported.has(m)?"":" · saved, unavailable"),esc(m),value.includes(m))).join("")||"<p>No approved models reported.</p>";
    }
    const options='<label class="pf-choice"><input type="radio" name="mode" value="inherit" '+(custom&&!fixed?"":"checked")+'>Inherit from '+inherit+' · '+esc(display(parent))+'</label>'+
      '<label class="pf-choice"><input type="radio" name="mode" value="custom" '+(fixed?"disabled":custom?"checked":"")+'>Set for '+esc(scope)+'</label>';
    show(title,'<div class="pf-form pf-system"><p>'+esc(help)+'</p>'+options+'<fieldset '+(custom&&!fixed?"":"disabled")+'>'+input+'</fieldset></div>',"Save",async(d,f)=>{
      const settings={...o.policies[pid]};
      if(d.mode==="inherit")delete settings[key];
      else settings[key]=key==="allowed"?f.getAll("model"):typeof value==="number"?Number(d.value):typeof value==="boolean"?d.value==="true":d.value==="default"?"":d.value;
      await api({action:"policy",project:pid,version:o.revision,settings});
      await finish("Saved for "+scope+".");
    });
    const form=modal.querySelector("form");
    form.addEventListener("change",()=>form.querySelector("fieldset").disabled=form.elements.mode.value!=="custom");
  }
  const sourceFields=[
    ["files","Changed files","Maximum files per handoff. Zero removes the limit."],
    ["file_bytes","Size per file","Maximum bytes in each changed text file."],
    ["verification_seconds","Time per command","Seconds allowed for each isolated check."],
    ["syntax_checks","Check syntax","Check supported file types for structural errors."],
    ["repository_hook","Run project checks","Run the repository’s verification script when present."]
  ];
  function source(){
    const cfg=ops().source;
    return intro("Source checks","Workspace only. These checks run when the server verifies a source handoff. They leave Git permissions unchanged.")+
      (cfg?card("File and verification limits",sourceFields.map(([k,name,desc])=>row(name,desc,"<b>"+esc(display(cfg[k]))+"</b>")).join(""),action("source","Edit checks")):
        note("Source checks could not be read. The existing configuration has been left intact. Restore the last valid settings before editing."));
  }
  const commands={schedule:"Queue new work",defer:"Move existing work",begin:"Begin work",resume:"Resume work",relay:"Pass instructions to a session",start_sprint:"Start the next sprint",close:"Close a conversation"};
  const fence=String.fromCharCode(96).repeat(3);
  async function changeRules(mode,pid){
    const at=location.hash;
    const doc=await documentFor(mode==="source"?"Source check":"System");
    if(!desktop()||location.hash!==at)return;
    const parts=doc.body.split(fence),cfg=JSON.parse(parts[1].slice(5));
    let form,name;
    if(mode==="source"){
      name="Source checks";
      form=sourceFields.map(([key,label,help])=>(typeof cfg[key]==="boolean"?check(key,label,"on",cfg[key]):numeric(key,label,cfg[key],key==="files"?0:1))+'<small>'+esc(help)+'</small>').join("");
    }else if(mode==="access"){
      name="Source access";
      form='<p>'+esc(doc.projects[pid])+'</p>'+check("locked","Read only","on",cfg.read_only_projects.includes(pid))+
        '<small>Prevent source changes through Maestro assignments for this project. This does not change permissions on the machine or in GitHub.</small>';
    }else{
      name="Workspace rules";
      form=numeric("assignments_per_project","Assignments per project",cfg.assignments_per_project)+'<small>Zero removes this limit.</small>'+
        numeric("review_seconds","Review timeout in seconds",cfg.review_seconds,1)+
        '<fieldset><legend>Advisory roles</legend>'+Array.from(new Set([...cfg.advisory_roles,...vals(A).map(a=>a.role),...(state.specialists||[]).map(a=>a.role)]),r=>check("advisory_roles",r,esc(r),cfg.advisory_roles.includes(r))).join("")+'</fieldset>'+
        '<small>These roles can advise and review work. They are excluded from execution assignments.</small><h3>Leader actions</h3><small>Commands available in conversations with the Captain.</small>'+
        doc.actions.map(id=>check("command",commands[id]||id,esc(id),cfg.leader_actions.includes(id))).join("");
    }
    show(name,'<div class="pf-system pf-form">'+form+'</div>',"Save",async(d,f)=>{
      if(mode==="source")for(const [key] of sourceFields)cfg[key]=typeof cfg[key]==="boolean"?!!d[key]:Number(d[key]);
      else if(mode==="access"){
        const ids=new Set(cfg.read_only_projects);
        if(d.locked)ids.add(pid);else ids.delete(pid);
        cfg.read_only_projects=[...ids];
      }else{
        cfg.leader_actions=f.getAll("command");
        cfg.advisory_roles=f.getAll("advisory_roles");
        cfg.assignments_per_project=Number(d.assignments_per_project);
        cfg.review_seconds=Number(d.review_seconds);
      }
      parts[1]="json\n"+JSON.stringify(cfg,null,2)+"\n";
      await saveFile(doc,parts.join(fence));
    });
  }
  // Each entry describes its actual reader. Reference text is never described as a permission.
  const docs={
    Common:["Common guidance","Specialists read this with their role guide. You can see it on the Context tab of an agent’s profile."],
    Review:["Independent review","Guides specialists as they compare the evidence with the objective and report risks to the Leader."],
    "Engineering judgment":["Engineering judgment","Helps reviewers distinguish an unmet goal from a documented limitation or an opportunity to improve."],
    "Second opinion":["Librarian second opinion","Used when the Librarian requests help resolving conflicting information. The model and limits are on the Librarian’s profile."],
    "Context policy":["Context reference","Describes what belongs in agent context. This is reference material. Editing it does not change what the server sends."],
    System:["Workspace rules","The settings block controls assignment access, Leader commands and reviews. Other text is for readers. Use Work & reviews or Project Settings for everyday changes."],
    "Source check":["Source verification","The settings block controls server checks on source handoffs. The Source checks page edits these same values."],
    Effective:["Current settings report","Built when you open it from saved values. This read-only snapshot shows what applies across projects, agents and machines."],
  };
  const describe=key=>docs[key]||(
    key.startsWith("role.")?["Role guide","Created from the agent’s role. The agent receives it as guidance. Assigning a new role replaces this file."]:
    key.startsWith("project.")?["Leader Rules","Private to this project’s Leader. Maestro creates the file with no extra rules. Clear the text to remove your instructions."]:
    ["Assignment settings","Generated from saved work settings. Omitted values are inherited. Change individual values in Work settings."]);
  // Keep agent-authored text inert, including embedded HTML. Handle code fences before inline formatting.
  function prose(value){
    let lines=[],html="",code="";
    const flush=()=>{
      if(!lines.length)return;
      html+=code?"<pre><code>"+esc(lines.join("\n"))+"</code></pre>":window.talk.formatted(lines.join("\n"));
      lines=[];
    };
    for(const line of String(value||"").split(/\r?\n/)){
      const marker=line.match(/^\s*(\x60{3,}|~{3,})/);
      if(marker&&(!code||marker[1]===code)){flush();code=code?"":marker[1];continue;}
      if(!code&&/^>\s/.test(line)){flush();html+="<blockquote>"+window.talk.formatted(line.slice(2))+"</blockquote>";}
      else if(!code&&/^#{1,6}\s/.test(line)){
        flush();
        const level=Math.min(4,line.indexOf(" ")+1);
        html+="<h"+level+">"+esc(line.replace(/^#+\s*/,"").replace(/\*\*/g,""))+"</h"+level+">";
      }else lines.push(line);
    }
    flush();
    return '<article class="pf-prose">'+(html||'<p>No text yet.</p>')+'</article>';
  }
  async function saveFile(doc,body){
    await api({action:"save_document",key:doc.key,body,version:doc.version});
    await finish("Changes saved.");
  }
  async function openFile(key,edit=false){
    if(desktop()&&key!=="Effective")return window.settingsDesk.openGuide(key);
    const doc=await documentFor(key),[title,help]=describe(key);
    if(!desktop()&&!key.startsWith("project."))return;
    const name=key.startsWith("role.")||key.startsWith("project.")?doc.names[key]:title;
    const max=key.startsWith("project.")?8000:32000;
    const locked=key==="Effective"||key.startsWith("execution.");
    const header='<div data-guide="'+esc(key)+'" class="pf-editor '+(key.startsWith("project.")?"":"pf-system")+'"><small>'+esc(help)+'</small>';
    if(!edit||locked){
      show(esc(name),header+'<div class="pf-reader">'+prose(doc.body)+'</div><div class="pf-bar"><small>'+esc(doc.path.split("/").pop())+' · '+(locked?"Generated":"Markdown")+'</small>'+
        (locked?btn("dismiss","Done"):action("edit","Edit Markdown",key,"primary"))+'</div></div>');
      return;
    }
    editor(name,header,doc.body,max,body=>saveFile(doc,body));
  }
  function editor(name,header,body,max,commit){
    const buttons=[["write","Write"],["both","Side by side"],["preview","Preview"]].map(([id,label])=>'<button type="button" data-pane="'+id+'">'+label+'</button>').join("");
    show(esc(name),header+'<div class="pf-bar"><div role="group" aria-label="Editor view">'+buttons+'</div><small id="pf-count"></small></div>'+
      '<div class="pf-panes"><textarea name="body" spellcheck="false" aria-label="Markdown" maxlength="'+max+'">'+esc(body)+'</textarea>'+
      '<div class="pf-reader" aria-label="Formatted preview"></div></div></div>',"Save changes",d=>commit(d.body));
    const area=modal.querySelector("textarea"),preview=modal.querySelector(".pf-reader");
    area.value=body;
    area.defaultValue=body;
    const update=()=>{
      const scroll=preview.scrollTop;
      preview.innerHTML=prose(area.value);
      preview.scrollTop=scroll;
      $("#pf-count").textContent=area.value.length.toLocaleString()+" / "+max.toLocaleString();
    };
    const pane=id=>{
      area.hidden=id==="preview";preview.hidden=id==="write";
      for(const button of modal.querySelectorAll("[data-pane]"))button.setAttribute("aria-pressed",String(button.dataset.pane===id));
    };
    for(const button of modal.querySelectorAll("[data-pane]"))button.onclick=()=>pane(button.dataset.pane);
    area.oninput=update;
    update();pane(innerWidth>920?"both":"write");
  }
  // Compare the current form with its initial choices, including dynamically
  // populated pickers. Returning to the original values removes the warning.
  const drafts=new WeakMap();
  function watchDialog(dialog,changed){
    drafts.set(dialog,changed);
  }
  function watchForm(form){
    const signature=()=>JSON.stringify(Array.from(form.elements)
      .filter(el=>el.name&&!["hidden","password","button","submit","reset"].includes(el.type))
      .map(el=>[el.name,el.type==="checkbox"||el.type==="radio"?el.checked:
        el.multiple&&el.options?Array.from(el.selectedOptions,o=>o.value):el.value]));
    let initial;
    queueMicrotask(()=>{if(form.isConnected)initial=signature();});
    watchDialog(modal,()=>form.isConnected&&initial!==undefined&&initial!==signature());
  }
  function changed(dialog){
    return dialog?.open&&drafts.get(dialog)?.();
  }
  function canDismiss(dialog){
    return !changed(dialog)||confirm("Discard your unsaved changes?");
  }
  function dismissDialog(dialog){
    if(!canDismiss(dialog))return false;
    dialog.close();
    return true;
  }
  function protectDraft(e){
    const dialog=e.target.closest?.("#modal,#mw-help");
    if(dialog&&!canDismiss(dialog)){
      e.stopImmediatePropagation();
      e.preventDefault();
    }
  }
  document.addEventListener("cancel",protectDraft,true);
  document.addEventListener("click",e=>{if(e.target.closest('#modal [data-action="dismiss"]'))protectDraft(e);},true);
  window.addEventListener("beforeunload",e=>{
    if(changed(document.getElementById("mw-help"))||changed(modal)){
      e.preventDefault();
      e.returnValue=true;
    }
  });
  window.addEventListener("hashchange",e=>{
    const top=document.querySelector("#mw-help[open]:not(.mw-inline),#modal[open]");
    if(!top||e.newURL!==location.href)return;
    const help=document.querySelector("#mw-help[open]:not(.mw-inline)");
    // Back from the helper returns to the underlying editor. Declining a
    // discard also keeps the original route and the existing DOM intact.
    if(!dismissDialog(help||top)||help){
      history.pushState(null,"",e.oldURL);
      e.stopImmediatePropagation();
    }
  },true);

  const serviceHelp={
    scheduler:"Runs scheduled checks and maintenance.",
    specialists:"Handles reviews and requests for specialist advice.",
    architecture:"Tracks changes in project structure and shared components.",
    "Agent messages":"Delivers replies and updates conversations.",
    "Team tools":"Connects agents to the tools they share.",
    Reminders:"Wakes conversations when reminders are due.",
    "Phone alerts":"Sends notifications to paired phones.",
    "Architecture and components":"Tracks project structure and shared components.",
    Backups:"Creates and verifies workspace backups.",
    "Context checks":"Checks for missing agent guidance.",
    "Library reviews":"Processes knowledge submitted to the Library.",
    "Skill tests and consultations":"Handles requests for skill tests and specialist advice."
  };
  function services(){
    const o=ops(),s=o.services||{},checks=entries(s.health||o.health||{});
    const failed=checks.filter(([,ok])=>!ok);
    const status=checks.length?failed.length?failed.length+(failed.length===1?" service to check":" services to check"):"All "+checks.length+" running":"Waiting for status";
    const date=t=>t?new Date(t*1000).toLocaleString():"No run recorded";
    return card("Workforce Server "+o.version,checks.sort((a,b)=>Number(a[1])-Number(b[1])).map(([name,ok])=>
      row(({scheduler:"Scheduled work",specialists:"Specialist reviews",architecture:"Architecture and components"})[name]||name,serviceHelp[name]||"",pill(ok?"Running":"Check service",ok?"good":"warn"))).join("")+
      (failed.length?row("Troubleshoot", "Check workspace alerts for recent failures. Machine connections are listed separately.",navigate("#activity/review","View alerts")):"")+
      (s.library_enabled===false?note("Library reviews and skill tests are turned off on this server."):""),pill(status,checks.length&&!failed.length?"good":"warn"))+
      card("Maintenance",row("Last verified backup",date(s.last_backup),desktop()?'<button type="button" data-ops="backup">Back up now</button>':"")+
        row("Last scheduled context check",date(s.last_audit)));
  }
  function machines(){
    return card("Connected machines",(state.machines||[]).map(h=>row(h.name,[h.os,h.hostname,(h.id==="server"?"Server ":"Runtime ")+h.version].join(" · "),
      pill(h.ready?"Ready":h.online?"Connected":"Offline",h.ready?"good":""))).join(""),navigate("#machines","Manage"))+
      (desktop()?card("",network.observations()):"");
  }
  function health(){
    return title("System Health","Check service availability, connected machines and cloud usage.")+
      layout("#health",[["","Services","activity",services],["machines","Machines & tools","plug",machines],
        ["usage","Cloud usage","orbit",()=>network.settings(true)],...(desktop()?[["report","Settings report","book-open",()=>card("Current settings",row("Generated report","A read-only summary of saved choices and their sources.",action("read","View report","Effective")))]]:[])],parts()[1],"Monitoring");
  }
  document.addEventListener("click",async e=>{
    const button=e.target.closest("[data-pref]");
    if(!button)return;
    const {pref,key}=button.dataset;
    button.disabled=true;
    try{
      if(["read","edit"].includes(pref))await openFile(key,pref==="edit");
      else if(desktop()&&pref==="writing")await editWriting();
      else if(desktop()&&pref==="policy")changePolicy(key);
      else if(desktop())await changeRules(pref,key);
    }catch(err){toast(err.message);}
    finally{button.disabled=false;}
  });
  return {work,source,writing,describe,handbookHelp,documentFor,leadershipValues,leadershipPreview,watchDialog,watchForm,dismissDialog,desktop,checkRoute,workspace,project,health,prose,openFile,handbook,editHandbook};
})();
