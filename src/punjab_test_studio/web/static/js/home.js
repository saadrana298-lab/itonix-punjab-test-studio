"use strict";
const samples = [
  ["Unit 1 · Real Numbers", "Which number is irrational?", "A) 0.5　　 B) √2　　 C) 3　　 D) ¼",
    "Write 0.375 as a fraction in lowest terms.", "Prove that √2 is irrational by contradiction.", "B"],
  ["Unit 2 · Logarithms", "What is log₁₀(1000)?", "A) 1　　 B) 2　　 C) 3　　 D) 4",
    "Write 2⁵ = 32 in logarithmic form.", "Solve log₁₀(x) + log₁₀(x − 3) = 1. Check the domain.", "C"],
  ["Unit 13 · Probability", "What is P(heads) for one fair coin toss?", "A) ½　　 B) 1　　 C) 0　　 D) ¼",
    "List all outcomes for two fair coin tosses.", "Two fair dice are rolled. Find the probability of a sum of 8 and show your reasoning.", "A"]
];
const buttons = document.querySelectorAll(".units button");
let current = 0;
function generate(index) {
  current = index;
  const sheet = document.getElementById("sheet");
  sheet.classList.remove("drawing");
  buttons.forEach((btn, i) => btn.setAttribute("aria-pressed", String(i === index)));
  ["chapter", "mcq", "opts", "short", "long"].forEach((id, i) => {
    document.getElementById(id).textContent = samples[index][i];
  });
  document.getElementById("key").textContent = "Answer key · " + samples[index][5];
  void sheet.offsetWidth;
  sheet.classList.add("drawing");
}
buttons.forEach((btn, i) => btn.addEventListener("click", () => generate(i)));
document.getElementById("replay").addEventListener("click", () => generate((current + 1) % samples.length));
generate(0);
