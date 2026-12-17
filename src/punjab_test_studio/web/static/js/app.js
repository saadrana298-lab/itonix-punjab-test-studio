// ITONIX Test Studio — page behaviour.
//  * mobile menu toggle (every page)
//  * confirm before destructive forms, auto-submit filters, print button
//  * generator form: Level -> subjects / boards / chapters cascade driven
//    by the JSON API, paper-type presets, chapter select-all, submit state
(function () {
  "use strict";

  // ---------------------------------------------------------- every page
  var toggle = document.getElementById("menu-toggle");
  var nav = document.getElementById("main-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.addEventListener("click", function (e) {
      if (!nav.classList.contains("open")) return;
      if (nav.contains(e.target) || toggle.contains(e.target)) return;
      nav.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
    });
  }

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        e.preventDefault();
      }
    });
  });

  var selectDrafts = document.getElementById("check-drafts");
  if (selectDrafts) {
    var drafts = document.querySelectorAll('input[form="batch-review"][name="question_id"]');
    function draftCount() {
      var n = Array.from(drafts).filter(function (box) { return box.checked; }).length;
      selectDrafts.checked = n === drafts.length;
      selectDrafts.indeterminate = n > 0 && n < drafts.length;
      document.getElementById("draft-count").textContent = "(" + n + ")";
      document.querySelector("#batch-review button").disabled = n === 0;
      document.querySelector("#batch-review [name=confirm_review]").checked = false;
    }
    selectDrafts.addEventListener("change", function () {
      drafts.forEach(function (box) { box.checked = selectDrafts.checked; });
      draftCount();
    });
    drafts.forEach(function (box) { box.addEventListener("change", draftCount); });
    draftCount();
  }

  document.querySelectorAll("form[data-autosubmit] select").forEach(function (sel) {
    sel.addEventListener("change", function () { sel.form.submit(); });
  });

  document.querySelectorAll("[data-print]").forEach(function (btn) {
    btn.addEventListener("click", function () { window.print(); });
  });

  document.querySelectorAll("[data-back]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      if (window.history.length > 1) {
        window.history.back();
      } else {
        window.location.href = "/";
      }
    });
  });

  // Admin "add question": option fields only matter for MCQs.
  var kindEl = document.getElementById("q-kind");
  if (kindEl) {
    var mcqBox = document.querySelector("#add-question .mcq-only");
    var syncKind = function () {
      if (mcqBox) mcqBox.hidden = kindEl.value !== "mcq";
    };
    kindEl.addEventListener("change", syncKind);
    syncKind();
  }

  // ------------------------------------------------------ generator form
  var levelEl = document.getElementById("level");
  if (!levelEl || !document.getElementById("paper-form")) return;
  var subjectEl = document.getElementById("subject");
  var boardEl = document.getElementById("board");
  var chaptersEl = document.getElementById("chapters");
  var formEl = document.getElementById("paper-form");

  function getJSON(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  function fill(select, items) {
    select.innerHTML = "";
    items.forEach(function (item) {
      var opt = document.createElement("option");
      opt.value = item;
      opt.textContent = item;
      select.appendChild(opt);
    });
  }

  function chaptersMessage(text) {
    chaptersEl.innerHTML = "";
    var p = document.createElement("p");
    p.className = "muted";
    p.textContent = text;
    chaptersEl.appendChild(p);
  }

  var chapterRequest = 0;
  function loadChapters() {
    var serial = ++chapterRequest;
    chaptersMessage("Loading chapters…");
    var url = "/api/v1/chapters?level=" +
      encodeURIComponent(levelEl.value) + "&subject=" +
      encodeURIComponent(subjectEl.value);
    getJSON(url).then(function (data) {
      if (serial !== chapterRequest) return;
      var list = data.chapters || [];
      if (!list.length) {
        chaptersMessage("No chapter list for this subject — the full syllabus will be used.");
        return;
      }
      chaptersEl.innerHTML = "";
      list.forEach(function (chapter) {
        var label = document.createElement("label");
        label.className = "check";
        var box = document.createElement("input");
        box.type = "checkbox";
        box.name = "chapters";
        box.value = chapter;
        label.appendChild(box);
        label.appendChild(document.createTextNode(" " + chapter));
        chaptersEl.appendChild(label);
      });
    }).catch(function () {
      if (serial !== chapterRequest) return;
      chaptersMessage("Could not load chapters. Is the server still running?");
    });
  }

  function loadLevel() {
    chapterRequest++;
    var requestedLevel = levelEl.value;
    subjectEl.disabled = boardEl.disabled = true;
    getJSON("/api/v1/levels").then(function (data) {
      (data.levels || []).forEach(function (level) {
        if (level.id === levelEl.value) fill(boardEl, level.boards || []);
      });
    }).catch(function () { /* keep the previous boards */ })
      .then(function () { boardEl.disabled = false; });

    getJSON("/api/v1/subjects?level=" + encodeURIComponent(levelEl.value))
      .then(function (data) {
        if (requestedLevel !== levelEl.value) return;
        fill(subjectEl, data.subjects || []);
        subjectEl.disabled = false;
        loadChapters();
        refreshBank();
      }).catch(function () {
        if (requestedLevel !== levelEl.value) return;
        subjectEl.disabled = false;
        chaptersMessage("Could not load subjects. Is the server still running?");
      });
  }

  levelEl.addEventListener("change", loadLevel);
  subjectEl.addEventListener("change", loadChapters);

  // Select all / clear chapters.
  document.querySelectorAll("[data-chapters]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var on = btn.getAttribute("data-chapters") === "all";
      chaptersEl.querySelectorAll("input[type=checkbox]").forEach(function (b) {
        b.checked = on;
      });
      showBank();
    });
  });

  // Presets: fill the counts and highlight the chosen one.
  var presets = document.querySelectorAll(".preset");
  var counts = ["mcq_count", "short_count", "long_count"].map(function (id) {
    return document.getElementById(id);
  });
  function markPreset() {
    presets.forEach(function (btn) {
      var match = counts[0].value === btn.dataset.mcq &&
        counts[1].value === btn.dataset.short &&
        counts[2].value === btn.dataset.long;
      btn.classList.toggle("active", match);
      btn.setAttribute("aria-pressed", match ? "true" : "false");
    });
  }
  presets.forEach(function (btn) {
    btn.addEventListener("click", function () {
      counts[0].value = btn.dataset.mcq;
      counts[1].value = btn.dataset.short;
      counts[2].value = btn.dataset.long;
      markPreset();
      showBank();
    });
  });
  counts.forEach(function (el) { el.addEventListener("input", markPreset); });
  markPreset();

  // Show live credit cost when choosing 1/2/3 paper versions (A/B/C).
  var versionEl = document.getElementById("version_count");
  var creditCountEl = document.getElementById("credit-cost-count");
  if (versionEl && creditCountEl) {
    var syncVersionCost = function () {
      creditCountEl.textContent = versionEl.value || "1";
    };
    versionEl.addEventListener("change", syncVersionCost);
    syncVersionCost();
  }

  // Only anonymous counts are returned. The server always rechecks during generation.
  var summary = document.getElementById("bank-summary");
  var submit = formEl.querySelector("button[type=submit]");
  var fields = formEl.elements;
  var bank = null, bankRequest = 0, bankTimer, submitting = false;
  function useBank() {
    return fields.generation_mode.value === "reviewed_only" &&
      !(fields.pattern_id && fields.pattern_id.value);
  }
  var fit = document.getElementById("bank-fit");
  var suggestion = null;
  fit.addEventListener("click", function () {
    if (!suggestion || !bank || !useBank() || submitting) return;
    counts.forEach(function (field, i) { field.value = suggestion[i]; });
    [fields.attempt_short, fields.attempt_long].forEach(function (field, i) {
      if (Number(field.value) > suggestion[i + 1]) field.value = "";
    });
    markPreset();
    showBank();
  });
  function bankState(title, message, blocked) {
    fit.hidden = true;
    suggestion = null;
    var selected = chaptersEl.querySelectorAll("input:checked");
    var selection = selected.length === 1 ? "Only " + selected[0].value :
      selected.length + " of " + chaptersEl.querySelectorAll("input").length + " chapters selected";
    if (!selected.length) {
      selection = "Choose one or more chapters. Use Select all for the full syllabus.";
      blocked = true;
      message = selection;
    }
    document.getElementById("chapter-selection").textContent = selection;
    document.getElementById("bank-counts").textContent = title;
    document.getElementById("bank-message").textContent = message;
    document.getElementById("generate-note").textContent = blocked ? message : selection;
    if (!submitting) submit.disabled = blocked;
  }
  function showBank() {
    if (!useBank()) { bankState("", "", false); return; }
    if (!bank) {
      if (document.getElementById("bank-counts").textContent === "Counts unavailable") {
        bankState("Counts unavailable", "Availability will be checked when you generate.", false);
      }
      return;
    }
    var selected = Array.from(chaptersEl.querySelectorAll("input:checked")).map(function (box) { return box.value; });
    if (!selected.length) {
      bankState("Reviewed questions", "", true);
      return;
    }
    var kinds = ["mcq", "short", "long"], names = ["MCQs", "short", "long"];
    var factor = fields.use_alternate_questions.checked ? Number(versionEl.value) : 1;
    var shortage = [], proposed = [], total = 0;
    var labels = kinds.map(function (kind, i) {
      var available = selected.reduce(function (sum, chapter) {
        return sum + (bank[chapter] ? bank[chapter][kind] : 0);
      }, 0);
      total += available;
      var need = Number(counts[i].value || [10, 10, 3][i]) * factor;
      proposed.push(Math.min(need / factor, Math.floor(available / factor), Number(counts[i].max)));
      if (need > available) shortage.push(names[i] + " (" + available + " of " + need + ")");
      return available + " " + names[i];
    });
    var message = "Enough reviewed questions for this selection.";
    if (!total) {
      message = "No reviewed questions match these settings. Check the subject, medium, chapters or edition. No credit used.";
    } else if (shortage.length) {
      message = "Choose more chapters or reduce " + shortage.join(", ") + ". No credit used.";
    }
    bankState("Reviewed questions · " + labels.join(" · "), message, shortage.length > 0 || !total);
    if (shortage.length && proposed.some(function (n) { return n > 0; }) &&
        proposed.every(function (n) { return Number.isInteger(n) && n >= 0; })) {
      suggestion = proposed;
      fit.textContent = "Use " + proposed[0] + (proposed[0] === 1 ? " MCQ, " : " MCQs, ") + proposed[1] + " short, " + proposed[2] + " long" +
        (factor > 1 ? " per version" : "");
      fit.hidden = false;
    }
  }
  function refreshBank() {
    var serial = ++bankRequest;
    window.clearTimeout(bankTimer);
    bank = null;
    summary.hidden = !useBank();
    if (summary.hidden) {
      bankState("", "", false);
      return;
    }
    bankState("Reviewed questions", "Checking availability…", true);
    if (subjectEl.disabled) return;
    var params = new URLSearchParams({level:levelEl.value, subject:subjectEl.value,
      medium:fields.medium.value, edition:fields.edition.value.trim()});
    bankTimer = window.setTimeout(function () {
      fetch("/api/v1/question-availability?" + params, {cache:"no-store",
        signal:window.AbortSignal && AbortSignal.timeout ? AbortSignal.timeout(12000) : undefined})
        .then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
        .then(function (data) {
          if (serial !== bankRequest) return;
          bank = data.chapters;
          showBank();
        }).catch(function () {
          if (serial === bankRequest) bankState("Counts unavailable", "Availability will be checked when you generate.", false);
        });
    }, 250);
  }
  formEl.addEventListener("change", function (event) {
    if (["level", "subject", "medium", "generation_mode", "pattern_id"].includes(event.target.name)) refreshBank();
    else showBank();
  });
  fields.edition.addEventListener("input", refreshBank);
  counts.forEach(function (el) { el.addEventListener("input", showBank); });
  document.getElementById("bank-refresh").addEventListener("click", refreshBank);

  // Prevent double submits and show progress.
  if (formEl) {
    formEl.addEventListener("submit", function (event) {
      if (submit.disabled || !chaptersEl.querySelector("input:checked")) { event.preventDefault(); return; }
      submitting = true;
      var btn = formEl.querySelector("button[type=submit]");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Generating…";
      }
    });
    // Re-enable and refresh idempotency key when the user returns via browser Back.
    window.addEventListener("pageshow", function () {
      submitting = false;
      var btn = formEl.querySelector("button[type=submit]");
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Generate Test Paper";
      }
      refreshBank();
      var idemEl = formEl.querySelector("input[name='idempotency_key']");
      if (idemEl) {
        if (window.crypto && typeof window.crypto.randomUUID === "function") {
          idemEl.value = window.crypto.randomUUID();
        } else {
          idemEl.value = "retry-" + Date.now() + "-" + Math.random().toString(36).slice(2);
        }
      }
    });
  }
})();
