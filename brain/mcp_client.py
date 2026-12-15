"""
Клиент MCP для мозга: TickTick, почта Mail.ru, Telegram, WhatsApp.

Официальный пакет `mcp<2`, свой поток с asyncio. Подключение ленивое (при первом вызове),
при обрыве переподключается, на любой вызов таймаут MCP_TIMEOUT. Нет пакета или сервера -
Джарвис работает дальше и говорит, что именно недоступно (исключения с готовым текстом).

Список серверов и разрешённых инструментов - mcp_servers.json (без секретов): чего нет
в списках "read" и "write", вызвать нельзя. Токен TickTick - в keyring (вход: tools/mcp_login.py).
"""

import asyncio
import json
import threading
from contextlib import AsyncExitStack
from pathlib import Path

import config

KEYRING_SERVICE = "jarvis-mcp"
TITLES = {"ticktick": "TickTick", "mailru": "почта", "telegram": "Телеграм", "whatsapp": "Вотсап", "max": "Макс"}


class McpError(RuntimeError):
    """Сообщение можно произнести вслух как есть."""


class McpUnavailable(McpError):
    pass


class McpAuthRequired(McpError):
    pass


def title(server: str) -> str:
    return TITLES.get(server, server)


def load_config(path=None) -> dict:
    try:
        data = json.loads(Path(path or config.MCP_SERVERS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data.get("servers", {})


def save_config(servers: dict, path=None):
    """Записать список серверов целиком (секретов в нём нет)."""
    target = Path(path or config.MCP_SERVERS_FILE)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"servers": servers}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    hub._servers = None                     # перечитать при следующем обращении


def set_enabled(server: str, on: bool, path=None) -> bool:
    servers = load_config(path)
    if server not in servers:
        return False
    if on:
        servers[server].pop("enabled", None)
    else:
        servers[server]["enabled"] = False
        hub.drop(server)
    save_config(servers, path)
    return True


def add_server(name: str, command: str, args: str = "", path=None) -> str:
    """Новый stdio-сервер. -> "" или текст ошибки. Инструментов он пока не разрешает: read/write пустые."""
    import re
    import shlex
    name = (name or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{1,32}", name):
        return "Имя: латиница, цифры, - и _, до 32 знаков"
    if not (command or "").strip():
        return "Нужна команда запуска"
    servers = load_config(path)
    if name in servers:
        return "Сервер с таким именем уже есть"
    try:
        arg_list = shlex.split(args or "", posix=False)
    except ValueError:
        return "Аргументы не разобрать: проверь кавычки"
    servers[name] = {"command": command.strip(), "args": arg_list, "read": [], "write": []}
    save_config(servers, path)
    return ""


def status_of(server: str) -> dict:
    """Состояние для окна: подключается по-настоящему (list_tools), поэтому вызывать из потока."""
    cfg = hub.servers.get(server) or {}
    row = {"name": server, "title": title(server), "enabled": cfg.get("enabled", True) is not False,
           "state": "off", "tools": 0, "error": ""}
    if not row["enabled"]:
        return row
    try:
        row["tools"] = len(hub.list_tools(server))
        row["state"] = "ok"
    except McpError as e:
        row["state"], row["error"] = "error", str(e)[:120]
    return row


# ---------- токены в keyring ----------
class KeyringStorage:
    """TokenStorage для OAuthClientProvider: токены и данные клиента лежат в keyring."""

    def __init__(self, server: str):
        self.server = server

    def _get(self, kind):
        import keyring
        return keyring.get_password(KEYRING_SERVICE, f"{self.server}:{kind}")

    def _set(self, kind, value):
        import keyring
        keyring.set_password(KEYRING_SERVICE, f"{self.server}:{kind}", value)

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        raw = self._get("tokens")
        return OAuthToken.model_validate_json(raw) if raw else None

    async def set_tokens(self, tokens):
        self._set("tokens", tokens.model_dump_json())

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        raw = self._get("client")
        return OAuthClientInformationFull.model_validate_json(raw) if raw else None

    async def set_client_info(self, info):
        self._set("client", info.model_dump_json())


def has_login(server: str) -> bool:
    try:
        import keyring
        return bool(keyring.get_password(KEYRING_SERVICE, f"{server}:tokens"))
    except Exception:
        return False


async def _no_interactive_login(*_a, **_k):
    raise McpAuthRequired("нужно войти в TickTick заново: запусти tools/mcp_login.py ticktick")


# ---------- соединение ----------
class _Conn:
    def __init__(self, name, cfg):
        self.name, self.cfg = name, cfg
        self.session = None
        self.error = None
        self.ready = asyncio.Event()
        self.stop = asyncio.Event()
        self.task = None


class McpHub:
    def __init__(self, servers=None):
        self._servers = servers
        self._loop = None
        self._conns = {}
        self._start_lock = threading.Lock()

    # --- настройки ---
    @property
    def servers(self) -> dict:
        if self._servers is None:
            self._servers = load_config()
        return self._servers

    def known(self, server: str) -> bool:
        return server in self.servers

    def allowed(self, server: str, tool: str) -> bool:
        cfg = self.servers.get(server) or {}
        return tool in cfg.get("read", []) or tool in cfg.get("write", [])

    def is_write(self, server: str, tool: str) -> bool:
        return tool in (self.servers.get(server) or {}).get("write", [])

    # --- поток с asyncio ---
    def _ensure_loop(self):
        with self._start_lock:
            if self._loop is None:
                loop = asyncio.new_event_loop()
                threading.Thread(target=loop.run_forever, daemon=True, name="mcp-loop").start()
                self._loop = loop
        return self._loop

    def _run(self, coro, timeout):
        fut = asyncio.run_coroutine_threadsafe(coro, self._ensure_loop())
        try:
            return fut.result(timeout)
        except TimeoutError:
            fut.cancel()
            raise McpError("сервер не ответил вовремя") from None
        except McpError:
            raise
        except Exception as e:
            raise McpError(f"{type(e).__name__}") from e

    # --- транспорт ---
    async def _open(self, stack: AsyncExitStack, name: str, cfg: dict):
        try:
            from mcp import ClientSession
        except ImportError:
            raise McpUnavailable("нет пакета mcp, поставь: pip install \"mcp<2\"") from None
        if "command" in cfg:
            from mcp import StdioServerParameters
            from mcp.client.stdio import stdio_client
            cmd = str(Path(cfg["command"]).expanduser())
            cwd = str(Path(cfg["cwd"]).expanduser()) if cfg.get("cwd") else None
            if not Path(cmd).exists():
                raise McpUnavailable(f"сервер {title(name)} не установлен")
            read, write = await stack.enter_async_context(stdio_client(
                StdioServerParameters(command=cmd, args=cfg.get("args", []), cwd=cwd,
                                      env=cfg.get("env"))))
        else:
            from mcp.client.streamable_http import streamablehttp_client
            auth = None
            if cfg.get("auth") == "oauth":
                if not has_login(name):
                    raise McpAuthRequired(f"{title(name)}: нужно войти, запусти tools/mcp_login.py {name}")
                from mcp.client.auth import OAuthClientProvider
                from mcp.shared.auth import OAuthClientMetadata
                meta = OAuthClientMetadata(client_name="Jarvis", redirect_uris=["http://localhost:8917/callback"],
                                           grant_types=["authorization_code"], response_types=["code"],
                                           scope=cfg.get("scope"), token_endpoint_auth_method="none")
                auth = OAuthClientProvider(cfg["url"], meta, KeyringStorage(name),
                                           redirect_handler=_no_interactive_login,
                                           callback_handler=_no_interactive_login)
            read, write, _ = await stack.enter_async_context(
                streamablehttp_client(cfg["url"], timeout=config.MCP_TIMEOUT, auth=auth))
        session = await stack.enter_async_context(ClientSession(read, write))
        await asyncio.wait_for(session.initialize(), config.MCP_TIMEOUT)
        return session

    async def _hold(self, conn: _Conn):
        """Одна задача держит соединение открытым, пока не позовут stop."""
        try:
            async with AsyncExitStack() as stack:
                conn.session = await self._open(stack, conn.name, conn.cfg)
                conn.ready.set()
                await conn.stop.wait()
        except BaseException as e:             # noqa: BLE001 - причина нужна вызывающему
            conn.error = e if isinstance(e, McpError) else McpError(
                f"{title(conn.name)} недоступен ({type(e).__name__})")
        finally:
            conn.session = None
            conn.ready.set()

    async def _connect(self, name: str) -> _Conn:
        conn = self._conns.get(name)
        if conn is not None and conn.session is not None:
            return conn
        cfg = self.servers.get(name)
        if not cfg:
            raise McpUnavailable(f"сервер {name} не настроен")
        if cfg.get("enabled", True) is False:
            raise McpUnavailable(f"сервер {title(name)} выключен")
        conn = _Conn(name, cfg)
        self._conns[name] = conn
        conn.task = asyncio.ensure_future(self._hold(conn))
        await asyncio.wait_for(conn.ready.wait(), config.MCP_TIMEOUT)
        if conn.session is None:
            self._conns.pop(name, None)
            raise conn.error or McpError(f"{title(name)} недоступен")
        return conn

    async def _list(self, name):
        conn = await self._connect(name)
        res = await asyncio.wait_for(conn.session.list_tools(), config.MCP_TIMEOUT)
        return [t.name for t in res.tools]

    async def _call(self, name, tool, args, timeout):
        for attempt in (1, 2):                  # обрыв соединения - один раз переподключаемся
            conn = await self._connect(name)
            try:
                res = await asyncio.wait_for(conn.session.call_tool(tool, args), timeout)
                break
            except (McpError, asyncio.TimeoutError):
                raise
            except Exception:
                conn.stop.set()
                self._conns.pop(name, None)
                if attempt == 2:
                    raise McpError(f"{title(name)} недоступен") from None
        text = "\n".join(getattr(c, "text", "") for c in res.content if getattr(c, "text", None))
        if res.isError:
            raise McpError(f"{title(name)}: {text[:150] or 'ошибка инструмента'}")
        return text

    # --- публичное ---
    def list_tools(self, server: str) -> list:
        return self._run(self._list(server), config.MCP_TIMEOUT + 5)

    def call(self, server: str, tool: str, args: dict = None, timeout: float = None) -> str:
        """Вызвать инструмент -> текст. Только из списка разрешённых в mcp_servers.json."""
        if not self.allowed(server, tool):
            raise McpError(f"инструмент {tool} не разрешён")
        wait = timeout or config.MCP_TIMEOUT
        return self._run(self._call(server, tool, args or {}, wait), wait + 8)

    def available(self, server: str) -> bool:
        """Можно ли пробовать звать сервер (настроен, есть пакет, для OAuth есть вход)."""
        cfg = self.servers.get(server)
        if not cfg or cfg.get("enabled", True) is False:
            return False
        try:
            import mcp  # noqa: F401
        except ImportError:
            return False
        return has_login(server) if cfg.get("auth") == "oauth" else True

    def drop(self, server: str):
        """Закрыть соединение с одним сервером (его выключили)."""
        conn = self._conns.pop(server, None)
        if conn:
            conn.stop.set()

    def close(self):
        for conn in list(self._conns.values()):
            conn.stop.set()
        self._conns.clear()


hub = McpHub()
