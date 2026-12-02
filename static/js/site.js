const autoDismissTimers = new WeakMap();

document.addEventListener("click", (event) => {
  const dismissButton = event.target.closest("[data-message-dismiss]");
  if (dismissButton) {
    dismissMessage(dismissButton.closest(".message"));
    return;
  }

  const speakBtn = event.target.closest("[data-speak-phrase]");
  if (speakBtn && !document.querySelector("[data-audio-status]")) {
    const text = speakBtn.dataset.speakPhrase;
    if ("speechSynthesis" in window && text) {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = 0.88;
      window.speechSynthesis.speak(utterance);
    }
    return;
  }

  const toggle = event.target.closest("[data-password-toggle]");
  if (!toggle) return;

  const input = document.getElementById(toggle.dataset.passwordToggle);
  if (!input) return;

  const showing = input.type === "password";
  input.type = showing ? "text" : "password";
  toggle.textContent = showing ? "Hide" : "Show";
  toggle.setAttribute("aria-label", `${showing ? "Hide" : "Show"} ${input.labels?.[0]?.textContent?.toLowerCase() || "password"}`);
});

document.querySelectorAll("[data-auto-dismiss]").forEach((message) => {
  const delay = Number(message.dataset.autoDismiss) || 5000;

  const clearTimer = () => {
    window.clearTimeout(autoDismissTimers.get(message));
    autoDismissTimers.delete(message);
  };

  const scheduleDismissal = () => {
    clearTimer();
    if (!message.matches(":hover") && !message.contains(document.activeElement)) {
      autoDismissTimers.set(message, window.setTimeout(() => dismissMessage(message), delay));
    }
  };

  message.addEventListener("mouseenter", clearTimer);
  message.addEventListener("mouseleave", scheduleDismissal);
  message.addEventListener("focusin", clearTimer);
  message.addEventListener("focusout", scheduleDismissal);
  scheduleDismissal();
});

document.addEventListener("submit", (event) => {
  const form = event.target.closest("form[data-confirm]");
  if (!form) return;
  if (!window.confirm(form.dataset.confirm)) {
    event.preventDefault();
  }
});

function dismissMessage(message) {
  if (!message || message.classList.contains("message--dismissed")) return;
  window.clearTimeout(autoDismissTimers.get(message));
  autoDismissTimers.delete(message);
  message.classList.add("message--dismissed");
  window.setTimeout(() => message.remove(), 200);
}
