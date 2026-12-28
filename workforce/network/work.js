// Each assignment appears once. Jobs are attempts inside an assignment, never additional scope.
window.workDesk=(()=>{
  const scopes={backlog:"Backlog",next:"Next sprint",now:"Current",history:"History",issues:"Open issues",closed:"Closed issues"};
  const pending={next:"Next sprint",backlog:"Backlog"};
  const prefs=new Map(),searches=new Map();
  const query=p=>searches.get(p.id)||"";
  const ops=()=>state.operations;
  const plans=p=>Object.values(ops().plans).filter(x=>x.project===p.id);
  const sprint=p=>ops().sprints[p.id]||{number:0,history:[]};
  const onHold=p=>["Paused","Stopped"].includes(sprint(p).state);
  const leader=p=>A[p.lead]?.name||"Leader";
  const stamp=t=>t?new Date(t*1000).toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}):"";
  const group=x=>({"Next sprint":"next",Backlog:"backlog",Completed:"history"})[x.state]||"now";
  const path=(pid,tab,id="")=>"#"+pid+"/assignments/"+tab+(id?"/"+id:"");
  const url=x=>path(x.project,group(x),x.id);
  const scope=()=>{
    const [,,tab,id]=location.hash.split("/"),x=ops().plans[id];
    return x&&x.project===route?group(x):Object.hasOwn(scopes,tab)?tab:"queue";
  };
  const link=(href,label,cls="wk-link")=>'<a class="'+cls+'" href="'+esc(href)+'">'+esc(label)+'</a>';
  const button=(cmd,label,id="",cls="")=>'<button type="button" data-work="'+cmd+'" data-key="'+esc(id)+'" class="'+cls+'">'+esc(label)+'</button>';
  const op=(cmd,label,id,cls="link")=>'<button type="button" data-ops="'+cmd+'" data-id="'+esc(id)+'" class="'+cls+'">'+esc(label)+'</button>';
  const small=v=>'<small>'+esc(v)+'</small>';
  const status=x=>workspaceUX.stage(x);
  const badge=x=>'<span class="wk-status" data-state="'+esc(x.state)+'">'+esc(status(x))+'</span>';
  function objective(x){
    if(!x.source_issue)return x.task;
    const ref="https://github.com/"+x.source_repo+"/issues/"+x.source_issue;
    return x.task.toLowerCase().endsWith("\n"+ref.toLowerCase())?x.task.slice(0,-ref.length).trimEnd():x.task;
  }
  const titleOf=x=>x.display_title||workspaceUX.subject(x.task,P[x.project]?.name+" work update");
  const jobs=x=>x.jobs.map(k=>state.jobs[k]).filter(Boolean);
  const roomOf=x=>x.room||x.origin_room||jobs(x).find(j=>j.room)?.room||"";
  const describe=x=>[titleOf(x),x.task,A[x.agent]?.name,status(x),x.source_issue?"#"+x.source_issue:"",...jobs(x).map(j=>A[j.agent]?.name)].join(" ").toLowerCase();
  const searchBox=(value,label)=>'<label class="wk-search"><svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><input type="search" data-work-filter placeholder="'+esc(label)+'" aria-label="'+esc(label)+'" value="'+esc(value)+'"></label>';
  const byRank=(a,b)=>(a.queue_rank??Infinity)-(b.queue_rank??Infinity);
  function rows(p,tab){
    const list=plans(p).filter(x=>group(x)===tab);
    if(pending[tab])return list.sort(byRank);
    if(tab==="history")return list.sort((a,b)=>(b.ended||b.created)-(a.ended||a.created));
    const active=sprint(p).current;
    return list.sort((a,b)=>Number(b.sprint===active)-Number(a.sprint===active)||Number(!!b.needs_decision)-Number(!!a.needs_decision));
  }
  function view(p,tab){
    const key=p.id+"/"+tab;
    if(!prefs.has(key))prefs.set(key,{picks:new Set(),selecting:false,offset:0});
    return prefs.get(key);
  }
  function linkedIssue(p,number){
    const repo=window.githubDesk.repoOf(p)?.toLowerCase();
    if(!repo)return null;
    const ref="github.com/jmiedreich-ux/"+repo+"/issues/"+number;
    return plans(p).filter(x=>x.source_issue===number&&x.source_repo==="jmiedreich-ux/"+repo||
      !x.source_issue&&x.task.toLowerCase().split(/[\s#?)]/).some(part=>part.endsWith("/"+ref)))
      .sort((a,b)=>Number(a.state==="Completed")-Number(b.state==="Completed")||b.created-a.created)[0];
  }
  function navigation(p,tabs,active,tools=""){
    const compact=matchMedia("(max-width:800px)").matches;
    const main=["overview","conversation","assignments","architecture","files","settings"];
    const url=k=>k==="conversation"?workspaceUX.conversation(p):"#"+p.id+"/"+k;
    const links=main.filter(id=>tabs.some(([key])=>key===id)).map(id=>{
      const name=({overview:"Overview",conversation:"Conversations",architecture:"Architecture",assignments:"Work",issues:"Issues",files:"Files",settings:"Project settings"})[id];
      return '<a href="'+esc(url(id))+'" '+(id===active?'aria-current="page" class="selected"':'')+'>'+name+'</a>';
    });
    const secondary=tabs.filter(([id])=>!main.includes(id));
    const more=secondary.map(([id,name])=>'<a href="'+esc(url(id))+'" '+(id===active?'aria-current="page"':'')+'>'+name+ico("chevron-right")+'</a>').join("");
    const selected=secondary.find(([id])=>id===active);
    const paused=p.status==="paused";
    const change=p.status==="archived"?"":btn(paused?"active":"paused",paused?"Resume project":"Pause project",paused?"play":"pause","",p.id);
    const heading='<div class="wk-title"><h1>'+esc(p.name)+'</h1>'+(p.status!=="active"?small(p.status):"")+
      link("#messages/"+p.lead+"/"+p.id,"Message "+leader(p))+'</div>';
    const menu='<details class="ux-tools"><summary class="ux-project-more"'+(selected?' aria-current="page"':'')+'>More'+ico("chevron-right")+'</summary>'+
      '<div class="ux-fly">'+more+(compact?change:"")+'</div></details>';
    return (tools?"":heading)+'<div class="wk-project'+(tools?' ds-tabs':'')+'" role="navigation" aria-label="Project">'+(tools?window.talk.sidebarToggle():"")+links.join("")+
      menu+tools+'</div>';
  }
  const steps=[["backlog","Backlog"],["next","Next sprint"],["now","Current"],["history","Done"]];
  function lifecycle(x){
    const active=x?group(x):"";
    return '<div class="wk-life"><b>'+(x?"In Work":"Not yet in Work")+'</b><div>'+
      steps.map(([key,label])=>'<span '+(active===key?'aria-current="step"':'')+'>'+label+'</span>').join("")+'</div></div>';
  }
  function references(p,x){
    const room=roomOf(x),links=[];
    if(room&&room.startsWith("channel."+p.id+".")&&!state.talk.trash?.[room]){
      const ask=workspaceUX.decision(p,room).find(q=>q.assignment===x.id);
      const dest=ask?room.replace("channel.","").replace(".","/conversation/")+"/focus/"+ask.message:workspaceUX.routeFor(room);
      links.push(link("#"+dest,ask?"Answer "+leader(p):"Open conversation"));
    }else if(!room&&p.status!=="archived")links.push(link("#"+p.id,"Project chat"));
    if(x.source_issue){
      const same=x.source_repo==="jmiedreich-ux/"+window.githubDesk.repoOf(p)?.toLowerCase();
      links.push(link(same?"#"+p.id+"/issues/issue/"+x.source_issue:"https://github.com/"+x.source_repo+"/issues/"+x.source_issue,"GitHub #"+x.source_issue)+(same?window.githubDesk.workStatus(x):""));
    }
    return links.length?'<div class="wk-refs">'+links.join("")+'</div>':"";
  }
  function assignmentNotes(x){
    const records=[...(x.evidence_log||[])].reverse();
    const corrected=new Set(records.map(v=>v.corrects).filter(Boolean));
    const notes=records.map(v=>{
      const title=(A[v.author]?.name||v.author)+" · "+new Date(v.at*1000).toLocaleString()+
        (corrected.has(v.id)?" · Superseded":v.corrects?" · Correction":"");
      return '<div class="wk-task"><b>'+esc(title)+'</b><p>'+esc(v.note)+'</p>'+
        small([v.revision,...v.files].filter(Boolean).join(" · "))+'</div>';
    }).join("");
    const descriptions=Object.values(x.activity||{}).map(v=>{
      const stale=v.ended||x.stopped||Date.now()/1000-v.at>900;
      return '<p>'+esc(A[v.agent]?.name||v.agent)+small((stale?"Last update":v.waiting?"Waiting for a reply":"Working")+" · "+v.description)+'</p>';
    }).join("");
    return descriptions+(notes?'<h4>Evidence</h4>'+notes:"");
  }
  function detail(p,x,tab,list){
    if(!x)return "";
    const planning=!!pending[tab],active=p.status==="active",index=list.indexOf(x);
    const toolbar=planning&&active?'<div class="wk-actions wk-direct">'+
      button("transfer",tab==="next"?"Move to backlog":"Add to next sprint",x.id,tab==="next"?"":"primary")+
      button("begin","Start now",x.id)+button("revise","Edit",x.id,"link")+'</div>':"";
    const order=planning&&active&&list.length>1?'<div class="wk-order">'+
      (index>1?button("top","Move to top",x.id,"link"):"")+(index?button("up","Move up",x.id,"link"):"")+
      (index<list.length-1?button("down","Move down",x.id,"link"):"")+'</div>':"";
    const tasks=jobs(x).reverse(),live=tasks.filter(j=>["queued","running"].includes(j.state));
    const stopped=tab==="now"&&!live.length&&tasks[0]?.state==="attention";
    const outcome=planning?"":x.reason||x.receipt;
    const note=stopped?"Last attempt stopped":x.reason?"What happened":"Outcome";
    const historyLink=tasks.length?op("assignmentHistory","Execution history",x.id,"link"):"";
    const context=stopped||outcome?'<div class="wk-result'+(stopped?" wk-stopped":"")+'"><h4>'+note+'</h4>'+
      (outcome?(stopped&&outcome.length<60?small("Recorded detail · "+outcome):window.maestroSettings.prose(outcome)):"")+
      (stopped?small("The assignment is still "+status(x).toLowerCase()+". Open the conversation to follow up with "+leader(p)+".")+historyLink:"")+'</div>':"";
    const activity=live.length&&tab==="now"?'<h4>Working and queued</h4>'+live.map(j=>'<p>'+esc(A[j.agent]?.name+" · "+j.state)+small(j.task)+'</p>').join(""):"";
    const taskRows=tasks.map(j=>'<div class="wk-task"><b>'+esc((A[j.agent]?.name||"Team")+" · "+(j.state==="attention"?"Stopped":j.state))+'</b>'+small(j.task)+
      small([workspaceUX.model(j.engine?.model),j.engine?.level].filter(Boolean).join(" · "))+(j.artifact?.commit?'<details><summary>Revision</summary>'+esc(j.artifact.commit)+'</details>':"")+
      (active&&tab==="now"&&!j.planning&&["queued","attention"].includes(j.state)?op("delegate","Task settings",j.id):"")+'</div>').join("");
    return '<article class="wk-detail" data-stable="'+esc(x.id)+'"><div class="wk-detail-top">'+
      ("")+(planning?small("Position "+(index+1)+" of "+list.length):badge(x))+small("Leader · "+leader(p))+'</div>'+toolbar+
      references(p,x)+(tab==="now"?context:"")+'<h4>Objective</h4>'+window.maestroSettings.prose(objective(x))+order+
      (x.route?.model?small("Temporary model · "+workspaceUX.model(x.route.model)):"")+(tab==="history"?context:"")+activity+
      '<div class="wk-actions">'+(stopped?"":historyLink)+
      (active&&tab==="now"&&["Active","Reviewing","Attention"].includes(x.state)?
        x.stop_pending?small("Waiting for the execution host to stop"):x.stopped?
        (x.sprint && x.sprint===sprint(p).current && ["Stopped","Paused"].includes(sprint(p).state)?small("Resume the sprint first"):button("resume_assignment","Resume assignment",x.id,"link")):
        button("stop_assignment","Stop assignment",x.id,"link"):"")+
      (active&&!x.stopped&&x.state==="Attention"&&!x.work_status?button("resume","Resume with "+leader(p),x.id,"primary"):"")+'</div>'+
      (x.issue_reference?.text?'<details class="wk-extra" data-stable="github-'+x.id+'"><summary>GitHub description and comments · '+esc(stamp(Date.parse(x.issue_reference.updated)/1000))+'</summary><div class="gh-reference">'+esc(x.issue_reference.text)+'</div></details>':"")+
      assignmentNotes(x)+window.workforceOps.evidence(p,x)+
      (tasks.length?'<details class="wk-extra" data-stable="tasks-'+x.id+'"><summary>Task records · '+tasks.length+'</summary>'+taskRows+'</details>':"")+'</article>';
  }
  function archive(p){
    const ss=sprint(p),log=ss.history||[],older=J.filter(j=>j.project===p.id&&!j.assignment);
    const reviews=ops().reviews.filter(v=>v.project===p.id).reverse();
    return (log.length?'<section class="wk-archive"><h3>Sprints</h3>'+log.map((v,i)=>
      '<div class="wk-past"><div><b>Sprint '+(v.number||i+1)+'</b>'+small([stamp(v.at),v.count+" completed",v.limitations?.length?"With limitations":""].filter(Boolean).join(" · "))+
      '</div>'+op("sprintHistory","View results",v.id)+'</div>').reverse().join("")+'</section>':"")+
      (reviews.length?'<details class="wk-extra" data-stable="reviews"><summary>Independent reviews · '+reviews.length+'</summary>'+
        reviews.map(v=>op("reviewHistory",v.kind+" · "+stamp(v.at)+" · "+v.status,v.id)).join("")+'</details>':"")+
      (older.length?'<details class="wk-extra" data-stable="older"><summary>Earlier tasks · '+older.length+'</summary>'+jobRows(older)+'</details>':"");
  }
  // Merge assignments with issue records at read time. A repository lookup never creates work.
  const stages={now:"Current",next:"Next sprint",backlog:"Backlog",history:"Done"};
  const caches=new Map();
  const issueView=tab=>tab==="issues"||tab==="closed";
  const stage=()=>scope()==="queue"?"now":scope();
  const filters=p=>view(p,"unified");
  const feedKey=p=>p.id+"|"+p.repo;
  function feed(p,force=false){
    const key=feedKey(p),repo=githubDesk.repoOf(p);
    if(!repo)return {items:[],status:"none"};
    if(!caches.has(key))caches.set(key,{items:[],status:"loading",closed:[],closedStatus:"idle"});
    const f=caches.get(key);
    async function read(stateName){
      const open=stateName==="open",statusKey=open?"status":"closedStatus",at=open?"at":"closedAt";
      if(f[at]&&!force&&Date.now()-f[at]<60000||f[statusKey]==="busy")return;
      f[statusKey]="busy";
      try{
        const items=new Map(),base="github/repos/"+encodeURIComponent(repo)+"/issues/"+stateName+"/";
        for(let i=1;i<=10000;i++){
          const data=await window.maestroNetwork.request("GET",base+i);
          for(const row of data.items)items.set(row.number,{...row,page:i});
          if(!data.more)break;
          if(i===10000)throw Error("Incomplete issue list");
        }
        f[open?"items":"closed"]=[...items.values()];
        f[statusKey]="ready";
      }catch{f[statusKey]="failed";}
      f[at]=Date.now();
      if(route===p.id&&document.querySelector(".work-unified"))paint();
    }
    read("open");
    if(stage()==="history"||stage()==="closed"||stage()!=="issues"&&query(p).trim())read("closed");
    return f;
  }
  setInterval(()=>{
    if(!document.hidden&&document.querySelector(".work-unified")&&P[route]&&!modal.open)feed(P[route]);
  },15000);
  const ownerOf=x=>x?.work_owner??x?.agent;
  function makeRows(p,f){
    const ss=sprint(p),repo=githubDesk.repoOf(p)?.toLowerCase(),out=[],linked=new Set();
    const issues=new Map((f.closed||[]).concat(f.items).map(i=>[i.number,i]));
    const history=new Map((ss.history||[]).map(v=>[v.id,v]));
    function append(x,i,tab,n){
      const owner=A[ownerOf(x)]?.name||"Unassigned";
      const title=x?objective(x):i.title,tag=n?"#"+n:x?.work_source==="form"?"Assignment":roomOf(x)?"From chat":"Assignment";
      const at=Math.max(Date.parse(i?.updated)||0,1000*Math.max(x?.ended||0,x?.work_updated||0,x?.progress||0,x?.created||0,...(x?jobs(x).map(j=>j.ended||j.started||j.created||0):[])));
      const sid=x?.completed_sprint||x?.sprint;
      const earlier=tab!=="history"?"":!x?"Closed issues":sid&&sid===ss.current?"":history.has(sid)?"Sprint "+history.get(sid).number:sid?"Earlier sprints":"Completed outside a sprint";
      out.push({x,i,n,owner,tag,at,tab,title,earlier,key:x?x.id:"issue-"+n,
        source:n?"issue":tag==="Assignment"?"assignment":"chat",
        href:x?url(x):"#"+p.id+"/issues/issue/"+n});
    }
    for(const tab of Object.keys(stages)){
      for(const x of rows(p,tab)){
        const legacy=!x.source_issue&&x.task.match(/github\.com\/jmiedreich-ux\/([^/\s]+)\/issues\/(\d+)\b/i);
        const n=x.source_issue||Number(legacy?.[2])||0;
        const same=n&&(x.source_repo||"jmiedreich-ux/"+legacy?.[1]).toLowerCase()==="jmiedreich-ux/"+repo;
        const i=same?issues.get(n):null;
        // Reopened issues return to Backlog. Previous attempts remain in history.
        const reopened=i?.state==="open"&&tab==="history"&&!x.issue_sync?.pending;
        if(same&&!reopened)linked.add(n);
        append(x,reopened?null:i,tab,n);
      }
    }
    for(const i of issues.values())if(!linked.has(i.number))append(null,i,i.state==="open"?"backlog":"history",i.number);
    return out;
  }
  const ctl=(act,label,key="",cls="")=>'<button type="button" class="'+cls+'" data-list-action="'+act+'" data-key="'+esc(key)+'">'+esc(label)+'</button>';
  const pop=(name,face,html,id)=>'<details class="ux-tools work-menu" data-stable="menu-'+esc(id)+'"><summary aria-label="'+esc(name)+'" data-ux-tip="'+esc(name)+'">'+face+'</summary><div class="ux-fly">'+html+'</div></details>';
  function rowMenu(p,r){
    const {x,i,key,tab}=r;
    let html=link(r.href,"Open","");
    if(r.issueView&&x)html+=link(url(x),"View work","");
    if(r.issueView&&i.state==="closed")return pop("Actions for "+r.title,"•••",html+(p.status==="active"?ctl("reopen","Reopen issue",key):""),key);
    if(p.status==="active"){
      if(tab!=="history"&&(!x||pending[tab]||["Active","Reviewing","Attention"].includes(x.state))){
        for(const dest of ["now","next","backlog"])if(dest!==tab)html+=ctl("move-"+dest,"Move to "+stages[dest],key);
        html+=ctl("owner","Assign owner",key);
        html+=x?ctl("complete","Mark complete",key):ctl("close","Close issue",key);
      }else if(!x&&i)html+=ctl("reopen","Reopen issue",key);
    }
    return pop("Actions for "+r.title,"•••",html,key);
  }
  function item(p,r,v){
    const {x,n,tag,tab,title,owner,at,key}=r;
    const label=tab==="now"?status(x):tab==="history"&&!x?"Closed":r.issueView?stages[tab]:tab==="backlog"?"Not scheduled":tab==="next"?"Planned":"Complete";
    const warn=tab==="now"&&(workspaceUX.attempt(x)==="Stopped"?"Last attempt stopped":label==="Blocked"?"Blocked":"");
    const tone=warn&&label==="Blocked"?"amber":tab==="now"?"blue":tab==="history"&&x?"green":"grey";
    const full=r.issueView?title:title.replace(/github/ig,"repository");
    const subject=(x?.display_title||workspaceUX.subject(full)).replace(/github/ig,"repository");
    const words=subject.replace(/…$|\.{3}$/,"").trim().split(/\s+/);
    if(words.length<3)words.push(...(words.length===1?["work","item"]:["update"]));
    const short=words.slice(0,7).join(" ")+(words.length>7||/…$|\.{3}$/.test(subject)?"…":"");
    const time=at?new Date(at).toLocaleDateString(undefined,{month:"short",day:"numeric"}):"—";
    const pick=v.selecting&&bulkEligible(r)?'<input type="checkbox" data-work-pick="'+esc(key)+'" aria-label="Select '+esc(r.issueView?title:short)+'" '+(v.picks.has(key)?"checked":"")+'>':"";
    return workspaceUX.listRow({key,title:'<div>'+pick+'<a aria-label="'+esc(full)+'" data-ux-tip="'+esc(full)+'" href="'+esc(r.href)+'">'+esc(r.issueView?title:short)+'</a></div>'+(warn?workspaceUX.warning(warn):""),
      source:tag,status:workspaceUX.statusPill(label,tone),owner,date:time,action:rowMenu(p,r)});
  }
  function table(p,items,v,key){
    if(!items.length)return "";
    const limit=v.limits[key]||10;
    const body=items.slice(0,limit).map(r=>item(p,r,v)).join("");
    return '<div class="work-table" data-stable="table-'+esc(key)+'"><table><thead><tr><th>Item</th><th>Source</th><th>Status</th><th>Owner</th><th>Updated</th><th aria-label="Actions"></th></tr></thead><tbody>'+body+'</tbody></table>'+
      (items.length>limit?ctl("more","Show "+Math.min(items.length-limit,10)+" more",key,"work-more"):"")+'</div>';
  }
  const bulkEligible=r=>(!r.issueView||r.i.state==="open")&&!!pending[r.tab]&&(r.i?.state==="open"||!!r.x);
  function listData(p){
    const v=filters(p),tab=stage(),f=feed(p),q=query(p).toLowerCase().trim();
    v.source??="all";v.limits??={};
    const all=makeRows(p,f);
    // Use the repository's issue state independently of a linked assignment's stage.
    const matchesQuery=r=>!q||[r.title,r.i?.title,r.tag,r.owner,r.x&&describe(r.x),...(r.i?.labels||[])].join(" ").toLowerCase().includes(q);
    if(issueView(tab)){
      const byNumber=new Map();
      for(const r of all)if(r.i&&(!byNumber.has(r.n)||byNumber.get(r.n).tab==="history"))byNumber.set(r.n,r);
      const list=(tab==="issues"?f.items:f.closed||[]).filter(i=>byNumber.get(i.number)?.i.state===i.state).map(i=>{
        const r=byNumber.get(i.number);
        return {...r,i,issueView:true,earlier:"",title:i.title,at:Date.parse(i.updated),
          href:"#"+p.id+"/issues/issue/"+i.number+"/"+tab};
      }).filter(matchesQuery);
      return {v,tab,f,q,all,matches:[],list};
    }
    const matches=all.filter(r=>(v.source==="all"||v.source===r.source)&&matchesQuery(r));
    const list=matches.filter(r=>r.tab===tab);
    if(tab==="history")list.sort((a,b)=>b.at-a.at);
    return {v,tab,f,q,all,matches,list};
  }
  function board(p){
    const selected=plans(p).find(x=>x.id===location.hash.split("/")[3]);
    if(selected){
      const tab=group(selected);
      return '<section class="wk-board work-detail"><a class="wk-link" href="'+path(p.id,tab)+'">‹ '+stages[tab]+'</a>'+detail(p,selected,tab,rows(p,tab))+'</section>';
    }
    const {v,tab,f,q,all,matches,list}=listData(p),ss=sprint(p),can=p.status==="active";
    if(v.undo&&v.undoVersion!==ops().plan_versions[p.id])v.undo=null;
    if(v.last!==tab){v.picks.clear();v.selecting=false;v.last=tab;v.limits={};}
    const shown=list.filter(r=>!r.earlier),groups=new Map();
    for(const r of list)if(r.earlier){
      if(!groups.has(r.earlier))groups.set(r.earlier,[]);
      groups.get(r.earlier).push(r);
    }
    const count=k=>githubDesk.repoOf(p)&&(f.status==="failed"||k==="history"&&f.closedStatus==="failed")?"?":all.filter(r=>r.tab===k&&!r.earlier).length;
    const issues=issueView(tab),linked=githubDesk.repoOf(p);
    const total=f.status==="failed"?"?":f.at?f.items.length:"…";
    const issueLink=linked?'<a href="'+path(p.id,"issues")+'" '+(issues?'aria-current="page"':'')+' data-ux-tip="Open issues across all stages">Issues<span>'+total+'</span></a>':"";
    const tabs=Object.entries(stages).map(([k,name])=>'<a href="'+path(p.id,k)+'" '+(k===tab?'aria-current="page"':'')+'>'+name+'<span>'+count(k)+'</span></a>').join("")+issueLink;
    const sources=issues?workspaceUX.switcher("Issue state",[["issues","Open"],["closed","Closed"]],tab,"data-issue-state"):workspaceUX.switcher("Source",[["all","All sources"],["issue","Issues here"],["chat","From chat"]],v.source,"data-source");
    const add=can?pop("Add","Add "+ico("chevron-right"),ctl("create","Work item")+(githubDesk.repoOf(p)?ctl("issue","Issue"):""),"add"):"";
    const busy=[f.status,(tab==="history"||tab==="closed"||!issues&&q)&&f.closedStatus].includes("busy");
    const failed=[f.status,(tab==="history"||tab==="closed"||!issues&&q)&&f.closedStatus].includes("failed");
    const notice=failed?'<div class="work-alert">'+workspaceUX.warning("Issue list unavailable or out of date.")+ctl("retry","Retry")+'</div>':busy?'<small role="status">Updating issues…</small>':"";
    const held=["Paused","Stopped"].includes(ss.state);
    const head='<div class="work-head"><div><h2>Work</h2>'+small(p.name+" · "+(ss.current?"Sprint "+ss.number+" · "+ss.state:"No sprint in progress"))+'</div>'+searchBox(query(p),"Find work, agent or #")+add+'</div>';
    const controls=can&&ss.current&&["Active","Attention","Paused","Stopped"].includes(ss.state)?
      (ss.stop_pending?small("Stop pending"):held?button("sprint-resume","Resume sprint",ss.current,"link"):button("sprint-pause","Pause",ss.current,"link"))+
      (ss.state==="Stopped"?"":button("sprint-stop","Stop sprint",ss.current,"link")):"";
    const tools=tab==="next"&&!ss.current&&can&&count("next")?button("start","Review & start","","link"):tab==="now"&&ss.current?controls+op("sprintHistory","Sprint details",ss.current)+(ss.continuation?op("stopAfter","Stop after sprint",p.id):""):"";
    const older=Array.from(groups,([name,items])=>'<details class="work-older" data-stable="older-'+esc(name+q)+'" '+(q?"open":"")+'><summary>'+esc(name)+' · '+items.length+(name.startsWith("Sprint ")||name==="Earlier sprints"?" completed":"")+'</summary>'+table(p,items,v,name)+'</details>').join("");
    const none=issues?(!linked?"Link a repository in project settings.":failed?"":busy?"":q?"No matching issues.":tab==="closed"?"No closed issues.":"No open issues."):q?"No matching work in "+stages[tab]+".":v.source!=="all"&&!list.length?"Nothing from this source in "+stages[tab]+". Try All sources.":tab==="history"?"Nothing completed this sprint.":"Nothing in "+stages[tab]+" yet.";
    const elsewhere=q?Object.entries(stages).filter(([k])=>k!==tab&&matches.some(r=>r.tab===k)).map(([k,name])=>link(path(p.id,k),name+" ("+matches.filter(r=>r.tab===k).length+")")).join(" "):"";
    const summary=tab==="history"?(q?list.length+" matches":shown.length+" completed this sprint"):"Showing "+Math.min(v.limits.main||10,shown.length)+" of "+shown.length;
    const pickable=list.filter(bulkEligible);
    for(const id of v.picks)if(!pickable.some(r=>r.key===id))v.picks.delete(id);
    const batch=can&&pickable.length?(v.selecting?ctl("cancel","Cancel")+(v.picks.size?ctl("batch","Move selected ("+v.picks.size+")"):""):ctl("select","Select")):"";
    return '<section class="wk-board work-unified" data-view="'+tab+'" data-feed="'+(busy?"loading":failed?"failed":"ready")+'">'+head+
      '<nav class="work-stages" aria-label="Work stages">'+tabs+'</nav><div class="work-controls">'+sources+tools+batch+'<small role="status">'+summary+'</small></div>'+
      notice+(v.undo?'<div class="work-alert">Issues moved '+ctl("undo","Undo")+ctl("dismiss","Dismiss")+'</div>':"")+
      (elsewhere?'<div class="work-alert">Also in '+elsewhere+'</div>':"")+
      (table(p,shown,v,"main")||(none&&(!q||!older)?'<p class="work-none">'+esc(none)+(!issues&&linked&&v.source==="issue"?' '+link(path(p.id,"issues"),"View all open issues"):"")+'</p>':""))+older+
      (tab==="history"?'<details class="work-older"><summary>Review records</summary>'+archive(p)+(githubDesk.repoOf(p)?.toLowerCase()==="maestro"?link("#"+p.id+"/issues/sprint","Version history"):"")+'</details>':"")+'</section>';
  }
  function newIssue(p){
    const ss=sprint(p),repo=githubDesk.repoOf(p);
    const choices=["Backlog","Next sprint",onHold(p)?{id:"Independent",name:"Start outside sprint"}:{id:"Current",name:ss.current?"Current":"Current (start sprint)"}];
    show("Add issue",field("title","Title","")+field("body","Description","",true,true)+select("when","Stage",choices,"Backlog")+
      small("Only the title and description will be published. Review them before sending."),"Review",async d=>{
        const change={op:"github_issue",action:"create",repository:repo,title:d.title.trim(),body:d.body,
          work_project:p.id,work_stage:d.when,work_sprint:ss.current||""};
        await leaderDesk.draft(p.lead,"Add issue · "+p.name+" · "+d.when,change);
      });
  }
  function confirmAction(title,text,submit,fn){
    show(title,'<div class="wk-confirm"><p>'+esc(text)+'</p></div>',submit,fn);
  }
  async function scheduleIssues(p,chosen,dest,v,version,owner){
    const ss=sprint(p),start=dest==="now"&&!ss.current;
    if(chosen.length>50)throw Error("Select up to 50 issues at once.");
    if(new Set(chosen.map(r=>r.i.page)).size!==1)throw Error("Select issues from a single group of 50.");
    const data={project:p.id,repository:p.repo,plan_version:version,page:chosen.length>1?chosen[0].i.page:0,
      when:dest==="now"?(start?"Start now":onHold(p)?"Independent":"Current sprint"):pending[dest],
      issues:chosen.map(r=>({number:r.n,updated:r.i.updated,assignment:r.x?.id||""}))};
    if(start){
      if(chosen.length>1)throw Error("Start the sprint with one issue, then add the others.");
      data.custom={task:chosen[0].title,room:"channel."+p.id+".general",route:{}};
    }
    if(owner!==undefined)data.work_owner=owner;
    const saved=await window.maestroNetwork.request("POST","operations/issues",data);
    v.undo=saved.token;v.undoVersion=saved.version;
    v.picks.clear();v.selecting=false;
    if(modal.open&&modal.querySelector(".wk-confirm"))modal.close();
    await refresh(true);
    toast(owner!==undefined?"Owner updated.":"Moved to "+stages[dest]+".");
  }
  async function listAction(act,key,p){
    const {v,tab:currentView,list}=listData(p),version=ops().plan_versions[p.id];
    if(act==="retry"){feed(p,true);return paint();}
    if(act==="create")return workforceOps.planForm(p,null,"Backlog");
    if(act==="issue")return newIssue(p);
    if(act==="more"){v.limits[key]=(v.limits[key]||10)+10;return paint();}
    if(act==="select"||act==="cancel"){v.selecting=act==="select";v.picks.clear();return paint();}
    if(act==="undo"||act==="dismiss"){
      if(act==="undo")await window.maestroNetwork.request("POST","operations/issues/undo",{project:p.id,token:v.undo});
      v.undo=null;await refresh(true);return paint();
    }
    const chosen=list.filter(r=>key?r.key===key:v.picks.has(r.key));
    if(!chosen.length)throw Error("Select work first.");
    const r=chosen[0],x=r.x,tab=r.tab;
    const save=data=>mutate(p,{...data,id:x.id,expected:x.state,expected_sprint:x.sprint},version);
    if(act==="close"||act==="reopen"){
      return leaderDesk.draft(p.lead,(act==="close"?"Close":"Reopen")+" issue #"+r.n,{op:"github_issue",action:act,number:String(r.n),updated:r.i.updated,repository:githubDesk.repoOf(p)});
    }
    if(act==="owner"){
      const agents=p.team.map(k=>A[k]).filter(a=>a?.enabled);
      return show("Assign owner",'<div class="wk-confirm">'+select("owner","Responsible agent",[{id:"none",name:"Unassigned"},...agents.map(({id,name})=>({id,name}))],ownerOf(x)||"none")+
        small(leader(p)+" still coordinates the assignment. This won’t interrupt a running task.")+'</div>',"Save",d=>x?save({action:"work_owner",owner:d.owner==="none"?"":d.owner}):scheduleIssues(p,[r],"backlog",v,version,d.owner==="none"?"":d.owner));
    }
    if(act==="complete")return confirmAction("Mark complete?","Record completion in Maestro. This does not verify delivery or automatically close a linked issue.","Mark complete",()=>save({action:"work_complete"}));
    const move=async dest=>{
      if(issueView(currentView)&&chosen.length>1)return scheduleIssues(p,chosen,dest,v,version);
      if(chosen.every(row=>row.x&&pending[row.tab])&&pending[dest]){
        await mutate(p,{action:"organize",stage:pending[tab],target:pending[dest],ids:chosen.map(row=>row.x.id)},version);
        v.picks.clear();v.selecting=false;paint();return;
      }
      if(chosen.every(row=>row.i?.state==="open")&&(!x||chosen.length>1))return scheduleIssues(p,chosen,dest,v,version);
      if(chosen.length>1)throw Error("Select issues or assignments separately for this move.");
      return save({action:tab==="now"?"work_defer":"move",when:dest==="now"?"Now":pending[dest]});
    };
    if(act==="batch"){
      const choices=Object.entries(stages).filter(([k])=>!chosen.some(row=>row.tab===k)&&k!=="history"&&(k!=="now"||chosen.every(row=>row.i?.state==="open")));
      return show("Move "+chosen.length+" items",'<div class="wk-confirm">'+select("dest","Destination",choices.map(([id,name])=>({id,name})),choices.at(-1)[0])+small("Moving to Current starts work immediately.")+'</div>',"Move",d=>move(d.dest));
    }
    const dest=act.slice(5);
    if(dest==="now")return confirmAction(onHold(p)?"Start outside the sprint?":sprint(p).current?"Add to Current?":"Start a sprint?",leader(p)+" will receive this item now. Other planned work stays in place.","Start now",()=>move(dest));
    if(tab==="now")return confirmAction("Move to "+stages[dest]+"?","Keep the work history and remove this item from the current sprint. If it is the last item, the sprint ends.","Move",()=>move(dest));
    return move(dest);
  }
  document.addEventListener("click",async e=>{
    const row=e.target.closest(".work-item");
    if(row&&!e.target.closest("details,a,button,input,summary")&&!window.getSelection()?.toString()){
      (row.querySelector("input")||row.querySelector("td a"))?.click();
      return;
    }
    const stateTab=e.target.closest(".work-unified [data-issue-state]");
    if(stateTab)return location.hash=path(route,stateTab.dataset.issueState);
    const b=e.target.closest(".work-unified [data-list-action],.work-unified [data-source]");
    if(!b||!P[route])return;
    const p=P[route],v=filters(p);
    if(b.dataset.source){v.source=b.dataset.source;v.picks.clear();v.limits={};return paint();}
    b.disabled=true;
    try{await listAction(b.dataset.listAction,b.dataset.key,p);}
    catch(error){toast(error.message);}
    finally{b.disabled=false;}
  });
  document.addEventListener("change",e=>{
    const key=e.target.dataset.workPick;
    if(!key)return;
    const v=filters(P[route]);
    if(e.target.checked)v.picks.add(key);else v.picks.delete(key);
    paint();
  });
  document.addEventListener("input",e=>{
    if(!e.target.matches(".work-unified [data-work-filter]"))return;
    const p=P[route],v=filters(p);
    searches.set(p.id,e.target.value);v.limits={};v.picks.clear();
    paint();
  });
  function invalidate(pid){
    if(P[pid])caches.delete(feedKey(P[pid]));
    else caches.clear();
  }

  async function mutate(p,data,version){
    const form=modal.querySelector(".wk-confirm");
    const result=await window.maestroNetwork.request("POST","operations",{...data,project:p.id,plan_version:version});
    await refresh(true);
    if(form?.isConnected&&modal.open)modal.close();
    return result;
  }
  function reviewSprint(p,list,version){
    const ss=sprint(p);
    if(!list.length||ss.current)return toast("Review the current sprint first.");
    const total=list.length===1?"one assignment":list.length+" assignments";
    const body='<div class="wk-confirm"><p>'+esc(leader(p))+' will receive '+total+'. The backlog stays put.</p><ol>'+
      list.map(x=>'<li>'+esc(objective(x))+(x.source_issue?small("GitHub #"+x.source_issue):"")+'</li>').join("")+'</ol>'+
      select("count","After this sprint",[{id:"1",name:"Stop and report"},{id:"2",name:"Continue for one more sprint"},{id:"-1",name:"Continue while work is planned"}],"1")+'</div>';
    show("Start sprint "+((ss.number||0)+1)+"?",body,"Start sprint",async d=>{
      await mutate(p,{action:"start",count:Number(d.count)},version);
      location.hash=path(p.id,"now");
    });
  }
  async function command(cmd,id,p){
    const tab=scope(),v=view(p,tab),list=rows(p,tab);
    const version=ops().plan_versions[p.id],x=tab==="queue"?plans(p).find(row=>row.id===id):list.find(row=>row.id===id),ss=sprint(p);
    if(cmd==="add")return workforceOps.planForm(p,null,"Backlog");
    if(cmd==="start")return reviewSprint(p,rows(p,"next"),version);
    if(cmd==="stop_assignment"||cmd==="resume_assignment"){
      const stop=cmd==="stop_assignment", label=stop?"Stop assignment":"Resume assignment";
      return confirmAction(label+"?",stop?"Stop this work and cancel its queued actions. Keep all evidence and changes.":"Allow new work without replaying cancelled actions.",label,async()=>{
        const result=await window.maestroNetwork.request("POST","projects/"+p.id+"/sprint",{command:cmd,assignment:id});
        await refresh(true);
        if(modal.open)modal.close();
        toast(result.stop_pending?"Waiting for the execution host to stop":result.state);
      });
    }
    if(cmd.startsWith("sprint-")){
      const command=cmd.slice(7);
      const submit={pause:"Pause sprint",stop:"Stop sprint",resume:"Resume sprint"}[command];
      const message={pause:"Let current replies finish and pause new work on this sprint.",stop:"Stop this sprint and cancel its follow-ups. Keep unfinished items and evidence. Independent work continues.",resume:"Continue this sprint with its saved work and evidence."}[command];
      return confirmAction(submit+"?",message,submit,async()=>{
        const result=await window.maestroNetwork.request("POST","projects/"+p.id+"/sprint",{command,sprint:id});
        await refresh(true);
        if(modal.open)modal.close();
        toast(result.stop_pending?"Sprint on hold. Some sessions could not confirm the stop.":"Sprint "+result.number+" · "+result.state);
      });
    }
    if(id&&!x)throw Error("This work moved. Reopen the list.");
    if(cmd==="resume"){
      return show("Resume assignment",'<div class="wk-confirm"><p>'+esc(titleOf(x))+'</p>'+small("Send the objective back to "+leader(p)+" in the project conversation.")+'</div>',"Resume",()=>mutate(p,{action:"extend",id},version));
    }
    if(!pending[tab])return;
    if(cmd==="revise"){
      return show("Edit planned work",'<div class="wk-confirm">'+field("task","Objective",objective(x),true)+small("This changes only the planned assignment. Original messages and GitHub issues stay unchanged.")+'</div>',"Save changes",async d=>{
        await mutate(p,{action:"revise",id,task:d.task},version);
        toast("Objective updated.");
      },{project:p.id});
    }
    if(cmd==="begin"){
      return show(onHold(p)?"Start outside the sprint?":ss.current?"Add to this sprint?":"Start one assignment?",'<div class="wk-confirm"><p>'+esc(x.task)+'</p>'+
        small("Send this work to "+leader(p)+" now. Other planned work stays in place.")+'</div>',"Start now",async()=>{
          await mutate(p,{action:"move",id,when:"Now"},version);
          location.hash=path(p.id,"now",id);
        });
    }
    if(cmd==="transfer"){
      const ids=[id];
      const dest=tab==="next"?"backlog":"next";
      if(!ids.length)return;
      await mutate(p,{action:"organize",stage:pending[tab],target:pending[dest],ids},version);
      v.picks.clear();v.selecting=false;
      if(location.hash.split("/")[2]===tab&&route===p.id){location.hash=path(p.id,tab);paint();}
      toast((ids.length===1?"Moved one item":"Moved "+ids.length+" items")+" to "+pending[dest].toLowerCase()+".");
      return;
    }
    if(["top","up","down"].includes(cmd)){
      const ids=list.map(x=>x.id),i=ids.indexOf(id);
      ids.splice(i,1);ids.splice(cmd==="top"?0:i+(cmd==="up"?-1:1),0,id);
      await mutate(p,{action:"organize",stage:pending[tab],target:pending[tab],ids},version);
      if(route===p.id&&scope()===tab)location.hash=url(x);
    }
  }
  document.addEventListener("click",async e=>{
    const b=e.target.closest("[data-work]");
    const project=P[route];
    if(!b||!project)return;
    b.disabled=true;
    try{await command(b.dataset.work,b.dataset.key,project);}
    catch(err){toast(err.message);}
    finally{b.disabled=false;}
  });
  function restore(){
    const el=$(".work-unified [data-work-filter]");
    if(el&&P[route]&&document.activeElement!==el)el.value=query(P[route]);
  }
  return {board,invalidate,filters,lifecycle,navigation,url,linkedIssue,objective,searchBox,restore};
})();
