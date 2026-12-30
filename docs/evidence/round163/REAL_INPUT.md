# Round 163 real input

All actions below were performed with SendInput from ctypes in the running pywebview window. evaluate_js was used only to read values and coordinates.

## setup seed data

- foreground_ok_before: None
- result: seeded user dbguser3 from debugapi2_data

## a login

- foreground_ok_before: True
- coordinates: {"selector": "#login-form button[type='submit']", "css": {"left": 50, "top": 317, "width": 261.328125, "height": 40}, "screen": [240, 420]}
- result: reached workspace: True

## b tab order

- foreground_ok_before: True
- tab_stops: [{"stop": 1, "id": "", "tag": "BUTTON", "text": "Discover"}, {"stop": 2, "id": "", "tag": "BUTTON", "text": "Projects"}, {"stop": 3, "id": "", "tag": "BUTTON", "text": "Executions"}, {"stop": 4, "id": "", "tag": "BUTTON", "text": "Organizations"}, {"stop": 5, "id": "", "tag": "BUTTON", "text": "Autonomous"}, {"stop": 6, "id": "", "tag": "BUTTON", "text": "Knowledge"}, {"stop": 7, "id": "", "tag": "BUTTON", "text": "Templates"}, {"stop": 8, "id": "", "tag": "BUTTON", "text": "Relationships"}, {"stop": 9, "id": "", "tag": "BUTTON", "text": "Reviews"}, {"stop": 10, "id": "", "tag": "BUTTON", "text": "Network"}, {"stop": 11, "id": "", "tag": "BUTTON", "text": "Federation"}, {"stop": 12, "id": "", "tag": "BUTTON", "text": "Search"}]
- result: recorded 12 tab stops

## c keyboard tab activation

- foreground_ok_before: True
- result: activated tab: Reports

## d create project

- foreground_ok_before: True
- coordinates: {"selector": "form#create-project-form input[name='name']", "css": {"left": 33, "top": 309, "width": 185, "height": 39}, "screen": [185, 411]}
- project_name: Round163Project
- db row: ('b1310568d3c68e1e38ab35459c1085a5', 'Round163Project')
- result: submitted project Round163Project

## e start operation

- foreground_ok_before: True
- coordinates: {"selector": "#execution-create-form button[type='submit']", "css": {"left": 827, "top": 439, "width": 92.59375, "height": 40}, "screen": [933, 542]}
- execution_id: 00f96b49-6f55-4a46-a0d0-c464ac4f5e38
- ui_row_text: 00f96b49-6f55-4a46-a0d0-c464ac4f5e38workflow.executionsucceeded02026-12-30T11:42:47Z-
- create_message: Started run b625ac3d-023b-47d4-b40e-164423f25f21.
- db row: ('00f96b49-6f55-4a46-a0d0-c464ac4f5e38', 'succeeded', 'workflow.execution')
- result: started execution 00f96b49-6f55-4a46-a0d0-c464ac4f5e38

## f open execution detail

- foreground_ok_before: True
- coordinates: {"selector": "#executions-body tr", "css": {"left": 33, "top": 648.5, "width": 903, "height": 59}, "screen": [544, 761]}
- result: detail text: Execution b625ac3d-023b-47d4-b40e-164423f25f21Closeidb625ac3d-023b-47d4-b40e-164423f25f21operationworkflow.executionstatussucceededattempts0 / 3failure code-error-Stepsno stepsparentnoneChildrenno chi

## g switch theme

- foreground_ok_before: False
- foreground_fixed: true, ok_after_fix: True
- coordinates: {"selector": ".theme-toggle", "css": {"left": 587.5, "top": 15, "width": 100.109375, "height": 36}, "screen": [697, 116]}
- result: theme dark -> light

## h resize by dragging

- foreground_ok_before: True
- result: new rect 1080x740, non-fit elements: 0

## i concurrency setting

- foreground_ok_before: None
- db check: not performed (action not done)
- result: not done: no in-app UI for worker concurrency settings; settings page is not reachable from the main window

## Captures

- a login: action-a-login.png
- b tab order: action-b-tab-order.png
- c keyboard tab activation: action-c-keyboard-tab.png
- d create project: action-d-create-project.png
- e start operation: action-e-start-operation.png
- f open execution detail: action-f-execution-detail.png
- g switch theme: action-g-theme.png
- h resize by dragging: action-h-resize.png
