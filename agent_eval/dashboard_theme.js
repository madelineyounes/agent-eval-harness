(() => {
  const root = document.documentElement;
  const mats = ["green", "black", "blue", "cream", "dark"];
  const key = "pomona.dashboard-theme";
  let mat = "green";
  try {
    const saved = window.localStorage.getItem(key);
    if (mats.includes(saved)) mat = saved;
  } catch {}
  root.dataset.mat = mat;

  document.addEventListener("DOMContentLoaded", () => {
    const picker = document.getElementById("dashboard-theme");
    picker.value = mat;
    picker.addEventListener("change", () => {
      root.dataset.mat = picker.value;
      try {
        window.localStorage.setItem(key, picker.value);
      } catch {}
    });
  });
})();
