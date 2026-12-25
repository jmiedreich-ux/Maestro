/* Data is fetched from GitHub on navigation. No second issue database. */
window.githubDesk=(()=>{
  let key="",content="",generation=0,issue=null,repo=null;
  const filters=new Map(),fromList=new Map(),receipts=new Map();
  let listing=null, selecting=false, busy=false, picker=null, progress="";
  const picked=new Set();
  const shortDate=t=>workspaceUX.when(t);
  const destination=x=>["Backlog","Next sprint"].includes(x?.state);
  function linked(p,x){
    const a=window.workDesk.linkedIssue(p,x.number);
    return x.state==="open"&&a?.state==="Completed"&&!(a.issue_sync?.pending&&a.issue_sync.outcome==="verified")?null:a;
  }
  const available=(p,x,a)=>repo?.issues&&!repo.archived&&p.status==="active"&&x.state==="open"&&(!a||destination(a));
  const current=p=>state.operations.sprints[p.id];
  const version=p=>state.operations.plan_versions[p.id];
  const matches=(x,q)=>!q||[x.title,"#"+x.number,...x.labels].join(" ").toLowerCase().includes(q.toLowerCase().trim());
  const visible=p=>(listing?.items||[]).filter(x=>matches(x,filters.get(hash()))&&available(p,x,linked(p,x)));
  function controls(p,x){
    const a=linked(p,x);
    if(available(p,x,a)){
      const label=a?a.state:"Schedule";
      return '<button type="button" class="gh-plan" data-scheduled="'+!!a+'" data-place="'+x.number+'" aria-haspopup="dialog" aria-label="'+esc(label+' · issue #'+x.number)+'" '+(busy?'disabled':'')+'>'+label+ico("chevron-right")+'</button>';
    }
    if(!a)return "";
    const label=a.issue_sync?.pending?"Updating GitHub":a.state==="Completed"?"Completed in Work":
      a.sprint&&a.sprint===current(p)?.current?"Current sprint":workspaceUX.stage(a);
    return '<a class="wk-issue-link" href="'+window.workDesk.url(a)+'">'+esc(label)+' '+ico("chevron-right")+'</a>';
  }
  function filter(){
    const root=document.getElementById("gh-content"), input=root?.querySelector("[data-work-filter]");
    if(!input||!listing)return;
    const p=P[hash().split("/")[0]];
    if(!p)return;
    const q=input.value;
    let n=0;
    listing.items.forEach(x=>{
      const row=root.querySelector('[data-issue="'+x.number+'"]');
      if(!row)return;
      row.hidden=!matches(x,q);
      if(!row.hidden)n++;
      if(row.hidden||!available(p,x,linked(p,x)))picked.delete(x.number);
      const box=row.querySelector("[data-pick]");
      if(box)box.checked=picked.has(x.number);
      row.classList.toggle("gh-selected",picked.has(x.number));
    });
    root.querySelector(".wk-found").textContent=n+" of "+listing.items.length;
    root.querySelector("[data-no-results]").hidden=!listing.items.length||!!n;
    if(!selecting)return;
    if(!listing.items.some(x=>available(p,x,linked(p,x)))){
      clearSelection();repaint();return;
    }
    const all=root.querySelector('[data-bulk="all"]'), place=root.querySelector('[data-bulk="place"]');
    if(!all||!place)return;
    const count=visible(p).length;
    all.disabled=!count||busy;
    all.textContent=count&&picked.size===count?"Clear all":"Select all";
    place.disabled=!picked.size||busy;
    place.textContent=picked.size?"Schedule ("+picked.size+")":"Schedule";
  }
  document.addEventListener("input",e=>{
    if(e.target.matches("#gh-content [data-work-filter]")){
      filters.set(hash(),e.target.value);
      filter();
    }
    if(e.target.matches("#gh-content [data-pick]")){
      const id=Number(e.target.dataset.pick);
      if(e.target.checked)picked.add(id);else picked.delete(id);
      filter();
    }
  });
  function receipt(p){
    if(busy===p.id)return '<div class="gh-result" role="status"><span>'+esc(progress)+'</span>'+loading()+'</div>';
    const item=receipts.get(p.id);
    if(!item)return "";
    const undo=item.token&&item.version===version(p)&&Date.now()-item.at<600000;
    return '<div class="gh-result" role="status" data-stable="receipt"><span>'+esc(item.label)+'</span>'+
      (item.url?'<a class="wk-link" href="'+esc(item.url)+'">View work</a>':'')+
      (undo?'<button type="button" class="link" data-bulk="undo" '+(busy?'disabled':'')+'>Undo</button>':'')+
      '<button type="button" class="link" data-bulk="dismiss" aria-label="Dismiss">'+ico("x")+'</button></div>';
  }
  const clearSelection=()=>{selecting=false;picked.clear();};
  const closePicker=()=>{if(picker){picker.close();picker.remove();picker=null;}};
  function repaint(){
    if(hash().split("/")[1]==="issues"&&repo&&(issue||listing))draw(render(P[hash().split("/")[0]]));
  }
  function openPicker(anchor,p,items){
    if(!items.length||busy)return;
    closePicker();
    const chooser=picker=document.createElement("dialog");
    chooser.className="gh-picker";
    chooser.setAttribute("aria-labelledby","gh-pick-title");
    const one=items.length===1?items[0]:null,plan=one&&linked(p,one);
    const previous=one&&!plan&&window.workDesk.linkedIssue(p,one.number);
    const ss=current(p),active=ss?.current&&ss.state==="Active"&&!state.operations.paused;
    const leader=A[p.lead]?.name||"the Leader";
    const base=version(p);
    const request={project:p.id,repository:p.repo,plan_version:base,page:listing?Number(hash().split("/")[3]||1):0,
      issues:items.map(x=>({number:x.number,updated:x.updated,assignment:linked(p,x)?.id||""}))};
    const option=(dest,detail,symbol,blocked=false)=>{
      const same=items.every(x=>linked(p,x)?.state===dest);
      return '<button type="button" data-dest="'+dest+'" '+(blocked||same?'disabled':'')+'>'+ico(symbol)+
        '<span><b>'+dest+'</b><small>'+esc(same?'Already here':detail)+'</small></span></button>';
    };
    chooser.innerHTML='<div class="gh-pick-title"><b id="gh-pick-title">'+(one?'Issue #'+one.number:items.length+' issues selected')+'</b>'+
      '<button type="button" class="link" data-cancel aria-label="Close">'+ico("x")+'</button></div>'+
      option("Backlog","Save for later","layers")+
      option("Next sprint","Wait until the next sprint starts","list-checks")+
      option("Current sprint",active?"Send to "+leader+" now. You can’t undo this.":
        ss?.current?"This sprint can’t take new work.":"No sprint is running","play",!active)+
      (one?'<div class="gh-custom"><button type="button" data-custom>'+ico("pencil")+'Customize assignment</button>'+
        (plan||previous?'<a class="wk-link" href="'+window.workDesk.url(plan||previous)+'">'+(plan?'Open in Work':'View earlier work')+'</a>':'')+'</div>':'')+
      '<div class="gh-picker-note">Issues stay open on GitHub. The team receives the description, comments and link.</div>';
    document.body.append(chooser);
    chooser.addEventListener("close",()=>{if(picker===chooser)picker=null;chooser.remove();});
    chooser.onclick=e=>{
      if(e.target===chooser){
        const r=chooser.getBoundingClientRect();
        if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closePicker();
      }
      const button=e.target.closest("button");
      if(!button)return;
      if(button.hasAttribute("data-cancel"))return closePicker();
      if(base!==version(p)){closePicker();toast("Work changed. Choose the issues again.");return;}
      const when=button.dataset.dest;
      closePicker();
      if(when)submit({...request,when},anchor);
      else if(one)window.workforceOps.planForm(p,null,plan?.state||"Next sprint",one,plan);
    };
    chooser.showModal();
    if(matchMedia("(min-width:801px)").matches){
      const r=anchor.getBoundingClientRect(), w=chooser.offsetWidth,h=chooser.offsetHeight;
      chooser.style.left=Math.max(12,Math.min(innerWidth-w-12,r.left<innerWidth/2?r.left:r.right-w))+"px";
      chooser.style.top=Math.max(12,Math.min(innerHeight-h-12,r.bottom+6+h<=innerHeight?r.bottom+6:r.top-h-6))+"px";
    }
    chooser.querySelector("[data-dest]:enabled")?.focus({preventScroll:true});
  }
  async function submit(data,anchor,custom=false){
    if(busy)throw Error("Wait for the previous move to finish.");
    const {project:pid,when}=data,undo=!!data.token;
    const start=when==="Current sprint"||when==="Start now";
    const origin=hash(), form=custom&&modal.querySelector("form");
    busy=pid;
    progress=undo?"Undoing move…":"Scheduling "+(data.issues.length===1?"issue #"+data.issues[0].number:data.issues.length+" issues")+"…";
    if(!custom)repaint();
    if(anchor)anchor.setAttribute("aria-busy","true");
    try{
      const result=await window.maestroNetwork.request("POST","operations/issues"+(undo?"/undo":""),data);
      clearSelection();
      if(form?.isConnected&&modal.open)modal.close();
      const n=result.ids?.length;
      const label=undo?"Scheduling undone":(n===1?"1 issue":n+" issues")+
        (start?" sent to "+(A[P[pid].lead]?.name||"the Leader"):" added to "+when.toLowerCase());
      const dest=start?"now":when==="Backlog"?"backlog":"next";
      const url=undo?"":"#"+pid+"/assignments/"+dest+(n===1?"/"+result.ids[0]:"");
      const notice={label,url,token:result.token,at:Date.now(),version:result.version};
      receipts.set(pid,notice);
      setTimeout(()=>{
        if(receipts.get(pid)===notice&&!$("#gh-content .gh-result")?.contains(document.activeElement)){
          receipts.delete(pid);repaint();
        }
      },30000);
      await refresh(true);
      if(origin!==hash())toast(label);
    }catch(error){
      if(custom)throw error;
      receipts.delete(pid);
      toast(error.message);
    }finally{
      busy=false;
      anchor?.removeAttribute("aria-busy");
      repaint();
      if(origin===hash()&&!custom){
        const focus=anchor?.isConnected?anchor:$("#gh-content .gh-result button, #gh-content [data-bulk=start]");
        focus?.focus({preventScroll:true});
      }
    }
  }
  document.addEventListener("click",e=>{
    if(selecting&&e.target.closest("#gh-content .gh-title")&&!e.metaKey&&!e.ctrlKey&&!e.shiftKey){
      const box=e.target.closest(".wk-issue-row").querySelector("[data-pick]");
      if(box){e.preventDefault();if(!busy)box.click();return;}
    }
    const button=e.target.closest("#gh-content [data-place],#gh-content [data-bulk]");
    if(!button||busy)return;
    const p=P[hash().split("/")[0]];
    if(!p)return;
    if(button.dataset.place){
      const x=issue||listing?.items.find(x=>x.number===Number(button.dataset.place));
      if(x&&available(p,x,linked(p,x)))openPicker(button,p,[x]);
      return;
    }
    switch(button.dataset.bulk){
      case "start":selecting=true;repaint();$("#gh-content [data-bulk=all]")?.focus({preventScroll:true});break;
      case "cancel":clearSelection();repaint();$("#gh-content [data-bulk=start]")?.focus({preventScroll:true});break;
      case "all":{
        const rows=visible(p),clear=picked.size===rows.length;
        picked.clear();if(!clear)rows.forEach(x=>picked.add(x.number));filter();break;
      }
      case "place":openPicker(button,p,visible(p).filter(x=>picked.has(x.number)));break;
      case "undo":submit({project:p.id,token:receipts.get(p.id).token},button);break;
      case "dismiss":receipts.delete(p.id);repaint();break;
    }
  });
  const get=path=>window.maestroNetwork.request("GET","github/repos"+path);
  const action=(name,text,cls="")=>'<button type="button" class="'+cls+'" data-gh="'+name+'">'+esc(text)+'</button>';
  const hash=()=>location.hash.slice(1);
  const loading=()=>'<span class="gh-wait" role="progressbar" aria-label="Loading project data"><i></i></span>';
  const repoOf=p=>(p?.repo||"").trim().replace(/\/$/,"").replace(/\.git$/i,"").match(/^(?:(?:https:\/\/github\.com\/)?jmiedreich-ux\/)?([a-z0-9_.-]+)$/i)?.[1];
  const findProject=name=>vals(P).find(p=>name&&repoOf(p)?.toLowerCase()===name.toLowerCase());
  const routeTo=(pid,to)=>pid+"/issues"+(to.includes("/")?to.slice(to.indexOf("/")):"");
  const link=(to,text)=>'<a href="#'+esc(routeTo(hash().split("/")[0],to))+'" class="link">'+esc(text)+'</a>';
  function redirect(){
    const [pid,areaName,mode]=hash().split("/");
    if(areaName==="issues"&&(!mode||mode==="closed"||mode==="open")&&P[pid]){
      history.replaceState(null,"","#"+pid+"/assignments/"+(mode==="closed"?"closed":"issues"));
      return;
    }
    const [area,name,...rest]=hash().split("/");
    if(!["github","issues","work","deferred"].includes(area))return;
    const p=["github","issues"].includes(area)&&findProject(name);
    window.history.replaceState(null,"",p?"#"+p.id+"/issues/"+rest.join("/"):"#projects");
  }
  function draw(html){
    content=html;
    const el=document.getElementById('gh-content');
    if(el&&key.startsWith(hash()+"|"))window.livePatch(el,html);
    filter();
  }
  function render(p){
    const pid=p.id,name=repo.name,writable=repo.issues&&!repo.archived;
    if(issue){
      const x=issue, origin=hash().split("/")[4], back=pid+"/assignments/"+(["issues","closed"].includes(origin)?origin:x.state==="closed"?"history":"backlog");
      return '<section class="wk-issue-view"><div class="wk-actions"><a class="wk-link" href="#'+esc(back)+'">‹ Work</a>'+action("refresh","Refresh","link")+'</div>'+
        receipt(p)+'<article><small>'+esc(name)+' · #'+x.number+' · '+esc(x.state)+' · '+shortDate(x.updated)+'</small><h2>'+esc(x.title)+'</h2>'+
        '<div class="wk-actions">'+controls(p,x)+
        (writable?action("edit","Edit")+(x.state==="open"?action("close","Close issue"):action("reopen","Reopen")):"")+
        '<a class="wk-link" rel="noopener noreferrer" target="_blank" href="https://github.com/jmiedreich-ux/'+esc(name)+'/issues/'+x.number+'">View on GitHub ↗</a></div>'+
        syncLine(window.workDesk.linkedIssue(p,x.number),x.state)+window.workDesk.lifecycle(linked(p,x))+window.maestroSettings.prose(x.body||"No description.")+'</article></section>';
    }
    const path=hash(),tab=path.split("/")[2]||"open",id=Number(path.split("/")[3]||1);
    const can=listing?.items.some(x=>available(p,x,linked(p,x)));
    const tabs='<div class="wk-tabs ux-switches" role="navigation" aria-label="Issue state">'+["open","closed"].map(k=>'<a href="#'+pid+'/issues/'+k+'" '+(k===tab?'aria-current="page"':'')+'>'+(k==="open"?"Open":"Closed")+'</a>').join("")+'</div>';
    const batch=can?(selecting?'<div class="gh-batch" role="group" aria-label="Schedule selected issues"><button type="button" data-bulk="all" class="link">Select all</button><button type="button" class="primary" data-bulk="place" aria-haspopup="dialog">Schedule</button><button type="button" class="link" data-bulk="cancel">Cancel</button></div>':'<button type="button" data-bulk="start">Select</button>'):"";
    const head='<div class="wk-heading"><div><h2>Issues</h2><small>'+esc(name)+' · GitHub</small></div><div class="wk-actions">'+action("refresh","Refresh","link")+(writable?action("create","New issue","primary"):"")+'</div></div>';
    if(!repo.issues)return head+empty("GitHub Issues is disabled.");
    return '<section class="wk-issues">'+head+'<div class="wk-issues-tools">'+tabs+
      window.workDesk.searchBox(filters.get(path)||"",listing.more||id>1?"Filter this page":"Find by title, label or #")+
      '<small class="wk-found"></small>'+(selecting?"":batch)+'</div>'+(selecting?batch:"")+receipt(p)+
      '<div class="wk-issues-list">'+(listing.items.map(x=>{
        const checkbox=selecting&&available(p,x,linked(p,x))?'<label class="gh-check"><input type="checkbox" data-pick="'+x.number+'" value="'+x.number+'" aria-label="Select issue #'+x.number+'"></label>':"";
        return '<div class="wk-issue-row" data-issue="'+x.number+'" data-stable="issue-'+x.number+'">'+checkbox+
          '<a class="gh-title" href="#'+esc(pid)+'/issues/issue/'+x.number+'"><span>#'+x.number+'</span><div><b>'+workspaceUX.heading(x.title,"Project issue report")+'</b><small>'+pill(x.state==="open"?"Open":"Closed")+" "+esc((x.assignees||[]).join(", ")||"Unassigned")+" · "+workspaceUX.when(x.updated)+esc(x.labels.length?" · "+x.labels.join(" · "):"")+'</small></div></a>'+
          (checkbox?"":controls(p,x))+'</div>';
      }).join("")||empty((listing.more||id>1)?"No issues on this page.":"No "+tab+" issues."))+
      '<p data-no-results hidden>No matches on this page.</p></div><div class="wk-actions">'+
      (id>1?link(name+'/'+tab+'/'+(id-1),"Previous page"):"")+(listing.more?link(name+'/'+tab+'/'+(id+1),"Next page"):"")+'</div></section>';
  }
  async function load(path){
    const turn=++generation;
    const [pid,,section,id="1"]=path.split("/");
    const tab=section||"open",name=repoOf(P[pid]);
    issue=null;repo=null;listing=null;clearSelection();closePicker();
    try{
      if(!name||!["open","closed","issue","sprint"].includes(tab)||!/^\d+$/.test(id))throw Error("Select a linked project.");
      const base="/"+encodeURIComponent(name);
      const meta=await get(base);
      if(turn!==generation)return;
      repo=meta;
      const p=P[pid];
      const network=meta.name.toLowerCase()==="maestro";
      if(network&&tab==="sprint"){
        const plan=await sprintPlan();
        if(turn!==generation)return;
        const rows=plan.history.map((c,i)=>'<div class="line"><div class="grow"><b>'+esc(c.title)+'</b><small>'+esc(c.sha.slice(0,10))+(i?"":" · current")+'</small></div>'+(i?action("restore-"+c.sha,"Restore","link"):"")+'</div>').join("");
        draw('<div class="gh-tools"><a href="#'+esc(pid)+'/assignments/history">‹ Work history</a></div><section class="panel pad"><h2>Source releases</h2><small>'+esc(plan.branch)+(meta.private?" · Private":" · Public")+'</small><p>Publish reviewed source to GitHub. This leaves the running service and workspace unchanged.</p><pre class="gh-patch">'+esc(plan.changes||"Source matches GitHub.")+'</pre>'+(plan.changes?action("publish","Review changes","primary"):"")+'</section>'+panel("Version history",rows));return;
      }
      if(!repo.issues){draw(render(p));return;}
      const data=await get(base+"/issues/"+(tab==="issue"?id:tab+"/"+id));
      if(turn!==generation)return;
      lastRead=Date.now();receiptsSeen=revision(pid);
      if(tab==="issue")issue=data;
      else {listing=data;fromList.set(pid,path);}
      draw(render(P[pid]));
    }catch(err){if(turn===generation){listing=issue=null;draw(empty(esc(err.message))+action("refresh","Retry"));}}
  }
  const sprintPlan=(restore="")=>window.maestroNetwork.request("GET","github/network/"+(restore?"restore/"+restore:"plan"));
  async function prepare(restore,leaders){
    const route=hash(),p=await sprintPlan(restore);
    if(route!==hash())return;
    if(!p.changes)throw Error("No source changes.");
    const title=restore?"Restore "+restore.slice(0,10):"Publish reviewed source";
    show(title,'<p>GitHub branch · '+esc(p.branch)+'</p><p>One new commit. Your running workspace is unchanged.</p><pre class="gh-patch">'+esc(p.changes)+'</pre>'+field("message","Commit message",restore?title:"")+select("leader","Leader",leaders,leaders[0].id),"Review",async d=>{
      await window.leaderDesk.draft(d.leader,title+" · "+d.message,{op:"github_sprint",head:p.head,tree:p.tree,restore:p.restore,message:d.message});
    });
  }
  // A saved receipt is history. Prefer GitHub's latest state if somebody
  // subsequently closed or reopened the issue outside the workspace.
  const statuses=new Map();
  let lastRead=0,checking=false,receiptsSeen="";
  function syncLine(x,remote){
    if(!x?.issue_sync)return "";
    const info=x.issue_sync;
    const reasons={blocked:"Blocked",partial:"In progress",limited:"Follow-up needed",
      unverified:"Verification outstanding",local:"Waiting for publication",delivery:"Delivery unconfirmed"};
    const text=!info.pending&&remote&&info.state&&remote!==info.state?
      (remote==="closed"?"Closed on GitHub":"Reopened on GitHub"):
      info.state==="open"&&reasons[info.outcome]?reasons[info.outcome]+" · update posted":info.status;
    return '<small class="gh-sync" role="status">'+esc(text)+'</small>';
  }
  function workStatus(x){
    const key=x.source_repo+"/"+x.source_issue,row=statuses.get(key);
    const fresh=row&&row.change===x.issue_sync?.changed;
    const status=fresh&&row.state;
    const label=status&&!x.issue_sync?.state?" · "+(status==="open"?"Open":"Closed"):"";
    queueMicrotask(refreshVisible);
    return '<span data-gh-work="'+esc(x.id)+'" data-stable="github-status-'+esc(x.id)+'">'+
      '<span class="gh-current">'+label+'</span>'+syncLine(x,status)+'</span>';
  }
  function revision(pid){
    return Object.values(state.operations.plans).filter(x=>x.project===pid&&x.issue_sync)
      .reduce((stamp,x)=>Math.max(stamp,x.issue_sync.changed),0);
  }
  async function refreshVisible(){
    if(document.hidden||checking||busy||picker||selecting||document.querySelector("dialog[open]"))return;
    const origin=hash(),[pid,where,section,id="1"]=origin.split("/");
    if(!["assignments","issues"].includes(where)||!window.workDesk||!P[pid])return;
    const name=repoOf(P[pid]);
    if(!name)return;
    const base="/"+encodeURIComponent(name)+"/issues/";
    const el=document.querySelector("[data-gh-work]");
    const x=el&&state.operations.plans[el.dataset.ghWork];
    const stamp=revision(pid);
    const now=Date.now(),turn=generation;
    if(where==="issues"){
      if(!repo||(!issue&&!listing)||origin+"|"+name!==key)return;
      if(stamp===receiptsSeen&&now-lastRead<60000)return;
      if(document.activeElement?.matches("#gh-content input")||window.getSelection()?.toString())return;
      checking=true;
      lastRead=now;receiptsSeen=stamp;
      try{
        const data=await get(base+(issue?id:(section||"open")+"/"+id));
        if(turn!==generation||hash()!==origin||selecting||picker||busy||document.querySelector("dialog[open]"))return;
        if(issue)issue=data;else listing=data;
        repaint();
      }catch{/* Preserve the last successful read and the user's place. */}
      finally{checking=false;}
    }else if(x&&x.project===pid&&x.source_repo==="jmiedreich-ux/"+name.toLowerCase()){
      const k=x.source_repo+"/"+x.source_issue,prior=statuses.get(k);
      if(prior&&prior.change===x.issue_sync?.changed&&now-prior.at<60000)return;
      checking=true;
      try{
        const item=await get(base+x.source_issue);
        statuses.set(k,{at:now,state:item.state,change:x.issue_sync?.changed});
        if(hash()===origin&&el.isConnected&&state.operations.plans[x.id]?.issue_sync?.changed===x.issue_sync?.changed){
          const label=x.issue_sync?.state?"":" · "+(item.state==="open"?"Open":"Closed");
          window.livePatch(el,'<span class="gh-current">'+label+'</span>'+syncLine(x,item.state));
        }
      }catch{statuses.set(k,{at:now,change:x.issue_sync?.changed});}
      finally{checking=false;}
    }
  }
  setInterval(refreshVisible,15000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){lastRead=0;statuses.clear();refreshVisible();}});
  function screen(p,name){
    const token=hash()+"|"+name;
    if(key!==token){key=token;content=loading();load(hash());}
    else if(repo&&(issue||listing)){
      content=render(p);
      if(receiptsSeen!==revision(p.id))queueMicrotask(refreshVisible);
    }
    queueMicrotask(filter);
    return '<div id="gh-content">'+content+'</div>';
  }
  window.addEventListener("hashchange",()=>{closePicker();if(hash().split("/")[1]!=="issues"){key="";generation++;}});
  document.addEventListener("click",e=>{
    if(e.target.closest(".lp-body a")?.hash===location.hash && hash().split("/")[1]==="issues"){load(hash());return;}
    const op=e.target.closest("[data-gh]")?.dataset.gh;
    if(!op)return;
    if(op==="refresh"){draw(loading());load(hash());return;}
    if(!repo)return;
    const repoName=repo.name, x=issue;
    const leader=P[hash().split("/")[0]]?.lead;
    const leaders=workspaceLeaders().filter(a=>a.id===leader);
    if(!leaders.length){toast("Choose an enabled Leader first.");return;}
    if(op==="publish"||op.startsWith("restore-")){
      const button=e.target.closest("[data-gh]");
      button.disabled=true;
      prepare(op.slice(8),leaders).catch(e=>toast(e.message)).finally(()=>button.disabled=false);return;
    }
    const existing=op!=="create";
    if(existing&&!x)return;
    const heading=({create:"New issue",edit:"Edit issue",close:"Close issue",reopen:"Reopen issue"})[op];
    const form=op==="edit"||!existing;
    show(heading,'<p>'+esc(repoName)+(existing?' #'+x.number:"")+'</p>'+
      (form?field("title","Title",existing?x.title:"")+field("body","Description",existing?x.body:"",true,true):'<b>'+esc(x.title)+'</b>')+
      select("leader","Leader",leaders,leaders[0].id),"Review",async d=>{
      const change={op:"github_issue",repository:repoName,action:op};
      if(existing)Object.assign(change,{number:String(x.number),updated:x.updated});
      if(form){
        if(!existing||x.title!==d.title)change.title=d.title;
        if(!existing||x.body!==d.body){
          if(existing&&!d.body.trim())throw Error("Use GitHub to clear the description.");
          change.body=d.body;
        }
      }
      await window.leaderDesk.draft(d.leader,heading+" · "+repoName+(existing?" #"+x.number:""),change);
    });
  });
  async function fromMessage(text,project,handled){
    const candidates=project?[project]:vals(P).filter(p=>p.status==="active"&&repoOf(p));
    const initial=project&&repoOf(project)?project:null;
    if(!candidates.length||project&&!initial)throw Error("Link the project to a repository first.");
    const options=candidates.map(p=>({id:p.id,name:p.name}));
    if(!initial)options.unshift({id:"-choose-",name:"Choose a project"});
    show("Create issue",select("project","Project",options,initial?.id||"-choose-")+
      field("title","Title",workspaceUX.subject(text,"Project issue report").replace(/…$/,""))+
      field("body","Description",text,true,true)+
      '<small id="gh-visibility"></small>',"Review",async d=>{
        const leader=P[d.project]?.lead;
        if(!target||repoOf(P[d.project])?.toLowerCase()!==target.name.toLowerCase()||!target.issues||target.archived||!A[leader]?.enabled)throw Error("Check the project, Leader and repository.");
        await window.leaderDesk.draft(leader,"Create issue · "+target.name,{op:"github_issue",repository:target.name,action:"create",title:d.title.trim(),body:d.body});
        if(handled)await handled();
      });
    const picker=modal.querySelector("[name=project]");
    let target;
    const update=async()=>{
      const id=picker.value,name=repoOf(P[id]),info=$("#gh-visibility");
      target=null;
      if(!name){info.textContent="Choose a linked project.";return;}
      info.innerHTML=loading();
      try{
        const meta=await get("/"+encodeURIComponent(name));
        if(picker.value!==id)return;
        target=meta;
        info.textContent=meta.name+(meta.private?" · Private. ":" · Public. Anyone can read this issue. ")+"Review for private details.";
      }catch(err){if(picker.value===id)info.textContent=err.message;}
    };
    picker.onchange=update;update();
  }
  return {repoOf,screen,fromMessage,redirect,loading,submit,workStatus};
})();
