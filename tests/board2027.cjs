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
