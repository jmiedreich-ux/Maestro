// The desktop shell owns position and drafts. The server owns values and permissions.
window.settingsDesk=(()=>{
  const settings=window.maestroSettings, network=window.maestroNetwork;
  const scopeNames={w:"Workspace",p:"Project",a:"Agent",m:"Machine"};
  const guides={
    common:"Common",review:"Review",judgment:"Engineering judgment",opinion:"Second opinion",reference:"Context policy"
  };
  const sections={
    w:{standards:["Standards","layers"],reviewmd:["Review guidance","book-open"],leadership:["Leadership","users"],work:["Work & reviews","list-checks"],models:["Models","orbit"],tools:["Tool access","users"],
      chat:["Chat","message-square"],source:["Source checks","box"],guidance:["Handbook","book-open"],writing:["Help with AI","pencil"]},
    p:{leadership:["Leadership","users"],work:["Work & reviews","list-checks"],brief:["Brief & team","folder"],
      instructions:["Team instructions","message-square"],leader:["Leader rules","book-open"],access:["Source access","plug"],tools:["Tool access","users"]},
    a:{receives:["What this agent gets","layers"],exceptions:["Work preferences","list-checks"],profile:["Role & memory","users"],model:["Model & tools","orbit"],tools:["Tool access","users"],machine:["Machine settings","plug"]}
  };
  const parent={handbook:"guidance",...Object.fromEntries(Object.keys(guides).map(k=>[k,"guidance"])),
    goal:"brief",notes:"brief",role:"profile",skills:"profile",memory:"profile"};
  const titles={handbook:"Handbook",goal:"Objective",notes:"Project notes",skills:"Skills",memory:"Memory",role:"Role guide",
    ...Object.fromEntries(Object.entries(guides).map(([k,v])=>[k,settings.describe(v)[0]]))};
  const link=(path,name,icon="")=>'<a class="ms-link" href="'+esc(path)+'">'+esc(name)+(icon?ico(icon):"")+'</a>';
  const row=(label,help,end="")=>'<div class="ms-row"><div><b>'+esc(label)+'</b><small>'+esc(help)+'</small></div>'+end+'</div>';
  const intro=(name,desc,tag)=>'<div class="ms-intro"><div><h2>'+esc(name)+'</h2><span>'+esc(tag)+'</span></div><p>'+esc(desc)+'</p></div>';
  const detail=(label,text,open=false)=>'<details class="ms-detail"'+(open?" open":"")+'><summary>'+esc(label)+'</summary>'+settings.prose(text)+'</details>';
  const button=(action,name,cls="link")=>'<button type="button" class="'+cls+'" data-ms="'+action+'">'+esc(name)+'</button>';
  const value=(text,from)=>'<div class="pf-value"><b>'+esc(text)+'</b><small>'+esc(from)+'</small></div>';
  const context=data=>network.request("POST","operations/context",data);
  const agents=()=>[...vals(A),...(state.specialists||[])];
  const person=id=>agents().find(a=>a.id===id);
  const member=(p,a)=>a&&(!p||p.team.includes(a.id)||!!a.history);
  const hostFor=a=>(state.machines||[]).find(h=>h.cli_agents?.includes(a.id)||h.agents?.includes(a.id));
  const wURL=(k="leadership")=>"#settings/"+k;
  const pURL=(p,k="leadership")=>"#"+p.id+"/settings/"+k;
  const aURL=(a,k="receives",p)=>"#team/"+a.id+"/settings/"+k+"/"+(p?.id||"private");
  const owner=c=>c.scope==="w"?"Workspace":c.scope==="p"?c.p.name:c.scope==="m"?c.machine.h.name:c.a.name;
  const title=c=>c.scope==="m"?"Runtime settings":c.page==="receives"?"What "+c.a.name+" gets":titles[c.page]||sections[c.scope][c.page]?.[0];
  const describe=c=>owner(c)+" · "+title(c)+(c.scope==="a"&&c.p?" · "+c.p.name:"");
  const kept=new Map(),positions=new Map();
  let prefs,identity,active;
  function start(){
    const id="maestro.settings."+JSON.stringify([state.console,state.owner]);
    if(id===identity)return;
    identity=id;kept.clear();positions.clear();active=null;
    try{prefs=JSON.parse(localStorage.getItem(id));}catch{prefs=null;}
    if(!prefs||typeof prefs!=="object")prefs={};
    delete prefs.recent;
  }
  function store(){
    try{localStorage.setItem(identity,JSON.stringify(prefs));}catch{}
  }
  function parse(hash){
    if(typeof hash!=="string"||!/^#[\w/-]+$/.test(hash))return;
    const [home,b,d,e,f]=hash.slice(1).split("/");
    let scope,page,p=Object.hasOwn(P,prefs.pid)?P[prefs.pid]:null,a=person(prefs.aid),machine;
    const list=vals(P).filter(x=>x.status!=="archived");
    if(!p)p=list.find(x=>x.lead===state.leadership?.primary)||list[0];
    if(home==="settings"||home==="memory"){
      scope="w";page=home==="memory"?"handbook":b||"standards";
    }else if(Object.hasOwn(P,home)&&b==="settings"){
      scope="p";p=P[home];page=d||"leadership";
    }else if(home==="team"&&d==="settings"&&(a=person(b))){
      scope="a";page=e||"receives";
      if(f&&f!=="private"&&(!Object.hasOwn(P,f)||!member(P[f],a)))return;
      p=f==="private"?null:f?P[f]:member(p,a)&&p?p:list.find(x=>member(x,a));
    }else if(home==="machines"&&d==="runtime"&&hash===location.hash&&(machine=network.cliData())){
      scope="m";page="runtime";a=machine.a||a;
    }else return;
    if(scope!=="m"&&!Object.hasOwn(sections[scope],page)&&
      !(Object.hasOwn(parent,page)&&Object.hasOwn(sections[scope],parent[page])))page=Object.keys(sections[scope])[0];
    if(scope!=="a"&&scope!=="m"&&(!a||!member(p,a)))a=person(p?.lead)||person(state.leadership?.primary)||agents()[0];
    const url=scope==="w"?wURL(page):scope==="p"?pURL(p,page):scope==="a"?aURL(a,page,p):hash;
    return {scope,page,p,a,url,machine};
  }
  function valid(url){
    if(typeof url!=="string")return false;
    if(/^#machines\/[\w-]+\/runtime\/[\w-]+\/\w+$/.test(url)){
      const [,mid,,who]=url.split("/");
      return state.machines?.some(h=>h.id===mid&&(who==="defaults"||h.cli_agents?.includes(who)));
    }
    return parse(url)?.url===url;
  }
  function visit(c){
    if(c.p)prefs.pid=c.p.id;
    if(c.a)prefs.aid=c.a.id;
    if(c.scope==="w")prefs.last=c.page;
    store();
  }
  function chrome(c){
    const {p,a,scope,page}=c,selected=parent[page]||page;
    const lead=person(p?.lead);
    const heading='<h1>'+esc(owner(c))+'</h1>';
    if(scope==="m")return '<div class="ms-top">'+heading+'<small>Machine settings</small></div>';
    const describeSection={
      chat:"Visibility of tool calls",standards:"Required rules and flexible defaults",reviewmd:"Review and classify saved instructions",
      leadership:scope==="p"?"How the Leader runs this project":"How Leaders delegate and follow through",
      work:scope==="p"?"How work gets scheduled and verified":"Defaults for assignments and sprints",
      models:"Which models agents can use",source:"How to check changes before delivery",
      guidance:"Handbooks and shared instructions",writing:"Editing assistance and model choice",
      brief:"Project goals and team members",instructions:"Shared instructions for everyone here",tools:"Choose the tools each agent can use here",
      leader:"Project guidance for "+(lead?.name||"the Leader"),access:"Repositories and working folders",
      receives:"Instructions in effect for this agent",exceptions:"How this agent approaches assignments",
      profile:"Responsibilities and retained context",model:"Model, reasoning effort and tools",machine:"Where this agent runs and local overrides"
    };
    const path=k=>scope==="w"?wURL(k):scope==="p"?pURL(p,k):aURL(a,k,p);
    const name=k=>k==="receives"?title({...c,page:k}):sections[scope][k][0];
    const menu=Object.entries(sections[scope]).map(([k,[,icon]])=>'<a href="'+esc(path(k))+'" title="'+esc(describeSection[k])+'" '+
      (selected===k?'aria-current="page"':'')+'>'+ico(icon)+'<span>'+esc(name(k))+'</span></a>').join("");
    const jump=scope==="a"&&p?link(pURL(p,"instructions"),"Team instructions","arrow-up-right"):
      scope==="p"&&lead?link(aURL(lead,"receives",p),"What "+lead.name+" gets","arrow-up-right"):"";
    return '<div class="ms-top ms-index"><h1>'+(scope==="w"?"Settings":scopeNames[scope]+" settings")+
      '</h1><nav aria-label="Settings sections">'+menu+'</nav>'+jump+'</div>';
  }
  function projectContext(c){
    const {a,p}=c;
    const projects=vals(P).filter(x=>member(x,a)&&(x.status!=="archived"||x===p));
    return '<label class="ms-project-context">Project context<select data-go aria-label="Project context">'+
      '<option value="'+esc(aURL(a,"receives",null))+'" '+(!p?"selected":"")+'>Private workspace</option>'+
      projects.map(x=>'<option value="'+esc(aURL(a,"receives",x))+'" '+(x===p?"selected":"")+'>'+esc(x.name)+'</option>').join("")+'</select></label>';
  }
  function dirty(pane){
    return !!pane?.dirty?.()||!!pane?.querySelector(".mw-inline[open]")||!!pane?.saving;
  }
  function capture(){
    if(!active)return;
    const {url,pane}=active;
    const area=pane.querySelector(".ms-text"),formatted=pane.querySelector(".ms-formatted");
    const cursor=area&&{read:area.hidden,start:area.selectionStart,end:area.selectionEnd,direction:area.selectionDirection,
      focus:pane.lastFocus===area,textY:area.scrollTop,readY:formatted.scrollTop};
    positions.set(url,{cursor,y:pane.scrollTop,opened:[...pane.querySelectorAll("details[open]")].map(el=>el.querySelector("summary")?.textContent)});
    if(dirty(pane))kept.set(url,pane);
    else kept.delete(url);
    pane.remove();active=null;
  }
  function render(host){
    const desktop=settings.desktop();
    if(desktop)start();
    const c=desktop&&parse(location.hash);
    document.body.classList.toggle("ms-open",!!c);
    if(!c){
      capture();
      if(desktop&&Object.hasOwn(P,route)){
        prefs.pid=route;prefs.aid=P[route].lead;store();
      }
      return false;
    }
    if(location.hash!==c.url)history.replaceState(null,"",c.url);
    const moved=active?.url!==c.url;
    if(moved){
      capture();visit(c);
      const shell='<section id="ms-desk" class="'+(c.scope==="m"?"ms-machine":"")+'">'+chrome(c)+'</section>';
      window.talk.mount(host,c.scope==="p"?window.talk.projectPage(c.p,null,null,shell):c.scope==="a"?network.profile(c.a,"settings",false,shell):shell);
      const pane=kept.get(c.url)||document.createElement("div");
      pane.className="ms-content pf-content";pane.setAttribute("role","region");pane.setAttribute("aria-label",title(c));
      host.querySelector("#ms-desk").append(pane);active={...c,pane};
    }
    const pane=active.pane;
    for(const key of kept.keys())if(!valid(key))kept.delete(key);
    if(!moved){
      if(c.scope==="p")window.talk.refreshList();
      if(!host.querySelector(".ms-top:focus-within")&&
          (active.p?.name!==c.p?.name||active.p?.lead!==c.p?.lead||active.a?.name!==c.a?.name)){
        host.querySelector(".ms-top").outerHTML=chrome(c);
        active={...c,pane};
      }
    }
    if(!dirty(pane)&&(!pane.matches(":focus-within")||moved||c.page==="models")){
      const signature=JSON.stringify([c.url,c.p?.name,c.p?.lead,c.p?.status,c.p?.team,c.p?.rules,c.p?.goal,c.p?.notes,c.p?.priority,c.p?.repo,
        c.a?.name,c.a?.model,c.a?.memory,c.a?.role,c.a?.runtime,c.a?.level,c.a?.enabled,c.a?.skills,c.a?.parallel,c.a?.version,
        state.operations.revision,state.operations.show_tools,state.operations.system,state.operations.source,state.operations.writing,state.operations.leader_rules?.[c.p?.id],
        state.handbook,c.a&&hostFor(c.a)?.runtime_settings]);
      if(pane.signature!==signature||["models","model","machine","runtime"].includes(c.page)){
        pane.signature=signature;
        display(pane,c).catch(e=>fail(pane,e));
      }
    }
    if(moved)restore(pane,c);
    return true;
  }
  function restore(pane,c){
    const saved=positions.get(c.url);
    if(!saved)return;
    for(const el of pane.querySelectorAll("details"))if(saved.opened.includes(el.querySelector("summary")?.textContent))el.open=true;
    const area=pane.querySelector(".ms-text"),cursor=saved.cursor;
    if(area&&cursor&&!kept.has(c.url)){
      if(cursor.read&&!area.hidden)pane.querySelector("[data-ms=read]").click();
      area.setSelectionRange(cursor.start,cursor.end,cursor.direction);
      if(cursor.focus&&!area.hidden)area.focus({preventScroll:true});
      area.scrollTop=cursor.textY;
      pane.querySelector(".ms-formatted").scrollTop=cursor.readY;
    }
    pane.scrollTop=saved.y;
    if(kept.has(c.url)&&pane.lastFocus?.isConnected)pane.lastFocus.focus({preventScroll:true});
  }
  function fail(pane,e){
    if(!pane.isConnected)return;
    pane.replaceChildren();
    const message=document.createElement("p");
    message.setAttribute("role","alert");message.textContent=e.message||"Settings unavailable. Nothing has been changed.";
    pane.append(message);pane.insertAdjacentHTML("beforeend",button("reload","Try again"));
  }
  function output(pane,html){
    if(pane.firstChild&&pane.markup!==html)livePatch(pane,html);
    else if(!pane.firstChild)pane.innerHTML=html;
    pane.markup=html;
  }
  function redirectEdit(op,a,p){
    if(!settings.desktop())return false;
    if(op==="edit"&&p)location.hash=pURL(p,"brief");
    else if(op==="profile"&&a)location.hash=aURL(a,"profile",active?.p&&member(active.p,a)?active.p:vals(P).find(x=>member(x,a)));
    else return false;
    return true;
  }
  function openGuide(key){
    if(key.startsWith("project.")&&P[key.slice(8)])location.hash=pURL(P[key.slice(8)],"leader");
    else if(key.startsWith("role.")&&person(key.slice(5)))location.hash=aURL(person(key.slice(5)),"role",active?.p);
    else location.hash=wURL(Object.keys(guides).find(k=>guides[k]===key)||"guidance");
  }
  function prepareDialog(dialog,scope){
    const full=settings.desktop()&&!!(scope.profile||scope.editingProject||scope.agent&&dialog.querySelector("[name=memory]"));
    dialog.classList.toggle("ms-compose",full);
    if(!full)return;
    dialog.insertAdjacentHTML("beforeend",'<div class="ms-dock" hidden></div>');
    dialog.addEventListener("close",()=>dialog.querySelector(".mw-inline[open]")?.close(),{once:true});
  }
  document.addEventListener("focusin",e=>{if(active?.pane.contains(e.target))active.pane.lastFocus=e.target;});
  document.addEventListener("change",e=>{
    if(!e.target.matches("#ms-desk [data-go]"))return;
    if(e.target.value)location.hash=e.target.value;
  });
  document.addEventListener("click",e=>{
    const b=e.target.closest("#ms-desk [data-ms]");
    if(!b||!active)return;
    if(b.dataset.ms==="reload"||b.dataset.ms==="discard"){
      if(dirty(active.pane)&&!confirm("Discard this draft and load the saved version?"))return;
      kept.delete(active.url);active.pane.querySelector(".mw-inline")?.close();
      active.pane.remove();active=null;paint();
    }
  });
  window.addEventListener("beforeunload",e=>{
    if(network.modelDraft()||dirty(active?.pane)||Array.from(kept.values()).some(dirty)){e.preventDefault();e.returnValue=true;}
  });

  // Keep form nodes alive while moving through Settings. Nothing from a draft
  // goes in the URL, recent places or browser storage.
  function formPage(pane,c,heading,fields,notice,submit,readonly=false){
    pane.innerHTML=heading+'<div class="ms-writing"><form class="ms-form">'+fields+
      '<div class="ms-save"><div><small data-notice>'+esc(notice)+'</small><div role="alert"></div></div>'+
      (!readonly?button("discard","Discard")+'<button type="submit" class="primary" disabled>Save changes</button>':"")+
      '</div></form><div class="ms-dock" hidden></div></div>';
    const form=pane.querySelector("form");
    if(readonly){
      form.querySelectorAll("input,select,textarea,button[type=submit]").forEach(b=>b.disabled=true);
      pane.dirty=()=>false;
      return form;
    }
    const signature=()=>JSON.stringify(Array.from(new FormData(form)));
    const original=signature(),save=form.querySelector("[type=submit]");
    pane.dirty=()=>signature()!==original;
    pane.update=()=>{
      const changed=pane.dirty();
      save.disabled=!changed||!!pane.saving;
      form.querySelector("[data-ms=discard]").disabled=!changed;
      form.querySelector("[data-notice]").textContent=(changed?"Unsaved · ":"")+notice;
    };
    pane.update();
    form.addEventListener("input",pane.update);
    form.addEventListener("change",pane.update);
    form.onsubmit=async e=>{
      e.preventDefault();
      if(!pane.dirty()||pane.saving)return;
      const data=new FormData(form),error=form.querySelector("[role=alert]");
      pane.saving=true;pane.update();error.textContent="";
      const locked=Array.from(form.querySelectorAll("input:enabled,textarea:enabled,select:enabled,button:enabled"));
      locked.forEach(el=>el.disabled=true);
      try{
        await submit(data,form);
        kept.delete(c.url);
        pane.querySelector(".mw-inline")?.close();
        pane.dirty=()=>false;
        const isCurrent=active?.pane===pane;
        if(isCurrent){capture();kept.delete(c.url);}
        await refresh(true);
        if(isCurrent&&!active&&location.hash===c.url)paint();
        toast("Saved for "+owner(c)+".");
      }catch(err){
        error.textContent=err.message+" Your draft is still here.";
        if(pane.compare&&/changed|latest|reopen|refresh/i.test(err.message)){
          const compare=document.createElement("button");
          compare.type="button";compare.className="link";compare.textContent="Compare saved text";
          compare.onclick=async()=>{
            try{
              const latest=await pane.compare();
              const existing=form.querySelector(".ms-latest");
              existing?.remove();
              const box=document.createElement("div");
              box.className="ms-latest";
              box.innerHTML=detail("Latest saved text",latest||"Empty",true);
              form.querySelector(".ms-paper").after(box);
              box.scrollIntoView({block:"nearest"});
            }catch(ex){toast(ex.message);}
          };
          error.append(" ",compare);
        }
        if(!pane.isConnected)toast("Save failed. Return to "+describe(c)+" to review the draft.");
      }finally{
        pane.saving=false;
        locked.forEach(el=>el.disabled=false);
        pane.update();
      }
    };
    return form;
  }
  const projectKeys=["name","lead","priority","team","goal","repo","rules","notes","status"];
  const agentKeys=["role","parallel","runtime","skills","memory"];
  const pick=(obj,keys)=>Object.fromEntries(keys.map(k=>[k,obj[k]??null]));
  function updateProject(p,fields){
    const expected=pick(p,projectKeys);
    return network.request("PUT","projects/"+p.id,{...expected,notes:p.notes||"",rules:p.rules||"",repo:p.repo||"",
      priority:p.priority||"Normal",...fields,expected});
  }
  function updateAgent(a,fields){
    const expected=pick(a,agentKeys);
    return network.request("PUT","agents/"+a.id,{...expected,parallel:a.parallel||3,skills:a.skills||"",memory:a.memory||"",...fields,expected});
  }
  async function toolAccess(pane,c,aid=c.scope==="p"?c.p.lead:c.scope==="a"?c.a.id:"_all"){
    const p=c.scope==="p"?c.p:null;
    const people=p?[...p.team.map(id=>A[id]),...(state.specialists||[])].filter(a=>a?.enabled!==false&&a?.id):[];
    const url="projects/"+(p?.id||"_workspace")+"/tools/"+aid;
    const ticket=pane.toolTicket={};
    try{
      const data=await network.request("GET",url);
      if(!pane.isConnected||ticket!==pane.toolTicket)return;
      const help=p?"Overrides for one participant here. Workspace tools run in private workspace chat. Grant them on the agent profile.":aid==="_all"?
        "Defaults for everyone. Inherit keeps the role defaults. An agent or project can have a more specific choice. Workspace tools can access data across projects.":
        "These choices follow this agent across projects. Workspace tools can access data across projects. Console actions use your signed-in device until sign-out or server restart.";
      const caption={Session:"Team commands",Project:"Project tools",Workspace:"Workspace tools",Console:"Connected console"};
      const controls=Object.entries(caption).map(([scope,title])=>{
        const group=data.items.filter(x=>x.scope===scope);
        return '<details class="ms-detail" data-tools="'+scope+'" '+(scope==="Session"?"open":"")+'><summary>'+title+' · '+group.length+'</summary>'+
          group.map(t=>{
            const name=t.name.replace(/^(post|get|put|delete)_/,"").replace("operations_action_","").replaceAll("_"," ").replace(/^./,x=>x.toUpperCase());
            const restricted=scope==="Console"&&c.scope!=="a"||p&&scope==="Workspace"&&!t.parent;
            const options=[["","Inherit"],["allow","Allow"],["block","Block"]].map(([v,n])=>
              '<option value="'+v+'" '+(v===(t.choice==null?"":t.choice?"allow":"block")?"selected ":"")+(restricted&&v==="allow"?"disabled":"")+'>'+n+'</option>').join("");
            return '<div class="ms-row ms-tool-line"><div><b>'+esc(name)+'</b><small>'+esc(t.description)+'<br>'+esc(t.name)+
              ' · '+esc(t.source)+' · '+(t.allowed?"Allowed":"Blocked")+(restricted?" · Grant on agent profile":"")+
              (t.request?" · Captain request required":"")+'</small></div>'+
              '<select aria-label="'+esc(t.name)+'" name="tool-'+esc(t.name)+'">'+options+'</select></div>';
          }).join("")+'</details>';
      }).join("");
      const form=formPage(pane,c,intro("Tool access",help,owner(c)),(p?select("participant","Agent",people,aid):"")+
        '<div class="ms-tool-search"><input type="search" placeholder="Find a tool" aria-label="Find a tool"><select aria-label="Filter tools"><option value="">All tools</option><option value="allow">Allowed</option><option value="block">Blocked</option><option value="custom">Overrides</option></select></div>'+
        '<small role="status" data-count></small>'+controls,"Changes apply on the next call. Project membership and source access still apply.",async d=>{
          const choices={};
          for(const t of data.items){
            const value=d.get("tool-"+t.name);
            if(value)choices[t.name]=value==="allow";
          }
          await network.request("PUT",url,{version:data.version,base:data.base,choices});
        },p?.status==="archived");
      const picker=form.elements.participant;
      if(picker)picker.onchange=()=>{
        if([...form.querySelectorAll(".ms-tool-line select")].some(el=>!el.selectedOptions[0].defaultSelected)&&!confirm("Discard unsaved tool changes?")){
          picker.value=aid;return;
        }
        toolAccess(pane,c,picker.value);
      };
      const search=form.querySelector("input[type=search]"),filter=form.querySelector(".ms-tool-search select");
      function update(){
        const q=search.value.toLowerCase().trim();
        let count=0;
        for(const group of form.querySelectorAll("[data-tools]")){
          for(const line of group.querySelectorAll(".ms-tool-line")){
            const el=line.querySelector("select");
            const t=data.items.find(i=>i.name===el.name.slice(5));
            line.hidden=!line.firstChild.textContent.toLowerCase().includes(q)||!!filter.value&&
              (filter.value==="custom"?!el.value:filter.value!==(el.value||(t.allowed?"allow":"block")));
            if(!line.hidden)count++;
          }
          group.hidden=!group.querySelector(".ms-tool-line:not([hidden])");
          group.open=q||filter.value||group.dataset.tools==="Session";
        }
        form.querySelector("[data-count]").textContent=count+" of "+data.items.length+" tools";
      }
      search.oninput=filter.onchange=update;
      update();
    }catch(e){if(ticket===pane.toolTicket)output(pane,detail("Tool access",e.message,true));}
  }
  function brief(pane,c){
    const {p}=c;
    const leaders=vals(A).filter(x=>x.id===p.lead||x.role==="Leader"&&x.enabled);
    const readonly=p.status==="archived";
    const fields='<div class="ms-pair">'+field("name","Project name",p.name)+select("lead","Project Leader",leaders,p.lead)+
      field("repo","Repository reference",p.repo,false,true)+select("priority","Priority",["High","Normal","Low"],p.priority||"Normal")+'</div>'+
      row("Objective","The goal received by the project team.",link(pURL(p,"goal"),"Open objective"))+
      row("Team instructions","The directions everyone receives in this project.",link(pURL(p,"instructions"),"Open instructions"))+
      row("Project notes","Reference material for the project. The standard chat introduction leaves these out.",link(pURL(p,"notes"),"Open notes"))+
      '<fieldset class="ms-team"><legend>Project team</legend><small>The Leader is always included. Open a name to see what that person receives.</small>'+
      vals(A).map(a=>'<div><label class="check"><input type="checkbox" name="team" value="'+esc(a.id)+'" '+(p.team.includes(a.id)?"checked":"")+'>'+esc(a.name+" · "+a.role)+'</label>'+
        (member(p,a)?link(aURL(a,"receives",p),"View settings"):"")+'</div>').join("")+'</fieldset>';
    formPage(pane,c,intro("Brief & team","Choose who works here. Each written instruction has its own full writing page.",p.name),
      fields,readonly?"Archived · Read only":"Applies to this project",d=>updateProject(p,{name:d.get("name"),lead:d.get("lead"),team:d.getAll("team"),repo:d.get("repo"),priority:d.get("priority")}),readonly);
  }
  function profile(pane,c){
    const {a,p}=c;
    const start=intro("Role & memory","These choices follow "+a.name+" across projects. The project team’s instructions are added separately.","Agent only");
    const guide=row("Role guide","Created from the role. The agent reads it when starting a conversation.",link(aURL(a,"role",p),"Read or edit"));
    if(a.history){
      pane.innerHTML=start+guide+row("Standing guidance","This specialist uses the same guidance across all projects.",link(aURL(a,"model",p),"Model & guidance"))+
        detail("Current guidance",a.memory||"No additional guidance.")+link("#team/"+a.id+"/skills","Assigned skills","arrow-up-right");
      return;
    }
    const roles=["Developer","Leader","System administrator","Librarian","Director of Engineering Excellence","Code & Fidelity Reviewer","MCL Engineer"];
    const editable=!a.engines?.length&&!a.local&&!a.control?.route;
    const fields='<div class="ms-pair">'+select("role","Role",Array.from(new Set([...roles,a.role])),a.role)+
      select("parallel","Concurrent projects",["1","2","3","4","5","6","7","8"],String(a.parallel||3))+
      (editable?select("runtime","Runtime",Array.from(new Set([a.runtime,"Codex CLI","Claude Code CLI","Qwen CLI","Custom CLI","Host inventory"])),a.runtime):"")+
      '</div><div data-compare></div>'+guide+
      row("Skills and experience","Describe responsibilities and the parts of the code this agent knows.",link(aURL(a,"skills",p),"Edit skills"))+
      row("Individual memory","Personal instructions and knowledge included in project conversations.",link(aURL(a,"memory",p),"Edit memory"))+
      row("Assigned skills","Review assigned guidance and proficiency.",link("#team/"+a.id+"/skills","View skills","arrow-up-right"))+
      (a.suggestion?detail("Suggested change",a.suggestion,true)+check("clear","Dismiss suggestion after saving","yes",false):"");
    let expectedGuide;
    const form=formPage(pane,c,start,fields,"Applies across all projects",d=>updateAgent(a,{role:d.get("role"),parallel:Number(d.get("parallel")),runtime:d.get("runtime")||a.runtime,clear:d.has("clear"),expected_guide:expectedGuide}));
    const role=form.elements.role,compare=form.querySelector("[data-compare]");
    const show=()=>{
      form.elements.parallel.closest("label").hidden=role.value!=="Leader";
    };
    show();
    role.onchange=async()=>{
      show();const chosen=role.value;
      compare.replaceChildren();expectedGuide=undefined;
      if(chosen===a.role)return;
      compare.innerHTML='<input type="checkbox" required hidden><p>Reading the two role guides…</p>';
      try{
        const [previous,next]=await Promise.all([settings.documentFor("role."+a.id),context({view:"role",role:chosen})]);
        if(role.value!==chosen)return;
        expectedGuide=previous.body;
        compare.innerHTML=detail("Current role guide",previous.body,true)+detail("Proposed role guide",next.text,true)+
          '<label class="check"><input type="checkbox" required> Replace the current guide for every project. This will replace custom wording.</label>';
      }catch(e){if(role.value!==chosen)return;role.value=a.role;show();compare.textContent=e.message;pane.update();}
    };
  }
  function leadership(pane,c){
    const p=c.scope==="p"?c.p:null,pid=p?.id||"",o=state.operations,def=o.leadership;
    const source=def.choices[pid]||{},locked=p?.status==="archived",leader=person(p?.lead);
    const inputs=Object.entries(def.fields).map(([id,f])=>{
      const policy=window.maestroGuidance.rule(id);
      const fixed=p&&!window.maestroGuidance.canEdit(id,"project");
      const inherited=p?f.choices[window.maestroGuidance.inherit(id,p)]?.[0]||"Leader decides":"";
      const options=[["",p?inherited+" (inherited)":"Leader decides"],...(p?[["none","Leader decides here"]]:[]),
        ...Object.entries(f.choices).map(([k,[label]])=>[k,label])];
      return '<div class="ms-choice"><div><label for="ms-'+id+'">'+esc(f.label)+'</label><small>'+esc(f.question)+
        '</small><p data-why="'+id+'"></p></div>'+
        '<div><select '+(fixed&&!source[id]?'disabled ':'')+'aria-label="'+esc(f.label)+'" name="'+id+'" id="ms-'+id+'">'+options.map(([k,label])=>'<option value="'+esc(k)+'" '+(k===source[id]?"selected":"")+(fixed&&k&&k!==source[id]?" disabled":"")+'>'+esc(label)+'</option>').join("")+
        '</select><small data-origin="'+id+'"></small></div></div>';
    }).join("");
    const fields=inputs+'<details class="ms-detail"><summary>Read the exact instructions</summary><div data-preview></div></details>'+
      (!locked?'<div class="ms-options">'+button("help","✦ Help with AI")+button("example","Try suggested choices")+button("clear",p?"Use inherited values":"Clear all choices")+'</div>':"")+
      '<div data-impact></div>';
    const form=formPage(pane,c,intro("Leadership",p?leader.name+" inherits the workspace choices and any personal exceptions. Change a preference here to apply it to this project only.":
      "Set how Leaders handle approved work. Projects can change individual preferences. These instructions leave permissions unchanged.",p?"Project only":"Workspace defaults"),
      fields,locked?"Archived · Read only":p?"Only "+p.name:"Projects that follow these choices",
      ()=>network.request("POST","operations",{action:"leadership",project:pid,leader:p?.lead,version:o.revision,choices:read()}),locked);
    const keys=Object.keys(def.fields);
    function read(){
      return Object.fromEntries(keys.map(k=>[k,form.elements.namedItem(k).value]).filter(([,v])=>v));
    }
    function update(){
      const current=read(),values=settings.leadershipValues(def,pid,current);
      for(const v of values){
        const inherit=v.f.choices[window.maestroGuidance.inherit(v.id,p)]?.[0]||"Leader decides";
        form.querySelector('[data-origin="'+v.id+'"]').textContent=p?(current[v.id]&&window.maestroGuidance.canEdit(v.id,"project")?"Project exception":""):o.standards.modes[window.maestroGuidance.rule(v.id).mode];
        form.querySelector('[data-why="'+v.id+'"]').textContent=(v.instruction||({
          initiative:"The Leader chooses whether to outline the approach or start immediately.",
          delegate:"The Leader chooses who owns each part of the work.",
          follow_up:"The Leader decides when to check progress and request corrections.",
          obstacle:"The Leader decides when a problem needs your input.",
          finish:"The Leader decides what evidence is enough to finish.",
          updates:"The Leader chooses which progress updates to share."
        }[v.id]||"The Leader decides within the approved scope."))+
          (p&&current[v.id]?window.maestroGuidance.canEdit(v.id,"project")?" Clearing this exception restores “"+inherit+"”.":" This saved exception is inactive. The inherited setting applies.":"");
      }
      form.querySelector("[data-preview]").innerHTML=settings.leadershipPreview(def,values);
      const changes=keys.filter(k=>source[k]!==current[k]);
      const affected=vals(P).filter(x=>x.status!=="archived"&&changes.some(k=>!def.choices[x.id]?.[k]));
      form.querySelector("[data-impact]").textContent=!p&&changes.length?(affected.length?"Would apply to "+affected.map(x=>x.name).join(", ")+".":"Existing project choices take precedence."):"";
    }
    const set=data=>{
      for(const id of keys)if(!form.elements.namedItem(id).disabled&&(!p||window.maestroGuidance.canEdit(id,"project")||!data[id]))form.elements.namedItem(id).value=data[id]||"";
      update();pane.update();
    };
    update();if(locked)return;
    pane.leadership=read;
    form.onchange=update;
    form.querySelector("[data-ms=example]").onclick=()=>set(def.suggested);
    form.querySelector("[data-ms=clear]").onclick=()=>set({});
    form.querySelector("[data-ms=help]").onclick=()=>window.maestroWriting.leadership(form,read(),
      obj=>settings.leadershipValues(def,pid,obj),set,pid);
  }

  function writingPage(pane,c,label,help,text,limit,commit,scope,field="body",locked=false){
    const tools='<div class="ms-paper"><div class="ms-paper-tools"><div>'+
      button("write","Write")+button("read","Formatted")+'</div><div class="ms-ai-bar"></div></div>'+
      '<textarea class="ms-text" name="'+field+'" maxlength="'+limit+'" aria-label="'+esc(label)+'" '+(field==="goal"?"required":"")+'></textarea>'+
      '<div class="ms-formatted" hidden></div><small class="ms-length"></small></div>';
    const audience=c.scope==="a"?"All projects for "+c.a.name:c.scope==="w"?"Workspace":c.page==="leader"?"Only "+person(c.p.lead).name+" on "+c.p.name:c.p.name;
    const form=formPage(pane,c,intro(label,help,c.scope==="a"?"Across projects":c.scope==="p"?"Project only":"Workspace"),tools,
      locked?"Archived · Read only":audience,()=>commit(area.value),locked);
    const area=form.querySelector(".ms-text"),preview=form.querySelector(".ms-formatted");
    if(!locked)window.maestroGuidance.attach(form,c,scope);
    pane.compare=async()=>{
      if(scope.guide&&scope.guide!=="handbook")return (await settings.documentFor(scope.guide)).body;
      const current=await network.request("GET","workspace");
      return scope.guide==="handbook"?current.handbook:scope.editingProject?current.projects[c.p.id][field]:current.agents[c.a.id][field];
    };
    area.defaultValue=text||"";area.value=text||"";
    const original=area.value;
    pane.dirty=()=>!locked&&area.value!==original;
    const update=()=>{
      form.querySelector(".ms-length").textContent=area.value.length.toLocaleString()+" / "+limit.toLocaleString();
      if(area.hidden)preview.innerHTML=settings.prose(area.value);
      pane.update?.();
    };
    function toggle(read){
      area.hidden=read;preview.hidden=!read;
      for(const b of form.querySelectorAll(".ms-paper-tools>div:first-child button"))b.setAttribute("aria-pressed",String(read===(b.dataset.ms==="read")));
      if(read)preview.innerHTML=settings.prose(area.value);
    }
    form.querySelector("[data-ms=read]").onclick=()=>toggle(true);
    form.querySelector("[data-ms=write]").onclick=()=>{toggle(false);area.focus({preventScroll:true});};
    if(locked)form.querySelector("[data-ms=write]").hidden=true;
    toggle(locked);update();
    area.addEventListener("input",update);
    if(!locked)window.maestroWriting.inline(area,label,limit,scope,()=>toggle(false));
  }
  function writingField(pane,c){
    const {page,p,a}=c;
    if(page==="handbook"){
      const old=state.handbook||"";
      return writingPage(pane,c,"Handbook",settings.handbookHelp,old,8000,
        text=>network.request("PUT","handbook",{text,expected:old}),{guide:"handbook",field:"body"});
    }
    if(c.scope==="p"){
      const [key,label,help,n]={
        goal:["goal","Objective","Everyone on this project receives this goal alongside the team instructions.",4000],
        instructions:["rules","Team instructions","Everyone on "+p.name+" receives these instructions. This project’s read-only switch is "+
          (state.operations.system.read_only_projects.includes(p.id)?"on.":"off. Turning it off grants no additional permission."),4000],
        notes:["notes","Project notes","Keep background information here. Use Team instructions for directions everyone should receive in chat.",8000]
      }[page];
      return writingPage(pane,c,label,help,p[key],n,text=>updateProject(p,{[key]:text}),
        {project:p.id,editingProject:true,field:key},key,p.status==="archived");
    }
    const memory=page==="memory";
    return writingPage(pane,c,memory?"Individual memory":"Skills and experience",
      memory?"Personal context "+a.name+" uses across projects. Keep project-specific directions in team instructions.":
      "Describe experience and responsibilities. This does not assign a new skill or change tool access.",
      a[page],memory?8000:600,text=>updateAgent(a,{[page]:text}),{agent:a.id,project:p?.id||"",field:page},page);
  }
  function sourceAccess(c){
    const {p}=c,locked=state.operations.system?.read_only_projects.includes(p.id);
    return intro("Source access","Read the team’s instructions and the technical controls together. Both apply to this project.",p.name)+
      detail("Team instructions",p.rules||"No additional instructions.",true)+link(pURL(p,"instructions"),"Open team instructions")+
      row("Read-only project",locked?"The server restricts source changes in this project.":"Each agent works in a separate checkout. The Leader handles merges, including edits to the same file.",
        value(locked?"On":"Off","Project only")+(p.status!=="archived"?'<button type="button" class="link" data-pref="access" data-key="'+esc(p.id)+'">Change</button>':""))+
      row("Source verification","See how the workspace checks integrated changes.",link(wURL("source"),"Source checks"));
  }
  function machineInfo(a,actual){
    const h=hostFor(a),tool=actual?.runtime||network.agentCLI(a);
    if(!h||!h.runtime_settings||!network.availableCLIs(h).includes(tool))
      return row("Machine settings","No configurable tool has been reported for this agent. Saved settings remain in place.",link("#machines","Machines"));
    const base=h.runtime_settings.defaults[tool]||{},own=h.runtime_settings.agents[a.id]?.[tool]||{};
    const opts=actual?.options||{...base,...own};
    const summary=row(h.name+" · "+tool,"A machine default applies until the agent chooses an exception. Tool default skips the machine’s choice for that option.",
      link(network.cliLink(h,a.id,tool),"Edit exceptions","arrow-up-right"))+row("Machine defaults","Applies to everyone using this tool on "+h.name+".",link(network.cliLink(h,"",tool),"View defaults","arrow-up-right"));
    const lines=network.cliGroups[tool].flatMap(([,fields])=>fields).map(f=>{
      const [key,label]=f;
      const restricted=actual?.readonly&&(actual.provider==="codex"?["sandbox","approval","network"].includes(key):key==="permission");
      const from=restricted?"Project read-only":Object.hasOwn(own,key)?own[key]==="native"?"Agent · tool default":"Agent override":
        Object.hasOwn(base,key)?"From "+h.name:"Tool default";
      return row(label,from,value(network.cliLabel(f,opts[key],tool,opts)||opts[key]||"Default",""));
    }).join("");
    const policy=h.runtime_settings.idle_minutes||{};
    return summary+row("Session timeout",Object.hasOwn(policy,a.id)?"Agent override":"From "+h.name,
      value(network.idleLabel(policy[a.id]??policy.default??30),"All providers"))+
      '<details class="ms-detail"><summary>Where each tool setting comes from</summary>'+lines+'</details>';
  }
  function receives(c,r,drafts){
    const {a,p}=c,leader=p?.lead===a.id;
    const introText=(drafts?"Preview with unsaved Leadership choices":"Saved setup for a new conversation")+
      (p?" in "+p.name:" in the private workspace")+". A running session may have earlier instructions.";
    const hasChat=r.provider&&a.runtime!=="Host inventory";
    const def=state.operations.leadership,choices={...def.choices,...drafts};
    const from=leader?settings.leadershipValues({...def,choices},p.id,choices[p.id]||{}):[];
    const jobs=vals(state.jobs||{}).filter(j=>j.agent===a.id&&j.project===p?.id&&j.temporary&&["running","queued"].includes(j.state));
    return intro("What "+a.name+" gets",introText,a.role)+projectContext(c)+window.maestroGuidance.preview(r,a,p)+
      (drafts?'<div class="ms-draft-note">Only Leadership drafts are included. All other inputs use saved values. '+
        Object.keys(drafts).map(pid=>link(pid?pURL(p):wURL(),pid?"Project draft":"Workspace draft")).join(" · ")+'</div>':"")+
      (!hasChat?'<p>This runtime does not use a standard conversation model. The saved material below is for reference.</p>':"")+
      (p?detail("Team instructions",p.rules||"No extra team instructions.",true)+link(pURL(p,"instructions"),"Open team instructions")+
        row("Project objective",p.goal,link(pURL(p,"goal"),"Open objective")):"")+
      (leader?row("Leadership",from.filter(v=>v.instruction||v.from==="This project").map(v=>v.f.label+" · "+v.label+" ("+v.from+")").join("\n")||
        "No extra preferences. The Leader uses judgment within the approved scope.",link(pURL(p),"Leadership"))+
        (r.leadership?detail("Exact Leadership instructions",r.leadership):"")+
        row("Leader rules",r.rules||"No additional rules for this Leader on this project.",link(pURL(p,"leader"),"Leader rules")):"")+
      row("Role and memory","These come from "+a.name+"’s profile and follow the agent across projects.",link(aURL(a,"profile",p),"Role & memory"))+
      detail("Role instructions",r.role)+detail("Memory",r.memory||"No additional memory.")+
      (r.architecture?detail("Project architecture · source evidence",r.architecture):"")+
      (hasChat?'<details class="ms-detail"><summary>Exact introduction for a new conversation</summary><pre>'+esc(r.instructions)+'</pre></details>':"")+
      row("Saved model",[r.runtime,workspaceUX.model(r.model)||"No explicit model",r.effort&&r.effort+" effort"].filter(Boolean).join(" · "),link(aURL(a,"model",p),"Model & tools"))+
      (r.repo?row("Project repository",r.repo,link(pURL(p,"access"),"Source access")):"")+
      jobs.map(j=>row("Temporary assignment model",[j.temporary.runtime,workspaceUX.model(j.temporary.model),j.temporary.level].filter(Boolean).join(" · "),"")).join("")+
      (p?row("Project read-only switch",r.readonly?"On · Restricts source changes.":"Off · Agents coordinate changes with the Leader.",link(pURL(p,"access"),"Source access")):"")+
      machineInfo(a,r)+row("Other guidance","Specialist reviews and writing help can read additional sources. The standard introduction does not include every handbook or skill.",
        link(wURL("guidance"),"Handbook"))+button("reload","Refresh saved setup");
  }
  async function display(pane,c){
    const {page,p,a,scope}=c;
    const revision=pane.signature;
    const matches=()=>pane.isConnected&&revision===pane.signature&&location.hash===c.url;
    pane.dirty=null;pane.update=null;
    if(["standards","exceptions","reviewmd"].includes(page)){
      return window.maestroGuidance.open(pane,c,{output,intro,link,detail,matches});
    }
    if(page==="chat"){
      const checked=!!state.operations.show_tools;
      output(pane,intro("Chat","Choose how much detail to show in agent replies.","Workspace")+
        row("Show tool calls","Show commands, searches and tool results in chat. This changes the display for everyone in the workspace. It leaves the original records intact.",
        '<input type="checkbox" id="ms-tools" aria-label="Show tool calls" '+(checked?"checked":"")+'>'));
      const toggle=pane.querySelector("#ms-tools");
      toggle.checked=checked;
      toggle.onchange=async()=>{
        toggle.disabled=true;
        try{await network.request("POST","operations",{action:"chat_display",show_tools:toggle.checked});await refresh(true);toast("Chat display saved.");}
        catch(e){toggle.checked=checked;toast(e.message);}
        finally{toggle.disabled=false;}
      };
      return;
    }
    if(page==="runtime")return output(pane,network.cliPage());
    if(page==="leadership")return leadership(pane,c);
    if(page==="work")return output(pane,settings.work(scope==="p"?p.id:""));
    if(page==="models")return output(pane,network.settings());
    if(page==="source")return output(pane,settings.source());
    if(page==="writing")return output(pane,settings.writing());
    if(page==="guidance")return output(pane,intro("Handbook","Open a guide to read or edit it. The audience below explains when it is used.","Workspace")+
      row("Handbook",settings.handbookHelp,link(wURL("handbook"),"Open"))+
      Object.entries(guides).map(([k,v])=>row(...settings.describe(v),link(wURL(k),"Open"))).join("")+
      row("Review guidance","Approve individual instructions in a saved document.",link(wURL("reviewmd"),"Review"))+
      row("Generated settings report","The server assembles saved settings for inspection. Change the controls at their source.",link("#health/report","System Health")));
    if(page==="access")return output(pane,sourceAccess(c));
    if(page==="brief")return brief(pane,c);
    if(page==="tools")return toolAccess(pane,c);
    if(page==="profile")return profile(pane,c);
    if(page==="model")return output(pane,intro("Model & tools","The normal model follows this agent. Temporary assignment choices leave the profile unchanged.","Across projects")+
      network.profile(a,"settings",true)+row("Model availability","Choices must be approved in the workspace and available on the machine.",link(wURL("models"),"Approved models"))+machineInfo(a));
    if(page==="machine")return output(pane,intro("Machine settings","These settings belong to a machine and its tools. The project can further restrict access.","Machine → Agent")+machineInfo(a));
    if(page==="receives"){
      const scroll=pane.scrollTop;
      if(!pane.firstChild)pane.innerHTML='<p role="status">Reading saved instructions…</p>';
      const pending={};
      if(p?.lead===a.id){
        for(const [pid,url] of [["",wURL()],[p.id,pURL(p)]]){
          const cached=kept.get(url);
          if(cached?.dirty?.()&&cached.leadership)pending[pid]=cached.leadership();
        }
      }
      const hasDrafts=Object.keys(pending).length>0;
      const preferences=hasDrafts&&!pane.savedOnly?pending:undefined;
      const info=await context({view:"session",agent:a.id,project:p?.id||"",preferences});
      if(matches()){
        output(pane,receives(c,info,preferences));
        if(hasDrafts){
          pane.querySelector(".ms-intro").insertAdjacentHTML("beforeend",button("compare",preferences?"Show saved version":"Preview Leadership drafts"));
          pane.querySelector("[data-ms=compare]").onclick=()=>{
            pane.savedOnly=!pane.savedOnly;pane.replaceChildren();pane.markup=null;
            display(pane,c).catch(e=>fail(pane,e));
          };
        }
        if(scroll)pane.scrollTop=scroll;else restore(pane,c);
      }
      return;
    }
    if(page==="leader"||page==="role"||Object.hasOwn(guides,page)){
      const key=page==="leader"?"project."+p.id:page==="role"?"role."+a.id:guides[page];
      pane.innerHTML='<p role="status">Reading guidance…</p>';
      const doc=await settings.documentFor(key);
      if(!matches())return;
      const [label,help]=settings.describe(key);
      const scopeInfo={field:"body",guide:key};
      if(page==="leader")scopeInfo.project=p.id;
      if(page==="role"){scopeInfo.agent=a.id;scopeInfo.project=p?.id||"";}
      writingPage(pane,c,label,help,doc.body,page==="leader"?8000:32000,
        body=>network.request("POST","operations",{action:"save_document",key,body,version:doc.version}),scopeInfo,"body",page==="leader"&&p.status==="archived");
      restore(pane,c);return;
    }
    if(a?.history&&["skills","memory"].includes(page))return profile(pane,c);
    return writingField(pane,c);
  }
  return {render,openGuide,redirectEdit,prepareDialog};
})();
