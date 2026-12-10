"""
Определение занятости username через публичную страницу t.me/<ник>.

Стратегия v0.2.5 — самокалибрующийся детект:
1. При первом вызове бот один раз получает эталонную страницу для заведомо
   свободного ника (случайный 18-символьный: не существует и не зарезервирован).
2. Проверяемый ник сравнивается с эталоном по вектору маркеров
   (наличие кнопок, заголовков, описаний, og:image) и по признаку
   заголовка-заглушки "Telegram: Contact @<ник>".
3. Вектор совпал → свободен. У реального аккаунта всегда есть контент,
   которого нет у заглушки (имя, подписчики, описание) → вектор строже → занят.
4. Если эталон получить не удалось — работает прежняя эвристика (fallback).

Ограничения среды разработки: песочница не имеет доступа к t.me, поэтому
точный эталон формируется на стороне пользователя (VPS/BotHost) при первом
проверочном цикле. Диагностика: /debug <ник> в боте.
"""
import os
import re

import aiohttp

_UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}

USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")

TITLE_CONTACT = "Telegram: Contact @"

# маркеры, которые отличают реальный контент от пустой заглушки
MARKERS = (
    "tgme_page_action",
    "tgme_page_extra",
    "tgme_page_title",
    "tgme_page_description",
    'property="og:description"',
    'property="og:image"',
)


def juicy(name: str) -> bool:
    """«Сочный» ник: короткий, без цифр и подчёркиваний — заслуживает пометки 🔥."""
    return len(name) <= 6 and not any(ch.isdigit() for ch in name) and "_" not in name


def valid_username(name: str) -> bool:
    return bool(USERNAME_RE.match(name))


def _vec(html: str, name: str) -> tuple:
    return tuple(m in html for m in MARKERS) + (f"{TITLE_CONTACT}@{name}" in html,)


def _legacy_classify(html: str) -> str:
    """Прежняя эвристика — fallback, если эталон получить не удалось."""
    if "tgme_page_action" in html or "tgme_page_extra" in html:
        return "taken"
    m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
    title = m.group(1) if m else ""
    if title.startswith("Telegram: Contact @"):
        return "free"
    if "tgme_page_title" in html:
        return "taken"
    return "unknown"


def _classify_pair(html: str, ref_html: str, name: str, ref_name: str) -> str:
    tv, rv = _vec(html, name), _vec(ref_html, ref_name)
    if tv == rv:
        return "free"
    if all(r <= t for r, t in zip(rv, tv)):
        return "taken"
    return _legacy_classify(html)


_REF = None  # (ref_name, ref_html), кэш на процесс


async def _reference(session: aiohttp.ClientSession):
    global _REF
    if _REF is not None:
        return _REF
    for _ in range(3):
        ref_name = "fr" + os.urandom(8).hex()
        try:
            async with session.get(
                f"https://t.me/{ref_name}",
                timeout=aiohttp.ClientTimeout(total=15),
                headers=_UA,
            ) as resp:
                if resp.status == 200:
                    html = await resp.text(errors="ignore")
                    _REF = (ref_name, html)
                    return _REF
        except Exception:
            return None
    return None


async def _fetch(session: aiohttp.ClientSession, name: str):
    try:
        async with session.get(
            f"https://t.me/{name}",
            timeout=aiohttp.ClientTimeout(total=15),
            headers=_UA,
        ) as resp:
            if resp.status != 200:
                return None
            return await resp.text(errors="ignore")
    except Exception:
        return None


async def check_username(session: aiohttp.ClientSession, name: str) -> str:
    html = await _fetch(session, name)
    if html is None:
        return "unknown"
    ref = await _reference(session)
    if ref is None:
        return _legacy_classify(html)
    return _classify_pair(html, ref[1], name, ref[0])


async def debug_info(session: aiohttp.ClientSession, name: str) -> dict:
    """Диагностика классификации: что именно радар видит на странице t.me."""
    html = await _fetch(session, name)
    if html is None:
        return {"http": None, "status": "unknown"}
    ref = await _reference(session)
    m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
    md = re.search(r'<meta property="og:description" content="([^"]*)"', html)
    info = {
        "http": 200,
        "og_title": m.group(1) if m else None,
        "og_description": (md.group(1) or "")[:120] if md else None,
        "html_bytes": len(html),
    }
    if ref is None:
        info["status"] = _legacy_classify(html)
        info["ref"] = "нет эталона (fallback legacy)"
    else:
        info["status"] = _classify_pair(html, ref[1], name, ref[0])
        info["ref"] = ref[0]
        info["vec_target"] = _vec(html, name)
        info["vec_ref"] = _vec(ref[1], ref[0])
    return info
