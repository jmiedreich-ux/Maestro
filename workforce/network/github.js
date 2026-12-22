/* Data is fetched from GitHub on navigation. No second issue database. */
window.githubDesk=(()=>{
  let key="",content="",generation=0,issue=null,repo=null;
  const filters=new Map();
  const fromList=new Map();
  const workLink=(p,x)=>{
    const assignment=window.workDesk.linkedIssue(p,x.number);
    if(!assignment)return "";
    return '<a class="wk-issue-link" href="'+window.workDesk.url(assignment)+'">'+esc(assignment.state==="Completed"?"Completed in Work":workspaceUX.stage(assignment))+' '+ico("chevron-right")+'</a>';
  };
  const shortDate=t=>new Date(t).toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"});
  function filter(){
    const root=document.getElementById("gh-content");
    const input=root?.querySelector("[data-work-filter]");
    if(!input)return;
    const q=input.value.trim().toLowerCase();
    const rows=root.querySelectorAll(".wk-issue-row");
    let n=0;
    rows.forEach(row=>{
      row.hidden=!row.textContent.toLowerCase().includes(q);
      if(!row.hidden)n++;
    });
    const counter=root.querySelector(".wk-found");
    if(counter)counter.textContent=n+" of "+rows.length;
    const empty=root.querySelector("[data-no-results]");
    if(empty)empty.hidden=!rows.length||!!n;
  }
  document.addEventListener("input",e=>{
    if(e.target.matches("#gh-content [data-work-filter]")){
      filters.set(hash(),e.target.value);
      filter();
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
  async function load(path){
    const turn=++generation;
    const [pid,,section,id="1"]=path.split("/");
    const tab=section||"open";
    const name=repoOf(P[pid]);
    issue=null;repo=null;
    try{
      if(!name||!["open","closed","issue","sprint"].includes(tab||"open")||!/^\d+$/.test(id))throw Error("Select a linked project.");
      const base="/"+encodeURIComponent(name);
      const meta=await get(base);
      if(turn!==generation)return;
      repo=meta;
      const writable=repo.issues&&!repo.archived;
      const p=P[pid];
      const head='<div class="wk-heading"><div><h2>Issues</h2><small>'+esc(meta.name)+(meta.private?" · Private":" · Public")+' · GitHub</small></div><div class="wk-actions">'+action("refresh","Refresh","link")+(writable?action("create","New issue","primary"):"")+'</div></div>';
      const network=meta.name.toLowerCase()==="maestro";
      if(network&&tab==="sprint"){
        const plan=await sprintPlan();
        if(turn!==generation)return;
        const rows=plan.history.map((c,i)=>'<div class="line"><div class="grow"><b>'+esc(c.title)+'</b><small>'+esc(c.sha.slice(0,10))+(i?"":" · current")+'</small></div>'+(i?action("restore-"+c.sha,"Restore","link"):"")+'</div>').join("");
        draw('<div class="gh-tools"><a href="#'+esc(pid)+'/assignments/history">‹ Work history</a></div><section class="panel pad"><h2>Source releases</h2><small>'+esc(plan.branch)+(meta.private?" · Private":" · Public")+'</small><p>Publish reviewed source to GitHub. This leaves the running service and workspace unchanged.</p><pre class="gh-patch">'+esc(plan.changes||"Source matches GitHub.")+'</pre>'+(plan.changes?action("publish","Review changes","primary"):"")+'</section>'+panel("Version history",rows));return;
      }
      const tabs='<div class="wk-tabs" role="navigation" aria-label="Issue state">'+["open","closed"].map(k=>'<a href="#'+pid+'/issues/'+k+'" '+(k===tab?'aria-current="page"':'')+'>'+(k==="open"?"Open":"Closed")+'</a>').join("")+'</div>';
      if(!repo.issues){draw(head+empty("GitHub Issues is disabled."));return;}
      if(tab==="issue"){
        const x=await get(base+'/issues/'+id);
        if(turn!==generation)return;
        issue=x;
        const back=fromList.get(pid)||pid+"/issues/"+x.state;
        const work=workLink(p,x);
        draw('<section class="wk-issue-view"><div class="wk-actions"><a class="wk-link" href="#'+esc(back)+'">‹ Issues</a>'+action("refresh","Refresh","link")+'</div>'+
          '<article><small>'+esc(meta.name)+' · #'+x.number+' · '+esc(x.state)+' · '+shortDate(x.updated)+'</small><h2>'+esc(x.title)+'</h2>'+
          '<div class="wk-actions">'+(work||((x.state==="open"&&p.status==="active"&&!meta.archived)?action("assign","Plan work","primary"):""))+
          (writable?action('edit','Edit')+(x.state==="open"?action("close","Close issue"):action("reopen","Reopen")):"")+
          '<a class="wk-link" rel="noopener noreferrer" target="_blank" href="https://github.com/jmiedreich-ux/'+esc(name)+'/issues/'+x.number+'">View on GitHub ↗</a></div>'+
          window.workDesk.lifecycle(window.workDesk.linkedIssue(p,x.number))+window.maestroSettings.prose(x.body||"No description.")+'</article></section>');
        return;
      }
      const data=await get(base+'/issues/'+(tab||'open')+'/'+id);
      if(turn!==generation)return;
      fromList.set(pid,path);
      draw('<section class="wk-issues">'+head+'<div class="wk-issues-tools">'+tabs+
        window.workDesk.searchBox(filters.get(path)||"",data.more||Number(id)>1?"Filter this page":"Find by title, label or #")+
        '<small class="wk-found"></small></div><div class="wk-issues-list">'+(data.items.map(x=>
          '<div class="wk-issue-row"><a href="#'+esc(pid)+'/issues/issue/'+x.number+'"><span>#'+x.number+'</span><div><b>'+esc(x.title)+'</b><small>'+esc([shortDate(x.updated),...x.labels].join(" · "))+'</small></div></a>'+
          workLink(p,x)+ico("chevron-right")+'</div>').join("")||empty((data.more||Number(id)>1)?"No issues on this page.":"No "+tab+" issues."))+
        '<p data-no-results hidden>No matches on this page.</p></div><div class="wk-actions">'+
        (Number(id)>1?link(name+'/'+tab+'/'+(Number(id)-1),"Previous page"):"")+(data.more?link(name+'/'+tab+'/'+(Number(id)+1),"Next page"):"")+'</div></section>');
    }catch(err){if(turn===generation)draw(empty(esc(err.message))+action("refresh","Retry"));}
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
  function screen(p,name){
    const token=hash()+"|"+name;
    if(key!==token){key=token;content=loading();load(hash());}
    queueMicrotask(filter);
    return '<div id="gh-content">'+content+'</div>';
  }
  window.addEventListener("hashchange",()=>{if(hash().split("/")[1]!=="issues"){key="";generation++;}});
  document.addEventListener("click",e=>{
    if(e.target.closest(".lp-body a")?.hash===location.hash && hash().split("/")[1]==="issues"){load(hash());return;}
    const op=e.target.closest("[data-gh]")?.dataset.gh;
    if(!op)return;
    if(op==="refresh"){draw(loading());load(hash());return;}
    if(!repo)return;
    const repoName=repo.name, x=issue;
    if(op==="assign"&&x){
      const p=P[hash().split("/")[0]];
      if(!p||p.status!=="active"||repoOf(p)?.toLowerCase()!==repoName.toLowerCase())return toast("Choose an active linked project.");
      return window.workforceOps.planForm(p,null,"Next sprint",x);
    }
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
      field("title","Title",text.trim().split("\n")[0].slice(0,100))+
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
  return {repoOf,screen,fromMessage,redirect,loading};
})();
