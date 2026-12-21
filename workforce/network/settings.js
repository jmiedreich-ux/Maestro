// The settings screens use the same operations and version checks as the agent tools.
window.maestroSettings=(()=>{
  const network=window.maestroNetwork;
  const ops=()=>state.operations||{};
  const desktops=matchMedia("(min-width:801px) and (pointer:fine), (min-width:1024px)");
  const desktop=()=>desktops.matches;
  const parts=()=>location.hash.slice(1).split("/");
  const entries=Object.entries;
  const count=o=>Object.keys(o||{}).length;
  const projectURL=p=>"#"+p.id+"/settings";
  const agentURL=a=>"#team/"+a.id+"/settings";
  const hostFor=a=>state.machines?.find(h=>h.cli_agents?.includes(a.id)||h.agents?.includes(a.id));
  const agentModel=a=>a.needsModel?"Choose a model":[a.model||a.runtime,a.reasoning||a.level||a.effort].filter(Boolean).join(" · ");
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
  function workspace(){
    if(!desktop())return "";
    return title("Settings","Manage workspace defaults and find project, agent and machine settings.")+
      layout("#settings",[
        ["","Overview","layout-dashboard",overview],
        ["leadership","Leadership","users",()=>leadership("")],
        ["writing","Help with AI","pencil",writing],
        ["models","Available models","orbit",()=>network.settings()],
        ["work","Work & reviews","list-checks",()=>work("")],
        ["source","Source checks","box",source],
        ["guidance","Documents","book-open",guidance],
      ],parts()[1],"Workspace",'<h3>Manage elsewhere</h3><a href="#projects">'+ico("folder-kanban")+'Projects</a><a href="#team">'+ico("users")+'Workforce</a><a href="#machines">'+ico("plug")+'Machines</a>');
  }
  const picker=(id,name,items,chosen)=>'<label>'+esc(name)+'<select id="'+id+'">'+items.map(a=>
    '<option value="'+esc(a.id)+'" '+(a.id===chosen?.id?"selected":"")+'>'+esc(a.name)+'</option>').join("")+'</select></label>';
  function overview(){
    const [,,pid,aid]=parts(),projects=vals(P).filter(x=>x.status!=="archived");
    const p=projects.find(x=>x.id===pid)||projects[0];
    const team=(p?p.team.map(id=>A[id]).filter(Boolean):vals(A)).concat(state.specialists||[]);
    const a=team.find(x=>x.id===aid)||team.find(x=>x.id===p?.lead)||team[0];
    const h=a&&hostFor(a),tool=a&&network.agentCLI(a);
    const own=h?.runtime_settings?.agents?.[a?.id]?.[tool];
    const n=count(p&&ops().policies?.[p.id]);
    const runtime=h&&network.availableCLIs(h).includes(tool)&&h.cli_agents?.includes(a.id);
    const choose='<div class="pf-picks">'+(p?picker("pf-project","Project",projects,p):"")+(a?picker("pf-agent","Agent",team,a):"")+'</div>';
    return intro("What applies here?","Pick a project and agent to see their current settings. Changing this view won’t change their work.")+
      card("",choose+
      row("Workspace","Sets the available models and the default rules for assignments and reviews.",navigate("#settings/work","Work defaults"),"layers")+
      row("Leadership","Set how Leaders delegate, follow up and check results.",navigate("#settings/leadership","Leadership"),"users")+
      row("Help with AI","Choose which model helps you edit documents and check for conflicts.",navigate("#settings/writing","Writing help"),"pencil")+
      (p?row(p.name,n?n+" custom work "+(n===1?"setting":"settings")+". Other values follow workspace defaults.":"Uses workspace work defaults. Team instructions and Leader Rules belong to this project.",navigate(projectURL(p),"Project settings"),"folder-kanban"):"")+
      (a?row(a.name,[a.role,agentModel(a)].filter(Boolean).join(" · "),navigate(agentURL(a),"Agent settings"),"users"):"")+
      (h?row(h.name,runtime?tool+" · "+(count(own)?count(own)+" agent "+(count(own)===1?"override":"overrides")+". Other values follow this machine.":"Uses machine defaults for this tool."):"Tool availability and connections are managed on this machine.",navigate(runtime?network.cliLink(h,a.id,tool):"#machines",runtime?"Runtime settings":"Machines"),"plug"):""))+
      card("Which setting wins?",'<div class="pf-pair"><div><b>Work rules</b><p>A project follows the workspace until you change a value in Project Settings. Choose Inherit to follow future changes again.</p></div><div><b>Tool settings</b><p>A machine supplies defaults for its tools. An agent can override individual values on that machine. The agent’s profile sets its usual model and effort.</p></div></div>'+
      row("Instructions work together","Agents receive their role and the project brief. Only the project Leader gets the extra Leader Rules.",navigate("#settings/guidance","Explore documents")));
  }
  document.addEventListener("change",e=>{
    if(e.target.id==="pf-project")location.hash="settings/overview/"+e.target.value;
    if(e.target.id==="pf-agent")location.hash="settings/overview/"+($("#pf-project")?.value||"")+"/"+e.target.value;
  });
  function project(p){
    if(!desktop())return "";
    const url=projectURL(p),lead=A[p.lead],key="project."+p.id, rules=ops().leader_rules?.[p.id]?.text;
    const editable=p.status!=="archived";
    const brief=()=>intro("Project settings","Changes here apply to "+p.name+" only. Your other projects keep their settings.")+
      card("Project brief",row("Objective",p.goal||"No objective set.")+row("Repository",p.repo||"No repository linked.")+
        row("Team instructions",p.rules||"No extra instructions. Everyone receives the project objective.")+
        row("Project notes",p.notes||"No project notes yet."),editable?btn("edit","Edit project","pencil","link",p.id):"")+
      card("Source access",row(ops().system?.read_only_projects.includes(p.id)?"Read only":"Project permissions",
        "Controls whether Maestro can accept source changes through assignments. Repository and machine permissions still apply.",editable?action("access","Change",p.id):""))+
      card("Project team",p.team.map(id=>A[id]).filter(Boolean).map(a=>row(a.name,(a.id===p.lead?"Leader":a.role)+" · "+agentModel(a),navigate(agentURL(a),"Agent settings"))).join(""));
    const leader=()=>intro("Leader Rules","Optional guidance for "+lead.name+" on this project. These instructions sit alongside the team rules. They don’t change tool permissions.")+
      card(lead.name+" · "+p.name,rules?prose(rules):'<p>No additional rules. The Leader decides how to organize the work.</p>',editable?action("edit",rules?"Edit rules":"Add rules",key):"")+
      note("Maestro keeps these rules in this Leader’s project folder. Clear the text to remove them. A different Leader has a separate file.");
    return layout(url,[["","General","folder",brief],["leadership","Leadership","users",()=>leadership(p.id)],["leader","Leader Rules","book-open",leader],
      ["work","Work overrides","list-checks",()=>work(p.id)]],parts()[2],"Project settings",'<h3>Inherited from</h3>'+navigate("#settings/work","Workspace"));
  }
  const handbookHelp="Your shared notes for the workspace. Specialist reviews can use the opening section. For instructions a project team needs in chat, use the project’s team instructions.";
  function handbook(){
    return title("Workspace handbook",handbookHelp,desktop()?btn("handbook","Edit Markdown","pencil","primary"):"")+
      card("",prose(state.handbook||"Add working agreements or quality expectations for the team."));
  }
  function editHandbook(){
    if(!desktop())return;
    const initial=state.handbook||"";
    editor("Workspace handbook",'<div data-guide="handbook" class="pf-editor pf-system"><small>'+esc(handbookHelp)+'</small>',initial,8000,async body=>{
      const current=await network.request("GET","workspace");
      if((current.handbook||"")!==initial)throw Error("The handbook changed. Copy your draft and reopen the handbook before saving.");
      await save("handbook",{text:body});
    });
  }
  function agent(a){
    if(!desktop())return "";
    const h=hostFor(a),k=network.agentCLI(a);
    const runtime=h&&h.cli_agents?.includes(a.id)&&network.availableCLIs(h).includes(k);
    const n=runtime?count(h.runtime_settings.agents[a.id]?.[k]):0;
    return card("Instructions & defaults",row("Role guide","Responsibilities for "+a.name+" across projects. A role change replaces this guide.",action("read","View guide","role."+a.id))+
      (runtime?row(h.name+" · "+k,n?n+" custom values for this agent. Everything else follows the machine.":"This agent follows the machine’s tool settings.",navigate(network.cliLink(h,a.id,k),"Runtime settings")):"")+
      vals(P).filter(p=>p.status!=="archived"&&p.team.includes(a.id)).map(p=>row(p.name,a.id===p.lead?"Delegation, follow-up and completion":"Team instructions",a.id===p.lead?navigate(projectURL(p)+"/leadership","Leadership")+navigate(projectURL(p),"Project settings"):navigate(projectURL(p),"Project settings"))).join(""));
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
      const key=local[id]||inherited[id];
      const [label,instruction]=f.choices[key]||["Leader decides",""];
      const from=local[id]?(pid?"This project":"Workspace"):pid?"From workspace":"No preference";
      return {id,f,label,instruction,from};
    });
  }
  function leadershipPreview(def,values){
    const active=values.filter(v=>v.instruction);
    if(!active.length)return note("No extra instructions. Existing team instructions and Leader Rules still apply.");
    return '<div class="pf-lead-preview"><b>'+esc(def.heading)+'</b><p>'+esc(def.intro)+'</p><ul>'+
      active.map(v=>'<li>'+esc(v.instruction)+'</li>').join("")+'</ul></div>';
  }
  function leadership(pid){
    const p=P[pid],def=ops().leadership,local=def.choices[pid]||{},values=leadershipValues(def,pid,local);
    const name=p?A[p.lead].name:"project Leaders",editable=!p||p.status!=="archived";
    const assigned=values.some(v=>v.instruction);
    const controls=editable?'<div class="pf-lead-controls">'+
      (!assigned?action("suggest","Preview suggestions",pid):"")+action("leadership","Edit preferences",pid,"primary")+'</div>':"";
    const rows=values.map(v=>row(v.f.label,v.f.question,'<div class="pf-value"><b>'+esc(v.label)+'</b><small>'+esc(v.from)+'</small></div>')).join("");
    return intro("Leadership",p?"Guide how "+name+" leads "+p.name+". These preferences follow the project if its Leader changes.":
      "Choose how project Leaders handle approved work. Each project can change individual preferences.")+
      card(p?name+" · "+p.name:"Workspace defaults",rows,controls)+
      (assigned?card("What "+name+" will receive",leadershipPreview(def,values)):leadershipPreview(def,values))+
      note("Saved preferences guide the Leader from the next project turn. They leave permissions, models and sprint approvals unchanged.")+
      (p?row("Leader Rules","Write additional instructions for "+name+" on this project.",navigate(projectURL(p)+"/leader","View rules"))+
        row("Workspace defaults","Changes here take priority over the workspace for this project.",navigate("#settings/leadership","View defaults")):
        row("Project preferences","To make an exception, open the project and choose Settings → Leadership.",navigate("#projects","Projects")));
  }
  function editLeadership(pid,suggested){
    const o=ops(),def=o.leadership,p=P[pid],choices=def.choices[pid]||{};
    if(pid&&(!p||p.status==="archived"))return;
    const name=p?A[p.lead].name:"project Leaders";
    const inputs=entries(def.fields).map(([id,f])=>{
      const inherited=f.choices[def.choices[""]?.[id]]?.[0]||"Leader decides";
      const options=[["",pid?"Workspace · "+inherited:"Leader decides"],
        ...(pid?[["none","Leader decides on this project"]]:[]),
        ...entries(f.choices).map(([key,[text]])=>[key,text])];
      return '<div class="pf-lead-choice"><label for="lead-'+id+'">'+esc(f.label)+'</label><select id="lead-'+id+'" name="'+id+'">'+
        options.map(([k,text])=>'<option value="'+k+'">'+esc(text)+'</option>').join("")+'</select>'+
        '<small data-explain="'+id+'"></small></div>';
    }).join("");
    show("Leadership preferences",'<div class="pf-system pf-lead-form"><p>'+esc(p?p.name+" · "+name:"Workspace · All project Leaders")+
      '</p><div class="pf-lead-controls"><button type="button" class="link" id="lead-ai">✦ Help with AI</button><button type="button" class="link" id="lead-suggest">Try suggested choices</button>'+
      '<button type="button" class="link" id="lead-clear">'+(pid?"Use workspace for all":"Clear all choices")+'</button></div>'+
      '<p class="pf-lead-hint">Each selection previews the instruction. Changes take effect only after saving.</p>'+inputs+
      '<details><summary>Preview all instructions</summary><div id="lead-preview"></div></details></div>',"Save preferences",async()=>{
        await api({action:"leadership",project:pid,leader:p?.lead,version:o.revision,choices:read()});
        await finish("Leadership preferences saved for "+(p?p.name:"the workspace")+".");
      });
    const form=modal.querySelector("form"),ids=Object.keys(def.fields);
    const read=()=>Object.fromEntries(ids.map(id=>[id,form.elements.namedItem(id).value]).filter(([,v])=>v));
    function update(){
      const values=leadershipValues(def,pid,read());
      for(const v of values)form.querySelector('[data-explain="'+v.id+'"]').textContent=v.instruction||"No additional instruction.";
      form.querySelector("#lead-preview").innerHTML=leadershipPreview(def,values);
    }
    function populate(source){
      for(const id of ids)form.elements.namedItem(id).value=source[id]||"";
      update();
    }
    form.onchange=update;
    form.querySelector("#lead-ai").onclick=()=>window.maestroWriting.leadership(form,read(),
      values=>leadershipValues(def,pid,values).map(v=>v.f.label+" · "+v.label).join("\n\n"),populate,pid);
    form.querySelector("#lead-suggest").onclick=()=>populate(def.suggested);
    form.querySelector("#lead-clear").onclick=()=>populate({});
    populate(suggested?def.suggested:choices);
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
    const {defaults,policies}=ops(),local=policies[pid]||{},base=pid?policies[""]||{}:{};
    const custom=Object.hasOwn(local,key);
    return {value:custom?local[key]:base[key]??defaults[key],parent:base[key]??defaults[key],
      from:custom?(pid?"Project override":"Workspace setting"):pid?"From workspace":"Built-in default",custom};
  }
  const display=x=>Array.isArray(x)?x.join(", ")||"None":typeof x==="boolean"?x?"On":"Off":x===0?"No limit":x||"Default";
  function work(pid){
    const cfg=ops().system;
    const group=keys=>keys.map(key=>{
      const {value,from,custom}=resolved(pid,key);
      return row(policies[key][0],policies[key][1],'<div class="pf-value"><b>'+esc(display(value))+'</b><small>'+from+'</small></div>'+
        (!pid||P[pid].status!=="archived"?action("policy",custom?"Edit":"Change",key):""));
    }).join("");
    return intro(pid?"Work overrides":"Work & reviews",pid?"Each value follows the workspace until you override it here. Inherit removes only that override.":"These defaults apply to assignments. They don’t set a time limit on conversations or direct the Leader’s decisions.")+
      (!pid&&cfg?card("Workspace rules",row("Assignments per project","Applies separately to every project.",'<b>'+display(cfg.assignments_per_project)+'</b>')+
        row("Review timeout","Time allowed for an independent review or skill test.",'<b>'+cfg.review_seconds+' seconds</b>')+
        row("Advisory roles",cfg.advisory_roles.join(", ")||"None")+
        row("Leader actions","Commands available in conversations with the Captain.",'<b>'+cfg.leader_actions.length+' enabled</b>'),action("system","Edit rules")):"")+
      card("Assignment capacity",group(["projects","parallel","assignments"]))+
      card("Temporary models",group(["routing","allowed","escalate","effort"]))+
      row("Saved assignment settings","The file records explicit choices here. Omitted values follow the level above.",action("read","View file","execution."+pid));
  }
  const numeric=(name,label,value,min=0)=>'<label>'+esc(label)+'<input type="number" step="1" name="'+name+'" required min="'+min+'" value="'+Number(value)+'"></label>';
  function changePolicy(key){
    const pid=route==="settings"?"":route, o=ops(), scope=pid?P[pid].name:"Workspace";
    const {value,parent,custom}=resolved(pid,key);
    const [title,help]=policies[key],inherit=pid?"workspace":"built-in default";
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
    const options='<label class="pf-choice"><input type="radio" name="mode" value="inherit" '+(custom?"":"checked")+'>Inherit from '+inherit+' · '+esc(display(parent))+'</label>'+
      '<label class="pf-choice"><input type="radio" name="mode" value="custom" '+(custom?"checked":"")+'>Set for '+esc(scope)+'</label>';
    show(title,'<div class="pf-form pf-system"><p>'+esc(help)+'</p>'+options+'<fieldset '+(custom?"":"disabled")+'>'+input+'</fieldset></div>',"Save",async(d,f)=>{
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
    return intro("Source checks","These checks apply when the server verifies a source handoff. They don’t change an agent’s Git permissions or run on every local edit.")+
      (cfg?card("File and verification limits",sourceFields.map(([k,name,desc])=>row(name,desc,"<b>"+display(cfg[k])+"</b>")).join(""),action("source","Edit checks")):note("This file needs attention. Open Source check.md to review its settings block."))+
      row("Source check.md","The controls above and the settings block in this file change the same values.",action("read","View file","Source check"));
  }
  const commands={schedule:"Queue new work",defer:"Move existing work",begin:"Begin work",resume:"Resume work",relay:"Pass instructions to a session",start_sprint:"Start the next sprint",close:"Close a conversation"};
  const fence=String.fromCharCode(96).repeat(3);
  async function changeRules(mode,pid){
    const doc=await documentFor(mode==="source"?"Source check":"System");
    if(!desktop())return;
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
        field("advisory_roles","Advisory roles, one per line",cfg.advisory_roles.join("\n"),true,true)+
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
        cfg.advisory_roles=d.advisory_roles.split(/\r?\n/).map(t=>t.trim()).filter(Boolean);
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
  function guidance(){
    const list=keys=>keys.map(key=>row(...docs[key],action("read","Read",key))).join("");
    return intro("Documents","Maestro keeps instructions and settings as Markdown files on the server. A missing guide starts from a template the first time it’s needed. Save a change once and the next reader gets it.")+
      card("What an agent receives",row("Role and memory","Each agent starts with a role guide and personal memory. The profile controls its role and memory. You can edit the guide under the agent’s Settings.",navigate("#team","Workforce"))+
        row("Project brief","Maestro builds Project.md from the objective, repository, team and team instructions. The Leader also receives a separate Leader Rules file. Edit these in Project Settings.",navigate("#projects","Projects"))+
        row("Workspace handbook","You write the team’s working agreements. Specialists can use them along with Common guidance.",navigate("#memory","Handbook")))+
      card("Guides and references",list(["Common","Review","Engineering judgment","Second opinion","Context policy"]))+
      card("Configuration files",'<p>Only the values inside the JSON code block change behavior. The controls in Settings update that block for you.</p>'+list(["System","Source check","Effective"])+row("Workspace assignments","Generated when work settings change. Project overrides have their own file.",action("read","Read","execution.")));
  }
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
    const top=document.querySelector("#mw-help[open],#modal[open]");
    if(!top||e.newURL!==location.href)return;
    const help=document.querySelector("#mw-help[open]");
    // Back from the helper returns to the underlying editor. Declining a
    // discard also keeps the original route and the existing DOM intact.
    if(!dismissDialog(help||top)||help){
      history.pushState(null,"",e.oldURL);
      e.stopImmediatePropagation();
    }
  },true);

  const serviceHelp={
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
    const status=checks.length?failed.length?failed.length+" need attention":"All "+checks.length+" running":"Waiting for status";
    const date=t=>t?new Date(t*1000).toLocaleString():"No run recorded";
    return card("Workforce Server "+o.version,checks.sort((a,b)=>Number(a[1])-Number(b[1])).map(([name,ok])=>
      row(name,serviceHelp[name]||"",pill(ok?"Running":"Check service",ok?"good":"warn"))).join("")+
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
    return title("System Health","Live service status, machine connections and provider usage.")+
      layout("#health",[["","Services","activity",services],["machines","Machines & tools","plug",machines],
        ["usage","Cloud usage","orbit",()=>network.settings(true)]],parts()[1],"Monitoring");
  }
  document.addEventListener("click",async e=>{
    const button=e.target.closest("[data-pref]");
    if(!button)return;
    const {pref,key}=button.dataset;
    button.disabled=true;
    try{
      if(["read","edit"].includes(pref))await openFile(key,pref==="edit");
      else if(desktop()&&pref==="writing")await editWriting();
      else if(desktop()&&(pref==="leadership"||pref==="suggest"))editLeadership(key,pref==="suggest");
      else if(desktop()&&pref==="policy")changePolicy(key);
      else if(desktop())await changeRules(pref,key);
    }catch(err){toast(err.message);}
    finally{button.disabled=false;}
  });
  return {watchDialog,watchForm,dismissDialog,desktop,checkRoute,workspace,project,agent,health,prose,openFile,handbook,editHandbook};
})();
