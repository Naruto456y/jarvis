"""
Плавающий значок реактора (волна 3): маленький круг поверх всех окон.

  • цвет = состояние Джарвиса (ждёт / слушает / думает / говорит / ошибка);
  • клик — слушать без слова «Джарвис» (или выключить звенящий будильник);
  • двойной клик — показать главное окно;
  • правая кнопка — меню (микрофон вкл/выкл, тихий режим, скрыть значок, выход);
  • перетаскивается мышью, место запоминается.
"""
import json
import math
import os
import re
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient, QBrush, QAction
from PyQt6.QtWidgets import QWidget, QMenu, QApplication

import settings
import state_manager
from config import NAME
from persona import name_for

SIZE = 76
STATE_COLORS = {
    "IDLE": "#00E5FF", "WAKE": "#FFFFFF", "LISTENING": "#00FFAA",
    "THINKING": "#FFC400", "SPEAKING": "#3D8BFF", "ERROR": "#FF3355",
}
STATE_CORE = {}            # цвет ядра по состоянию (core из реактора), иначе белый
STATE_GLOW = {}            # цвет свечения (glow), иначе main
DARK = {"fill": "#0A2432"}  # тёмная подложка внутри кольца (dark из реактора)
UI_NAME = os.environ.get("JARVIS_UI", "ui_naru")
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

# вид значка (вкладка «Значок» в студии): (по умолчанию, минимум, максимум)
ICON_LIMITS = {"size": (SIZE, 48, 160), "ring": (3, 1, 6), "dash": (3, 0, 8),
               "core": (1, 0.5, 1.5), "glow": (1, 0, 1.5)}


def icon_config():
    """Настройки значка из settings с проверкой: мусор заменяется значением по умолчанию."""
    raw = settings.get("icon")
    raw = raw if isinstance(raw, dict) else {}
    cfg = {}
    for key, (default, lo, hi) in ICON_LIMITS.items():
        v = raw.get(key)
        cfg[key] = min(hi, max(lo, v)) if isinstance(v, (int, float)) and math.isfinite(v) else default
    cfg["fx"] = bool(raw.get("fx", True))
    colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    cfg["colors"] = {k: v for k, v in colors.items() if isinstance(v, str) and re.fullmatch("#[0-9a-fA-F]{6}", v)}
    return cfg


STATE_TIPS = {
    "IDLE": "Джарвис ждёт", "WAKE": "Слышу!", "LISTENING": "Слушаю…",
    "THINKING": "Думаю…", "SPEAKING": "Говорю", "ERROR": "Ошибка",
}
STATE_TIPS = {k: name_for(v) for k, v in STATE_TIPS.items()}


class FloatingReactor(QWidget):
    state_changed = pyqtSignal(str)
    setting_changed = pyqtSignal(str)

    def __init__(self, main_window=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.icon = icon_config()
        self.setFixedSize(int(self.icon["size"]), int(self.icon["size"]))
        self.main_window = main_window
        self.state = state_manager.get_state().value
        self.phase = 0.0
        self.breath_scale = 1.0
        self.breath_phase = 0.0
        self.spark_timer = 0
        self.ripple_pulse = 0.3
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
        size = self.width()
        if pos and geo and geo.adjusted(-size, -size, 0, 0).contains(int(pos[0]), int(pos[1])):
            self.move(int(pos[0]), int(pos[1]))
        elif geo:
            self.move(geo.right() - size - 24, geo.bottom() - size - 24)

    # ---------- состояние ----------
    def _apply_state(self, state):
        if state == "WAKE":             # отдельного вида у «слышу» нет
            state = "LISTENING"
        self.state = state if state in STATE_COLORS else "IDLE"
        self.setToolTip(STATE_TIPS.get(self.state, NAME))
        self.update()

    def _apply_setting(self, key):
        if key == "floating_icon":
            self.setVisible(bool(settings.get("floating_icon")))
        if key == REACTOR_KEY:             # поменяли реактор в редакторе — значок тоже
            _apply_reactor(settings.get(REACTOR_KEY))
        if key == "icon":
            self.icon = icon_config()
            self.setFixedSize(int(self.icon["size"]), int(self.icon["size"]))
        self.update()

    def _tick(self):
        if settings.get("mic_muted"):      # ядро не крутится, только «тык-тык»
            self.phase = (self.phase + 0.06) % (2 * math.pi * 100)
            self.update()
            return
        speed = {"LISTENING": 0.16, "THINKING": 0.22, "SPEAKING": 0.12, "WAKE": 0.2}.get(self.state, 0.05)
        self.phase = (self.phase + speed) % (2 * math.pi * 100)
        
        # Дыхание (breathe) — плавное масштабирование ядра
        if self.state in ["THINKING", "LISTENING", "IDLE"]:
            self.breath_phase += speed / 20
            self.breath_scale = 1.0 + 0.1 * math.sin(self.breath_phase)
        else:
            self.breath_scale = 1.0
            
        # Спарки (sparks) — occasional dots
        self.spark_timer += 1
        if self.spark_timer >= 10:
            self.spark_timer = 0
            
        # Волна (ripple) — радиальный импульс
        self.ripple_pulse = 0.3 + 0.2 * math.sin(self.phase * 0.5)
        
        self.update()

    # ---------- рисование ----------
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = self.width() / SIZE      # рисуем в координатах 76x76, размер значка — масштабом
        p.scale(k, k)
        muted = bool(settings.get("mic_muted"))
        own = self.icon["colors"].get(self.state)
        c = QColor("#FF2840" if muted else self._color())
        center = QPointF(SIZE / 2, SIZE / 2)
        if muted:   # резкий удар раз в ~2 с, потом спад
            pulse = math.exp(-((self.phase / (2 * math.pi)) % 1) * 5)
        else:
            pulse = 0.5 + 0.5 * math.sin(self.phase)

        glow = QRadialGradient(center, SIZE / 2)
        g = QColor(c if muted or own else STATE_GLOW.get(self.state, STATE_COLORS[self.state]))
        g.setAlpha(min(255, int((90 + 80 * pulse) * self.icon["glow"])))
        glow.setColorAt(0.0, g)
        g.setAlpha(0)
        glow.setColorAt(1.0, g)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(glow))
        p.drawEllipse(center, SIZE / 2, SIZE / 2)

        p.setBrush(QColor(DARK["fill"]))
        p.drawEllipse(center, SIZE * 0.33, SIZE * 0.33)

        pen = QPen(c, self.icon["ring"])
        if self.icon["dash"]:
            pen.setDashPattern([self.icon["dash"], self.icon["dash"] * 5 / 6])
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
        r = SIZE * (0.16 + (0.012 if muted else 0.03) * pulse) * self.breath_scale * self.icon["core"]
        p.drawEllipse(center, r, r)

        # Фейлы эффектов реактора (parity с ui_naru/reactor.js)
        fx_on = self._fx_for_state()
        if not muted and self.icon["fx"]:
            if "ripple" in fx_on:
                self._draw_ripple(p, center)
            if "orbit" in fx_on:
                self._draw_orbit(p, center)
            if "eq" in fx_on:
                self._draw_eq(p, center)
            if "radar" in fx_on:
                self._draw_radar(p, center)
            if "sparks" in fx_on:
                self._draw_sparks(p, center)
            if "breathe" in fx_on:
                pass  # breath_scale уже применён к ядру выше
            if "flicker" in fx_on or self.state == "ERROR":
                p.setPen(QPen(QColor(c.red(), c.green(), c.blue(), int(150 + 100 * pulse)), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(center, SIZE * 0.45, SIZE * 0.45)
                p.drawEllipse(center, SIZE * 0.55, SIZE * 0.55)
        p.end()

    def _color(self):
        return self.icon["colors"].get(self.state) or STATE_COLORS[self.state]

    # ---------- FX рисование (парти с ui_naru/reactor.js) ----------
    def _fx_for_state(self):
        return {
            "IDLE": ["ripple", "breathe"],
            "WAKE": ["ripple", "breathe"],
            "LISTENING": ["ripple", "breathe"],
            "THINKING": ["radar", "orbit"],
            "SPEAKING": ["eq"],
            "ERROR": ["flicker"],
        }.get(self.state, [])

    def _draw_ripple(self, p, center):
        # кольцо, расширяющееся и гаснущее
        r = (self.phase % (2 * math.pi)) / (2 * math.pi) * SIZE * 0.55
        color = QColor(self._color())
        color.setAlpha(max(0, int(120 * (1 - r / (SIZE * 0.55)))))
        p.setPen(QPen(color, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(center, r, r)

    def _draw_comet(self, p, center, r, head, sweep, width):
        """Дуга с затухающим хвостом; head — угол головы в градусах, знак sweep — сторона хвоста."""
        rect = QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r)
        color = QColor(self._color())
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(8):
            color.setAlpha(int(255 * ((i + 1) / 8) ** 1.6))
            p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(rect, int((head + sweep * (7 - i) / 8) * 16), int(sweep / 8 * 16))

    def _draw_orbit(self, p, center):
        # две кометы по внешней орбите, друг напротив друга
        head = -math.degrees(self.phase)
        for shift in (0, 180):
            self._draw_comet(p, center, SIZE * 0.43, head + shift, 110, 3)

    def _draw_eq(self, p, center):
        # голосовая волна прямо в ядре, тёмным: цвет «говорит» почти белый
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(DARK["fill"]))
        for i in range(5):
            h = 4 + (14 - 3 * abs(i - 2)) * abs(math.sin(self.phase * (1 + i * 0.23) + i * 1.7))
            p.drawRect(QRectF(center.x() + (i - 2) * 4.5 - 1.25, center.y() - h / 2, 2.5, h))

    def _draw_radar(self, p, center):
        # встречная комета внутри кольца
        self._draw_comet(p, center, SIZE * 0.26, math.degrees(self.phase) * 1.6, -150, 2)

    def _draw_sparks(self, p, center):
        # Искры — точки, появляющиеся и исчезающие
        spark_r = SIZE * 0.38
        if self.spark_timer < 5:
            for i in range(4):
                ang = self.phase + i * math.pi / 2
                x = center.x() + spark_r * math.cos(ang)
                y = center.y() + spark_r * math.sin(ang)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor("#FFFFFF")))
                p.drawEllipse(QPointF(x, y), 2, 2)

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
