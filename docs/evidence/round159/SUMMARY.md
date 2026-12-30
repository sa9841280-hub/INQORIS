# Round 159 screenshot evidence

The INQORIS desktop window was resized by a script (SetWindowPos) and captured with CopyFromScreen over the INQORIS process window rectangle. No DevTools or debug window was used. The window title INQORIS is visible in each capture.

| File | Size (bytes) | SHA-256 | What it shows |
| --- | --- | --- | --- |
| `window-1200x800.png` | 53523 | `44c1620a8cf3461343419119784f668488a9479dbbf522b52210d253ac30e8c1` | Sign-in page at 1200x800. |
| `window-800x600.png` | 29811 | `0471e86593855116475563355b9943047329cd8ddd397671d693a86422afe6e1` | Sign-in page at 800x600; no column is cut off. |
| `workspace-1200x800.png` | 59698 | `101ffaf37ea45c1fc6848b25543755c087b1912fc5b966671146336d3d5ccf74` | INQORIS window at 1200x800 after the sign-in step; confirm it shows the workspace. |
