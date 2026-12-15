"""Проверка слуха на голосе хозяина: запись -> GigaAM -> какая команда сработала бы.
Ничего не выполняется и не звучит: команды подменены, данные во временной папке.

    python tools/voice_bench.py clone          # клон голоса: data/voice_bench/clone (делает voice_clone/say_me.py)
    python tools/voice_bench.py clone --noise  # то же тихо, с фоном комнаты и потерями звука
    python tools/voice_bench.py live           # настоящие команды из data/voice_db: что сейчас не понимается
    python tools/voice_bench.py wake           # записи «Джарвис»: сколько пройдут детектор и проверку слова

Для клона верный ответ известен: команда должна быть та же, что у фразы, набранной текстом.
Отчёт целиком: data/voice_bench/report_<режим>.json
"""
import inspect
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
sys.stdout.reconfigure(encoding="utf-8")

RATE = 16000
BENCH = ROOT / "data" / "voice_bench"
REAL_DB = -37.0             # средняя громкость настоящих команд в базе голоса
# эти команды сами решают «не моё» (возвращают None) и без заглушек опасны: условие повторяем, дело — нет
GUARDS = {
    "tell_claude": lambda t: True,
    "restart_jarvis": lambda t: True,
    "quit_jarvis": lambda t: len(t.split()) <= 3,
    "robot_move": lambda t: "голос" not in t,
    "send_message": lambda t: bool(re.search(r"\b(напиши|отправь|скинь|передай|скажи|сообщи|черкни|отпиши|сообщение)\b", t)),
    "remember_fact": lambda t: True,
    "obsidian_idea": lambda t: True,
}


class Router:
    """Какая команда поймает фразу. Выполняются только команды, которым надо самим решить, их ли это фраза."""

    def __init__(self):
        import dry_run
        self.core = core = dry_run._stub_everything(Path(tempfile.mkdtemp(prefix="jarvis_bench_")))
        self.hit = None
        core.on_command(self._note)
        core._brain = lambda *a, **k: None                  # нейросеть не зовём: мерим понимание команд
        for c in core.registry.commands:
            name, real = c["name"], c["func"]
            if name in GUARDS:
                c["func"] = lambda t, g=GUARDS[name]: "ок" if g(t) else None
            elif "return None" not in inspect.getsource(real):
                c["func"] = lambda t: "ок"

    def _same(self, app):
        """«телеграм» и «telegram» — одна программа."""
        import app_index
        from nlu import sound_key
        found = app_index.find(app)
        return found[0] if found else sound_key(app)

    def _note(self, source, name, text, response):
        self.hit = (name, str(response or ""))

    def __call__(self, text):
        import dialog
        import session
        dialog.clear()
        session.reset()
        self.hit = None
        try:
            self.core.handle_command(text, source="app", ai=True)
        except Exception as e:
            return "ошибка", str(e)
        name, resp = self.hit or ("ai", "")
        if name == "open_app":
            if "Не нашёл" in resp:
                return "open_app:?", resp
            return "open_app:" + self._same(resp.replace("Открываю ", "").lower()), resp
        return {"open_roblox": "open_app:roblox"}.get(name, name), resp


def read_wav(path):
    import soundfile as sf
    x, _ = sf.read(path, dtype="float32")
    return x


def spoil(x, rng, noise):
    """Как с микрофона ноутбука: тихо, фон комнаты, каждая пятая запись с потерями звука."""
    x = x * 10 ** (REAL_DB / 20) / max(1e-6, float(np.sqrt(np.mean(x ** 2))))
    n = np.resize(noise[rng.integers(len(noise))], len(x))
    x = x + n
    if rng.random() < 0.2:
        for _ in range(6):
            s = int(rng.integers(0, max(1, len(x) - 480)))
            x = np.concatenate([x[:s], x[s + 480:]])        # 30 мс пропали
    return x


def room_noise(limit=60):
    con = sqlite3.connect(f"file:{(ROOT / 'data/voice_db/index.db').as_posix()}?mode=ro", uri=True)
    rows = con.execute("SELECT path FROM clips WHERE kind='wake_neg' AND text='' AND db BETWEEN -66 AND -54 "
                       "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [read_wav(ROOT / "data/voice_db" / p) for (p,) in rows if (ROOT / "data/voice_db" / p).exists()]


def recognizer():
    from voice.gigaam_recognizer import GigaAMRecognizer
    g = GigaAMRecognizer()
    return lambda x: g.recognize((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def save(mode, rows):
    (BENCH / f"report_{mode}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def run_clone(noisy):
    from wake_text import strip_wake
    hear, route = recognizer(), Router()
    rng = np.random.default_rng(0)
    noise = room_noise() if noisy else None
    rows, want = [], {}
    for r in json.loads((BENCH / "clone" / "manifest.json").read_text(encoding="utf-8")):
        x = read_wav(BENCH / "clone" / r["file"])
        heard = hear(spoil(x, rng, noise) if noisy else x)
        waked = r["text"].startswith("джарвис ")
        text = r["text"].removeprefix("джарвис ")
        if text not in want:
            want[text] = route(text)[0]
        cmd = strip_wake(heard)
        if waked:                                           # слово-активатор могло исказиться — как в listener
            from wake_text import drop_misheard
            cmd = drop_misheard(cmd, "")
        got = route(cmd)[0]
        rows.append({**r, "heard": heard, "want": want[text], "got": got, "ok": got == want[text]})
    save("clone_noise" if noisy else "clone", rows)
    known = [r for r in rows if r["want"] not in ("ai", "open_app:?", "ошибка")]
    bad = [r for r in known if not r["ok"]]
    print(f"{'с шумом' if noisy else 'чисто'}: верно {len(known) - len(bad)}/{len(known)} "
          f"({100 - 100 * len(bad) / max(1, len(known)):.0f}%)")
    for r in bad:
        print(f"  {r['ref']} «{r['text']}» -> слышит «{r['heard']}»: {r['got']} вместо {r['want']}")
    print("не знает даже текстом:", sorted({r["text"] for r in rows if r not in known}))


def run_live():
    hear, route = recognizer(), Router()
    con = sqlite3.connect(f"file:{(ROOT / 'data/voice_db/index.db').as_posix()}?mode=ro", uri=True)
    rows = []
    for path, text, dur in con.execute("SELECT path, text, dur FROM clips WHERE kind='command' ORDER BY ts"):
        f = ROOT / "data/voice_db" / path
        if f.exists():
            from wake_text import strip_wake
            heard = hear(read_wav(f))
            got, resp = route(text)
            rows.append({"file": path, "dur": dur, "text": text, "heard": strip_wake(heard), "got": got})
    save("live", rows)
    lost = [r for r in rows if r["got"] in ("ai", "open_app:?", "ошибка")]
    print(f"живых команд {len(rows)}, команда нашлась у {len(rows) - len(lost)}")
    for r in lost:
        print(f"  {r['got']:10} «{r['text'][:90]}»")


def run_wake():
    from config import DATA_DIR, WAKE
    from voice import voicedb
    from voice.listener import _gigaam_verify, also_head
    from voice.oww_wake import OwwWakeDetector, CHUNK
    from voice.gigaam_recognizer import GigaAMRecognizer
    voicedb.save = lambda *a, **k: None                     # проверка не пишет в базу голоса
    det = OwwWakeDetector(verify=_gigaam_verify(GigaAMRecognizer()), soft_threshold=WAKE["soft_threshold"], also=also_head())
    rng, noise = np.random.default_rng(0), room_noise()
    sets = {"твои записи слова": sorted((DATA_DIR / WAKE["data_dir"] / "pos").glob("*.wav"))}
    clone = BENCH / "clone" / "manifest.json"
    if clone.exists():
        sets["клон: слово с командой"] = [BENCH / "clone" / r["file"] for r in json.loads(clone.read_text(encoding="utf-8"))
                                          if r["text"].startswith("джарвис ")]
        sets["клон: команды без слова (не должен)"] = [
            BENCH / "clone" / r["file"] for r in json.loads(clone.read_text(encoding="utf-8"))
            if not r["text"].startswith("джарвис ")]
    for title, files in sets.items():
        woke, misses = 0, []
        for f in files:
            x = read_wav(f)
            if "клон" in title:
                x = spoil(x, rng, noise)
            quiet = [np.resize(noise[rng.integers(len(noise))], RATE * 2) for _ in range(2)]
            pcm = (np.clip(np.concatenate([quiet[0], x, quiet[1]]), -1, 1) * 32767).astype(np.int16)
            det.reset()
            if any(det.step(pcm[i:i + CHUNK]) for i in range(0, len(pcm) - CHUNK, CHUNK)):
                woke += 1
            else:
                misses.append(f.stem)
        print(f"{title}: проснулся {woke}/{len(files)}" + (f", мимо {misses[:12]}" if misses and "не должен" not in title else ""))


def only_one():
    """Две проверки разом портят общий файл AppOpener (app_names_temp.json), и Джарвис потом не стартует."""
    import msvcrt
    BENCH.mkdir(parents=True, exist_ok=True)
    f = open(BENCH / ".lock", "w")
    try:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        sys.exit("Проверка уже идёт в другом окне, дождись её.")
    return f


if __name__ == "__main__":
    _lock = only_one()
    mode = next((a for a in sys.argv[1:] if not a.startswith("--")), "clone")
    {"clone": lambda: run_clone("--noise" in sys.argv), "live": run_live, "wake": run_wake}[mode]()
