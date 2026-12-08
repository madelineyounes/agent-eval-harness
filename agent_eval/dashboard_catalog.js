(() => {
  const list = document.querySelector(".report-tabs");
  const tabs = Array.from(list.querySelectorAll("a"));
  const panels = tabs.map((tab) => document.getElementById(tab.hash.slice(1)));

  list.setAttribute("role", "tablist");
  tabs.forEach((tab, index) => {
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-controls", panels[index].id);
    panels[index].setAttribute("role", "tabpanel");
    panels[index].setAttribute("aria-labelledby", tab.id);
    panels[index].tabIndex = 0;
  });

  function show(index) {
    tabs.forEach((tab, position) => {
      const active = position === index;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      panels[position].hidden = !active;
    });
  }

  function syncFragment() {
    const id = window.location.hash.slice(1);
    const entry = document.getElementById(id);
    const inCatalog = id === panels[1].id || entry?.classList.contains("catalog-entry");
    show(inCatalog ? 1 : 0);
    if (entry?.classList.contains("catalog-entry")) {
      entry.focus({ preventScroll: true });
      entry.scrollIntoView();
    }
  }

  function activate(index) {
    const hash = tabs[index].hash;
    if (window.location.hash !== hash) window.history.pushState(null, "", hash);
    show(index);
  }

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", (event) => {
      event.preventDefault();
      activate(index);
    });
    tab.addEventListener("keydown", (event) => {
      const next = {
        ArrowLeft: (index + tabs.length - 1) % tabs.length,
        ArrowRight: (index + 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
        " ": index,
      }[event.key];
      if (!Number.isInteger(next)) return;
      event.preventDefault();
      activate(next);
      tabs[next].focus();
    });
  });
  window.addEventListener("hashchange", syncFragment);
  window.addEventListener("popstate", syncFragment);
  syncFragment();
})();
