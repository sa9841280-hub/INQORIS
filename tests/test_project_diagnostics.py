import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from chaosmind.analysis.project_diagnostics import analyze_project
from chaosmind.collab import operations


class TestProjectDiagnostics(unittest.TestCase):
    def test_syntax_error_detected(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "bad.py"), "w", encoding="utf-8") as handle:
                handle.write("def f(\n")
            with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
                handle.write("# x\n")
            with open(os.path.join(root, "pyproject.toml"), "w", encoding="utf-8") as handle:
                handle.write('[project]\nname = "x"\n')
            result = analyze_project(root)
            cats = [f["category"] for f in result["findings"]]
            self.assertIn("syntax_error", cats)

    def test_clean_project_no_findings(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "a.py"), "w", encoding="utf-8") as handle:
                handle.write("def a():\n    return 1\n")
            with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
                handle.write("# x\n")
            with open(os.path.join(root, "pyproject.toml"), "w", encoding="utf-8") as handle:
                handle.write('[project]\nname = "x"\ndependencies = []\n')
            with open(os.path.join(root, "config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"a": 1}\n')
            result = analyze_project(root)
            self.assertEqual(result["summary"]["findings"], 0)

    def test_declared_dependency_not_installed_no_finding(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "a.py"), "w", encoding="utf-8") as handle:
                handle.write("import requests\n\ndef a():\n    return 1\n")
            with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
                handle.write("# x\n")
            with open(os.path.join(root, "requirements.txt"), "w", encoding="utf-8") as handle:
                handle.write("requests==2.0\n")
            result = analyze_project(root)
            self.assertEqual(result["summary"]["findings"], 0)

    def test_repeated_missing_import_one_finding(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "a.py"), "w", encoding="utf-8") as handle:
                handle.write("import missing_mod\nimport missing_mod\nimport missing_mod\n")
            with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
                handle.write("# x\n")
            with open(os.path.join(root, "pyproject.toml"), "w", encoding="utf-8") as handle:
                handle.write('[project]\nname = "x"\ndependencies = []\n')
            result = analyze_project(root)
            findings = [f for f in result["findings"]
                        if f["category"] == "unresolved_local_reference"]
            self.assertEqual(len(findings), 1)

    def test_undeclared_import_flagged(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "a.py"), "w", encoding="utf-8") as handle:
                handle.write("import totally_unknown_pkg\n")
            with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as handle:
                handle.write("# x\n")
            with open(os.path.join(root, "pyproject.toml"), "w", encoding="utf-8") as handle:
                handle.write('[project]\nname = "x"\ndependencies = []\n')
            result = analyze_project(root)
            cats = [f["category"] for f in result["findings"]]
            self.assertIn("unresolved_local_reference", cats)
            self.assertTrue(any("rule:" in f["message"] for f in result["findings"]))

    def test_operations_registered(self):
        names = operations.names()
        self.assertIn("project.structure.summary", names)
        self.assertIn("project.diagnostics", names)
        self.assertIn("project.diagnostics.report", names)
        self.assertIn("workflow.project.diagnostics", names)

    def test_evaluation_runner_perfect(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        script = os.path.join(repo_root, "scripts", "evaluate_project_diagnostics.py")
        proc = subprocess.run(
            [sys.executable, script],
            cwd=repo_root, capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("precision=1.000 recall=1.000", proc.stdout)


if __name__ == "__main__":
    unittest.main()