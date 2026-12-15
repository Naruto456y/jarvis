"""Голова openWakeWord для слова «Джарвис» -> data/wake_jarvis/oww_head.pt.

    python tools/train_jarvis.py record   # 30 записей твоего «Джарвис» (необязательно, но точнее)
    python tools/train_jarvis.py          # обучение, несколько минут
    python tools/train_jarvis.py check    # то же, но каждую пятую твою запись оставить для проверки

Позитивы: синтетика (Silero, edge-tts) + твои записи, если есть. Негативы: твоя речь и фон
из записей «Джарвиса», база голоса и само слово «Джарвис».
"""
import asyncio
import io
import random
import sys
import time
import wave

import numpy as np

from train_wake import RATE, load_wavs, trim_word, stretch, record_seconds, save_wav, streak
from train_oww import make_dataset, bg
from config import DATA_DIR, WAKE_PROFILES
from voice.oww_wake import CLIP, feature_extractor, embed_clips, build_head, stream_scores

WORD = "Джарвис"
OUT = DATA_DIR / WAKE_PROFILES["jarvis"]["data_dir"]
JARVIS = DATA_DIR / "wake"
SPEAKERS = ("aidar", "baya", "kseniya", "xenia", "eugene")
HELD_OUT = "eugene"          # этот голос в обучение не идёт: на нём проверяем
HARD = ["сервис", "джаз", "жарко", "дарвин", "чарльз", "марвел", "барбарис", "джанго", "даже", "сейчас",
        "чай", "карамель", "джем", "вис", "жар", "алиса", "кеша", "привет", "открой браузер", "который час",
        "тише", "стоп", "пока", "да", "нет", "ну давай", "ладно", "нарцисс", "жалюзи", "джинсы"]


def silero():
    from scipy.signal import resample_poly
    from voice.tts_engines import load_silero
    model = load_silero()

    def say(text, speaker):
        a = model.apply_tts(text=text, speaker=speaker, sample_rate=48000).numpy()
        return trim_word(resample_poly(a, 1, 3).astype(np.float32))
    return say


def edge_words():
    """Ещё голоса из интернета (только само слово). Нет сети — без них."""
    try:
        import edge_tts
        import soundfile as sf
        from scipy.signal import resample_poly

        async def one(voice, rate, pitch):
            buf = io.BytesIO()
            async for part in edge_tts.Communicate(WORD, voice, rate=rate, pitch=pitch).stream():
                if part["type"] == "audio":
                    buf.write(part["data"])
            buf.seek(0)
            a, sr = sf.read(buf, dtype="float32")
            return trim_word(resample_poly(a, RATE, sr).astype(np.float32))

        async def every():
            jobs = [one(v, r, p) for v in ("ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural")
                    for r in ("-15%", "+0%", "+25%") for p in ("-10Hz", "+0Hz", "+20Hz")]
            return await asyncio.gather(*jobs)
        return asyncio.run(every())
    except Exception as e:
        print(f"   (edge-tts недоступен: {e})")
        return []


def shift(w, k):
    """Выше/ниже и быстрее/медленнее — ещё «голоса» из тех же."""
    from scipy.signal import resample_poly
    return resample_poly(w, k, 100).astype(np.float32)


def voice_db_windows(limit, rng):
    """Случайные 2-секундные окна из того, что микрофон уже слышал (без «Джарвиса»)."""
    files = sorted((DATA_DIR / "voice_db").rglob("*.wav"))
    random.Random(1).shuffle(files)
    out = []
    for p in files:
        if len(out) >= limit:
            break
        with wave.open(str(p)) as f:
            x = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        if len(x) < CLIP:
            x = np.concatenate([np.zeros(CLIP - len(x), np.float32), x])
        s = int(rng.integers(0, len(x) - CLIP + 1))
        out.append(x[s:s + CLIP])
    return out


def train(epochs=30, holdout=False):
    import torch
    rng = np.random.default_rng(0)
    torch.manual_seed(0)
    say = silero()
    texts = (WORD, WORD.lower() + ".", WORD + "!", WORD + "?", "Дж+арвис.")
    base = [say(t, s) for s in SPEAKERS if s != HELD_OUT for t in texts] + edge_words()
    pos = [shift(w, k) if k != 100 else w for w in base for k in (86, 100, 114)]
    mine = [trim_word(c) for c in load_wavs(OUT / "pos") if np.abs(c).max() >= 0.006]
    mine_val = mine[::5] if holdout else []
    if holdout:
        mine = [c for i, c in enumerate(mine) if i % 5]
    pos += mine * 4
    neg_words = [say(w, s) for w in HARD for s in ("aidar", "baya", "xenia")]
    neg_words += [trim_word(c) for c in load_wavs(JARVIS / "pos") if np.abs(c).max() >= 0.006]
    neg = [c for c in load_wavs(JARVIS / "neg") if len(c) > CLIP]
    noise = np.concatenate(neg) if neg else rng.normal(0, 0.003, RATE * 40).astype(np.float32)
    split = int(len(noise) * 0.75)
    print(f"слово: {len(pos)} вариантов (твоих записей {len(mine)}), не слово: {len(neg_words)}, фон {len(noise) / RATE:.0f} с")

    X, y = make_dataset(pos, noise[:split], neg_words, rng, per_pos=12)
    heard = voice_db_windows(3000, rng)
    X += heard
    y += [0] * len(heard)
    print(f"считаю признаки для {len(X)} окон")
    fe = feature_extractor()
    X = torch.from_numpy(np.concatenate([embed_clips(fe, X[i:i + 1000]) for i in range(0, len(X), 1000)])).float()
    y = torch.tensor(y, dtype=torch.float32)

    torch.set_grad_enabled(True)
    net = build_head()
    opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-2)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor([float((y == 0).sum() / (y == 1).sum()) * 0.5]))
    for ep in range(epochs):
        net.train()
        perm = torch.randperm(len(X))
        for i in range(0, len(perm), 128):
            b = perm[i:i + 128]
            opt.zero_grad()
            loss_fn(net(X[b] + torch.randn_like(X[b]) * 0.05 * X.std()).squeeze(1), y[b]).backward()
            opt.step()
    net.eval()

    def padded(w):
        return np.concatenate([bg(noise[split:], rng, RATE), w * rng.uniform(0.5, 1.2), bg(noise[split:], rng, RATE)])
    negs = [noise[split:]] + [padded(say(w, HELD_OUT)) for w in HARD]
    neg_best = np.array([streak(stream_scores(net, fe, s)) for s in negs])
    val = [say(t, HELD_OUT) for t in texts]
    val += [shift(w, k) for w in val for k in (90, 110)]
    best = np.array([streak(stream_scores(net, fe, padded(w))) for w in val])
    thr = float(min(0.995, max(0.5, neg_best.max() + 0.03)))
    soft = WAKE_PROFILES["jarvis"]["soft_threshold"]
    OUT.mkdir(parents=True, exist_ok=True)
    torch.save({"state": net.state_dict(), "threshold": thr}, OUT / "oww_head.pt")
    print(f"порог {thr:.3f}; на чужом голосе дошло до проверки GigaAM {(best >= soft).sum()}/{len(val)}, "
          f"выше порога {(best >= thr).sum()}/{len(val)}; похожие слова выше {soft}: "
          f"{(neg_best[1:] >= soft).sum()}/{len(HARD)}")
    if mine_val:
        own = np.array([streak(stream_scores(net, fe, padded(w))) for w in mine_val])
        print(f"твои отложенные записи: до GigaAM {(own >= soft).sum()}/{len(own)}, выше порога {(own >= thr).sum()}/{len(own)}")


def record(count=30):
    i = len(list((OUT / "pos").glob("*.wav")))
    input(f"Скажи «{WORD}» {count} раз: по-разному, тихо, громко, издалека. Enter, чтобы начать…")
    for k in range(count):
        print(f"  {k + 1}/{count}: ", end="", flush=True)
        time.sleep(0.5)
        print("говори!", flush=True)
        save_wav(OUT / "pos" / f"pos_{i + k:03d}.wav", record_seconds(1.8))
    print("Записано. Дальше: python tools/train_jarvis.py")


if __name__ == "__main__":
    record() if sys.argv[1:] == ["record"] else train(holdout=sys.argv[1:] == ["check"])
