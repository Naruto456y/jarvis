"""Проверка MCP-серверов: python tools/mcp_check.py
Таблица: сервер, подключён ли, сколько инструментов, сколько из них разрешено. Содержимое не читает."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brain.mcp_client import McpAuthRequired, hub  # noqa: E402


def main():
    print(f"{'сервер':<10} {'подключён':<10} {'инструментов':<13} {'разрешено':<10} примечание")
    for name in hub.servers:
        cfg = hub.servers[name]
        allowed = len(cfg.get("read", [])) + len(cfg.get("write", []))
        try:
            tools = hub.list_tools(name)
            missing = [t for t in cfg.get("read", []) + cfg.get("write", []) if t not in tools]
            note = f"нет на сервере: {', '.join(missing)}" if missing else ""
            print(f"{name:<10} {'да':<10} {len(tools):<13} {allowed:<10} {note}")
        except McpAuthRequired:
            print(f"{name:<10} {'нет':<10} {'-':<13} {allowed:<10} нужен вход: python tools/mcp_login.py {name}")
        except Exception as e:
            print(f"{name:<10} {'нет':<10} {'-':<13} {allowed:<10} {e}")
    hub.close()


if __name__ == "__main__":
    main()
