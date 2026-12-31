// main.js — students will add JavaScript here as features are built

// Forms with data-submit-once: a double-click must not submit them twice.
for (const form of document.querySelectorAll("form[data-submit-once]")) {
    const button = form.querySelector("button[type=submit]");
    form.addEventListener("submit", () => { button.disabled = true; });
    // The Back button can restore the page with the button still disabled.
    window.addEventListener("pageshow", () => { button.disabled = false; });
}
