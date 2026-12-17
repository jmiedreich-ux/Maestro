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
  function list(data){
    const items=data.items.filter(x=>!scope||scope===x.scope);
    const rows=items.map(x=>'<a class="line" href="#library/'+esc(x.id)+'" data-search="'+esc([x.name,x.kind,x.status,audience(x.scope)].join(" ").toLowerCase())+'"><div class="grow"><b>'+esc(x.name)+'</b><small>'+summary(x)+'</small></div>'+pill(x.status,x.status==="Published"?"good":"")+ico("chevron-right")+'</a>').join("");
    const teams=data.ownership.map((o,i)=>'<div class="line"><div class="grow"><b>'+esc(o.component)+'</b><small>'+esc(P[o.project]?.name)+" · "+esc(P[o.project]?.team.includes(o.agent)?A[o.agent]?.name:"Needs an owner")+'</small><small>'+esc(o.paths)+'</small></div>'+button("owner","Edit",i)+'</div>').join("");
    return title("Library","",button("upload","Add file","","primary"))+
      '<div class="lib-find"><input aria-label="Search library" id="lib-query" type="search" placeholder="Search name, status or collection" value="'+esc(query)+'"><select id="lib-scope" aria-label="Filter by audience"><option value="">All collections</option>'+scopes().map(x=>'<option value="'+esc(x.id)+'" '+(scope===x.id?"selected":"")+'>'+esc(x.name)+'</option>').join("")+'</select></div>'+
      panel("Files",rows+'<div class="empty" id="lib-empty">No matching files</div>',button("refresh","Refresh"))+
      panel("Component ownership",teams||empty("Assign responsibility within a project."),button("owner","Assign"))+
      '<p class="lib-foot">'+esc(data.local?"Local reviews · "+data.model:"Local reviews unavailable")+'</p>';
  }
  function detail(x){
    const role=(r)=>'<section class="lib-note"><b>'+esc(r.role)+'</b><small>'+esc(r.status+" · "+when(r.at))+'</small><p>'+esc(r.answer|| (r.status==="Failed"?"Local review failed. Retry when the model is available.":""))+'</p>'+(r.status==='Ready'&&valid?button('lesson','Draft lesson',r.id):'')+'</section>';
    const valid=x.status==="Published"||x.status==="Pending";
    const controls=x.status==="Uploading"?button("upload","Resume",x.id)+button("cancel","Cancel upload",x.id):
      button("download","Download",x.id)+(x.status==="Pending"?(x.basis===x.latest?button("publish","Publish",x.id,"primary"):button("rebase","Review changed version",x.id)):"")+(valid?button("archive","Archive",x.id):"");
    return '<a class="link" href="#library">‹ Library</a>'+title(x.name,summary(x))+
      '<section class="panel pad"><b>'+esc(x.status+" · "+bytes(x.bytes))+'</b><p>'+esc(x.source||"No source note")+'</p><small>Submitted by '+esc(x.creator?A[x.creator]?.name:"Captain")+'</small><div class="actions">'+controls+'</div></section>'+
      (x.extract?panel("Local reviews",x.reviews.map(role).join("")+
      (valid?'<div class="lib-note"><small>Only the first 6,500 characters go to the local model. Check suggestions against the source.</small><div class="actions">'+button("curate","Ask Librarian",x.id)+button("evaluate","Ask Director",x.id)+'</div></div>':""),button("refresh","Refresh")):"")+
      (x.extract?'<details class="panel pad"><summary>Source preview</summary><pre class="gh-patch">'+esc(x.extract)+'</pre></details>':"")+
      '<details class="panel pad"><summary>Version and activity</summary><p>SHA-256 · '+esc(x.sha)+'</p>'+x.events.map(e=>'<small>'+esc(when(e.at)+" · "+e.action+" · "+(e.actor?A[e.actor]?.name:"Captain"))+'</small>').join("")+'</details>';
  }
  let current;
  function filterRows(){
    document.querySelectorAll("#lib-page [data-search]").forEach(el=>el.hidden=!el.dataset.search.includes(query.toLowerCase()));
  }
  async function load(){
    const key=routeKey,turn=++generation;
    const id=key.split("/")[1];
    try{
      const data=await call(id?"detail":"catalog",id?{id}:{});
      if(turn!==generation)return;
      current=data;
      cache=id?detail(data):list(data);
    }catch(e){if(turn!==generation)return;cache=empty(esc(e.message))+button("refresh","Retry");}
    const page=document.querySelector("#lib-page");
    if(page&&location.hash===key){page.innerHTML=cache;filterRows();}
  }
  function screen(){
    if(routeKey!==location.hash){routeKey=location.hash;cache=empty("Opening Library…");load();}
    queueMicrotask(filterRows);
    return '<div id="lib-page">'+cache+'</div>';
  }
  addEventListener("hashchange",()=>{if(!location.hash.startsWith("#library")){routeKey="";generation++;}});
  document.addEventListener("input",e=>{if(e.target.id==="lib-query"){query=e.target.value;filterRows();}});
  document.addEventListener("change",e=>{if(e.target.id==="lib-scope"){scope=e.target.value;load();}});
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
      if(op==="refresh")return await load();
      if(op==="upload")return await upload(id?current:null);
      if(op==="lesson"){
        const x=current,r=x.reviews.find(y=>y.id===id);
        show("Draft lesson",field("name","Name",x.name.replace(/\.[^.]+$/,"")+"-lesson.md")+field("text","Edit and verify this suggestion",r.answer,true)+
        "<small>"+esc(audience(x.scope))+" · Saves a pending draft. Publishing is separate.</small>","Save draft",async d=>{
          const result=await call("lesson",{id:x.id,review:r.id,...d});modal.close();location.hash="library/"+result.id;
        });return;
      }
      if(op==="rebase"){
        show("Changed version","<p>Review the latest source before making this draft a new revision.</p>"+(current.latest?'<a href="#library/'+esc(current.latest)+'" target="_blank">Open current version</a>':"The previous version was archived."),"Keep as new draft",async()=>{await call(op,{id});modal.close();load();});return;
      }
      if(op==="download")return await download(id);
      if(op==="owner")return owner(id?current.ownership[Number(id)]:null);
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
  return {screen};
})();
