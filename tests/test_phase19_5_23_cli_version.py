"""Phase 19.5.23 CLI version flag and subcommand tests.

The version printed by the CLI must come from the installed package
(``chaosmind.__version__``), not from a separate hardcoded string.

Run:
    CHAOSMIND_RUN_DYNAMIC_FIXTURE_TESTS=0 PYTHONPATH=src python -m unittest tests.test_phase19_5_23_cli_version -v
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import unittest

import chaosmind
from chaosmind import __version__ as PACKAGE_VERSION
from chaosmind.cli import __version__ as CLI_VERSION
from chaosmind.cli import main


def run_cli_in_process(argv):
    buffer = io.StringIO()
    code = None
    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
        try:
            code = main(argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, buffer.getvalue()


def run_cli_process(argv):
    env = os.environ.copy()
    proc = subprocess.run(
        [sys.executable, "-m", "chaosmind"] + list(argv),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    return proc.returncode, proc.stdout, proc.stderr


class CliVersionTests(unittest.TestCase):
    def test_01_version_flag_prints_only_version(self):
        self.assertTrue(PACKAGE_VERSION)
        self.assertEqual(CLI_VERSION, PACKAGE_VERSION)
        for argv in (["--version"], ["-V"], ["version"]):
            with self.subTest(argv=argv):
                code, stdout, stderr = run_cli_process(argv)
                self.assertEqual(code, 0, stderr)
                self.assertEqual(stdout, PACKAGE_VERSION + "\n")
                self.assertEqual(stderr, "")

    def test_02_in_process_version_forms_exit_zero_with_bare_version(self):
        self.assertEqual(CLI_VERSION, chaosmind.__version__)
        self.assertEqual(run_cli_in_process(["--version"]),
                         (0, chaosmind.__version__ + "\n"))
        self.assertEqual(run_cli_in_process(["-V"]),
                         (0, chaosmind.__version__ + "\n"))
        self.assertEqual(run_cli_in_process(["version"]),
                         (0, chaosmind.__version__ + "\n"))

    def test_03_printed_version_is_not_a_separate_hardcoded_string(self):
        # CLI uses the package attribute object directly.
        self.assertIs(CLI_VERSION, chaosmind.__version__)
        code, stdout, _stderr = run_cli_process(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(stdout.strip(), chaosmind.__version__)

    def test_04_existing_subcommands_still_behave_the_same(self):
        code, output = run_cli_in_process(["list-tasks", "--splits", "dev"])
        self.assertEqual(code, 0)
        self.assertIn("dev-easy-00", output)
        code, output = run_cli_in_process(
            ["run-task", "--task", "no-such-task"])
        self.assertEqual(code, 2)
        self.assertIn("unknown task", output)


if __name__ == "__main__":
    unittest.main()
