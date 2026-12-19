/* Data is fetched from GitHub on navigation. No second issue database. */
window.githubDesk=(()=>{
  let key="",content="",generation=0,issue=null,repo=null;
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
      const head='<div class="gh-tools"><small>'+esc(meta.name)+(meta.private?" · Private":" · Public")+'</small>'+action("refresh","Refresh","link")+'</div>';
      const network=meta.name==="Maestro";
      if(network&&tab==="sprint"){
        const plan=await sprintPlan();
        if(turn!==generation)return;
        const rows=plan.history.map((c,i)=>'<div class="line"><div class="grow"><b>'+esc(c.title)+'</b><small>'+esc(c.sha.slice(0,10))+(i?"":" · current")+'</small></div>'+(i?action("restore-"+c.sha,"Restore","link"):"")+'</div>').join("");
        draw((window.talk?.sprintNotice(pid)||"")+'<div class="gh-tools">'+link(name,"Maestro issues")+'</div><section class="panel pad"><h2>Network sprint</h2><small>feature/maestro-network · Public</small><p>Publish reviewed source to GitHub. Your running service and workspace remain unchanged.</p><pre class="gh-patch">'+esc(plan.changes||"Source matches GitHub.")+'</pre>'+(plan.changes?action("publish","Review sprint","primary"):"")+'</section>'+panel("Network version history",rows));return;
      }
      const tabs='<div class="gh-tools">'+link(name+'/open','Open')+link(name+'/closed','Closed')+(network?link(name+"/sprint","Network sprint"):"")+(writable?action('create','New issue','primary'):'')+'</div>';
      if(!repo.issues){draw(head+empty("GitHub Issues is disabled."));return;}
      if(tab==="issue"){
        const x=await get(base+'/issues/'+id);
        if(turn!==generation)return;
        issue=x;
        draw(head+tabs+'<section class="panel pad"><small>#'+x.number+' · '+esc(x.state)+'</small><h2>'+esc(x.title)+'</h2><div class="text">'+esc(x.body||"No description.")+'</div><div class="actions">'+
          (x.state==="open"?action("assign","Assign work"):"")+
          (writable?action('edit' ,'Edit')+(x.state==="open"?action("close","Close issue"):action("reopen","Reopen")):"")+
          '<a class="link" rel="noopener noreferrer" target="_blank" href="https://github.com/jmiedreich-ux/'+esc(name)+'/issues/'+x.number+'">View on GitHub</a></div></section>');
        return;
      }
      const data=await get(base+'/issues/'+(tab||'open')+'/'+id);
      if(turn!==generation)return;
      draw(head+tabs+panel(tab!=="closed"?"Open issues":"Closed issues",data.items.map(x=>
        '<a class="line" href="#'+esc(pid)+"/issues" +'/issue/'+x.number+'"><div class="grow"><b>'+esc(x.title)+'</b><small>#'+x.number+' · '+esc(new Date(x.updated).toLocaleDateString())+' '+esc(x.labels.join(' · '))+'</small></div>'+ico("chevron-right")+'</a>').join("")||empty("No issues on this page."))+
        '<div class="actions">'+(Number(id)>1?link(name+'/'+tab+'/'+(Number(id)-1),"Previous"):"")+(data.more?link(name+'/'+tab+'/'+(Number(id)+1),"Next"):"")+'</div>');
    }catch(err){if(turn===generation)draw(empty(esc(err.message))+action("refresh","Retry"));}
  }
  const sprintPlan=(restore="")=>window.maestroNetwork.request("GET","github/network/"+(restore?"restore/"+restore:"plan"));
  async function prepare(restore,leaders){
    const route=hash(),p=await sprintPlan(restore);
    if(route!==hash())return;
    if(!p.changes)throw Error("No source changes.");
    const title=restore?"Restore "+restore.slice(0,10):"Publish Network sprint";
    show(title,'<p>Public branch · feature/maestro-network</p><p>One new commit. Your running workspace is unchanged.</p><pre class="gh-patch">'+esc(p.changes)+'</pre>'+field("message","Commit message",restore?title:"")+select("leader","Leader",leaders,leaders[0].id),"Review",async d=>{
      await window.leaderDesk.draft(d.leader,title+" · "+d.message,{op:"github_sprint",head:p.head,tree:p.tree,restore:p.restore,message:d.message});
    });
  }
  function screen(p,name){
    const token=hash()+"|"+name;
    if(key!==token){key=token;content=loading();load(hash());}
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
      const url="https://github.com/jmiedreich-ux/"+repoName;
      const projects=Object.values(P).filter(p=>p.status==="active"&&[url,repoName,"jmiedreich-ux/"+repoName].some(n=>n.toLowerCase()===(p.repo||"").trim().replace(/\/$/,"").replace(/\.git$/i,"").toLowerCase()));
      if(!projects.length){toast("Link this repository to an active project first.");return;}
      return createAssignment(hash().split("/")[0],x.title,projects,async d=>{
        await window.leaderDesk.draft(d.agent,"Work on "+repoName+" #"+x.number,{op:"assign",project:d.project,agent:d.agent,task:d.task.trim()+"\n"+url+"/issues/"+x.number});
      });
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
  return {screen,fromMessage,redirect,loading};
})();
