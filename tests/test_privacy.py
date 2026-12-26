"""Two public visitors must never see, change or delete each other's data."""
import os
from pathlib import Path

from streamlit.testing.v1 import AppTest

from tests.test_pipeline import FACEBOOK, TIKTOK, YT

APP = Path(__file__).resolve().parent.parent / "app.py"


def click(app, label):
    next(b for b in app.button if b.label == label).click().run(timeout=60)
    assert not app.exception


def build(app, text):
    app.file_uploader[0].upload("export.csv", text.encode(), "text/csv").run(timeout=30)
    click(app, "Build dashboard")
    return set(app.session_state["result"][0].platform)


def test_visitors_are_isolated_and_nothing_is_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("SMD_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SMD_OWNER_MODE", raising=False)
    a, b = AppTest.from_file(APP).run(timeout=30), AppTest.from_file(APP).run(timeout=30)
    assert build(a, YT) == {"YouTube"}
    assert build(b, FACEBOOK) == {"Facebook"}
    assert not a.text_input  # no Client ID or Google Sheet box
    click(b, "Reset dashboard")
    click(b, "Confirm reset")
    assert "result" not in b.session_state
    a.run(timeout=30)
    assert set(a.session_state["result"][0].platform) == {"YouTube"}
    assert os.listdir(tmp_path) == []


def test_one_visitor_can_still_add_a_second_platform(tmp_path, monkeypatch):
    monkeypatch.setenv("SMD_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SMD_OWNER_MODE", raising=False)
    a = AppTest.from_file(APP).run(timeout=30)
    build(a, YT)
    assert build(a, TIKTOK) == {"TikTok", "YouTube"}
