"""Джарвис в телефонном режиме: ядро (core.handle_command) за маленьким HTTP-входом.

Запуск в Termux:   python phone/server.py
Проверка на ноуте: JARVIS_FORCE_STUBS=1 python phone/server.py

POST /api/command  {"text": "..."}  ->  {"result": "..."}
GET  /health                        ->  {"ok": true}

Слушает только 127.0.0.1: к серверу ходит приложение Джарвис на этом же телефоне.
Windows-модули (keyboard, mouse, psutil, AppOpener) подменяются заглушками из phone/stubs,
rapidfuzz — версией на difflib.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STUBS = os.path.join(HERE, "stubs")

# Заглушки в конец пути: настоящий модуль, если он есть, побеждает.
# JARVIS_FORCE_STUBS=1 ставит их в начало (проверка телефонного режима на ноуте).
if os.environ.get("JARVIS_FORCE_STUBS") == "1":
    sys.path.insert(0, STUBS)
else:
    sys.path.append(STUBS)
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault("JARVIS_PHONE", "1")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import core  # noqa: E402
import commands  # noqa: E402,F401  регистрация команд
import features  # noqa: E402,F401

PORT = int(os.environ.get("JARVIS_PHONE_PORT", "8765"))


def commands_json():
    """Команды реестра для панели «Команды»: [{category, items: [...]}] (как desktop/bridge.py)."""
    core.registry.ensure_overrides()
    cats = {}
    for c in core.registry.commands:
        cats.setdefault(c["category"], []).append(
            {"id": c["name"],
             "name": c["patterns"][0] if c["patterns"] else c["name"],
             "desc": c["description"], "risky": bool(c.get("risky")),
             "patterns": c["patterns"],
             "changed": c["patterns"] != c.get("default_patterns", c["patterns"])})
    return [{"category": k, "items": v} for k, v in cats.items()]


def wake_split(text):
    """Есть ли в фразе слово «Джарвис»: {woke, rest} (тот же разбор, что и у голоса на ПК)."""
    import wake_text
    woke = bool(wake_text.find_wake(text))
    return {"woke": woke, "rest": wake_text.strip_wake(text) if woke else text.strip()}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"ok": True})
        elif self.path == "/api/commands":
            self._send(200, commands_json())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path not in ("/api/command", "/api/wake", "/api/digits"):
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            text = str(body.get("text", ""))
        except Exception:
            return self._send(400, {"error": "bad request"})
        if self.path == "/api/digits":
            try:
                from timeparse import words_to_digits
                return self._send(200, {"text": words_to_digits(text)})
            except Exception as e:
                return self._send(200, {"text": text, "error": str(e)})
        if self.path == "/api/wake":
            try:
                return self._send(200, wake_split(text))
            except Exception as e:
                return self._send(200, {"woke": False, "rest": text, "error": str(e)})
        try:
            result = core.handle_command(text, "app") or ""
        except Exception as e:  # заглушки PcOnly и любые падения команды
            result = f"Не получилось: {e}"
        self._send(200, {"result": result})

    def log_message(self, fmt, *args):
        print("[phone]", fmt % args, flush=True)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"[phone] Джарвис слушает http://127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
