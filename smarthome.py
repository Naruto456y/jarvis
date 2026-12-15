"""
Умный дом Яндекса для Джарвиса: поиск устройств по ослышанным именам, комнаты, группы, сценарии, статус.

Библиотека `yandex_smart_home` (папка libraries) даёт только вкл/выкл/яркость/температуру по точному имени и
падает, если API вернул `aliases: null` (так у колонки «Яндекс Лайт»). Здесь поверх неё:
  - данные приводятся к виду без null (`_normalize`) и обновляются не реже раза в CACHE_SEC;
  - любая цель (лампа, группа, комната, весь свет) разворачивается в список устройств, команда уходит одним запросом;
  - имена ищутся по словам с поправкой на падеж и ослышки GigaAM («сакуру», «систры»).
Команды и фразы — в commands.py (раздел «Умный дом»).
"""
import difflib
import importlib.util
import os
import re
import threading
import time

HOME_MODULE_PATH = r"C:\Users\Yusuf\Programming\Python\libraries\yandex_smart_home\yandex_smart_home.py"
DEFAULT_LIGHT = "Саске"
CACHE_SEC = 30

_ON_OFF = "devices.capabilities.on_off"
_RANGE = "devices.capabilities.range"
_COLOR = "devices.capabilities.color_setting"

# сцены цвета лампы: слово в речи -> id сцены Яндекса
SCENES = {
    "рассвет": "sunrise", "кино": "movie", "фильм": "movie", "свеча": "candle", "свечи": "candle",
    "свечу": "candle", "закат": "sunset", "ночь": "night", "ночной": "night", "будильник": "alarm",
}
TEMPERATURES = {"теплый": 2700, "тёплый": 2700, "тепло": 2700, "нейтральный": 4500, "дневной": 5000,
                "холодный": 6500, "холодно": 6500, "белый": 4500}

# слова, которые не часть имени устройства
_NOISE = {
    "лампу", "лампа", "лампочку", "лампы", "лампочка", "светильник", "свет", "света", "освещение",
    "подсветку", "подсветка", "включи", "выключи", "зажги", "погаси", "на", "у", "для", "пожалуйста",
    "поставь", "установи", "сделай", "выставь", "измени", "в", "во", "и", "мне", "еще", "ещё", "яркость",
    "яркости", "температуру", "процентов", "процента", "процент", "цветовую", "цветовая", "температура",
    "статус", "состояние", "ли", "горит", "включен", "включена", "включено", "включён", "комнате",
    "комнату", "комната", "устройство", "сценарий", "сцену", "сцена", "режим", "запусти", "активируй",
    "ярче", "темнее", "светлее", "тусклее", "потусклее", "поярче", "теплее", "холоднее", "вруби", "выруби",
    "потуши", "отключи", "убери", "дай", "посветлее", "потемнее", "потеплее", "похолоднее", "прибавь", "убавь",
    "добавь", "увеличь", "подними", "опусти", "приглуши", "уменьши", "максимум", "минимум", "половину", "теплый", "тёплый", "холодный",
    "нейтральный", "дневной", "белый", "максимальную", "минимальную", "полную", "включить", "выключить",
}
_ALL = {"все", "всё", "весь", "вся", "везде", "дома", "доме", "квартире", "квартиру", "комнатах"}
# как называют комнаты в речи (ключ — нормализованное имя комнаты в доме)
_ROOM_HINTS = {
    "моя комната": ["моей", "моя", "моё", "меня", "мою"],
    "комната систры": ["сестры", "сестре", "сестра", "систры", "сестру"],
}

_lock = threading.RLock()
_home = None
_stamp = 0.0


class SmartHomeUnavailable(Exception):
    """Умный дом недоступен: нет модуля, токена или сети."""


# ============================================================
#  ДАННЫЕ
# ============================================================

def _normalize(data):
    """API отдаёт null вместо пустых списков: библиотека на них падает."""
    for key in ("devices", "groups", "scenarios", "rooms"):
        data[key] = data.get(key) or []
    for d in data["devices"] + data["groups"]:
        d["aliases"] = d.get("aliases") or []
        d["capabilities"] = d.get("capabilities") or []
        d["properties"] = d.get("properties") or []
        d["devices"] = d.get("devices") or []
    return data


def get_home(max_age=CACHE_SEC):
    """SmartHome со свежими (не старше max_age секунд) и нормализованными данными. SmartHomeUnavailable — не вышло."""
    global _home, _stamp
    with _lock:
        try:
            if _home is None:
                if not os.path.exists(HOME_MODULE_PATH):
                    raise SmartHomeUnavailable(f"нет файла {HOME_MODULE_PATH}")
                spec = importlib.util.spec_from_file_location("yandex_smart_home", HOME_MODULE_PATH)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _home = mod.SmartHome()
                _stamp = time.time()
            elif time.time() - _stamp > max_age:
                try:
                    _home.refresh()
                    _stamp = time.time()
                except Exception as e:      # сеть моргнула: работаем по прошлым данным
                    print(f"[smarthome] обновление не вышло, беру прошлые данные: {e}")
            _normalize(_home._data)
        except SmartHomeUnavailable:
            raise
        except Exception as e:
            raise SmartHomeUnavailable(str(e)) from e
        return _home


def invalidate():
    """После команды данные устарели: следующий вызов get_home перечитает их."""
    global _stamp
    _stamp = 0.0


def lights(data):
    return [d for d in data["devices"] if d.get("type") == "devices.types.light"]


def room_name(data, device):
    for r in data["rooms"]:
        if r.get("id") == device.get("room"):
            return (r.get("name") or "").strip()
    return ""


def _cap(device, cap_type, instance=None):
    for c in device["capabilities"]:
        if c.get("type") == cap_type and (instance is None or c.get("parameters", {}).get("instance") == instance):
            return c
    return None


def supports(device, what):
    if what == "on":
        return _cap(device, _ON_OFF) is not None
    if what == "brightness":
        return _cap(device, _RANGE, "brightness") is not None
    c = _cap(device, _COLOR)
    if not c:
        return False
    return bool(c.get("parameters", {}).get("temperature_k" if what == "temperature" else "color_scene"))


def state(device, what):
    c = _cap(device, _ON_OFF) if what == "on" else _cap(device, _RANGE, "brightness") if what == "brightness" \
        else _cap(device, _COLOR)
    return ((c or {}).get("state") or {}).get("value")


def temperature_range(device):
    t = (_cap(device, _COLOR) or {}).get("parameters", {}).get("temperature_k", {})
    return t.get("min", 2700), t.get("max", 6500)


# ============================================================
#  ПОИСК ПО ИМЕНИ
# ============================================================

def words(text):
    """Слова без регистра, ё и знаков."""
    return re.sub(r"[^a-zа-я0-9]+", " ", (text or "").lower().replace("ё", "е")).split()


def _sim(a, b):
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _score(phrase_words, key_words):
    """Средняя похожесть слов ключа на слова фразы; 0, если хоть одно слово ключа не нашлось."""
    total = 0.0
    for k in key_words:
        best = max((_sim(k, w) for w in phrase_words), default=0.0)
        if best < 0.72:
            return 0.0
        total += best
    return total / len(key_words)


def _significant(text):
    return [w for w in words(text) if w not in _NOISE]


def _best(phrase_w, candidates, floor=0.8):
    """candidates: [(ключ-строка, объект)] -> (объект, оценка) или (None, 0)."""
    best, best_score = None, 0.0
    for key, obj in candidates:
        kw = _significant(key)
        if not kw or not phrase_w:
            continue
        s = _score(phrase_w, kw) + 0.01 * len(kw)
        if s > best_score:
            best, best_score = obj, s
    return (best, best_score) if best_score >= floor else (None, 0.0)


def phrase_words(text, triggers=()):
    """Часть фразы про цель: без команды-триггера, служебных слов и чисел."""
    t = " ".join(words(text))
    for tr in sorted(triggers, key=len, reverse=True):
        t = t.replace(" ".join(words(tr)), " ")
    return [w for w in t.split() if w not in _NOISE and not w.isdigit()]


def resolve(data, pw):
    """Слова цели -> (название, [устройства]). Пусто — лампа по умолчанию. None — не нашли."""
    devs = data["devices"]
    if not pw:
        d = next((x for x in devs if x["name"] == DEFAULT_LIGHT), None) or (lights(data) or [None])[0]
        return (d["name"], [d]) if d else None
    cands = [(n, ("device", d)) for d in devs for n in [d["name"], *d["aliases"]]]
    cands += [(n, ("group", g)) for g in data["groups"] for n in [g["name"], *g["aliases"]]]
    for r in data["rooms"]:
        rn = (r.get("name") or "").strip()
        hints = next((h for key, h in _ROOM_HINTS.items() if key == " ".join(words(rn))), [])
        cands += [(n, ("room", r)) for n in [rn, *hints]]
    hit, _ = _best(pw, cands)
    if hit:
        kind, obj = hit
        if kind == "device":
            return obj["name"], [obj]
        if kind == "group":
            ids = set(obj["devices"])
            return obj["name"], [d for d in devs if d["id"] in ids]
        room_devs = [d for d in lights(data) if d.get("room") == obj.get("id")]
        if room_devs:
            return (obj.get("name") or "").strip(), room_devs
        return None
    if _ALL & set(pw):
        return "весь свет", lights(data)
    return None


def find_scenario(data, pw):
    hit, _ = _best(pw, [(s["name"], s) for s in data["scenarios"]], floor=0.75)
    return hit


# ============================================================
#  ДЕЙСТВИЯ
# ============================================================

def send(home, devices, what, value, relative=False):
    """Команда всем устройствам цели, которые её умеют, одним запросом. -> (сделано, пропущено) списками имён."""
    commands, done, skipped = [], [], []
    for d in devices:
        if not supports(d, what):
            skipped.append(d["name"])
            continue
        if what == "on":
            cap = {"type": _ON_OFF, "state": {"instance": "on", "value": bool(value)}}
        elif what == "brightness":
            cap = {"type": _RANGE, "state": {"instance": "brightness", "value": int(value), "relative": relative}}
        elif what == "temperature":
            lo, hi = temperature_range(d)
            cap = {"type": _COLOR, "state": {"instance": "temperature_k", "value": max(lo, min(hi, int(value)))}}
        else:
            cap = {"type": _COLOR, "state": {"instance": "scene", "value": value}}
        commands.append((d["id"], [cap]))
        done.append(d["name"])
    if commands:
        home.custom_action(commands)
        invalidate()
    return done, skipped


def describe(data, d):
    """«Саске (моя комната): включён, яркость 75%, 6500K»."""
    room = room_name(data, d)
    head = d["name"] + (f" ({room.lower()})" if room else "")
    on = state(d, "on")
    if on is None:
        return f"{head}: нет данных о включении"
    parts = ["включён" if on else "выключен"]
    if on and supports(d, "brightness"):
        parts.append(f"яркость {state(d, 'brightness')}%")
    t = state(d, "temperature") if supports(d, "temperature") else None
    if on and isinstance(t, (int, float)):
        parts.append(f"{int(t)}K")
    return f"{head}: " + ", ".join(parts)


def overview(data):
    """Что включено дома одной фразой."""
    toggles = [d for d in data["devices"] if state(d, "on") is not None]
    on = [d["name"] for d in toggles if state(d, "on")]
    if not toggles:
        return "Не вижу устройств, которые можно включать."
    if not on:
        return "Дома всё выключено: " + ", ".join(d["name"] for d in toggles)
    return "Сейчас включено: " + ", ".join(on)
