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
import os from "node:os";
import path from "node:path";
import net from "node:net";
import http from "node:http";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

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
let cdpBase = args.cdp || process.env.UI_CHECK_CDP || "http://127.0.0.1:9222";
let pageUrl = args.url || process.env.UI_CHECK_URL;
let project = args.project || process.env.UI_CHECK_PROJECT;
let user = args.user || process.env.UI_CHECK_USER;
let password = args.password || process.env.UI_CHECK_PASSWORD;
let screenshotPath = args.screenshot || process.env.UI_CHECK_SCREENSHOT || null;
const timeoutMs = Number(args.timeout || 30000);

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const children = [];
process.on("exit", () => {
  for (const child of children) {
    try { child.kill(); } catch (err) { /* already gone */ }
  }
});

function freePort() {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.once("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const port = probe.address().port;
      probe.close(() => resolve(port));
    });
  });
}

function httpRequest(method, url, body, token) {
  return new Promise((resolve, reject) => {
    const payload = body === undefined ? null : Buffer.from(JSON.stringify(body));
    const headers = { Accept: "application/json" };
    if (payload) {
      headers["Content-Type"] = "application/json";
      headers["Content-Length"] = String(payload.length);
    }
    if (token) headers.Authorization = "Bearer " + token;
    const req = http.request(url, { method, headers }, (res) => {
      let text = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => { text += chunk; });
      res.on("end", () => resolve({ status: res.statusCode, text }));
    });
    req.on("error", reject);
    req.setTimeout(20000, () => req.destroy(new Error("request timeout: " + method + " " + url)));
    if (payload) req.write(payload);
    req.end();
  });
}

async function waitForHttp(url, label, limitMs) {
  const deadline = Date.now() + (limitMs || 60000);
  let last = "";
  while (Date.now() < deadline) {
    try {
      const res = await httpRequest("GET", url);
      if ((res.status >= 200 && res.status < 400) || res.status === 404 || res.status === 401) return true;
      last = "status " + res.status;
    } catch (err) {
      last = String(err && err.message ? err.message : err);
    }
    await sleep(200);
  }
  throw new Error("timeout waiting for " + label + "; last error: " + last);
}

function findChrome() {
  const candidates = [
    process.env.UI_CHECK_CHROME,
    process.env.CHROME_PATH,
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  ].filter(Boolean);
  for (const candidate of candidates) {
    try { if (fs.existsSync(candidate)) return candidate; } catch (err) { /* skip */ }
  }
  return null;
}

/* Start a real server on a temp database, seed two runs, then start Chrome.
 * "node scripts/ui_check.mjs" with no arguments runs this path. */
async function bootstrap() {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const repoRoot = path.resolve(here, "..");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "inqoris-ui-check-"));
  const dbPath = path.join(tmp, "platform.db");
  const storageDir = path.join(tmp, "uploads");
  const analysisRoot = path.join(tmp, "analysis");
  const srcDir = path.join(analysisRoot, "src");
  const outDir = path.join(analysisRoot, "out");
  fs.mkdirSync(srcDir, { recursive: true });
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(srcDir, "sample.py"),
    "def check(value):\n    if value is None:\n        raise ValueError('missing')\n    return value\n");

  const port = await freePort();
  const env = Object.assign({}, process.env, {
    CHAOSMIND_ANALYSIS_ROOTS: analysisRoot,
    PYTHONPATH: [path.join(repoRoot, "src"), process.env.PYTHONPATH || ""]
      .filter(Boolean).join(path.delimiter),
  });
  const python = process.env.UI_CHECK_PYTHON || process.env.PYTHON || "python";
  const serverCode = "from chaosmind.collab.server import serve\n" +
    "serve(db_path=" + JSON.stringify(dbPath) +
    ", storage_dir=" + JSON.stringify(storageDir) +
    ", host='127.0.0.1', port=" + port + ")\n";
  const server = spawn(python, ["-c", serverCode],
    { cwd: repoRoot, env, stdio: ["ignore", "pipe", "pipe"] });
  children.push(server);
  let serverLog = "";
  server.stdout.on("data", (chunk) => { serverLog += chunk.toString(); });
  server.stderr.on("data", (chunk) => { serverLog += chunk.toString(); });
  const base = "http://127.0.0.1:" + port;
  try {
    await waitForHttp(base + "/", "platform server on the temp database", 60000);
  } catch (err) {
    throw new Error(err.message + "\nserver output:\n" + serverLog);
  }

  const call = async (method, pathname, body, token) => {
    const res = await httpRequest(method, base + pathname, body, token);
    if (res.status < 200 || res.status >= 300) {
      throw new Error(method + " " + pathname + " -> " + res.status + " " + res.text);
    }
    return res.text ? JSON.parse(res.text) : null;
  };

  const username = "uicheck";
  const secret = "password123";
  const reg = await call("POST", "/api/auth/register",
    { username, email: "uicheck@example.com", password: secret });
  const token = reg.token;
  const proj = await call("POST", "/api/projects",
    { name: "UI Check Project", visibility: "private" }, token);
  const review = await call("POST", "/api/projects/" + proj.id + "/executions",
    { domain: "software_debugging", request: { root: srcDir, out_dir: outDir, files: [] },
      idempotency_key: "ui-check-review", operation: "workflow.code.review" }, token);
  await call("POST", "/api/executions/" + review.id + "/run", {}, token);
  const htmlKey = "<img src=x onerror=alert(1)>";
  const failed = await call("POST", "/api/projects/" + proj.id + "/executions",
    { domain: "software_debugging", request: { [htmlKey]: 1 },
      idempotency_key: "ui-check-failed", max_attempts: 1 }, token);
  await call("POST", "/api/executions/" + failed.id + "/run", {}, token);

  const chromePath = findChrome();
  if (!chromePath) {
    throw new Error("Chrome not found; set UI_CHECK_CHROME to the browser path");
  }
  const cdpPort = await freePort();
  const profile = path.join(tmp, "chrome-profile");
  const chrome = spawn(chromePath, [
    "--headless=new", "--remote-debugging-port=" + cdpPort,
    "--user-data-dir=" + profile, "--no-first-run", "--disable-gpu",
    "--no-sandbox", "--disable-dev-shm-usage",
    "about:blank",
  ], { stdio: "ignore" });
  children.push(chrome);
  await waitForHttp("http://127.0.0.1:" + cdpPort + "/json/version", "Chrome debug port", 60000);

  cdpBase = "http://127.0.0.1:" + cdpPort;
  pageUrl = base;
  project = proj.id;
  user = username;
  password = secret;
  if (!screenshotPath) screenshotPath = path.join(tmp, "executions-lineage.png");
  console.log("BOOTSTRAP_DB=" + dbPath);
  console.log("BOOTSTRAP_URL=" + pageUrl);
}


async function main() {
  if (!pageUrl) {
    await bootstrap();
  } else if (!project || !user || !password) {
    console.error("missing --project, --user or --password");
    process.exit(2);
  }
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
  if (detail.text.includes("No parent or child execution link is stored")) {
    throw new Error("the old parent/child gap sentence is still in the detail panel: " + detail.text);
  }
  if (!detail.labels.includes("parent")) {
    throw new Error("detail panel has no parent line: " + JSON.stringify(detail.labels));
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


  // 6. Start a root run and a child run from the form, then check the lineage.
  await openExecutionsTab(true);
  await evaluate(`(() => {
    const input = document.getElementById("execution-create-project");
    input.value = ${JSON.stringify(project)};
    input.dispatchEvent(new Event("input", { bubbles: true }));
    return true;
  })()`);
  await waitFor(
    `document.querySelectorAll("#execution-create-operation option").length > 0`,
    "operation options from the registry");
  const formOperations = await evaluate(
    `Array.from(document.querySelectorAll("#execution-create-operation option")).map((o) => o.value)`);
  console.log("FORM_OPERATIONS=" + JSON.stringify(formOperations));
  if (formOperations.indexOf("workflow.execution") < 0) {
    throw new Error("workflow.execution missing from the operation select: " + JSON.stringify(formOperations));
  }

  const submitForm = async (parentId) => {
    await evaluate(`(() => {
      document.getElementById("execution-create-parent").value = ${JSON.stringify(parentId || "")};
      document.getElementById("execution-create-form").requestSubmit();
      return true;
    })()`);
    const text = await waitFor(`(() => {
      const box = document.getElementById("execution-create-message");
      if (!box) return null;
      if ((box.className || "").includes("error") && box.textContent) {
        throw new Error("create form error: " + box.textContent);
      }
      return box.textContent && box.textContent.indexOf("Started run ") === 0 ? box.textContent : null;
    })()`, "create form success message");
    return text.replace("Started run ", "").replace(".", "").trim();
  };

  const rootId = await submitForm("");
  console.log("ROOT_CREATED=" + rootId);
  await waitFor(`!!window.__uiCheckRow(${JSON.stringify(rootId)})`, "root row in the table");
  await waitFor(`(() => {
    const host = document.getElementById("execution-detail");
    return !!host && !host.classList.contains("hidden") && host.innerText.indexOf(${JSON.stringify(rootId)}) >= 0;
  })()`, "root execution detail open");

  const childId = await submitForm(rootId);
  console.log("CHILD_CREATED=" + childId);
  await waitFor(`!!window.__uiCheckRow(${JSON.stringify(childId)})`, "child row in the table");

  await evaluate(`window.__uiCheckClickRow(${JSON.stringify(childId)})`);
  const parentLine = await waitFor(`(() => {
    const node = document.getElementById("execution-detail-parent");
    if (!node) return null;
    const text = node.textContent.trim();
    return text === ${JSON.stringify(rootId)} ? text : null;
  })()`, "child parent line showing the root id");
  console.log("CHILD_PARENT_LINE=" + parentLine);

  await evaluate(`window.__uiCheckClickRow(${JSON.stringify(rootId)})`);
  const childrenState = await waitFor(`(() => {
    const table = document.getElementById("execution-detail-children");
    if (!table) return null;
    const rows = Array.from(table.querySelectorAll("tbody tr")).map((tr) =>
      Array.from(tr.querySelectorAll("td")).map((td) => td.textContent.trim()));
    return rows.length ? { count: rows.length, rows } : null;
  })()`, "children table on the root run");
  console.log("CHILDREN_COUNT=" + childrenState.count);
  console.log("CHILDREN_ROWS=" + JSON.stringify(childrenState.rows));
  if (childrenState.count !== 1) {
    throw new Error("expected exactly one child row: " + JSON.stringify(childrenState));
  }
  if (childrenState.rows[0][0] !== childId) {
    throw new Error("children table id is not the child id: " + JSON.stringify(childrenState.rows[0]));
  }
  const lineageText = await evaluate(`document.getElementById("execution-detail").innerText`);
  if (String(lineageText).includes("No parent or child execution link is stored")) {
    throw new Error("the old gap sentence is still in the detail panel");
  }
  console.log("OLD_SENTENCE_GONE=true");

  await evaluate(`(() => {
    const host = document.getElementById("execution-detail");
    if (host) host.scrollIntoView({ block: "start" });
    return true;
  })()`);
  await sleep(300);
  await takeScreenshot();
  console.log("LINEAGE_SHOWN=true");
  console.log("UI_EXIT=0");

  ws.close();
  return 0;
}


main().then((code) => process.exit(code)).catch((err) => {
  console.error("UI_CHECK_FAILED: " + (err && err.stack ? err.stack : String(err)));
  process.exit(1);
});
