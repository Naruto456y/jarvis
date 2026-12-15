"""Отладка интерфейса Джарвиса на живом телефоне через Chrome DevTools (WebView в APK открыт для отладки).

Без переустановки APK: измерить FPS реактора, выполнить JS, снять скриншот страницы.

    python android/dev/cdp.py fps            # кадров/с у requestAnimationFrame + число долгих кадров
    python android/dev/cdp.py eval "document.title"
    python android/dev/cdp.py shot out.png   # скриншот страницы (без шторки и системных панелей)
    python android/dev/cdp.py state THINKING # принудительно показать состояние реактора
    python android/dev/cdp.py reload         # перезагрузить страницу
"""
import asyncio
import base64
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import websockets

ADB = r"C:\Users\Yusuf\Programming\Python\tools\platform-tools-dl\x\platform-tools\adb.exe"
DEVICE = "192.168.1.107:5555"
PORT = 9333


def adb(*a):
    return subprocess.run([ADB, "-s", DEVICE, *a], capture_output=True, text=True).stdout


def ws_url():
    # на телефоне несколько WebView (в т.ч. системные MIUI): берём тот, что показывает интерфейс Джарвиса
    socks = re.findall(r"@(webview_devtools_remote_\d+)", adb("shell", "cat /proc/net/unix | grep -a devtools | tr -d '\\000'"))
    for sock in dict.fromkeys(socks):
        adb("forward", f"tcp:{PORT}", f"localabstract:{sock}")
        try:
            pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=5))
        except Exception:
            continue
        for p in pages:
            if p.get("type") == "page" and "android_asset" in p.get("url", ""):
                return p["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1")
    sys.exit("страница Джарвиса не найдена: приложение не запущено или экран выключен")


async def call(ws, method, params=None, _id=[0]):
    _id[0] += 1
    await ws.send(json.dumps({"id": _id[0], "method": method, "params": params or {}}))
    while True:
        msg = json.loads(await ws.recv())
        if msg.get("id") == _id[0]:
            return msg.get("result", msg.get("error"))


async def evaluate(ws, expr, await_promise=False):
    r = await call(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": await_promise})
    return r.get("result", {}).get("value", r)


FPS_JS = """new Promise(res => {
  let n = 0, long = 0, last = performance.now(), t0 = last, worst = 0;
  function f(t) { n++; const d = t - last; last = t; if (d > 80) long++; if (d > worst) worst = d;
    if (t - t0 < 4000) requestAnimationFrame(f); else res({fps: +(n / ((t - t0) / 1000)).toFixed(1), long_frames_over_80ms: long, worst_ms: Math.round(worst)}); }
  requestAnimationFrame(f);
})"""


async def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fps"
    async with websockets.connect(ws_url(), max_size=50_000_000, ping_interval=None, open_timeout=15) as ws:
        if cmd == "fps":
            print(await evaluate(ws, FPS_JS, True))
        elif cmd == "eval":
            print(await evaluate(ws, sys.argv[2]))
        elif cmd == "inject":          # выполнить JS-файл на странице (проверка правки без пересборки APK)
            print(await evaluate(ws, Path(sys.argv[2]).read_text(encoding="utf-8")))
        elif cmd == "state":
            print(await evaluate(ws, f"onState('{sys.argv[2]}', '')"))
        elif cmd == "reload":
            await call(ws, "Page.reload")
        elif cmd == "shot":
            r = await call(ws, "Page.captureScreenshot", {"format": "png"})
            Path(sys.argv[2]).write_bytes(base64.b64decode(r["data"]))
            print("ok", sys.argv[2])


asyncio.run(main())
