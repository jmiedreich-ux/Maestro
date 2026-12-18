/* Data is fetched from GitHub on navigation. No second issue database. */
window.githubDesk=(()=>{
  let key="",content="",generation=0,issue=null,repo=null;
  const get=path=>window.maestroNetwork.request("GET","github/repos"+path);
  const action=(name,text,cls="")=>'<button type="button" class="'+cls+'" data-gh="'+name+'">'+esc(text)+'</button>';
  const hash=()=>location.hash.slice(1);
  const inIssues=()=>hash().split("/")[0]==="issues";
  const link=(to,text)=>'<a href="#'+(inIssues()?'issues/':'github/')+esc(to)+'" class="link">'+esc(text)+'</a>';
  function draw(html){
    content=html;
    const el=document.getElementById('gh-content');
    if(el&&key===hash())el.innerHTML=html;
  }
  async function load(path){
    const turn=++generation;
    const focus=inIssues();
    const [,requested,tab="open",id="1"]=path.split('/');
    const name=requested||(focus?"Maestro":"");
    issue=null;repo=null;
    try{
      if(!name){
        const rows=await get("");
        if(turn!==generation)return;
        draw(panel("Repositories",rows.map(r=>'<a class="line" href="#github/'+esc(r.name)+'"><div class="grow"><b>'+esc(r.name)+'</b><small>'+esc(r.branch)+' · '+(r.archived?"Archived":r.private?"Private":"Public")+'</small></div>'+ico("chevron-right")+'</a>').join("")||empty("No owned repositories available.")));
        return;
      }
      if(!/^[a-zA-Z0-9_.-]+$/.test(name)||!["open","closed","issue","sprint"].includes(tab)||!/^\d+$/.test(id))throw Error("Select a repository or issue.");
      const base='/'+encodeURIComponent(name);
      const choices=focus?(await get("")).filter(r=>r.issues):[];
      if(turn!==generation)return;
      const meta=choices.find(x=>x.name===name)||await get(base);
      if(focus&&!choices.some(x=>x.name===name))choices.unshift(meta);
      if(turn!==generation)return;
      repo=meta;
      const writable=repo.issues&&!repo.archived;
      const commit=meta.commit;
      const head=focus?'<label class="issue-picker">Repository<select id="issue-repo">'+choices.map(x=>'<option value="'+esc(x.name)+'" '+(x.name===meta.name?"selected":"")+'>'+esc(x.name)+(x.private?" · Private":"")+'</option>').join("")+'</select></label>':'<div class="gh-tools"><a class="link" href="#github">Repositories</a>'+action("link","Link to project","link")+'</div>'+
        '<section class="panel pad"><h2>'+esc(meta.name)+'</h2><small>'+esc(meta.branch)+' · '+(meta.private?"Private":"Public")+'</small>'+
        (commit?'<p>'+esc(commit.title)+'</p><small>'+esc(commit.sha.slice(0,8))+' · '+esc(new Date(commit.at).toLocaleString())+'</small>':'<p>Latest commit unavailable.</p>')+'</section>';
      const network=meta.name==="Maestro";
      if(!focus&&network&&tab==="sprint"){
        const plan=await sprintPlan();
        if(turn!==generation)return;
        const rows=plan.history.map((c,i)=>'<div class="line"><div class="grow"><b>'+esc(c.title)+'</b><small>'+esc(c.sha.slice(0,10))+(i?"":" · current")+'</small></div>'+(i?action("restore-"+c.sha,"Restore","link"):"")+'</div>').join("");
        draw((window.talk?.sprintNotice()||"")+'<div class="gh-tools">'+link(name,"Maestro issues")+'</div><section class="panel pad"><h2>Network sprint</h2><small>feature/maestro-network · Public</small><p>Publish reviewed source to GitHub. Your running service and workspace remain unchanged.</p><pre class="gh-patch">'+esc(plan.changes||"Source matches GitHub.")+'</pre>'+(plan.changes?action("publish","Review sprint","primary"):"")+'</section>'+panel("Network version history",rows));return;
      }
      const tabs='<div class="gh-tools">'+link(name+'/open','Open')+link(name+'/closed','Closed')+(!focus&&network?link(name+"/sprint","Network sprint"):"")+(writable?action('create','New issue','primary'):'')+'</div>';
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
      const data=await get(base+'/issues/'+tab+'/'+id);
      if(turn!==generation)return;
      draw(head+tabs+panel(tab==="open"?"Open issues":"Closed issues",data.items.map(x=>
        '<a class="line" href="#'+(focus?"issues/":"github/")+esc(name)+'/issue/'+x.number+'"><div class="grow"><b>'+esc(x.title)+'</b><small>#'+x.number+' · '+esc(new Date(x.updated).toLocaleDateString())+' '+esc(x.labels.join(' · '))+'</small></div>'+ico("chevron-right")+'</a>').join("")||empty("No issues on this page."))+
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
  function screen(){
    if(key!==hash()){key=hash();content=empty("Reading GitHub…");load(key);}
    return title(inIssues()?"Issues":"GitHub",inIssues()?"":"Repositories and issues from GitHub.",action("refresh","Refresh"))+'<div id="gh-content">'+content+'</div>';
  }
  window.addEventListener("hashchange",()=>{if(!inIssues()&&!hash().startsWith("github")){key="";generation++;}});
  document.addEventListener("change",e=>{
    if(e.target.id==="issue-repo")location.hash="issues/"+e.target.value+"/open";
  });
  document.addEventListener("click",e=>{
    if(e.target.closest(".lp-body a")?.hash===location.hash && hash().startsWith("github/")){load(hash());return;}
    const op=e.target.closest("[data-gh]")?.dataset.gh;
    if(!op)return;
    if(op==="refresh"){draw(empty("Reading GitHub…"));load(hash());return;}
    if(!repo)return;
    const repoName=repo.name, x=issue;
    if(op==="assign"&&x){
      const url="https://github.com/jmiedreich-ux/"+repoName;
      const projects=Object.values(P).filter(p=>p.status==="active"&&[url,repoName,"jmiedreich-ux/"+repoName].some(n=>n.toLowerCase()===(p.repo||"").trim().replace(/\/$/,"").replace(/\.git$/i,"").toLowerCase()));
      if(!projects.length){toast("Link this repository to an active project first.");return;}
      return createAssignment(projects[0].id,x.title,projects,async d=>{
        await window.leaderDesk.draft(d.agent,"Work on "+repoName+" #"+x.number,{op:"assign",project:d.project,agent:d.agent,task:d.task.trim()+"\n"+url+"/issues/"+x.number});
      });
    }
    if(op==="link"){
      const projects=Object.values(P).filter(p=>p.status!=="archived");
      if(!projects.length){toast("Create a project first.");return;}
      show("Link repository",'<p>'+esc(repoName)+'</p>'+select("project","Project",projects.map(p=>({id:p.id,name:p.name})),projects[0].id),"Review link",async d=>{
        const p=P[d.project];
        await window.leaderDesk.draft(p.lead,"Link "+repoName+" to "+p.name,{op:"edit_project",project:p.id,repo:"https://github.com/jmiedreich-ux/"+repoName});
      });return;
    }
    const leaders=workspaceLeaders();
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
  async function fromMessage(text,project){
    const choices=(await get("")).filter(r=>r.issues&&!r.archived);
    if(!choices.length)throw Error("No writable issue repositories available.");
    const preferred=(project?.repo||"").replace(/\/$/,"").replace(/\.git$/i,"").split("/").pop();
    const initial=choices.find(x=>x.name.toLowerCase()===preferred.toLowerCase());
    const options=choices.map(x=>({id:x.name,name:x.name+(x.private?" · Private":" · Public")}));
    if(!initial)options.unshift({id:"-choose-",name:"Choose a repository"});
    const leader=project?.lead||state.leadership.primary;
    if(!A[leader]?.enabled)throw Error("Enable the Leader first.");
    show("Create issue",select("repository","Repository",options,initial?.name||"")+
      field("title","Title",text.trim().split("\n")[0].slice(0,100))+
      field("body","Description",text,true,true)+
      '<small id="gh-visibility"></small>',"Review",async d=>{
        const target=choices.find(x=>x.name===d.repository);
        if(!target)throw Error("Choose a repository.");
        await window.leaderDesk.draft(leader,"Create issue · "+target.name,{op:"github_issue",repository:target.name,action:"create",title:d.title.trim(),body:d.body});
      });
    const picker=modal.querySelector("[name=repository]");
    const update=()=>{
      const repo=choices.find(x=>x.name===picker.value);
      $("#gh-visibility").textContent=!repo?"Select where to share this issue.":(repo.private?"Private repository. ":"Public repository. Anyone can read this issue. ")+"Check the title and description for private details before approving.";
    };
    picker.onchange=update;update();
  }
  return {screen,fromMessage};
})();
