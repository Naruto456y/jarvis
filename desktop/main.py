"""Десктоп-приложение Джарвис."""
import json
import os
import sys
from pathlib import Path
from PyQt6.QtCore import QEvent, QUrl
from PyQt6.QtWidgets import QApplication, QMainWindow
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtGui import QIcon
import settings
from config import ASSISTANT, DESKTOP_WIDTH, DESKTOP_HEIGHT, DESKTOP_TITLE, ICON_PATH, ICO_PATH
from .bridge import Bridge


class JarvisWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(DESKTOP_TITLE)
        self.resize(DESKTOP_WIDTH, DESKTOP_HEIGHT)
        icon = ICO_PATH if os.path.exists(ICO_PATH) else ICON_PATH   # .ico чётче на панели задач
        if os.path.exists(icon):
            try: self.setWindowIcon(QIcon(icon))
            except Exception: pass
        self.view = QWebEngineView()
        self.setCentralWidget(self.view)
        self.channel = QWebChannel()
        self.bridge = Bridge()
        self.channel.registerObject("bridge", self.bridge)
        self.view.page().setWebChannel(self.channel)
        # всё из Python в страницу идёт одним путём — runJavaScript (без дублей)
        self.bridge.core_event.connect(lambda s, t, r: self._js("onCoreEvent", s, t, r))
        self.bridge.state_event.connect(lambda st, t: self._js("onState", st, t))
        self.bridge.setting_event.connect(lambda k, v: self._js("onSetting", k, json.loads(v)))
        self.bridge.mcp_event.connect(lambda j: self._js("onMcp", json.loads(j)))
        self.view.loadFinished.connect(self._on_loaded)
        ui = Path(__file__).parent / os.environ.get("JARVIS_UI", "ui_naru") / "index.html"
        url = QUrl.fromLocalFile(str(ui))
        url.setQuery(f"p={ASSISTANT}")                 # persona.js подставит имя и логотип
        self.view.load(url)

    def changeEvent(self, e):
        # Свёрнутое окно Qt считает видимым, и Chromium дальше рисует анимации реактора
        # с 60 кадрами в секунду: ~1,7 ядра CPU впустую. Скрытая страница не рисует
        # (requestAnimationFrame и CSS-анимации встают), а runJavaScript работает как раньше.
        if e.type() == QEvent.Type.WindowStateChange:
            self._sync_page_visible()
        super().changeEvent(e)

    def _sync_page_visible(self):
        self.view.page().setVisible(self.isVisible() and not self.isMinimized())

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_page_visible()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._sync_page_visible()

    def _js(self, fn, *args):
        params = ",".join(json.dumps(a, ensure_ascii=False) for a in args)
        self.view.page().runJavaScript(f"if(window.{fn}){fn}({params});")

    def _on_loaded(self, ok):
        if ok:
            import state_manager
            self._js("onState", state_manager.get_state().value, "")


def start_desktop(minimized=False):
    app = QApplication(sys.argv)
    from .studio import start as start_studio
    start_studio()                      # сайт-студия доступна сразу
    w = JarvisWindow()
    w.showMinimized() if minimized else w.show()    # автозагрузка — свёрнутой
    floating = None
    try:
        from .floating import FloatingReactor
        floating = FloatingReactor(main_window=w)
        floating.setVisible(bool(settings.get("floating_icon")))
    except Exception as e:
        print("[desktop] плавающий значок недоступен:", e)
    app._jarvis_floating = floating   # держим ссылку, чтобы виджет не собрал GC
    sys.exit(app.exec())


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parent.parent))
    start_desktop()
