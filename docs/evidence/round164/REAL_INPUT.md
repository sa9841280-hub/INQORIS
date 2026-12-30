# Round 164 real input

All actions below were performed with SendInput from ctypes in the running pywebview window. evaluate_js was used only to read values and coordinates.

## setup seed data

- foreground_ok_before: None
- result: seeded user dbguser3 from debugapi2_data

## a login

- foreground_ok_before: True
- coordinates: {"selector": "#login-form button[type='submit']", "css": {"left": 50, "top": 317, "width": 261.328125, "height": 40}, "screen": [292, 472]}
- result: reached workspace: True

## d create project

- foreground_ok_before: True
- coordinates: {"selector": "form#create-project-form input[name='name']", "css": {"left": 33, "top": 309, "width": 185, "height": 39}, "screen": [237, 463]}
- project_name: Round164Project
- project_id: 258165be01b6b55edb89ad605882f7ee
- db row: ('258165be01b6b55edb89ad605882f7ee', 'Round164Project')
- result: submitted project Round164Project

## e start operation

- foreground_ok_before: True
- coordinates: {"selector": "#execution-create-form button[type='submit']", "css": {"left": 827, "top": 439, "width": 92.59375, "height": 40}, "screen": [985, 594]}
- execution_id: c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c
- ui_row_text: c7de48a0-6aa3-4e43-bcb0-de37cd38bd0cworkflow.executionsucceeded02026-12-30T12:55:58Z-
- create_message: Started run c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c.
- db row: ('c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c', 'succeeded', 'workflow.execution')
- result: started execution c7de48a0-6aa3-4e43-bcb0-de37cd38bd0c

## f open execution detail

- foreground_ok_before: True
- coordinates: {"selector": "#executions-body tr", "css": {"left": 33, "top": 1334.5, "width": 903, "height": 59}, "screen": [596, 1499]}
- result: detail text: Execution c7de48a0-6aa3-4e43-bcb0-de37cd38bd0cCloseidc7de48a0-6aa3-4e43-bcb0-de37cd38bd0coperationworkflow.executionstatussucceededattempts0 / 3failure code-error-Stepsno stepsparentnoneChildrenno children

## settings concurrency

- foreground_ok_before: False
- foreground_fixed: true, ok_after_fix: True
- coordinates: {"selector": "#save_concurrency", "css": {"left": 29.796875, "top": 376.421875, "width": 134.296875, "height": 29.78125}, "screen": [208, 526]}
- concurrency_info: Saved: 2
- concurrency_value_field: 2
- password_value_length: 11
- saved_value: 2
- result: saved concurrency value: 2

## Captures

- a login: action-a-login.png
- d create project: action-d-create-project.png
- e start operation: action-e-start-operation.png
- f open execution detail: action-f-execution-detail.png
- settings concurrency: action-settings-concurrency.png
