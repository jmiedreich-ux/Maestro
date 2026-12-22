// Keep editing at the setting's owner. Only the agent preview combines layers.
window.maestroGuidance=(()=>{
  const api=(d,route="operations")=>window.maestroNetwork.request("POST",route,d);
  const inspect=d=>api(d,"operations/context"), writing=d=>api(d,"operations/writing");
  const op=()=>state.operations;
  const rule=k=>op().standards.rules[k]||{mode:"default",agent:true,project:true};
  const canEdit=(k,at)=>rule(k).mode==="tighten"||rule(k).mode==="default"&&rule(k)[at];
  const inherit=(k,p,defaultValues=op().leadership.choices[""]||{})=>
    (p&&canEdit(k,"agent")&&op().standards.agents[p.lead]?.[k])||defaultValues[k];
  const mission=m=>m?.error?'<p role="alert">'+esc(m.error)+'</p>':
    '<details class="mg-mission"><summary>'+esc(m.label)+'</summary><small>Included in every agent session and writing request. Only the Maestro development team can change it.</small>'+
    window.maestroSettings.prose(m.text)+'</details>';
  const btn=(op,title,cls="")=>'<button type="button" class="'+cls+'" data-mg="'+op+'">'+esc(title)+'</button>';
  const opt=(value,title,chosen)=>'<option value="'+esc(value)+'" '+(chosen===value?"selected":"")+'>'+esc(title)+'</option>';
  const friendly=(k,v)=>op().leadership.fields[k]?.choices[v]?.[0]??(Array.isArray(v)?v.join(", ")||"None":v===true?"On":v===false?"Off":v===0?"No limit":v==="none"?"Leader decides":v|| (k==="effort"?"Tool default":"Leader decides"));
  const describe=(k)=>op().leadership.fields[k]?.label||op().standards.labels[k];
  const format=(k,v)=>esc(String(friendly(k,v)));
  function preview(data,a,p){
    const values=data.standards.map(x=>'<div class="mg-effective"><div><b>'+esc(x.label)+'</b><small>'+
      esc(op().standards.modes[x.mode])+' · '+(op().leadership.fields[x.key]?"Leader instruction":"Work setting")+'</small></div><div>'+
      '<b>'+format(x.key,x.value)+'</b><small>From '+esc(x.owner)+'</small></div>'+
      x.conflicts.map(v=>'<p class="mg-warning">'+esc(v)+'</p>').join("")+'</div>').join("");
    const approved=data.guidance.map(r=>'<details class="ms-detail"><summary>'+esc(r.label+" · "+r.source)+'</summary>'+window.maestroSettings.prose(r.text)+'</details>').join("");
    return mission(data.mission)+'<details class="ms-detail mg-combined"><summary>Effective settings · Workspace → Agent → Project</summary>'+
      '<small>Required values stay fixed. A lower limit can only become stricter when marked Can tighten. Work limits apply to supported assignment tools. Written guidance is delivered as instructions.</small>'+
      values+'</details>'+approved+data.guidance_issues.map(q=>'<p class="mg-warning">'+esc(q)+'</p>').join("");
  }
  function attach(form,c,scope){
    const fields={instructions:"rules",notes:"notes",goal:"goal"};
    const file=c.page==="handbook"?"handbook":fields[c.page]?"project/"+c.p.id+"/"+fields[c.page]:
      c.page==="leader"?"file/"+c.p.lead+"/projects/"+c.p.id+"/Leader Rules.md":
      ["role","skills","memory"].includes(c.page)?"file/"+c.a.id+"/"+c.page[0].toUpperCase()+c.page.slice(1)+".md":
      scope.guide?"file/_settings/"+scope.guide+".md":"";
    if(!file)return;
    const bar=form.querySelector(".ms-paper-tools");
    bar.insertAdjacentHTML("beforeend",btn("classify","Classify saved text","link"));
    bar.querySelector('[data-mg="classify"]').onclick=()=>{
      if(form.querySelector("textarea").value!==form.querySelector("textarea").defaultValue){
        toast("Save your changes before classifying the text.");return;
      }
      requested=file;location.hash="settings/reviewmd";
    };
  }
  let requested="";
  function ownership(pane,c,ui){
    const o=op(),a=c.scope==="a"?c.a:null,defs=o.standards;
    const keys=[...Object.keys(o.leadership.fields).filter(()=>!a||a.role==="Leader"),...Object.keys(defs.labels)];
    const saved=a?defs.agents[a.id]||{}:{};
    const text=a?"Choose individual exceptions for "+a.name+". Clearing an exception restores the workspace value across projects.":
      "Required keeps a value fixed. Can tighten allows a stricter limit. For Default, check Agent or Project to allow exceptions at that level.";
    const blocks=keys.map(k=>{
      const r=rule(k),field=o.leadership.fields[k],base=field?o.leadership.choices[""]?.[k]:o.policies[""]?.[k]??o.defaults[k];
      const has=Object.hasOwn(saved,k),current=has?saved[k]:base;
      let controls="";
      if(!a){
        controls='<select aria-label="'+esc(describe(k))+' rule">'+Object.entries(defs.modes).filter(([v])=>v!=="tighten"||!field&&k!=="prefer_local").map(([v,l])=>opt(v,l,r.mode)).join("")+'</select>'+
          '<div class="mg-levels" '+(r.mode==="default"?"":"hidden")+'>'+["agent","project"].map(level=>
          '<label><input type="checkbox" value="'+level+'" '+(r[level]?"checked":"")+'>'+level[0].toUpperCase()+level.slice(1)+'</label>').join("")+'</div>';
      }else if(canEdit(k,"agent")){
        if(typeof base==="number")controls='<input type="number" min="0" step="1" value="'+Number(current)+'" aria-label="'+esc(describe(k))+'">';
        else if(k==="allowed"){
          const models=new Set(Object.values(a.control?.catalog||{}).flatMap(v=>Object.keys(v.models||{})));
          controls='<select aria-label="Temporary models" multiple>'+[...models].map(v=>opt(v,v,current.includes(v)?v:null)).join("")+'</select>';
        }else{
          const choices=field?["none",...Object.keys(field.choices)]:k==="effort"?["","minimal","low","medium","high","xhigh","max"]:[true,false];
          controls='<select aria-label="'+esc(describe(k))+'">'+choices.map(v=>opt(String(v),friendly(k,v),String(current|| (field?"none":current)))).join("")+'</select>';
        }
      }
      return '<div class="mg-rule" data-setting="'+esc(k)+'"><div><b>'+esc(describe(k))+'</b><small>Workspace · '+format(k,base)+'</small><small>'+
        (a?esc(defs.modes[r.mode])+(has?" · Saved "+format(k,current):" · Inherited"):field?"Given to Leaders":"Checked by Maestro")+'</small></div><div class="mg-fields">'+controls+
        (has?btn("clear","Clear","link"):"")+(controls?btn("save","Save"):"")+'</div></div>';
    }).join("");
    ui.output(pane,ui.intro(a?"Work preferences":"Standards",text,a?a.name:"Workspace")+
      (!a?mission(o.mission)+'<p class="mg-foot">Leadership choices guide how Leaders work. Maestro checks the work limits and temporary model choices when assigning tasks. Use Review guidance to classify written instructions.</p>':"")+
      '<section class="mg-rules">'+blocks+'</section><p role="status"></p>');
    pane.onchange=e=>{
      const box=e.target.closest(".mg-rule");
      if(!box)return;
      if(!a)box.querySelector(".mg-levels").hidden=box.querySelector("select").value!=="default";
      box.classList.add("mg-edited");pane.dirty=()=>!!pane.querySelector(".mg-edited");
    };
    let revision=o.revision;
    pane.onclick=async e=>{
      const button=e.target.closest("[data-mg]");if(!button)return;
      const box=button.closest(".mg-rule"),k=box.dataset.setting,inputs=box.querySelectorAll("input,select"),input=inputs[0];
      let data={key:k,version:revision};
      if(!a)Object.assign(data,{action:"inheritance",mode:input.value,allow_agent:inputs[1].checked,allow_project:inputs[2].checked});
      else{
        Object.assign(data,{action:"agent_override",agent:a.id,clear:button.dataset.mg==="clear"});
        if(!data.clear)data.value=input.multiple?Array.from(input.selectedOptions,v=>v.value):input.type==="number"?input.valueAsNumber:
          input.value==="true"?true:input.value==="false"?false:input.value;
      }
      button.disabled=true;
      try{
        const result=await api(data);revision=result.version;box.classList.remove("mg-edited");
        if(a)box.querySelectorAll("small")[1].textContent=data.clear?"Inherited":"Saved · "+friendly(k,data.value);
        pane.signature=null;await refresh(true);toast("Setting saved");
      }catch(err){toast(err.message);}finally{button.disabled=false;}
    };
  }

  async function library(pane,c,ui){
    pane.innerHTML=ui.intro("Review guidance","Classify a sentence, paragraph or section. Suggestions stay private until you approve them.","Workspace")+
      mission(op().mission)+'<p role="status">Reading saved documents…</p><section class="mg-inventory"></section>';
    const status=pane.querySelector('[role="status"]'),body=pane.querySelector(".mg-inventory");
    let doc,entries=[],batch=0,working=false,pending=false;
    const by=id=>body.querySelector('[data-mg="'+id+'"]');
    const labels=["Required","Recommended","Reference"];
    pane.dirty=()=>pending||working;
    async function index(){
      status.textContent="Reading saved documents…";
      const data=await inspect({view:"inventory"});
      if(!pane.isConnected)return;
      const files=data.files;
      const count=k=>files.filter(d=>d.status===k).length;
      status.textContent=files.length+" documents · "+count("Reviewed")+" reviewed · "+files.filter(x=>x.duplicate).length+
        " duplicates · "+count("Unavailable")+" unavailable · "+count("Generated")+" generated · "+count("Empty")+" empty";
      if(requested){
        const file=files.find(x=>x.id===requested);requested="";
        if(file&&!file.error)return load(file.id);
      }
      body.innerHTML='<div class="mg-filter"><input type="search" placeholder="Find a document or project" aria-label="Find a document">'+
        '<select aria-label="Review status">'+["All","Unreviewed","In progress","Changed","Reviewed","Distinct contents","Duplicates","Unavailable","Generated","Empty"].map(v=>opt(v,v,"All")).join("")+'</select></div><div class="mg-files"></div>';
      const search=body.querySelector("input"),filter=body.querySelector("select");
      const list=body.querySelector(".mg-files");
      let limit=60;
      function render(){
        const items=files.filter(d=>[d.name,P[d.project]?.name,A[d.agent]?.name].join(" ").toLowerCase().includes(search.value.toLowerCase())&&
          (filter.value==="All"||(filter.value==="Distinct contents"?d.version&&!d.duplicate&&d.status!=="Empty":filter.value==="Duplicates"?d.duplicate:d.status===filter.value)));
        list.innerHTML=items.slice(0,limit).map(d=>'<button type="button" data-file="'+esc(d.id)+'" '+(d.error?'disabled':'')+'><span>'+
          esc(d.name)+'<small>'+esc(d.error||[A[d.agent]?.name||state.specialists?.find(a=>a.id===d.agent)?.name,P[d.project]?.name].filter(Boolean).join(" · ")||"Workspace")+
          (d.duplicate?" · Duplicate of "+esc(d.duplicate):"")+'</small></span><small>'+esc(d.status)+'</small></button>').join("")||
          '<p>No matching documents.</p>';
        if(items.length>limit)list.insertAdjacentHTML("beforeend",btn("more","Show more · "+(items.length-limit)+" remaining","link"));
        if(by("more"))by("more").onclick=()=>{limit+=60;render();};
      }
      filter.onchange=search.oninput=()=>{limit=60;render();};
      list.onclick=e=>{const f=e.target.closest("[data-file]");if(f)load(f.dataset.file).catch(err=>status.textContent=err.message);};
      render();
    }
    const selected=()=>entries.filter(x=>x.selected);
    function render(){
      body.innerHTML='<div class="mg-tools">'+btn("back","← Documents","link")+'<strong>'+esc(doc.name)+'</strong></div>'+
        (doc.suggestions?'<p class="mg-foot">Suggestions from '+esc(doc.suggestions.model)+'. Only selected passages you approve will take effect in this document.'+
          (doc.suggestions.shared?" Matching copies share suggestions. Check that they fit this owner and project.":"")+'</p>':"")+
        '<p class="mg-foot">Required applies to everyone in scope. Recommended is a default. Reference provides background. Select text within a passage to separate one instruction.</p>'+
        '<div class="mg-tools mg-top">'+btn("all","Select all")+btn("ask","Help with AI")+btn("approve","Approve selected","primary")+
        btn("reject","Reject")+btn("defer","Defer")+'<span aria-live="polite"></span></div>'+
        '<div class="mg-approval" role="status"></div>'+
        entries.map((r,i)=>'<article class="mg-passage" data-i="'+i+'"><div><label><input type="checkbox" '+(r.selected?'checked':'')+'>Passage '+(i+1)+'</label>'+
        (r.section?btn("section","Select section","link"):"")+
        '<select aria-label="Classification for passage '+(i+1)+'">'+opt("","Choose label",r.label)+labels.map(v=>opt(v,v,r.label)).join("")+'</select></div>'+
        '<pre tabindex="0">'+esc(r.text)+'</pre><div><small>'+esc(r.saved||"Unreviewed")+'</small>'+btn("cut","Separate selection","link")+'</div>'+
        (r.reason?'<p>'+esc(r.reason)+'</p>':"")+(r.issue?'<p class="mg-warning">'+esc(r.issue)+'</p>':"")+'</article>').join("");
      function update(){body.querySelector(".mg-top span").textContent=selected().length+" selected";}
      const note=body.querySelector(".mg-approval");
      by("back").onclick=async()=>{if(working||pending&&!confirm("Discard these unsaved choices?"))return;pending=false;await index();};
      by("all").onclick=()=>{const pick=selected().length!==entries.length;entries.forEach(x=>x.selected=pick);render();};
      body.querySelectorAll("[data-i]").forEach(box=>{
        const i=Number(box.dataset.i),r=entries[i],check=box.querySelector("input");
        check.onchange=()=>{r.selected=check.checked;update();};
        box.querySelector("select").onchange=e=>{pending=true;r.changed=true;r.label=e.target.value;r.selected=check.checked=true;update();};
        const sect=box.querySelector('[data-mg="section"]');
        if(sect)sect.onclick=()=>{
          let first=i;while(first>0&&entries[first-1].section===r.section&&!entries[first].text.trimStart().startsWith("#"))first--;
          for(let j=first;j<entries.length&&entries[j].section===r.section;j++){if(j>first&&entries[j].text.trimStart().startsWith("#"))break;entries[j].selected=true;}
          render();
        };
        const cut=box.querySelector('[data-mg="cut"]');
        cut.onmousedown=e=>e.preventDefault();
        cut.onclick=()=>{
          const selection=getSelection(),pre=box.querySelector("pre");
          if(!selection.rangeCount||selection.isCollapsed||!pre.contains(selection.anchorNode)||!pre.contains(selection.focusNode)){
            note.textContent="Highlight part of this passage first.";return;
          }
          const range=selection.getRangeAt(0),a=Array.from(r.text.slice(0,range.startOffset)).length,
                b=Array.from(r.text.slice(0,range.endOffset)).length;
          const parts=[[0,a],[a,b],[b,Array.from(r.text).length]].map(([begin,end])=>({
            start:r.start+begin,end:r.start+end,section:r.section,selected:begin===a&&end===b,
            text:Array.from(r.text).slice(begin,end).join(""),label:r.label
          })).filter(x=>x.text.trim());
          entries.splice(i,1,...parts);pending=true;render();
        };
      });
      by("ask").onclick=async()=>{
        if(!selected().length){note.textContent="Select the passages you want reviewed.";return;}
        const picks=selected(),version=doc.version;
        const scope={project:doc.project,agent:doc.agent,guide:"classification",field:"classification"};
        try{
          working=true;
          body.querySelectorAll("button,input,select").forEach(b=>b.disabled=true);
          const context=await writing({action:"context",scope});
          if(context.mission.digest!==doc.mission)throw Error("The mission changed. Reopen this document.");
          const groups=[];
          for(const entry of picks){
            if(entry.text.length>12000)throw Error("Separate this long passage into shorter instructions first.");
            if(!groups.length||groups.at(-1).length>=12||groups.at(-1).reduce((a,b)=>a+b.text.length,0)+entry.text.length>10500)groups.push([]);
            groups.at(-1).push(entry);
          }
          for(const group of groups){
            if(!pane.isConnected||doc.version!==version)break;
            const cloud=context.helper.cloud,consent=cloud&&confirm("Send "+group.length+" selected passages of "+doc.name+" and Maestro’s mission to "+context.helper.model+" for this request? Usage may be billed.");
            if(cloud&&!consent)break;
            note.textContent="Reviewing "+(groups.indexOf(group)+1)+" of "+groups.length+" with "+context.helper.model+"…";
            const job=await writing({action:"start",mode:"classify",request:"Suggest a classification for each passage. State any uncertainty or conflict.",
               label:doc.name.slice(0,250),scope,passages:group.map(v=>v.text),version:context.version,consent,include:cloud?[]:context.sources.map(s=>s.id)});
            let reply;
            do{
              await new Promise(resolve=>setTimeout(resolve,650));
              if(!pane.isConnected){await writing({action:"cancel",id:job.id});return;}
              reply=await writing({action:"read",id:job.id});
            }while(reply.state!=="ready");
            for(const c of reply.classifications)Object.assign(group[c.index],{label:c.label,reason:c.reason,issue:[c.conflict,c.uncertainty,...reply.conflicts.map(v=>v.explanation)].filter(Boolean).join(" ")});
            pending=true;
          }
          note.textContent="Review the labels before approving. No instructions have changed.";
        }catch(err){note.textContent=err.message;}
        finally{working=false;const msg=note.textContent;render();body.querySelector(".mg-approval").textContent=msg;}
      };
      for(const action of ["approve","reject","defer"])by(action).onclick=async()=>{
        const choices=selected();
        if(!choices.length||action==="approve"&&choices.some(x=>!x.label)){
          note.textContent="Select passages and choose a label for each approval.";return;
        }
        working=true;
        body.querySelectorAll("button,input,select").forEach(b=>b.disabled=true);
        try{
          const result=await api({action:"classify",source:doc.id,hash:doc.version,mission:doc.mission,version:doc.revision,
            items:choices.map(v=>({start:v.start,end:v.end,text:v.text,label:v.label||"Reference",decision:action}))});
          doc.revision=result.version;
          for(const entry of choices)Object.assign(entry,{selected:false,changed:false,saved:({approve:"Approved",reject:"Rejected",defer:"Deferred"})[action],reason:"",issue:""});
          pending=entries.some(x=>x.reason||x.changed);render();
          body.querySelector(".mg-approval").textContent=choices.length+(choices.length===1?" decision":" decisions")+" saved. Original text unchanged.";
        }catch(err){note.textContent=err.message;}
        finally{working=false;body.querySelectorAll("button,input,select").forEach(b=>b.disabled=false);}
      };
      update();
    }
    async function load(key){
      const n=++batch;
      const info=await inspect({view:"passages",source:key});
      if(n!==batch||!pane.isConnected)return;
      doc=info;
      status.textContent=[P[doc.project]?.name, A[doc.agent]?.name||state.specialists?.find(x=>x.id===doc.agent)?.name].filter(Boolean).join(" · ")||"Workspace";
      const chars=Array.from(doc.text);
      entries=doc.passages.flatMap((r,index)=>{
        const edges=[r.start,...new Set(doc.rows.flatMap(v=>[v.start,v.end]).filter(k=>k>r.start&&k<r.end).sort((a,b)=>a-b)),r.end];
        return edges.slice(1).map((end,i)=>{
          const start=edges[i],prior=doc.rows.find(x=>x.start<=start&&x.end>=end);
          const proposal=!prior&&start===r.start&&end===r.end&&doc.suggestions?.rows[index];
          return {...r,start,end,text:chars.slice(start,end).join(""),selected:false,label:prior?.label||proposal?.label||"",
            issue:proposal?.issue||"",
            saved:prior?({approve:"Approved",reject:"Rejected",defer:"Deferred"})[prior.decision]:""};
        }).filter(x=>x.text.trim());
      });
      render();pane.scrollTop=0;
    }
    await index();
  }
  return {rule,inherit,canEdit,mission,preview,attach,open:(pane,c,ui)=>c.page==="reviewmd"?library(pane,c,ui):ownership(pane,c,ui)};
})();
