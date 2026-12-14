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

  function loadChapters() {
    chaptersMessage("Loading chapters…");
    var url = "/api/v1/chapters?level=" +
      encodeURIComponent(levelEl.value) + "&subject=" +
      encodeURIComponent(subjectEl.value);
    getJSON(url).then(function (data) {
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
      chaptersMessage("Could not load chapters. Is the server still running?");
    });
  }

  function loadLevel() {
    subjectEl.disabled = boardEl.disabled = true;
    getJSON("/api/v1/levels").then(function (data) {
      (data.levels || []).forEach(function (level) {
        if (level.id === levelEl.value) fill(boardEl, level.boards || []);
      });
    }).catch(function () { /* keep the previous boards */ })
      .then(function () { boardEl.disabled = false; });

    getJSON("/api/v1/subjects?level=" + encodeURIComponent(levelEl.value))
      .then(function (data) {
        fill(subjectEl, data.subjects || []);
        subjectEl.disabled = false;
        loadChapters();
      }).catch(function () {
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

  // Prevent double submits and show progress.
  if (formEl) {
    formEl.addEventListener("submit", function () {
      var btn = formEl.querySelector("button[type=submit]");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Generating…";
      }
    });
    // Re-enable and refresh idempotency key when the user returns via browser Back.
    window.addEventListener("pageshow", function () {
      var btn = formEl.querySelector("button[type=submit]");
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Generate Test Paper";
      }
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
