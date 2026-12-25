/* Captain interface for scoped, versioned Library files. */
window.libraryDesk=(()=>{
  const size=96*1024,call=(action,data={})=>window.maestroNetwork.request("POST","library/"+action,data);
  let cache="",routeKey="",generation=0,query="",scope="",task="";
  const button=(op,label,id="",cls="link")=>'<button type="button" class="'+cls+'" data-lib="'+op+'" data-item="'+esc(id)+'">'+esc(label)+'</button>';
  const audience=x=>x==="workspace"?"Workspace":x.startsWith("project/")?"Project · "+(P[x.slice(8)]?.name||"Former project"):"Personal · "+(A[x.slice(9)]?.name||"Former agent");
  const scopes=()=>[{id:"workspace",name:"Workspace"},...vals(P).map(p=>({id:"project/"+p.id,name:"Project · "+p.name})),...vals(A).map(a=>({id:"personal/"+a.id,name:"Personal · "+a.name}))];
  const summary=x=>esc(x.kind+" · "+audience(x.scope)+" · v"+x.version);
  const bytes=n=>n>=1048576?(n/1048576).toFixed(1)+" MiB":Math.ceil(n/1024)+" KiB";
  const when=t=>new Date(t*1000).toLocaleString();
  const tabNames={files:"Files",skills:"Skills",components:"Components",experience:"Experience"};
  function navigation(selected){
    return '<div class="tc-tabs ux-library" role="navigation" aria-label="Library">'+
      Object.entries(tabNames).map(([id,name])=>'<a href="#library'+(id==="files"?"":"/"+id)+'" '+
        (id===selected?'aria-current="page" class="selected"':'')+'>'+name+'</a>').join("")+'</div>';
  }
  let skillQuery="", category="";
  function list(data){
    const only=routeKey==="#library/skills";
    const pendingOnly=routeKey==="#library/pending";
    const items=data.items.filter(x=>only?x.kind==="Skill"&&x.status==="Published":(!pendingOnly||x.status==="Pending")&&(!scope||scope===x.scope));
    const groups=new Map();
    for(const x of items){
      const label=x.subject||x.name;
      const key=JSON.stringify([x.scope,x.kind,label.trim().toLowerCase()]);
      if(!groups.has(key))groups.set(key,{label,rows:[],pending:0});
      if(x.status==="Pending")groups.get(key).pending++;
      groups.get(key).rows.push('<div class="lib-item" data-kind="'+esc(x.kind)+'" data-search="'+
        esc([x.name,x.subject,x.kind,x.status,audience(x.scope)].join(" ").toLowerCase())+'">'+
        (x.status==="Pending"?'<input type="checkbox" data-review-file="'+esc(x.id)+'" aria-label="Select '+esc(workspaceUX.clean(label))+'">':"")+
        '<a class="line" href="#library/'+esc(x.id)+'"><div class="grow"><b>'+
        workspaceUX.heading(label,x.kind+" for review")+'</b><small>'+summary(x)+' · '+workspaceUX.when(x.at)+
        '</small></div>'+(x.status==="Pending"?workspaceUX.warning("Pending review"):pill(x.status,x.status==="Published"?"good":""))+ico("chevron-right")+'</a></div>');
    }
    const buckets=Array.from(groups.values(),({label,rows:linked,pending})=>{
      if(linked.length===1)return linked[0];
      return '<details class="lib-group"><summary>'+workspaceUX.heading(label,"Related library files")+' · '+linked.length+' files'+(pending?workspaceUX.warning(pending+" pending"):"")+'</summary>'+linked.join("")+'</details>';
    }).join("");
    const pending=data.items.filter(x=>x.status==="Pending").length;
    const review=only?"":'<div class="ux-filters"><div class="ux-switches"><a href="#library" '+(!pendingOnly?'aria-current="page"':'')+'>All</a><a href="#library/pending" '+(pendingOnly?'aria-current="page"':'')+'>Pending ('+pending+')</a></div>'+
      (items.some(x=>x.status==="Pending")?button("select","Select pending")+button("review","Review selected"):"")+'</div>';
    const teams=data.ownership.map((o,i)=>'<div class="line"><div class="grow"><b>'+esc(o.component)+'</b><small>'+
      esc(P[o.project]?.name)+" · "+esc(P[o.project]?.team.includes(o.agent)?A[o.agent]?.name:"Needs an owner")+
      '</small><small>'+esc(o.paths)+'</small></div>'+button("owner","Edit",i)+'</div>').join("");
    const filters=only?"":'<select id="lib-scope" aria-label="Filter by audience"><option value="">All collections</option>'+
      scopes().map(x=>'<option value="'+esc(x.id)+'" '+(scope===x.id?"selected":"")+'>'+esc(x.name)+'</option>').join("")+
      '</select><select id="lib-category" aria-label="File type"><option value="">All types</option>'+
      Array.from(new Set(data.items.map(x=>x.kind))).sort().map(k=>'<option '+(category===k?"selected":"")+'>'+esc(k)+'</option>').join("")+'</select>';
    return title("Library",only?"Open a published skill to assign it to an agent.":"Find shared files and guidance. Open a pending file to review it before publishing.",
      only?"":button("upload","Add file","","primary"))+navigation(only?"skills":"files")+
      '<div class="lib-find"><input aria-label="Search library" id="lib-query" type="search" placeholder="Find '+(only?"a skill":"a file, topic or status")+
      '" value="'+esc(only?skillQuery:query)+'">'+filters+'</div>'+
      review+panel(only?"Published skills":"Files",buckets+'<div class="empty" id="lib-empty">No matches. Try a different search or filter.</div>',
        '<div class="actions"><small id="lib-total" role="status"></small>'+button("refresh","Refresh")+"</div>")+
      (only?"":panel("Component ownership",teams||empty("Assign responsibility within a project."),button("owner","Assign"))+
        '<p class="lib-foot">'+esc(data.local?"Local reviews · "+data.model:"Local reviews unavailable")+'</p>');
  }
  function detail(x){
    const role=(r)=>'<section class="lib-note"><b>'+esc(r.role)+'</b><small>'+esc([r.status,r.model,when(r.at),r.goal].filter(Boolean).join(" · "))+'</small><div class="pf-prose">'+window.talk.formatted(r.answer||(r.status==="Failed"?"Local review failed. Retry when the model is available.":""))+'</div>'+(r.status==='Ready'&&valid?button('lesson','Draft lesson',r.id):'')+'</section>';
    const valid=x.status==="Published"||x.status==="Pending";
    const controls=x.status==="Uploading"?button("upload","Resume",x.id)+button("cancel","Cancel upload",x.id):
      button("download","Download",x.id)+(x.status==="Pending"?(x.basis===x.latest?button("publish","Publish",x.id,"primary"):button("rebase","Review changed version",x.id)):"")+(valid?button("archive","Archive",x.id):"");
    return '<a class="link" href="#library">‹ Library</a>'+title(workspaceUX.subject(x.subject||x.name,"Library file details"),summary(x))+
      '<section class="panel pad"><b>'+esc(x.status+" · "+bytes(x.bytes))+'</b><details><summary>File details</summary><p>'+esc(x.name)+'</p><p>'+esc(x.source||"No source note")+'</p></details><small>Submitted by '+esc(x.creator?A[x.creator]?.name:"Captain")+'</small><div class="actions">'+controls+'</div></section>'+
      (x.extract?'<details class="panel pad"><summary>Read document</summary>'+window.maestroSettings.prose(x.extract)+'<details><summary>Plain text</summary><pre class="gh-patch">'+esc(x.extract)+'</pre></details></details>':"")+
      window.agentSkills.detail(x)+
      (x.extract?panel("Specialist reviews",x.reviews.map(role).join("")+
      (valid?'<div class="lib-note"><small>New shared text revisions go to the Librarian. Reviews use excerpts and may use cloud models. Verify findings against the source.</small><div class="actions">'+button("curate","Ask Librarian",x.id)+button("evaluate","Ask Director",x.id)+button("fidelity","Code & fidelity",x.id)+'</div></div>':""),button("refresh","Refresh")):"")+
      '<details class="panel pad"><summary>Version and activity</summary>'+(x.subject&&x.source?'<p>'+esc(x.source)+'</p>':'')+'<p>SHA-256 · '+esc(x.sha)+'</p>'+x.events.map(e=>'<small>'+esc(when(e.at)+" · "+e.action+" · "+(e.actor?A[e.actor]?.name:"Captain"))+'</small>').join("")+'</details>';
  }
  let current;
  const picks=()=>Array.from(document.querySelectorAll("#lib-page .lib-item:not([hidden]) [data-review-file]"));
  function refreshPicks(){
    const all=picks(),n=all.filter(el=>el.checked).length;
    const go=document.querySelector('[data-lib="review"]'),pick=document.querySelector('[data-lib="select"]');
    if(go){go.disabled=!n;go.textContent=n?"Review selected ("+n+")":"Review selected";}
    if(pick){pick.disabled=!all.length;pick.textContent=n&&n===all.length?"Clear selection":"Select pending";}
  }
  document.addEventListener("change",e=>{if(e.target.matches("[data-review-file]"))refreshPicks();});
  async function batchReview(){
    const key=routeKey,files=[];
    const chosen=picks().filter(el=>el.checked);
    if(!chosen.length)return;
    for(const el of chosen){
      if(routeKey!==key)return;
      files.push(await call("detail",{id:el.dataset.reviewFile}));
    }
    if(routeKey!==key||modal.open)return;
    const entries=files.map((x,i)=>{
      const valid=x.status==="Pending"&&x.latest===x.basis&&!!x.extract;
      return '<section class="lib-note"><label class="check"><input type="checkbox" data-release="'+i+'" '+(valid?"":"disabled")+'>'+
        workspaceUX.heading(x.subject||x.name,"Library file review")+'</label><small>'+summary(x)+' · '+workspaceUX.when(x.at)+'</small>'+
        (valid?"":'<p>Open this file separately to review its version or contents.</p>')+
        '<details><summary>Read file and reviews</summary><p>'+esc(x.name)+'</p>'+window.maestroSettings.prose(x.extract||"")+
        x.reviews.map(r=>'<b>'+esc(r.role)+'</b>'+window.maestroSettings.prose(r.answer||r.status)).join("")+'</details></section>';
    }).join("");
    show("Review "+files.length+" files","<p>Check the files to publish to the audiences shown. Unchecked files stay unchanged. Published text may enter agent requests.</p>"+entries,"Publish checked files",async()=>{
      const list=Array.from(modal.querySelectorAll("[data-release]:checked"),el=>files[Number(el.dataset.release)]);
      if(!list.length)throw Error("Check the files you want to publish.");
      if(new Set(list.map(x=>JSON.stringify([x.scope,x.name]))).size!==list.length)throw Error("Choose one version per file.");
      let count=0;
      try{for(const x of list){await call("publish",{id:x.id});count++;}}
      catch(e){modal.close();await load();return toast(count+" published. Stopped. "+e.message);}
      modal.close();await load();toast(count+" published.");
    });
  }
  function filterRows(){
    const only=routeKey==="#library/skills";
    const key=(only?skillQuery:query).trim().toLowerCase();
    const rows=document.querySelectorAll("#lib-page [data-search]");
    let count=0;
    for(const el of rows){
      el.hidden=(!only&&category&&el.dataset.kind!==category)||!el.dataset.search.includes(key);
      if(!el.hidden)count++;
    }
    for(const group of document.querySelectorAll("#lib-page .lib-group")){
      group.hidden=!group.querySelector("[data-search]:not([hidden])");
      if(key)group.open=true;
    }
    refreshPicks();
    const label=document.querySelector("#lib-total");
    if(label)label.textContent=count+" of "+rows.length;
  }
  async function load(){
    const key=routeKey,turn=++generation;
    const id=["#library/skills","#library/pending"].includes(key)?"":key.split("/")[1];
    try{
      const data=await call(id?"detail":"catalog",id?{id}:{});
      if(turn!==generation)return;
      current=data;
      cache=id?detail(data):list(data);
    }catch(e){if(turn!==generation)return;cache=empty(esc(e.message))+button("refresh","Retry");}
    const page=document.querySelector("#lib-page");
    if(page&&location.hash===key){window.livePatch(page,cache);filterRows();}
  }
  function screen(){
    if(location.hash.split("/")[1]==="components"){routeKey="";return window.mcl.screen();}
    if(["experience","work"].includes(location.hash.split("/")[1])){routeKey="";return window.experience.screen();}
    if(routeKey!==location.hash){if(location.hash==="#library/pending")scope=category=query="";routeKey=location.hash;cache=empty("Opening Library…");load();}
    queueMicrotask(filterRows);
    return '<div id="lib-page">'+cache+'</div>';
  }
  addEventListener("hashchange",()=>{if(!location.hash.startsWith("#library")){routeKey="";generation++;}});
  document.addEventListener("input",e=>{if(e.target.id==="lib-query"){if(routeKey==="#library/skills")skillQuery=e.target.value;else query=e.target.value;filterRows();}});
  document.addEventListener("change",e=>{if(e.target.id==="lib-scope"){scope=e.target.value;load();}
    if(e.target.id==="lib-category"){category=e.target.value;filterRows();}});
  const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
  function encode(b){let s="";for(let i=0;i<b.length;i+=8192)s+=String.fromCharCode(...b.subarray(i,i+8192));return btoa(s);}
  function progress(text){const el=modal.querySelector("#lib-progress");if(el)el.textContent=text;}
  async function upload(x){
    show(x?"Resume upload":"Add to Library",'<label>File · up to 64 MiB<input type="file" name="file" required></label>'+
      (x?'<p>Select the original '+esc(x.name)+'</p>':select("scope","Audience",scopes(),scope||"workspace")+select("kind","Collection",["File","Knowledge","Lesson","Skill"],"File")+field("source","Source or revision note","",false,true))+
      '<small>Files stay pending until you publish them. An identical name in the same collection creates a revision.</small><p id="lib-progress" role="status"></p>',"Upload",async d=>{
        if(task)throw Error("A transfer is in progress.");
        const file=d.file;
        if(!file.size||file.size>64*1024*1024)throw Error("Choose a nonempty file up to 64 MiB.");
        task="upload";
        try{
          progress("Checking file…");
          const buf=new Uint8Array(await file.arrayBuffer()),hash=await sha(buf),parts=[];
          if(x&&(x.sha!==hash||file.name!==x.name))throw Error("Choose the original file.");
          for(let i=0;i<buf.length;i+=size)parts.push(await sha(buf.subarray(i,i+size)));
          const {id,status,missing}=await call("offer",{scope:(x||d).scope,kind:(x||d).kind,source:(x||d).source,name:file.name,bytes:file.size,sha:hash,parts});
          if(status==="Uploading"){
            for(const [n,i] of missing.entries()){
              progress("Sending "+(n+1)+" of "+missing.length+" remaining chunks");
              await call("put",{id,index:i,body:encode(buf.subarray(i*size,(i+1)*size))});
            }
            await call("finish",{id});
          }
          modal.close();location.hash="library/"+id;if(routeKey===location.hash)load();
        }finally{task="";}
      });
  }
  async function download(id){
    if(task)throw Error("A transfer is in progress.");
    task="download";
    try{
      const m=await call("manifest",{id}),buf=new Uint8Array(m.bytes);
      for(let i=0;i<m.parts.length;i++){
        const data=await call("get",{id,index:i});
        const block=Uint8Array.from(atob(data.body),c=>c.charCodeAt(0));
        if(await sha(block)!==m.parts[i])throw Error("Damaged chunk.");
        buf.set(block,i*size);
      }
      if(await sha(buf)!==m.sha)throw Error("File verification failed.");
      const a=document.createElement("a");
      a.href=URL.createObjectURL(new Blob([buf],{type:"application/octet-stream"}));
      a.download=m.name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),60000);
    }finally{task="";}
  }
  function owner(x){
    const projects=vals(P).filter(p=>p.status!=="archived");
    if(!projects.length)throw Error("Choose an active project first.");
    const pid=x?.project||projects[0].id;
    const who=id=>select("agent","Responsible agent",P[id].team.map(i=>A[i]).filter(a=>a.enabled).concat(x?[{id:"remove",name:"Remove ownership"}]:[]),x?.agent||P[id].lead);
    show("Component ownership",(x?'<p>'+esc(P[pid].name+" · "+x.component)+'</p>':select("project","Project",projects,pid)+field("component","Component"))+'<div id="lib-agent">'+who(pid)+'</div>'+field("paths","Source paths or interfaces",x?.paths||"",true,true)+'<small>This records responsibility and grants no additional access.</small>',"Save",async d=>{
      await call("owner",{project:x?.project||d.project,component:x?.component||d.component,agent:d.agent==="remove"?"":d.agent,paths:d.paths});
      modal.close();load();
    });
    if(!x)modal.querySelector("[name=project]").onchange=e=>document.querySelector("#lib-agent").innerHTML=who(e.target.value);
  }
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-lib]");if(!b)return;
    const {lib:op,item:id}=b.dataset;b.disabled=true;
    try{
      if(op==="select"){const all=picks(),yes=all.some(el=>!el.checked);for(const el of all)el.checked=yes;refreshPicks();return;}
      if(op==="review")return await batchReview();
      if(op==="refresh")return await load();
      if(op==="upload")return await upload(id?current:null);
      if(op==="lesson"){
        const x=current,r=x.reviews.find(y=>y.id===id);
        show("Draft lesson",field("name","Name",x.name.replace(/\.[^.]+$/,"")+"-lesson.md")+field("text","Edit and verify this suggestion",r.answer,true)+
        "<small>"+esc(audience(x.scope))+" · Saves a pending draft. Publishing is separate.</small>","Save draft",async d=>{
          const result=await call("lesson",{id:x.id,review:r.id,...d});modal.close();location.hash="library/"+result.id;
        },x.scope.startsWith("project/")?{project:x.scope.slice(8)}:x.scope.startsWith("personal/")?{agent:x.scope.slice(9)}:{});return;
      }
      if(op==="rebase"){
        show("Changed version","<p>Review the latest source before making this draft a new revision.</p>"+(current.latest?'<a href="#library/'+esc(current.latest)+'" target="_blank">Open current version</a>':"The previous version was archived."),"Keep as new draft",async()=>{await call(op,{id});modal.close();load();});return;
      }
      if(op==="download")return await download(id);
      if(op==="owner")return owner(id?current.ownership[Number(id)]:null);
      if(op==="fidelity"){
        show("Code & fidelity review",field("goal","Requirements and agreed design","",true)+"<small>Local text review only. Include relevant acceptance criteria.</small>","Review",async d=>{
          await call("review",{id,role:"Code & Fidelity Reviewer",goal:d.goal});modal.close();await load();
        });return;
      }
      if(op==="curate"||op==="evaluate"){
        await call("review",{id,role:op==="curate"?"Librarian":"Director of Engineering Excellence"});await load();return;
      }
      const label=op==="publish"?"Publish":op==="archive"?"Archive":"Cancel upload";
      show(label+" file","<p>"+esc(current.name+" · "+audience(current.scope))+"</p><p>"+(op==="publish"?"Approved files sync to eligible Runtime Clients. Text references may enter matching agent requests.":op==="archive"?"Stops future distribution. Previously received copies may remain.":"Discard verified chunks for this upload?")+"</p>",label,async()=>{
        await call(op,{id});modal.close();if(op==="cancel")location.hash="library";else load();
      });
    }catch(e){toast(e.message);}finally{b.disabled=false;}
  });
  setInterval(()=>{if(route==="library"&&!document.hidden&&!modal.open&&current?.reviews?.some(r=>["Running","Queued"].includes(r.status)))load();},5000);
  return {screen,navigation,reload:load};
})();

// Keep enrichment off the chat surface. All mutations are explicit Captain actions.
window.experience=(()=>{
  const api=(op,d={})=>window.maestroNetwork.request("POST","library/"+op,d);
  const action=(op,label,id="")=>'<button type="button" class="link" data-exp="'+op+'" data-key="'+esc(id)+'">'+esc(label)+'</button>';
  const link=(route,label)=>'<a class="link" href="#'+esc(route)+'">'+esc(label)+'</a>';
  const fmt=t=>t?new Date(t*1000).toLocaleString():"";
  const agent=id=>A[id]?.name||"Unassigned";
  const row=(label,info,extra="")=>'<div class="line"><div class="grow"><b>'+esc(label)+'</b><small>'+esc(info)+'</small></div>'+extra+'</div>';
  const fold=(label,content)=>'<details class="exp-fold"><summary>'+esc(label)+'</summary>'+content+'</details>';
  const body=t=>'<p class="text">'+esc(t)+'</p>';
  const metrics=m=>m.level+" · "+m.confidence+" confidence · "+m.independent+"/"+m.count+" independent · "+m.complex+" complex · "+m.rework+" rework · "+m.regressions+" regressions · "+m.blocked+" blocked";
  const list=(rows,project=false)=>rows.map(m=>row(project?P[m.name]?.name:m.name,metrics(m))).join("")||empty("No verified outcomes yet.");
  const jobLink=j=>link("library/work/"+j.id,"Review & feedback");
  let routeKey="",cache="",ticket=0,current,project,job,origin="",who="";
  function profile(data){
    const a=A[who],m=data.agents[who];
    const facts=data.facts.filter(x=>x.agent===who).sort((x,y)=>y.ended-x.ended);
    const jobs=facts.map(x=>{
      const j=state.jobs[x.job];
      const info=[P[x.project]?.name,x.state,x.role,x.skills,x.references?.length?x.references.length+" references":"","Attempt "+x.attempt,x.engine?.runtime,workspaceUX.model(x.engine?.model)||"Model unspecified",x.engine?.level,x.seconds!=null?x.seconds+"s":"",fmt(x.ended)].filter(Boolean).join(" · ");
      return row(workspaceUX.subject(j?.task,"Project work update"),info,j?.attempt===x.attempt?jobLink(j):"");
    }).join("");
    return title("Library","See what an agent has worked on and which skills have evidence.")+window.libraryDesk.navigation("experience")+
      '<label>Agent<select id="exp-agent">'+vals(A).map(x=>'<option value="'+esc(x.id)+'" '+(x.id===who?"selected":"")+'>'+esc(x.name)+'</option>').join("")+'</select></label>'+
      window.agentSkills.profile(a)+fold("All assessed skills",list(m.skills))+
      panel("Work history",jobs||empty("No completed work yet."))+
      fold("Project familiarity",list(m.projects,true))+
      fold("Agent and model together",list(m.pairs))+
      fold("Model history across agents",body("Only identified models are included. These observations depend on task mix and agent experience.")+list(data.models))+
      fold("How ratings work",body("Completion alone earns no rating. Only outcomes confirmed by the Captain count. Repeated attempts count once per assignment. Blocked work is tracked separately. Proficient requires 3 independent outcomes and 75% success. Advanced requires 5, including 2 complex, and 80%. Expert requires 8, including 4 complex, 90%, a reusable contribution and no recorded regressions. Confidence increases at 4 and 10 distinct assessed assignments."));
  }
  const partLabel=name=>name.split("/").pop().replace(/[_-]+/g," ").replace(/^./,c=>c.toUpperCase());
  const partLink=(name,title=partLabel(name))=>'<a href="#'+project.id+'/architecture/components/'+encodeURIComponent(name)+'" title="'+esc(name)+'">'+esc(title)+'</a>';
  const goArch=(view,name="")=>location.hash=project.id+"/architecture/"+view+(name?"/"+encodeURIComponent(name):"");
  const navArch=(view,text,part="")=>'<a class="link" href="#'+project.id+'/architecture/'+view+(part?"/"+encodeURIComponent(part):"")+'">'+esc(text)+'</a>';
  const panelChoice=(attr,items,value)=>workspaceUX.switcher("Architecture "+attr,items,value,"data-arch-"+attr);
  let timer, filterPart="",zoom=1,owners=false;
  function coverage(m){
    const progress=m.scan?.state,err=progress==="Failed",busy=["Queued","Scanning"].includes(progress);
    const state=err?"Refresh failed. Check the branch and repository access.":busy?"Scan in progress":!m.at?"Waiting for the first scan":m.partial?"Partial scan · Unchecked paths are unknown":!m.coverage?.policy?"Limited coverage · Earlier scanner":"Source inventory verified";
    const subtitle=(["github","release"].includes(m.origin)?m.branch:agent(m.origin)+" · working copy");
    const summary=(err||m.partial||!m.coverage?.policy?workspaceUX.warning(state):'<b>'+esc(state)+'</b>')+
      (m.at?'<small>'+esc(subtitle)+' · '+workspaceUX.when(m.at)+'</small>':'');
    const check=m.scan?.branch||m.tracked;
    const details=body("Source inventory covers eligible source files only. Generated, private and unsupported paths are excluded. Static references cannot prove runtime behavior.")+
      body(m.at?m.count+" recorded files · "+(m.coverage.parsed??"Unknown")+" parsed · "+(m.coverage.parser||"Earlier scanner")+
        "\n"+(["github","release"].includes(m.origin)?"Commit "+m.commit:"Working revision and local edits unknown. Baseline "+(m.branch||"unavailable")):"No source snapshot available.")+
      Object.entries(m.coverage.skipped||{}).map(([key,n])=>body(key+" · "+(n??"unknown"))).join("")+
      (m.scan.at?body("Tracked repository check · "+fmt(m.scan.at)+" · "+(check||"default branch")):"")+
      (project.status==="active"?action("refresh-map","Refresh")+action("baseline","Choose branch"):"");
    return workspaceUX.scanBar(summary,details);
  }
  function edgeList(m,c){
    const side=out=>{
      const proofs=m.proofs.filter(e=>(out?e.source:e.target)===c.name);
      return '<div><h3>'+(out?"Depends on":"Used by")+'</h3>'+(proofs.map(e=>'<details><summary>'+esc(partLabel(out?e.target:e.source))+
        '<small>Confirmed by scan</small></summary>'+body(e.kind+" · "+e.path+(e.line?":"+e.line:"")+" → "+e.file)+
        partLink(out?e.target:e.source,"Open part ›")+edgeAsk(e)+'</details>').join("")||'<small>No verified references in this scan.</small>')+'</div>';
    };
    return '<div class="ar-edges">'+side(true)+side(false)+'</div>';
  }
  let decisionState="All", period="latest",compare=[],filter="";
  const pickParts=(m,selected)=>select("part-filter","Part",[{id:"*",name:"All parts"},...m.components.map(x=>({id:x.name,name:x.name}))],selected||"*");
  const led=()=>agent(project.lead);
  const askButton=(label,scope)=>project.status==="active"?action("ask","Ask "+led()+(label?" "+label:""),scope):"";
  const edgeAsk=e=>askButton("about this connection",e.source+" → "+e.target+" · "+(e.path||e.label));
  const partActions=c=>navArch("decisions","Decisions for this part",c.name)+navArch("changes","Changes to this part",c.name)+askButton("about this part",c.name);
  const decisions=()=>state.talk.decisions[project.id]||[];
  function choiceRows(m,part){
    const controls='<div class="ar-tools">'+pickParts(m,part)+panelChoice("status",["All","Proposed","Accepted","Disputed","Superseded"].map(x=>[x,x]),decisionState)+action("record","Record decision")+'</div>';
    const rows=decisions().slice().reverse().map(x=>{
      const label=x.superseded?"Superseded":x.status||"Accepted";
      if((decisionState!=="All"&&label!==decisionState)||(part&&x.component!==part))return "";
      return workspaceUX.listRow({key:x.id,title:'<details><summary>'+workspaceUX.heading(x.text,"Project direction")+'</summary>'+body(x.text)+body(x.reason||"No reason recorded.")+
        askButton("about this decision","Decision · "+x.text.slice(0,550))+'</details>',source:x.component||"Project",status:workspaceUX.statusPill(label,label==="Accepted"?"green":label==="Disputed"?"amber":"grey"),
        owner:"Captain",date:new Date(x.at*1000).toLocaleDateString(),action:x.superseded||x.milestone?"":action("record","Replace",x.id)});
    }).join("");
    return controls+(rows?arTable(["Decision","Affects","Status","Made by","Date",""],rows):workspaceUX.emptyCard("No matching decisions","Record a choice or change the filters.",action("record","Record decision")));
  }
  const arTable=(names,rows)=>'<div class="work-table ar-table"><table><thead><tr>'+names.map(x=>'<th>'+x+'</th>').join("")+'</tr></thead><tbody>'+rows+'</tbody></table></div>';
  function ranges(m,part){
    const choices=[["latest","Since last verified"],["sprints","Last 3 sprints"],["pick","Pick revisions"],["working","Working copy"]];
    let controls='<div class="ar-tools">'+panelChoice("period",choices,period)+pickParts(m,part)+'</div>';
    const series=m.series||[];
    if(period==="sprints")return controls+(m.sprint_ranges?.map(x=>'<h3>Sprint '+esc(String(x.number||""))+'</h3>'+difference(x.result,part)).join("")||workspaceUX.emptyCard("Sprint comparison unavailable","This project has no completed sprint with verified start and delivery revisions.",navArch("components","View components")));
    if(period==="working")return controls+(["github","release"].includes(m.origin)?body(m.sources.length?"Choose an agent’s working copy under Source.":"No agent checkout has reported yet."):difference(m.comparison,part));
    if(period==="pick"){
      if(series.length<2)return controls+body("Two verified revisions of this branch are needed.");
      const options=series.map((x,i)=>({id:x.sha,name:fmt(x.at)+" · "+(i===0?"Latest":"Revision "+(series.length-i))}));
      controls+='<div class="ar-tools">'+select("before","From",options,compare[0]||series[1].sha)+select("after","To",options,compare[1]||series[0].sha)+action("compare","Compare")+'</div>';
    }
    return controls+difference(m.range,part);
  }
  function difference(d,part){
    if(!d?.available)return workspaceUX.emptyCard("Comparison unavailable","Both revisions must be verified on this branch. Earlier totals without coverage are excluded.",navArch("scan","Scan details"));
    const match=k=>!part||k===part||k.startsWith(part+"/");
    const unknown=d.unknown.filter(match),confirmed=["added","changed","renamed","removed"].flatMap(k=>d[k].filter(path=>Array.isArray(path)?path.some(match):match(path)).map(path=>[k,Array.isArray(path)?path.join(" → "):path]));
    const n=v=>!d.complete&&!v?"Unknown":v;
    const cards=[["Confirmed changes",n(confirmed.length)],["Unverified paths",unknown.length||n(0)],["Confirmed removals",n(d.removed.filter(match).length)]];
    const groups=new Map();
    for(const path of unknown){
      const area=path.includes("/")?path.slice(0,path.lastIndexOf("/")):"Root";
      if(!groups.has(area))groups.set(area,[]);
      groups.get(area).push(path);
    }
    const rows=[...confirmed,...Array.from(groups,([area,paths])=>["unknown",area,paths])].map(([kind,path,paths],i)=>workspaceUX.listRow({
      key:String(i),title:paths?fold(path,body(paths.join("\n"))):esc(path),source:paths?paths.length+" paths":"Source",
      status:workspaceUX.statusPill(kind[0].toUpperCase()+kind.slice(1),paths?"grey":"blue"),owner:paths?"Coverage or base differs":"Git evidence",date:"",action:askButton("",path)
    })).join("");
    return '<div class="ar-stats">'+cards.map(([name,value])=>'<div><b>'+value+'</b><small>'+name+'</small></div>').join("")+'</div>'+
      (unknown.length?workspaceUX.warning("Unverified paths cannot establish a removal."):"")+
      (d.base?fold("Revision evidence",body(d.base+" → "+d.head)+askButton("about these changes",d.base+" → "+d.head)):"")+
      (d.new_edges?.length?fold("New source references",body(d.new_edges.map(x=>x.join(" → ")).join("\n"))):"")+
      (d.lost_edges?.length?fold("References no longer observed",body(d.lost_edges.map(x=>x.join(" → ")).join("\n"))):"")+
      (rows?arTable(["Area","Scope","Status","Reason","",""],rows):body("No confirmed changes in this scope."));
  }
  function question(scope){
    const p=project,lead=p.lead,m=current;
    const reference=[p.name,scope,["github","release"].includes(m.origin)?m.branch:agent(m.origin)+" · working copy",["github","release"].includes(m.origin)?m.commit:"",m.partial?"Partial scan":""].filter(Boolean).join(" · ");
    const route="dm."+p.id+"."+lead;
    const client_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
    return show("Ask "+esc(led()),body("Private project conversation. Asking a question starts no work.")+
      field("question","Question","",true)+field("reference","Attached evidence · edit or clear",reference,true,true),"Send question",async d=>{
        if(P[p.id]?.lead!==lead)throw Error("The project Leader changed. Reopen this question.");
        const text=d.question.trim()+(d.reference.trim()?"\n\nArchitecture evidence · "+d.reference.trim():"");
        if(!d.question.trim())throw Error("Enter a question.");
        await maestroNetwork.request("POST","conversations/"+route+"/messages",{text,client_id,informational:true});
        modal.close();location.hash="messages/"+lead+"/"+p.id;
      },{project:p.id,agent:lead});
  }
  function recordDecision(prior){
    const p=project,x=decisions().find(y=>y.id===prior);
    return show(prior?"Replace decision":"Record decision",field("text","Decision",x?.text||"",true)+
      field("reason","Why", "",true,!prior)+select("component","Affects",[{id:"*",name:"Project"},...current.components.map(c=>({id:c.name,name:c.name}))],x?.component||filter||"*")+
      (prior?"":select("status","Status",["Accepted","Proposed","Disputed"],"Accepted")),"Save decision",async d=>{
        await maestroNetwork.request("POST","projects/"+p.id+"/decisions",{...d,prior,component:d.component==="*"?"":d.component});
        modal.close();await refresh(true);load();
      },{project:p.id});
  }
  function parts(m,selected){
    const c=m.components.find(x=>x.name===selected)||m.components.find(x=>x.depends.length+x.affected.length)||m.components[0];
    if(!c)return workspaceUX.emptyCard("No components verified","Check the source and scan coverage.",action("reload","Check again"));
    const list='<input type="search" id="part-search" placeholder="Find a part" aria-label="Find a part" value="'+esc(filterPart)+'">'+
      m.components.map(x=>'<a class="ar-part" data-name="'+esc(x.name)+'" href="#'+project.id+'/architecture/components/'+encodeURIComponent(x.name)+'" '+(x===c?'aria-current="page"':'')+(x.name.toLowerCase().includes(filterPart.toLowerCase())?'':' hidden')+'><b>'+esc(partLabel(x.name))+'</b><small>'+esc(x.name)+'</small></a>').join("");
    const details='<div class="ar-back">'+navArch("components","‹ All parts")+'</div><h2>'+esc(partLabel(c.name))+'</h2><small>'+esc(c.name)+'</small>'+
      body(c.notes|| (c.count?c.count+" source files in the selected view.":"Defined ownership area. File coverage unknown."))+
      '<div class="ar-tools">'+[["Primary owner",c.owner],["Backup owner",c.secondary]].map(([t,k])=>'<div><b>'+esc(agent(k))+'</b><small>'+t+'</small></div>').join("")+
      action("assign","Ownership",c.name)+action("notes","Notes & backup",c.name)+'</div>'+edgeList(m,c)+
      '<h3>What could be affected?</h3>'+body(c.affected.length?"Check changes here against "+c.affected.map(partLabel).join(", ")+". These parts reference this area.":"No callers verified. Check dynamic and external consumers separately.")+
      (c.files.length?fold("Source evidence · "+c.files.length,c.files.map(f=>fileLink(m,f)).join("")):"")+
      c.collection.map(r=>link("library/"+r.id,r.name+" v"+r.version)).join("")+
      (c.familiarity.length?fold("Familiarity",c.familiarity.map(r=>row(agent(r.agent)+" · "+r.currency,metrics(r))).join("")):body("Familiarity unknown · No verified work recorded for this part."))+
      '<div class="ar-tools">'+partActions(c)+'</div>';
    return workspaceUX.split(list,details,selected);
  }
  function fileLink(m,path){
    const repo=githubDesk.repoOf(project);
    return ["github","release"].includes(m.origin)&&repo?'<a class="ar-file" target="_blank" rel="noopener noreferrer" href="https://github.com/jmiedreich-ux/'+encodeURIComponent(repo)+'/blob/'+encodeURIComponent(m.commit)+'/'+path.split("/").map(encodeURIComponent).join("/")+'">'+esc(path)+'</a>':body(path);
  }
  // Keep both directions of a dependency on one line. Evidence stays separate below.
  function mapLayout(parts,edges){
    const neighbors=new Map(parts.map(p=>[p.name,new Set()]));
    const pairs=new Map();
    for(const e of edges){
      if(!neighbors.has(e.source)||!neighbors.has(e.target)||e.source===e.target)continue;
      neighbors.get(e.source).add(e.target);
      neighbors.get(e.target).add(e.source);
      const key=JSON.stringify([e.source,e.target].sort());
      if(!pairs.has(key))pairs.set(key,{a:e.source,b:e.target,edges:[]});
      pairs.get(key).edges.push(e);
    }
    const degree=p=>neighbors.get(p.name).size;
    const separate=parts.filter(p=>!degree(p));
    const remaining=parts.filter(degree).sort((a,b)=>degree(b)-degree(a)||b.count-a.count);
    const nodes=[],links=[...pairs.values()];
    // Keep each connected group together, placing its busiest part first.
    const seen=new Set(),byName=new Map(parts.map(p=>[p.name,p]));
    for(const root of remaining){
      if(seen.has(root.name))continue;
      const queue=[root];seen.add(root.name);
      for(const p of queue){
        nodes.push(p);
        for(const name of neighbors.get(p.name))if(!seen.has(name)){
          seen.add(name);queue.push(byName.get(name));
        }
      }
    }
    const small=nodes.length<=5,cols=small||phoneMap.matches?3:Math.min(5,Math.ceil(Math.sqrt(nodes.length)));
    const rows=small?3:Math.ceil(nodes.length/cols);
    const cells=[[1,1],[0,1],[2,1],[1,0],[1,2]];
    // Opposite spokes should have as few links between them as possible.
    if(small&&nodes.length>=4){
      const outer=nodes.slice(1);
      let best=Infinity;
      for(let i=1;i<outer.length;i++){
        const order=[outer[0],outer[i],...outer.slice(1).filter(p=>p!==outer[i])];
        const score=[0,2].filter(k=>order[k+1]&&neighbors.get(order[k].name).has(order[k+1].name)).length;
        if(score<best){best=score;nodes.splice(1,outer.length,...order);}
      }
    }
    const scale=phoneMap.matches?2:1;
    const width=cols*284,height=(rows*118+24)*scale;
    const pos=new Map(nodes.map((p,i)=>{
      const [col,row]=small?cells[i]:[i%cols,Math.floor(i/cols)];
      return [p.name,{x:142+col*284,y:(64+row*118)*scale,index:i}];
    }));
    return {nodes,separate,links,width,height,pos,scale,small};
  }
  // Clip to the card edges. Route long spans through the gutters, outside intervening cards.
  function wire(a,b,index,scale,small){
    const dx=b.x-a.x,dy=b.y-a.y;
    if(Math.abs(dx)<=284&&Math.abs(dy)<=118*scale){
      const t=Math.min(101/Math.abs(dx),32*scale/Math.abs(dy));
      return 'M'+(a.x+dx*t)+' '+(a.y+dy*t)+' L'+(b.x-dx*t)+' '+(b.y-dy*t);
    }
    const lane=index%5*4;
    if(dy===0){
      const y=a.y+(small?176:51+lane)*scale,side=Math.sign(dx)*70;
      return 'M'+(a.x-side)+' '+(a.y+32*scale)+' V'+y+' H'+(b.x+side)+' V'+(b.y+32*scale);
    }
    if(dx===0){
      const x=small?18:a.x-118-lane,side=Math.sign(dy)*16*scale;
      return 'M'+(a.x-101)+' '+(a.y-side)+' H'+x+' V'+(b.y+side)+' H'+(b.x-101);
    }
    const x=a.x+Math.sign(dx)*(118+lane),y=b.y-Math.sign(dy)*(50+lane)*scale;
    return 'M'+(a.x+Math.sign(dx)*101)+' '+a.y+' H'+x+' V'+y+' H'+b.x+' V'+(b.y-Math.sign(dy)*32*scale);
  }
  const phoneMap=matchMedia("(max-width:550px)");
  phoneMap.addEventListener("change",()=>{
    if(document.querySelector("#exp-view .ar-canvas")&&current?.components)redrawMap();
  });
  function redrawMap(){
    const canvas=document.querySelector(".ar-canvas"),id=canvas?.dataset.lock;
    cache=architecture(current);
    window.livePatch(document.querySelector("#exp-view"),cache);
    if(id)traceMap(document.querySelector(".ar-canvas"),id,true);
  }
  function graph(m,intent){
    const all=intent?m.design?.parts||[]:m.components.filter(x=>x.count);
    if(!all.length)return workspaceUX.emptyCard(intent?"No design proposed yet":"No source parts verified",intent?"The project Leader can propose a design. Observed shows what the source confirms.":"Check scan details or choose another source.",intent?navArch("map","See observed map"):action("reload","Check again"));
    const edges=intent?m.design.edges:m.proofs;
    const {nodes,separate,links,width,height,pos,scale,small}=mapLayout(all,edges);
    const counts=new Map();
    for(const x of all)counts.set(partLabel(x.name),(counts.get(partLabel(x.name))||0)+1);
    const label=x=>intent?x.name:counts.get(partLabel(x.name))>1?partLabel(x.name)+" · "+x.name.split("/")[0]:partLabel(x.name);
    const info=x=>owners?agent(x.owner||m.components.find(c=>c.name===x.component)?.owner):x.purpose||x.count+(x.count===1?" file":" files");
    const lines=links.map(({a,b,edges:refs},i)=>{
      const from=pos.get(a),to=pos.get(b),both=refs.some(e=>e.source===b);
      const dashed=intent&&refs.some(e=>!e.confirmed);
      const d=wire(from,to,i,scale,small);
      return '<g class="ar-wire" data-a="'+from.index+'" data-b="'+to.index+'"><title>'+esc(a+(both?" ↔ ":" → ")+b)+'</title>'+
        '<path class="ar-under" d="'+d+'"/><path d="'+d+'" marker-end="url(#ar-tip)" '+(both?'marker-start="url(#ar-tip)" ':"")+(dashed?'stroke-dasharray="6 5"':"")+'/></g>';
    }).join("");
    const cards=nodes.map((x,i)=>{
      const {x:cx,y:cy}=pos.get(x.name);
      return '<foreignObject x="'+(cx-99)+'" y="'+(cy-30*scale)+'" width="198" height="'+60*scale+'"><button xmlns="http://www.w3.org/1999/xhtml" type="button" class="ar-node" data-node="'+i+'" aria-pressed="false" title="'+esc(x.name)+'"><b>'+esc(label(x))+'</b><small>'+esc(info(x))+'</small></button></foreignObject>';
    }).join("");
    const help='<small>Choose a component to trace its connections. Arrows point to dependencies.'+(intent?' Dashed lines are unconfirmed.':'')+'</small>';
    const traces=nodes.map((x,i)=>{
      const related=out=>edges.filter(e=>(out?e.source:e.target)===x.name).map(e=>{
        const other=pos.get(out?e.target:e.source);
        return other?'<button type="button" data-trace="'+other.index+'">'+esc(label(nodes[other.index]))+'</button>':"";
      }).join("");
      return '<div data-trace-row="'+i+'" hidden><b>'+esc(label(x))+'</b>'+navArch("components","Component details",x.component||x.name)+
        '<button type="button" data-trace="">Clear</button><div><span>'+(intent?"Outgoing":"Depends on")+'</span>'+(related(true)||"None shown")+'</div><div><span>'+(intent?"Incoming":"Used by")+'</span>'+(related(false)||"None shown")+'</div></div>';
    }).join("");
    const zoomButton=(op,text,title)=>'<button type="button" data-exp="'+op+'" title="'+title+'" aria-label="'+title+'">'+text+'</button>';
    const controls='<div class="ar-map-tools"><b>'+all.length+' components · '+edges.length+' connections</b>'+action("owners",owners?"Show details":"Show owners")+
      (nodes.length?zoomButton("zoom-out","−","Zoom out")+zoomButton("fit","Fit","Fit map to width")+zoomButton("zoom-in","+","Zoom in"):"")+'</div>';
    const canvas=nodes.length?'<div class="ar-canvas" data-scale="'+Math.round(zoom*10)+'" tabindex="0" aria-label="Dependency map">'+
      '<svg viewBox="0 0 '+width+' '+height+'" width="'+width+'" height="'+height+'" role="group" aria-label="Connected components">'+
      '<defs><marker id="ar-tip" orient="auto-start-reverse" markerUnits="userSpaceOnUse" markerWidth="'+10*scale+'" markerHeight="'+10*scale+'" viewBox="0 0 10 10" refX="9" refY="5"><path d="M0 0L10 5L0 10Z"/></marker></defs>'+
      lines+cards+'</svg></div><div class="ar-traces" aria-live="polite">'+help+traces+'</div>':"";
    const other=separate.length?'<h3>'+(intent?"No proposed connections":"No detected connections")+' · '+separate.length+'</h3><div class="ar-separate">'+separate.map(x=>
      '<a href="#'+project.id+'/architecture/components/'+encodeURIComponent(x.component||x.name)+'" title="'+esc(x.name)+'"><b>'+esc(label(x))+'</b><small>'+esc(info(x))+'</small></a>').join("")+'</div>':"";
    return controls+canvas+other+
      fold("Connections · "+edges.length,edges.map(e=>'<div class="ar-proof">'+esc(e.source+" → "+e.target)+'<small>'+esc((e.label||e.kind)+" · "+(intent&&!e.confirmed?"Not yet confirmed":"Confirmed by scan"))+'</small>'+(e.path?fileLink(m,e.path):"")+edgeAsk(e)+'</div>').join(""));
  }
  function traceMap(canvas,id,lock=false){
    if(lock)canvas.dataset.lock=id;
    const related=new Set([id]);
    canvas.querySelectorAll(".ar-wire").forEach(w=>{
      const hit=id!==""&&(id===w.dataset.a||id===w.dataset.b);
      if(hit){related.add(w.dataset.a);related.add(w.dataset.b);}
      w.classList.toggle("ar-active",hit);
      w.classList.toggle("ar-muted",id!==""&&!hit);
    });
    canvas.querySelectorAll(".ar-node").forEach(el=>{
      el.setAttribute("aria-pressed",String(el.dataset.node===canvas.dataset.lock));
      el.classList.toggle("ar-muted",id!==""&&!related.has(el.dataset.node));
      el.classList.toggle("ar-active",el.dataset.node===id);
    });
    if(lock){
      const panel=canvas.nextElementSibling;
      panel.firstElementChild.hidden=id!=="";
      panel.querySelectorAll("[data-trace-row]").forEach(el=>el.hidden=el.dataset.traceRow!==id);
    }
  }
  for(const type of ["pointerover","pointerout","focusin","focusout"])document.addEventListener(type,e=>{
    const node=e.target.closest(".ar-node");
    if(!node||node.contains(e.relatedTarget))return;
    const canvas=node.closest(".ar-canvas");
    if(!canvas.dataset.lock)traceMap(canvas,type.endsWith("out")?"":node.dataset.node);
  });
  document.addEventListener("click",e=>{
    const node=e.target.closest(".ar-node,[data-trace]");
    if(!node)return;
    const canvas=node.closest(".ar-page").querySelector(".ar-canvas");
    const id=node.dataset.node??node.dataset.trace;
    traceMap(canvas,canvas.dataset.lock===id?"":id,true);
    if(node.hasAttribute('data-trace'))canvas.querySelector('[data-node="'+id+'"]')?.focus();
  });
  function architecture(m){
    const mobile=matchMedia("(max-width:800px)").matches;
    const [,,view=mobile?"components":"map",id=""]=location.hash.split("/");
    let selected="";try{selected=decodeURIComponent(id);}catch{}
    const choices=[["map","Map"],["components",mobile?"Parts":"Components"]];
    choices.push(["decisions","Decisions"],["changes","Changes"]);
    filter=selected;
    const active=view==="intended"||view==="scan"?"map":view;
    const top='<header class="ar-head"><div><h2>Architecture</h2><small>How '+esc(project.name)+' fits together</small></div>'+panelChoice("view",choices,active)+'</header>';
    const sources=[...(m.release?[{id:"release",name:"Release · "+m.release}]:[]),...(m.tracked?[{id:"github",name:"Committed · "+m.tracked}]:[]),...m.sources.map(k=>({id:k,name:agent(k)+" · working copy"}))];
    const pick='<div class="ar-tools">'+(active==="map"?panelChoice("view",[["intended","Intended"],["map","Observed"]],view==="intended"?"intended":"map"):"")+
      (sources.length?select("origin","Source",sources,m.origin):"")+askButton("","map")+'</div>';
    if(active==="decisions")return '<section class="ar-page">'+top+choiceRows(m,selected)+'</section>';
    if(active==="changes")return '<section class="ar-page">'+top+pick+ranges(m,selected)+coverage(m)+'</section>';
    const inner=active==="components"?parts(m,selected):graph(m,view==="intended");
    return '<section class="ar-page">'+top+(!project.repo?workspaceUX.emptyCard("No repository linked yet","Link this project’s repository to start its first scan.",btn("edit","Link repository","pencil","primary",project.id)):
      pick+(!m.at?workspaceUX.emptyCard(m.scan.state==="Failed"?"Scan unavailable":"Waiting for first scan","The map will appear here when the source is available.",action("reload","Check again")):inner)+coverage(m))+'</section>';
  }
  document.addEventListener("click",e=>{
    const control=e.target.closest("[data-arch-period],[data-arch-status]");
    if(control){
      if(control.dataset.archStatus)decisionState=control.dataset.archStatus;
      if(control.dataset.archPeriod){period=control.dataset.archPeriod;compare=[];}
      load();return;
    }
    const target=e.target.closest("[data-arch-view]");
    if(target)goArch(target.dataset.archView);
  });
  document.addEventListener("input",e=>{
    if(e.target.id!=="part-search")return;
    filterPart=e.target.value;
    document.querySelectorAll(".ar-part").forEach(a=>a.hidden=!a.dataset.name.toLowerCase().includes(filterPart.toLowerCase()));
  });

  function history(data){
    const feedback=data.evidence.map((x,i)=>fold(x.skill+" · "+x.outcome,body([x.component,x.complexity,x.evidence,x.contribution].filter(Boolean).join("\n"))+action("edit","Edit",i)+action("withdraw","Remove",i))).join("");
    const checks=data.checks.map((x,i)=>fold(x.status+" · "+fmt(x.at),body(x.model+" · "+(x.source||"Supplied evidence"))+body(x.answer||"")+(x.status==="Ready"?action("lesson","Draft project lesson",i):""))).join("");
    return link("library/experience/"+job.agent,"‹ "+agent(job.agent)+" · Experience")+title("Review & feedback",project.name+" · Attempt "+job.attempt)+
      panel("Assignment",body(job.task)+fold("Reported result",body(job.result)))+
      panel("Code &amp; Fidelity Reviewer",checks||body("Compare implementation evidence with the assignment and agreed design."),data.local?action("check","Review"):"Local review unavailable")+
      (data.suggestion?fold("Agent suggestion",body(data.suggestion)+action("lesson","Draft personal lesson","personal")):"")+
      panel("Skill evidence",feedback||body("Record an observed outcome when useful. No automatic promotion."),action("edit","Add"));
  }
  async function load(){
    const n=++ticket,key=routeKey;
    const [head,sub,id]=key.slice(1).split("/");
    try{
      let data,html;
      if(sub==="architecture"){
        if(project!==P[head]&&project?.id!==head){origin="";filterPart="";zoom=1;owners=false;period="latest";compare=[];decisionState="All";}
        project=P[head];data=await api("map",{project:head,origin,history:id==="changes",compare});
        if(n!==ticket)return;
        html=architecture(data);
        clearTimeout(timer);
        if(project.repo&&project.status==="active"&&(!data.scan.state||["Scanning","Queued"].includes(data.scan.state)))timer=setTimeout(()=>{if(key===location.hash)load()},4500);
        if(id==="scan")setTimeout(()=>{const el=document.querySelector(".ux-scan");if(el){el.open=true;el.scrollIntoView();}},60);
      }else if(sub==="experience"){
        who=A[id]?.id||state.leadership.primary||vals(A)[0]?.id;
        data=await api("profiles");if(n!==ticket)return;
        html=who?profile(data):empty("Add an agent first.");
      }else{
        job=state.jobs[id];project=P[job.project];
        const [work,profiles,map]=await Promise.all([api("work",{job:id,attempt:job.attempt}),api("profiles"),api("map",{project:project.id,origin:job.agent})]);
        if(n!==ticket)return;
        data={...work,map,evidence:profiles.evidence.filter(x=>x.job===id&&x.attempt===job.attempt)};
        html=history(data);
      }
      current=data;cache=html;
    }catch(e){if(n!==ticket)return;cache=body(e.message)+action("reload","Retry");}
    const target=document.querySelector("#exp-view");
    if(target&&location.hash===key)window.livePatch(target,cache);
  }
  function screen(){
    if(routeKey!==location.hash){routeKey=location.hash;current=null;cache=window.githubDesk.loading();load();}
    return '<div id="exp-view">'+cache+'</div>';
  }
  window.addEventListener("hashchange",()=>{if(routeKey!==location.hash){routeKey="";ticket++;}});
  document.addEventListener("change",e=>{
    if(e.target.matches('#exp-view [name="part-filter"]'))return goArch(location.hash.split("/")[2],e.target.value==="*"?"":e.target.value);
    if(e.target.id==="exp-agent")location.hash="library/experience/"+e.target.value;
    if(e.target.matches("#exp-view [name=origin]")){
      origin=e.target.value;compare=[];
      period=["github","release"].includes(origin)?"latest":"working";
      load();
    }
  });
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-exp]");if(!b)return;
    const op=b.dataset.exp,k=b.dataset.key,projectId=project?.id,ref=job&&{job:job.id,attempt:job.attempt};
    const save=async(op,d)=>{await api(op,d);modal.close();load();};
    if(op==="ask")return question(k);
    if(op==="record")return recordDecision(k);
    if(op==="compare"){
      compare=["before","after"].map(name=>document.querySelector('#exp-view [name="'+name+'"]').value);
      if(compare[0]===compare[1])return toast("Choose two different revisions.");
      return load();
    }
    if(op==="reload")return load();
    if(["zoom-in","zoom-out","fit","owners"].includes(op)){
      if(op==="owners")owners=!owners;
      else zoom=op==="fit"?1:Math.max(.8,Math.min(2,zoom+(op==="zoom-in"?.2:-.2)));
      redrawMap();
      if(op==="fit")document.querySelector(".ar-canvas")?.scrollTo(0,0);
      return;
    }
    if(op==="refresh-map"){await api("baseline",{project:projectId,branch:current.scan.branch||current.tracked});load();return;}
    if(op==="baseline")return show("GitHub baseline",field("branch","Tracked branch · blank for repository default",current.tracked,false,true)+body("Read committed paths and file identities from the linked repository."),"Scan",d=>save("baseline",{project:projectId,...d}));
    if(op==="notes"){
      const c=current.components.find(x=>x.name===k);
      return show("Component knowledge",body(k)+field("notes","Purpose, interfaces and decisions",c.notes,true,true)+
        select("secondary","Secondary owner",[{id:"-",name:"Unassigned"},...project.team.filter(id=>id!==c.owner).map(id=>A[id])],c.secondary||"-")+
        "<small>Published project references</small>"+(current.library.map(x=>check("links",x.name,x.id,c.collection.some(r=>r.id===x.id))).join("")||body("Publish a project document in Library to link it here.")),
        "Save",(d,form)=>save("annotate",{project:projectId,origin:current.origin,component:k,notes:d.notes,secondary:d.secondary==="-"?"":d.secondary,links:form.getAll("links")}),{project:projectId,agent:c.owner||project.lead});
    }
    if(op==="assign"){
      const c=current.components.find(x=>x.name===k);
      return show("Component owner",body(k)+select("agent","Responsible agent",project.team.map(id=>A[id]).filter(a=>a.enabled),c.owner||project.lead)+field("paths","Source paths · one per line",c.paths??(k==="Root"?"":k),true,true),"Save",d=>save("owner",{project:projectId,component:k,...d}));
    }
    if(op==="check")return show("Code & fidelity review",
      select("item","Project artifact",[{id:"none",name:"Use pasted evidence"},...current.files.map(x=>({id:x.id,name:x.name+" v"+x.version}))],"none")+
      field("source","Relevant code, diff or design criteria","",true,true)+
      body(current.model+" compares assignment and result excerpts with up to 3,600 characters of evidence. Omit secrets. Text only."),"Review",d=>save("checkwork",{...ref,...d,item:d.item==="none"?"":d.item}));
    if(op==="lesson"){
      const personal=k==="personal";
      const r=personal?{id:"suggestion",answer:current.suggestion}:current.checks[Number(k)];
      return show(personal?"Personal lesson":"Project lesson",field("text","Verify and edit before saving",r.answer,true)+body("This creates a pending Library draft."),"Save draft",async d=>{const x=await api("lessonwork",{...ref,...d,id:r.id});modal.close();location.hash="library/"+x.id;},{project:projectId,agent:job.agent});
    }
    const old=k!==""?current.evidence[Number(k)]:null;
    if(op==="withdraw")return show("Remove assessment",body("Remove this outcome from current ratings? The assignment history remains."),"Remove",()=>save("assess",{...ref,skill:old.skill,guide:old.guide||"",remove:true}));
    if(op==="edit"){
      const map=current.map;
      show("Skill evidence",(old?body(old.skill):window.agentSkills.ratingInput(job.agent,projectId))+
        select("component","Component",[{id:"-",name:"Project overall"},...map.components.map(x=>x.name)],old?.component||"-")+
        select("outcome","Observed outcome",["Choose outcome","Independent","Guided","Rework","Regression","Blocked"],old?.outcome||"Choose outcome")+
        select("complexity","Complexity",["Unknown","Routine","Complex"],old?.complexity||"Unknown")+
        field("evidence","What happened and how do you know?",old?.evidence,true)+
        field("contribution","Reusable contribution, if demonstrated",old?.contribution,false,true)+
        (map.revision&&!map.partial?check("verified","Confirmed on this component revision · "+map.revision.slice(0,9),"yes",false):""),
        "Save",d=>save("assess",{...ref,...d,component:d.component==="-"?"":d.component,skill:old?.skill||d.skill,guide:old?.guide||d.guide||"",verified:d.verified==="yes",revision:map.revision}));
    }
  });
  setInterval(()=>{if(!document.hidden&&!modal.open&&routeKey===location.hash&&current?.checks?.some(x=>["Running","Queued"].includes(x.status)))load();},4000);
  const overviewCache=new Map();
  function compact(p){
    const prior=overviewCache.get(p.id);
    if(!prior||Date.now()-prior.at>60000){
      overviewCache.set(p.id,{at:Date.now(),html:prior?.html});
      api("map",{project:p.id}).then(m=>{
        const html=m.at?'<b>'+m.components.filter(c=>c.count).length+' parts</b><br>'+ (m.scan.state==="Failed"?workspaceUX.warning("Last update failed"):m.partial?workspaceUX.warning("Partial scan"):esc(m.branch))+" · "+workspaceUX.when(m.at):"First scan pending";
        overviewCache.set(p.id,{at:Date.now(),html});
        const target=document.querySelector("#ux-architecture .pad");
        if(target&&location.hash==="#"+p.id+"/overview")target.innerHTML=html;
      }).catch(()=>overviewCache.delete(p.id));
    }
    return prior?.html||"Checking scan coverage…";
  }
  return {screen,jobLink,link,compact,reload:load};
})();

// Releases and project pins are separate. Neither action edits the project checkout.
window.mcl=(()=>{
  const path="#library/components", api=(op,d={})=>window.maestroNetwork.request("POST","library/"+op,d);
  let snapshot,cache="",query="",seq=0,busy=false;
  const act=(op,label,i="")=>'<button class="link" type="button" data-mcl="'+op+'" data-row="'+i+'">'+esc(label)+'</button>';
  const external=(suffix,label)=>'<a class="link" target="_blank" rel="noopener noreferrer" href="https://github.com/'+esc(snapshot.repo+suffix)+'">'+esc(label)+'</a>';
  const line=(heading,desc)=>'<div class="line"><div class="grow"><b>'+esc(heading)+'</b><small>'+esc(desc)+'</small></div></div>';
  const fold=(heading,html)=>'<details class="exp-fold"><summary>'+esc(heading)+'</summary>'+html+'</details>';
  const when=t=>new Date(t*1000).toLocaleString();
  const uses=x=>snapshot.pins.filter(y=>y.package===x.package);
  const release=x=>external("/releases/tag/"+x.tag,"Package "+x.version);
  function card(x,i){
    const versions=snapshot.items.filter(y=>y.package===x.package&&y.name===x.name);
    const pins=uses(x);
    const type=x.namespace+"."+x.name;
    const source="/tree/"+x.commit+"/"+x.source;
    const owner=A[snapshot.owners[type]]?.name||"Unassigned";
    const usage=pins.map(y=>line(P[y.project]?.name||"Former project",y.version+(x.version!==y.version?" · Check available versions":""))).join("");
    return '<section class="panel" data-match="'+esc([type,x.package,x.framework,x.summary,x.name,owner].join(" ").toLowerCase())+'">'+
      '<div class="section"><h2>'+esc(x.name)+'</h2>'+pill(x.status+" · "+x.version)+'</div>'+
      '<p class="text">'+esc(x.summary)+'</p>'+line(x.framework+" · "+owner,type)+
      '<div class="actions">'+release(x)+external(source,"Source")+external("/blob/"+x.commit+"/README.md","Usage")+'</div>'+
      fold("Projects · "+pins.length,(usage||empty("No recorded consumers."))+act("pin","Manage versions",i))+
      fold("Details and releases",line("Dependencies",x.dependencies.join(", ")||"Framework only")+line("Limits",x.limitations)+
        versions.map(y=>'<div class="pad">'+release(y)+line(y.status+" · "+y.changes,"SHA-256 · "+y.sha256)+'</div>').join(""))+
      '</section>';
  }
  function render(){
    const d=snapshot;
    const cards=d.items.map((x,i)=>d.items.findIndex(y=>y.name===x.name&&y.package===x.package)===i?card(x,i):"").join("");
    const opp=d.opportunities.map(x=>line(x.reason,Object.entries(x.locations).map(([pid,p])=>P[pid]?.name+" / "+p).join(" · "))).join("");
    const reviews=d.reviews.map(x=>line(x.status+" · "+when(x.at)+" · "+x.model,x.answer)).join("");
    return title("Library","Find reusable controls and packages in Maestro.Components.",act("sync","Sync GitHub"))+window.libraryDesk.navigation("components")+
      '<div class="lib-find"><input type="search" id="mcl-query" aria-label="Find components" placeholder="Search controls, packages or platforms" value="'+esc(query)+'"></div>'+
      (cards||empty("Sync the GitHub catalog to load components."))+'<p id="mcl-empty" hidden>No matches</p>'+
      fold("Reuse opportunities · "+d.opportunities.length,(opp||empty("No matching names or identical files in current project maps."))+
        (opp&&d.local?act("review","Ask Director"):"")+reviews)+
      fold("Version history",d.history.map(x=>line(P[x.project]?.name+" · "+when(x.at),x.package+" · "+(x.version||"Removed"))).join("")||empty("No version changes."))+
      '<div class="actions">'+external("","Repository")+(d.project?window.experience.link(d.project+"/architecture","Ownership & architecture"):"")+'</div>'+
      (d.head?'<small>Catalog checked '+esc(when(d.head.checked))+" · "+esc(d.head.sha.slice(0,9))+'</small>':"");
  }
  function filter(){
    const cards=[...document.querySelectorAll("#mcl-page [data-match]")];
    for(const el of cards)el.hidden=!el.dataset.match.includes(query.trim().toLowerCase());
    const msg=document.querySelector("#mcl-empty");
    if(msg)msg.hidden=!cards.length||cards.some(c=>!c.hidden);
  }
  async function refreshCatalog(){
    const n=++seq;
    try{
      const d=await api("mcl");
      if(n!==seq)return;
      snapshot=d;cache=render();
    }catch(e){if(n!==seq)return;cache=empty(esc(e.message))+act("reload","Retry");}
    const root=document.querySelector("#mcl-page");
    if(root&&location.hash===path){window.livePatch(root,cache);filter();}
  }
  function screen(){
    if(!cache){cache=window.githubDesk.loading();refreshCatalog();}
    queueMicrotask(filter);
    return '<div id="exp-view"><div id="mcl-page">'+cache+'</div></div>';
  }
  function pin(x){
    const projects=vals(P).filter(p=>p.status==="active"&&p.id!==snapshot.project);
    if(!projects.length)return toast("No active consuming project.");
    const versions=[...new Set(snapshot.items.filter(y=>y.package===x.package&&y.status==="Active").map(y=>y.version))];
    const prior=pid=>uses(x).find(y=>y.project===pid)?.version||"";
    function options(pid){
      const v=prior(pid);
      return '<small>'+esc(v?"Recorded version "+v:"No version recorded")+'</small>'+select("version","Package version",["Choose version",...versions,...(v?["Remove record"]:[])],"Choose version");
    }
    show("Record package version",'<p>'+esc(x.package)+'</p>'+select("project","Project",projects,projects[0].id)+'<div id="mcl-pin">'+options(projects[0].id)+'</div><small>Records usage only. Install or upgrade separately in the project.</small>',"Save",async d=>{
      if(d.version==="Choose version")throw Error("Choose the installed version.");
      await api("mclPin",{project:d.project,package:x.package,version:d.version==="Remove record"?"":d.version,previous:prior(d.project)});
      modal.close();await refreshCatalog();
    });
    modal.querySelector("[name=project]").onchange=e=>document.querySelector("#mcl-pin").innerHTML=options(e.target.value);
  }
  document.addEventListener("input",e=>{if(e.target.id==="mcl-query"){query=e.target.value;filter();}});
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-mcl]");if(!b||busy)return;
    busy=true;b.disabled=true;
    try{
      if(b.dataset.mcl==="pin")return pin(snapshot.items[Number(b.dataset.row)]);
      if(b.dataset.mcl==="sync")await api("mclSync");
      if(b.dataset.mcl==="review")await api("mclDirector");
      await refreshCatalog();
    }catch(err){toast(err.message);}finally{busy=false;b.disabled=false;}
  });
  addEventListener("hashchange",()=>{if(location.hash!==path){cache="";seq++;}});
  setInterval(()=>{if(location.hash===path&&!busy&&!modal.open&&!document.hidden&&snapshot?.reviews.some(x=>["Running","Queued"].includes(x.status)))refreshCatalog();},5000);
  return {screen};
})();

// Captain-only management of Library guide assignments.
window.agentSkills=(()=>{
  const roster=()=>({...A,...Object.fromEntries((state.specialists||[]).map(x=>[x.id,x]))});
  const book=()=>state.skillBook||{guides:{},assigned:{}};
  const guide=id=>book().guides[id];
  const assigned=aid=>book().assigned[aid]||[];
  const eligible=aid=>Object.values(book().guides).filter(g=>g.eligible.includes(aid));
  const same=(a,b)=>a.scope===b.scope&&a.name===b.name;
  const previous=(aid,g)=>assigned(aid).find(r=>same(guide(r.id),g))?.id||"";
  const audience=g=>g.scope==="workspace"?"Workspace":g.scope.startsWith("personal/")?"Personal":P[g.scope.slice(8)]?.name||"Former project";
  const button=(action,text,aid="",id="")=>'<button type="button" class="link" data-skill="'+action+'" data-agent="'+esc(aid)+'" data-guide="'+esc(id)+'">'+esc(text)+'</button>';
  const name=g=>esc(g.title)+' · v'+g.version;
  function profile(a){
    const rows=assigned(a.id);
    const cards=rows.map(r=>{
      const g=guide(r.id);
      const upgrade=eligible(a.id).find(x=>same(g,x)&&x.id!==g.id);
      const status=r.active?"":g.status!=="Published"?"Archived · ":"Inactive · ";
      return '<details id="sk-'+g.id+'" class="sk-card"><summary><span>'+name(g)+'</span><small>'+
        esc(status+r.level+" · "+(r.count?"Confidence · "+r.confidence:"Confidence · No evidence yet"))+'</small></summary>'+
        '<div class="sk-more"><small>'+esc(audience(g)+" · Assigned "+new Date(r.at*1000).toLocaleDateString())+'</small>'+
        '<p>'+esc(g.source||"Library")+'</p><small>'+esc("Assessed assignments · "+r.count)+'</small>'+
        '<div class="actions"><a class="link" href="#library/'+g.id+'">View source</a>'+
        (upgrade?button("add","Update to v"+upgrade.version,a.id,upgrade.id):"")+
        button("remove","Remove",a.id,g.id)+'</div></div></details>';
    }).join("");
    const info=a.runtime==="Host inventory"?'<small class="sk-hint">Inventory only. Guides do not enable chat or command execution.</small>':"";
    return panel("Skills",'<div class="sk-list">'+info+(cards||empty("No Library skills assigned yet."))+'</div>',a.enabled?button("add","Add skill",a.id):"");
  }
  function detail(x){
    if(x.kind!=="Skill"||x.status!=="Published")return "";
    const linked=vals(roster()).filter(a=>assigned(a.id).some(r=>r.id===x.id));
    return window.experience.link("library/skills","Browse skills")+panel("Assigned agents",linked.map(a=>'<a class="line" href="#'+esc("team/"+a.id+"/skills")+'"><b>'+esc(a.name)+'</b></a>').join("")||empty("No assignments yet."),button("add","Assign to agent","",x.id));
  }
  const option=(value,label)=>'<option value="'+esc(value)+'">'+esc(label)+'</option>';
  function add(aid,id){
    const targets=id&&!aid?guide(id)?.eligible.filter(k=>previous(k,guide(id))!==id)||[]:[];
    const choices=aid&&!id?eligible(aid).filter(g=>previous(aid,g)!==g.id):[];
    if(!aid&&!targets.length)return toast("No additional eligible agents.");
    if(!id&&!choices.length)return toast("No additional published skills available.");
    const options=aid?choices.map(g=>option(g.id,g.title+" · v"+g.version+" · "+audience(g))):targets.map(k=>option(k,roster()[k].name));
    const picker=options.length?'<label>'+(aid?"Published skill":"Agent")+'<select required id="sk-picker"><option value="">Choose…</option>'+options.join("")+'</select></label>':"";
    let selection;
    show(aid&&id?"Update skill":aid?"Add skill to "+esc(roster()[aid].name):"Assign to agent",
      picker+'<div id="sk-preview"></div><small>Guides support relevant work. Permissions and proficiency remain separate.</small>',aid&&id?"Update":"Assign",async()=>{
        if(!selection)throw Error("Choose a skill and agent.");
        await change(selection);
      });
    const selectEl=modal.querySelector("#sk-picker");
    function preview(){
      const a=aid||selectEl.value,g=guide(id||selectEl.value);
      selection=null;
      const el=modal.querySelector("#sk-preview");
      if(!a||!g){el.textContent="";return;}
      const old=previous(a,g);
      selection={agent:a,id:g.id,previous:old};
      el.innerHTML='<b>'+name(g)+'</b><p>'+esc(audience(g)+" · "+(g.source||"Library"))+'</p>'+
        (old?'<p>Replaces v'+guide(old).version+' for '+esc(roster()[a].name)+'. Earlier evidence stays in Experience.</p>':"")+
        (roster()[a].runtime==="Host inventory"?"<p>This agent remains inventory only.</p>":"");
    }
    if(selectEl)selectEl.onchange=preview;
    preview();
  }
  async function change(data){
    await window.maestroNetwork.request("POST","library/assignSkill",data);
    modal.close();
    await refresh(true);
    if(location.hash.startsWith("#library/experience/"))await window.experience.reload();
    else if(location.hash==="#library/"+data.id)await window.libraryDesk.reload();
    toast(data.remove?"Skill removed.":"Skill assigned.");
  }
  function ratingInput(aid,pid){
    const picks=assigned(aid).filter(x=>x.active).map(x=>guide(x.id))
      .filter(g=>g.scope==="workspace"||g.scope==="project/"+pid);
    const custom=field("skill","Skill");
    if(!picks.length)return custom;
    return '<label>Skill<select name="guide" id="sk-rating"><option value="">Enter another skill</option>'+
      picks.map(g=>option(g.id,g.title+" · v"+g.version+" · "+audience(g))).join("")+
      '</select></label><div id="sk-custom">'+custom+'</div>';
  }
  document.addEventListener("change",e=>{
    if(e.target.id!=="sk-rating")return;
    const custom=modal.querySelector("#sk-custom");
    custom.hidden=!!e.target.value;
    custom.querySelector("input").disabled=!!e.target.value;
  });
  document.addEventListener("click",e=>{
    const el=e.target.closest("[data-skill]");
    if(!el)return;
    const {agent,guide:id,skill}=el.dataset;
    if(skill==="add")return add(agent,id);
    show("Remove skill","<p>Remove "+name(guide(id))+" from "+esc(roster()[agent].name)+"?</p><small>The Library source and past evidence remain available.</small>","Remove",()=>change({agent,id,previous:id,remove:true}));
  });
  return {profile,detail,ratingInput};
})();
