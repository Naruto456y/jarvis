collect_ignore = ["manual"]  # ручные проверки моделей/микрофона, pytest их не трогает

import os

import pytest

os.environ["ASSISTANT"] = "kesha"   # тесты написаны на «Кеше» (режим kesha); «Джарвис» — в test_wake_jarvis.py

# как в main.py: onnxruntime грузим ДО pygame/Qt (их msvcp140 ломает onnxruntime: access violation)
try:
    import onnxruntime  # noqa: F401
except Exception:
    pass

try:    # пакет mcp подклеивает подкласс subprocess.Popen: импортировать надо до подмены Popen в тестах
    import mcp.client.stdio  # noqa: F401
    import mcp.client.streamable_http  # noqa: F401
except Exception:
    pass

import ai_cache
import klog
import notify
import session
import settings


class _FakePopen:
    """Вместо настоящего процесса: тесты не запускают программы (Telegram, Яндекс Музыку...)."""
    returncode = 0
    pid = 0
    stdout = stderr = stdin = None

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def communicate(self, *a, **k):
        return b"", b""

    def poll(self):
        return 0

    def wait(self, *a, **k):
        return 0

    def kill(self):
        pass

    terminate = kill


@pytest.fixture(autouse=True)
def no_real_side_effects(monkeypatch):
    """Никаких программ, сайтов, нажатий и сворачивания окон из тестов.
    Тест, которому нужен вызов, сам подменяет функцию поверх этой заглушки."""
    import os
    import subprocess
    import webbrowser
    noop = lambda *a, **k: None   # noqa: E731
    monkeypatch.setattr(os, "startfile", noop, raising=False)
    monkeypatch.setattr(os, "system", lambda *a, **k: 0)
    monkeypatch.setattr(subprocess, "Popen", _FakePopen)
    from features import yamusic                       # без фоновых кликов pyautogui по настоящему экрану
    monkeypatch.setattr(yamusic, "click_play_async", lambda *a, **k: None)
    import help_manager
    import pyautogui
    monkeypatch.setattr(help_manager.ScreenReader, "find_image", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(pyautogui, "click", lambda *a, **k: None)
    for n in ("open", "open_new", "open_new_tab"):
        monkeypatch.setattr(webbrowser, n, noop)
    try:
        import keyboard
        import mouse
        for n in ("send", "write", "press", "release", "press_and_release"):
            monkeypatch.setattr(keyboard, n, noop)
        for n in ("move", "click", "double_click", "right_click", "wheel", "press", "release"):
            monkeypatch.setattr(mouse, n, noop)
    except Exception:
        pass
    try:
        import AppOpener
        monkeypatch.setattr(AppOpener, "open", noop)
        monkeypatch.setattr(AppOpener, "close", noop)
    except Exception:
        pass
    try:
        import winsound                                        # ни один тест не звучит
        monkeypatch.setattr(winsound, "PlaySound", noop)
    except Exception:
        pass
    try:
        from voice import duck
        monkeypatch.setattr(duck, "_sessions", lambda: [])     # микшер Windows не трогаем
    except Exception:
        pass
    try:
        import ctypes
        user32 = ctypes.windll.user32
        for n in ("ShowWindow", "keybd_event", "mouse_event", "SendInput", "SetForegroundWindow"):
            monkeypatch.setattr(user32, n, lambda *a, **k: 0)
    except Exception:
        pass
    yield


from brain import mcp_client as _mcp_client

_REAL_MCP = {n: getattr(_mcp_client.McpHub, n) for n in ("call", "list_tools", "available")}


@pytest.fixture
def real_mcp(monkeypatch):
    """Настоящий McpHub (нужен тестам клиента). Серверы - только поддельные из tests/fake_mcp_server.py."""
    for n, f in _REAL_MCP.items():
        monkeypatch.setattr(_mcp_client.McpHub, n, f)
    yield
    _mcp_client.hub.close()


def _stub_network(monkeypatch):
    """Ни Ollama, ни MCP-серверов, ни поиска, ни интернета-страниц, ни настоящего Клода в тестах.
    Тесту, которому нужна «живая» нейросеть, - fake_llm / fake_mcp (ниже), поверх этих заглушек."""
    from brain import llm, mcp_client, websearch
    down = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("Ollama выключена в тестах"))   # noqa: E731
    monkeypatch.setattr(llm, "_post", down)
    monkeypatch.setattr(llm, "_get", down)
    monkeypatch.setitem(llm._avail, "until", 0.0)
    monkeypatch.setitem(llm._state, "warm_until", 0.0)
    import core
    monkeypatch.setattr(core, "AI_AVAILABLE", False)       # GigaChat по-настоящему тоже не зовём
    monkeypatch.setattr(core, "_gig", None)
    nope = lambda *a, **k: pytest.fail("настоящий MCP-сервер в тесте")   # noqa: E731
    monkeypatch.setattr(mcp_client.McpHub, "call", nope)
    monkeypatch.setattr(mcp_client.McpHub, "list_tools", nope)
    monkeypatch.setattr(mcp_client.McpHub, "available", lambda self, server: False)
    monkeypatch.setattr(mcp_client, "has_login", lambda server: False)
    import smarthome
    monkeypatch.setattr(smarthome, "HOME_MODULE_PATH", r"Z:\нет\умного_дома.py")   # настоящий API Яндекса не зовём
    for name in ("search", "_ddgs_search", "_fetch", "_fetch_final", "_wikipedia"):
        monkeypatch.setattr(websearch, name, lambda *a, **k: pytest.fail("настоящий поиск в тесте"))
    from features import ticktick
    monkeypatch.setattr(ticktick, "MCP_ENABLED", False)


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch, no_real_side_effects):
    """Тесты не трогают реальные logs/, data/ и не показывают всплывашки."""
    klog.set_path(tmp_path / "jarvis.log")
    monkeypatch.setattr(ai_cache.cache, "path", tmp_path / "ai_cache.json")
    monkeypatch.setattr(ai_cache.cache, "_data", None)
    settings.use_file(tmp_path / "settings.json")
    settings.set("barge_in", False)          # перебивание проверяют свои тесты, остальным оно мешает
    monkeypatch.setattr(notify, "enabled", False)
    session.reset()
    import dialog
    dialog.clear()
    import corrector
    corrector.use_file(tmp_path / "corrections.json")
    import config
    monkeypatch.setattr(config, "VAD_ENGINE", "webrtc")      # тесты записи — на синтетике, нейросеть не грузим
    from voice import voicedb
    voicedb.use_dir(tmp_path / "voice_db")

    try:
        import commands  # noqa: F401  — тот же порядок регистрации, что в main.py
        from features import reminders, notes, stats, agenda, messenger
    except Exception:
        yield
        return
    monkeypatch.setattr(reminders, "store", reminders.ReminderStore(tmp_path / "reminders.json"))
    monkeypatch.setattr(notes, "store", notes.NotesStore(tmp_path / "notes.json"))
    stats.use_db(tmp_path / "stats.db")
    agenda.use_file(tmp_path / "calendar.json")
    monkeypatch.setattr(agenda, "ics_urls", [])
    monkeypatch.setattr(messenger, "users_file", tmp_path / "telegram_users.json")
    monkeypatch.setattr(messenger, "contacts", {})
    import app_index
    monkeypatch.setattr(app_index, "shortcuts", lambda refresh=False: {})   # не реальные ярлыки ПК
    monkeypatch.setattr(commands, "_set_volume", lambda level: True)        # громкость ПК не трогаем
    monkeypatch.setattr(commands, "_get_volume", lambda: 0.5)                # и не читаем (COM падал с access violation)
    from features import utilities
    monkeypatch.setattr(utilities, "set_mute", lambda on: True)
    from features import claude_agent                                         # Клода по-настоящему не зовём
    monkeypatch.setattr(claude_agent, "_run_claude", lambda *a, **k: pytest.fail("реальный claude -p в тесте"))
    monkeypatch.setitem(claude_agent._session, "id", None)
    claude_agent._busy.clear()
    from features import ticktick                                             # TickTick/Клод в тестах выключены
    monkeypatch.setattr(ticktick, "ENABLED", False)
    from features import obsidian, learning                                   # не настоящее хранилище Obsidian
    monkeypatch.setattr(obsidian, "VAULT", tmp_path / "vault")
    monkeypatch.setattr(learning, "memory_path", tmp_path / "memory.md")
    from features import robot                                                # робот не ездит
    monkeypatch.setattr(robot, "_post", lambda host, cmd, speed: None)
    monkeypatch.setattr(robot, "_stop_later", lambda sec: None)
    monkeypatch.setattr(robot, "_last", 0.0)                                  # окно «назад» без «робот» закрыто
    _stub_network(monkeypatch)
    yield
    stats.use_db(tmp_path / "stats_closed.db")


# ---------- «живая» нейросеть и MCP на заглушках ----------
class FakeLLM:
    """Ollama на сценарии: replies - сообщения модели по порядку (dict или fn(payload) -> dict)."""

    def __init__(self, monkeypatch):
        from brain import llm
        self.requests = []
        self.replies = []
        self.gen_calls = []
        monkeypatch.setattr(llm, "_get", lambda path, timeout: {"models": [{"name": "qwen3.5:4b"}]})
        monkeypatch.setattr(llm, "_post", self._post)
        monkeypatch.setitem(llm._avail, "until", 0.0)

    def say(self, content):
        self.replies.append({"role": "assistant", "content": content})
        return self

    def call(self, name, **args):
        self.replies.append({"role": "assistant", "content": "",
                             "tool_calls": [{"function": {"name": name, "arguments": args}}]})
        return self

    def calls(self, *pairs):
        """Несколько вызовов в одном сообщении: calls(("web_search", {...}), ("run_command", {...}))."""
        self.replies.append({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": n, "arguments": a}} for n, a in pairs]})
        return self

    def _post(self, path, payload, timeout):
        if path != "/api/chat":
            self.gen_calls.append((path, payload))
            return {}
        self.requests.append(payload)
        if not self.replies:
            raise ConnectionError("в сценарии нет ответа")
        r = self.replies.pop(0)
        return {"message": r(payload) if callable(r) else r}

    @property
    def tool_names(self):
        return [t["function"]["name"] for t in (self.requests[0].get("tools") or [])] if self.requests else []


@pytest.fixture
def fake_llm(monkeypatch):
    return FakeLLM(monkeypatch)


class FakeHub:
    """MCP-серверы на заглушках: responses[(сервер, инструмент)] -> текст или fn(args). calls - журнал."""

    def __init__(self, monkeypatch):
        from brain import mcp_client
        self.calls = []
        self.responses = {}
        self.servers = {"ticktick", "mailru", "telegram", "whatsapp"}
        hub = mcp_client.hub
        monkeypatch.setattr(mcp_client.McpHub, "call", lambda s, server, tool, args=None, timeout=None:
                            self._call(server, tool, args or {}))
        monkeypatch.setattr(mcp_client.McpHub, "available", lambda s, server: server in self.servers)
        monkeypatch.setattr(mcp_client.hub, "_servers", hub.servers or mcp_client.load_config())

    def _call(self, server, tool, args):
        from brain.mcp_client import hub, McpError
        if not hub.allowed(server, tool):
            raise McpError(f"инструмент {tool} не разрешён")
        self.calls.append((server, tool, args))
        r = self.responses.get((server, tool), "")
        if isinstance(r, Exception):
            raise r
        return r(args) if callable(r) else r

    def sent(self):
        """Вызовы, которые что-то меняют (writes в mcp_servers.json)."""
        from brain.mcp_client import hub
        return [c for c in self.calls if hub.is_write(c[0], c[1])]


@pytest.fixture
def fake_hub(monkeypatch):
    return FakeHub(monkeypatch)
