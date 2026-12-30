const assert = require("assert");
const fs = require("fs");
const path = require("path");

const appPath = path.join(__dirname, "..", "src", "chaosmind", "collab", "static", "app.js");
const appSource = fs.readFileSync(appPath, "utf8");

assert.ok(appSource.includes("StateViews.renderLoading"), "app.js does not use StateViews.renderLoading");
assert.ok(appSource.includes("StateViews.renderError"), "app.js does not use StateViews.renderError");
assert.ok(appSource.includes("StateViews.renderEmpty"), "app.js does not use StateViews.renderEmpty");

const stateViewsPath = path.join(__dirname, "..", "src", "chaosmind", "collab", "static", "stateViews.js");
const StateViews = require(stateViewsPath);
assert.ok(StateViews && typeof StateViews.renderLoading === "function", "stateViews module missing");

console.log("round160 app.js uses StateViews module at " + appPath);
