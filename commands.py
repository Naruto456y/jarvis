"""
Все команды проекта Джарвис.
Каждая команда регистрируется через @registry.command.

Шаблон:
    @registry.command(patterns, description, category, priority)
    def my_command(text):
        # ... логика ...
        return "Что сказать пользователю"
"""

import app_index
import klog
import persona
import security
from core import registry, current_source, current_woke, ask_yes_no, gig_chat
from dialog import Question

import os
import re
import sys
import time
import random
import webbrowser
import subprocess
import threading
from urllib.parse import quote
from datetime import datetime, timedelta, date
from pathlib import Path

import keyboard
import mouse
import psutil
import requests
import AppOpener


from config import (
    APP_PATHS, GAMES_PATHS, TIMER_PATH, BUILTIN_APPS,
    WEATHER_API_KEY, WEATHER_CITY, WEATHER_COORDS, YANDEX_MUSIC_EXE,
    GREETINGS, THANKS_RESPONSES, OK_RESPONSES, SEARCH_RESPONSES,
)

try:
    from PIL import ImageGrab
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    from help_manager import GigaChat, Manager
    Manager.load_env()
    _gig = GigaChat()
    GIGACHAT_AVAILABLE = True
except ImportError:
    print("[commands] help_manager (pycraft-tools) не установлен — GigaChat отключён, "
          "остальные команды работают. Поставить: pip install pycraft-tools")
    _gig = None
    GIGACHAT_AVAILABLE = False
except Exception as e:
    print(f"[commands] GigaChat недоступен ({e}) — ИИ-ответы отключены, остальное работает")
    _gig = None
    GIGACHAT_AVAILABLE = False

BASE_DIR = Path(__file__).parent


def _r(lst):
    return random.choice(lst)


def _launch_game(key):
    path = GAMES_PATHS.get(key)
    if path and os.path.exists(path):
        try:
            subprocess.Popen([sys.executable, path], shell=False)
            return "Запускаю игру"
        except Exception as e:
            return f"Ошибка запуска: {e}"
    return "Файл игры не найден"


def _get_volume():
    try:
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = cast(interface, POINTER(IAudioEndpointVolume))
        return vol.GetMasterVolumeLevelScalar()
    except Exception:
        return 0.5


def _set_volume(level):
    try:
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = cast(interface, POINTER(IAudioEndpointVolume))
        vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)
        return True
    except Exception:
        return False


def _strip_words(q, words):
    for w in sorted(words, key=len, reverse=True):   # сначала длинные фразы
        q = q.replace(w, "")
    return " ".join(q.split())


def _extract_query(text, words):
    q = text.lower()
    # всё, что до команды («пофиг а открой obsidian»), — не название;
    # но если после команды пусто («bsidin открой») — название стоит перед ней
    found = [m.start() for w in words if (m := re.search(rf"(?<!\w){re.escape(w)}(?!\w)", q))]
    tail = _strip_words(q[min(found):], words) if found else ""
    return tail or _strip_words(q, words)


def _mouse_patterns(*directions):
    return [f"{noun} {d}" for noun in ("мышь", "мышку", "курсор", "указатель")
            for d in directions]


def _scroll_patterns(direction):
    verbs = ("скролл", "скролль", "прокрути", "пролистай", "листай", "промотай")
    return [f"{v} {direction}" for v in verbs]


_TYPE_WORDS = ["напечатай текст", "набери текст", "введи текст",
               "напечатай", "набери", "введи", "напиши"]
_KEY_WORDS = ["нажми на клавишу", "нажми клавишу", "нажми на кнопку", "нажми кнопку", "нажми"]
_YT_WORDS = ["найди в ютуби", "найди в ютубе", "найди на ютубе", "найди в ютюбе",
             "найди в youtube", "найди на youtube", "поищи в ютубе", "поищи на ютубе",
             "поищи в youtube", "ищи в ютубе", "видео в ютубе", "найди видео",
             "поищи видео", "покажи видео", "найди ролик"]
_WEB_WORDS = ["найди в интернете", "поищи в интернете", "найди в яндексе",
              "поищи в яндексе", "найди в гугле", "поищи в гугле",
              "найди информацию о", "найди информацию об", "найди информацию про",
              "поищи информацию о", "найди", "поищи", "погугли", "загугли",
              "поиск", "пробей"]
_MUSIC_WORDS = ["включи музыку", "поставь музыку", "запусти музыку", "давай музыку",
                "сыграй музыку", "включи песню", "поставь песню", "сыграй песню",
                "включи трек", "поставь трек", "включи музон", "поставь музон",
                "послушаем музыку", "включи что-нибудь повеселее", "включи что-нибудь веселое",
                "включи что-нибудь послушать", "поставь что-нибудь для настроения",
                "включи что-нибудь для настроения", "что-нибудь для настроения", "включи что-нибудь пободрее", "поставь что-нибудь повеселее",
                "музыка", "музон", "музло", "трек", "песня"]
_OPEN_WORDS = ["открой приложение", "открой программу", "запусти приложение",
               "запусти программу", "открой", "запусти"]
_CLOSE_WORDS = ["закрой приложение", "закрой программу", "закрыть программу",
                "завершить программу", "прикрой-ка", "прикрой ка", "закрой-ка", "закрой ка", "прикрой",
                "закрой", "закрыть"]
_DRAW_WORDS = ["нарисуй", "покажи картинку", "покажи картинки", "покажи изображение",
               "покажи фото", "найди картинку", "найди картинки", "найди изображение",
               "найди фото", "как выглядит", "изображение", "картинку", "картинки"]
_TR_EN = ["переведи на английский язык", "переведи на английский", "переведи на английском",
          "переведи по английски", "переведи по-английски", "переведи на инглиш",
          "переведи на англ", "как будет по английски", "как будет по-английски",
          "как сказать по английски", "как сказать по-английски",
          "как по английски", "как по-английски", "перевод на английский"]
_TR_RU = ["переведи на русский язык", "переведи на русский", "переведи на русском",
          "переведи по русски", "переведи по-русски", "переведи на рус",
          "как будет по русски", "как будет по-русски", "как сказать по русски",
          "как сказать по-русски", "как по русски", "как по-русски", "перевод на русский"]
_TIMER_WORDS = ["поставь таймер на", "поставь таймер", "заведи таймер на", "заведи таймер",
                "включи таймер на", "включи таймер", "запусти таймер на", "запусти таймер",
                "засеки время", "засеки", "таймер на", "таймер"]
_ON_VERBS = ["включи", "зажги"]       # «вруби» nlu и так превращает в «включи»
_OFF_VERBS = ["выключи", "погаси", "выруби", "потуши", "отключи"]
# что гасим/зажигаем: свет, лампы по именам из дома Юсуфа (Саске, Сакура, «Верхний свет»), «все лампы»
_LIGHT_OBJ = ["свет", "лампу", "лампочку", "светильник", "освещение", "подсветку", "весь свет", "все лампы",
              "верхний свет", "саске", "саску", "сакуру", "сакура", "шаринган"]
_LIGHT_ON = [f"{v} {o}" for v in _ON_VERBS for o in _LIGHT_OBJ] + ["дай свет"]
_LIGHT_OFF = [f"{v} {o}" for v in _OFF_VERBS for o in _LIGHT_OBJ] + ["убери свет"]
_BRIGHT = ["поставь яркость", "установи яркость", "сделай яркость", "выставь яркость",
           "измени яркость", "яркость на", "яркость", "яркость света"]
_BRIGHT_REL = ["сделай свет ярче", "сделай ярче", "свет ярче", "ярче свет", "поярче", "сделай поярче",
               "прибавь свет", "добавь света", "добавь свет", "прибавь яркость", "увеличь яркость",
               "сделай светлее", "сделай посветлее", "посветлее", "яркость побольше",
               "сделай свет темнее", "сделай темнее", "свет темнее", "сделай потемнее", "потемнее",
               "убавь свет", "убавь яркость", "уменьши яркость", "сделай тусклее", "потусклее",
               "яркость поменьше", "сделай свет тусклее"]
_TEMP = ["поставь цветовую температуру", "установи цветовую температуру",
         "выставь цветовую температуру", "поставь температуру света",
         "выставь температуру света", "цветовая температура", "цветовую температуру",
         "температура света", "температуру света"]
_TEMP_WORDS = ["теплый свет", "тёплый свет", "холодный свет", "нейтральный свет", "дневной свет", "белый свет",
               "сделай свет теплее", "сделай теплее", "свет теплее", "потеплее", "сделай свет холоднее",
               "сделай холоднее", "свет холоднее", "похолоднее", "сделай свет теплым", "сделай свет тёплым",
               "сделай свет холодным", "сделай свет нейтральным", "сделай свет дневным"]
_SCENE_WORDS = ["включи сцену", "поставь сцену", "сделай сцену", "сцена света", "сцену света", "режим света",
                "световой режим", "цветовая сцена", "цветовую сцену", "сцена на лампе"]
_SCENARIO_RUN = ["запусти сценарий", "включи сценарий", "активируй сценарий", "выполни сценарий", "сценарий",
                 "запусти сценарий умного дома"]
_SCENARIO_LIST = ["какие сценарии", "список сценариев", "мои сценарии", "покажи сценарии", "какие есть сценарии"]
_STATUS = ["статус лампы", "статус света", "статус светильника", "состояние лампы",
           "состояние света", "горит ли свет", "горит ли лампа", "включен ли свет",
           "включён ли свет", "включена ли лампа", "свет горит", "лампа горит", "горит ли", "включена ли",
           "включен ли", "включён ли"]
_HOME_OVERVIEW = ["что включено дома", "что включено в доме", "что дома включено", "что горит",
                  "что горит дома", "какой свет включен", "какой свет включён", "что включено",
                  "состояние дома", "состояние умного дома", "статус дома", "статус умного дома",
                  "что в умном доме", "что с умным домом", "что с домом", "обзор дома"]


# ============================================================
#  ОСНОВНЫЕ
# ============================================================

@registry.command(
    ["привет", "здравствуй", "здравствуйте", "хай", "добрый день", "добрый вечер",
     "доброе утро", "приветствую", "приветик", "здарова", "здорово",
     "салют", "йоу", "хеллоу", "hello"],
    "Поздороваться", "Основные", priority=10,
)
def greeting(text):
    # одно приветствие по времени суток («Добрый вечер!»), без второго «Привет! Что нужно?»
    return persona.greeting()


@registry.command(
    ["как дела", "как жизнь", "как настроение", "как ты", "как поживаешь",
     "как твои дела", "как у тебя дела", "как сам", "как оно", "как самочувствие"],
    "Узнать состояние", "Основные", priority=10,
)
def how_are_you(text):
    return "Всё отлично! Готов к работе."


@registry.command(
    ["молодец", "спасибо", "благодарю", "умница", "красава", "мерси", "благодарствую",
     "респект", "умничка", "хорошая работа", "отличная работа", "ты лучший",
     "ты лучшая", "браво", "так держать"],
    "Похвалить", "Основные", priority=10,
)
def thanks(text):
    # «красавчик, молодец, так, открой клод» — похвала по пути, главное — команда после неё
    if re.search(r"\b(?:открой|запусти|включи|выключи|поставь|найди|сделай|покажи|скажи|напиши)\b", text):
        return None
    return _r(THANKS_RESPONSES)


@registry.command(
    ["до встречи", "до скорого", "увидимся", "всего доброго", "всего хорошего", "хорошего дня",
     "бывай", "спокойной ночи", "до завтра", "доброй ночи", "сладких снов"],
    "Попрощаться", "Основные", priority=20,
)
def goodbye(text):
    if len(text.split()) > 6:
        return None                   # длинная фраза с «до встречи» внутри — не прощание
    if re.search(r"спокойной ночи|доброй ночи|сладких снов", text):
        return "Спокойной ночи! Сладких снов."
    if "до завтра" in text:
        return "До завтра!"
    return "До свидания!"


# ============================================================
#  СИСТЕМНАЯ ИНФОРМАЦИЯ
# ============================================================

@registry.command(
    ["время", "который час", "сколько времени", "сколько сейчас времени",
     "который сейчас час", "сколько на часах", "сколько там времени",
     "сколько щас времени", "сколько время", "сколько сейчас время", "который щас час",
     "скажи время", "подскажи время", "текущее время"],
    "Текущее время", "Система",
)
def get_time(text):
    return f"Сейчас {datetime.now().strftime('%H:%M')}"


_WEEKDAYS_RU = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
_MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
               "сентября", "октября", "ноября", "декабря"]


@registry.command(
    ["дата", "какое сегодня число", "какой сегодня день", "какое число",
     "какая сегодня дата", "какое число сегодня", "сегодняшняя дата",
     "какой сегодня день недели", "какой день недели"],
    "Текущая дата", "Система",
)
def get_date(text):
    now = datetime.now()
    if "недел" in text:
        return f"Сегодня {_WEEKDAYS_RU[now.weekday()]}."
    return f"Сегодня {_WEEKDAYS_RU[now.weekday()]}, {now.day} {_MONTHS_GEN[now.month - 1]} {now.year} года."


@registry.command(
    ["батарея", "заряд", "уровень заряда", "состояние батареи", "батарейка",
     "сколько заряда", "сколько процентов", "сколько осталось заряда",
     "что с батареей", "сколько батареи", "сколько зарядки", "процент заряда"],
    "Уровень батареи", "Система",
)
def get_battery(text):
    b = psutil.sensors_battery()
    if not b:
        return "Информация о батарее недоступна"
    status = "заряжается" if b.power_plugged else "не заряжается"
    return f"Батарея {status}. Уровень: {b.percent}%"


# ============================================================
#  ПИТАНИЕ
# ============================================================

@registry.command(
    ["выключи компьютер", "выключи комп", "выключи пк", "выключи ноутбук",
     "выруби компьютер", "выруби комп", "выруби пк", "отключи компьютер",
     "заверши работу", "шатдаун", "shutdown", "выключи систему",
     "заверши работу компьютера", "отключи пк", "выруби ноутбук", "выключение компьютера"],
    "Выключить ПК", "Система", risky=True,
)
def shutdown_pc(text):
    os.system("shutdown /s /t 10")
    return "Выключаю компьютер через 10 секунд"


@registry.command(
    ["перезагрузка", "перезагрузи компьютер", "перезагрузи комп", "перезагрузи пк",
     "перезагрузи ноутбук", "перезапусти компьютер", "перезапусти комп",
     "ребут", "рестарт", "рестартни комп"],
    "Перезагрузить ПК", "Система", risky=True,
)
def restart_pc(text):
    os.system("shutdown /r /t 5")
    return "Перезагружаю компьютер"


@registry.command(
    ["спящий режим", "уснуть", "спать", "сон", "в спящий режим", "режим сна",
     "усыпи компьютер", "усыпи комп", "засыпай", "переведи в спящий режим", "включи спящий режим",
     "отправь в сон", "усыпи пк", "усыпи ноутбук", "компьютер спать", "режим ожидания"],
    "Спящий режим", "Система", risky=True,
)
def sleep_pc(text):
    _sleep_later(1.5)
    return "Ухожу в спящий режим"


def _modern_standby():
    """У ноутбука нет обычного сна S3, только Modern Standby (S0): там SetSuspendState
    уводит в гибернацию, и будит её лишь кнопка питания."""
    import ctypes
    caps = (ctypes.c_ubyte * 128)()          # SYSTEM_POWER_CAPABILITIES: [5] SystemS3, [20] AoAc
    try:
        if ctypes.windll.powrprof.GetPwrCapabilities(ctypes.byref(caps)):
            return bool(caps[20]) or not caps[5]
    except Exception:
        pass
    return False


def _sleep_later(delay):
    """Сон через delay с — чтобы Джарвис успела договорить. Просыпается от клавиатуры/мыши."""
    def go():
        import ctypes
        if _modern_standby():
            # погасить экран = так Windows и засыпает в Modern Standby (как по кнопке «Сон»)
            ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
        else:
            ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
    threading.Timer(delay, go).start()


@registry.command(
    ["гибернация", "режим гибернации", "в гибернацию", "переведи в гибернацию", "усыпи глубоко"],
    "Гибернация", "Система", risky=True,
)
def hibernate_pc(text):
    threading.Timer(1.5, lambda: os.system("shutdown /h")).start()
    return "Перехожу в гибернацию"


@registry.command(
    ["выйди из системы", "выйди из аккаунта", "смени пользователя", "разлогинься"],
    "Выйти из системы", "Система", risky=True,
)
def logoff_pc(text):
    threading.Timer(1.5, lambda: os.system("shutdown /l")).start()
    return "Выхожу из системы"


@registry.command(
    ["выключи экран", "выключи монитор", "погаси экран", "отключи экран", "отключи монитор",
     "выруби экран", "выруби монитор", "потуши экран"],
    "Выключить экран", "Система", priority=16,
)
def monitor_off(text):
    import ctypes
    # HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2 = выключить; мышь/клавиша включит обратно
    threading.Timer(1.0, lambda: ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)).start()
    return "Выключаю экран"


@registry.command(
    ["заблокируй компьютер", "блокировка", "заблокируй пк", "блокни", "заблокируй",
     "заблокируй комп", "заблокируй экран", "заблокировать компьютер",
     "залочь комп", "лочь комп"],
    "Заблокировать ПК", "Система",
)
def lock_pc(text):
    os.system("rundll32.exe user32.dll,LockWorkStation")
    return "Экран заблокирован"


@registry.command(
    ["отмени выключение", "отмени перезагрузку", "отмена выключения", "отбой выключения",
     "не выключай компьютер", "не выключай комп", "отмени shutdown",
     "отмени завершение работы"],
    "Отменить выключение/перезагрузку", "Система", priority=25,
)
def cancel_shutdown(text):
    r = subprocess.run(["shutdown", "/a"], capture_output=True)
    if r.returncode == 0:
        return "Отменил, компьютер не выключится"
    return "Нечего отменять"


# ============================================================
#  ОКНА
# ============================================================

@registry.command(
    ["сверни окно", "сверни", "свернуть окно", "свернуть", "сверни это окно",
     "спрячь окно", "убери окно", "минимизируй окно", "минимизируй", "сверни программу"],
    "Свернуть окно", "Система",
)
def minimize_window(text):
    # win+down развёрнутое окно лишь уменьшал — сворачиваем активное окно напрямую
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "Нет активного окна."
    user32.ShowWindow(hwnd, 6)      # SW_MINIMIZE
    return "Свернул."


@registry.command(
    ["обзор окон", "обзор окна", "покажи все окна", "показать все окна", "все окна", "переключение окон",
     "переключи окна", "покажи окна", "показать окна", "открой обзор окон", "режим обзора"],
    "Обзор окон (Win+Tab)", "Система", priority=5,
)
def task_view(text):
    if re.search(r"закр|свер|убер|скрой", text):
        return None                     # «закрой все окна» - не обзор
    keyboard.send("win+tab")
    return "Показываю все окна"


_CLOSE_WINDOW_WORDS = ["закрой окно", "закрой это окно", "закрыть окно", "закрой текущее окно",
                       "закрой активное окно", "закрой это"]


@registry.command(
    _CLOSE_WINDOW_WORDS,
    "Закрыть окно", "Система", priority=5, risky=True,
)
def close_window(text):
    # «закрой окно обсидиана»: названа программа - закрываем её, а не окно, которое сейчас активно
    named = _extract_query(text, _CLOSE_WINDOW_WORDS + ["окно", "окна", "окне", "закрой", "закрыть",
                                                       "пожалуйста", "ка"])
    if named and named not in ("это", "текущее", "активное"):
        return close_app(f"закрой {named}")
    keyboard.send("alt+f4")
    return _r(OK_RESPONSES)


@registry.command(
    ["закрой вкладку", "закрыть вкладку", "закрой эту вкладку", "закрой текущую вкладку",
     "закрой вкладку в браузере", "закрой вклодку", "закрой вкладка"],
    "Закрыть вкладку браузера", "Система", priority=6, risky=True,
)
def close_tab(text):
    keyboard.send("ctrl+w")
    return "Вкладка закрыта"


@registry.command(
    ["закрой несколько вкладок", "закрой две вкладки", "закрой три вкладки", "закрой пять вкладок",
     "закрой все вкладки", "закрой вкладки", "закрыть вкладки"],
    "Закрыть несколько вкладок", "Система", priority=6, risky=True,
)
def close_tabs(text):
    """«закрой три вкладки» — N раз ctrl+w; «закрой все вкладки» — окно браузера целиком не трогаем,
    закрываем до 10 вкладок. Без числа — две."""
    q = text.lower()
    nums = {"две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7,
            "восемь": 8, "девять": 9, "десять": 10}
    if "все" in q.split():
        n = 10
    else:
        m = re.search(r"\d+", q)
        n = int(m.group()) if m else next((v for k, v in nums.items() if k in q.split()), 2)
    n = max(1, min(n, 10))
    for _ in range(n):
        keyboard.send("ctrl+w")
        time.sleep(0.15)
    return f"Закрыл вкладок: {n}"


@registry.command(
    ["верни вкладку", "открой закрытую вкладку", "восстанови вкладку", "верни закрытую вкладку",
     "открой последнюю закрытую вкладку"],
    "Вернуть закрытую вкладку", "Система", priority=6,
)
def reopen_tab(text):
    keyboard.send("ctrl+shift+t")
    return "Вернул вкладку"


@registry.command(
    ["открой проводник", "проводник", "файловый менеджер", "папка", "запусти проводник",
     "открой папку", "открой файлы", "покажи файлы", "открой мой компьютер",
     "открой этот компьютер"],
    "Открыть проводник", "Система", priority=5,
)
def open_explorer(text):
    keyboard.send("win+e")
    return "Проводник открыт"


@registry.command(
    ["открой настройки", "настройки", "параметры", "открой параметры",
     "зайди в настройки", "покажи настройки", "настройки windows", "настройки винды"],
    "Открыть настройки", "Система", priority=5,
)
def open_settings(text):
    keyboard.send("win+i")
    return "Настройки открыты"


# ============================================================
#  ГРОМКОСТЬ
# ============================================================

@registry.command(
    ["громче", "увеличь громкость", "прибавь громкость", "погромче", "добавь громкость",
     "добавь звук", "прибавь звук", "повысь громкость", "звук погромче",
     "слишком тихо", "не слышно", "ничего не слышно", "прибавь а то не слышно"],
    "Громкость +", "Медиа", priority=5,
)
def volume_up(text):
    new = min(1.0, _get_volume() + 0.1)
    _set_volume(new)
    return f"Громкость {int(new * 100)}%"


@registry.command(
    ["тише", "уменьши громкость", "сбавь громкость", "потише", "убавь громкость",
     "убавь звук", "понизь громкость", "уменьши звук", "слишком громко",
     "очень громко", "не так громко", "убавь а то уши болят", "уши болят", "убавь а то громко"],
    "Громкость −", "Медиа", priority=5,
)
def volume_down(text):
    new = max(0.0, _get_volume() - 0.1)
    _set_volume(new)
    return f"Громкость {int(new * 100)}%"


@registry.command(
    ["громкость", "поставь громкость", "установи громкость", "выставь громкость",
     "сделай громкость", "измени громкость", "звук на", "поставь звук на",
     "максимальная громкость", "минимальная громкость", "на полную громкость"],
    "Установить громкость", "Медиа",
)
def set_volume(text):
    if "макс" in text:
        _set_volume(1.0)
        return "Максимальная громкость"
    if "мин" in text:
        _set_volume(0.0)
        return "Минимальная громкость"
    digits = "".join(filter(str.isdigit, text))
    if digits:
        vol = max(0, min(100, int(digits)))
        _set_volume(vol / 100)
        return f"Громкость {vol}%"
    return "Не понял громкость"


# ============================================================
#  МЫШЬ
# ============================================================

def _mouse_step(text, default=50):
    """«мышь вправо 25» -> 25 пикселей (1..500), без числа — default."""
    import re
    m = re.search(r"\d+", text)
    return max(1, min(500, int(m.group()))) if m else default


@registry.command(
    _mouse_patterns("вверх", "выше", "наверх"),
    "Мышь вверх", "Система", priority=5,
)
def mouse_up(text):
    mouse.move(0, -_mouse_step(text), absolute=False, duration=0.1)
    return "Мышь вверх"


@registry.command(
    _mouse_patterns("вниз", "ниже"),
    "Мышь вниз", "Система", priority=5,
)
def mouse_down(text):
    mouse.move(0, _mouse_step(text), absolute=False, duration=0.1)
    return "Мышь вниз"


@registry.command(
    _mouse_patterns("влево", "левее"),
    "Мышь влево", "Система", priority=5,
)
def mouse_left(text):
    mouse.move(-_mouse_step(text), 0, absolute=False, duration=0.1)
    return "Мышь влево"


@registry.command(
    _mouse_patterns("вправо", "правее"),
    "Мышь вправо", "Система", priority=5,
)
def mouse_right(text):
    mouse.move(_mouse_step(text), 0, absolute=False, duration=0.1)
    return "Мышь вправо"


@registry.command(
    ["левый клик", "левый", "лкм", "кликни", "клик", "щелкни", "щёлкни",
     "нажми лкм", "кликни левой", "левая кнопка мыши"],
    "ЛКМ", "Система",
)
def click_left(text):
    mouse.click("left")
    return "Левый клик"


@registry.command(
    ["правый клик", "правый", "пкм", "кликни правой", "щелкни правой", "щёлкни правой",
     "нажми пкм", "правая кнопка мыши", "контекстное меню"],
    "ПКМ", "Система", priority=2,
)
def click_right(text):
    mouse.click("right")
    return "Правый клик"


@registry.command(
    _scroll_patterns("вниз") + ["прокрути страницу вниз", "пролистай страницу вниз",
                                "прокрути ниже", "опусти страницу"],
    "Скролл вниз", "Система", priority=5,
)
def scroll_down(text):
    mouse.wheel(-3)
    return "Скролл вниз"


@registry.command(
    _scroll_patterns("вверх") + ["прокрути страницу вверх", "пролистай страницу вверх",
                                 "прокрути выше", "подними страницу"],
    "Скролл вверх", "Система", priority=5,
)
def scroll_up(text):
    mouse.wheel(3)
    return "Скролл вверх"


# ============================================================
#  КЛАВИАТУРА
# ============================================================

@registry.command(
    _TYPE_WORDS,
    "Напечатать текст", "Система", priority=11, risky=True,   # «напечатай привет» — не приветствие
)
def type_text(text):
    t = _extract_query(text, _TYPE_WORDS)
    if t:
        why = security.check_text(t)
        if why:
            klog.phrase("BLOCKED", current_source(), text, why)
            return f"Не буду это печатать: {why}."
        keyboard.write(t)
        return f"Напечатал: {t}"
    return Question("Что напечатать?")


# «нажми энтер», «нажми контрол плюс ц»: GigaAM пишет клавиши по-русски, а то и вперемешку («эntr»)
_KEY_RU = {
    "enter": ["энтер", "энтр", "ентер", "ентр", "интер", "энтра", "ентра", "ввод"],
    "space": ["пробел", "спейс"], "esc": ["эскейп", "искейп", "эск", "ескейп"],
    "tab": ["таб", "табуляция"], "backspace": ["бэкспейс", "бекспейс", "бэкспэйс", "стереть"],
    "delete": ["делит", "делете", "дилит"], "shift": ["шифт"], "ctrl": ["контрол", "контроль", "ктрл"],
    "alt": ["альт"], "win": ["вин", "виндоус", "виндовс", "windows"], "up": ["вверх"], "down": ["вниз"],
    "left": ["влево", "лево"], "right": ["вправо", "право"], "home": ["хоум"], "end": ["энд"],
    "caps lock": ["капс", "капслок"], "print screen": ["принтскрин", "скриншот"],
    "page up": ["пейдж ап"], "page down": ["пейдж даун"],
    **{f"f{i}": [f"ф{i}", f"эф{i}"] for i in range(1, 13)},
}
_KEY_BY_WORD = {w: k for k, words in _KEY_RU.items() for w in words}
_TO_RU_SOUND = str.maketrans({"a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г",
                              "h": "х", "i": "и", "k": "к", "l": "л", "m": "м", "n": "н", "o": "о",
                              "p": "п", "r": "р", "s": "с", "t": "т", "u": "у", "v": "в", "w": "в",
                              "y": "й", "z": "з"})


def _one_key(word):
    import difflib
    w = word.lower().replace("ё", "е")
    if w in _KEY_BY_WORD:
        return _KEY_BY_WORD[w]
    if w.isascii() and (len(w) == 1 or w in _KEY_RU):       # «c», «enter», «f5» — уже по-английски
        return w
    ru = w.translate(_TO_RU_SOUND)
    if ru in _KEY_BY_WORD:
        return _KEY_BY_WORD[ru]
    close = difflib.get_close_matches(ru, list(_KEY_BY_WORD), n=1, cutoff=0.75)
    return _KEY_BY_WORD[close[0]] if close else w


def key_combo(spoken):
    """«контрол плюс ц» -> «ctrl+ц», «эntr» -> «enter», «стрелка вверх» -> «up»."""
    t = spoken.lower()
    for name in ("пейдж ап", "пейдж даун"):
        t = t.replace(name, name.replace(" ", "_"))
    words = [w for w in re.split(r"[\s+]+", t) if w and w not in (
        "плюс", "стрелка", "стрелку", "стрелочка", "стрелочку", "стрелочки", "клавишу", "и")]
    return "+".join(_one_key(w.replace("_", " ")) for w in words)


@registry.command(
    ["энтер", "энтр", "ентер", "интер", "ввод", "нажми энтер", "нажми энтр", "нажми ентер",
     "нажми интер", "нажми ввод", "enter", "нажми enter"],
    "Нажать Enter", "Система", priority=6,
)
def press_enter(text):
    keyboard.send("enter")
    return "Нажал enter"


def _is_real_key(combo):
    try:
        return all(keyboard.key_to_scan_codes(k) for k in combo.split("+"))
    except Exception:
        return False


@registry.command(
    _KEY_WORDS,
    "Нажать клавишу", "Система", risky=True,
)
def press_key(text):
    spoken = _extract_query(text, _KEY_WORDS)
    if spoken:
        key = key_combo(spoken)
        if not _is_real_key(key):          # «нажми кнопку ок» — это кнопка на экране, а не клавиша
            from features.click_button import click_by_name
            return click_by_name(spoken)[1]
        why = security.check_keys(key)
        if why:
            klog.phrase("BLOCKED", current_source(), text, why)
            return f"Не буду: {why}."
        try:
            keyboard.send(key)
            return f"Нажал {key}"
        except Exception as e:
            return f"Не удалось нажать {key}: {e}"
    return Question("Какую клавишу?")


# ============================================================
#  ПОИСК И ИНТЕРНЕТ
# ============================================================

@registry.command(
    _YT_WORDS,
    "Поиск на YouTube", "Интернет", priority=5, followup="найди в ютубе {arg}",
)
def search_youtube(text):
    query = _extract_query(text, _YT_WORDS)
    if not query:
        return Question("Что искать?")
    try:
        from youtube_search import YoutubeSearch
        results = YoutubeSearch(query, max_results=1).to_dict()
        if results:
            webbrowser.open(f"https://youtube.com{results[0]['url_suffix']}")
            return "Вот что удалось найти"
    except Exception as e:
        print(f"[youtube] {e}")
    return "Не удалось найти видео"


@registry.command(
    _WEB_WORDS,
    "Поиск в интернете", "Интернет", followup="найди {arg}",
)
def search_web(text):
    query = _extract_query(text, _WEB_WORDS)
    if not query:
        return Question("Что искать?")
    webbrowser.open(f"https://yandex.ru/search/?text={quote(query)}")
    from features import web
    web.remember_search(query)
    return Question(f"{_r(SEARCH_RESPONSES)} Открыть первую ссылку?", kind="yes_no",
                    on_answer=lambda _yes: web.open_first(query))


@registry.command(
    ["youtube", "ютуб", "открой ютуб", "ютюб", "ютьюб", "запусти ютуб",
     "зайди на ютуб", "включи ютуб", "покажи ютуб"],
    "Открыть YouTube", "Интернет", priority=5,
)
def open_youtube(text):
    webbrowser.open("https://youtube.com")
    return _r(OK_RESPONSES)


# ---- погода: город из фразы ----

_CITY_RE = re.compile(r"\b(?:в|во)\s+([a-zа-яё\-]+(?:\s+[a-zа-яё\-]+)?)")
_CITY_STOP = {"сегодня", "завтра", "сейчас", "послезавтра", "вечером", "утром",
              "днем", "днём", "ночью", "на", "по", "и", "а", "подробно", "подробнее",
              "детально", "влажность", "ветер", "прогноз", "погода", "погоду",
              "школу", "школе", "садик", "магазин", "парк", "гости", "кино", "поход"}
_CITY_ALIASES = {
    "питер": "Санкт-Петербург", "питере": "Санкт-Петербург", "спб": "Санкт-Петербург",
    "петербург": "Санкт-Петербург", "петербурге": "Санкт-Петербург",
    "санкт-петербурге": "Санкт-Петербург", "санкт петербурге": "Санкт-Петербург",
    "мск": "Москва", "екб": "Екатеринбург", "нск": "Новосибирск",
    "нижнем новгороде": "Нижний Новгород", "ростове": "Ростов-на-Дону",
    "ростове-на-дону": "Ростов-на-Дону", "нью-йорке": "Нью-Йорк",
    "нью йорке": "Нью-Йорк", "сочи": "Сочи",
    "сосенках": "Сосенки", "сосенки": "Сосенки", "коммунарке": "Сосенки", "коммунарка": "Сосенки",
}


def _extract_city(text):
    """«погода в Питере сегодня» -> «питере»; без города — город по умолчанию."""
    m = _CITY_RE.search(text.lower())
    if not m:
        return WEATHER_CITY
    words = []
    for w in m.group(1).split():
        if w in _CITY_STOP:
            break
        words.append(w)
    return " ".join(words) or WEATHER_CITY


def _city_candidates(name):
    """Предложный падеж -> варианты названия: «москве» -> москва, «казани» -> казань."""
    key = name.lower()
    if key in _CITY_ALIASES:
        return [_CITY_ALIASES[key]]
    words = key.split()
    head, last = " ".join(words[:-1]), words[-1]
    stems = [last, last[:-1] + "а", last[:-1] + "я", last[:-1] + "ь", last[:-1], last[:-2] + "ий"]
    out = []
    for s in stems:
        cand = f"{head} {s}".strip()
        if cand not in out and len(s) > 1:
            out.append(cand)
    return out


def _place(city):
    """Город по умолчанию (Сосенки) — по координатам: по названию OpenWeather его не знает."""
    if city.lower() == WEATHER_CITY.lower() and WEATHER_COORDS:
        return {"lat": WEATHER_COORDS[0], "lon": WEATHER_COORDS[1]}
    return {"q": city}


def _fetch_weather(city):
    """-> dict ответа OpenWeather или None, если такого города нет."""
    r = requests.get(
        "http://api.openweathermap.org/data/2.5/weather",
        params={**_place(city), "appid": WEATHER_API_KEY, "units": "metric", "lang": "ru"},
        timeout=10,
    )
    if r.status_code == 404:
        return None
    return r.json()


def _resolve_weather(text, fetch):
    """Перебрать варианты названия города. -> (данные, название) или (None, имя)."""
    name = _extract_city(text)
    for candidate in _city_candidates(name):
        data = fetch(candidate)
        if data:
            return data, candidate
    return None, name


def _weather_advice(text, temp, desc):
    """Совет к погоде, если спросили «нужен ли зонт» / «как одеться»."""
    tips = []
    if re.search(r"зонт|дожд", text):
        wet = re.search(r"дожд|ливен|гроз|морос", desc)
        tips.append("Зонт лучше взять." if wet else "Дождя нет, зонт не нужен.")
    if re.search(r"одеть|надеть|холодно|тепло", text):
        tips.append("Надевай зимнюю куртку, шапку и перчатки." if temp <= -5 else
                    "Нужна тёплая куртка и шапка." if temp <= 5 else
                    "Подойдёт лёгкая куртка или толстовка." if temp <= 15 else
                    "Тепло — хватит футболки." if temp >= 22 else "Хватит кофты.")
    return (". " + " ".join(tips)) if tips else ""


def _wind(speed):
    return f"ветер {round(speed)} м/с"


@registry.command(
    ["погода", "температура на улице", "какая погода", "что на улице", "погоду", "погоде",
     "погодка", "прогноз", "сколько градусов", "сколько сейчас градусов", "сколько щас градусов", "сколько там градусов", "какая температура", "что с погодой",
     "как на улице", "холодно ли", "тепло ли", "нужен ли зонт", "брать ли зонт",
     "взять зонт", "нужен зонт", "будет ли дождь", "идет ли дождь", "идёт ли дождь",
     "холодно на улице", "тепло на улице", "как одеться", "что надеть", "во что одеться"],
    "Узнать погоду", "Интернет", followup="погода в {arg}",
)
def get_weather_cmd(text):
    if re.search(r"\bзавтра\b|\bпрогноз|\bна (3|три|неделю)\b|\bвыходн", text):
        return weather_forecast(text)   # «погода в москве на завтра»
    try:
        data, name = _resolve_weather(text, _fetch_weather)
        if not data:
            return f"Не нашёл город {name}"
        temp = round(data["main"]["temp"])
        desc = data["weather"][0]["description"]
        city = data.get("name", name)
        answer = f"{city}: {temp}°C, {desc}"
        if "подробн" in text or "влажн" in text or "ветер" in text or "ветр" in text:
            feels = round(data["main"].get("feels_like", temp))
            answer += (f". Ощущается как {feels}°C, влажность {data['main'].get('humidity', '?')}%, "
                       f"{_wind(data.get('wind', {}).get('speed', 0))}")
        elif "wind" in data:
            answer += f", {_wind(data['wind'].get('speed', 0))}"
        return answer + _weather_advice(text, temp, desc)
    except Exception as e:
        return f"Ошибка погоды: {e}"


def _fetch_forecast(city):
    r = requests.get(
        "http://api.openweathermap.org/data/2.5/forecast",
        params={**_place(city), "appid": WEATHER_API_KEY, "units": "metric", "lang": "ru"},
        timeout=10,
    )
    if r.status_code == 404:
        return None
    return r.json()


def summarize_forecast(data, days, today):
    """3-часовые точки OpenWeather -> по дню: мин/макс и самое частое описание."""
    by_day = {}
    for point in data["list"]:
        day = datetime.fromtimestamp(point["dt"]).date()
        by_day.setdefault(day, []).append(point)
    out = []
    labels = {1: "Завтра", 2: "Послезавтра"}
    for offset in days:
        day = today + timedelta(days=offset)
        pts = by_day.get(day)
        if not pts:
            continue
        lo = round(min(p["main"]["temp_min"] for p in pts))
        hi = round(max(p["main"]["temp_max"] for p in pts))
        descs = [p["weather"][0]["description"] for p in pts]
        desc = max(set(descs), key=descs.count)
        wind = max(p["wind"]["speed"] for p in pts)
        label = labels.get(offset) or f"{_WEEKDAYS_RU[day.weekday()].capitalize()}"
        temps = f"{lo}°C" if lo == hi else f"от {lo} до {hi}°C"
        out.append(f"{label}: {temps}, {desc}, ветер до {round(wind)} м/с")
    return out


_WEEKDAYS_RU = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


@registry.command(
    ["погода на завтра", "погода завтра", "какая погода будет завтра", "погода на послезавтра",
     "прогноз на завтра", "прогноз на 3 дня", "прогноз на три дня", "прогноз погоды на неделю",
     "погода на неделю", "погода на 3 дня", "погода на три дня", "какая будет погода",
     "прогноз на выходные", "погода на выходные", "что с погодой завтра"],
    "Прогноз погоды на 3 дня", "Интернет", priority=3, followup="погода на 3 дня в {arg}",
)
def weather_forecast(text):
    try:
        data, name = _resolve_weather(text, _fetch_forecast)
        if not data:
            return f"Не нашёл город {name}"
        today = date.today()
        if "послезавтра" in text:
            days = [2]
        elif "завтра" in text and not re.search(r"\b(3|три|неделю|выходн)", text):
            days = [1]
        elif "выходн" in text:
            days = [(5 - today.weekday()) % 7 or 7, (6 - today.weekday()) % 7 or 7]
        else:
            days = [1, 2, 3]
        lines = summarize_forecast(data, days, today)
        if not lines:
            return "Прогноза на эти дни нет."
        city = data.get("city", {}).get("name", name)
        return f"{city}. " + ". ".join(lines) + "."
    except Exception as e:
        return f"Ошибка прогноза: {e}"


@registry.command(
    ["переводчик", "открой переводчик", "запусти переводчик", "яндекс переводчик",
     "гугл переводчик", "включи переводчик", "нужен переводчик"],
    "Открыть переводчик", "Интернет", priority=5,
)
def open_translator(text):
    webbrowser.open("https://translate.yandex.ru/")
    return _r(OK_RESPONSES)


@registry.command(
    ["дипси", "deepseek", "чат gpt", "дипсик", "дипсек", "deep seek", "чат гпт",
     "чатгпт", "chatgpt", "открой нейросеть"],
    "Открыть DeepSeek", "Интернет", priority=5,
)
def open_deepseek(text):
    webbrowser.open("https://chat.deepseek.com/")
    return "Открываю DeepSeek"


@registry.command(
    ["игры яндекс", "яндекс игры", "поиграть", "хочу играть", "давай поиграем",
     "поиграем", "игры онлайн", "браузерные игры", "открой яндекс игры"],
    "Открыть Яндекс Игры", "Интернет", priority=5,
)
def open_yandex_games(text):
    webbrowser.open("https://yandex.ru/games/")
    return "Открываю Яндекс Игры"


# ============================================================
#  УЧЁБА
# ============================================================

@registry.command(
    ["дз", "дзе", "дезе", "домашнее задание", "домашка", "домашку", "домашнее", "что задали",
     "что задано", "что по дз", "открой дз", "покажи дз", "дз на завтра",
     "что на дом", "задания на дом", "что там по урокам", "что по урокам на завтра", "мне на завтра что-нибудь делать надо",
     "что мне делать на завтра", "что мне на завтра делать", "что на завтра делать"],
    "ДЗ", "Учёба",
)
def school_homework(text):
    webbrowser.open("https://school.mos.ru/diary/homeworks/")
    return "Открываю домашнее задание"


@registry.command(
    ["оценки", "отметки", "мои оценки", "оценка", "какие у меня оценки", "какие оценки",
     "покажи оценки", "открой оценки", "мои отметки", "что в журнале",
     "электронный журнал"],
    "Оценки", "Учёба",
)
def school_marks(text):
    webbrowser.open("https://school.mos.ru/diary/marks/current-marks")
    return "Показываю оценки"


@registry.command(
    ["расписание", "расписание на завтра", "уроки на завтра", "какие завтра уроки",
     "какие уроки", "что завтра по расписанию", "что завтра по урокам",
     "что завтра в школе", "покажи расписание", "открой расписание"],
    "Расписание на завтра", "Учёба",
)
def school_schedule(text):
    tomorrow = date.today() + timedelta(days=1)
    webbrowser.open(
        f"https://school.mos.ru/diary/schedules/day/"
        f"?date={tomorrow.strftime('%d-%m-%Y')}"
    )
    return "Расписание на завтра"


# ============================================================
#  ПРИЛОЖЕНИЯ
# ============================================================

@registry.command(
    ["открой minecraft", "открой майнкрафт", "майн", "майнкрафт", "minecraft",
     "маенкрафт", "майнкрафта", "хочу в майнкрафт"],
    "Запустить Minecraft", "Игры", priority=5,
)
def open_minecraft(text):
    if re.search(r"видео|ролик|ютуб|youtube|летсплей|стрим", text):
        return search_youtube("найди видео " + re.sub(r"\b(?:включи|покажи|поставь|найди)\b", "", text))
    path = APP_PATHS.get("майнкрафт")
    if path and os.path.exists(path):
        os.startfile(path)
        return "Открываю Minecraft"
    return "Не нашёл Minecraft"


@registry.command(
    ["открой roblox", "роблокс", "открой роблокс", "roblox", "роблакс",
     "хочу в роблокс"],
    "Запустить Roblox", "Игры", priority=5,
)
def open_roblox(text):
    path = APP_PATHS.get("роблокс")
    if path and os.path.exists(path):
        os.startfile(path)
        return "Открываю Roblox"
    return "Не нашёл Roblox"


def _aumid_is_webapp(aumid):
    """AppUserModelID окна: у обычного окна Яндекс Браузера «Yandex», у веб-приложения (Max, TickTick) «Yandex._crx_<id>»."""
    return "_crx_" in (aumid or "")


def _window_aumid(hwnd):
    """AppUserModelID окна или "" (нужен pywin32; нет его — окно считается обычным)."""
    try:
        from win32com.propsys import propsys, pscon
        store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
        return store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() or ""
    except Exception:
        return ""


def _focus_existing_browser(app_id=None):
    """Вывести вперёд окно Яндекс Браузера. По умолчанию — обычное (с вкладками), веб-приложения
    пропускаем; с app_id — именно окно этого веб-приложения. True, если нашли."""
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    k32.OpenProcess.restype = wintypes.HANDLE
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd) or u32.GetWindowTextLengthW(hwnd) == 0:
            return True
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = k32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
        if not h:
            return True
        buf = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(520)
        ok = k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        k32.CloseHandle(h)
        if ok and os.path.basename(buf.value).lower() == "browser.exe" \
                and u32.GetWindow(hwnd, 4) == 0:  # GW_OWNER: только главные окна
            # фоновые/«призрачные» окна (нулевой размер, cloaked, tool-window) не считаем
            rc = wintypes.RECT()
            u32.GetWindowRect(hwnd, ctypes.byref(rc))
            cloaked = ctypes.c_int(0)
            try:
                ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
            except Exception:
                pass
            ex = u32.GetWindowLongW(hwnd, -20)
            if (not u32.IsIconic(hwnd) and ((rc.right - rc.left) < 200 or (rc.bottom - rc.top) < 150)) \
                    or cloaked.value or (ex & 0x80):  # WS_EX_TOOLWINDOW
                return True
            aumid = _window_aumid(hwnd)
            if app_id:
                if not aumid.endswith("_crx_" + app_id):
                    return True
            elif _aumid_is_webapp(aumid):
                return True
            found.append(hwnd)
            return False
        return True

    u32.EnumWindows(_cb, 0)
    if not found:
        return False
    hwnd = found[0]
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    u32.keybd_event(0x12, 0, 0, 0)  # Alt: разрешает SetForegroundWindow
    u32.SetForegroundWindow(hwnd)
    u32.keybd_event(0x12, 0, 2, 0)
    return True


@registry.command(
    ["браузер", "открой браузер", "интернет", "яндекс", "запусти браузер",
     "включи браузер", "открой интернет", "зайди в интернет", "выйти в интернет",
     "хочу в интернет", "яндекс браузер"],
    "Открыть браузер", "Система", priority=5,
)
def open_browser(text):
    try:
        if _focus_existing_browser():
            return "Браузер открыт"
    except Exception:
        pass
    path = APP_PATHS.get("яндекс") or APP_PATHS.get("браузер")
    exe = r"C:\Program Files\Yandex\YandexBrowser\Application\browser.exe"
    try:
        if os.path.exists(exe):
            subprocess.Popen([exe, "--new-window"])
        elif path and os.path.exists(path):
            os.startfile(path)
        else:
            webbrowser.open("https://yandex.ru")
    except Exception:
        webbrowser.open("https://yandex.ru")
    return "Браузер открыт"


_YA_BROWSER = r"C:\Program Files\Yandex\YandexBrowser\Application\browser.exe"
_YA_WEBAPPS = os.path.expandvars(r"%LOCALAPPDATA%\Yandex\YandexBrowser\User Data\Default\Web Applications")
_WEBAPPS = {            # ключ -> (название, адрес, если веб-приложение не установлено)
    "max": ("Max", "https://web.max.ru"),
    "ticktick": ("TickTick", "https://ticktick.com/webapp"),
}


def _webapp_id(name):
    """id веб-приложения Яндекс Браузера: в папке _crx_<id> лежит значок «<Название>.ico». None, если не установлено."""
    try:
        for d in os.listdir(_YA_WEBAPPS):
            if d.startswith("_crx_") and any(f.lower() == name.lower() + ".ico"
                                             for f in os.listdir(os.path.join(_YA_WEBAPPS, d))):
                return d[5:]
    except OSError:
        pass
    return None


def _open_webapp(key):
    """Открыть сайт как веб-приложение Яндекс Браузера (окно без вкладок); уже открыто — вывести вперёд."""
    title, url = _WEBAPPS[key]
    app_id = _webapp_id(title)
    if app_id:
        try:
            if _focus_existing_browser(app_id):
                return f"{title} открыт"
        except Exception:
            pass
    arg = f"--app-id={app_id}" if app_id else f"--app={url}"
    try:
        subprocess.Popen([_YA_BROWSER, "--profile-directory=Default", arg])
    except OSError:
        webbrowser.open(url)
    return f"Открываю {title}"


_OPEN_VERBS = ["открой", "запусти", "включи", "покажи", "открыть"]


def _open_phrases(names):
    return [f"{v} {n}" for v in _OPEN_VERBS for n in names]


@registry.command(
    _open_phrases(["макс", "max", "мессенджер макс", "мессенджер max", "макс мессенджер", "мах", "мессенджер мах",
                   "макса", "мессенджер макса"]),
    "Открыть мессенджер Max как приложение", "Система", priority=6,
)
def open_max(text):
    return _open_webapp("max")


@registry.command(
    _open_phrases(["тиктик", "тик тик", "ticktick", "tick tick", "тик так", "тек тик", "тиктек", "тик тек",
                   "тик ток задачи", "тикток задачи", "задачи тиктик", "задачи тик тик", "приложение тиктик"]),
    "Открыть TickTick как приложение", "Система", priority=6,
)
def open_ticktick(text):
    return _open_webapp("ticktick")


@registry.command(
    ["открой вс код", "открой visual studio code", "открой vs code", "открой визуалку",
     "запусти вс код", "запусти vs code", "запусти visual studio code",
     "запусти визуалку", "вс код", "vs code", "визуалка", "открой вскод",
     "открой редактор кода", "открой среду разработки",
     # как GigaAM слышит «VS Code»
     "vs код", "vs кот", "вс кот", "вскот", "вскод", "вэ эс код", "вес код", "вес кот", "wes code",
     "wes cote", "bascod", "баскод", "бас код", "васкод", "открой vs код", "открой vs кот",
     "открой вс кот", "открой вскот", "открой wes cote", "открой bascod", "открой баскод",
     "открой вес код", "запусти vs код"],
    "Открыть VS Code", "Система", priority=6,
)
def open_vscode(text):
    path = APP_PATHS.get("visual studio code") or APP_PATHS.get("вс код")
    if path and os.path.exists(path):
        os.startfile(path)
        return "Открываю Visual Studio Code"
    keyboard.send("win+1")
    return "Открываю Visual Studio Code"


REACTOR_EDITOR = Path(__file__).parent / "desktop" / "ui" / "reactor_editor.html"


@registry.command(
    ["редактор реактора", "открой редактор реактора", "настрой реактор", "цвета реактора",
     "поменяй цвет реактора", "настройки реактора"],
    "Редактор цветов и анимаций реактора", "Система", priority=12,
)
def reactor_editor(text):
    os.startfile(str(REACTOR_EDITOR))
    return "Открываю редактор реактора. Выбери цвета и нажми «Копировать конфиг»."


@registry.command(
    _OPEN_WORDS,
    "Открыть приложение", "Система",
)
def open_app(text):
    skip = [
        "проводник", "настройки", "roblox", "роблокс",
        "minecraft", "майн", "камер", "селфи", "браузер", "яндекс",
        "ютуб", "youtube", "дипси", "deepseek", "переводчик",
        "игры", "музык", "вол", "избр", "вс код", "visual studio", "vs code",
    ]
    if any(s in text for s in skip):
        return None

    app = _extract_query(text, _OPEN_WORDS)
    if not app:
        return Question("Что открыть?")
    why = security.check_app(app)
    if why:
        klog.phrase("BLOCKED", current_source(), text, why)
        return f"Не буду открывать: {why}."

    for key, path in APP_PATHS.items():
        if key in app:
            if os.path.exists(path):
                try:
                    os.startfile(path)
                    return f"Открываю {app}"
                except Exception:
                    pass

    for key, exe in BUILTIN_APPS.items():
        if key in app:
            try:
                os.startfile(exe)
                return f"Открываю {key}"
            except Exception:
                pass

    # ярлыки «Пуска»: «обсидиан», «доту», искажения GigaAM вроде «psidion»
    hit = app_index.find(app)
    if hit:
        why = security.check_app(hit[0])
        if why:
            klog.phrase("BLOCKED", current_source(), text, why)
            return f"Не буду открывать: {why}."
        try:
            app_index.launch(hit[1])
            return f"Открываю {hit[0]}"
        except Exception as e:
            print(f"[open_app] {hit[1]}: {e}")

    # раньше AppOpener сам искал «ближайшее» и открывал что угодно
    # («запусти ту штуку с кубиками» -> случайная программа); теперь — только похожее
    name = _closest_app(app)
    if name is None:
        site = _closest_site(app)
        if site:
            webbrowser.open(site[1])
            return f"Открываю {site[0]}"
        # с «Джарвис» пусть решает нейросеть (мозг): вдруг это просьба своими словами
        import core
        return None if current_woke() and core.ai_ready() else f"Не нашёл приложение «{app}»"
    why = security.check_app(name)
    if why:
        klog.phrase("BLOCKED", current_source(), text, why)
        return f"Не буду открывать: {why}."
    try:
        AppOpener.open(name)
        return f"Открываю {name}"
    except Exception:
        return f"Не нашёл {app}"


# «открой ruтube» (GigaAM так слышит «ютуб»): программы нет — может, это сайт
_SITES = {
    "YouTube": ("https://www.youtube.com", ["youtube", "ютуб", "ютюб", "ютьюб"]),
    "ВКонтакте": ("https://vk.com", ["вконтакте", "vk", "вк"]),
    "Википедию": ("https://ru.wikipedia.org", ["википедия", "wikipedia", "вики"]),
    "Кинопоиск": ("https://www.kinopoisk.ru", ["кинопоиск", "kinopoisk"]),
    "Twitch": ("https://www.twitch.tv", ["twitch", "твич"]),
    "Яндекс Карты": ("https://yandex.ru/maps", ["карты", "яндекс карты"]),
    "TikTok": ("https://www.tiktok.com", ["тикток", "тик ток", "tiktok"]),
    "MAX": ("https://web.max.ru", ["макс", "max"]),
}


def _closest_site(name, cutoff=0.7):
    import difflib
    from nlu import _LOOKALIKE
    low = name.lower().replace("ё", "е")
    variants = {low, low.translate(_LOOKALIKE)}       # «ruтube» -> «rutube»
    best, score = None, cutoff
    for title, (url, words) in _SITES.items():
        for w in words:
            for v in variants:
                r = difflib.SequenceMatcher(None, v, w).ratio()
                if r >= score and (len(w) > 2 or v == w):
                    best, score = (title, url), r
    return best


def _closest_app(name, cutoff=0.6):
    import difflib
    try:
        names = list(AppOpener.give_appnames())
    except Exception as e:
        print(f"[open_app] список приложений недоступен: {e}")
        return None
    if name in names:
        return name
    match = difflib.get_close_matches(name, names, n=1, cutoff=cutoff)
    return match[0] if match else None


@registry.command(
    _CLOSE_WORDS,
    "Закрыть приложение", "Система", risky=True,
)
def close_app(text):
    app = _extract_query(text, _CLOSE_WORDS)
    if not app:
        return Question("Что закрыть?")
    why = security.check_app(app)
    if why:
        klog.phrase("BLOCKED", current_source(), text, why)
        return f"Не буду закрывать: {why}."
    hit = app_index.find(app)                   # «обсидиана» -> obsidian -> Obsidian.exe
    if hit:
        exe = Path(hit[1]).name if str(hit[1]).lower().endswith(".exe") else hit[0] + ".exe"
        if _close_exe_windows(exe):
            return f"Закрываю {hit[0]}"
    try:
        AppOpener.close(app, match_closest=True)
        return f"Закрываю {app}"
    except Exception:
        return f"Не удалось закрыть {app}"


def _close_exe_windows(exe: str) -> int:
    """Мягко закрыть (WM_CLOSE) окна процесса exe. -> сколько окон закрыли. Активное окно не трогаем."""
    import ctypes
    from ctypes import wintypes
    import psutil
    user32 = ctypes.windll.user32
    target, closed = exe.lower(), []

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or not user32.GetWindowTextLengthW(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            if psutil.Process(pid.value).name().lower() == target:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)      # WM_CLOSE
                closed.append(hwnd)
        except Exception:
            pass
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(visit), 0)
    return len(closed)


# ============================================================
#  ИГРЫ
# ============================================================

@registry.command(
    ["камень ножницы бумага", "камень ножницы бумагу", "камень ножницы", "кнб"],
    "Игра: КНБ", "Игры", priority=5,
)
def game_rps(text):
    return _launch_game("камень ножницы бумага")


@registry.command(["виселица", "виселицу", "виселице"], "Игра: Виселица", "Игры", priority=5)
def game_hangman(text):
    return _launch_game("виселица")


@registry.command(["викторина", "викторину", "квиз", "quiz"], "Игра: Викторина", "Игры", priority=5)
def game_quiz(text):
    return _launch_game("викторина")


@registry.command(["квест", "квеста", "квесты"], "Игра: Квест", "Игры", priority=5)
def game_quest(text):
    return _launch_game("квест")


@registry.command(
    ["крестики-нолики", "крестики нолики", "крестики-нулики", "крестики нулики",
     "крестики"],
    "Игра: Крестики-нолики", "Игры", priority=5,
)
def game_tictactoe(text):
    return _launch_game("крестики-нолики")


@registry.command(
    ["угадай число", "угадай цифру", "угадать число", "отгадай число", "угадайку"],
    "Игра: Угадай число", "Игры", priority=5,
)
def game_guess(text):
    return _launch_game("угадай число")


# ============================================================
#  МЕДИА
# ============================================================

def _open_yandex_music():
    """Запустить приложение Яндекс Музыки (если уже открыто — выведет окно вперёд).
    Нет приложения — открываем сайт. -> True, если запустилось приложение."""
    if os.path.exists(YANDEX_MUSIC_EXE):
        try:
            os.startfile(YANDEX_MUSIC_EXE)
            return True
        except OSError as e:
            print(f"[music] приложение не запустилось: {e}")
    webbrowser.open("https://music.yandex.ru/")
    return False


@registry.command(
    _MUSIC_WORDS,
    "Включить музыку", "Медиа",
)
def play_music(text):
    query = _extract_query(text, _MUSIC_WORDS)
    if query:
        try:
            AppOpener.open("Yandex", True)
            webbrowser.open(f"https://music.yandex.ru/search?text={quote(query)}")
            return f"Ищу: {query}"
        except Exception:
            return "Ошибка запуска музыки"
    _open_yandex_music()
    from features import yamusic
    yamusic.click_play_async()          # жёлтая кнопка «играть» на главной
    return "Открываю Яндекс.Музыку"


@registry.command(
    ["моя волна", "волну", "избранное", "мою волну", "любимое", "включи мою волну",
     "включи волну", "поставь мою волну", "поставь волну", "мою музыку"],
    "Моя волна", "Медиа",
)
def play_wave(text):
    try:
        _open_yandex_music()
        from features import yamusic
        if not yamusic.click_play(timeout=15):
            keyboard.send("k")          # кнопку не нашли — старый способ
        return "Включаю мою волну"
    except Exception:
        return "Ошибка"


def _foreground_title():
    import ctypes
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(u.GetWindowTextLengthW(h) + 1)
    u.GetWindowTextW(h, buf, len(buf))
    return buf.value.lower()


def _music_site_focused():
    """Открыт ли сайт плеера. Заголовок окна подсказывает быстро (YouTube, вкладка с названием),
    но надёжнее логотип Яндекс Музыки на экране — его ищем, если по заголовку не ясно."""
    t = _foreground_title()
    if any(w in t for w in ("яндекс музыка", "яндекс.музыка", "music.yandex", "youtube", "ютуб")):
        return True
    from features import yamusic
    return yamusic.logo_visible()


# мультимедийные клавиши Windows: их ловит любой плеер (приложение Яндекс Музыки, браузер),
# даже свёрнутый и без фокуса. Буквы «d»/«p» печатались в активное окно, если плеер не впереди.
MEDIA_PLAY_PAUSE, MEDIA_NEXT, MEDIA_PREV = "play/pause media", "next track", "previous track"


def _yandex_music_running():
    exe = os.path.basename(YANDEX_MUSIC_EXE).lower()
    try:
        return any((p.info["name"] or "").lower() == exe for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def _music_key(site_key, background_key, start_if_closed=False):
    """Открыт сайт плеера — горячие клавиши страницы (N, K…); иначе мультимедийная клавиша.
    start_if_closed: Яндекс Музыка не запущена — запустить и включить (на «продолжи», «дальше»)."""
    if _music_site_focused():
        keyboard.send(site_key)
        return True
    if start_if_closed and not _yandex_music_running():
        _open_yandex_music()
        from features import yamusic
        yamusic.click_play_async()
        return False
    keyboard.send(background_key)
    return True


@registry.command(
    ["пауза", "стоп музыка", "заткнись", "выключи музыку", "стоп", "останови музыку",
     "останови", "поставь на паузу", "на паузу", "хватит музыки", "выруби музыку",
     "отключи музыку", "замолчи", "помолчи", "останови песню", "останови трек", "убери музыку",
     "тормозни музыку", "приостанови музыку", "поставь музыку на паузу"],
    "Пауза", "Медиа", priority=5,
)
def music_pause(text):
    _music_key("k", MEDIA_PLAY_PAUSE)
    return "Пауза"


@registry.command(
    ["продолжи музыку", "продолжай музыку", "сними с паузы", "возобнови музыку",
     "возобнови", "продолжи воспроизведение", "продолжи играть"],
    "Продолжить после паузы", "Медиа", priority=5,
)
def music_resume(text):
    if not _music_key("k", MEDIA_PLAY_PAUSE, start_if_closed=True):
        return "Включаю Яндекс Музыку"
    return "Продолжаю"


@registry.command(
    ["дальше", "следующий трек", "некст", "следующая песня", "следующий", "следующая",
     "следующую", "next", "переключи трек", "переключи песню", "пропусти трек",
     "пропусти песню", "скипни", "скип", "другую песню", "другой трек"],
    "Следующий трек", "Медиа", priority=5,
)
def music_next(text):
    if not _music_key("n", MEDIA_NEXT, start_if_closed=True):
        return "Включаю Яндекс Музыку"
    return "Следующий"


@registry.command(
    ["предыдущий", "прошлый трек", "предыдущая песня", "предыдущую", "предыдущий трек",
     "прошлую песню", "прошлая песня", "верни трек", "верни песню", "верни прошлую",
     "трек назад", "песню назад", "включи предыдущий", "включи прошлую"],
    "Предыдущий трек", "Медиа", priority=5,
)
def music_prev(text):
    _music_key("p", MEDIA_PREV)
    return "Предыдущий"


@registry.command(
    ["лайк", "нравится", "мне нравится", "поставь лайк", "добавь в избранное",
     "добавь в любимое", "лайкни", "лайкни песню", "хорошая песня", "отличная песня",
     "крутая песня", "люблю эту песню", "сохрани трек"],
    "В избранное", "Медиа", priority=5,
)
def music_like(text):
    keyboard.send("f")
    return "Добавил в избранное"


@registry.command(
    ["дизлайк", "не нравится", "поставь дизлайк", "дизлайкни", "убери из рекомендаций",
     "не рекомендуй", "не хочу эту песню", "ужасная песня", "плохая песня",
     "надоела песня", "эта песня надоела"],
    "Дизлайк", "Медиа", priority=6,
)
def music_dislike(text):
    keyboard.send("d")
    return "Убрал из рекомендаций"


# ============================================================
#  СКРИНШОТ / СЕЛФИ / КАМЕРА
# ============================================================

@registry.command(
    ["скриншот", "сделай скрин", "заскринь", "сфоткай экран", "дай скрин", "скрин",
     "сделай скриншот", "скриншот экрана", "снимок экрана", "сделай снимок экрана",
     "сними экран", "запечатли экран", "принтскрин", "сфотографируй экран"],
    "Скриншот экрана", "Специальные", priority=6,
)
def make_screenshot(text):
    if not PIL_AVAILABLE:
        return "Библиотека Pillow не установлена"
    try:
        shot = ImageGrab.grab()
        fname = f"screenshot_{int(time.time())}.png"
        uploads = BASE_DIR / "uploads"
        uploads.mkdir(exist_ok=True)
        shot.save(uploads / fname)
        return f"Скриншот сохранён: /uploads/{fname}"
    except Exception as e:
        return f"Ошибка скриншота: {e}"


def _launch_camera():
    """Приложение «Камера» напрямую (URI), а не Win+цифра: порядок значков на панели задач
    у каждого свой и меняется. Запасной путь — поиск по названию через AppOpener."""
    try:
        os.startfile("microsoft.windows.camera:")
        return True
    except OSError:
        pass
    for name in ("camera", "камера"):
        try:
            AppOpener.open(name, match_closest=False, output=False)
            return True
        except Exception:
            continue
    return False


@registry.command(
    ["камера", "открой камеру", "включи камеру", "запусти камеру", "покажи камеру",
     "веб камера", "веб-камера", "вебка", "открой вебку"],
    "Открыть камеру", "Система", priority=5,
)
def open_camera(text):
    return "Открываю камеру" if _launch_camera() else "Не нашёл приложение «Камера»"


@registry.command(
    ["пока", "пока пока", "выход", "выключись", "до свидания", "прощай", "чао", "bye", "покеда",
     "попока", "попака", "закройся", "выйди из джарвиса", "выйди из кеши"],
    "Попрощаться и закрыть Джарвиса", "Основные", priority=21, risky=True,
)
def quit_jarvis(text):
    """«Джарвис, пока» — попрощаться и закрыть программу. Только короткая фраза: слово «пока»
    в обычной речи («пока я был в школе…») и фоновое видео не должны выключать Джарвиса."""
    import lifecycle
    if len(text.split()) > 3 or not current_woke():
        return None
    if current_source() not in ("voice", "app"):
        return "До свидания! Закрывать себя удалённо не буду."
    lifecycle.request_exit()
    return "До свидания! Выключаюсь."


@registry.command(
    ["перезагрузи джарвиса", "перезагрузись", "перезапусти джарвиса", "перезапустись", "перезапуск джарвиса",
     "перезагрузка джарвиса", "рестарт джарвиса", "перезагрузи себя", "перезапусти себя",
     "перезагрузи кешу", "перезапусти кешу", "перезапуск кеши", "перезагрузка кеши", "рестарт кеши"],
    "Перезапустить Джарвиса", "Основные", priority=22, risky=True,
)
def restart_jarvis(text):
    """Закрыть Джарвиса и запустить заново (компьютер не трогает)."""
    import lifecycle
    if not current_woke():
        return None
    if current_source() not in ("voice", "app"):
        return "Перезапускать себя удалённо не буду."
    lifecycle.request_exit(restart=True)
    return "Перезапускаюсь, секунду."


# ---------- Wi-Fi: сеть с VPN (Cudy) и без VPN (yusuf) ----------
WIFI_VPN = "Cudy-A456-5G"
WIFI_NOVPN = "yusuf 5G"


def _wifi_ssid():
    """Имя текущей Wi-Fi сети или None."""
    import re as _re
    import subprocess
    try:
        out = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True,
                             text=True, encoding="oem", errors="replace", timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception:
        return None
    m = _re.search(r"^\s*SSID\s*:\s*(.+?)\s*$", out, _re.M)
    return m.group(1) if m else None


def _wifi_connect(name, label):
    import subprocess
    try:
        r = subprocess.run(["netsh", "wlan", "connect", f"name={name}"], capture_output=True,
                           text=True, encoding="oem", errors="replace", timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        print(f"[wifi] {e}")
        return "Не получилось переключить Wi-Fi"
    if r.returncode != 0:
        print(f"[wifi] {r.stdout.strip()[:200]}")
        return f"Не смог подключиться к {label}"
    return f"Переключаю на Wi-Fi {label}"


@registry.command(
    ["вайфай с впн", "вай фай с впн", "wi-fi с vpn", "wifi с vpn", "вайфай с vpn", "вайфай впн",
     "включи вайфай с впн", "переключи вайфай на впн", "переключи на вайфай с впн",
     "подключись к кади", "подключись к cudy", "подключись к кьюди", "вайфай кади"],
    "Wi-Fi с VPN (Cudy)", "Система", priority=30,
)
def wifi_vpn(text):
    return _wifi_connect(WIFI_VPN, "с VPN")


@registry.command(
    ["вайфай без впн", "вай фай без впн", "wi-fi без vpn", "wifi без vpn", "вайфай без vpn",
     "включи вайфай без впн", "переключи вайфай без впн", "переключи на вайфай без впн",
     "подключись к юсуф", "подключись к yusuf", "подключись к юсуфу", "вайфай юсуф"],
    "Wi-Fi без VPN (yusuf)", "Система", priority=30,
)
def wifi_novpn(text):
    return _wifi_connect(WIFI_NOVPN, "без VPN")


@registry.command(
    ["переключи вайфай", "переключи вай фай", "переключи wi-fi", "переключи wifi",
     "смени вайфай", "смени сеть", "переключи сеть", "другой вайфай"],
    "Переключить Wi-Fi между VPN и без VPN", "Система", priority=29,
)
def wifi_toggle(text):
    cur = (_wifi_ssid() or "").lower()
    if cur == WIFI_VPN.lower():
        return _wifi_connect(WIFI_NOVPN, "без VPN")
    return _wifi_connect(WIFI_VPN, "с VPN")


_CLAUDE_WORDS = ["спроси клода", "спроси клод", "спроси у клода", "спроси клауда", "спроси клауд",
                 "спроси у клауда", "спроси claude", "клод скажи", "клод ответь", "клод подскажи",
                 "клод объясни", "клауд скажи", "клауд ответь", "клауд объясни", "cloud скажи",
                 "claude скажи", "спроси cloud", "спроси у cloud"]


@registry.command(
    _CLAUDE_WORDS,
    "Спросить нейросеть Claude (например: «спроси клода сколько километров до луны»)",
    "Специальные", priority=100,     # первым: выше «спроси» (ask_ai, 40) и всех остальных
)
def ask_claude(text):
    """Вопрос Клоду (Claude Sonnet, `claude -p`, подписка): без инструментов, ответ короткий."""
    from features import claude_agent
    query = _extract_query(text, _CLAUDE_WORDS + ["клод", "клауд", "claude", "cloud"])
    if not query:
        return Question("Что спросить у Клода?")
    return claude_agent.ask(query)


@registry.command(
    ["селфи", "сделай селфи", "сфоткай меня", "сделай фото", "сфотографируй меня",
     "сфоткай", "сними меня", "сделай фотку", "сделай снимок", "хочу селфи",
     "давай селфи", "сними фото"],
    "Сделать селфи", "Специальные", risky=True,   # макрос клавиш (win+2, пробел) — только точной фразой
)
def take_selfie(text):
    if not _launch_camera():
        return "Не нашёл приложение «Камера»"

    def _snap():
        time.sleep(4)                 # пока Камера запустится и получит фокус
        keyboard.send("space")

    threading.Timer(0, _snap).start()
    return "Улыбнитесь!"


# ============================================================
#  УМНЫЙ ДОМ (Яндекс)
# ============================================================

import smarthome


def _home_call(fn):
    """Выполнить действие с умным домом: понятные ответы вместо исключений."""
    try:
        return fn()
    except smarthome.SmartHomeUnavailable as e:
        print(f"[smarthome] {e}")
        return "Умный дом сейчас недоступен: нет связи с Яндексом"
    except Exception as e:
        print(f"[smarthome] {e}")
        return f"Не получилось: {str(e).splitlines()[0] if str(e) else type(e).__name__}"


def _target(text):
    """(дом, название, устройства) для фразы или ответ-строка, если цель не нашлась."""
    home = smarthome.get_home()
    pw = smarthome.phrase_words(text)
    hit = smarthome.resolve(home._data, pw)
    if hit is None:
        names = ", ".join(d["name"] for d in smarthome.lights(home._data))
        return f"Не нашёл «{' '.join(pw)}» в умном доме. Лампы: {names}"
    return (home, *hit)


def _act(text, what, value, ok, relative=False):
    got = _target(text)
    if isinstance(got, str):
        return got
    home, title, devices = got
    done, skipped = smarthome.send(home, devices, what, value, relative)
    if not done:
        return f"{title} так не умеет"
    return ok.format(title=title) + (f" ({', '.join(skipped)} не умеет)" if skipped else "")


@registry.command(
    _LIGHT_ON,
    "Умный дом: включить", "Умный дом", priority=8,
)
def light_on(text):
    return _home_call(lambda: _act(text, "on", True, "Включаю {title}"))


@registry.command(
    _LIGHT_OFF,
    "Умный дом: выключить", "Умный дом", priority=8,
)
def light_off(text):
    return _home_call(lambda: _act(text, "on", False, "Выключаю {title}"))


@registry.command(
    _BRIGHT,
    "Умный дом: яркость", "Умный дом", priority=8, followup="яркость {arg}",
)
def light_brightness(text):
    digits = "".join(filter(str.isdigit, text))
    if digits:
        value = max(1, min(100, int(digits)))
    elif re.search(r"максим|полн", text):
        value = 100
    elif re.search(r"миним", text):
        value = 1
    elif "половин" in text:
        value = 50
    else:
        return "Скажите, например: яркость 50 на Саске"

    def run():
        got = _target(text)
        if isinstance(got, str):
            return got
        home, title, devices = got
        smarthome.send(home, devices, "on", True)
        done, _ = smarthome.send(home, devices, "brightness", value)
        return f"Яркость {value}% на {title}" if done else f"{title} яркость не меняет"
    return _home_call(run)


@registry.command(
    _BRIGHT_REL,
    "Умный дом: ярче или тусклее", "Умный дом", priority=9,
)
def light_relative(text):
    up = bool(re.search(r"ярче|светлее|прибавь|добавь|увеличь|побольше|подними", text))
    return _home_call(lambda: _act(text, "brightness", 20 if up else -20,
                                   "Делаю {title} " + ("ярче" if up else "тусклее"), relative=True))


@registry.command(
    _TEMP,
    "Умный дом: цветовая температура", "Умный дом", priority=8,
)
def light_temperature(text):
    digits = "".join(filter(str.isdigit, text))
    if not digits:
        return "Скажите, например: цветовая температура 4000"
    value = int(digits)
    return _home_call(lambda: _act(text, "temperature", value, f"Температура света {value}K на " + "{title}"))


@registry.command(
    _TEMP_WORDS,
    "Умный дом: тёплый или холодный свет", "Умный дом", priority=9,
)
def light_warmth(text):
    t = text.replace("ё", "е")
    if re.search(r"тепл|тёпл", t):
        value, word = 2700, "тёплый"
    elif re.search(r"холод", t):
        value, word = 6500, "холодный"
    elif "дневн" in t:
        value, word = 5000, "дневной"
    else:
        value, word = 4500, "нейтральный"
    return _home_call(lambda: _act(text, "temperature", value, f"Ставлю {word} свет на " + "{title}"))


@registry.command(
    _SCENE_WORDS,
    "Умный дом: цветовая сцена лампы", "Умный дом", priority=9,
)
def light_scene(text):
    word, scene = next(((w, sid) for w, sid in smarthome.SCENES.items() if w in text), (None, None))
    if not scene:
        return "Есть сцены: рассвет, кино, свеча, закат, ночь"
    return _home_call(lambda: _act(text.replace(word, " "), "scene", scene, "Включаю сцену на {title}"))


@registry.command(
    _STATUS,
    "Умный дом: статус устройства", "Умный дом", priority=8,
)
def light_status(text):
    def run():
        got = _target(text)
        if isinstance(got, str):
            return got
        home = smarthome.get_home(max_age=0)
        _, title, devices = got
        ids = {d["id"] for d in devices}
        return ". ".join(smarthome.describe(home._data, d) for d in home._data["devices"] if d["id"] in ids)
    return _home_call(run)


@registry.command(
    _HOME_OVERVIEW,
    "Умный дом: что включено", "Умный дом", priority=9,
)
def home_overview(text):
    return _home_call(lambda: smarthome.overview(smarthome.get_home(max_age=0)._data))


@registry.command(
    _SCENARIO_LIST,
    "Умный дом: список сценариев", "Умный дом", priority=9,
)
def scenario_list(text):
    def run():
        names = [s["name"] for s in smarthome.get_home()._data["scenarios"]]
        return "Сценарии: " + ", ".join(names) if names else "Сценариев нет"
    return _home_call(run)


@registry.command(
    _SCENARIO_RUN,
    "Умный дом: запустить сценарий", "Умный дом", priority=8, risky=True,
)
def scenario_run(text):
    def run():
        home = smarthome.get_home()
        pw = smarthome.phrase_words(text, _SCENARIO_RUN)
        if not pw:
            return Question("Какой сценарий запустить?")
        sc = smarthome.find_scenario(home._data, pw)
        if sc is None:
            return f"Не нашёл сценарий «{' '.join(pw)}»"
        if not sc.get("is_active", True):
            return f"Сценарий «{sc['name']}» выключен в приложении"
        home.scenario(sc["name"]).run()
        return f"Запускаю сценарий «{sc['name']}»"
    return _home_call(run)


@registry.command(
    ["список устройств", "какие устройства", "мои устройства", "какие есть устройства",
     "покажи устройства", "умный дом", "что подключено", "мои лампы", "какие лампы", "какие есть лампы"],
    "Умный дом: список устройств", "Умный дом", priority=8,
)
def smarthome_list(text):
    def run():
        data = smarthome.get_home()._data
        rooms = {smarthome.room_name(data, d) for d in data["devices"]} - {""}
        parts = ["Устройства: " + ", ".join(d["name"] for d in data["devices"])]
        if data["groups"]:
            parts.append("группы: " + ", ".join(g["name"] for g in data["groups"]))
        if rooms:
            parts.append("комнаты: " + ", ".join(sorted(r.lower() for r in rooms)))
        return ". ".join(parts)
    return _home_call(run)


# ============================================================
#  ХАОС
# ============================================================

chaos_active = False
chaos_thread = None
chaos_stop_event = threading.Event()


def _chaos_worker():
    while not chaos_stop_event.is_set():
        time.sleep(random.uniform(0.05, 0.2))
        action = random.randint(0, 10)
        try:
            if action == 0:
                mouse.move(random.randint(0, 1920), random.randint(0, 1080),
                           absolute=False, duration=0.01)
            elif action == 1:
                mouse.click("left")
            elif action == 2:
                mouse.click("right")
            elif action == 3:
                mouse.double_click("left")
            elif action == 4:
                mouse.wheel(random.randint(-3, 3))
            elif action == 5:
                keys = list("abcdefghijklmnopqrstuvwxyz0123456789") + \
                       ["space", "enter", "tab", "escape", "backspace", "delete"]
                keyboard.send(random.choice(keys))
            elif action == 6:
                keyboard.send("alt+tab")
                time.sleep(0.05)
            elif action == 7:
                try:
                    cur = _get_volume()
                    _set_volume(max(0.0, min(1.0, cur + random.uniform(-0.3, 0.3))))
                except Exception:
                    pass
            elif action == 8:
                keyboard.send(random.choice(["ctrl+c", "ctrl+v", "win+d", "win+e", "win+i", "alt+f4"]))
            elif action == 9:
                for i in range(5):
                    if chaos_stop_event.is_set():
                        break
                    o = i * 10
                    mouse.move(o, 0, absolute=False, duration=0.01)
                    mouse.move(0, o, absolute=False, duration=0.01)
                    mouse.move(-o, 0, absolute=False, duration=0.01)
                    mouse.move(0, -o, absolute=False, duration=0.01)
            elif action == 10:
                mouse.click("right")
                time.sleep(0.02)
                mouse.wheel(random.randint(-2, 2))
        except Exception as e:
            print(f"Chaos error: {e}")


@registry.command(
    ["хаос", "запусти хаос", "активируй хаос"],
    "Запустить хаос", "Специальные", priority=10, risky=True,
)
def start_chaos(text):
    global chaos_active, chaos_thread, chaos_stop_event
    if "стоп" in text or "останови" in text or "выключи" in text:
        if not chaos_active:
            return "Хаос не запущен"
        chaos_stop_event.set()
        chaos_active = False
        return "Хаос остановлен"
    if chaos_active:
        return "Хаос уже запущен"
    chaos_stop_event.clear()
    chaos_thread = threading.Thread(target=_chaos_worker, daemon=True)
    chaos_thread.start()
    chaos_active = True
    return "ХАОС АКТИВИРОВАН"


# ============================================================
#  СПЕЦИАЛЬНЫЕ
# ============================================================

def _tr_prompt(lang_name, query):
    return (f"Переведи текст на {lang_name} язык. Ответь ТОЛЬКО переводом: без пояснений, "
            f"кавычек и комментариев.\nТекст: {query}")


_TR_JUNK = re.compile(r"\s*(?:no explanations?|without explanations?|без пояснений|без объяснений)\.?\s*$", re.I)


def _clean_translation(ans):
    ans = (ans or "").strip().strip('"«»')
    return _TR_JUNK.sub("", ans).strip().strip('"«»')


@registry.command(
    _TR_EN,
    "Перевод RU→EN", "Специальные", priority=6,
)
def translate_en(text):
    query = _extract_query(text, _TR_EN)
    if not query:
        return Question("Что перевести?")
    if GIGACHAT_AVAILABLE and _gig is not None:
        try:
            ans = _clean_translation(gig_chat(_gig, _tr_prompt("английский", query)))
            return ans.strip() if ans else "Не удалось перевести"
        except Exception as e:
            print(f"[translate_en] {e}")
    webbrowser.open(f"https://translate.yandex.ru/?lang=ru-en&text={quote(query)}")
    return "Открываю переводчик"


@registry.command(
    _TR_RU,
    "Перевод EN→RU", "Специальные", priority=6,
)
def translate_ru(text):
    query = _extract_query(text, _TR_RU)
    if not query:
        return Question("Что перевести?")
    if GIGACHAT_AVAILABLE and _gig is not None:
        try:
            ans = _clean_translation(gig_chat(_gig, _tr_prompt("русский", query)))
            return ans.strip() if ans else "Не удалось перевести"
        except Exception as e:
            print(f"[translate_ru] {e}")
    webbrowser.open(f"https://translate.yandex.ru/?lang=en-ru&text={quote(query)}")
    return "Открываю переводчик"


_TR_FILLER = re.compile(
    r"\b(?:переведи|перевод|как будет|как сказать|слово|фразу|пожалуйста|"
    r"на английский язык|на английский|на английском|по[- ]английски|на инглиш|"
    r"на русский язык|на русский|на русском|по[- ]русски|с английского|с русского)\b")


@registry.command(
    ["переведи", "как будет", "как сказать", "по-английски", "по английски", "на английский",
     "по-русски", "по русски", "на русский"],
    "Перевод любой фразы", "Специальные", priority=11,
)
def translate_free(text):
    """«переведи привет на английский», «как будет кошка по-английски», «переведи hello».
    Приоритет выше приветствия: иначе «переведи привет» отвечало «Привет!»."""
    if not re.search(r"перев|англ|русск", text):
        return None                   # «как будет погода» — не перевод
    query = " ".join(_TR_FILLER.sub(" ", text).split()).strip(" ,.?!«»\"")
    if not query:
        return Question("Что перевести?")
    to_ru = "русск" in text or ("англ" not in text and re.search(r"[a-z]", query))
    return translate_ru(f"переведи на русский {query}") if to_ru else \
        translate_en(f"переведи на английский {query}")


@registry.command(
    _DRAW_WORDS,
    "Поиск картинок", "Специальные", priority=5,
)
def draw(text):
    query = _extract_query(text, _DRAW_WORDS)
    if not query:
        return Question("Что нарисовать?")
    webbrowser.open(f"https://yandex.ru/images/search?text={quote(query)}")
    return "Ищу изображения"


@registry.command(
    ["ухожу", "ушёл", "я ушёл", "ухожу спать", "я ушел", "я ухожу", "я ушла",
     "ушел", "пошёл спать", "пошел спать", "иду спать", "пойду спать", "я пошёл", "я пошел",
     "я ушёл из дома", "я ухожу из дома", "я на улицу", "я гулять", "всё я пошёл", "все я пошел",
     "уже ухожу", "мне пора"],
    "Выключить свет и уйти в спящий режим", "Специальные", priority=15, risky=True,
)
def leaving_home(text):
    try:
        home = smarthome.get_home()
        smarthome.send(home, smarthome.lights(home._data), "on", False)
    except Exception as e:
        print(f"[leaving_home] свет: {e}")
    _sleep_later(4)          # не выключаем ПК: сон — вернулся и сразу всё открыто
    return "Выключаю свет, компьютер засыпает. До встречи!"


@registry.command(
    _TIMER_WORDS,
    "Таймер", "Специальные", priority=5,
)
def set_timer(text):
    # раньше запускался Media/timer.py и цифры печатались в активное окно;
    # теперь — фоновый таймер: звонок + уведомление, «стоп» выключает
    from features import reminders
    return reminders.add_timer(text)


@registry.command(
    ["bluetooth", "блютуз", "включи блютуз", "выключи блютуз", "блютус", "включи блютус",
     "выключи блютус", "включи bluetooth", "выключи bluetooth", "переключи блютуз",
     "переключи bluetooth", "отключи блютуз", "blutooth", "blutus", "bluetus", "блютуса", "блю туз"],
    "Bluetooth", "Специальные", risky=True,
)
def toggle_bluetooth(text):
    keyboard.send("win+a")
    time.sleep(0.3)
    keyboard.send("right")
    time.sleep(0.1)
    keyboard.send("enter")
    time.sleep(0.1)
    keyboard.send("win+a")
    return "Переключаю Bluetooth"


@registry.command(
    ["телефон", "позвони", "совершить звонок", "звонок", "позвонить", "сделай звонок",
     "совершить вызов", "хочу позвонить", "мне нужно позвонить"],
    "Позвонить", "Специальные", risky=True,
)
def call(text):
    keyboard.send("win+3")
    time.sleep(4)
    mouse.move(299, 180)
    time.sleep(0.1)
    mouse.click("left")
    time.sleep(0.1)
    mouse.move(350, 129)
    time.sleep(0.1)
    mouse.click("left")
    return "Звоню"


# ============================================================
#  КАТЕГОРИИ ДЛЯ САЙТА
# ============================================================

COMMAND_CATEGORIES = {
    "Основные": [
        "привет – поздороваться",
        "как дела – узнать состояние",
        "молодец – похвалить",
        "пока – попрощаться",
    ],
    "Интернет и поиск": [
        "найди [запрос] – поиск в Яндексе",
        "найди в ютубе [запрос] – видео на YouTube",
        "youtube – открыть YouTube",
        "погода – погода",
        "переводчик – открыть переводчик",
        "дипси – открыть DeepSeek",
        "игры яндекс – открыть Яндекс Игры",
    ],
    "Игры": [
        "камень ножницы бумага – запустить игру",
        "виселица – запустить игру",
        "викторина – запустить игру",
        "квест – запустить игру",
        "крестики-нолики – запустить игру",
        "угадай число – запустить игру",
    ],
    "Система": [
        "открой [приложение] – открыть программу",
        "закрой [приложение] – закрыть программу",
        "открой проводник – открыть файловый менеджер",
        "открой настройки – открыть настройки Windows",
        "сверни окно – свернуть окно",
        "закрой окно – закрыть окно",
        "браузер – открыть браузер",
        "вс код – открыть Visual Studio Code",
    ],
    "Мышь": [
        "мышь вверх – курсор вверх",
        "мышь вниз – курсор вниз",
        "мышь влево – курсор влево",
        "мышь вправо – курсор вправо",
        "левый клик – клик ЛКМ",
        "правый клик – клик ПКМ",
        "скролл вверх – прокрутить вверх",
        "скролл вниз – прокрутить вниз",
    ],
    "Клавиатура": [
        "напечатай [текст] – напечатать",
        "нажми клавишу [клавиша] – нажать",
    ],
    "Музыка": [
        "музыка [название] – поиск в Яндекс.Музыке",
        "моя волна – включить плейлист",
        "дальше – следующий трек",
        "пауза – пауза",
        "продолжи музыку – снять с паузы",
        "предыдущий – предыдущий трек",
        "лайк – добавить в избранное",
        "дизлайк – убрать из рекомендаций",
    ],
    "Громкость": [
        "громче – увеличить",
        "тише – уменьшить",
        "громкость [0-100] – установить",
    ],
    "Информация": [
        "время – текущее время",
        "дата – сегодняшняя дата",
        "батарея – состояние батареи",
    ],
    "Управление ПК": [
        "выключи компьютер – выключение через 10 сек",
        "перезагрузка – перезагрузка",
        "спящий режим – спящий режим",
        "заблокируй компьютер – блокировка",
        "отмени выключение – отменить выключение/перезагрузку",
    ],
    "Учёба": [
        "дз – домашнее задание",
        "оценки – оценки",
        "расписание – расписание на завтра",
    ],
    "Умный дом": [
        "включи свет – включить светильник",
        "выключи свет – выключить светильник",
        "яркость [0-100] – установить яркость",
        "цветовая температура [K] – установить",
        "статус лампы – узнать состояние",
        "список устройств – показать устройства",
    ],
    "Специальные": [
        "переведи на английский [текст] – перевод",
        "переведи на русский [текст] – перевод",
        "нарисуй [запрос] – поиск картинок",
        "скриншот – сделать скриншот экрана",
        "селфи – сделать снимок с камеры",
        "таймер [минуты] – запустить таймер",
        "телефон – позвонить",
        "bluetooth – переключить Bluetooth",
        "хаос – запустить хаос",
        "стоп хаос – остановить хаос",
        "ухожу – выключить свет и ПК",
    ],
}

FLAT_COMMANDS = []
for _cat, _cmds in COMMAND_CATEGORIES.items():
    for _cmd in _cmds:
        FLAT_COMMANDS.append(_cmd)


# ============================================================
#  ФИЧИ ВОЛН 3–5 (напоминания, заметки, календарь, курсы, режимы...)
# ============================================================
import features  # noqa: E402,F401  — регистрирует свои команды
import features.chats  # noqa: E402,F401  — мессенджеры через MCP
import features.calls  # noqa: E402,F401  — звонки и чаты по номеру (data/contacts.json)
