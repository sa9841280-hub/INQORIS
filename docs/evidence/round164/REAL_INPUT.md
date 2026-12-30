# Round 164 real input

All actions below were performed with SendInput from ctypes in the running pywebview window. evaluate_js was used only to read values and coordinates.

The two execution captures were re-made in Round 165 with real mouse-wheel input. The earlier Round 164 `action-e-start-operation.png` and `action-f-execution-detail.png` did not show the executions row or the detail panel. They are superseded and have been replaced by the captures listed below.

Capture helper: `scripts/capture_printwindow.ps1`. It captures the whole INQORIS window, including the title bar, with `PrintWindow`. It is called from `scripts/round164_real_input.py` and `scripts/round164_recapture_executions.py` as:

```
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/capture_printwindow.ps1 -Hwnd <hwnd> -Out <path>
```

## setup seed data

- foreground_ok_before: None
- result: seeded user dbguser3 from debugapi2_data

## a login

- foreground_ok_before: True
- coordinates: {"selector": "#login-form button[type='submit']", "css": {"left": 50, "top": 317, "width": 261.328125, "height": 40}, "screen": [292, 472]}
- result: reached workspace: True
- capture: action-a-login.png

## d create project

- foreground_ok_before: True
- coordinates: {"selector": "form#create-project-form input[name='name']", "css": {"left": 33, "top": 309, "width": 185, "height": 39}, "screen": [237, 463]}
- project_name: Round164Project
- project_id: 258165be01b6b55edb89ad605882f7ee
- db row: ('258165be01b6b55edb89ad605882f7ee', 'Round164Project')
- result: submitted project Round164Project
- capture: action-d-create-project.png

## e start operation

- foreground_ok_before: True
- coordinates: {"selector": "#execution-create-form button[type='submit']", "css": {"left": 827, "top": 439, "width": 92.59375, "height": 40}, "screen": [985, 594]}
- execution_id: c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c
- ui_row_text: c7de48a0-6aa3-4e43-bcb0-de37cd38bd0cworkflow.executionsucceeded02026-12-30T12:55:58Z-
- create_message: Started run c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c.
- db row: ('c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c', 'succeeded', 'workflow.execution')
- result: started execution c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c
- scroll: mouse wheel over the executions content; 2 wheel steps; scrollY 731
- fit_rect: {"selector": "#executions-body tr", "top": 568.5, "bottom": 627.5, "left": 33, "right": 936, "innerWidth": 984, "innerHeight": 661}
- fit_ok: True
- capture: action-e-start-operation.png
- capture shows: the executions table row with id `c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c` and status `succeeded`, fully inside the window.

## f open execution detail

- foreground_ok_before: True
- coordinates: {"selector": "#executions-body tr", "css": {"left": 33, "top": 568.5, "width": 903, "height": 59}, "screen": [518, 655]}
- result: detail text: Execution c7de48a0-6aa3-4e43-bcb0-de37cd38bd0cCloseidc7de48a0-6aa3-4e43-bcb0-de37cd38bd0coperationworkflow.executionstatussucceededattempts0 / 3failure code-error-Stepsno stepsparentnoneChildrenno children
- scroll: mouse wheel over the executions content; 3 wheel steps; scrollY 1219
- fit_rect: {"selector": "#execution-detail", "top": 173, "bottom": 645, "left": 16, "right": 953, "innerWidth": 984, "innerHeight": 661}
- fit_ok: True
- capture: action-f-execution-detail.png
- capture shows: the open detail panel with `Execution c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c` and status `succeeded`, fully inside the window.

## settings concurrency

- foreground_ok_before: False
- foreground_fixed: true, ok_after_fix: True
- coordinates: {"selector": "#save_concurrency", "css": {"left": 29.796875, "top": 376.421875, "width": 134.296875, "height": 29.78125}, "screen": [208, 526]}
- concurrency_info: Saved: 2
- concurrency_value_field: 2
- password_value_length: 11
- saved_value: 2
- result: saved concurrency value: 2
- capture: action-settings-concurrency.png
- capture shows: the Settings view open from the nav button, "Operations at once 2", and "Saved: 2".

## Captures

- a login: action-a-login.png
- d create project: action-d-create-project.png
- e start operation: action-e-start-operation.png
- f open execution detail: action-f-execution-detail.png
- settings concurrency: action-settings-concurrency.png
