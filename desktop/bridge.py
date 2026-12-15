"""Мост JS <-> Python."""
import json
import threading

from PyQt6.QtCore import QObject, pyqtSlot, pyqtSignal

import settings
import state_manager
from core import handle_command, subscribe


class Bridge(QObject):
    core_event = pyqtSignal(str, str, str)     # источник, текст, ответ
    state_event = pyqtSignal(str, str)         # состояние реактора, текст
    setting_event = pyqtSignal(str, str)       # ключ, значение (JSON)
    mcp_event = pyqtSignal(str)                # список MCP-серверов с состоянием (JSON)

    def __init__(self):
        super().__init__()
        subscribe(self._on_event)
        state_manager.subscribe(self._on_state)
        settings.subscribe(self._on_setting)

    def _on_event(self, source, text, response):
        try:
            self.core_event.emit(source, text, response)
        except RuntimeError:       # окно закрыто, Qt-объект удалён
            self._detach()
        except Exception as e:
            print("[bridge]", e)

    def _on_state(self, payload):
        info = payload.get("info") or {}
        text = str(info.get("text") or info.get("error") or "")
        try:
            self.state_event.emit(payload.get("state", "IDLE"), text)
        except RuntimeError:
            self._detach()
        except Exception as e:
            print("[bridge]", e)

    def _on_setting(self, key, value):
        try:
            self.setting_event.emit(key, json.dumps(value, ensure_ascii=False))
        except RuntimeError:
            self._detach()
        except Exception as e:
            print("[bridge]", e)

    def _detach(self):
        """Окно закрыли — больше не слушаем ядро, иначе каждое событие печатает ошибку."""
        from core import unsubscribe
        unsubscribe(self._on_event)
        state_manager.unsubscribe(self._on_state)
        settings.unsubscribe(self._on_setting)

    @staticmethod
    def _run(text, source):
        # результат приходит в UI через core_event; вызов в отдельном потоке, чтобы окно не замирало
        threading.Thread(target=handle_command, args=(text, source), daemon=True).start()

    @pyqtSlot(str)
    def send_command(self, text):
        self._run(text, "app")

    @pyqtSlot(str, str)
    def send_from(self, source, text):
        self._run(text, source)

    @pyqtSlot()
    def listen_now(self):
        """Кнопка «СЛУШАТЬ»: микрофон без слова «Джарвис»."""
        try:
            from voice import arm
            arm()
        except Exception as e:
            print("[bridge] голос недоступен:", e)

    @pyqtSlot()
    def open_design(self):
        """Кнопка «ДИЗАЙН»: сайт-студия (интерфейс + реактор) в обычном браузере."""
        from .studio import open_in_browser
        open_in_browser()

    @pyqtSlot(result=str)
    def get_commands(self):
        """Команды из реестра для правой панели: [{category, items: [{name, desc}]}]."""
        from core import registry
        registry.ensure_overrides()
        cats = {}
        for c in registry.commands:
            cats.setdefault(c["category"], []).append(
                {"id": c["name"],
                 "name": c["patterns"][0] if c["patterns"] else c["name"],
                 "desc": c["description"], "risky": bool(c.get("risky")),
                 "patterns": c["patterns"],
                 "changed": c["patterns"] != c.get("default_patterns", c["patterns"])})
        return json.dumps([{"category": k, "items": v} for k, v in cats.items()],
                          ensure_ascii=False)

    @pyqtSlot(str, str, result=bool)
    def save_patterns(self, cmd_id, patterns_json):
        """Окно паттернов: сохранить список фраз команды (пустой JSON null — сброс)."""
        from core import registry
        try:
            return registry.set_patterns(cmd_id, json.loads(patterns_json))
        except Exception as e:
            print("[bridge] save_patterns:", e)
            return False

    @pyqtSlot(result=str)
    def get_settings(self):
        return json.dumps(settings.all_settings(), ensure_ascii=False)

    @pyqtSlot(str, str)
    def set_setting(self, key, value_json):
        try:
            settings.set(key, json.loads(value_json))
        except Exception as e:
            print("[bridge] set_setting:", e)

    # ---------- MCP: раздел в окне ----------
    @pyqtSlot()
    def mcp_refresh(self):
        """Список серверов: сначала сразу (без подключения), потом по мере проверки; проверка - в потоке."""
        from brain import mcp_client as mc

        def work():
            names = list(mc.hub.servers)
            rows = [{"name": n, "title": mc.title(n), "state": "wait", "tools": 0, "error": "",
                     "enabled": mc.hub.servers[n].get("enabled", True) is not False} for n in names]
            self.mcp_event.emit(json.dumps(rows, ensure_ascii=False))
            for i, n in enumerate(names):
                rows[i] = mc.status_of(n)
                self.mcp_event.emit(json.dumps(rows, ensure_ascii=False))
        threading.Thread(target=work, daemon=True, name="mcp-status").start()

    @pyqtSlot(str, bool, result=bool)
    def mcp_set_enabled(self, name, on):
        from brain import mcp_client as mc
        return mc.set_enabled(name, on)

    @pyqtSlot(str, str, str, result=str)
    def mcp_add(self, name, command, args):
        """Добавить сервер. Возвращает "" или текст ошибки."""
        from brain import mcp_client as mc
        return mc.add_server(name, command, args)
