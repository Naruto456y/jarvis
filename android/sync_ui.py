"""Копирует десктопный интерфейс Джарвиса (desktop/ui_naru) в assets приложения.

Один источник правды: правишь desktop/ui_naru, запускаешь этот скрипт (build.py делает это сам),
в APK попадает тот же интерфейс. Подменяются только мост (QWebChannel -> android_bridge.js)
и добавляется phone.css (раскладка под узкий экран).

    python android/sync_ui.py
"""
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "desktop" / "ui_naru"
DST = HERE / "app" / "src" / "main" / "assets" / "ui"
SKIP = {"qwebchannel.js", "studio.html", "design.html", "reactor_editor.html"}


def main():
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST, ignore=lambda d, names: [n for n in names if n in SKIP])
    for name in ("android_bridge.js", "phone.css", "phone_perf.js"):
        shutil.copy(HERE / "ui_extra" / name, DST / name)
    # сетка Naru на телефоне статичная (покадровая перерисовка слишком тяжёлая)
    shutil.copy(HERE / "ui_extra" / "naru_static.js", DST / "naru.js")

    index = DST / "index.html"
    html = index.read_text(encoding="utf-8")
    html = html.replace(
        '<meta charset="UTF-8">',
        '<meta charset="UTF-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, '
        'maximum-scale=1, user-scalable=no">')
    # phone_perf.js первым: он ограничивает частоту кадров для всех остальных скриптов
    html = html.replace('<meta charset="UTF-8">\n',
                        '<meta charset="UTF-8">\n<script src="phone_perf.js"></script>\n', 1)
    html = html.replace('<script src="qwebchannel.js"></script>',
                        '<script src="android_bridge.js"></script>')
    html = html.replace('<link rel="stylesheet" href="naru.css?v=3">',
                        '<link rel="stylesheet" href="naru.css?v=3">\n'
                        '<link rel="stylesheet" href="phone.css">')
    index.write_text(html, encoding="utf-8")
    print("ui ->", DST)


if __name__ == "__main__":
    main()
