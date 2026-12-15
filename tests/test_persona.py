"""Режим ассистента: ASSISTANT = jarvis | kesha (имя, значок, слово-активатор)."""
from pathlib import Path

import config

MEDIA = Path(config.__file__).parent / "Media"


def test_kesha_mode_renames_text():
    from persona import name_for
    assert config.ASSISTANT == "kesha"                       # так задано в conftest
    assert name_for("Джарвис слушает, привет Джарвису, у Джарвиса, с Джарвисом") == \
        "Кеша слушает, привет Кеше, у Кеши, с Кешей"


def test_every_persona_has_files_and_wake_profile():
    assert set(config.PERSONAS) == {"jarvis", "kesha"}
    for p in config.PERSONAS.values():
        for ext in ("png", "jpeg"):
            assert (MEDIA / f"{p['icon']}.{ext}").exists(), p["icon"]
        assert (MEDIA / p["ico"]).exists()
        assert p["wake"] in config.WAKE_PROFILES
        assert p["name"] == config.WAKE_PROFILES[p["wake"]]["name"]


def test_current_persona_drives_constants():
    assert config.NAME == "Кеша" and config.WAKE_PROFILE == "kesha"
    assert config.ICON_PNG.endswith("Kesha_icoc.png") and config.DESKTOP_TITLE == "KESHA"
