# Round 162 layout check

Readings and fit checks were taken with window.evaluate_js inside the running pywebview window. Capture used PrintWindow(hwnd, hdc, 2) into a bitmap of the full GetWindowRect size.

## Window and document readings

| Size | requested rect | real GetWindowRect | clientWidth | clientHeight | scrollWidth | innerWidth | outerWidth | devicePixelRatio | screen | non-fit count | widest element |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1200x800 | 1200x800 | 1200x800 | 1184 | 761 | 1184 | 1184 | 1184 | 1 | 1536x864 | 0 | HEADER.topbar right=1184 |
| 1000x700 | 1000x700 | 1000x700 | 984 | 661 | 984 | 984 | 984 | 1 | 1536x864 | 0 | HEADER.topbar right=984 |
| 900x600 | 900x600 | 900x600 | 884 | 561 | 884 | 884 | 884 | 1 | 1536x864 | 0 | HEADER.topbar right=884 |
| 800x600 | 800x600 | 800x600 | 784 | 561 | 784 | 784 | 784 | 1 | 1536x864 | 0 | HEADER.topbar right=784 |

## Non-fitting items

### 1200x800

None.

### 1000x700

None.

### 900x600

None.

### 800x600

None.

## Captures

- signin-1200x800.png: requested 1200x800, GetWindowRect 1200x800, file 63996 bytes
- signin-1000x700.png: requested 1000x700, GetWindowRect 1000x700, file 59995 bytes
- signin-900x600.png: requested 900x600, GetWindowRect 900x600, file 54848 bytes
- signin-800x600.png: requested 800x600, GetWindowRect 800x600, file 53818 bytes
- workspace-1200x800.png: requested 1200x800, GetWindowRect 1200x800, file 99975 bytes
- workspace-1000x700.png: requested 1000x700, GetWindowRect 1000x700, file 88938 bytes
- workspace-900x600.png: requested 900x600, GetWindowRect 900x600, file 72359 bytes
- workspace-800x600.png: requested 800x600, GetWindowRect 800x600, file 70980 bytes
