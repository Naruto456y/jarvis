"""Поддельный MCP-сервер для тестов клиента (stdio): ничего настоящего, только заглушки."""
from mcp.server.fastmcp import FastMCP

app = FastMCP("fake")


@app.tool()
def unread_summary(limit: int = 15) -> str:
    return "id=1 от fake@example.org тема Тест"


@app.tool()
def send_mail(to: str, subject: str, body: str) -> str:
    return f"sent:{to}"


@app.tool()
def boom() -> str:
    raise RuntimeError("сломалось")


if __name__ == "__main__":
    app.run("stdio")
