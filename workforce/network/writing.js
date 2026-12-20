// An explicit request uses only the named field or its selected text.
// The caller's form owns the draft, existing validation and final save.
window.maestroWriting=(()=>{
  const fields={skills:600,memory:8000,rules:4000,goal:4000,notes:8000,objective:6000,task:5000,text:6000};
  const contextual=/assignment|work|lesson|decision|milestone|plan issue|conversation|instructions|project|handbook|skill|context|agent|component|developer/i;
  function attach(dialog){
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
      start.onclick=()=>openHelper(area,caption,limit,editor,(text,original,a,b)=>{
        const after=original.slice(0,a)+text+original.slice(b);
        update(after,a,a+text.length);
        previous={original,a,b,after};
        undo.hidden=false;
      });
    }
  }
  function openHelper(area,label,limit,editor,apply){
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
    showHelp({source,room,label,config,selection,markdown:!!editor,line:area.tagName==="INPUT",
      current:()=>area.isConnected&&area.value===original&&modal.open,
      accept:text=>apply(text,original,a,b)});
  }
  function leadership(form,values,describe,populate){
    const source=describe(values);
    let draft={...values};
    showHelp({label:"Leadership preferences",source,room:32000,current:()=>form.isConnected&&modal.open,
      tune:changes=>{draft={...draft,...changes};return describe(draft);},accept:()=>populate(draft)});
  }
  function showHelp({label,source,room,selection,config,line,markdown,current,accept,tune}){
    const dialog=document.createElement("dialog");
    dialog.id="mw-help";
    dialog.setAttribute("aria-labelledby","mw-title");
    dialog.innerHTML='<div class="mw-head"><div><h2 id="mw-title">Help with AI</h2><small>'+esc(label)+
      (config?" · Prose only. Settings stay unchanged.":selection?" · Selected text":"")+'</small></div>'+
      '<button type="button" class="link" data-close aria-label="Close writing help">'+ico("x")+'</button></div>'+
      '<div class="mw-scroll"><label>What would you like to change?<textarea id="mw-request" rows="3" maxlength="2500" placeholder="Describe the result you want, or paste rough notes."></textarea></label>'+
      '<div class="mw-commands"><button type="button" class="link" data-short>Make clearer</button>'+
      '<button type="button" class="link" data-review>Check for gaps</button>'+
      '<button type="button" class="primary" data-generate>Suggest wording</button></div>'+
      '<p class="mw-privacy">Local Qwen4 on the AI Box uses this text and your request. Nothing is saved or sent to an agent.</p>'+
      '<div class="mw-message" role="status" aria-live="polite"></div>'+
      '<div class="mw-compare"><div><h3>Original</h3><pre></pre></div><div><h3>Suggestion</h3>'+
      '<textarea id="mw-result" aria-label="Suggested wording" placeholder="Review and edit the suggestion here." disabled></textarea></div></div>'+
      '<small class="mw-limit"></small></div>'+
      '<div class="mw-bottom"><button type="button" data-close>Cancel</button><button type="button" class="primary" data-apply disabled>Use in draft</button></div>';
    document.body.append(dialog);
    const get=sel=>dialog.querySelector(sel);
    const request=get("#mw-request"),result=get("#mw-result"),message=get(".mw-message");
    const use=get("[data-apply]"),generate=get("[data-generate]");
    get("pre").textContent=source||"This field is empty.";
    if(tune){
      get("[data-short]").hidden=true;get("[data-review]").hidden=true;
      result.readOnly=true;result.placeholder="Suggested settings will appear here.";
      result.setAttribute("aria-label","Suggested preferences");
      request.placeholder="Describe how you want your Leader to handle the work.";
    }
    let busy=false,id="",review="";
    const call=data=>window.maestroNetwork.request("POST","operations/writing",data);
    function check(){
      const value=result.value,tooLong=value.length>room;
      const invalid=config&&value.includes(String.fromCharCode(96).repeat(3));
      use.disabled=busy||!value.trim()||value===source||tooLong||invalid;
      get(".mw-limit").textContent=tooLong?"Shorten by "+(value.length-room)+" characters to fit this field.":
        invalid?"Keep configuration blocks outside the suggestion.":value?"Use in draft returns to the editor. Save there when ready.":"";
      generate.textContent=busy?"Working…":tune?(value?"Refine settings":"Suggest settings"):value?"Refine suggestion":"Suggest wording";
      dialog.querySelectorAll(".mw-commands button").forEach(b=>b.disabled=busy);
      get("[data-review]").disabled=busy||!(value||source).trim();
      request.disabled=busy;
      result.disabled=busy||(!value&&result.disabled);
    }
    async function ask(mode,direction){
      if(busy)return;
      if(!direction.trim()){message.textContent="Describe the outcome you want first.";request.focus();return;}
      if(room<=0){message.textContent="Select more text, or shorten the current field first.";return;}
      busy=true;check();
      message.textContent="Working on the AI Box…";
      const text=result.value||source;
      try{
        const job=await call({action:"start",mode,label:label.slice(0,250),text,limit:room,
          line,markdown,selection,request:direction,review});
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
          if(tune&&Object.keys(reply.changes||{}).length)reply.draft=tune(reply.changes);
          if(review)message.innerHTML=window.maestroSettings.prose(review);
          else message.textContent=reply.draft===text?"No change suggested.":"Review the suggestion below.";
          if(reply.draft){
            result.value=reply.draft;result.disabled=false;
            result.scrollTop=0;
          }
          request.value="";
          request.placeholder=reply.draft?"Ask for a change to this suggestion.":"Add details or ask for revised wording.";
          break;
        }
      }catch(e){if(dialog.open)message.textContent=e.message||"Writing help is unavailable. Your draft is unchanged.";}
      finally{busy=false;check();}
    }
    get("[data-short]").onclick=()=>ask("draft","Make this clearer and more concise. Keep every important decision and constraint. "+request.value);
    get("[data-review]").onclick=()=>ask("review",request.value.trim()||"Check for missing context, ambiguity and conflicting instructions. Explain the most useful improvements.");
    generate.onclick=()=>ask(tune?"leadership":"draft",request.value);
    result.oninput=check;
    use.onclick=()=>{
      if(use.disabled)return;
      if(!current()){
        message.textContent="The original changed. Reopen writing help on your latest draft.";
        return;
      }
      dialog.close();
      accept(result.value);
    };
    dialog.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>dialog.close());
    dialog.addEventListener("close",()=>{
      if(id)call({action:"cancel",id}).catch(()=>{});
      dialog.remove();
    },{once:true});
    check();dialog.showModal();request.focus();
  }
  return {attach,leadership};
})();
