"""Ответы MCP-команд для голоса: фикстуры в форме настоящих ответов серверов, данные выдуманные."""
import json
import re

import pytest

from brain.mcp_client import McpAuthRequired, McpError, McpUnavailable
from features import chats, contacts, inbox

BAD = re.compile(r'[{}\[\]"<>]|[^\w\s.,!?:;+%/@№-]')           # JSON, скобки, кавычки, эмодзи


def _ok(text, limit=300):
    assert text and not BAD.search(text), text
    assert len(text) <= limit, len(text)


MAIL = json.dumps({"unread_total": 104, "latest": [
    {"id": "9", "from": '"Яндекс Диск" <noreply@yandex.example>', "subject": "Ваш файл готов 🎉", "date": "x", "attachments": False},
    {"id": "8", "from": "robot@shop.example", "subject": "Заказ №15 отправлен [срочно]", "date": "x", "attachments": True},
    {"id": "7", "from": "Иван Петров <ivan@example.org>", "subject": "Re: встреча " + "очень длинная тема " * 10, "date": "x", "attachments": False}]})
TG = json.dumps({"results": [
    {"chat_id": 1, "title": "Новости 🔥", "unread": 3651, "muted": True, "archived": False},
    {"chat_id": 2, "title": "Архивный", "unread": 40, "muted": False, "archived": True},
    {"chat_id": 3, "title": "Анна Ким", "unread": 12, "muted": False, "archived": False},
    {"chat_id": 4, "name": "Борис", "unread": 5, "muted": False, "archived": False},
    {"chat_id": 5, "title": "Вика", "unread": 1, "muted": False, "archived": False},
    {"chat_id": 6, "title": "Гоша", "unread": 1, "muted": False, "archived": False}]})
WA_UNREAD = json.dumps({"ok": True, "unread": 1735, "chat_jid": "x"})
WA_CHATS = json.dumps({"ok": True, "count": 3, "chats": [
    {"chat_jid": "g@g.us", "name": "Класс 8Б 📚", "is_group": True, "unread": 108, "archived": False},
    {"chat_jid": "1@s.whatsapp.net", "name": "Дима", "is_group": False, "unread": 4, "archived": False},
    {"chat_jid": "2@s.whatsapp.net", "name": "Лена", "is_group": False, "unread": 0, "archived": False}]})
MAX = json.dumps([{"id": 11, "type": "DIALOG", "title": "Саша К", "unread": 2, "last_time": 1, "last_text": "го 😀 играть"}]) \
    + "\n" + json.dumps({"id": 12, "type": "CHAT", "title": "Двор", "unread": 9, "last_time": 1, "last_text": "x" * 800})


@pytest.fixture
def hub(fake_hub):
    r = fake_hub.responses
    r[("mailru", "unread_summary")] = MAIL
    r[("telegram", "list_chats")] = TG
    r[("whatsapp", "wa_unread")] = WA_UNREAD
    r[("whatsapp", "wa_list_chats")] = WA_CHATS
    r[("max", "max_list_chats")] = MAX
    return fake_hub


@pytest.fixture(autouse=True)
def woke(monkeypatch, tmp_path):
    monkeypatch.setattr(inbox, "current_woke", lambda: True)
    monkeypatch.setattr(chats, "current_woke", lambda: True)
    monkeypatch.setattr(contacts, "PATH", tmp_path / "нет.json")
    monkeypatch.setattr(chats, "ALIASES", {})


def test_mail(hub):
    r = inbox.news_mail("")
    _ok(r)
    assert "104" in r and "Яндекс Диск" in r and "robot" in r and "Иван Петров" in r


def test_telegram_only_loud_top3_sorted(hub):
    r = inbox.news_telegram("")
    _ok(r)
    assert r.index("Анна Ким") < r.index("Борис") < r.index("Вика")
    assert "Новости" not in r and "Архивный" not in r and "Гоша" not in r and "3651" not in r


def test_telegram_nothing_unread_plain_text(hub):
    hub.responses[("telegram", "list_chats")] = "No chats found matching the criteria."
    assert "нет" in inbox.news_telegram("")


def test_whatsapp_total_and_people_first(hub):
    r = inbox.news_whatsapp("")
    _ok(r)
    assert "1735" in r and "Дима" in r and r.index("Дима") < r.index("Класс") and "Лена" not in r


def test_max(hub):
    r = inbox.news_max("")
    _ok(r)
    assert "Двор" in r and "9" in r and "Саша К" in r


def test_all_short(hub):
    r = inbox.news_all("что нового")
    _ok(r, 480)
    assert "104" in r and "Анна Ким" in r and "1735" in r and "Двор" in r


@pytest.mark.parametrize("exc,expect", [
    (McpAuthRequired("TickTick: нужно войти, запусти tools/mcp_login.py ticktick"), "нужно войти"),
    (McpUnavailable("сервер Макс выключен"), "выключен"),
    (McpError("сервер не ответил вовремя"), "вовремя"),
    (McpError("RuntimeError"), "недоступен"),
    (ValueError("not json"), "не разобрал"),
])
def test_errors_are_spoken(hub, exc, expect):
    hub.responses[("mailru", "unread_summary")] = exc if isinstance(exc, McpError) else "<html>oops</html>"
    r = inbox.news_mail("")
    _ok(r)
    assert "Почта" in r and (expect in r or isinstance(exc, ValueError))


def test_one_server_down_does_not_hide_others(hub):
    hub.responses[("telegram", "list_chats")] = McpError("сервер не ответил вовремя")
    r = inbox.news_all("что нового")
    assert "Телеграм" in r and "вовремя" in r and "104" in r and "Дима" in r


def test_ticktick_not_connected_says_how_to_login():
    from features import ticktick
    assert "mcp_login.py ticktick" in ticktick.NEED_LOGIN


# ---------- поиск чата и чтение ----------
@pytest.fixture
def book(fake_hub):
    r = fake_hub.responses
    people = {"мама": 5, "папа": 6, "саша": 7}

    def search(a):
        q = a["query"]
        return json.dumps({"results": [{"id": i, "name": n.capitalize()} for n, i in people.items() if q in n]})

    r[("telegram", "search_contacts")] = search
    r[("telegram", "get_history")] = lambda a: json.dumps({"results": [
        {"sender": "Мама", "text": "ты дома? 😘 https://x.example/a?b=1"}]})
    r[("whatsapp", "wa_list_chats")] = json.dumps({"chats": [
        {"chat_jid": "a@s", "name": "Бабушка (Мама)", "is_group": False},
        {"chat_jid": "b@s", "name": "Мама 💝", "is_group": False},
        {"chat_jid": "c@s", "name": "Дедушка(папа)", "is_group": False},
        {"chat_jid": "d@s", "name": "Valeh", "is_group": False}]})
    r[("whatsapp", "wa_get_messages")] = lambda a: json.dumps({"messages": [
        {"sender_name": a["chat"], "text": "привет " + a["chat"], "from_me": False}]})
    r[("max", "max_list_chats")] = lambda a: json.dumps([{"id": 7, "title": "Саша", "type": "DIALOG"}]) \
        if a.get("title_contains") == "саша" else ""
    r[("max", "max_get_messages")] = json.dumps([{"sender_name": "Саша", "text": "", "attaches": [{}]},
                                                 {"sender_name": "Саша", "text": "го"}])
    return fake_hub


@pytest.mark.parametrize("phrase", ["прочитай последнее от мамы", "что написала мама", "что мне написала маме"])
def test_mama_cases(book, phrase):
    r = chats.chat_last(phrase + " в телеграме")
    _ok(r, 330)
    assert "ты дома" in r and "ссылка" in r


def test_whatsapp_prefers_exact_name_not_grandma(book):
    r = chats.chat_last("прочитай последнее от мамы в вотсапе")
    assert "b@s" in r                                   # «Мама 💝», а не «Бабушка (Мама)»
    _ok(r, 330)


def test_whatsapp_papa_via_number_then_alias(book, monkeypatch, tmp_path):
    book.responses[("whatsapp", "wa_list_chats")] = json.dumps({"chats": [
        {"chat_jid": "c@s", "name": "Дедушка(папа)", "is_group": False},
        {"chat_jid": "79000000001@s.whatsapp.net", "name": "Valeh", "is_group": False}]})
    monkeypatch.setattr(chats, "ALIASES", {"папа": ["valeh"]})
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"папа": {"phone": "+7 (900) 000-00-01", "aliases": ["батя"]}}), encoding="utf-8")
    monkeypatch.setattr(contacts, "PATH", f)
    assert "79000000001@s.whatsapp.net" in chats.chat_last("что написал папа в вотсапе")      # по номеру
    assert "79000000001@s.whatsapp.net" in chats.chat_last("что написал бате в вотсапе")      # по алиасу контакта
    monkeypatch.setattr(contacts, "PATH", tmp_path / "нет.json")
    assert "79000000001@s.whatsapp.net" in chats.chat_last("что написал папа в вотсапе")      # без номера: по имени-алиасу


def test_max_sasha_and_attachment(book):
    r = chats.chat_last("что написал саша в максе")
    _ok(r, 330)
    assert "го" in r and "вложение" in r


def test_unknown_person_is_spoken(book):
    assert "Не нашёл" in chats.chat_last("что написал вася")


def test_send_asks_first_and_does_not_write_before_yes(book):
    q = chats.chat_message("напиши маме в вотсап что скоро буду")
    assert q.kind == "yes_no" and "Мама" in q and "Скоро буду" in q
    assert not book.sent()                      # on_answer зовётся только на «да»
    q.on_answer(True)
    assert [c[:2] for c in book.sent()] == [("whatsapp", "wa_send")]


def test_send_failure_is_spoken(book):
    book.responses[("whatsapp", "wa_send")] = McpError("сервер не ответил вовремя")
    q = chats.chat_message("напиши маме в вотсап привет")
    assert "Не удалось" in q.on_answer(True)
