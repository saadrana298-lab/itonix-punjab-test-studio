const assert = require("node:assert/strict");
const {profiles,plan}=require("../src/punjab_test_studio/web/static/board2027.js");
const marks=[100,60,60,60,50,75,75,75];
assert.equal(Object.keys(profiles).length,8);
Object.keys(profiles).forEach((name,i)=>{
  for (const lang of ["en","urdu"]) {
    const p=plan(name,[],lang);
    assert.equal(p.total,marks[i]);
    assert.equal(p.groups.reduce((n,g)=>n+g.take*g.marks,0),p.total);
    for(const g of p.groups)assert(g.take>0&&g.take<=g.slots.length);
  }
});
const ps=plan("Pakistan Studies",[],"en").groups;
assert.deepEqual(ps.map(g=>[g.items.length,g.take]),[[20,20],[12,8],[12,8],[13,9],[5,3]]);
assert(!ps.flatMap(g=>g.slots).some(ch=>ch===4||ch===7));
const question={subject:"Biology",unit:1,id:"test",kind:"short",en:{question:"sample"}};
for(const state of ["Full textbook only","Hold for grade check","Excluded","Flagged"]){
 assert(!plan("Biology",[{...question,state}],"en").groups.flatMap(g=>g.items).some(Boolean));
}
assert.equal(plan("Biology",[{...question,state:"Practice"}],"en").groups.flatMap(g=>g.items).filter(Boolean).length,1);
const candidate={...question,state:"Practice",urdu:{question:"سوال"}};
const items=(bank,lang="en")=>plan("Biology",bank,lang).groups.flatMap(g=>g.items).filter(Boolean);
assert.deepEqual(items([candidate,{...candidate,id:"copy"}]),["sample"]);
assert.deepEqual(items([{...candidate,urdu:null}],"urdu"),[]);
assert.deepEqual(items([{...candidate,en:{question:"a",options:"oops"}}]),[]);
assert.deepEqual(items([{...candidate,id:1},{...candidate,id:"1",en:{question:"other"}}]),["sample"]);
assert.deepEqual(items([candidate],"urdu"),["سوال"]);
for(const [subject,lang,expected] of [["English","urdu","sample"],["Urdu","en","سوال"]]){
  assert.equal(plan(subject,[{...candidate,subject,slot:[0,0]}],lang).groups[0].items[0],expected);
}
assert.deepEqual(profiles.Physics[3].at(-1).slots,["10–13","14–17","18–21"].map(r=>"two distinct chapters, "+r));
assert.deepEqual(profiles.English[3][0].slots.filter(x=>x==="verbs").length,5);
for(const unit of [4,7,10]){
  assert.equal(plan("English",[{...candidate,subject:"English",unit,slot:[0,0]}],"en").groups[0].items[0],"");
}
