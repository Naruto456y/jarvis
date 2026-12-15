"""Раздел A плана: вопросы Кеши как объекты, разбор ответов, последний список, голосовой цикл."""
import pytest

import core
import dialog
import session
from core import handle_command
from dialog import Question
from features import notes


@pytest.fixture
def todos():
    for t in ("купить молоко", "помыть посуду", "сделать уроки"):
        notes.store.add(t, "todo")
    notes.store.add("идея для проекта", "note")
    notes.store.add("рецепт борща", "note")


def _clock(now):
    """Подмена часов только внутри dialog (глобальный time.time трогать нельзя)."""
    import types
    return types.SimpleNamespace(time=lambda: now)


def texts(kind="todo"):
    return [i["text"] for i in notes.store.items(kind)]


# ---------- реальный случай из лога 12.12 ----------
def test_delete_chain_ask_choose_confirm(todos):
    q = handle_command("удали задачу", "voice")
    assert isinstance(q, Question) and q.kind == "choice"
    assert q == ("Какую задачу удалить? Первая: купить молоко. Вторая: помыть посуду. "
                 "Третья: сделать уроки.")
    c = handle_command("первую", "voice")
    assert isinstance(c, Question) and c.kind == "yes_no" and "купить молоко" in c
    assert handle_command("да", "voice") == "Удалил: купить молоко"
    assert texts() == ["помыть посуду", "сделать уроки"]


def test_answer_is_never_an_open_first_link(todos, monkeypatch):
    """Раньше «первую» открывало «первую ссылку»."""
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    handle_command("удали задачу", "voice")
    handle_command("первую", "voice")
    assert opened == []


@pytest.mark.parametrize("phrase,left", [
    ("удали первую заметку", ["рецепт борща"]),
    ("удали заметку один", ["рецепт борща"]),
    ("удали последнюю заметку", ["идея для проекта"]),
    ("удали заметку два", ["идея для проекта"]),
])
def test_ordinals_inside_the_phrase(todos, phrase, left):
    assert handle_command(phrase, "voice").startswith("Удалил:")
    assert texts("note") == left


def test_strike_second_task(todos):
    assert handle_command("вычеркни вторую задачу", "voice").startswith("Отлично! «помыть посуду» выполнено")
    assert texts() == ["купить молоко", "сделать уроки"]


@pytest.mark.parametrize("answer,expected", [("вторую", "помыть посуду"), ("номер три", "сделать уроки"),
                                              ("2", "помыть посуду"), ("последнюю", "сделать уроки"),
                                              ("посуду", "помыть посуду")])
def test_choice_answers(todos, answer, expected):
    handle_command("удали задачу", "voice")
    q = handle_command(answer, "voice")
    assert expected in q


def test_single_option_asks_yes_no(todos):
    notes.store.remove([i["id"] for i in notes.store.items("todo")][:2])
    q = handle_command("удали задачу", "voice")
    assert q == "Удалить «сделать уроки»?" and q.kind == "yes_no"
    assert handle_command("да", "voice") == "Удалил: сделать уроки"


def test_no_cancels_confirmation(todos):
    handle_command("удали задачу", "voice")
    handle_command("первую", "voice")
    assert handle_command("нет", "voice") == "Ок"
    assert len(texts()) == 3


@pytest.mark.parametrize("word", ["отмена", "не надо", "забудь", "ничего"])
def test_cancel_words(todos, word):
    handle_command("удали задачу", "voice")
    assert handle_command(word, "voice") == "Ок"
    assert dialog.peek("voice") is None and len(texts()) == 3


def test_at_most_five_options(todos):
    for i in range(6):
        notes.store.add(f"дело {i}", "todo")
    q = handle_command("удали задачу", "voice")
    assert len(q.options) == 5 and "Шестая" not in q


# ---------- вопрос открыт, а сказали другое ----------
def test_open_question_then_a_command_is_just_a_command(monkeypatch):
    levels = []
    import commands
    monkeypatch.setattr(commands, "_set_volume", lambda level: levels.append(level) or True)
    q = handle_command("найди", "voice")
    assert isinstance(q, Question) and q == "Что искать?"
    resp = handle_command("громче", "voice")
    assert levels and "Не понял" not in resp
    assert dialog.peek("voice") is None


def test_open_question_then_unrelated_phrase_has_no_stale_not_understood():
    handle_command("удали задачу", "voice")           # заметок нет -> вопроса нет
    handle_command("запиши", "voice")                 # «Что записать?»
    resp = handle_command("привет", "voice")
    assert "Не понял" not in resp and dialog.peek("voice") is None


def test_text_question_glues_answer_to_phrase():
    q = handle_command("запиши", "voice")
    assert q == "Что записать?"
    assert handle_command("купить хлеб", "voice") == "Записал: купить хлеб"
    assert texts("note") == ["купить хлеб"]


def test_search_question(monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    assert handle_command("найди", "voice") == "Что искать?"
    resp = handle_command("котиков", "voice")
    from urllib.parse import quote
    assert quote("котиков") in opened[0] and resp != "Ок"


def test_text_answer_that_is_exact_command_is_not_an_answer(monkeypatch):
    opened = []
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    handle_command("найди", "voice")
    handle_command("открой ютуб", "voice")
    assert opened and "youtube" in opened[0].lower() and "search" not in opened[0]


def test_timer_asks_minutes_then_sets_it():
    q = handle_command("поставь таймер", "voice")
    assert isinstance(q, Question) and q == "На сколько минут?"
    assert "Таймер на" in handle_command("пять", "voice")


def test_reminder_asks_time_and_takes_it():
    q = handle_command("напомни выключить плиту", "voice")
    assert isinstance(q, Question) and q.kind == "time"
    assert "напомню" in handle_command("через 20 минут", "voice")


# ---------- время жизни и источники ----------
def test_question_lives_40_seconds(todos, monkeypatch):
    import time as _t
    now = _t.time()
    handle_command("удали задачу", "voice")
    monkeypatch.setattr(dialog, "time", _clock(now + 41))
    assert dialog.peek("voice") is None
    handle_command("первую", "voice")                  # вопрос протух: это уже не ответ
    assert len(texts()) == 3


def test_question_belongs_to_its_source(todos):
    handle_command("удали задачу", "voice")
    assert dialog.peek("telegram") is None
    handle_command("первую", "telegram")               # не ответ: у telegram вопроса нет
    assert len(texts()) == 3 and dialog.peek("voice") is not None


def test_touch_restarts_the_clock(todos, monkeypatch):
    import time as _t
    now = _t.time()
    handle_command("удали задачу", "voice")
    monkeypatch.setattr(dialog, "time", _clock(now + 35))
    dialog.touch("voice")
    monkeypatch.setattr(dialog, "time", _clock(now + 70))
    assert dialog.peek("voice") is not None


def test_legacy_ask_yes_no_still_works(monkeypatch):
    import commands
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    resp = handle_command("найди рецепт борща", "voice")
    assert resp.endswith("Открыть первую ссылку?") and isinstance(resp, Question)
    import features.web as web
    monkeypatch.setattr(web, "first_result", lambda q: "https://example.org/borsch")
    handle_command("да", "voice")
    assert "https://example.org/borsch" in opened


# ---------- последний список ----------
def test_last_list_delete_second(todos):
    handle_command("список дел", "voice")
    q = handle_command("удали вторую", "voice")
    assert q == "Удалить «помыть посуду»?"
    assert handle_command("да", "voice") == "Удалил: помыть посуду"


def test_last_list_done_first_and_read_third(todos):
    handle_command("список дел", "voice")
    assert handle_command("выполнил первую", "voice").startswith("Отлично! «купить молоко» выполнено")
    handle_command("мои заметки", "voice")
    assert handle_command("прочитай вторую", "voice") == "рецепт борща"


def test_last_list_expires_after_5_minutes(todos, monkeypatch):
    handle_command("список дел", "voice")
    monkeypatch.setattr(session, "LIST_TTL", -1)
    assert session.get("voice").last_list() is None


def test_last_list_does_not_hijack_other_nouns(todos):
    handle_command("список дел", "voice")               # показаны задачи
    assert handle_command("удали заметку 1", "voice") == "Удалил: идея для проекта"


# ---------- разбор ответов ----------
@pytest.mark.parametrize("text,n,idx", [
    ("первую", 3, 0), ("первый", 3, 0), ("вторая", 3, 1), ("третье", 3, 2), ("номер два", 3, 1),
    ("под номером три", 3, 2), ("2", 3, 1), ("последнюю", 4, 3), ("последний", 2, 1),
    ("одну", 3, 0), ("пятую", 5, 4), ("четвертую", 4, 3), ("пятую", 3, None), ("кошка", 3, None),
])
def test_parse_index(text, n, idx):
    assert dialog.parse_index(text, n) == idx


def test_all_only_if_question_allows_it():
    q = Question("Какие?", kind="choice", options=["а", "б"], allow_all=True, on_answer=lambda v: v)
    assert dialog.resolve(q, "все")[1] == "all"
    q2 = Question("Какие?", kind="choice", options=["а", "б"], on_answer=lambda v: v)
    assert dialog.resolve(q2, "все")[0] == "none"


@pytest.mark.parametrize("word", ["да", "давай", "ага", "конечно", "да удали", "угу"])
def test_yes_variants(word):
    assert dialog.resolve(Question("?", kind="yes_no"), word) == ("answer", True)


@pytest.mark.parametrize("word", ["нет", "не надо", "неа", "не удаляй", "нет не надо"])
def test_no_variants(word):
    assert dialog.resolve(Question("?", kind="yes_no"), word)[0] == "cancel"


def test_yes_no_ignores_unrelated_phrases():
    assert dialog.resolve(Question("?", kind="yes_no"), "включи музыку")[0] == "none"


def test_choice_by_text_similarity():
    q = Question("?", kind="choice", options=["купить молоко", "помыть посуду"], on_answer=lambda v: v)
    assert dialog.resolve(q, "про молоко")[1] == 0


# ---------- голосовой цикл ----------
class _Vad:
    speech_active = False


def _loop(monkeypatch, phrases):
    from voice import listener
    loop = listener.VoiceLoop(None, _Vad(), None)
    seq = list(phrases)
    monkeypatch.setattr(loop, "_listen", lambda wait, **k: (waits.append(wait), seq.pop(0) if seq else "")[1])
    waits = loop.waits = []
    seen = loop.seen = []
    monkeypatch.setattr(loop, "_process", lambda cmd, ai=True: seen.append((cmd, ai)))
    return loop


def test_voice_waits_for_the_answer_at_least_15_seconds(monkeypatch, todos):
    from config import MIC_ACTIVE_WINDOW, QUESTION_WINDOW_SEC
    handle_command("удали задачу", "voice")
    assert core.has_pending("voice")
    from voice import listener
    assert listener.VoiceLoop._next_wait() == max(MIC_ACTIVE_WINDOW, QUESTION_WINDOW_SEC) >= 15
    dialog.clear()
    assert listener.VoiceLoop._next_wait() == MIC_ACTIVE_WINDOW


def test_voice_answer_needs_no_wake_word_and_is_not_filtered_as_background(monkeypatch, todos):
    handle_command("удали задачу", "voice")
    loop = _loop(monkeypatch, ["ну давайте вот эту самую вторую пожалуйста"])
    monkeypatch.setattr("voice.listener._has_wake", lambda t: False)
    loop._active_window(5, first_ai=False)
    assert loop.seen and loop.seen[0][0].startswith("ну давайте")


def test_voice_long_background_speech_is_still_ignored_without_question(monkeypatch):
    loop = _loop(monkeypatch, ["ну давайте вот эту самую вторую пожалуйста"])
    monkeypatch.setattr("voice.listener._has_wake", lambda t: False)
    loop._active_window(5, first_ai=False)
    assert loop.seen == []
