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
 * clicks Refresh, prints the table and row count, checks the operation column,
 * clicks a workflow.code.review row and checks the detail panel steps, checks
 * that Retry exists on failed rows only, checks that error text is rendered as
 * text and not HTML, clicks Retry on a failed row, prints the row and the
 * detail panel before and after, and exits non-zero on any failure.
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

  const takeScreenshot = async () => {
    if (!screenshotPath) return;
    const shot = await send("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(screenshotPath, Buffer.from(shot.data, "base64"));
    console.log("SCREENSHOT_PATH=" + screenshotPath);
    console.log("SCREENSHOT_BYTES=" + fs.statSync(screenshotPath).size);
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
  await waitFor(
    `(document.getElementById("whoami").textContent || "").indexOf("Signed in as") === 0`,
    "signed-in header");

  // Open the Executions tab. The tab click reloads the list, so wait for rows.
  const openExecutionsTab = async (waitRows) => {
    await evaluate(`(() => {
      const tab = document.querySelector('#main-tabs button[data-view="executions"]');
      if (!tab) throw new Error("Executions tab missing");
      tab.click();
      return true;
    })()`);
    await waitFor(
      `!document.getElementById("view-executions").classList.contains("hidden")`,
      "Executions view visible");
    const rowCondition = waitRows
      ? `document.querySelectorAll("#executions-body tr").length > 0`
      : `true`;
    await waitFor(rowCondition, "execution rows after opening the tab");
  };
  await openExecutionsTab();
  await evaluate(`(() => {
    const input = document.getElementById("executions-project");
    input.value = ${JSON.stringify(project)};
    input.dispatchEvent(new Event("input", { bubbles: true }));
    document.getElementById("executions-refresh-btn").click();
    return true;
  })()`);

  await waitFor(`(() => {
    const message = document.getElementById("executions-message") || {};
    if ((message.className || "").includes("error") && message.textContent) {
      throw new Error("executions list error: " + message.textContent);
    }
    return document.querySelectorAll("#executions-body tr").length > 0;
  })()`, "execution rows after Refresh");
  const rowCount = await evaluate(`document.querySelectorAll("#executions-body tr").length`);
  console.log("ROW_COUNT=" + rowCount);

  // Header driven cell lookup, so a new column cannot break the checks.
  await evaluate(`(() => {
    window.__uiCheckIndex = (name) => Array.from(
      document.querySelectorAll("#executions-table thead th")
    ).map((th) => th.textContent.trim()).indexOf(name);
    window.__uiCheckRow = (id) => {
      const iId = window.__uiCheckIndex("id");
      return Array.from(document.querySelectorAll("#executions-body tr")).find((tr) => {
        const cells = Array.from(tr.querySelectorAll("td"));
        return cells[iId] && cells[iId].textContent.trim() === id;
      }) || null;
    };
    window.__uiCheckClickRow = (id) => {
      const tr = window.__uiCheckRow(id);
      if (!tr) throw new Error("row missing: " + id);
      tr.click();
      return true;
    };
    return true;
  })()`);

  const headers = await evaluate(
    `Array.from(document.querySelectorAll("#executions-table thead th")).map((th) => th.textContent.trim())`);
  console.log("COLUMNS=" + JSON.stringify(headers));
  if (headers.indexOf("operation") < 0) {
    throw new Error("no operation column in the executions table: " + JSON.stringify(headers));
  }

  const readRows = () => evaluate(`(() => {
    const iId = window.__uiCheckIndex("id");
    const iOp = window.__uiCheckIndex("operation");
    const iStatus = window.__uiCheckIndex("status");
    const iFailure = window.__uiCheckIndex("failure code");
    return Array.from(document.querySelectorAll("#executions-body tr")).map((tr) => {
      const cells = Array.from(tr.querySelectorAll("td")).map((td) => td.textContent.trim());
      return {
        id: cells[iId], operation: cells[iOp], status: cells[iStatus], failure: cells[iFailure],
        retry: Array.from(tr.querySelectorAll("button")).some((b) => b.textContent.trim() === "Retry")
      };
    });
  })()`);

  const rows = await readRows();
  console.log("ROWS=" + JSON.stringify(rows));

  // 1. Operation text shows in the table.
  for (const row of rows) {
    if (!row.operation) throw new Error("empty operation cell for execution " + row.id);
  }
  const operations = Array.from(new Set(rows.map((row) => row.operation)));
  console.log("OPERATIONS=" + JSON.stringify(operations));
  const reviewRow = rows.find(
    (row) => row.operation === "workflow.code.review" && row.status === "succeeded");
  if (!reviewRow) {
    throw new Error("no succeeded workflow.code.review row in the table: " + JSON.stringify(rows));
  }
  console.log("OPERATION_CELL=" + reviewRow.operation);

  // 2. Retry exists on failed rows only.
  for (const row of rows) {
    if (row.status === "failed" && !row.retry) {
      throw new Error("failed row has no Retry button: " + JSON.stringify(row));
    }
    if (row.status !== "failed" && row.retry) {
      throw new Error("non failed row has a Retry button: " + JSON.stringify(row));
    }
  }
  console.log("RETRY_FAILED_ONLY=true");

  const sectionHtml = await evaluate(`document.getElementById("view-executions").outerHTML`);
  console.log("SECTION_HTML_BEGIN");
  console.log(String(sectionHtml || "").trim());
  console.log("SECTION_HTML_END");

  const detailState = `(() => {
    const host = document.getElementById("execution-detail");
    if (!host || host.classList.contains("hidden")) return null;
    const stepsTable = document.getElementById("execution-detail-steps");
    const hasEmpty = !!document.getElementById("execution-detail-steps-empty");
    if (!stepsTable && !hasEmpty) return null;
    const values = Array.from(host.querySelectorAll(".detail-value")).map((n) => n.textContent.trim());
    return {
      steps: stepsTable ? stepsTable.querySelectorAll("tbody tr").length : 0,
      stepNames: stepsTable ? Array.from(stepsTable.querySelectorAll("tbody tr td:first-child")).map((td) => td.textContent.trim()) : [],
      labels: Array.from(host.querySelectorAll(".detail-label")).map((n) => n.textContent.trim()),
      values: values,
      attempts: values.find((v) => v.indexOf(" / ") > 0) || "",
      text: host.innerText
    };
  })()`;

  // 3. Click the code review row and read the detail panel steps.
  await evaluate(`window.__uiCheckClickRow(${JSON.stringify(reviewRow.id)})`);
  const detail = await waitFor(detailState, "execution detail panel with steps");
  console.log("DETAIL_LABELS=" + JSON.stringify(detail.labels));
  console.log("DETAIL_VALUES=" + JSON.stringify(detail.values));
  console.log("DETAIL_STEP_COUNT=" + detail.steps);
  console.log("DETAIL_STEP_NAMES=" + JSON.stringify(detail.stepNames));
  if (!(detail.steps >= 2)) {
    throw new Error("detail panel does not show the workflow steps: " + JSON.stringify(detail));
  }
  if (detail.stepNames.join(",") !== "review,report") {
    throw new Error("unexpected step names in detail panel: " + JSON.stringify(detail.stepNames));
  }
  if (!detail.values.includes("workflow.code.review")) {
    throw new Error("detail panel does not show the operation: " + JSON.stringify(detail.values));
  }
  if (!detail.text.includes("No parent or child execution link is stored")) {
    throw new Error("detail panel does not state the parent/child link limit: " + detail.text);
  }
  console.log("DETAIL_OPERATION_SHOWN=true");
  console.log("DETAIL_STEPS_SHOWN=true");

  // 4. Error text with HTML is rendered as text, not elements.
  const failedRow = rows.find((row) => row.status === "failed");
  if (!failedRow) throw new Error("no failed row available for the escaping check");
  await evaluate(`window.__uiCheckClickRow(${JSON.stringify(failedRow.id)})`);
  const escape = await waitFor(`(() => {
    const host = document.getElementById("execution-detail");
    const errorNode = document.getElementById("execution-detail-error");
    if (!host || !errorNode) return null;
    return {
      images: host.querySelectorAll("img").length,
      scripts: host.querySelectorAll("script").length,
      errorText: errorNode.textContent,
      open: !host.classList.contains("hidden")
    };
  })()`, "detail panel error text");
  console.log("ESCAPE_IMAGES=" + escape.images);
  console.log("ESCAPE_ERROR_TEXT=" + JSON.stringify(escape.errorText));
  if (!escape.open) throw new Error("detail panel closed before the escaping check");
  if (escape.images !== 0 || escape.scripts !== 0) {
    throw new Error("server error text became HTML in the detail panel: " + JSON.stringify(escape));
  }
  if (!escape.errorText.includes("<img")) {
    throw new Error("error text was not shown as text: " + JSON.stringify(escape.errorText));
  }
  console.log("ESCAPE_AS_TEXT=true");

  // Screenshot: reopen the tab, show the code review detail and keep it open.
  await openExecutionsTab(true);
  await evaluate(`window.__uiCheckClickRow(${JSON.stringify(reviewRow.id)})`);
  await waitFor(`(() => {
    const host = document.getElementById("execution-detail");
    if (!host || host.classList.contains("hidden")) return null;
    const stepsTable = document.getElementById("execution-detail-steps");
    if (!stepsTable) return null;
    return {
      visible: !document.getElementById("view-executions").classList.contains("hidden"),
      steps: stepsTable.querySelectorAll("tbody tr").length
    };
  })()`, "detail panel visible in the executions view");
  await evaluate(`(() => {
    const host = document.getElementById("execution-detail");
    if (host) host.scrollIntoView({ block: "start" });
    return true;
  })()`);
  await sleep(400);
  await takeScreenshot();

  // 5. Retry on the failed row reloads the list and the open detail panel.
  await evaluate(`window.__uiCheckClickRow(${JSON.stringify(failedRow.id)})`);
  const beforeRetry = await waitFor(detailState, "failed row detail before Retry");
  console.log("DETAIL_ATTEMPTS_BEFORE=" + beforeRetry.attempts);
  const failedBefore = await evaluate(`(() => {
    const row = window.__uiCheckRow(${JSON.stringify(failedRow.id)});
    if (!row) return null;
    const cells = Array.from(row.querySelectorAll("td")).map((td) => td.textContent.trim());
    return {
      id: cells[window.__uiCheckIndex("id")],
      status: cells[window.__uiCheckIndex("status")],
      attempt: cells[window.__uiCheckIndex("attempt")]
    };
  })()`);
  if (!failedBefore) throw new Error("failed row disappeared before Retry");
  console.log("FAILED_ROW_BEFORE=" + JSON.stringify(failedBefore));

  await evaluate(`(() => {
    const row = window.__uiCheckRow(${JSON.stringify(failedRow.id)});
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
        const tr = window.__uiCheckRow(${JSON.stringify(failedRow.id)});
        if (!tr) return null;
        const cells = Array.from(tr.querySelectorAll("td")).map((td) => td.textContent.trim());
        return {
          id: cells[window.__uiCheckIndex("id")],
          status: cells[window.__uiCheckIndex("status")],
          attempt: cells[window.__uiCheckIndex("attempt")]
        };
      })()`);
      if (row && (row.attempt !== failedBefore.attempt || row.status !== failedBefore.status)) {
        return row;
      }
    }
    throw new Error("row did not change after Retry; last row: " + JSON.stringify(row));
  })();
  console.log("FAILED_ROW_AFTER=" + JSON.stringify(failedAfter));
  console.log("RETRY_CHANGED=" + (failedAfter.attempt !== failedBefore.attempt || failedAfter.status !== failedBefore.status));

  const detailAfterRetry = await (async () => {
    const deadline = Date.now() + timeoutMs;
    let state = null;
    while (Date.now() < deadline) {
      state = await evaluate(detailState);
      if (state && state.text.includes(failedRow.id)
          && state.attempts && state.attempts !== beforeRetry.attempts) {
        return state;
      }
      await sleep(150);
    }
    throw new Error("detail panel did not reload after Retry; last state: " + JSON.stringify(state));
  })();
  console.log("DETAIL_ATTEMPTS_AFTER=" + detailAfterRetry.attempts);
  console.log("DETAIL_RELOADED_AFTER_RETRY=true");

  ws.close();
  return 0;
}

main().then((code) => process.exit(code)).catch((err) => {
  console.error("UI_CHECK_FAILED: " + (err && err.stack ? err.stack : String(err)));
  process.exit(1);
});
