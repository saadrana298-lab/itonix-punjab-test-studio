"use strict";

const assert = require("node:assert/strict");
const { profiles, plan } = require("../src/punjab_test_studio/web/static/board2027.js");

function makeItem(overrides) {
  const id = String(overrides.id);
  const mcq = overrides.kind === "mcq";
  return {
    id,
    subject: "Biology",
    state: "Practice",
    kind: "short",
    unit: 1,
    en: {
      question: `EN question ${id}`,
      ...(mcq ? { options: ["Opt1", "Opt2", "Opt3", "Opt4"], answer: "A" } : { answer: `Ans ${id}` }),
    },
    urdu: {
      question: `UR سوال ${id}`,
      ...(mcq ? { options: ["ا", "ب", "ج", "د"], answer: "ا" } : { answer: `جواب ${id}` }),
    },
    ...overrides,
  };
}

// Build a synthetic Biology bank with multiple candidates per slot (including manual essay slots).
const bioBank = [];
const bioTemplate = plan("Biology", [], "en").groups;
bioTemplate.forEach((g, gi) => {
  if (g.kind === "manual") {
    g.slots.forEach((slot, si) => {
      for (let c = 1; c <= 4; c++) {
        bioBank.push(
          makeItem({
            id: `essay-${gi}-${si}-${c}`,
            kind: "manual",
            slot: [gi, si],
            unit: slot,
          })
        );
      }
    });
  } else {
    const units = [...new Set(g.slots)];
    for (const unit of units) {
      for (let c = 1; c <= 6; c++) {
        bioBank.push(
          makeItem({
            id: `${g.kind}-u${unit}-${c}`,
            kind: g.kind,
            unit,
          })
        );
      }
    }
  }
});

// 1. Default 3-arg plan preserves bank-order selection and exposes aligned ids + alternatives.
const basePlan = plan("Biology", bioBank, "en");
const selectedBaseIds = basePlan.groups.flatMap((g) => g.ids);
assert.ok(selectedBaseIds.every((id) => typeof id === "string" && id.length > 0));
assert.equal(new Set(selectedBaseIds).size, selectedBaseIds.length);
assert.equal(basePlan.groups[0].ids[0], "mcq-u1-1");
assert.equal(basePlan.groups[1].ids[0], "short-u1-1");
assert.equal(basePlan.groups[1].ids[1], "short-u1-2");

for (const g of basePlan.groups) {
  assert.equal(g.ids.length, g.items.length);
  assert.equal(g.alternatives.length, g.slots.length);
  g.alternatives.forEach((alt) => {
    assert.ok(Array.isArray(alt));
    for (const id of alt) {
      assert.equal(typeof id, "string");
      assert.ok(!selectedBaseIds.includes(id), `Selected ID ${id} must not appear in alternatives`);
    }
  });
}
assert.deepEqual(basePlan.groups[1].alternatives[0], ["short-u1-3", "short-u1-4", "short-u1-5", "short-u1-6"]);

// Empty bank aligns "" ids and [] alternatives with "" items.
const emptyPlan = plan("Biology", [], "en");
for (const g of emptyPlan.groups) {
  assert.deepEqual(g.ids, Array(g.slots.length).fill(""));
  assert.deepEqual(g.alternatives, Array.from({ length: g.slots.length }, () => []));
}

// 2. Deterministic seeded order (independent of repeated calls and distinct across seeds).
const seededA1 = plan("Biology", bioBank, "en", { seed: "paper-2027-alpha" });
const seededA2 = plan("Biology", bioBank, "en", { seed: "paper-2027-alpha" });
const seededReversed = plan("Biology", [...bioBank].reverse(), "en", { seed: "paper-2027-alpha" });
assert.deepEqual(seededA1, seededA2);
assert.deepEqual(seededA1, seededReversed);

const firstSlotAcrossSeeds = new Set(
  ["s-1", "s-2", "s-3", "s-4", "s-5", "s-6", "s-7", "s-8"].map(
    (seed) => plan("Biology", bioBank, "en", { seed }).groups[0].ids[0]
  )
);
assert.ok(firstSlotAcrossSeeds.size > 1, "Different seeds should vary item order");

// 3. Avoid recent items when feasible; fall back cleanly when infeasible.
const avoidIds = ["short-u1-1", "short-u1-2", "short-u1-3", "essay-4-0-1", "essay-4-0-2"];
const avoidedPlan = plan("Biology", bioBank, "en", { seed: "paper-2027-alpha", avoid: avoidIds });
for (const id of avoidIds) {
  assert.ok(!avoidedPlan.groups.flatMap((g) => g.ids).includes(id), `Expected ${id} to be avoided when feasible`);
}
// Non-avoided unused IDs rank ahead of avoided unused IDs in alternatives.
const shortU1Alts = avoidedPlan.groups[1].alternatives[0];
assert.equal(shortU1Alts.length, 4);
assert.ok(!avoidIds.includes(shortU1Alts[0]));
assert.deepEqual(new Set(shortU1Alts.slice(1)), new Set(["short-u1-1", "short-u1-2", "short-u1-3"]));

// Infeasible avoid (all 6 candidates for Biology MCQ unit 1 avoided) still fills the slot.
const allMcqU1 = [1, 2, 3, 4, 5, 6].map((c) => `mcq-u1-${c}`);
const fallbackPlan = plan("Biology", bioBank, "en", { seed: "paper-2027-alpha", avoid: allMcqU1 });
assert.ok(allMcqU1.includes(fallbackPlan.groups[0].ids[0]));
assert.ok(fallbackPlan.groups[0].items[0].length > 0);

// 4. Reserve locked items (even against earlier unlocked slots, avoid lists, and duplicate-prompt clones).
const dupPromptBank = [
  makeItem({ id: "clone-of-short-1", kind: "short", unit: 1, en: { question: "  EN   question short-u1-1 ", answer: "x" } }),
  ...bioBank,
];
const lockedPlan = plan("Biology", dupPromptBank, "en", {
  avoid: ["short-u1-1"],
  locks: { "1:1": "short-u1-1", "4:2": "essay-4-2-4" },
});
assert.equal(lockedPlan.groups[1].ids[1], "short-u1-1");
assert.notEqual(lockedPlan.groups[1].ids[0], "short-u1-1");
assert.notEqual(lockedPlan.groups[1].ids[0], "clone-of-short-1");
assert.equal(lockedPlan.groups[4].ids[2], "essay-4-2-4");
assert.ok(!lockedPlan.groups[1].alternatives[0].includes("short-u1-1"));
assert.ok(!lockedPlan.groups[1].alternatives[0].includes("clone-of-short-1"));

// 5. Missing, duplicate, or constraint-violating locks do not duplicate or silently substitute.
const badLockBank = [
  ...bioBank,
  makeItem({ id: "excluded-short", kind: "short", unit: 1, state: "Excluded" }),
  makeItem({ id: "physics-mcq", subject: "Physics", kind: "mcq", unit: 10 }),
];
const badLocksPlan = plan("Biology", badLockBank, "en", {
  seed: "paper-2027-alpha",
  locks: {
    "0:0": "missing-id",
    "0:1": "short-u2-1",      // wrong kind for MCQ slot
    "1:0": "short-u1-2",
    "1:1": "short-u1-2",      // duplicate lock ID
    "1:2": "excluded-short",  // disallowed state
    "1:3": "physics-mcq",     // wrong subject
  },
});
assert.equal(badLocksPlan.groups[0].ids[0], "");
assert.equal(badLocksPlan.groups[0].items[0], "");
assert.equal(badLocksPlan.groups[0].answers[0], "");
assert.equal(badLocksPlan.groups[0].alternatives[0].length, 6);

assert.equal(badLocksPlan.groups[0].ids[1], "");
assert.equal(badLocksPlan.groups[0].items[1], "");

assert.equal(badLocksPlan.groups[1].ids[0], "short-u1-2");
assert.equal(badLocksPlan.groups[1].ids[1], "");
assert.equal(badLocksPlan.groups[1].items[1], "");

assert.equal(badLocksPlan.groups[1].ids[2], "");
assert.equal(badLocksPlan.groups[1].ids[3], "");

const filledBadLockIds = badLocksPlan.groups.flatMap((g) => g.ids).filter(Boolean);
assert.equal(new Set(filledBadLockIds).size, filledBadLockIds.length);

// 6. Respect exact manual slots and English/Urdu existing constraints.
const manualSlotBank = [
  makeItem({ id: "pinned-1-1", kind: "short", unit: 1, slot: [1, 1] }),
  makeItem({ id: "general-1-a", kind: "short", unit: 1 }),
  makeItem({ id: "general-1-b", kind: "short", unit: 1 }),
];
const manualPlan = plan("Biology", manualSlotBank, "en", { seed: "any-seed" });
assert.equal(manualPlan.groups[1].ids[1], "pinned-1-1");
assert.notEqual(manualPlan.groups[1].ids[0], "pinned-1-1");
assert.ok(!manualPlan.groups[1].alternatives[0].includes("pinned-1-1"));

const wrongManualLock = plan("Biology", manualSlotBank, "en", { locks: { "1:0": "pinned-1-1" } });
assert.equal(wrongManualLock.groups[1].ids[0], "");
assert.equal(wrongManualLock.groups[1].ids[1], "pinned-1-1");

const englishBank = [
  makeItem({ id: "eng-omitted-u4", subject: "English", kind: "short", unit: 4, slot: [1, 0] }),
  makeItem({ id: "eng-valid-u2", subject: "English", kind: "short", unit: 2 }),
];
const engLockedOmitted = plan("English", englishBank, "urdu", { locks: { "1:0": "eng-omitted-u4" } });
assert.equal(engLockedOmitted.groups[1].ids[0], "");
assert.equal(engLockedOmitted.groups[1].ids[1], "eng-valid-u2");
assert.ok(engLockedOmitted.groups[1].items[1].startsWith("EN question"));
assert.equal(Object.keys(profiles).length, 8);
