import os

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from vdi_model_detect.core.credentials import protect_secret, unprotect_secret
from vdi_model_detect.ui.main_window import MainWindow


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


def test_dpapi_roundtrip():
    protected = protect_secret("sk-test-roundtrip")
    assert protected
    assert "sk-test-roundtrip" not in protected
    assert unprotect_secret(protected) == "sk-test-roundtrip"


def test_invalid_saved_secret_is_ignored():
    assert unprotect_secret("invalid-base64!") == ""
    assert unprotect_secret("") == ""


def test_window_remembers_and_clears_encrypted_credentials(
    tmp_path, monkeypatch, qt_app
):
    monkeypatch.delenv("VDI_API_BASE_URL", raising=False)
    monkeypatch.delenv("VDI_API_KEY", raising=False)
    settings_path = tmp_path / "settings.ini"
    settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
    window = MainWindow(settings)
    window.url_edit.setText("http://localhost:8000/v1")
    window.key_edit.setText("sk-test-memory")
    window._save_settings()
    settings.sync()

    protected = str(settings.value("api_key_protected"))
    assert protected
    assert "sk-test-memory" not in protected
    assert "sk-test-memory" not in settings_path.read_text(encoding="utf-8")

    reopened_settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
    reopened = MainWindow(reopened_settings)
    assert reopened.url_edit.text() == "http://localhost:8000/v1"
    assert reopened.key_edit.text() == "sk-test-memory"

    reopened.key_edit.clear()
    reopened._save_settings()
    reopened_settings.sync()
    assert not reopened_settings.contains("api_key_protected")

    cleared = MainWindow(QSettings(str(settings_path), QSettings.Format.IniFormat))
    assert cleared.key_edit.text() == ""
    window.deleteLater()
    reopened.deleteLater()
    cleared.deleteLater()
