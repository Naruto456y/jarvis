"""
Плавающий значок реактора (волна 3): маленький круг поверх всех окон.

  • цвет = состояние Кеши (ждёт / слушает / думает / говорит / ошибка);
  • клик — слушать без слова «Кеша» (или выключить звенящий будильник);
  • двойной клик — показать главное окно;
  • правая кнопка — меню (микрофон вкл/выкл, тихий режим, скрыть значок, выход);
  • перетаскивается мышью, место запоминается.
"""
import json
import math
import os
import re
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QPointF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient, QBrush, QAction
from PyQt6.QtWidgets import QWidget, QMenu, QApplication

import settings
import state_manager

SIZE = 76
STATE_COLORS = {
    "IDLE": "#00E5FF", "WAKE": "#FFFFFF", "LISTENING": "#00FFAA",
    "THINKING": "#FFC400", "SPEAKING": "#3D8BFF", "ERROR": "#FF3355",
}
STATE_CORE = {}            # цвет ядра по состоянию (core из реактора), иначе белый
STATE_GLOW = {}            # цвет свечения (glow), иначе main
DARK = {"fill": "#0A2432"}  # тёмная подложка внутри кольца (dark из реактора)
UI_NAME = os.environ.get("KESHA_UI", "ui")
REACTOR_CONFIG = Path(__file__).parent / UI_NAME / "reactor_config.js"
# превью Naru хранит свой реактор в отдельной настройке, основной UI — в "reactor"
REACTOR_KEY = "reactor_naru" if UI_NAME == "ui_naru" else "reactor"


def _apply_reactor(cfg):
    """Берёт цвета состояний из конфига большого реактора."""
    if not isinstance(cfg, dict):
        return
    for name, st in (cfg.get("states") or {}).items():
        if name not in STATE_COLORS or not isinstance(st, dict):
            continue
        if st.get("main"):
            STATE_COLORS[name] = st["main"]
        if st.get("core"):
            STATE_CORE[name] = st["core"]
        if st.get("glow"):
            STATE_GLOW[name] = st["glow"]
    if cfg.get("dark"):
        DARK["fill"] = cfg["dark"]


def _load_reactor_colors():
    """Те же цвета, что у большого реактора: reactor_config.js, поверх — сохранённое из редактора."""
    try:
        m = re.search(r"REACTOR_CONFIG\s*=\s*(\{.*\})\s*;", REACTOR_CONFIG.read_text(encoding="utf-8"), re.S)
        _apply_reactor(json.loads(m.group(1)) if m else None)
    except Exception as e:
        print(f"[floating] reactor_config.js: {e}")
    try:
        _apply_reactor(settings.get(REACTOR_KEY))
    except Exception as e:
        print(f"[floating] {REACTOR_KEY}: {e}")


_load_reactor_colors()
STATE_TIPS = {
    "IDLE": "Кеша ждёт", "WAKE": "Слышу!", "LISTENING": "Слушаю…",
    "THINKING": "Думаю…", "SPEAKING": "Говорю", "ERROR": "Ошибка",
}


class FloatingReactor(QWidget):
    state_changed = pyqtSignal(str)
    setting_changed = pyqtSignal(str)

    def __init__(self, main_window=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(SIZE, SIZE)
        self.main_window = main_window
        self.state = state_manager.get_state().value
        self.phase = 0.0
        self._drag_from = None
        self._moved = False

        self.state_changed.connect(self._apply_state)
        self.setting_changed.connect(self._apply_setting)
        self._on_state = self._emit_state
        self._on_setting = self._emit_setting
        state_manager.subscribe(self._on_state)
        settings.subscribe(self._on_setting)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)
        self._place()
        self._apply_state(self.state)

    # ---------- события из других потоков ----------
    def _emit_state(self, payload):
        try:
            self.state_changed.emit(payload.get("state", "IDLE"))
        except RuntimeError:       # виджет уже удалён вместе с окном
            state_manager.unsubscribe(self._on_state)

    def _emit_setting(self, key, _value):
        try:
            self.setting_changed.emit(key)
        except RuntimeError:
            settings.unsubscribe(self._on_setting)

    # ---------- положение ----------
    def _place(self):
        pos = settings.get("float_pos")
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else None
        if pos and geo and geo.adjusted(-SIZE, -SIZE, 0, 0).contains(int(pos[0]), int(pos[1])):
            self.move(int(pos[0]), int(pos[1]))
        elif geo:
            self.move(geo.right() - SIZE - 24, geo.bottom() - SIZE - 24)

    # ---------- состояние ----------
    def _apply_state(self, state):
        self.state = state if state in STATE_COLORS else "IDLE"
        self.setToolTip(STATE_TIPS.get(self.state, "Кеша"))
        self.update()

    def _apply_setting(self, key):
        if key == "floating_icon":
            self.setVisible(bool(settings.get("floating_icon")))
        if key == REACTOR_KEY:             # поменяли реактор в редакторе — значок тоже
            _apply_reactor(settings.get(REACTOR_KEY))
        self.update()

    def _tick(self):
        if settings.get("mic_muted"):      # ядро не крутится, только «тык-тык»
            self.phase = (self.phase + 0.06) % (2 * math.pi * 100)
            self.update()
            return
        speed = {"LISTENING": 0.16, "THINKING": 0.22, "SPEAKING": 0.12, "WAKE": 0.2}.get(self.state, 0.05)
        self.phase = (self.phase + speed) % (2 * math.pi * 100)
        self.update()

    # ---------- рисование ----------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        muted = bool(settings.get("mic_muted"))
        c = QColor("#FF2840" if muted else STATE_COLORS[self.state])
        center = QPointF(SIZE / 2, SIZE / 2)
        if muted:   # резкий удар раз в ~2 с, потом спад
            pulse = math.exp(-((self.phase / (2 * math.pi)) % 1) * 5)
        else:
            pulse = 0.5 + 0.5 * math.sin(self.phase)

        glow = QRadialGradient(center, SIZE / 2)
        g = QColor(c if muted else STATE_GLOW.get(self.state, STATE_COLORS[self.state]))
        g.setAlpha(int(90 + 80 * pulse))
        glow.setColorAt(0.0, g)
        g.setAlpha(0)
        glow.setColorAt(1.0, g)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(center, SIZE / 2, SIZE / 2)

        p.setBrush(QColor(DARK["fill"]))
        p.drawEllipse(center, SIZE * 0.33, SIZE * 0.33)

        pen = QPen(c, 3)
        pen.setDashPattern([3, 2.5])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.save()
        p.translate(center)
        p.rotate(math.degrees(self.phase) % 360 if not muted else math.degrees(self.phase) / 6 % 360)
        p.drawEllipse(QPointF(0, 0), SIZE * 0.36, SIZE * 0.36)
        p.restore()

        core = QRadialGradient(center, SIZE * 0.2)
        core.setColorAt(0.0, QColor("#FFFFFF" if muted else STATE_CORE.get(self.state, "#FFFFFF")))
        core.setColorAt(1.0, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(core))
        r = SIZE * (0.16 + (0.012 if muted else 0.03) * pulse)
        p.drawEllipse(center, r, r)
        p.end()

    # ---------- мышь ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_from = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._moved = False

    def mouseMoveEvent(self, e):
        if self._drag_from is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_from)
            self._moved = True

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._moved:
            settings.set("float_pos", [self.x(), self.y()])
        else:
            self._listen()
        self._drag_from = None

    def mouseDoubleClickEvent(self, _e):
        self._show_main()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        show = QAction("Показать окно", menu, triggered=lambda *_: self._show_main())
        listen = QAction("Слушать (Ctrl+Space)", menu, triggered=lambda *_: self._listen())
        silent = QAction("Тихий режим", menu, checkable=True, checked=bool(settings.get("silent")),
                         triggered=lambda on: settings.set("silent", on))
        muted = bool(settings.get("mic_muted"))
        mic = QAction("Включить микрофон" if muted else "Выключить микрофон", menu,
                      triggered=lambda *_: settings.set("mic_muted", not muted))
        hide = QAction("Скрыть значок", menu, triggered=lambda *_: settings.set("floating_icon", False))
        quit_ = QAction("Выход", menu, triggered=lambda *_: QApplication.quit())
        for a in (show, listen, mic, silent, hide):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(quit_)
        menu.exec(e.globalPos())

    def _listen(self):
        try:
            from voice import arm
            arm()
        except Exception as ex:
            print("[floating] голос недоступен:", ex)

    def _show_main(self):
        w = self.main_window
        if w is not None:
            w.showNormal()
            w.raise_()
            w.activateWindow()
