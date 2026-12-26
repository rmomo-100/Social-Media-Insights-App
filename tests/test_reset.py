from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from smd.pipeline import Report
from smd.schema import add_keys
from smd.sheets_sync import SheetsStore
from smd.store import LocalStore


def data(client):
    return add_keys(pd.DataFrame([{"client_id": client, "platform": "TikTok", "record_type": "daily_metric",
                                   "date": "2026-01-01", "metric": "views", "value": 20}]))


def button(app, label):
    return next(b for b in app.button if b.label == label)


def test_reset_requires_confirmation_and_preserves_other_client(tmp_path, monkeypatch):
    monkeypatch.setenv("SMD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SMD_OWNER_MODE", "1")
    monkeypatch.setenv("SMD_CLIENT", "first")
    store = LocalStore(str(tmp_path))
    store.save("first", data("first"))
    store.save("second", data("second"))
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "app.py")
    app.session_state["result"] = (data("first"), Report(detected=[("a", "a", "TikTok", 1)],
                                                         platforms_found=["TikTok"]), "first")
    app.run(timeout=30)
    button(app, "Reset dashboard").click().run(timeout=30)
    assert not app.exception
    assert any("permanently" in w.value.lower() and "first" in w.value for w in app.warning)
    assert not store.load("first").empty
    button(app, "Confirm reset").click().run(timeout=30)
    assert not app.exception
    assert store.load("first").empty
    assert not store.load("second").empty
    assert "result" not in app.session_state
    assert app.session_state["uploader_generation"] == 1
    assert any("Reset complete" in s.value for s in app.success)


def test_cancel_and_changing_client_do_not_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("SMD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SMD_OWNER_MODE", "1")
    monkeypatch.setenv("SMD_CLIENT", "first")
    store = LocalStore(str(tmp_path))
    store.save("first", data("first"))
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "app.py").run(timeout=30)
    button(app, "Reset dashboard").click().run(timeout=30)
    button(app, "Cancel").click().run(timeout=30)
    assert not store.load("first").empty
    button(app, "Reset dashboard").click().run(timeout=30)
    app.text_input[0].set_value("second").run(timeout=30)
    assert not store.load("first").empty
    assert not any(b.label == "Confirm reset" for b in app.button)


def test_local_reset_rejects_colliding_client_paths(tmp_path):
    store = LocalStore(str(tmp_path))
    store.save("other_", data("other_"))
    with pytest.raises(ValueError, match="different client"):
        store.delete("other!")
    assert not store.load("other_").empty


def test_reset_failure_leaves_dashboard_and_upload_state_intact(tmp_path, monkeypatch):
    monkeypatch.setenv("SMD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SMD_OWNER_MODE", "1")
    monkeypatch.setenv("SMD_CLIENT", "other!")
    store = LocalStore(str(tmp_path))
    store.save("other_", data("other_"))
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "app.py")
    app.session_state["result"] = (data("other!"), Report(detected=[("a", "a", "TikTok", 1)],
                                                          platforms_found=["TikTok"]), "other!")
    app.run(timeout=30)
    button(app, "Reset dashboard").click().run(timeout=30)
    button(app, "Confirm reset").click().run(timeout=30)
    assert app.exception
    assert "different client" in app.exception[0].message
    assert not store.load("other_").empty
    assert app.session_state["result"][2] == "other!"
    assert "uploader_generation" not in app.session_state


def test_sheet_reset_clears_only_selected_client_rows():
    ws = Mock()
    ws.get_all_values.return_value = [
        ["client_id", "metric", "value"], ["first", "views", "1"], ["first", "likes", "2"],
        ["second", "views", "3"], ["first", "shares", "4"],
    ]
    store = SheetsStore.__new__(SheetsStore)
    store.sh = Mock()
    store.sh.worksheet.return_value = ws
    assert store.delete("first") is True
    ws.batch_clear.assert_called_once_with(["A2:C3", "A5:C5"])
