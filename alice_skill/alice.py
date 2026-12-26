import os
import subprocess
import shutil
"""Навык Алисы - Flask."""
from flask import Flask, request, jsonify
from core import handle_command
from config import ALICE_HOST, ALICE_PORT, ALICE_ALLOWED_IDS

app = Flask(__name__)


@app.route("/", methods=["GET"])
def health():
    return "Jarvis OK"


def _session_ids(data):
    s = data.get("session") or {}
    ids = [(s.get("user") or {}).get("user_id"),
           (s.get("application") or {}).get("application_id"),
           s.get("user_id")]
    return [i for i in ids if i]


@app.route("/alice", methods=["POST"])
def alice_skill():
    try:
        data = request.json
        ids = _session_ids(data)
        # белый список — только если задан ALICE_ALLOWED_IDS в .env; по умолчанию пускаем всех
        if ALICE_ALLOWED_IDS and not ALICE_ALLOWED_IDS.intersection(ids):
            print("[alice] отказано, ids=%s (добавьте нужный в ALICE_ALLOWED_IDS)" % ids)
            return jsonify({
                "response": {"text": "Доступ запрещён.", "end_session": True},
                "version": data.get("version", "1.0"),
                "session": data.get("session", {}),
            })
        text = data["request"]["original_utterance"].strip() or "привет"
        reply = handle_command(text, source="alice")
        return jsonify({
            "response": {"text": reply or "Готов помочь.", "end_session": False},
            "version": data.get("version", "1.0"),
            "session": data.get("session", {}),
        })
    except Exception as e:
        print("[alice]", e)
        return jsonify({
            "response": {"text": "Ошибка", "end_session": True},
            "version": "1.0", "session": {},
        })


def _run_ngrok():
    import threading, time, requests

    gateway_port = int(os.getenv("ALICE_GATEWAY_PORT", "8880"))

    def _tunnel():
        for api_port in (4040, 4041):
            try:
                r = requests.get("http://127.0.0.1:%d/api/tunnels" % api_port, timeout=1)
                if r.status_code != 200:
                    continue
                for t in r.json().get("tunnels", []):
                    if t.get("proto") == "https":
                        return t
            except Exception:
                pass
        return None

    def _get_public_url():
        t = _tunnel()
        return t.get("public_url") if t else None

    def _gateway_ready():
        try:
            r = requests.get(
                "http://127.0.0.1:%d/__gateway/health" % gateway_port,
                timeout=1,
            )
            return r.status_code == 200 and r.json().get("status") == "ok"
        except Exception:
            return False

    def _addr_matches_port(tunnel, port):
        config = tunnel.get("config") or {}
        addr = str(config.get("addr") or "")
        return addr.endswith(":%d" % port)

    def _launch():
        gateway_ok = _gateway_ready()
        target_port = gateway_port if gateway_ok else ALICE_PORT
        existing = _tunnel()
        if existing is not None:
            url = existing.get("public_url")
            if not _addr_matches_port(existing, target_port):
                print("[ngrok] уже запущен на другой порт, общий шлюз:", gateway_port if gateway_ok else "нет")
            print("[ngrok] уже запущен:", url or "туннель есть, URL не получен")
            return

        if not shutil.which("ngrok"):
            print("[ngrok] не установлен — https://ngrok.com/download")
            return

        try:
            flags = 0
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                flags = subprocess.CREATE_NO_WINDOW
            subprocess.Popen(
                ["ngrok", "http", str(target_port)],
                creationflags=flags,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            print(
                "[ngrok] запускаю туннель на порт", target_port,
                "(общий шлюз)" if gateway_ok else "(только Джарвис)",
            )

            for _ in range(15):
                time.sleep(1)
                url = _get_public_url()
                if url:
                    print("[ngrok] публичный URL:", url)
                    print("[ngrok] → webhook для Алисы:", url + "/alice")
                    return
            print("[ngrok] не удалось получить URL за 15 сек")
        except Exception as e:
            print("[ngrok] ошибка:", e)

    threading.Thread(target=_launch, daemon=True).start()



def start_alice():
    _run_ngrok()
    print("[alice] http://%s:%s/alice" % (ALICE_HOST, ALICE_PORT))
    app.run(host=ALICE_HOST, port=ALICE_PORT, debug=False, use_reloader=False)


if __name__ == "__main__":
    start_alice()
