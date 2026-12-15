"""Фоновые команды: прозрачная свёрнутая WinForms-форма, мышь и экран не трогаются."""
import shutil
import subprocess
import time

import pytest

from features import bg_apps

REAL_POPEN = subprocess.Popen       # до заглушки из conftest: форме нужен настоящий процесс
APP = r"C:\Users\Yusuf\Programming\Python\libraries\tests\bg_test_app.ps1"


def _read(path, tries=20):
    for _ in range(tries):
        try:
            return path.read_text(encoding="utf-8-sig")
        except OSError:
            time.sleep(0.1)
    return ""


def test_press_enter_in_hidden_window(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", REAL_POPEN)
    ps1 = tmp_path / "app.ps1"
    shutil.copy(APP, ps1)
    bg = bg_apps.get_bg()
    bg.launch(["conhost", "--headless", "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-File", str(ps1)], "BgTestApp")
    try:
        assert bg_apps.press("BgTestApp", "на кнопку нажми") == "Нажал «нажми» в фоне"
        assert "CLICKED" in _read(tmp_path / "click.log")
        assert bg_apps.enter("BgTestApp", "привет фон") == "Вписал в фоне"
        time.sleep(0.6)
        assert "TEXT=привет фон" in _read(tmp_path / "app.log")
    finally:
        bg.release_all()
        import psutil
        for p in psutil.process_iter(["cmdline"]):
            if "app.ps1" in " ".join(p.info["cmdline"] or []):
                p.kill()


def test_unknown_window_and_parsing():
    assert "не найдено" in bg_apps.press("несуществующее_окно_xyz", "ок")
    assert bg_apps.bg_press("в фоне нажми ок") is not None            # без «в окне» переспрашивает
