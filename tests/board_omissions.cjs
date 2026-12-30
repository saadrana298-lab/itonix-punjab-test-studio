"use strict";

const assert = require("node:assert/strict");
const { profiles, plan } = require("../src/punjab_test_studio/web/static/board2027.js");

const bank = [];
for (const subject of Object.keys(profiles)) {
  const { groups } = plan(subject, [], "en");
  groups.forEach((g, gi) => {
    g.slots.forEach((slot, si) => {
      const id = `${subject}:${gi}:${si}`;
      const mcq = g.kind === "mcq";
      bank.push({
        id,
        subject,
        state: "Practice",
        kind: g.kind,
        slot: [gi, si],
        en: {
          question: `EN ${id} (${slot})`,
          ...(mcq ? { options: ["A", "B", "C", "D"], answer: "A" } : { answer: "ans" }),
        },
        urdu: {
          question: `UR ${id} (${slot})`,
          ...(mcq ? { options: ["ا", "ب", "ج", "د"], answer: "ا" } : { answer: "جواب" }),
        },
      });
    });
  });
}

for (const lang of ["en", "urdu"]) {
  for (const subject of Object.keys(profiles)) {
    const full = plan(subject, bank, lang);
    const items = full.groups.flatMap((g) => g.items);
    assert.ok(items.every((item) => item.trim().length > 0), `${subject} (${lang}): expected all slots filled`);
    assert.equal(new Set(items).size, items.length, `${subject} (${lang}): expected no reused items`);

    for (const q of bank.filter((x) => x.subject === subject)) {
      const without = plan(subject, bank.filter((x) => x.id !== q.id), lang);
      const nextItems = without.groups.flatMap((g) => g.items);
      const gaps = nextItems.filter((item) => !item.trim()).length;
      const filled = nextItems.filter((item) => item.trim().length > 0);
      assert.equal(gaps, 1, `${subject} (${lang}) removing ${q.id}: expected 1 gap, got ${gaps}`);
      assert.equal(new Set(filled).size, filled.length, `${subject} (${lang}) removing ${q.id}: reused item`);
    }
  }
}
