const assert = require("assert");

function makeNode(tag) {
  const node = {
    tagName: tag,
    className: "",
    textContent: "",
    children: [],
    attributes: {},
    appendChild: function (c) { this.children.push(c); if (!this.firstChild) this.firstChild = c; return c; },
    removeChild: function (c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); if (!this.children.length) this.firstChild = null; },
    setAttribute: function (k, v) { this.attributes[k] = v; if (k === "class") this.className = v; },
    getAttribute: function (k) { return this.attributes[k]; }
  };
  return node;
}

const document = {
  createElement: makeNode,
  createTextNode: function (t) { const n = makeNode("#text"); n.textContent = t; return n; }
};
global.document = document;

const StateViews = require("../src/chaosmind/collab/static/stateViews.js");

function textOf(node) {
  if (!node) return "";
  let out = node.textContent || "";
  (node.children || []).forEach(function (c) { out += " " + textOf(c); });
  return out.trim();
}

{
  const container = makeNode("div");
  StateViews.renderEmpty(container, "No projects yet. Create one above.");
  assert.ok(textOf(container).includes("No projects yet"), "empty text missing");
  assert.strictEqual(container.children[0].attributes.role, "status", "empty role missing");
}

{
  const container = makeNode("div");
  let retried = false;
  StateViews.renderError(container, "Server error", function () { retried = true; });
  assert.ok(textOf(container).includes("Server error"), "error text missing");
  assert.strictEqual(container.children.length, 2, "retry button missing");
  assert.strictEqual(container.children[1].textContent, "Retry", "retry label missing");
  container.children[1].onclick();
  assert.strictEqual(retried, true, "retry not called");
}

{
  const container = makeNode("div");
  StateViews.renderLoading(container, "Loading projects...");
  assert.ok(textOf(container).includes("Loading projects..."), "loading text missing");
  assert.strictEqual(container.children[0].attributes.role, "status", "loading role missing");
}

{
  const container = makeNode("div");
  const fetcher = function () { return Promise.resolve({ projects: [{ id: 1 }] }); };
  let seen = false;
  StateViews.load(container, fetcher, function (c, data) {
    seen = data.projects.length === 1;
    c.appendChild(document.createElement("div"));
  }, function (d) { return !d.projects.length; }, { loading: "Loading projects..." }).then(function () {
    assert.strictEqual(seen, true, "success not called");
    assert.ok(!textOf(container).includes("Loading projects..."), "loading stayed");
  });
}

{
  const container = makeNode("div");
  const fetcher = function () { return Promise.resolve({ projects: [] }); };
  StateViews.load(container, fetcher, function () {}, function (d) { return !d.projects.length; }, { empty: "No projects yet." }).then(function () {
    assert.ok(textOf(container).includes("No projects yet."), "empty not shown");
  });
}

{
  const container = makeNode("div");
  const fetcher = function () { return Promise.reject(new Error("boom")); };
  StateViews.load(container, fetcher, function () {}, function () { return false; }, { error: "Could not load." }).then(function () {
    assert.ok(false, "should throw");
  }).catch(function () {
    assert.ok(textOf(container).includes("boom"), "error not shown");
    assert.strictEqual(container.children[1].textContent, "Retry", "retry missing");
  });
}

console.log("round159 states ok");
