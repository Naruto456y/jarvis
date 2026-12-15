"""Живые read-only проверки MCP-серверов. По умолчанию пропускаются: JARVIS_LIVE_MCP=1 python -m pytest tests/live -q

Читают настоящие почту и чаты, но ничего не пишут и не отмечают прочитанным (max_new_messages не зовём:
он очищает очередь сервера). Содержимое в вывод не попадает: только ок/ошибка.
"""
import json
import os
import re

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("JARVIS_LIVE_MCP") != "1", reason="живые MCP: JARVIS_LIVE_MCP=1")

BAD = re.compile(r'[{}\[\]"<>]|[^\w\s.,!?:;+%/@№-]')
READ = {"mailru": ("unread_summary", {"limit": 1}), "telegram": ("list_chats", {"limit": 1}),
        "whatsapp": ("wa_unread", {}), "max": ("max_list_chats", {"limit": 1})}


@pytest.fixture(autouse=True)
def _real(monkeypatch, real_mcp):                  # real_mcp: снимает заглушку серверов из conftest
    from brain import mcp_client
    from features import chats, inbox

    def has_login(server):
        try:
            import keyring
            return bool(keyring.get_password(mcp_client.KEYRING_SERVICE, f"{server}:tokens"))
        except Exception:
            return False
    monkeypatch.setattr(mcp_client, "has_login", has_login)
    monkeypatch.setattr(inbox, "current_woke", lambda: True)
    monkeypatch.setattr(chats, "current_woke", lambda: True)


@pytest.fixture
def hub():
    from brain.mcp_client import hub
    return hub


def _human(text, limit=300):
    assert text and not BAD.search(text) and len(text) <= limit, (len(text or ""), BAD.findall(text or "")[:3])


@pytest.mark.parametrize("server", ["ticktick", "mailru", "telegram", "whatsapp", "max"])
def test_list_tools_and_one_read(hub, server):
    from brain.mcp_client import McpAuthRequired
    try:
        tools = hub.list_tools(server)
    except McpAuthRequired as e:
        assert "mcp_login" in str(e)                                  # TickTick: нужен вход, фраза понятная
        pytest.skip(f"{server}: нужен вход")
    assert tools
    cfg = hub.servers[server]
    assert not [t for t in cfg.get("read", []) + cfg.get("write", []) if t not in tools]
    tool, args = READ[server]
    out = hub.call(server, tool, args)
    assert isinstance(out, str)
    if out.lstrip()[:1] in "{[":
        json.loads(out.split("\n")[0]) if out.lstrip()[0] == "[" else json.loads(out)


def test_status_panel_shows_real_state(hub):
    from brain import mcp_client as mc
    rows = {n: mc.status_of(n) for n in hub.servers}
    assert rows["max"]["state"] == "ok" and rows["max"]["tools"] > 0
    assert rows["ticktick"]["state"] in ("ok", "error")


@pytest.mark.parametrize("name", ["news_mail", "news_telegram", "news_whatsapp", "news_max"])
def test_news_commands_human(name):
    from features import inbox
    _human(getattr(inbox, name)(""))


def test_news_all_human():
    from features import inbox
    _human(inbox.news_all("что нового"), 480)


@pytest.mark.parametrize("phrase", ["прочитай последнее от мамы", "что написал папа в вотсапе",
                                    "что написал мама в максе", "что написала мама в телеграме"])
def test_chat_last_human(phrase):
    from features import chats
    r = chats.chat_last(phrase)
    _human(r, 330)
    assert not r.startswith("Не нашёл чат")
