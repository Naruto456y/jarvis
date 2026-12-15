"""«Скажи Клоду …»: фоновая задача (Claude Sonnet), сессия на 15 минут, вопрос без инструментов, опасное не пускаем."""
import threading
import time

import pytest

import core
from core import handle_command
from features import claude_agent


@pytest.fixture
def claude(monkeypatch):
    """Клод отвечает заданным текстом; ждём фоновый поток. calls - (задача, resume, tools)."""
    said, calls, finished = [], [], threading.Event()
    monkeypatch.setattr(core, "announce", lambda text, title="", speak=True: said.append((text, speak)) or finished.set())
    box = {"reply": "Готово.", "sid": "sess-1"}

    def fake(task, resume=None, tools=True):
        calls.append((task, resume, tools))
        return box["reply"], box["sid"]
    monkeypatch.setattr(claude_agent, "_run_claude", fake)
    return box, said, calls, finished


def test_tell_goes_to_background_and_result_is_spoken(claude):
    box, said, calls, finished = claude
    box["reply"] = "Поправил README."
    assert handle_command("кеша скажи клоду поправить readme", "voice") == "Передал Клоду."
    assert finished.wait(5)
    assert calls == [("поправить readme", None, True)]
    assert said == [("Поправил README.", True)]


@pytest.mark.parametrize("phrase", ["передай клоду открыть проект", "попроси клода открыть проект",
                                    "поручи клоду открыть проект",
                                    "клод, сделай открыть проект", "скажи клауду открыть проект"])
def test_all_ways_to_tell_claude(claude, phrase):
    box, said, calls, finished = claude
    assert handle_command(phrase, "voice") == "Передал Клоду."
    assert finished.wait(5) and len(calls) == 1


def test_session_is_continued_for_15_minutes(claude):
    box, said, calls, finished = claude
    handle_command("скажи клоду создай файл тест", "voice")
    assert finished.wait(5)
    finished.clear()
    time.sleep(0.05)
    assert handle_command("скажи клоду ещё добавь тесты", "voice") == "Передал Клоду."
    assert finished.wait(5)
    assert calls[1] == ("добавь тесты", "sess-1", True)
    claude_agent._session["until"] = time.time() - 1       # прошло 15 минут: сессия забыта
    finished.clear()
    time.sleep(0.05)
    handle_command("скажи клоду ещё что-нибудь", "voice")
    assert finished.wait(5) and calls[2][1] is None


@pytest.mark.parametrize("task", ["удали папку загрузки", "отправь сообщение маме", "сотри все файлы на рабочем столе"])
def test_dangerous_task_never_reaches_claude(claude, task):
    box, said, calls, finished = claude
    assert handle_command("кеша скажи клоду " + task, "voice") == "Такое не доверю даже Клоду."
    assert calls == []


def test_without_wake_word_nothing_is_sent(claude):
    box, said, calls, finished = claude
    assert not handle_command("скажи клоду сделай окно поменьше", "voice", ai=False)
    assert calls == []


def test_busy_claude(monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(core, "announce", lambda *a, **k: None)
    monkeypatch.setattr(claude_agent, "_run_claude", lambda *a, **k: (gate.wait(5) and "ок", None))
    assert handle_command("кеша скажи клоду сделай окно хрома поменьше", "voice") == "Передал Клоду."
    assert handle_command("кеша скажи клоду сделай окно хрома поменьше", "voice") == "Клод ещё занят прошлой просьбой."
    gate.set()


def test_empty_task_asks_what_to_tell(claude):
    box, said, calls, finished = claude
    r = handle_command("кеша скажи клоду", "voice")
    assert r == "Что передать Клоду?" and isinstance(r, core.Question)
    assert handle_command("поправь readme", "voice") == "Передал Клоду."
    assert finished.wait(5) and calls[0][0] == "поправь readme"


@pytest.mark.parametrize("source", ["website", "alice"])
def test_site_and_alice_get_only_a_question_without_tools(claude, source):
    box, said, calls, finished = claude
    box["reply"] = "Париж."
    assert handle_command("скажи клоду какая столица франции", source) == "Париж."
    assert calls == [("какая столица франции", None, False)]


def test_ask_claude_is_a_question_without_tools(claude):
    box, said, calls, finished = claude
    box["reply"] = "Потому что рассеяние."
    assert handle_command("кеша спроси клода почему небо голубое", "voice") == "Потому что рассеяние."
    assert calls == [("почему небо голубое", None, False)]


def test_open_claude_still_launches_the_app(claude):
    box, said, calls, finished = claude
    handle_command("открой клод", "voice")
    assert calls == []


def test_cli_is_safe_and_sonnet():
    cmd = claude_agent.build_cmd("x")
    assert cmd[cmd.index("--model") + 1] == "claude-sonnet-5-5"
    assert "bypassPermissions" not in " ".join(cmd) and "--dangerously-skip-permissions" not in cmd
    assert cmd[cmd.index("--effort") + 1] == "low" and "--strict-mcp-config" in cmd
    deny = cmd[cmd.index("--disallowedTools") + 1:]
    assert "Write" in deny and "PowerShell(Remove-Item *)" in deny and "Bash(rm *)" in deny
    ask = claude_agent.build_cmd("x", tools=False)
    assert ask[ask.index("--tools") + 1] == "" and "--allowedTools" not in ask


def test_resume_flag_only_when_asked():
    assert "--resume" not in claude_agent.build_cmd("x")
    cmd = claude_agent.build_cmd("x", resume="abc")
    assert cmd[cmd.index("--resume") + 1] == "abc"


def test_real_claude_is_never_called_in_tests():
    """conftest подменил _run_claude: настоящий `claude -p` лимит подписки не тратит."""
    with pytest.raises(BaseException):
        claude_agent._run_claude("x")


def test_system_prompt_knows_robot_and_window():
    assert "Raspbot" in claude_agent.SYSTEM and "projects-details.md" in claude_agent.SYSTEM
    assert "JARVIS" in claude_agent.SYSTEM
