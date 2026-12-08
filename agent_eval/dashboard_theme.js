(() => {
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const modes = ["system", "light", "dark"];
  const key = "pomona.dashboard-theme";
  let preference = "system";
  try {
    const saved = window.localStorage.getItem(key);
    if (modes.includes(saved)) preference = saved;
  } catch {}

  function apply() {
    root.dataset.theme = preference === "system" ? (system.matches ? "dark" : "light") : preference;
  }

  apply();
  system.addEventListener("change", apply);
  document.addEventListener("DOMContentLoaded", () => {
    const picker = document.getElementById("dashboard-theme");
    picker.value = preference;
    picker.addEventListener("change", () => {
      preference = picker.value;
      apply();
      try {
        window.localStorage.setItem(key, preference);
      } catch {}
    });
  });
})();
