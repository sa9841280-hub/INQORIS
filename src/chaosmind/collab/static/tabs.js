/* Chaosmind project tabs. */
(function (root) {
  "use strict";
  var KEY = "chaosmind_project_tabs";
  function load() {
    try {
      var raw = localStorage.getItem(KEY);
      if (!raw) return { tabs: [], active: null };
      var parsed = JSON.parse(raw);
      if (!parsed || !Array.isArray(parsed.tabs)) return { tabs: [], active: null };
      return { tabs: parsed.tabs, active: parsed.active || null };
    } catch (e) { return { tabs: [], active: null }; }
  }
  function save(state) { localStorage.setItem(KEY, JSON.stringify(state)); }
  function openTab(state, project) {
    state = state || { tabs: [], active: null };
    if (!state.tabs.some(function (t) { return t.id === project.id; })) {
      state.tabs.push({ id: project.id, name: project.name || project.id });
    }
    state.active = project.id;
    save(state);
    return state;
  }
  function closeTab(state, id) {
    state.tabs = state.tabs.filter(function (t) { return t.id !== id; });
    if (state.active === id) {
      state.active = state.tabs.length ? state.tabs[state.tabs.length - 1].id : null;
    }
    save(state);
    return state;
  }
  function setActive(state, id) {
    if (state.tabs.some(function (t) { return t.id === id; })) state.active = id;
    save(state);
    return state;
  }
  function render(container, state, onSwitch, onClose) {
    if (!container) return;
    container.innerHTML = "";
    var list = document.createElement("div");
    list.setAttribute("role", "tablist");
    state.tabs.forEach(function (t) {
      var btn = document.createElement("button");
      btn.setAttribute("role", "tab");
      btn.setAttribute("data-tab-id", t.id);
      btn.setAttribute("aria-selected", String(state.active === t.id));
      btn.textContent = t.name;
      btn.className = "tab" + (state.active === t.id ? " active" : "");
      btn.addEventListener("click", function () { if (onSwitch) onSwitch(t.id); });
      var close = document.createElement("button");
      close.textContent = "x";
      close.setAttribute("data-tab-close", t.id);
      close.setAttribute("aria-label", "Close tab");
      close.addEventListener("click", function (e) { e.stopPropagation(); if (onClose) onClose(t.id); });
      btn.appendChild(close);
      list.appendChild(btn);
    });
    container.appendChild(list);
  }
  var api = { load: load, save: save, openTab: openTab, closeTab: closeTab, setActive: setActive, render: render };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.ChaosmindTabs = api;
})(typeof window !== "undefined" ? window : global);
