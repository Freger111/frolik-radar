"""
Определение занятости username через публичную страницу t.me/<ник>.

ВАЖНО: классификация основана на типовом поведении страниц t.me.
Перед продом прогони калибровку с VPS (см. README, раздел «Калибровка») —
если разметка отличается, правится только _classify(), остальное не трогается.
"""
import re
import aiohttp

_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}

USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")


def valid_username(name: str) -> bool:
    return bool(USERNAME_RE.match(name))


def _classify(html: str) -> str:
    if "tgme_page_action" in html or "tgme_page_extra" in html:
        return "taken"
    m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
    title = m.group(1) if m else ""
    if title.startswith("Telegram: Contact @"):
        return "free"
    if "tgme_page_title" in html:
        return "taken"
    return "unknown"


async def check_username(session: aiohttp.ClientSession, name: str) -> str:
    url = f"https://t.me/{name}"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15), headers=_UA) as resp:
            if resp.status != 200:
                return "unknown"
            html = await resp.text(errors="ignore")
            return _classify(html)
    except Exception:
        return "unknown"


async def debug_info(session: aiohttp.ClientSession, name: str) -> dict:
    """Диагностика классификации: что именно радар видит на странице t.me."""
    url = f"https://t.me/{name}"
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=15), headers=_UA) as resp:
            if resp.status != 200:
                return {"http": resp.status, "status": "unknown"}
            html = await resp.text(errors="ignore")
            m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
            md = re.search(r'<meta property="og:description" content="([^"]*)"', html)
            return {
                "http": resp.status,
                "status": _classify(html),
                "og_title": m.group(1) if m else None,
                "og_description": (md.group(1) or "")[:120] if md else None,
                "has_action": "tgme_page_action" in html,
                "has_extra": "tgme_page_extra" in html,
                "has_page_title": "tgme_page_title" in html,
                "html_bytes": len(html),
            }
    except Exception as e:
        return {"error": type(e).__name__}
