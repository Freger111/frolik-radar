"""
Ставит имя, описания и аватарку бота через Bot API:
setMyName, setMyDescription, setMyShortDescription, setMyProfilePhoto (API 9.4).

Запуск (BOT_TOKEN берётся из окружения или .env):
    python3 setup_profile.py
Если какой-то метод недоступен в твоём клиенте Telegram — ставь вручную
через @BotFather: /setname, /setabouttext, /setdescription, /setuserpic.
"""
import asyncio
import json
import os
import sys

import aiohttp

NAME = "Frolik Radar"

ABOUT = "🛰 Охотник за никами: следит и мгновенно сообщает, когда ник освобождается. Лови!"

DESCRIPTION = """🛰 Frolik Radar — радар за никнеймами Telegram.
Добавь ник — бот следит за ним 24/7 и мгновенно пришлёт алерт, когда он освободится, со ссылкой для захвата в один тап.

🟢 Free: 3 слежки, проверка раз в 10 минут
⭐ Premium: 20 слежек и проверка каждую минуту — 100 ⭐ за 30 дней
🎁 +2 слежки за каждого друга
🔥 Лента «Освободились» и 🎲 генератор ников

🛟 Поддержка: @fr0Li"""

AVATAR_FILE = os.getenv("AVATAR_FILE", "assets/avatar_512.png")


def load_token():
    tok = os.getenv("BOT_TOKEN", "")
    if tok:
        return tok
    if os.path.exists(".env"):
        for line in open(".env", encoding="utf-8"):
            line = line.strip()
            if line.startswith("BOT_TOKEN=") and len(line) > 10:
                return line.split("=", 1)[1].strip()
    return ""


async def call_text(session: aiohttp.ClientSession, base: str, method: str, params: dict):
    async with session.post(f"{base}/{method}", data=json.dumps(params),
                            headers={"Content-Type": "application/json"}) as resp:
        try:
            payload = await resp.json()
        except Exception:
            payload = {"ok": False, "description": await resp.text()}
        return method, payload


async def call_photo(session: aiohttp.ClientSession, base: str, path: str):
    form = aiohttp.FormData()
    form.add_field("photo", open(path, "rb"), filename="avatar.png", content_type="image/png")
    async with session.post(f"{base}/setMyProfilePhoto", data=form) as resp:
        try:
            payload = await resp.json()
        except Exception:
            payload = {"ok": False, "description": await resp.text()}
        return "setMyProfilePhoto", payload


def resp_is_unsupported(payload: dict) -> bool:
    d = (payload.get("description") or "").lower()
    return "not found" in d or "method" in d


def botfather_alias(method: str) -> str:
    return {
        "setMyName": "setname",
        "setMyDescription": "setdescription",
        "setMyShortDescription": "setabouttext",
    }.get(method, method)


async def main():
    tok = load_token()
    if not tok:
        raise SystemExit("BOT_TOKEN не найден — задай его в окружении или в .env")
    base = f"https://api.telegram.org/bot{tok}"
    async with aiohttp.ClientSession() as session:
        for method, params in [
            ("setMyName", {"name": NAME}),
            ("setMyDescription", {"description": DESCRIPTION}),
            ("setMyShortDescription", {"short_description": ABOUT}),
        ]:
            m, payload = await call_text(session, base, method, params)
            status = "✅" if payload.get("ok") else "⚠️"
            print(f"{status} {m}: {payload.get('description') or 'ok'}")
            if not payload.get("ok") and resp_is_unsupported(payload):
                print(f"   → метод недоступен, ставь через @BotFather: /{botfather_alias(m)}")
        if os.path.exists(AVATAR_FILE):
            m, payload = await call_photo(session, base, AVATAR_FILE)
            status = "✅" if payload.get("ok") else "⚠️"
            print(f"{status} {m}: {payload.get('description') or 'ok'}")
            if not payload.get("ok") and resp_is_unsupported(payload):
                print("   → метод недоступен, поставь аватарку вручную: @BotFather → /setuserpic → assets/avatar_512.png")
        else:
            print(f"⚠️ аватар не найден: {AVATAR_FILE}")


def selftest():
    assert len(NAME) <= 64, len(NAME)
    assert len(ABOUT) <= 120, len(ABOUT)
    assert len(DESCRIPTION) <= 512, len(DESCRIPTION)
    print("setup_profile selftest OK "
          f"(name={len(NAME)}, about={len(ABOUT)}/120, description={len(DESCRIPTION)}/512)")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        selftest()
    else:
        asyncio.run(main())
