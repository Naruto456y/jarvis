"""Связь телефона с ноутбуком: команды ПК выполняет веб-сервер Джарвиса на ноуте.

Настройка (переменные окружения или файл ~/.jarvis_phone.env с строками KEY=VALUE):
  JARVIS_PC_URL       http://192.168.1.109:8000   (или адрес Tailscale)
  JARVIS_PC_PASSWORD  пароль веб-интерфейса Джарвиса (WEB_PASSWORD на ноуте)
Не задано — команды ПК на телефоне просто отвечают «только на ПК».
"""
import json
import os
import urllib.request
from http.cookiejar import CookieJar

_ENV_FILE = os.path.expanduser("~/.jarvis_phone.env")


def _setting(name):
    if os.environ.get(name):
        return os.environ[name]
    try:
        with open(_ENV_FILE, encoding="utf-8") as f:
            for line in f:
                k, _, v = line.strip().partition("=")
                if k == name:
                    return v
    except OSError:
        pass
    return ""


_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
_logged_in = False


def _post(url, payload, timeout=20):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with _opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _login(base):
    global _logged_in
    _post(base + "/login", {"password": _setting("JARVIS_PC_PASSWORD")})
    _logged_in = True


def forward(text):
    """Выполнить команду на ноутбуке. -> ответ или None, если ноут недоступен."""
    global _logged_in
    base = _setting("JARVIS_PC_URL").rstrip("/")
    if not base or not _setting("JARVIS_PC_PASSWORD"):
        return None
    for attempt in (1, 2):
        try:
            if not _logged_in:
                _login(base)
            return _post(base + "/api/command", {"command": text}).get("result") or ""
        except Exception as e:
            _logged_in = False              # сессия могла протухнуть: один повторный вход
            if attempt == 2:
                print("[pc_link] ноут недоступен:", e)
    return None
