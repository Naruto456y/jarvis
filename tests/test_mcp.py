"""Раздел C: клиент MCP (на поддельном сервере), список разрешённых инструментов, TickTick, «что нового»."""
import json
import sys
from pathlib import Path

import pytest

from brain import llm, mcp_client
from brain.mcp_client import McpAuthRequired, McpError, McpHub
from core import handle_command
from dialog import Question

FAKE = str(Path(__file__).parent / "fake_mcp_server.py")


def _hub():
    return McpHub({"fake": {"command": sys.executable, "args": [FAKE], "read": ["unread_summary"],
                            "write": ["send_mail"]},
                   "ghost": {"command": str(Path(__file__).parent / "no_such_server.exe"), "read": ["x"], "write": []},
                   "oauth": {"url": "https://example.invalid/", "auth": "oauth", "read": ["x"], "write": []}})


def test_client_lists_and_calls_tools_of_a_fake_stdio_server(real_mcp):
    hub = _hub()
    assert {"unread_summary", "send_mail"} <= set(hub.list_tools("fake"))
    assert "fake@example.org" in hub.call("fake", "unread_summary", {"limit": 3})
    assert hub.call("fake", "send_mail", {"to": "a@b.ru", "subject": "s", "body": "b"}) == "sent:a@b.ru"
    assert hub.is_write("fake", "send_mail") and not hub.is_write("fake", "unread_summary")


def test_tool_not_in_allow_list_is_forbidden_even_if_server_has_it(real_mcp):
    with pytest.raises(McpError, match="не разрешён"):
        _hub().call("fake", "boom", {})
    with pytest.raises(McpError, match="не разрешён"):
        _hub().call("telegram_unknown", "x", {})


def test_missing_server_gives_readable_error(real_mcp):
    with pytest.raises(McpError, match="не установлен"):
        _hub().call("ghost", "x", {})


def test_oauth_server_without_login_says_to_log_in(real_mcp):
    with pytest.raises(McpAuthRequired, match="войти"):
        _hub().call("oauth", "x", {})
    assert not _hub().available("oauth")


def test_client_reconnects_after_a_drop(real_mcp):
    hub = _hub()
    hub.call("fake", "unread_summary", {})
    conn = hub._conns["fake"]
    hub._run(_close(conn), 5)
    assert "fake@example.org" in hub.call("fake", "unread_summary", {})


async def _close(conn):
    conn.stop.set()
    import asyncio
    await asyncio.sleep(0.3)


def test_config_file_is_secret_free_and_lists_the_four_servers():
    cfg = mcp_client.load_config()
    assert set(cfg) == {"ticktick", "telegram", "whatsapp", "mailru", "max"}
    text = Path(mcp_client.config.MCP_SERVERS_FILE).read_text(encoding="utf-8").lower()
    assert "token" not in text and "password" not in text and "secret" not in text
    assert cfg["ticktick"]["url"] == "https://mcp.ticktick.com/" and cfg["ticktick"]["auth"] == "oauth"
    assert cfg["telegram"]["url"] == "http://127.0.0.1:8766/mcp" and cfg["whatsapp"]["url"] == "http://127.0.0.1:8100/mcp"
    assert "send_message" in cfg["telegram"]["write"] and "wa_send" in cfg["whatsapp"]["write"]
    assert "send_mail" in cfg["mailru"]["write"] and "delete_task" in cfg["ticktick"]["write"]
    for name, c in cfg.items():          # чтение и запись не пересекаются
        assert not set(c["read"]) & set(c["write"]), name


def test_deleting_and_other_dangerous_tools_are_not_in_the_lists():
    cfg = mcp_client.load_config()
    allowed = {t for c in cfg.values() for t in c["read"] + c["write"]}
    assert not {"delete_mail", "delete_message", "delete_messages_bulk", "delete_chat_history", "wa_logout"} & allowed


# ---------- TickTick напрямую ----------
TASKS = json.dumps({"tasks": [{"id": "t1", "projectId": "p1", "title": "купить молоко"},
                              {"id": "t2", "projectId": "p1", "title": "помыть посуду"},
                              {"id": "t3", "projectId": "p2", "title": "сделать уроки"}]})


@pytest.fixture
def tick(fake_hub, monkeypatch):
    from features import ticktick
    monkeypatch.setattr(ticktick, "MCP_ENABLED", True)
    monkeypatch.setattr(ticktick, "_auth_dead_until", 0.0)
    fake_hub.responses[("ticktick", "filter_tasks")] = TASKS
    return fake_hub


def test_ticktick_list_direct_without_claude(tick):
    r = handle_command("список дел", "voice")
    assert r == "Задач 3: купить молоко, помыть посуду, сделать уроки."
    assert [c[:2] for c in tick.calls] == [("ticktick", "filter_tasks")]


def test_ticktick_list_then_delete_second_with_yes(tick):
    handle_command("список дел", "voice")
    q = handle_command("удали вторую", "voice")
    assert q == "Удалить «помыть посуду»?" and tick.sent() == []
    assert handle_command("да", "voice") == "Удалил из TickTick: помыть посуду"
    assert tick.sent() == [("ticktick", "delete_task", {"project_id": "p1", "task_id": "t2"})]


def test_ticktick_delete_task_chain_choose_then_yes(tick):
    q = handle_command("удали задачу", "voice")
    assert isinstance(q, Question) and q.kind == "choice" and "Третья: сделать уроки" in q
    c = handle_command("третью", "voice")
    assert c == "Удалить «сделать уроки» из TickTick?"
    handle_command("да", "voice")
    assert tick.sent() == [("ticktick", "delete_task", {"project_id": "p2", "task_id": "t3"})]


def test_ticktick_complete_by_words(tick):
    assert handle_command("выполнил задачу посуда", "voice") == "Отметил выполненной: помыть посуду"
    assert tick.sent() == [("ticktick", "complete_task", {"project_id": "p1", "task_id": "t2"})]


def test_ticktick_add_cleans_service_name_and_junk(tick):
    r = handle_command("добавь задачу э-э в tektik получается найти очки", "voice")
    assert r == "Добавил в TickTick: найти очки"
    sent = tick.sent()[0]
    assert sent[1] == "create_task" and sent[2]["task"]["title"] == "найти очки"


@pytest.mark.parametrize("raw,clean", [
    ("э-э в tektik получается найти очки", "найти очки"),
    ("помыть посуду в тик-тик", "помыть посуду"),
    ("ну в тиктик значит купить хлеб", "купить хлеб"),
    ("в ticktick позвонить маме", "позвонить маме"),
    ("помыть посуду", "помыть посуду"),
])
def test_clean_title(raw, clean):
    from features import ticktick
    assert ticktick.clean_title(raw) == clean


def test_ticktick_add_with_due_date(tick):
    handle_command("добавь задачу позвонить маме завтра в 15:00", "voice")
    task = tick.sent()[0][2]["task"]
    assert task["title"] == "позвонить маме" and task["dueDate"].endswith("T15:00:00+0300")


def test_ticktick_token_expired_says_log_in_and_uses_claude(tick, monkeypatch):
    from features import ticktick, claude_agent
    import core
    tick.responses[("ticktick", "filter_tasks")] = McpAuthRequired("войти")
    monkeypatch.setattr(ticktick, "ENABLED", True)
    asked = []
    monkeypatch.setattr(ticktick, "_ask", lambda task, wait, cache=False: asked.append(task) or wait)
    r = handle_command("список дел", "voice")
    assert r.startswith("Нужно войти в TickTick заново.") and "Смотрю TickTick." in r and len(asked) == 1
    handle_command("список дел", "voice")                  # дальше без повторных попыток прямого пути
    assert len([c for c in tick.calls if c[1] == "filter_tasks"]) == 1


def test_ticktick_no_login_keeps_local_notes_working():
    assert handle_command("добавь задачу помыть посуду", "voice") == "Добавил в список дел: помыть посуду"


def test_ticktick_server_error_is_spoken_not_raised(tick):
    tick.responses[("ticktick", "filter_tasks")] = McpError("сервер не ответил вовремя")
    assert handle_command("список дел", "voice") == "TickTick: сервер не ответил вовремя."


# ---------- «что нового» ----------
def test_news_mail_reads_only_never_writes_and_is_private(fake_hub, tmp_path):
    import json
    fake_hub.responses[("mailru", "unread_summary")] = json.dumps(
        {"unread_total": 7, "latest": [{"id": "1", "from": "Маша <masha@example.org>", "subject": "Билеты СЕКРЕТНОЕ"}]})
    r = handle_command("кеша что нового на почте", "voice")
    assert "7" in r and "Маша" in r and "{" not in r
    assert [c[:2] for c in fake_hub.calls] == [("mailru", "unread_summary")] and fake_hub.sent() == []
    assert "СЕКРЕТНОЕ" not in (tmp_path / "jarvis.log").read_text(encoding="utf-8")


def test_news_telegram_only_loud_chats(fake_hub):
    import json
    fake_hub.responses[("telegram", "list_chats")] = json.dumps({"results": [
        {"chat_id": 1, "title": "Шумный канал", "unread": 900, "muted": True, "archived": False},
        {"chat_id": 2, "name": "Мама", "unread": 2, "muted": False, "archived": False}]})
    r = handle_command("кеша непрочитанные в телеграме", "voice")
    assert "Мама" in r and "Шумный" not in r
    assert fake_hub.calls[0][:2] == ("telegram", "list_chats") and fake_hub.calls[0][2]["unread_only"] is True


def test_news_whatsapp_and_all_at_once(fake_hub):
    import json
    fake_hub.responses[("whatsapp", "wa_unread")] = json.dumps({"ok": True, "unread": 3})
    fake_hub.responses[("whatsapp", "wa_list_chats")] = json.dumps({"chats": [
        {"chat_jid": "1@s", "name": "Папа", "is_group": False, "unread": 3, "archived": False}]})
    fake_hub.responses[("telegram", "list_chats")] = "No chats found matching the criteria."
    fake_hub.responses[("mailru", "unread_summary")] = json.dumps({"unread_total": 0, "latest": []})
    fake_hub.responses[("max", "max_list_chats")] = ""
    assert "Папа" in handle_command("кеша что пишут в вотсапе", "voice")
    fake_hub.calls.clear()
    r = handle_command("кеша что нового", "voice")
    assert {c[0] for c in fake_hub.calls} == {"mailru", "telegram", "whatsapp", "max"} and fake_hub.sent() == []
    assert "Папа" in r and "почте" in r


def test_news_without_wake_word_reads_nothing(fake_hub):
    assert handle_command("что нового на почте", "voice", ai=False) == ""
    assert fake_hub.calls == []


def test_whats_new_in_the_world_is_a_question_for_the_brain_not_the_inbox(fake_hub, fake_llm):
    fake_llm.say("В мире спокойно.")
    assert handle_command("кеша что нового в мире", "voice") == "В мире спокойно."
    assert fake_hub.calls == []


def test_mcp_package_missing_is_spoken(monkeypatch, fake_hub):
    fake_hub.responses[("mailru", "unread_summary")] = McpError("нет пакета mcp, поставь: pip install \"mcp<2\"")
    r = handle_command("кеша что нового на почте", "voice")
    assert "недоступен" in r or "нет пакета mcp" in r


def test_ui_config_enable_add(tmp_path, monkeypatch):
    """Раздел MCP в окне: выключить/включить, добавить сервер (без разрешённых инструментов)."""
    import json
    from brain import mcp_client as mc
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"servers": {"a": {"command": "x", "read": ["r"], "write": []}}}), encoding="utf-8")
    monkeypatch.setattr(mc.config, "MCP_SERVERS_FILE", str(f))
    assert mc.set_enabled("a", False) and mc.load_config()["a"]["enabled"] is False
    assert not mc.hub.available("a")
    assert mc.set_enabled("a", True) and "enabled" not in mc.load_config()["a"]
    assert not mc.set_enabled("нет", False)
    assert mc.add_server("My_srv", "python", 'server.py --port 1') == ""
    new = mc.load_config()["my_srv"]
    assert new["args"] == ["server.py", "--port", "1"] and new["read"] == [] and new["write"] == []
    assert mc.add_server("my_srv", "python") and mc.add_server("плохо имя", "x") and mc.add_server("ok", " ")
