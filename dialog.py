"""
Диалог (раздел A плана): вопросы Джарвиса как объекты и разбор ответов на них.

    «удали задачу» -> Question(choice) «Какую задачу удалить? Первая: ... Вторая: ...»
    «первую»       -> разобрано как выбор, а не как новая команда
    «да»           -> подтверждение, задача удалена

Вопрос живёт 40 секунд отдельно на каждый источник (голос, Telegram, сайт).
Ответ разбирается до всех остальных шагов handle_command. Не похоже на ответ -
вопрос закрыт, фраза идёт как обычная команда (никакого «не понял» из-за старого вопроса).
"""

import re
import threading
import time
from datetime import datetime

from nlu import normalize

TTL = 40.0                       # с: сколько вопрос ждёт ответа
MAX_OPTIONS = 5                  # столько вариантов Джарвис зачитывает

_ORD_WORDS = ["Первая", "Вторая", "Третья", "Четвёртая", "Пятая"]


class Question(str):
    """Текст вопроса + как разбирать ответ.

    kind       text | choice | yes_no | time | number
    options    варианты для choice (текст каждого)
    on_answer  fn(value) -> str | Question | None. choice: индекс (0..) или "all";
               yes_no: True (на «нет» отвечает «Ок»); time/number/text: сказанный текст.
               Не задан - ответ приклеивается к исходной фразе по template.
    allow_all  для choice: «все» допустимо
    template   как склеить фразу и ответ без on_answer: «{phrase} {answer}»
    """

    def __new__(cls, text="", kind="text", options=None, on_answer=None,
                allow_all=False, template=None):
        q = super().__new__(cls, text)
        q.kind = kind
        q.options = list(options or [])
        q.on_answer = on_answer
        q.allow_all = allow_all
        q.template = template or "{phrase} {answer}"
        q.phrase = ""            # исходная фраза: проставляет handle_command
        return q


# ---------- порядковые и количественные ----------
_ORD_STEMS = {"перв": 1, "втор": 2, "трет": 3, "четверт": 4, "пят": 5, "шест": 6,
              "седьм": 7, "восьм": 8, "девят": 9, "десят": 10}
_CARD = {"один": 1, "одна": 1, "одну": 1, "одно": 1, "два": 2, "две": 2, "три": 3, "четыре": 4,
         "пять": 5, "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10}
_LAST = re.compile(r"^последн")
_ALL = {"все", "всё", "обе", "оба", "всех", "каждую", "каждое"}
_NUMBER_NOUN = {"номер", "номером", "пункт", "вариант"}


def parse_index(text: str, n: int, allow_last: bool = True) -> "int | None":
    """«первую», «номер два», «2», «последнюю» -> индекс с 0, если он есть в списке из n."""
    if n <= 0:
        return None
    for w in normalize(text).split():
        if w.isdigit():
            k = int(w)
        elif w in _CARD:
            k = _CARD[w]
        elif _LAST.match(w):
            if allow_last:
                return n - 1
            continue
        else:
            k = next((v for stem, v in _ORD_STEMS.items() if w.startswith(stem)), 0)
        if 1 <= k <= n:
            return k - 1
    return None


def has_all(text: str) -> bool:
    return any(w in _ALL for w in normalize(text).split())


# ---------- служебные слова ответов ----------
CANCEL = {"отмена", "отмени", "отменить", "не надо", "не нужно", "забудь", "ничего", "отбой",
          "неважно", "не важно", "передумал", "передумала", "проехали", "ладно не надо"}
YES = {"да", "давай", "ага", "угу", "конечно", "можно", "ну давай", "да конечно", "yes", "ок да",
       "хочу", "да давай", "давай открой", "да открой", "открой", "открывай", "удали", "удаляй",
       "отправляй", "отправь", "да удали", "да отправь", "подтверждаю", "верно", "точно",
       "разумеется", "само собой", "ну да", "да да", "окей да", "делай", "выполняй", "согласен"}
NO = {"нет", "не", "неа", "не надо", "не нужно", "нет спасибо", "не открывай", "отмена",
      "не стоит", "нет не надо", "не хочу", "ну нет", "не удаляй", "не отправляй", "отбой",
      "забудь", "ни в коем случае", "нет нет", "стоп"}
_YES_FIRST = {"да", "давай", "ага", "угу", "конечно", "ок", "окей", "ну", "точно"}
_NO_FIRST = {"нет", "неа", "не"}


def _is_yes(norm):
    if norm in YES:
        return True
    w = norm.split()
    return bool(w) and w[0] in _YES_FIRST and len(w) <= 3 and not any(x in _NO_FIRST for x in w)


def _is_no(norm):
    if norm in NO:
        return True
    w = norm.split()
    return bool(w) and w[0] in _NO_FIRST and len(w) <= 3


def _best_option(norm, options):
    """Вариант, на который похожа фраза («молоко» -> «купить молоко»). Однозначный или None."""
    try:
        from rapidfuzz import fuzz
    except Exception:
        return None
    words = [w for w in norm.split() if len(w) >= 4]
    scored = []
    for i, o in enumerate(options):
        ow = normalize(o).split()
        hits = sum(1 for w in words if any(fuzz.ratio(w, x) >= 85 for x in ow if len(x) >= 4))
        scored.append((hits, i))
    scored.sort(reverse=True)
    if scored and scored[0][0] > 0 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1]
    return None


def resolve(q: Question, text: str, is_command=None):
    """Ответ на вопрос -> ("cancel", None) | ("answer", значение) | ("none", None).
    is_command(norm) - явная новая команда (для text-вопросов)."""
    norm = normalize(text)
    if not norm:
        return "none", None
    if q.kind == "yes_no":
        if _is_yes(norm):
            return "answer", True
        if _is_no(norm) or norm in CANCEL:
            return "cancel", None
        return "none", None
    if norm in CANCEL or _is_no(norm) and len(norm.split()) <= 2:
        return "cancel", None
    if q.kind == "choice":
        if q.allow_all and has_all(norm):
            return "answer", "all"
        idx = parse_index(norm, len(q.options))
        if idx is None:
            idx = _best_option(norm, q.options)
        return ("answer", idx) if idx is not None else ("none", None)
    if q.kind == "number":
        from timeparse import words_to_digits
        return ("answer", text) if re.search(r"\d+", words_to_digits(norm)) else ("none", None)
    if q.kind == "time":
        from timeparse import parse_when, prepare, find_duration
        if parse_when(text, datetime.now()) or find_duration(prepare(text)) \
                or re.search(r"\d", prepare(text)):
            return "answer", text
        return "none", None
    # text: любая фраза, кроме явной новой команды
    if is_command is not None and is_command(norm):
        return "none", None
    return "answer", text


# ---------- ожидающий вопрос ----------
_lock = threading.Lock()
_pending = {}            # источник -> [Question, до какого времени]


def set_pending(source: str, q: Question, ttl: float = TTL):
    with _lock:
        _pending[source] = [q, time.time() + ttl]


def peek(source: str):
    with _lock:
        item = _pending.get(source)
        if item and time.time() <= item[1]:
            return item[0]
        _pending.pop(source, None)
    return None


def pop(source: str):
    """Забрать ожидающий вопрос (он закрывается в любом случае)."""
    with _lock:
        item = _pending.pop(source, None)
    return item[0] if item and time.time() <= item[1] else None


def touch(source: str, ttl: float = TTL):
    """Озвучка закончилась - отсчёт ожидания ответа идёт с этого момента."""
    with _lock:
        if source in _pending:
            _pending[source][1] = time.time() + ttl


def clear():
    with _lock:
        _pending.clear()


# ---------- варианты вслух ----------
def _short(text: str, limit: int = 70) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def choose(prompt: str, options, on_answer, one: str = "Подтвердить", allow_all: bool = False,
           confirmed=None):
    """Вопрос с выбором. Вариант один - сразу «да/нет» (confirmed(0) на «да», если задан: само «да»
    уже подтверждение, второй раз не спрашиваем). -> Question или None, если вариантов нет."""
    opts = [_short(o) for o in options][:MAX_OPTIONS]
    if not opts:
        return None
    if len(opts) == 1:
        return Question(f"{one} «{opts[0]}»?", kind="yes_no",
                        on_answer=lambda _yes: (confirmed or on_answer)(0))
    spoken = " ".join(f"{_ORD_WORDS[i]}: {o}." for i, o in enumerate(opts))
    return Question(f"{prompt} {spoken}", kind="choice", options=opts,
                    on_answer=on_answer, allow_all=allow_all)


def confirm(text: str, on_yes) -> Question:
    """Вопрос «да/нет»: на «да» вызовется on_yes()."""
    return Question(text, kind="yes_no", on_answer=lambda _yes: on_yes())
