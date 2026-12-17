"use strict";

document.querySelectorAll("[data-panel]").forEach(button => {
  button.addEventListener("click", () => {
    const panel = document.getElementById(button.dataset.panel);
    panel.showModal();
    panel.scrollTop = 0;
  });
});
document.querySelectorAll(".member-form").forEach(form => {
  form.addEventListener("submit", event => {
    const message = event.submitter?.dataset.warning;
    if (message && !window.confirm(message)) event.preventDefault();
  });
});
