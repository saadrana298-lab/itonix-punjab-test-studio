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
function plan(subject,bank,lang){
 const [page,time,total,groups]=profiles[subject],used=new Set();
 if(groups.reduce((sum,g)=>sum+g.take*g.marks,0)!==total)throw Error("Incorrect marks");
 if(subject==="English")lang="en";
 if(subject==="Urdu")lang="urdu";
 const valid=x=>x && typeof x.question==="string" && x.question.trim() &&
   (x.options==null || (Array.isArray(x.options) && x.options.every(o=>typeof o==="string" && o.trim())));
 const seen=new Set();
 const eligible=x=>!(subject==="English" && [4,7,10].includes(Number(x.unit))) && !used.has(String(x.id)) && !seen.has(promptKey(x));
 const promptKey=x=>JSON.stringify([x[lang].question,...(x[lang].options||[])].map(s=>s.normalize("NFC").trim().replace(/\s+/gu," ")));
 const pool=bank.filter(x=>x?.subject===subject && x.id!=null && String(x.id).trim() && valid(x[lang]) && ["Practice","In scope","Replacement practice"].includes(x.state));
 return {page,time,total,groups:groups.map((g,gi)=>{const answers=[];return {...g,answers,items:g.slots.map((slot,si)=>{
 const x=pool.find(x=>eligible(x)&&x.slot?.[0]===gi&&x.slot?.[1]===si) || pool.find(x=>eligible(x)&&!x.slot&&x.kind===g.kind&&String(slot).split("/").includes(String(x.unit)));
 answers.push(x?.[lang]?.answer||"");
 if(!x)return "";
 used.add(String(x.id));seen.add(promptKey(x));
 return [x[lang].question,...(x[lang].options||[]).map((o,i)=>"("+String.fromCharCode(65+i)+") "+o)].join("  ");
 })}})};
}
if(typeof module!=="undefined")module.exports={profiles,plan};
else {
 const el=id=>document.getElementById(id),subject=el("subject"),paper=el("paper");
 let bank=window.localBank||[],dirty=false;
 for(const name of Object.keys(profiles))subject.add(new Option(name,name));
 function draw(){
 if(dirty&&!confirm("Replace the current paper and unsaved edits?"))return;
 el("key").checked=false;document.body.classList.remove("show");
 const result=plan(subject.value,bank,el("lang").value);
 dirty=false;paper.replaceChildren();
 el("source").href="https://data.biselahore.com/dt/cms/2026/11/ALP_SSC_10th-1795520230324.pdf#page="+result.page;
 el("heading").textContent=subject.value+" — "+result.total+" marks — "+result.time+" minutes";
 for(const g of result.groups){
 const h=document.createElement("h3");h.textContent=g.title+" — Attempt "+g.take+" of "+g.slots.length+" × "+g.marks+" marks";paper.append(h);
 const list=document.createElement("ol");paper.append(list);
 g.items.forEach((item,i)=>{
 const row=document.createElement("li"),label=document.createElement("small"),field=document.createElement("div");
 row.className="row";label.textContent=(i+1)+" — "+(typeof g.slots[i]==="number"?"Ch. ":"")+g.slots[i];
 field.contentEditable="plaintext-only";
 field.setAttribute("role","textbox");
 field.setAttribute("aria-multiline","true");
 field.setAttribute("aria-label",g.title+", question "+(i+1));
 field.dir="auto";field.className="entry";field.textContent=item;field.oninput=()=>{dirty=true;check()};
 const box=document.createElement("section");box.className="solution";box.dir="auto";box.textContent=g.answers[i];field.addEventListener("input",()=>{box.textContent="Edited — review the answer manually"});row.append(label,field);row.append(box);list.append(row);
 });
 }
 check();
 }
 function check(){
 const slots=[...paper.querySelectorAll(".entry")],n=slots.filter(f=>!f.textContent.trim()).length;
 el("status").textContent=n+" of "+slots.length+" slots empty — Check textbook exercises, omitted topics and part labels manually.";
 el("print").disabled=n>0;
 }
 el("key").onchange=()=>document.body.classList.toggle("show",el("key").checked);
 window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
 el("build").onclick=draw;el("print").onclick=()=>window.print();
 el("upload").onchange=async e=>{
 try{const a=JSON.parse(await e.target.files[0].text()).data;
 if(!Array.isArray(a)||!a.length||!a.every(x=>x?.id&&x.subject&&[x.en,x.urdu].every(v=>typeof v?.question==="string"&&v.question.trim()&&(!v.options||Array.isArray(v.options)))))throw Error();
 if(dirty&&!confirm("Replace this edited paper?"))return;dirty=false;bank=a;draw()}catch{alert("Choose the Bank.json file.")}};
 draw();
 if(!window.localBank){
  fetch("../patterns/grade-10-2027.json",{cache:"no-store"})
   .then(r=>{if(!r.ok)throw Error();return r.json()})
   .then(({data})=>{if(!Array.isArray(data))throw Error();if(!dirty&&!bank.length){bank=data;draw()}})
   .catch(()=>{if(!bank.length)el("status").textContent="Sign in or load Bank.json to fill the template."});
 }
}
