const quizRunner = document.querySelector("[data-quiz-runner]");
if (quizRunner) {
  const cards = Array.from(quizRunner.querySelectorAll("[data-quiz-question]"));
  const total = cards.length;
  const prevBtn = quizRunner.querySelector("[data-quiz-prev]");
  const nextBtn = quizRunner.querySelector("[data-quiz-next]");
  const submitBtn = quizRunner.querySelector("[data-quiz-submit]");
  const hint = quizRunner.querySelector("[data-quiz-hint]");
  const currentNumEl = document.querySelector("[data-quiz-current-num]");
  const progressBar = document.querySelector("[data-quiz-progress-bar]");
  const progressWrap = document.querySelector("[role=progressbar]");
  const bitoHeading = document.querySelector("[data-quiz-bito-heading]");

  let index = 0;

  function renderStep() {
    cards.forEach((card, i) => {
      card.hidden = i !== index;
      card.removeAttribute("data-step-hidden");
    });
    const stepNum = index + 1;
    const pct = total ? Math.round((stepNum / total) * 100) : 100;
    if (currentNumEl) currentNumEl.textContent = String(stepNum);
    if (progressBar) progressBar.style.width = `${pct}%`;
    if (progressWrap) progressWrap.setAttribute("aria-valuenow", String(pct));
    if (bitoHeading) {
      bitoHeading.textContent = stepNum === total ? "One more little step!" : "You’ve got this.";
    }
    if (prevBtn) prevBtn.hidden = index === 0;
    if (nextBtn) nextBtn.hidden = index >= total - 1;
    if (submitBtn) submitBtn.hidden = index < total - 1;
    if (hint) {
      const checked = cards[index]?.querySelector("input[type=radio]:checked");
      hint.textContent = checked
        ? "One answer selected. You can change it before continuing."
        : "Choose one answer to continue.";
    }
  }

  quizRunner.addEventListener("change", (event) => {
    if (event.target.matches("input[type=radio]") && hint) {
      hint.textContent = "One answer selected. You can change it before continuing.";
    }
  });

  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (index > 0) {
        index -= 1;
        renderStep();
      }
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      const currentCard = cards[index];
      const checked = currentCard?.querySelector("input[type=radio]:checked");
      if (!checked) {
        if (hint) hint.textContent = "Please choose an answer before continuing.";
        return;
      }
      if (index < total - 1) {
        index += 1;
        renderStep();
      }
    });
  }

  quizRunner.addEventListener("submit", (event) => {
    const firstUnanswered = cards.findIndex(
      (card) => !card.querySelector("input[type=radio]:checked")
    );
    if (firstUnanswered !== -1) {
      event.preventDefault();
      index = firstUnanswered;
      renderStep();
      if (hint) hint.textContent = "Please answer this question before submitting.";
    }
  });

  if (total > 1) {
    renderStep();
  }
}

document.addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-grammar-form]");
  if (!form) return;
  event.preventDefault();

  const card = form.closest("[data-grammar-card]");
  const feedbackEl = card?.querySelector("[data-grammar-feedback]");
  const badgeEl = card?.querySelector("[data-grammar-badge]");
  const submitBtn = form.querySelector("button[type=submit]");
  if (submitBtn) submitBtn.disabled = true;

  try {
    const response = await fetch(form.action, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
      },
      body: new FormData(form),
    });
    const data = await response.json();
    if (!response.ok) {
      if (feedbackEl) {
        feedbackEl.innerHTML = `<p class="grammar-feedback--retry">${escapeHtml(data.error || "Please check your answer.")}</p>`;
      }
      return;
    }
    if (data.is_correct) {
      card?.classList.add("is-solved");
      if (badgeEl) {
        badgeEl.className = "status-pill status-pill--success";
        badgeEl.textContent = "✓ Solved";
      }
      const solvedEl = document.querySelector("[data-grammar-solved-count]");
      const totalEl = document.querySelector("[data-grammar-total-count]");
      if (solvedEl && typeof data.solved_count === "number") solvedEl.textContent = String(data.solved_count);
      if (totalEl && typeof data.total_count === "number") totalEl.textContent = String(data.total_count);
      if (feedbackEl) {
        feedbackEl.innerHTML = `<p class="grammar-feedback--ok"><strong>Sakto!</strong> ${escapeHtml(data.explanation)}</p>`;
      }
    } else if (feedbackEl) {
      feedbackEl.innerHTML = `<p class="grammar-feedback--retry"><strong>Not quite.</strong> Expected: “${escapeHtml(data.correct_answer)}”. ${escapeHtml(data.explanation)}</p>`;
    }
  } catch {
    form.submit();
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
});

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text || "";
  return div.innerHTML;
}
