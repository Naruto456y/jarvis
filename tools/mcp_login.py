"""Вход в MCP-сервер по OAuth (PKCE): python tools/mcp_login.py ticktick

Открывает браузер на странице входа сервера, ловит ответ на localhost:8917 и кладёт токены в keyring
(сервис jarvis-mcp). Логин и пароль вводит ТОЛЬКО пользователь на сайте сервиса - Джарвис их не видит.
"""
import asyncio
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain import mcp_client  # noqa: E402

PORT = 8917
WAIT_SEC = 300


class _Callback(BaseHTTPRequestHandler):
    result: dict = {}

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        _Callback.result = {"code": (q.get("code") or [""])[0], "state": (q.get("state") or [None])[0]}
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<h3>Готово, можно закрыть вкладку.</h3>".encode("utf-8"))

    def log_message(self, *a):
        pass


async def login(name: str) -> int:
    cfg = mcp_client.load_config().get(name)
    if not cfg or cfg.get("auth") != "oauth":
        print(f"Сервер «{name}» не требует входа или не найден в mcp_servers.json.")
        return 1
    from mcp import ClientSession
    from mcp.client.auth import OAuthClientProvider
    from mcp.client.streamable_http import streamablehttp_client
    from mcp.shared.auth import OAuthClientMetadata

    server = HTTPServer(("127.0.0.1", PORT), _Callback)
    Thread(target=server.serve_forever, daemon=True).start()

    async def redirect(url: str):
        print("Открываю браузер для входа. Если не открылся, перейди по ссылке:\n" + url)
        webbrowser.open(url)

    async def callback():
        for _ in range(WAIT_SEC * 2):
            if _Callback.result.get("code"):
                return _Callback.result["code"], _Callback.result["state"]
            await asyncio.sleep(0.5)
        raise TimeoutError("не дождался входа")

    meta = OAuthClientMetadata(client_name="Jarvis", redirect_uris=[f"http://localhost:{PORT}/callback"],
                               grant_types=["authorization_code", "refresh_token"],
                               response_types=["code"], scope=cfg.get("scope"),
                               token_endpoint_auth_method="none")
    auth = OAuthClientProvider(cfg["url"], meta, mcp_client.KeyringStorage(name), redirect, callback)
    try:
        async with streamablehttp_client(cfg["url"], auth=auth) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = await s.list_tools()
                print(f"Вход выполнен. Инструментов на сервере: {len(tools.tools)}. Токены в keyring.")
    finally:
        server.shutdown()
    return 0


def main():
    if len(sys.argv) != 2:
        print("Использование: python tools/mcp_login.py ticktick")
        return 2
    try:
        return asyncio.run(login(sys.argv[1]))
    except Exception as e:
        print(f"Не получилось войти: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
