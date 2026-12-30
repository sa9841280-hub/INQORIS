const assert = require("assert");
global.localStorage = (function () {
  let store = {};
  return {
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => { store[k] = String(v); },
    removeItem: (k) => { delete store[k]; },
    clear: () => { store = {}; }
  };
})();
const tabs = require("../src/chaosmind/collab/static/tabs.js");

let state = tabs.load();
assert.deepStrictEqual(state, { tabs: [], active: null });

state = tabs.openTab(state, { id: "p1", name: "P1" });
assert.strictEqual(state.active, "p1");
assert.strictEqual(state.tabs.length, 1);

state = tabs.openTab(state, { id: "p2", name: "P2" });
assert.strictEqual(state.active, "p2");
assert.strictEqual(state.tabs.length, 2);

// reload
const reloaded = tabs.load();
assert.strictEqual(reloaded.active, "p2");
assert.strictEqual(reloaded.tabs.length, 2);

state = tabs.setActive(reloaded, "p1");
assert.strictEqual(state.active, "p1");

state = tabs.closeTab(state, "p1");
assert.strictEqual(state.tabs.length, 1);
assert.strictEqual(state.active, "p2");

console.log("tabs ok");
