# Round 149 GUI evidence

Five full launch and shutdown cycles. Isolated data directory per cycle, never the founder's real `%LOCALAPPDATA%\INQORIS`. Visible pywebview window photographed in each cycle. Switch `CHAOSMIND_LOCAL_UNLIMITED_OPERATIONS=1` for cycles 1-3, unset for cycles 4-5.

Cycle 1:
- launcher pid 52961, backend pid 30260, port 53040
- start 2026-12-30T08:26:08+05:30, end 2026-12-30T08:26:22+05:30
- peak backend memory 46276608 bytes
- execution id e341d60b-3f51-4e49-9d5f-85dfadea2317, quota_exempt true
- clean shutdown yes, no orphan process, no stale desktop.session, lock released yes

Cycle 2:
- launcher pid 53023, backend pid 30792, port 49690
- start 2026-12-30T08:26:22+05:30, end 2026-12-30T08:26:34+05:30
- peak backend memory 45699072 bytes
- execution id c83e15ff-ada1-4e09-85fb-00be8978667b, quota_exempt true
- clean shutdown yes, no orphan process, no stale desktop.session, lock released yes

Cycle 3:
- launcher pid 53087, backend pid 43052, port 57581
- start 2026-12-30T08:26:34+05:30, end 2026-12-30T08:26:47+05:30
- peak backend memory 45989888 bytes
- execution id 92fb0fc1-ac63-487d-8343-f4a83a1fcf4c, quota_exempt true
- clean shutdown yes, no orphan process, no stale desktop.session, lock released yes

Cycle 4:
- launcher pid 53144, backend pid 27504, port 58999
- start 2026-12-30T08:26:47+05:30, end 2026-12-30T08:26:59+05:30
- peak backend memory 46194688 bytes
- execution id 0489c975-9027-4ed8-8937-7bb17baedb0d, quota_exempt false (empty progress_json)
- clean shutdown yes, no orphan process, no stale desktop.session, lock released yes

Cycle 5:
- launcher pid 53205, backend pid 43288, port 59236
- start 2026-12-30T08:26:59+05:30, end 2026-12-30T08:27:11+05:30
- peak backend memory 45903872 bytes
- execution id e223ef28-f5a1-4a06-99fa-85f1d4db2fc7, quota_exempt false (empty progress_json)
- clean shutdown yes, no orphan process, no stale desktop.session, lock released yes

Each cycle's execution was sent by an HTTP request carrying the launcher-issued token read from desktop.session. The window was photographed, not clicked.

In-window verification cycle:
- Command used inside the window via pywebview evaluate_js:
  (function() { var xhr = new XMLHttpRequest(); xhr.open('POST','/api/auth/register',false); xhr.setRequestHeader('Content-Type','application/json'); xhr.send(JSON.stringify({username:'uiuser'+Date.now(), email:'ui'+Date.now()+'@example.com', password:'password123'})); var reg = JSON.parse(xhr.responseText); var xhr2 = new XMLHttpRequest(); xhr2.open('POST','/api/projects',false); xhr2.setRequestHeader('Authorization','Bearer '+reg.token); xhr2.setRequestHeader('Content-Type','application/json'); xhr2.send(JSON.stringify({name:'P',slug:'p',visibility:'public'})); var proj = JSON.parse(xhr2.responseText); var xhr3 = new XMLHttpRequest(); xhr3.open('POST','/api/projects/'+proj.id+'/executions',false); xhr3.setRequestHeader('Authorization','Bearer '+reg.token); xhr3.setRequestHeader('Content-Type','application/json'); xhr3.setRequestHeader('X-Inqoris-Desktop-Session', window.__inqorisDesktopSession || ''); xhr3.send(JSON.stringify({domain:'engineering',request:{data:'run'},idempotency_key:'ui-1'})); return JSON.stringify({token: window.__inqorisDesktopSession, exec: xhr3.responseText}); })()
- Output: execution id 84c58a0a-6eb6-4b49-a4a0-ec2bb336c9c9, quota_exempt true.

Screenshots: cycle1/window.png ... cycle5/window.png.

Note: desktop.log.tail.txt files were empty in all five cycles because the launcher wrote no desktop.log entries; those placeholder files were removed.
