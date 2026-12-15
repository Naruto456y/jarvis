"""
Клиент Ollama (/api/chat) для мозга Джарвиса.

    available()          - Ollama живёт и модель скачана (результат кэшируется)
    chat(messages, ...)  - один запрос, ответ - message модели (content, tool_calls)
    warmup_async()       - тихо загрузить модель в видеопамять (на слово «Джарвис»)
    unload()             - выгрузить модель из памяти
    mode()               - auto | giga | local («используй гигачат», «используй локальную нейронку»)
"""

import threading
import time

import requests

import config
import settings

_avail = {"ok": False, "until": 0.0}
_state = {"warm_until": 0.0}
_lock = threading.Lock()


class LLMError(RuntimeError):
    """Модель недоступна, не успела или вернула пустое."""


def mode() -> str:
    m = settings.get("brain_mode")
    return m if m in ("auto", "giga", "local") else "auto"


def _post(path: str, payload: dict, timeout: float) -> dict:
    """Единственное место, где мы ходим в Ollama (тесты подменяют его заглушкой)."""
    r = requests.post(config.OLLAMA_URL + path, json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _get(path: str, timeout: float) -> dict:
    r = requests.get(config.OLLAMA_URL + path, timeout=timeout)
    r.raise_for_status()
    return r.json()


def available(force: bool = False) -> bool:
    """Ollama отвечает и модель скачана. Кэш: 60 с, если ок, 20 с, если нет."""
    if mode() == "giga" or not config.BRAIN_ENABLED:
        return False
    now = time.time()
    with _lock:
        if not force and now < _avail["until"]:
            return _avail["ok"]
    ok = False
    try:
        names = {m.get("name", "") for m in _get("/api/tags", 1.5).get("models", [])}
        base = config.OLLAMA_MODEL.split(":")[0]
        ok = config.OLLAMA_MODEL in names or any(n.split(":")[0] == base for n in names)
    except Exception:
        ok = False
    with _lock:
        _avail.update(ok=ok, until=now + (60 if ok else 20))
    return ok


def mark_down():
    """Запрос упал - ближайшие секунды считаем Ollama недоступной."""
    with _lock:
        _avail.update(ok=False, until=time.time() + 20)


def chat(messages: list, tools: list = None, think: bool = False, timeout: float = None) -> dict:
    """-> message модели: {"content": str, "tool_calls": [...]}. LLMError, если не вышло."""
    first = time.time() > _state["warm_until"]        # модель могла выгрузиться: ждём дольше
    payload = {
        "model": config.OLLAMA_MODEL, "messages": messages, "stream": False, "think": think,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
        "options": {"num_ctx": config.OLLAMA_NUM_CTX, "temperature": 0.3},
    }
    if tools:
        payload["tools"] = tools
    wait = timeout or (config.OLLAMA_FIRST_TIMEOUT if first else config.OLLAMA_TIMEOUT)
    try:
        data = _post("/api/chat", payload, wait)
    except Exception as e:
        mark_down()
        raise LLMError(f"Ollama: {type(e).__name__}") from e
    msg = (data or {}).get("message") or {}
    if not (msg.get("content") or "").strip() and not msg.get("tool_calls"):
        raise LLMError("Ollama: пустой ответ")
    _state["warm_until"] = time.time() + 25 * 60
    return msg


def warmup_async():
    """Фоном загрузить модель (на слово «Джарвис»): первый запрос без прогрева ~9 с."""
    if time.time() < _state["warm_until"] or mode() == "giga" or not config.BRAIN_ENABLED:
        return

    def run():
        try:
            if available():
                _post("/api/generate", {"model": config.OLLAMA_MODEL, "prompt": "",
                                        "keep_alive": config.OLLAMA_KEEP_ALIVE,
                                        "options": {"num_ctx": config.OLLAMA_NUM_CTX}}, 60)
                _state["warm_until"] = time.time() + 25 * 60
        except Exception:
            mark_down()

    _state["warm_until"] = time.time() + 60          # не запускать второй прогрев сразу
    threading.Thread(target=run, daemon=True, name="llm-warmup").start()


def unload() -> bool:
    """Выгрузить модель из памяти видеокарты («выгрузи нейронку»)."""
    try:
        _post("/api/generate", {"model": config.OLLAMA_MODEL, "prompt": "", "keep_alive": 0}, 10)
        _state["warm_until"] = 0.0
        return True
    except Exception:
        return False
