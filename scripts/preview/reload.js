/* Development only: same-origin polling, no external service or debugger. */
(() => {
  "use strict";
  const script = document.currentScript;
  const revision = script.dataset.revision;
  const banner = document.getElementById("local-preview");
  const state = document.createElement("span");
  state.id = "local-preview-status";
  state.setAttribute("role", "status");
  state.textContent = "Live reload connected.";
  banner.append(state);
  if (script.dataset.mode === "simulated") {
    for (const selector of [".education", ".inspector"]) {
      const panel = document.querySelector(selector);
      if (!panel) continue;
      const note = document.createElement("p");
      note.className = "local-preview-note";
      note.textContent = "SIMULATION · arbitrary display values, no engine evaluation or timing.";
      panel.prepend(note);
    }
  }
  async function check() {
    try {
      const response = await fetch("/__preview__/status", {cache: "no-store"});
      if (!response.ok) throw new Error("Preview unavailable");
      const current = await response.json();
      if (current.revision !== revision) {
        location.reload();
        return;
      }
      state.textContent = "Live reload connected.";
    } catch {
      state.textContent = "Preview stopped. Restart the same command to reconnect.";
    }
    setTimeout(check, 500);
  }
  setTimeout(check, 500);
})();
