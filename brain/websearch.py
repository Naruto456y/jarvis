"""
Поиск в интернете для мозга: ddgs (регион ru-ru) + текст 1-2 страниц, запасной путь - Википедия.
Страницы только http/https и только публичные адреса: localhost и частные сети запрещены.
Результат кэшируется на 10 минут. Всё, что отсюда вернулось, - недоверенный текст.
"""

import ipaddress
import re
import socket
import time
from urllib.parse import urlparse

CACHE_SEC = 600
PAGE_TIMEOUT = 5
PAGE_MAX_BYTES = 600_000
PAGE_MAX_CHARS = 1800
RESULTS = 5
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
_cache = {}


def is_public_url(url: str) -> bool:
    """Только http/https и только публичные адреса (защита от «открой http://localhost/...»)."""
    try:
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            return False
        host = u.hostname
        infos = socket.getaddrinfo(host, u.port or (443 if u.scheme == "https" else 80),
                                   proto=socket.IPPROTO_TCP)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                return False
        return bool(infos)
    except Exception:
        return False


def _ddgs_search(query: str) -> list:
    from ddgs import DDGS
    return list(DDGS().text(query, region="ru-ru", max_results=RESULTS))


def _fetch(url: str) -> str:
    """Текст страницы (httpx + BeautifulSoup) в рамках лимитов. Пусто - не вышло."""
    if not is_public_url(url):
        return ""
    import httpx
    with httpx.stream("GET", url, headers=_UA, timeout=PAGE_TIMEOUT, follow_redirects=False) as r:
        if r.status_code in (301, 302, 303, 307, 308):
            target = r.headers.get("location", "")
            if not target.startswith("http") or not is_public_url(target):
                return ""
            return _fetch_final(target)
        if r.status_code != 200:
            return ""
        raw = b""
        for chunk in r.iter_bytes():
            raw += chunk
            if len(raw) > PAGE_MAX_BYTES:
                break
    return _page_text(raw)


def _fetch_final(url: str) -> str:
    """Один переход по редиректу (дальше не идём): адрес уже проверен на публичность."""
    import httpx
    with httpx.stream("GET", url, headers=_UA, timeout=PAGE_TIMEOUT, follow_redirects=False) as r:
        if r.status_code != 200:
            return ""
        raw = b""
        for chunk in r.iter_bytes():
            raw += chunk
            if len(raw) > PAGE_MAX_BYTES:
                break
    return _page_text(raw)


def _page_text(raw: bytes) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        tag.decompose()
    text = " ".join((soup.find("article") or soup.find("main") or soup.body or soup).get_text(" ").split())
    return text[:PAGE_MAX_CHARS]


def _wikipedia(query: str) -> list:
    """Запасной путь: поиск и краткое содержание статьи в русской Википедии."""
    import requests
    r = requests.get("https://ru.wikipedia.org/w/api.php", timeout=6, headers=_UA, params={
        "action": "query", "format": "json", "generator": "search", "gsrsearch": query,
        "gsrlimit": 2, "prop": "extracts", "exintro": 1, "explaintext": 1, "exsentences": 4})
    pages = (r.json().get("query") or {}).get("pages") or {}
    return [{"title": p.get("title", ""), "href": "https://ru.wikipedia.org/wiki/"
             + p.get("title", "").replace(" ", "_"), "body": p.get("extract", "")}
            for p in sorted(pages.values(), key=lambda p: p.get("index", 0))]


def search(query: str, pages: int = 2) -> str:
    """-> текст для модели: «1. Заголовок: фрагмент» + текст первых страниц. Пусто - ничего не нашли."""
    query = " ".join(query.split())[:200]
    if not query:
        return ""
    hit = _cache.get(query)
    if hit and time.time() - hit[0] < CACHE_SEC:
        return hit[1]
    results = []
    try:
        results = _ddgs_search(query)
    except Exception as e:
        print(f"[websearch] ddgs: {type(e).__name__}")
    if not results:
        try:
            results = _wikipedia(query)
        except Exception as e:
            print(f"[websearch] wikipedia: {type(e).__name__}")
    lines = []
    for i, r in enumerate(results[:RESULTS], 1):
        lines.append(f"{i}. {r.get('title', '')}: {(r.get('body') or '')[:300]}")
    taken = 0
    for r in results[:3]:
        if taken >= pages:
            break
        url = r.get("href") or r.get("url") or ""
        try:
            text = _fetch(url)
        except Exception:
            text = ""
        if text:
            lines.append(f"Страница {urlparse(url).hostname}: {text}")
            taken += 1
    out = "\n".join(lines)
    if out:
        _cache[query] = (time.time(), out)
    return out
