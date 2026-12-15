"""Мессенджеры через MCP: подставной hub, ничего не отправляется."""
import json

import pytest

import core
from features import chats, contacts


class FakeHub:
    def __init__(self):
        self.calls = []

    def call(self, server, tool, args=None, timeout=None):
        self.calls.append((server, tool, args))
        if tool == "search_contacts":
            return json.dumps({"results": [{"id": 5, "name": "Мама", "username": ""}]}) if args["query"] == "мама" \
                else json.dumps({"results": []})
        if tool == "get_history":
            return json.dumps({"results": [{"sender": "Мама", "text": "ты дома?"}]})
        if tool == "wa_list_chats":
            return json.dumps({"chats": [{"chat_jid": "1@s", "name": "Папа"}]})
        if tool == "wa_get_messages":
            return json.dumps({"messages": [{"sender_name": "Папа", "text": "привет", "from_me": False}]})
        if tool == "max_list_chats":
            return json.dumps([{"id": 7, "title": "Саша"}]) if "саша" in args.get("title_contains", "") else ""
        if tool == "max_get_messages":
            return json.dumps([{"sender_name": "Саша", "text": "го"}])
        return "ok"


@pytest.fixture
def fake(monkeypatch, tmp_path):
    h = FakeHub()
    monkeypatch.setattr(chats, "hub", h)
    monkeypatch.setattr(contacts, "PATH", tmp_path / "нет.json")      # настоящие номера в тестах не нужны
    monkeypatch.setattr(chats, "ALIASES", {})
    monkeypatch.setattr(chats, "current_woke", lambda: True)
    return h


def test_blocks_concatenated_json():
    assert chats.blocks('{"a": 1}\n{"a": 2}') == [{"a": 1}, {"a": 2}]
    assert chats.blocks("") == []


def test_read_last_all_messengers(fake):
    assert "ты дома?" in chats.chat_last("прочитай последнее от маме")      # «маме» -> мама, Телеграм
    assert "привет" in chats.chat_last("что написал папа в вотсапе")
    assert "го" in chats.chat_last("что написал саша в максе")
    assert "Не нашёл" in chats.chat_last("что написал вася")


def test_send_asks_confirmation_first(fake):
    q = chats.chat_message("напиши папе в вотсап что скоро буду")
    assert q.kind == "yes_no" and "Папа" in q and "Скоро буду" in q
    assert not [c for c in fake.calls if c[1] == "wa_send"]
    q.on_answer(True)
    assert ("whatsapp", "wa_send", {"to": "1@s", "text": "Скоро буду"}) in fake.calls


def test_max_send_and_call(fake):
    chats.chat_message("напиши саше в максе привет").on_answer(True)
    assert [c for c in fake.calls if c[1] == "max_send_message"][0][2]["chat_id"] == 7
    assert "не умею" in chats.chat_message("позвони саше в максе")


@pytest.mark.parametrize("phrase,cmd", [
    ("напиши папе в вотсап привет", "chat_message"), ("открой макс", "open_max"), ("напиши саше в максе привет", "chat_message"),
    ("позвони саше в максе", "call_contact"), ("прочитай последнее от мамы", "chat_last"),
    ("что нового в максе", "news_max"), ("что у меня в тиктике", "list_notes"),
])
def test_phrases(phrase, cmd):
    assert next(core._matching(phrase))["name"] == cmd


def test_multiword_contacts_in_chats(fake, tmp_path, monkeypatch):
    import json
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"дедушка по папе": {"phone": "+79000000002"}, "дядя руслан": {"phone": "+79000000005"}}),
                 encoding="utf-8")
    monkeypatch.setattr(contacts, "PATH", f)
    assert chats.parse("напиши дяде руслану в вотсап привет", "whatsapp") == ("дяде руслану", "привет")
    assert chats.parse("напиши дедушке по папе в вотсап что скоро буду", "whatsapp") == ("дедушке по папе", "скоро буду")
    assert chats.find_chat("whatsapp", "дедушке по папе")[0] == "79000000002@s.whatsapp.net"
    q = chats.chat_message("напиши дяде руслану в вотсап привет")
    assert q.kind == "yes_no" and "привет" in q.lower() or "Привет" in q
    q.on_answer(True)
    assert ("whatsapp", "wa_send", {"to": "79000000005@s.whatsapp.net", "text": "Привет"}) in fake.calls
    chats.chat_last("прочитай последнее от дедушки по папе в вотсапе")
    assert ("whatsapp", "wa_get_messages", {"chat": "79000000002@s.whatsapp.net", "limit": 3}) in fake.calls
