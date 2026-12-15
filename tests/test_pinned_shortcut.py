"""Закреплённый ярлык с чужим AppUserModelID чинится на месте (подставные папка и exe, реальных ярлыков нет)."""
import pythoncom
import pytest

from tools import install_shortcuts as sc


@pytest.fixture
def com():
    pythoncom.CoInitialize()
    yield
    pythoncom.CoUninitialize()


def test_fix_pinned_rewrites_in_place(tmp_path, com):
    root, pins = tmp_path / "proj", tmp_path / "pins"
    root.mkdir(), pins.mkdir()
    old, new = root / "Kesha.exe", root / "Jarvis.exe"
    old.write_bytes(b""), new.write_bytes(b"")
    sc.make(pins / "Кеша.lnk", "", old, "Old.App.1")
    sc.make(pins / "Чужой.lnk", "", tmp_path / "other.exe", "Other.1")        # не наш: не трогаем
    assert [p.name for p in sc.fix_pinned(pins, new, "New.App.1", root)] == ["Кеша.lnk"]
    target, args, aumid = sc.read(pins / "Кеша.lnk")
    assert target == str(new) and aumid == "New.App.1" and args == ""
    assert sc.read(pins / "Чужой.lnk")[2] == "Other.1"
    assert sorted(p.name for p in pins.glob("*.lnk")) == ["Кеша.lnk", "Чужой.lnk"]   # имя файла то же
    assert sc.fix_pinned(pins, new, "New.App.1", root) == []                    # второй раз ничего не делает


def test_fix_pinned_missing_folder_or_exe(tmp_path):
    assert sc.fix_pinned(tmp_path / "нет", tmp_path / "нет.exe") == []
