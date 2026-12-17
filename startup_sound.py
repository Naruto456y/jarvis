"""Звуки запуска: тихое «тык-тык» пока Джарвис грузится и звук из фильма, когда готов.
Только stdlib: модуль импортируется за миллисекунды, до torch и Qt."""
import json
import math
import os
import struct
import threading
import wave
from pathlib import Path

try:
    import winsound
except ImportError:          # не Windows: звуков нет
    winsound = None

DIR = Path(__file__).resolve().parent
TICK_WAV = DIR / "Media" / "startup" / "boot_tick.wav"
READY_WAV = DIR / "Media" / "startup" / "ready.wav"      # заменить звук «готов» — поменять эту строку
SAFETY_SEC = 60                                          # если «готов» не наступил, тиканье не вечное

_lock = threading.Lock()
_ready_done = False
_timer = None


def _enabled() -> bool:
    if os.environ.get("JARVIS_NO_STARTUP_SOUND") == "1":
        return False
    try:          # settings.py не импортируем: он тянет лишнее
        with open(DIR / "data" / "settings.json", encoding="utf-8") as f:
            return bool(json.load(f).get("sounds", True))
    except Exception:
        return True


def make_tick_wav(path: Path = TICK_WAV) -> Path:
    """Паттерн «тык-тык-тык-тык, пауза» ~2 с: короткие затухающие клики 1800 Гц."""
    rate, total = 22050, 2.0
    frames = [0] * int(rate * total)
    click = [int(0.25 * 32767 * math.sin(2 * math.pi * 1800 * i / rate) * math.exp(-i / (rate * 0.0007)))
             for i in range(int(rate * 0.008))]
    for start in (0.0, 0.28, 0.56, 0.84):
        s = int(start * rate)
        frames[s:s + len(click)] = click
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(frames)}h", *frames))
    return path


def start():
    global _timer
    if winsound is None or not _enabled():
        return
    try:
        if not TICK_WAV.exists():
            make_tick_wav()
        winsound.PlaySound(str(TICK_WAV), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
        _timer = threading.Timer(SAFETY_SEC, stop)
        _timer.daemon = True
        _timer.start()
    except Exception:
        pass


def stop():
    try:
        if _timer:
            _timer.cancel()
        if winsound:
            winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass


def ready():
    """Остановить тиканье и один раз проиграть звук «готов» (синхронно: речь начнётся после него)."""
    global _ready_done
    with _lock:
        if _ready_done:
            return
        _ready_done = True
    stop()
    if winsound is None or not _enabled():
        return
    try:
        winsound.PlaySound(str(READY_WAV), winsound.SND_FILENAME)
    except Exception:
        pass
