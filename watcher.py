import asyncio
import logging

import aiohttp

import config

log = logging.getLogger("watcher")

async def _notify(bot, db, user_id: int, name: str):
    """Алерт об освобождении: с 🔥 для сочных ников, пропускает «тишину»."""
    if db.get_muted(user_id):
        return
    import checker
    head = ("🔥 <b>Сочный ник освободился!</b>" if checker.juicy(name)
            else "🛰 <b>Frolik Radar: ник освободился!</b>")
    text = (
        f"{head}\n"
        f"<code>@{name}</code> сейчас свободен.\n\n"
        "🟢 Скопируй ник кнопкой ниже и вставь в Настройки → Изменить профиль → Username.\n"
        "⚡️ На свежих мобильных клиентах сработает и «Быстрый переход».\n"
        "📸 Только забрал? Сделай карточку-хвастун: /card " + name + "\n\n"
        "Telegram может отдать ник другому в любую секунду — счёт идёт на секунды."
    )
    try:
        await bot.send_message(user_id, text, disable_web_page_preview=True)
    except Exception as e:
        log.warning("notify %s failed: %s", user_id, e)


async def watcher_loop(bot, db):
    import checker
    while True:
        try:
            watches = db.due_watches(config.CHECKS_PER_CYCLE)
            if watches:
                async with aiohttp.ClientSession() as session:
                    for w in watches:
                        status = await checker.check_username(session, w["username"])
                        prev = w["status"]
                        db.set_watch_state(w["id"], status)
                        if status == "free" and prev == "taken":
                            db.add_event(w["username"])
                            await _notify(bot, db, w["user_id"], w["username"])
                        await asyncio.sleep(config.POLITE_DELAY)
        except Exception:
            log.exception("watcher cycle failed")
        await asyncio.sleep(config.CYCLE_SECONDS)


async def instant_check(session: aiohttp.ClientSession, db, watch) -> str:
    import checker
    status = await checker.check_username(session, watch["username"])
    db.set_watch_state(watch["id"], status)
    return status
