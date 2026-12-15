"""Понимание команды по смыслу (идея из Jarvis by Priler).

Фразы-паттерны всех команд превращаются в векторы моделью
rubert-tiny2 (ONNX, ~5 мс на фразу на CPU).
Фраза пользователя сравнивается с ними по косинусу: «а можно погромче»
находит «громче», хотя ни синонимы, ни fuzzy по буквам её не берут.

Работает последним шагом перед «не понял», только для коротких фраз и
только для безопасных команд. Модели нет — модуль тихо выключен.
"""
import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path

MODEL_DIR = Path(__file__).parent / "models" / "intent"
POOLING = "cls"       # rubert-tiny2 (cointegrated, MIT): вектор CLS-токена; "mean" — для MiniLM
CACHE_FILE = Path(__file__).parent / "data" / "intent_index.npz"

ENABLED = True
THRESHOLD = 0.84      # косинус: ниже — не уверены, пусть будет «не понял»
MARGIN = 0.01         # лучшая команда должна обгонять вторую хотя бы на столько
MAX_WORDS = 6         # длинная речь — разговор, а не команда
MAX_TOKENS = 32
EXACTISH = 0.99       # почти дословное совпадение — проверку корня не требуем
SKIP = {"lock_pc"}    # не угадывать: «выруби комп» не должно блокировать ПК
STATEMENT_START = {"я", "мы", "он", "она", "они", "папа", "мама"}   # рассказ, а не просьба


@dataclass
class IntentHit:
    cmd: dict
    pattern: str
    score: float


class _Index:
    def __init__(self):
        self.lock = threading.Lock()
        self.session = None
        self.tokenizer = None
        self.key = None
        self.vectors = None   # (N, 384), L2-нормированы
        self.owners = []      # индекс команды для каждой строки
        self.patterns = []
        self.failed = False


_idx = _Index()


def available() -> bool:
    return ENABLED and not _idx.failed and (MODEL_DIR / "model.onnx").exists()


def _load_model():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.log_severity_level = 3
    _idx.session = ort.InferenceSession(str(MODEL_DIR / "model.onnx"), opts,
                                        providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tok.enable_truncation(MAX_TOKENS)
    for pad in ("[PAD]", "<pad>"):
        pad_id = tok.token_to_id(pad)
        if pad_id is not None:
            tok.enable_padding(pad_id=pad_id, pad_token=pad)
            break
    _idx.tokenizer = tok


def _embed(texts):
    import numpy as np

    enc = _idx.tokenizer.encode_batch(list(texts))
    ids = np.array([e.ids for e in enc], dtype=np.int64)
    mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
    out = _idx.session.run(None, {"input_ids": ids, "attention_mask": mask,
                                  "token_type_ids": np.zeros_like(ids)})[0]
    if POOLING == "cls":
        vec = out[:, 0, :]
    else:                                                          # mean pooling
        m = mask[..., None].astype(np.float32)
        vec = (out * m).sum(1) / np.maximum(m.sum(1), 1e-9)
    return vec / np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-9)


def _phrases(commands):
    from nlu import normalize

    owners, patterns = [], []
    for i, cmd in enumerate(commands):
        if cmd.get("risky") or cmd.get("name") in SKIP:
            continue
        for p in cmd["patterns"]:
            n = normalize(p)
            if len(n) >= 3:
                owners.append(i)
                patterns.append(n)
    return owners, patterns


def _build(commands):
    """Векторы паттернов; кэш на диске, пока не поменялись фразы или модель."""
    import numpy as np

    owners, patterns = _phrases(commands)
    st = (MODEL_DIR / "model.onnx").stat()
    model_id = f"{st.st_size}:{int(st.st_mtime)}:{POOLING}\n"
    key = hashlib.sha1((model_id + "\n".join(f"{o}\t{p}" for o, p in zip(owners, patterns)))
                       .encode("utf-8")).hexdigest()
    if _idx.key == key:
        return
    if _idx.session is None:
        _load_model()
    vectors = None
    if CACHE_FILE.exists():
        try:
            data = np.load(CACHE_FILE)
            if str(data["key"]) == key:
                vectors = data["vectors"]
        except Exception:
            vectors = None
    if vectors is None:
        vectors = np.concatenate([_embed(patterns[i:i + 64]) for i in range(0, len(patterns), 64)])
        try:
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            np.savez(CACHE_FILE, key=key, vectors=vectors)
        except OSError:
            pass
    _idx.owners, _idx.patterns, _idx.vectors, _idx.key = owners, patterns, vectors, key


def warm_up(commands) -> None:
    """Загрузить модель и индекс заранее (в фоне при старте), чтобы первая команда не ждала."""
    if not available():
        return
    with _idx.lock:
        try:
            _build(commands)
        except Exception as e:
            _idx.failed = True
            print(f"[intent] выключен: {e}")


def warm_up_async(commands) -> None:
    threading.Thread(target=warm_up, args=(commands,), daemon=True, name="intent-warmup").start()


def find(norm: str, commands):
    """norm — нормализованная фраза. -> IntentHit или None."""
    import numpy as np

    if not commands:         # пустой реестр: индекс строить не из чего (np.concatenate([]) выключил бы классификатор насовсем)
        return None
    if (not norm or len(norm.split()) > MAX_WORDS or norm.split()[0] in STATEMENT_START
            or not available()):
        return None
    with _idx.lock:
        try:
            _build(commands)
            q = _embed([norm])[0]
        except Exception as e:
            _idx.failed = True
            print(f"[intent] выключен: {e}")
            return None
        scores = _idx.vectors @ q
    best = {}
    for row in np.argsort(-scores)[:40]:
        owner = _idx.owners[row]
        if owner not in best:
            best[owner] = (float(scores[row]), _idx.patterns[row])
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    if not ranked:
        return None
    owner, (score, pattern) = ranked[0]
    second = ranked[1][1][0] if len(ranked) > 1 else 0.0
    if score < THRESHOLD or score - second < MARGIN:
        return None
    if score < EXACTISH and not shares_root(norm, pattern):
        return None
    return IntentHit(commands[owner], pattern, score)


# служебные слова не считаются общим корнем
_STOP = {"а", "и", "но", "ну", "я", "ты", "мы", "он", "она", "они", "мне", "меня", "у", "в", "во",
         "на", "с", "со", "к", "по", "за", "из", "до", "от", "о", "об", "не", "ни", "же", "ли", "бы",
         "это", "эту", "этот", "что", "как", "так", "там", "тут", "вот", "уже", "еще", "ещё", "всё",
         "все", "можно", "давай", "пожалуйста", "сделай", "сейчас", "просто", "очень", "мой", "моя",
         "джарвис", "кеша", "кеш"}


def _word_match(a: str, b: str) -> bool:
    from difflib import SequenceMatcher

    if len(a) < 4 or len(b) < 4:      # «кот» и «код» слишком короткие, чтобы им верить
        return False
    prefix = 0
    for x, y in zip(a, b):
        if x != y:
            break
        prefix += 1
    if prefix >= 3:
        return True
    m = SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return m.size >= 4


def shares_root(norm: str, pattern: str) -> bool:
    """Защита от «смешной кот» -> «вс код»: хотя бы одно значимое слово
    фразы должно быть родственно слову паттерна («погромче» ~ «громче»)."""
    q = [w for w in norm.split() if w not in _STOP]
    p = [w for w in pattern.split() if w not in _STOP] or pattern.split()
    return any(_word_match(a, b) for a in q for b in p)


def explain(norm: str, commands, top: int = 3):
    """Для отладки: лучшие совпадения без порогов."""
    import numpy as np

    with _idx.lock:
        _build(commands)
        scores = _idx.vectors @ _embed([norm])[0]
    seen, out = set(), []
    for row in np.argsort(-scores):
        o = _idx.owners[row]
        if o in seen:
            continue
        seen.add(o)
        out.append((round(float(scores[row]), 3), commands[o]["name"], _idx.patterns[row]))
        if len(out) == top:
            break
    return out
