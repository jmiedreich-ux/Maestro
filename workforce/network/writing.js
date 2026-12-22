// Show the owner exactly which references can accompany a draft.
// The caller's form owns the draft, existing validation and final save.
window.maestroWriting=(()=>{
  const fields={skills:600,memory:8000,rules:4000,goal:4000,notes:8000,objective:6000,task:5000,text:6000};
  const contextual=/assignment|work|lesson|decision|milestone|plan issue|conversation|instructions|project|handbook|skill|context|agent|component|developer/i;
  function scopeFor(dialog,area,editor,target){
    const guide=editor?.dataset.guide||"",field=area.name;
    const read=k=>dialog.querySelector('[name="'+k+'"]')?.value||"";
    const agent=guide.startsWith("role.")?guide.slice(5):target.agent||"";
    const project=guide.startsWith("project.")?guide.slice(8):target.project||read("project");
    const scope={guide,agent,project,field};
    if(target.editingProject){
      scope.editingProject=true;
      scope.brief=Object.fromEntries(["goal","rules","notes"].filter(k=>k!==field).map(k=>[k,read(k)]));
      if(!project)scope.agent=read("lead");
    }
    if(target.profile||target.role)scope.role=target.role||read("role");
    if(target.profile&&field==="memory")scope.skills=read("skills");
    const selected=dialog.querySelectorAll('[name="projects"]:checked');
    if(selected.length===1&&!scope.project)scope.project=selected[0].value;
    return scope;
  }
  function attach(dialog,target={}){
    const title=dialog.querySelector("h2")?.textContent||"";
    for(const area of dialog.querySelectorAll('textarea:not([readonly]),input[name="skills"]')){
      const key=area.name,editor=area.closest(".pf-editor");
      if(!editor&&!Object.hasOwn(fields,key))continue;
      if(!editor&&["text","task","objective"].includes(key)&&!contextual.test(title))continue;
      if(!editor&&/test skills|code & fidelity review|upload|evidence|correct record/i.test(title))continue;
      const label=area.closest("label");
      if(!editor&&!label)continue;
      const caption=editor?title:label.firstChild.textContent.trim();
      const limit=area.maxLength>0?area.maxLength:key==="memory"&&/standing/i.test(caption)?2000:
        key==="notes"&&/component/i.test(title)?1600:fields[key];
      const bar=document.createElement("div");
      bar.className="mw-tools";
      bar.innerHTML='<button type="button" class="link mw-start"><span aria-hidden="true">✦</span> Help with AI</button>'+
        '<button type="button" class="link mw-undo" hidden>Undo suggestion</button>';
      const start=bar.firstChild,undo=bar.lastChild;
      start.setAttribute("aria-label","Help with AI · "+caption);
      if(editor)editor.querySelector(".pf-bar").append(bar);
      else label.after(bar);
      let previous=null;
      area.addEventListener("input",()=>{if(previous&&area.value!==previous.after){previous=null;undo.hidden=true;}});
      const update=(text,a,b)=>{
        area.value=text;
        area.dispatchEvent(new Event("input",{bubbles:true}));
        if(!area.hidden){area.focus({preventScroll:true});area.setSelectionRange(a,b);}
      };
      undo.onclick=()=>{
        if(!previous||previous.after!==area.value)return;
        const {original,a,b}=previous;
        previous=null;undo.hidden=true;
        update(original,a,b);
      };
      start.onclick=()=>openHelper(area,caption,limit,editor,scopeFor(dialog,area,editor,target),(text,original,a,b)=>{
        const after=original.slice(0,a)+text+original.slice(b);
        update(after,a,a+text.length);
        previous={original,a,b,after};
        undo.hidden=false;
      });
    }
  }
  function inline(area,label,limit,scope,write){
    const form=area.form,tools=form.querySelector(".ms-ai-bar");
    tools.innerHTML='<button type="button" class="link" data-undo hidden>Undo suggestion</button>'+
      '<button type="button" class="link" data-help>✦ Help with AI</button>';
    const undo=tools.querySelector("[data-undo]");
    let previous;
    const update=(text,a,b)=>{
      write();area.value=text;area.dispatchEvent(new Event("input",{bubbles:true}));
      area.focus({preventScroll:true});area.setSelectionRange(a,b);
    };
    area.addEventListener("input",()=>{undo.hidden=!previous||previous.after!==area.value;});
    undo.onclick=()=>{
      if(!previous||previous.after!==area.value)return;
      const {original,a,b}=previous;previous=null;update(original,a,b);
    };
    tools.querySelector("[data-help]").onclick=()=>{
      if(area.hidden){write();area.setSelectionRange(0,0);}
      openHelper(area,label,limit,form,scope,(text,original,a,b)=>{
        const after=original.slice(0,a)+text+original.slice(b);
        previous={original,a,b,after};update(after,a,a+text.length);
      });
    };
  }
  function dockFor(el){
    return el.closest(".ms-writing")?.querySelector(".ms-dock")||el.closest("#modal.ms-compose")?.querySelector(".ms-dock");
  }
  function openHelper(area,label,limit,editor,scope,apply){
    const original=area.value;
    let a=area.selectionStart,b=area.selectionEnd;
    if(a===b){a=0;b=original.length;}
    const config=["System","Source check"].includes(editor?.dataset.guide);
    if(config){
      const fence=String.fromCharCode(96).repeat(3);
      const first=original.indexOf(fence),last=original.lastIndexOf(fence);
      if(first===-1||last===first)return toast("Use the settings controls to edit this configuration.");
      if(a===0&&b===original.length)b=first;
      if(b>first&&a<last+3)return toast("Select text outside the settings block.");
    }
    const raw=original.slice(a,b);
    if(raw.trim()){
      a+=raw.length-raw.trimStart().length;
      b-=raw.length-raw.trimEnd().length;
    }
    const source=original.slice(a,b),selection=a>0||b<original.length;
    const room=limit-(original.length-source.length);
    const dock=dockFor(area);
    showHelp({source,scope,room,label,config,selection,dock,markdown:!!editor,line:area.tagName==="INPUT",
      current:()=>area.isConnected&&area.value===original&&(dock||modal.open),
      accept:text=>apply(text,original,a,b)});
  }
  function leadership(form,values,resolve,populate,project){
    const describe=obj=>resolve(obj).map(v=>v.f.label+" · "+v.label+" · "+v.from+
      (v.instruction?"\n"+v.instruction:"")).join("\n\n");
    const source=describe(values);
    const drafts=new Map();
    const dock=dockFor(form),snapshot=JSON.stringify(Array.from(new FormData(form)));
    // Keep inherited choices absent unless the owner selects an explicit exception.
    function tune(changes,key,box,onSelect){
      const prior=drafts.get(key);
      if(!changes&&!prior){box.replaceChildren();return "";}
      const proposed=changes?{...(prior?.chosen||values),...changes}:prior.proposed;
      const chosen=changes?{...proposed}:{...prior.chosen};
      drafts.set(key,{proposed,chosen});
      const before=new Map(resolve(values).map(v=>[v.id,v]));
      const rows=resolve(proposed).filter(v=>values[v.id]!==proposed[v.id]);
      box.innerHTML=rows.map(v=>{
        const old=before.get(v.id);
        return '<label><input type="checkbox" value="'+esc(v.id)+'" '+(chosen[v.id]===proposed[v.id]?"checked":"")+'>'+
          '<span><strong>'+esc(v.f.label)+'</strong><small>'+esc(old.label+" · "+old.from+" → "+v.label+" · "+v.from)+'</small>'+
          esc(v.instruction)+'</span></label>';
      }).join("");
      box.onchange=e=>{
        const id=e.target.value;
        if(e.target.checked)chosen[id]=proposed[id];
        else if(Object.hasOwn(values,id))chosen[id]=values[id];
        else delete chosen[id];
        onSelect(describe(chosen));
      };
      return rows.length?describe(chosen):"";
    }
    showHelp({scope:{project,guide:"leadership"},label:"Leadership preferences",source,room:32000,dock,tune,
      current:()=>form.isConnected&&snapshot===JSON.stringify(Array.from(new FormData(form))),
      accept:(_,key)=>{
        const applied=drafts.get(key)?.chosen;
        if(!applied)return;
        populate(applied);
        const undo=document.createElement("button");
        undo.type="button";undo.className="link";undo.textContent="Undo suggestion";undo.dataset.undo="";
        form.querySelector("[data-undo]")?.remove();
        form.querySelector(".ms-options")?.append(undo);
        const at=JSON.stringify(Array.from(new FormData(form)));
        undo.onclick=()=>{if(at===JSON.stringify(Array.from(new FormData(form))))populate(values);undo.remove();};
        form.addEventListener("change",()=>undo.remove(),{once:true});
      }});
  }
  function showHelp({label,scope,source,room,selection,config,line,markdown,current,accept,tune,dock}){
    const old=dock?.querySelector("dialog[open]");
    if(old&&!window.maestroSettings.dismissDialog(old))return;
    const dialog=document.createElement("dialog");
    dialog.id="mw-help";
    dialog.setAttribute("aria-labelledby","mw-title");
    dialog.innerHTML='<div class="mw-head"><div><h2 id="mw-title">Help with AI</h2><small>'+esc(label)+
      (config?" · Prose only. Settings stay unchanged.":selection?" · Selected text":"")+'</small></div>'+
      '<button type="button" class="link" data-close aria-label="Close writing help">'+ico("x")+'</button></div>'+
      '<div class="mw-scroll"><div class="mw-context"><div class="mw-scope"><span data-scope></span>'+
      '<select aria-label="Project context" data-project hidden></select><button type="button" class="link" data-refresh aria-label="Refresh sources" title="Refresh sources">'+ico("refresh-cw")+'</button></div>'+
      '<details class="mw-sources"><summary>Loading sources…</summary><div class="mw-list"></div></details></div>'+
      '<label>What would you like to change?<textarea id="mw-request" rows="3" maxlength="2500" placeholder="Describe the result you want, or paste rough notes."></textarea></label>'+
      '<p class="mw-privacy"></p><label class="mw-consent" hidden><input type="checkbox"> <span></span></label>'+
      '<div class="mw-commands"><button type="button" class="link" data-short>Make clearer</button>'+
      '<button type="button" class="link" data-review>Check for conflicts</button>'+
      '<button type="button" class="primary" data-generate>Suggest wording</button></div>'+
      '<div class="mw-flags" aria-live="polite"></div>'+
      '<div class="mw-message" role="status" aria-live="polite"></div>'+
      '<div class="mw-compare"><div><h3>Original</h3><pre></pre></div><div><h3>Suggestion</h3>'+
      '<textarea id="mw-result" aria-label="Suggested wording" placeholder="Review and edit the suggestion here." disabled></textarea></div></div>'+
      '<small class="mw-limit"></small></div>'+
      '<div class="mw-bottom"><button type="button" data-close>Cancel</button><button type="button" class="primary" data-apply disabled>Use in draft</button></div>';
    if(dock){
      dock.hidden=false;dialog.className="mw-inline";
      dock.replaceChildren(dialog);
      dialog.querySelector("[data-apply]").textContent="Accept edit";
      dialog.querySelector(".mw-bottom [data-close]").textContent="Dismiss";
    }else document.body.append(dialog);
    const get=sel=>dialog.querySelector(sel);
    const request=get("#mw-request"),result=get("#mw-result"),message=get(".mw-message");
    const use=get("[data-apply]"),generate=get("[data-generate]");
    get("pre").textContent=source||"This field is empty.";
    if(tune){
      get("[data-short]").hidden=true;
      result.hidden=true;result.readOnly=true;
      result.insertAdjacentHTML("afterend",'<div class="mw-choices"></div>');
      use.textContent="Accept selected";
      result.setAttribute("aria-label","Suggested preferences");
      request.placeholder="Describe how you want your Leader to handle the work.";
    }
    let busy=false,id="",review="",context=null,loadNumber=0;
    // A shared guide can be checked against multiple projects in one editing session.
    // Requests, suggestions and exclusions stay in the dialog that owns them.
    const drafts=new Map(),selections=new Map();
    const projectKey=()=>scope.project||"";
    const requestHint=request.placeholder;
    let editedResult=false;
    const hasEdits=()=>!!request.value.trim()||editedResult;
    const dirty=()=>hasEdits()||Array.from(drafts.values()).some(d=>d.dirty);
    window.maestroSettings.watchDialog(dialog,dirty);
    const project=get("[data-project]"),sources=get(".mw-list"),flags=get(".mw-flags");
    const cloud=get(".mw-consent"),consent=cloud.querySelector("input");
    const projects=vals(P).filter(p=>p.status!=="archived"&&(!A[scope.agent]||p.team.includes(scope.agent)));
    if(!scope.project&&!scope.editingProject&&projects.length){
      project.hidden=false;
      project.innerHTML='<option value="">Workspace only</option>'+projects.map(p=>'<option value="'+esc(p.id)+'">'+esc(p.name)+'</option>').join("");
    }
    const call=data=>window.maestroNetwork.request("POST","operations/writing",data);
    // The server renumbers references as documents and decisions change. Reuse
    // a choice only for an identical passage. New material starts unchecked.
    const passage=s=>JSON.stringify([s.label,s.text,s.excerpt]);
    function remember(){
      if(!context)return;
      const selected=new Set(included());
      selections.set(projectKey(),new Set(context.sources.filter(s=>selected.has(s.id)).map(passage)));
    }
    const included=()=>Array.from(sources.querySelectorAll("input:checked"),el=>el.value);
    function count(){
      if(!context)return;
      const n=included().length,total=context.sources.length;
      get(".mw-sources summary").textContent="Sources · "+n+" of "+total+" selected"+
        (context.omitted?" · "+context.omitted+" more omitted":"");
      const toggle=get("[data-toggle-sources]");
      if(toggle)toggle.textContent=n?"Clear all":"Select all";
    }
    function resetReview(){
      review="";flags.replaceChildren();message.replaceChildren();consent.checked=false;
    }
    async function loadContext(){
      const serial=++loadNumber;
      resetReview();context=null;cloud.hidden=true;sources.replaceChildren();
      get("[data-scope]").textContent="Checking guidance…";
      get(".mw-sources summary").textContent="Loading sources…";
      get(".mw-privacy").textContent="";
      check();
      try{
        const data=await call({action:"context",scope});
        if(serial!==loadNumber||!dialog.open)return;
        context=data;
        const {helper}=data;
        get("[data-scope]").textContent=[project.hidden&&data.project,data.agent].filter(Boolean).join(" · ")||"Writing context";
        sources.innerHTML=window.maestroGuidance.mission(data.mission)+'<div class="mw-source-tools"><p>The mission always applies. Choose any additional sources below.</p>'+
          '<button type="button" class="link" data-toggle-sources></button></div>'+
          data.sources.map(s=>'<div class="mw-ref"><input type="checkbox" '+(!selections.has(projectKey())||selections.get(projectKey()).has(passage(s))?"checked ":"")+'value="'+esc(s.id)+'" aria-label="Include '+esc(s.label)+'">'+
            '<details><summary>'+esc(s.label)+(s.excerpt?' · Excerpt':'')+'</summary><pre>'+esc(s.text)+'</pre></details></div>').join("");
        get("[data-toggle-sources]").onclick=()=>{
          const select=!included().length;
          sources.querySelectorAll("input").forEach(box=>box.checked=select);
          sources.onchange();
        };
        count();remember();
        get(".mw-privacy").textContent=[helper.model,helper.effort,helper.cloud?"Cloud":"Local on the AI Box"].filter(Boolean).join(" · ")+" · You decide what to save.";
        cloud.hidden=!helper.cloud;
        cloud.querySelector("span").textContent="Send my request, draft, previous feedback and selected sources to "+helper.model.split(" / ")[0]+" for this request. Usage may be billed.";
      }catch(e){
        if(serial!==loadNumber)return;
        get("[data-scope]").textContent="Sources unavailable";
        get(".mw-sources summary").textContent="Refresh sources to try again";
        message.textContent=e.message;
      }finally{check();}
    }
    function readable(text){
      // Keep the model's identifiers out of explanations. Leave the owner's draft untouched.
      const names=new Map(context.sources.map(s=>[s.id,s.label]));
      return text.replace(/\s+\((S\d+)\)/g,(all,id)=>names.has(id)?"":all)
        .replace(/\bS\d+\b/g,id=>names.get(id)||id);
    }
    function showFlags(items){
      get(".mw-sources").open=false;
      flags.replaceChildren();
      if(!items.length){
        flags.textContent=included().length?"No conflicts flagged in the selected sources.":"No conflicts flagged against the mission.";
        return;
      }
      const title=document.createElement("strong");
      title.textContent=items.length===1?"Possible conflict":items.length+" possible conflicts";
      flags.append(title);
      for(const item of items){
        const ref=item.source==="mission"?context.mission:context.sources.find(s=>s.id===item.source);
        const section=document.createElement("section");
        section.innerHTML='<b>'+esc(item.label)+'</b><p>'+esc(readable(item.explanation))+'</p>'+
          (item.passage?'<details open><summary>Draft or request</summary><pre>'+esc(item.passage)+'</pre></details>':"")+
          (ref?'<details><summary>Read source</summary><pre>'+esc(item.quote||ref.text)+'</pre></details>':"");
        if(ref){
          const jump=document.createElement("button");
          jump.type="button";jump.className="link";jump.textContent="Find in sources";
          jump.onclick=()=>{
            const box=Array.from(sources.querySelectorAll("input")).find(el=>el.value===ref.id);
            if(ref.id==="mission"){
              get(".mw-sources").open=true;const el=sources.querySelector(".mg-mission");el.open=true;
              el.querySelector("summary").focus();return;
            }
            if(!box)return;
            get(".mw-sources").open=true;
            const passage=box.parentElement.querySelector("details");
            passage.open=true;passage.querySelector("summary").focus();
          };
          section.append(jump);
        }
        flags.append(section);
      }
    }
    project.onchange=()=>{
      if(busy||project.value===projectKey())return;
      drafts.set(projectKey(),{request:request.value,result:result.value,editedResult,dirty:hasEdits()});
      scope={...scope,project:project.value};
      const saved=drafts.get(projectKey());
      drafts.delete(projectKey());
      request.value=saved?.request||"";
      request.placeholder=requestHint;
      result.value=tune?tuned():saved?.result||"";
      result.disabled=!result.value;
      editedResult=!!saved?.editedResult;
      result.scrollTop=0;
      loadContext();
    };
    sources.onchange=()=>{count();remember();resetReview();check();};
    get("[data-refresh]").onclick=loadContext;
    consent.onchange=()=>check();
    function tuned(changes){
      return tune(changes,projectKey(),get(".mw-choices"),value=>{
        result.value=value;editedResult=true;resetReview();check();
      });
    }
    function check(){
      const value=result.value,tooLong=value.length>room;
      const invalid=config&&value.includes(String.fromCharCode(96).repeat(3));
      if(dock)dialog.querySelector(".mw-compare").hidden=!value&&!editedResult;
      use.disabled=busy||!context||!value.trim()||value===source||tooLong||invalid;
      get(".mw-limit").textContent=tooLong?"Shorten by "+(value.length-room)+" characters to fit this field.":
        invalid?"Keep configuration blocks outside the suggestion.":value?(dock?"Accept changes only the draft. Save separately.":"Use in draft returns to the editor. Save there when ready."):"";
      generate.textContent=busy?"Working…":tune?(value?"Refine settings":"Suggest settings"):value?"Refine suggestion":"Suggest wording";
      const blocked=busy||!context||(context.helper.cloud&&!consent.checked);
      dialog.querySelectorAll(".mw-commands button").forEach(b=>b.disabled=blocked);
      dialog.querySelectorAll(".mw-context input,.mw-context button,.mw-context select,.mw-consent input,.mw-choices input").forEach(b=>b.disabled=busy);
      get("[data-review]").disabled=blocked||!(value||source||request.value).trim();
      get("[data-short]").disabled=blocked||!(value||source).trim();
      request.disabled=busy;
      result.disabled=busy||(!value&&result.disabled);
    }
    async function ask(mode,direction){
      if(busy||!context||(context.helper.cloud&&!consent.checked))return;
      if(!direction.trim()){message.textContent="Describe the outcome you want first.";request.focus();return;}
      if(room<=0){message.textContent="Select more text, or shorten the current field first.";return;}
      busy=true;check();
      flags.replaceChildren();
      message.textContent="Reviewing with "+context.helper.model+"…";
      const text=result.value||source;
      try{
        const job=await call({action:"start",mode,label:label.slice(0,250),text,limit:room,
          line,markdown,selection,request:direction,review,scope,include:included(),
          version:context.version,consent:consent.checked});
        id=job.id;
        if(!dialog.open){await call({action:"cancel",id});return;}
        while(dialog.open){
          await new Promise(resolve=>setTimeout(resolve,550));
          if(!dialog.open)return;
          const reply=await call({action:"read",id});
          if(reply.state!=="ready")continue;
          id="";
          if(!dialog.open)return;
          review=reply.note||"";
          showFlags(reply.conflicts||[]);
          if(tune&&Object.keys(reply.changes||{}).length){
            reply.draft=tuned(reply.changes);
            if(!reply.draft)result.value="";
          }
          if(review)message.innerHTML=window.maestroSettings.prose(readable(review));
          else message.textContent=reply.draft&&reply.draft!==text?"Review the suggestion below.":"No change suggested.";
          if(mode==="review")message.insertAdjacentHTML("afterbegin","<small>Review only · Your draft is unchanged</small>");
          const panel=get(".mw-scroll"),bounds=panel.getBoundingClientRect();
          if(message.getBoundingClientRect().bottom>bounds.bottom){
            panel.scrollTop+=flags.getBoundingClientRect().top-bounds.top-12;
          }
          if(reply.draft){
            result.value=reply.draft;result.disabled=false;editedResult=false;
            result.scrollTop=0;
          }
          request.value="";
          request.placeholder=reply.draft?"Ask for a change to this suggestion.":"Add details or ask for revised wording.";
          break;
        }
      }catch(e){if(dialog.open)message.textContent=e.message||"Writing help is unavailable. Your draft is unchanged.";}
      finally{busy=false;consent.checked=false;check();}
    }
    request.oninput=check;
    get("[data-short]").onclick=()=>ask("draft","Make this clearer and more concise. Keep every important decision and constraint. "+request.value);
    get("[data-review]").onclick=()=>ask("review",request.value.trim()||"Check for missing context, ambiguity and conflicting instructions. Explain the most useful improvements.");
    generate.onclick=()=>ask(tune?"leadership":"draft",request.value);
    result.oninput=()=>{editedResult=true;flags.replaceChildren();check();};
    use.onclick=()=>{
      if(use.disabled)return;
      if(!current()){
        message.textContent="The original changed. Reopen writing help on your latest draft.";
        return;
      }
      dialog.close();
      accept(result.value,projectKey());
    };
    dialog.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>window.maestroSettings.dismissDialog(dialog));
    dialog.addEventListener("close",()=>{
      if(id)call({action:"cancel",id}).catch(()=>{});
      dialog.remove();
      if(dock&&!dock.childElementCount)dock.hidden=true;
    },{once:true});
    check();
    if(dock)dialog.show();else dialog.showModal();
    request.focus({preventScroll:!!dock});loadContext();
  }
  return {attach,inline,leadership};
})();
