"""Tiny sample application for the INQORIS static review demo."""

import os
import subprocess


# Planted defect 1: hardcoded secret value.
API_TOKEN = "FAKE_EXAMPLE_ONLY_hardcoded_token"


def run_shell_command(user_input):
    # Planted defect 2: subprocess with shell=True.
    subprocess.run("echo " + user_input, shell=True, check=True)


def calculate(expression):
    # Planted defect 3: unsafe eval.
    return eval(expression)


def load_user(name):
    # Planted defect 4: SQL injection in a query string.
    query = "SELECT * FROM users WHERE name = '%s'" % name
    return query


def safe_divide(left, right):
    try:
        return left / right
    except Exception:
        # Planted defect 5: swallowed exception.
        return None
PY