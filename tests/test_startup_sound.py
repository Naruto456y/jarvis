import json
import wave

import pytest
import winsound

import startup_sound as ss


@pytest.fixture
def calls(monkeypatch, tmp_path):
    out = []
    monkeypatch.setattr(winsound, "PlaySound", lambda snd, flags: out.append((snd, flags)))
    monkeypatch.setattr(ss, "DIR", tmp_path)                      # settings.json берём из пустой папки
    monkeypatch.setattr(ss, "TICK_WAV", tmp_path / "boot_tick.wav")
    monkeypatch.setattr(ss, "_ready_done", False)
    monkeypatch.delenv("JARVIS_NO_STARTUP_SOUND", raising=False)
    yield out
    if ss._timer:
        ss._timer.cancel()


def test_start_loops_async(calls):
    ss.start()
    snd, flags = calls[0]
    assert flags & winsound.SND_LOOP and flags & winsound.SND_ASYNC


def test_ready_plays_once(calls):
    ss.ready()
    ss.ready()
    assert [c for c in calls if c[0] == str(ss.READY_WAV)] == [(str(ss.READY_WAV), winsound.SND_FILENAME)]
    assert calls[0][0] is None                                   # сначала остановили тиканье


def test_sounds_off_in_settings(calls, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"sounds": False}), encoding="utf-8")
    ss.start()
    ss.ready()
    assert not [c for c in calls if c[0] is not None]


def test_env_disables(calls, monkeypatch):
    monkeypatch.setenv("JARVIS_NO_STARTUP_SOUND", "1")
    ss.start()
    ss.ready()
    assert not [c for c in calls if c[0] is not None]


def test_tick_wav_valid(tmp_path):
    with wave.open(str(ss.make_tick_wav(tmp_path / "t.wav"))) as w:
        assert 1.5 <= w.getnframes() / w.getframerate() <= 3
