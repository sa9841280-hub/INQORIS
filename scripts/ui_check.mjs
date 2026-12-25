#!/usr/bin/env node
/* Dependency-free browser check for the Executions workspace section.
 *
 * It does not start Chrome. Start Chrome first with a remote debugging port:
 *   chrome --headless=new --remote-debugging-port=9222 \
 *     --user-data-dir=<temp dir> --no-first-run --disable-gpu about:blank
 * Then run:
 *   node scripts/ui_check.mjs --cdp http://127.0.0.1:9222 \
 *     --url http://127.0.0.1:8000 --project <project-slug> \
 *     --user <username> --password <password> [--screenshot <file.png>]
 *
 * The script signs in, opens the Executions tab, fills the project field,
 * clicks Refresh, prints the table and row count, clicks Retry on a failed
 * row, prints the row before and after, and exits non-zero on any failure.
 */
import fs from "node:fs";

function parseArgs(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (!arg.startsWith("--")) continue;
    const key = arg.slice(2);
    const next = argv[i + 1];
    if (next !== undefined && !next.startsWith("--")) {
      out[key] = next;
      i++;
    } else {
      out[key] = "true";
    }
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
const cdpBase = args.cdp || process.env.UI_CHECK_CDP || "http://127.0.0.1:9222";
const pageUrl = args.url || process.env.UI_CHECK_URL;
const project = args.project || process.env.UI_CHECK_PROJECT;
const user = args.user || process.env.UI_CHECK_USER;
const password = args.password || process.env.UI_CHECK_PASSWORD;
const screenshotPath = args.screenshot || null;
const timeoutMs = Number(args.timeout || 30000);

if (!pageUrl || !project || !user || !password) {
  console.error("missing --url, --project, --user or --password");
  process.exit(2);
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function main() {
  const listUrl = cdpBase.replace(/\/$/, "") + "/json/list";
  const listRes = await fetch(listUrl);
  if (!listRes.ok) throw new Error("CDP /json/list returned " + listRes.status);
  const targets = await listRes.json();
  const target = targets.find((t) => t.type === "page") || targets[0];
  if (!target || !target.webSocketDebuggerUrl) {
    throw new Error("no page target with webSocketDebuggerUrl in " + listUrl);
  }

  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, { once: true });
    ws.addEventListener("error", () => reject(new Error("WebSocket connection to CDP failed")), { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  ws.addEventListener("message", (event) => {
    let message;
    try { message = JSON.parse(event.data); } catch { return; }
    if (message.id && pending.has(message.id)) {
      const entry = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) entry.reject(new Error(message.error.message || JSON.stringify(message.error)));
      else entry.resolve(message.result);
    }
  });

  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });

  const evaluate = async (expression) => {
    const res = await send("Runtime.evaluate", {
      expression, awaitPromise: true, returnByValue: true,
    });
    if (res.exceptionDetails) {
      const detail = res.exceptionDetails.exception && res.exceptionDetails.exception.description;
      throw new Error("page script error: " + (detail || res.exceptionDetails.text));
    }
    return res.result ? res.result.value : undefined;
  };

  const waitFor = async (expression, label) => {
    const deadline = Date.now() + timeoutMs;
    let last;
    while (Date.now() < deadline) {
      last = await evaluate(expression);
      if (last) return last;
      await sleep(150);
    }
    throw new Error("timeout waiting for " + label + "; last value: " + JSON.stringify(last));
  };

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Page.navigate", { url: pageUrl });
  await waitFor("document.readyState === 'complete'", "page load");

  // Sign in through the real login form.
  await evaluate(`(() => {
    const form = document.getElementById("login-form");
    if (!form) throw new Error("login form missing");
    form.querySelector("input[name=identifier]").value = ${JSON.stringify(user)};
    form.querySelector("input[name=password]").value = ${JSON.stringify(password)};
    form.requestSubmit();
    return true;
  })()`);
  {
    const deadline = Date.now() + timeoutMs;
    let state = null;
    let signedIn = false;
    while (Date.now() < deadline) {
      state = await evaluate(`(() => ({
        app: !document.getElementById("app-panel").classList.contains("hidden"),
        error: (document.getElementById("login-error") || {}).textContent || ""
      }))()`);
      if (state.app) { signedIn = true; break; }
      if (state.error) throw new Error("login failed: " + state.error);
      await sleep(150);
    }
    if (!signedIn) throw new Error("sign-in did not open the app panel; last state: " + JSON.stringify(state));
  }

  // Open the Executions tab and load the table.
  await evaluate(`(() => {
    const tab = document.querySelector('#main-tabs button[data-view="executions"]');
    if (!tab) throw new Error("Executions tab missing");
    tab.click();
    return true;
  })()`);
  await waitFor(
    `!document.getElementById("view-executions").classList.contains("hidden")`,
    "Executions view visible");
  await evaluate(`(() => {
    const input = document.getElementById("executions-project");
    input.value = ${JSON.stringify(project)};
    input.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById("executions-refresh-btn").click();
    return true;
  })()`);

  let rowCount = 0;
  {
    const deadline = Date.now() + timeoutMs;
    let state = null;
    while (Date.now() < deadline) {
      state = await evaluate(`(() => {
        const message = document.getElementById("executions-message") || {};
        return {
          rows: document.querySelectorAll("#executions-body tr").length,
          text: message.textContent || "",
          cls: message.className || ""
        };
      })()`);
      if (state.rows > 0) { rowCount = state.rows; break; }
      if (state.cls.includes("error") && state.text) {
        throw new Error("executions list error: " + state.text);
      }
      await sleep(150);
    }
    if (rowCount === 0) {
      throw new Error("timeout waiting for executions rows; last state: " + JSON.stringify(state));
    }
  }
  console.log("ROW_COUNT=" + rowCount);

  const sectionHtml = await evaluate(`document.getElementById("view-executions").outerHTML`);
  console.log("SECTION_HTML_BEGIN");
  console.log(String(sectionHtml || "").trim());
  console.log("SECTION_HTML_END");

  if (screenshotPath) {
    const shot = await send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(screenshotPath, Buffer.from(shot.data, "base64"));
    console.log("SCREENSHOT_PATH=" + screenshotPath);
    console.log("SCREENSHOT_BYTES=" + fs.statSync(screenshotPath).size);
  }

  const failedBefore = await evaluate(`(() => {
    const rows = Array.from(document.querySelectorAll("#executions-body tr"));
    for (const tr of rows) {
      const cells = Array.from(tr.querySelectorAll("td")).map((td) => td.textContent.trim());
      if (cells[1] === "failed") {
        const buttons = Array.from(tr.querySelectorAll("button"));
        return {
          id: cells[0], status: cells[1], attempt: cells[2],
          hasRetry: buttons.some((b) => b.textContent.trim() === "Retry")
        };
      }
    }
    return null;
  })()`);
  if (!failedBefore) throw new Error("no failed row found in the executions table");
  if (!failedBefore.hasRetry) {
    throw new Error("failed row has no Retry button: " + JSON.stringify(failedBefore));
  }
  console.log("FAILED_ROW_BEFORE=" + JSON.stringify(failedBefore));

  await evaluate(`(() => {
    const rows = Array.from(document.querySelectorAll("#executions-body tr"));
    const row = rows.find((r) => {
      const first = r.querySelector("td");
      return first && first.textContent.trim() === ${JSON.stringify(failedBefore.id)};
    });
    if (!row) throw new Error("failed row disappeared before Retry");
    const button = Array.from(row.querySelectorAll("button"))
      .find((b) => b.textContent.trim() === "Retry");
    if (!button) throw new Error("Retry button missing");
    button.click();
    return true;
  })()`);

  const failedAfter = await (async () => {
    const deadline = Date.now() + timeoutMs;
    let row = null;
    while (Date.now() < deadline) {
      await sleep(150);
      row = await evaluate(`(() => {
        const rows = Array.from(document.querySelectorAll("#executions-body tr"));
        for (const tr of rows) {
          const cells = Array.from(tr.querySelectorAll("td")).map((td) => td.textContent.trim());
          if (cells[0] === ${JSON.stringify(failedBefore.id)}) {
            return {
              id: cells[0], status: cells[1], attempt: cells[2],
              hasRetry: !!tr.querySelector("button")
            };
          }
        }
        return null;
      })()`);
      if (row && (row.attempt !== failedBefore.attempt || row.status !== failedBefore.status)) {
        return row;
      }
    }
    throw new Error("row did not change after Retry; last row: " + JSON.stringify(row));
  })();
  console.log("FAILED_ROW_AFTER=" + JSON.stringify(failedAfter));
  console.log("RETRY_CHANGED=" + (failedAfter.attempt !== failedBefore.attempt || failedAfter.status !== failedBefore.status));

  ws.close();
  return 0;
}

main().then((code) => process.exit(code)).catch((err) => {
  console.error("UI_CHECK_FAILED: " + (err && err.stack ? err.stack : String(err)));
  process.exit(1);
});
