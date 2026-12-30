import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
HARNESS = ROOT / "scripts" / "round163_real_input.py"


def test_harness_uses_sendinput():
    source = HARNESS.read_text(encoding="utf-8")
    assert "SendInput" in source


def test_harness_does_not_use_evaluate_js_for_actions():
    source = HARNESS.read_text(encoding="utf-8")
    assert "window.__inqorisDesktopSession" not in source
    assert "PostMessage" not in source
    assert "load_url" not in source


def test_every_action_records_foreground_check():
    source = HARNESS.read_text(encoding="utf-8")
    assert source.count('"foreground_ok_before"') >= 9


def test_harness_does_not_run_gui_in_ci():
    assert HARNESS.is_file()
