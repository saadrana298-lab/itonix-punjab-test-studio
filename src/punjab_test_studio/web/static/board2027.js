"use strict";
const series=(n,start=1)=>Array.from({length:n},(_,i)=>start+i);
const group=(title,slots,take,marks,kind="manual")=>({title,slots,take,marks,kind});
const mcq=a=>group("Q1 — MCQs",a,a.length,1,"mcq");
const shorts=(n,...groups)=>groups.map((a,i)=>group("Q"+(i+2)+" — Short answers",a,n,2,"short"));
const essay=(a,m=9,title="Q5–7 — Long Questions")=>group(title,a,2,m);
const repeat=(n,v)=>Array(n).fill(v);
const twice=a=>a.flatMap(i=>[i,i]);
const profiles={
"Pakistan Studies":[22,180,100,[
mcq([1,2,3,5,6,8].flatMap(i=>repeat(i===3?5:3,i))),
...shorts(8,[...repeat(7,2),...repeat(5,6)],[...repeat(7,5),...repeat(5,8)]),
group("Q4 — Short answers",[...repeat(6,1),...repeat(7,3)],9,2,"short"),
group("Q5 — Long Questions",[1,2,3,5,"6/8"],3,10,"long")]],
"Biology":[40,120,60,[mcq([...series(10),4,10]),...shorts(5,[1,1,2,2,2,2,5,5],[3,3,4,4,4,6,7,7],[8,8,9,9,10,10,10,10]),essay(["1 + 3","6 + 5","9 + 8"],9,"Q5–7 — Parts a/b — 5 + 4")]],
"Physics":[30,120,60,[mcq(series(12,10)),...shorts(5,...[10,14,18].map(i=>twice(series(4,i)))),essay(["10–13","14–17","18–21"].map(range=>"two distinct chapters, "+range),9,"Q5–7 — Parts a/b — 4 + 5")]],
"Chemistry":[62,120,60,[mcq([...series(11,14),26]),...shorts(5,[14,14,15,16,17,17,18,18],twice(series(4,19)),twice(series(4,23))),essay(["14 + 15","20 + 22","23 + 25"],9,"Q5–7 — Parts a/b — 5 + 4")]],
"Computer Science":[49,120,50,[mcq([1,3,3,4,5,5,6,7,7,8]),...shorts(4,[1,1,3,3,3,3],[4,4,5,5,5,5],twice([6,7,8])),essay([1,4,"6/8"],8)]],
"Mathematics":[17,150,75,[mcq([...series(12),9,11,12]),...shorts(6,...[1,5,9].map(i=>[...twice(series(4,i)),i===9?11:i+1])),essay(["1 + 2","3 + 4","5 + 7"],8,"Q5–7 — Parts a/b — 4 + 4"),group("Q8–9 — Parts a/b — 4 + 4",["6 + 8/11","10 + 9/12"],1,8)]],
"English":[2,150,75,[mcq([...repeat(5,"verbs"),...repeat(4,"spelling"),...repeat(5,"meaning"),...repeat(5,"grammar")]),group("Q2 — Short answers",[...repeat(4,"1/2/3/5"),...repeat(4,"6/8/9")],5,2,"short"),group("Q3 — Translate or simplify",["1/2/3/5","6/8/9"],1,8),group("Q4 — Poetry",["summary","stanza explanation"],1,5),group("Q5 — Composition",[...repeat(3,"essay 150–200 words"),...repeat(3,"paragraph 100–150 words")],1,15),group("Q6 — Indirect speech",repeat(8,"sentence"),5,1),group("Q7 — Pairs of words",repeat(8,"pair"),5,1),group("Q8 — Translation or English-medium alternative",["translation","English medium only"],1,8)]],
"Urdu":[8,150,75,[mcq([...repeat(10,"text"),...repeat(5,"grammar")]),group("Q2a — نظم",repeat(4,"نظم"),3,2),group("Q2b — غزل",repeat(3,"غزل"),2,2),group("Q3 — تشریح",["prose A","prose B"],1,10),group("Q4 — مختصر جوابات",[...repeat(4,"prose"),...repeat(2,"poetry"),...repeat(2,"ghazal")],5,2),group("Q5 — خلاصہ",["A","B"],1,5),group("Q6 — مضمون",series(3).map(i=>"topic "+i),1,15),group("Q7 — تفہیم",["passage and questions"],1,10)]]
};
const hash=(s,h=2166136261)=>{
 for(let i=0;i<s.length;i++)h=Math.imul(h^s.charCodeAt(i),16777619);
 h^=h>>>16;h=Math.imul(h,2246822507);h^=h>>>13;h=Math.imul(h,3266489909);
 return (h^h>>>16)>>>0;
};
function plan(subject,bank,lang,opts){
 const [page,time,total,groups]=profiles[subject],used=new Set(),seen=new Set();
 if(groups.reduce((sum,g)=>sum+g.take*g.marks,0)!==total)throw Error("Incorrect marks");
 if(subject==="English")lang="en";
 if(subject==="Urdu")lang="urdu";
 const valid=x=>x && typeof x.question==="string" && x.question.trim() && (x.answer==null || typeof x.answer==="string") &&
   (x.options==null || (Array.isArray(x.options) && x.options.every(o=>typeof o==="string" && o.trim())));
 const keys=new Map();
 const promptKey=x=>{let k=keys.get(x);if(!k){k=JSON.stringify([x[lang].question,...(x[lang].options||[])].map(s=>s.normalize("NFC").trim().replace(/\s+/gu," ")));keys.set(x,k);}return k;};
 const eligible=x=>!(subject==="English" && [4,7,10].includes(Number(x.unit))) && !used.has(String(x.id)) && !seen.has(promptKey(x));
 const base=bank.filter(x=>x?.subject===subject && x.id!=null && String(x.id).trim() && valid(x[lang]) && ["Practice","In scope","Replacement practice"].includes(x.state));
 const seed=opts?.seed!=null?String(opts.seed):"";
 const pool=seed?base.map((x,i)=>{const id=String(x.id);return {x,i,h1:hash(seed+"\0"+id),h2:hash(id+"\0"+seed,2718281829)};}).sort((a,b)=>a.h1-b.h1||a.h2-b.h2||a.i-b.i).map(e=>e.x):base;
 const avoid=new Set(opts?.avoid?Array.from(opts.avoid,String):[]);
 const locks=opts?.locks;
 const hasLock=(gi,si)=>locks!=null && typeof locks==="object" && Object.prototype.hasOwnProperty.call(locks,`${gi}:${si}`) && locks[`${gi}:${si}`]!=null && locks[`${gi}:${si}`]!=="";
 const isExact=(x,gi,si)=>x.slot?.[0]===gi && x.slot?.[1]===si;
 const isGeneral=(x,g,slot)=>!x.slot && x.kind===g.kind && String(slot).split("/").includes(String(x.unit));
 const slotCandidates=groups.map((g,gi)=>g.slots.map((slot,si)=>{
  const a=[],b=[],c=[],d=[];
  for(const x of pool){
   if(isExact(x,gi,si))(avoid.has(String(x.id))?c:a).push(x);
   else if(isGeneral(x,g,slot))(avoid.has(String(x.id))?d:b).push(x);
  }
  return [...a,...b,...c,...d];
 }));
 const chosen=groups.map(g=>Array(g.slots.length).fill(null));
 const claim=(gi,si,x)=>{if(!x)return;chosen[gi][si]=x;used.add(String(x.id));seen.add(promptKey(x));};
 groups.forEach((g,gi)=>g.slots.forEach((slot,si)=>{
  if(!hasLock(gi,si))return;
  const id=String(locks[`${gi}:${si}`]);
  claim(gi,si,pool.find(x=>String(x.id)===id && eligible(x) && (isExact(x,gi,si) || isGeneral(x,g,slot))));
 }));
 groups.forEach((g,gi)=>g.slots.forEach((_,si)=>{
  if(hasLock(gi,si))return;
  claim(gi,si,slotCandidates[gi][si].find(eligible));
 }));
 const format=x=>[x[lang].question,...(x[lang].options||[]).map((o,i)=>"("+String.fromCharCode(65+i)+") "+o)].join("  ");
 return {page,time,total,groups:groups.map((g,gi)=>{
  const answers=[],ids=[],alternatives=[],items=g.slots.map((_,si)=>{
   const x=chosen[gi][si];
   answers.push(x?.[lang]?.answer||"");
   ids.push(x?String(x.id):"");
   const alt=[],seenAlt=new Set();
   for(const c of slotCandidates[gi][si]){
    const cid=String(c.id);
    if(!seenAlt.has(cid) && eligible(c)){seenAlt.add(cid);alt.push(cid);}
   }
   alternatives.push(alt);
   return x?format(x):"";
  });
  return {...g,answers,items,ids,alternatives};
 })};
}
if(typeof module!=="undefined")module.exports={profiles,plan};
else {
 const el=id=>document.getElementById(id),subject=el("subject"),lang=el("lang"),paper=el("paper");
 const title=el("draftTitle"),status=text=>el("saveStatus").textContent=text;
 const url="/api/v1/board-drafts",undo=[],redo=[],clone=x=>JSON.parse(JSON.stringify(x));
 let bank=window.localBank||[],doc,identity={},dirty=false,busy=false,token,timer,version=0;
 for(const name of Object.keys(profiles))subject.add(new Option(name,name));
 const slots=result=>result.groups.flatMap((g,i)=>g.slots.map((_,j)=>i+":"+j));
 function make(fresh=false){
  const same=fresh&&doc&&subject.value===doc.subject&&lang.value===doc.lang;
  const seed=String(Math.random()),locks={},avoid=[];
  if(same){
   slots(plan(doc.subject,[],doc.lang)).forEach((key,i)=>{
    const row=doc.rows[i];
    if(row.locked)locks[key]=row.id;
    else avoid.push(row.id);
   });
  }
  const result=plan(subject.value,bank,lang.value,{seed,locks,avoid});
  let index=0;
  const rows=result.groups.flatMap(g=>g.items.map((question,j)=>{
   const old=same&&doc.rows[index++];
   return old&&old.locked?old:{question,answer:g.answers[j],id:g.ids[j],locked:false};
  }));
  if(same&&rows.every((r,i)=>r.id===doc.rows[i].id)){
   if(dirty&&identity.id)timer=setTimeout(()=>save(false),1300);
   return status("No unused alternatives for these slots. Your paper is unchanged.");
  }
  if(!same){identity={};title.value=subject.value+" practice";undo.length=redo.length=0;}
  if(same)remember();
  doc={subject:subject.value,lang:lang.value,seed,rows};
  el("key").checked=false;document.body.classList.remove("show");
  render();
  if(same)changed();else{dirty=false;status("Save a draft to enable autosave.");}
 }
 function remember(){undo.push(clone(doc));if(undo.length>30)undo.shift();redo.length=0;}
 function historyStep(from,to){
  if(!from.length)return;
  to.push(doc);doc=from.pop();render();changed();
 }
 function changed(){
  dirty=true;version++;clearTimeout(timer);check();status("Unsaved changes");
  if(identity.id)timer=setTimeout(()=>save(false),1300);
 }
 function check(){
  const n=doc.rows.filter(row=>!row.question.trim()).length;
  el("status").textContent=n+" of "+doc.rows.length+" slots empty — Check textbook exercises, omitted topics and part labels manually.";
  el("print").disabled=!!n;
  el("exportKey").disabled=!!n||doc.rows.some(r=>!r.answer.trim()||r.answer===manual);
  el("undo").disabled=!undo.length;el("redo").disabled=!redo.length;
 }
 const manual="Edited — review the answer manually";
 function render(){
  const locks={},keys=slots(plan(doc.subject,[],doc.lang));
  doc.rows.forEach((r,i)=>locks[keys[i]]=r.id);
  const result=plan(doc.subject,bank,doc.lang,{seed:doc.seed,locks});
  paper.replaceChildren();
  el("source").href="https://data.biselahore.com/dt/cms/2026/11/ALP_SSC_10th-1795520230324.pdf#page="+result.page;
  el("heading").textContent=doc.subject+" — "+result.total+" marks — "+result.time+" minutes";
  let index=0;
  for(const g of result.groups){
   const h=document.createElement("h3");h.textContent=g.title+" — Attempt "+g.take+" of "+g.slots.length+" × "+g.marks+" marks";paper.append(h);
   const list=document.createElement("ol");paper.append(list);
   g.slots.forEach((slot,i)=>{
    const k=index++,record=doc.rows[k],row=document.createElement("li"),label=document.createElement("small");
    row.className="row";label.textContent=(i+1)+" — "+(typeof slot==="number"?"Ch. ":"")+slot;
    const tools=document.createElement("div");tools.className="edit-tools";
    function button(text,fn){
     const b=document.createElement("button");b.type="button";b.textContent=text;b.onclick=fn;tools.append(b);return b;
    }
    const lock=button(record.locked?"Unlock":"Lock",()=>{remember();record.locked=!record.locked;render();changed();});
    lock.setAttribute("aria-pressed",String(record.locked));
    const alt=g.alternatives[i][0];
    const replace=button("Replace",()=>{
     const updated=plan(doc.subject,bank,doc.lang,{locks:{...locks,[keys[k]]:alt}}).groups[result.groups.indexOf(g)];
     if(updated.ids[i]!==alt)return;
     remember();doc.rows[k]={id:alt,question:updated.items[i],answer:updated.answers[i],locked:false};render();changed();
    });
    replace.disabled=record.locked||!alt;
    if(!alt)replace.title="No unused alternative for this slot";
    function editor(key,css){
     const node=document.createElement("div");node.className=css;node.dir="auto";node.textContent=record[key];
     node.contentEditable="plaintext-only";node.setAttribute("role","textbox");node.setAttribute("aria-multiline","true");
     node.setAttribute("aria-label",g.title+", "+key+" "+(i+1));
     let started=false;
     node.onblur=()=>started=false;
     node.oninput=()=>{
      if(!started){remember();started=true;}
      record[key]=node.innerText;
      if(key==="question")answer.textContent=record.answer=manual;
      changed();
     };
     return node;
    }
    const field=editor("question","entry"),answer=editor("answer","solution");
    row.append(label,tools,field,answer);list.append(row);
   });
  }
  check();
 }
 async function api(path="",method="GET",payload){
  const r=await fetch(url+path,{cache:"no-store",method,headers:{"Content-Type":"application/json","X-CSRF-Token":token||""},body:JSON.stringify(payload)});
  if(!r.ok||r.redirected)throw Error(r.status===409?"Draft changed or library full. Reopen it or save a copy.":"Request failed. Check sign-in and connection.");
  return r.status===204?null:r.json();
 }
 async function library(){
  const data=await api();
  el("drafts").replaceChildren(...data.drafts.map(d=>new Option(d.title+" · v"+d.revision,d.id,false,d.id===identity.id)));
 }
 async function save(copy){
  if(busy)return;
  if(!token)return status("Sign in to save drafts.");
  busy=true;clearTimeout(timer);
  const current=version,id=!copy&&identity.id;
  try{
   identity=await api(id?"/"+id:"",id?"PUT":"POST",{title:title.value,paper:doc,revision:identity.revision});
   dirty=version!==current;
   status(dirty?"Unsaved changes":"Saved · Autosave on");
   await library();
  }catch(e){status(e.message);}
  finally{busy=false;if(current!==version&&dirty&&identity.id)timer=setTimeout(()=>save(false),1300);}
 }
 el("restoreDraft").onclick=async()=>{
  const id=el("drafts").value;
  if(!id||busy||(dirty&&!confirm("Discard unsaved edits?")))return;
  clearTimeout(timer);busy=true;const current=version;
  try{
   const d=await api("/"+id);
   if(current!==version)return;
   if(slots(plan(d.paper.subject,[],d.paper.lang)).length!==d.paper.rows.length)throw Error("Incompatible paper pattern.");
   doc=d.paper;identity={id,revision:d.revision};title.value=d.title;
   subject.value=doc.subject;lang.value=doc.lang;dirty=false;undo.length=redo.length=0;
   el("key").checked=false;document.body.classList.remove("show");render();status("Restored · Autosave on");
  }catch(e){status(e.message);}finally{busy=false;}
 };
 el("removeDraft").onclick=async()=>{
  if(!identity.id||busy||!confirm("Delete the open draft from your library?"))return;
  busy=true;clearTimeout(timer);
  try{await api("/"+identity.id+"?revision="+identity.revision,"DELETE");identity={};dirty=true;status("Deleted. Current copy is unsaved.");await library();}
  catch(e){status(e.message);}finally{busy=false;}
 };
 title.oninput=changed;
 el("undo").onclick=()=>historyStep(undo,redo);el("redo").onclick=()=>historyStep(redo,undo);
 el("saveDraft").onclick=()=>save(false);el("copyDraft").onclick=()=>save(true);
 el("key").onchange=()=>document.body.classList.toggle("show",el("key").checked);
 window.addEventListener("beforeunload",e=>{if(dirty||busy){e.preventDefault();e.returnValue="";}});
 function rebuild(fresh=false){
  if(busy||(dirty&&!confirm("Replace the current paper and unsaved edits?")))return;
  clearTimeout(timer);make(fresh);
 }
 el("build").onclick=()=>rebuild();
 el("fresh").onclick=()=>{
  if(doc.subject!==subject.value||doc.lang!==lang.value)return status("Build the new subject or language before changing selection.");
  if(!busy)make(true);
 };
 el("print").onclick=()=>{document.body.classList.remove("teacher-print");window.print();};
 el("exportKey").onclick=()=>{document.body.classList.add("teacher-print");window.print();};
 window.addEventListener("afterprint",()=>document.body.classList.remove("teacher-print"));
 el("upload").onchange=async e=>{
  try{const a=JSON.parse(await e.target.files[0].text()).data;
   if(!Array.isArray(a)||!a.length||!a.every(x=>x?.id&&x.subject&&[x.en,x.urdu].every(v=>typeof v?.question==="string"&&v.question.trim()&&(!v.options||Array.isArray(v.options)))))throw Error();
   if(busy||(dirty&&!confirm("Replace this edited paper?")))return;clearTimeout(timer);bank=a;make();
  }catch{alert("Choose the Bank.json file.");}
 };
 make();
 if(!window.localBank){
  fetch("../patterns/grade-10-2027.json",{cache:"no-store"}).then(r=>r.json())
   .then(({data})=>{if(!Array.isArray(data))throw Error();if(!bank.length){bank=data;if(!dirty&&!identity.id&&!busy)make();}})
   .catch(()=>{if(!bank.length)el("status").textContent="Sign in or load Bank.json to fill the template.";});
  fetch("/api/v1/auth/session",{cache:"no-store"}).then(r=>r.json()).then(d=>{
   if(d.authenticated){token=d.csrf_token;return library();}
  }).catch(()=>status("Draft library unavailable."));
 }
}
