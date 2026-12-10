import asyncio
import logging
import time

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from aiogram.enums import ParseMode

import checker
import config
import database
import watcher

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("data/bot.log", encoding="utf-8")],
)
log = logging.getLogger("bot")

db = database.Database(config.DB_PATH)

WELCOME = (
    f"🛰 <b>{config.BOT_NAME}</b>\n"
    f"{config.TAGLINE}\n\n"
    "Добавь ник, за которым охотишься, — радар следит за ним 24/7 и "
    "мгновенно пишет, когда ник освобождается."
)

HELP_TEXT = (
    f"<b>{config.BOT_NAME} — как это работает</b>\n\n"
    "1. Добавляешь ник (или несколько)\n"
    "2. Радар проверяет его по расписанию\n"
    "3. Как только ник освобождается — мгновенный алерт с ссылкой "
    "t.me/setusername?domain=ник\n\n"
    f"• Free: до {config.FREE_WATCHES} слежек, проверка каждые ~{config.FREE_INTERVAL // 60} мин\n"
    f"• Premium ({config.PREMIUM_PRICE_STARS} ⭐ / {config.PREMIUM_DAYS} дн): до {config.PREMIUM_WATCHES} слежек, "
    f"проверка каждые ~{config.PREMIUM_INTERVAL // 60} мин, кнопка «Проверить сейчас»\n\n"
    "⚠️ Захват ника всегда твой: жми ссылку из алерта и устанавливай ник — "
    "счёт идёт на секунды."
)


# ---------- клавиатуры ----------
def main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👁 Мои слежки", callback_data="list")],
        [InlineKeyboardButton(text="➕ Добавить ник", callback_data="add")],
        [InlineKeyboardButton(text="⭐ Premium", callback_data="subscribe")],
        [InlineKeyboardButton(text="ℹ️ Как это работает", callback_data="how")],
    ])


def watch_kb(username: str, is_premium: bool) -> InlineKeyboardMarkup:
    rows = []
    if is_premium:
        rows.append([InlineKeyboardButton(text="🔄 Проверить сейчас", callback_data=f"check:{username}")])
    rows.append([InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del:{username}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


STATUS_EMOJI = {"free": "🟢", "taken": "🔴", "unknown": "⚪️"}


# ---------- FSM ----------
class Add(StatesGroup):
    waiting_username = State()


# ---------- хендлеры ----------
async def cmd_start(message: Message):
    db.ensure_user(message.from_user.id, message.from_user.username)
    await message.answer(WELCOME)


async def cb_how(cb: CallbackQuery):
    await cb.message.answer(HELP_TEXT, disable_web_page_preview=True)
    await cb.answer()


async def cb_add(cb: CallbackQuery, state: FSMContext):
    limit = config.PREMIUM_WATCHES if db.is_premium(cb.from_user.id) else config.FREE_WATCHES
    if db.count_watches(cb.from_user.id) >= limit:
        await cb.message.answer(f"Лимит слежек: {limit}. Расширить — ⭐ Premium.")
        await cb.answer()
        return
    await state.set_state(Add.waiting_username)
    await cb.message.answer("Пришли ник, за которым следить (без @):")
    await cb.answer()


async def on_username(message: Message, state: FSMContext):
    name = (message.text or "").strip().lstrip("@").lower()
    if not checker.valid_username(name):
        await message.answer(
            "Не похоже на Telegram-username: 5–32 символа, латиница/цифры/_, "
            "начинается с буквы. Попробуй ещё или /cancel.")
        return
    ok = db.add_watch(message.from_user.id, name)
    if not ok:
        await message.answer("Радар уже следит за этим ником 👀")
    else:
        await message.answer(
            f"✅ Радар взял @{name} на прицел. Как только ник освободится — сразу напишу.")
    await state.clear()


async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Ок.")


async def cb_list(cb: CallbackQuery):
    rows = db.list_watches(cb.from_user.id)
    if not rows:
        await cb.message.answer("Слежек пока нет. Добавь первую!")
        await cb.answer()
        return
    lines = ["<b>👁 Радар на прицеле</b>\n"]
    for w in rows:
        lines.append(f"{STATUS_EMOJI.get(w['status'], '⚪️')} @{w['username']}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"@{w['username']}", callback_data=f"info:{w['username']}")]
        for w in rows
    ] + [[InlineKeyboardButton(text="➕ Добавить ник", callback_data="add")]])
    await cb.message.answer("\n".join(lines), reply_markup=kb, disable_web_page_preview=True)
    await cb.answer()


async def cb_info(cb: CallbackQuery):
    name = cb.data.split(":", 1)[1]
    w = db.get_watch(cb.from_user.id, name)
    if not w:
        await cb.answer("Слежка не найдена", show_alert=True)
        return
    ts = time.strftime("%d.%m %H:%M", time.localtime(w["last_checked"])) if w["last_checked"] else "—"
    await cb.message.answer(
        f"@{w['username']}\nСтатус: {STATUS_EMOJI.get(w['status'], '⚪️')} {w['status']}\n"
        f"Последняя проверка: {ts}",
        reply_markup=watch_kb(w["username"], db.is_premium(cb.from_user.id)),
    )
    await cb.answer()


async def cb_del(cb: CallbackQuery):
    name = cb.data.split(":", 1)[1]
    db.remove_watch(cb.from_user.id, name)
    await cb.message.answer(f"🗑 @{name} — слежка снята с прицела.")
    await cb.answer()


async def cb_check(cb: CallbackQuery):
    if not db.is_premium(cb.from_user.id):
        await cb.answer("Мгновенная проверка — на Premium", show_alert=True)
        return
    name = cb.data.split(":", 1)[1]
    w = db.get_watch(cb.from_user.id, name)
    if not w:
        await cb.answer("Слежка не найдена", show_alert=True)
        return
    import aiohttp
    async with aiohttp.ClientSession() as session:
        status = await watcher.instant_check(session, db, w)
    emoji = STATUS_EMOJI.get(status, "⚪️")
    text = "Свободен" if status == "free" else ("Занят" if status == "taken" else "Не удалось проверить")
    if status == "free":
        text += f"\nХватай: t.me/setusername?domain={w['username']}"
    await cb.message.answer(f"{emoji} @{w['username']}: {text}", disable_web_page_preview=True)
    await cb.answer()


# ---------- Stars ----------
async def cb_subscribe(cb: CallbackQuery):
    if db.is_premium(cb.from_user.id):
        await cb.message.answer("Premium уже активен ⭐")
        await cb.answer()
        return
    await cb.message.answer_invoice(
        title=f"Frolik Radar Premium · {config.PREMIUM_DAYS} дней",
        description=(
            f"До {config.PREMIUM_WATCHES} слежек, проверка каждые "
            f"{config.PREMIUM_INTERVAL // 60} мин, кнопка «Проверить сейчас»"
        ),
        payload="premium30",
        currency="XTR",
        prices=[LabeledPrice(label="Premium", amount=config.PREMIUM_PRICE_STARS)],
    )
    await cb.answer()


async def pre_checkout(pre: PreCheckoutQuery):
    await pre.answer(ok=True)


async def on_paid(message: Message):
    until = db.set_premium(message.from_user.id, config.PREMIUM_DAYS)
    await message.answer(
        "⭐ Premium активирован! Спасибо за поддержку.\n"
        f"Действует до {time.strftime('%d.%m.%Y', time.localtime(until))}."
    )


async def cmd_stats(message: Message):
    if message.from_user.id != config.ADMIN_ID:
        return
    users, premium, watches = db.stats()
    await message.answer(
        f"📊 Frolik Radar\nПользователей: {users}\nPremium: {premium}\nСлежек всего: {watches}")


# ---------- самотест ----------
def selftest():
    assert checker.valid_username("abcde") and checker.valid_username("Nick_1")
    assert not checker.valid_username("abcd") and not checker.valid_username("1abc")
    assert not checker.valid_username("a b")
    free_stub = '<html><head><meta property="og:title" content="Telegram: Contact @abcd"/></head></html>'
    taken_stub = '<html><a class="tgme_page_action" href="tg://resolve?domain=telegram">SEND MESSAGE</a></html>'
    assert checker._classify(free_stub) == "free"
    assert checker._classify(taken_stub) == "taken"
    assert checker._classify("<html>пусто</html>") == "unknown"
    d = database.Database(":memory:")
    d.ensure_user(1)
    assert d.add_watch(1, "foobar") is True
    assert d.add_watch(1, "foobar") is False
    assert d.count_watches(1) == 1
    d.set_premium(1, 30)
    assert d.is_premium(1) is True
    due = d.due_watches(10)
    assert len(due) == 1 and due[0]["username"] == "foobar"
    assert config.BOT_NAME == "Frolik Radar"
    print("selftest OK (Frolik Radar)")


def main():
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан — заполни .env (см. README)")
    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())

    dp.message(CommandStart())(cmd_start)
    dp.message(Command("cancel"))(cmd_cancel)
    dp.message(Command("stats"))(cmd_stats)
    dp.callback_query(F.data == "how")(cb_how)
    dp.callback_query(F.data == "add")(cb_add)
    dp.callback_query(F.data == "list")(cb_list)
    dp.callback_query(F.data.startswith("info:"))(cb_info)
    dp.callback_query(F.data.startswith("del:"))(cb_del)
    dp.callback_query(F.data.startswith("check:"))(cb_check)
    dp.callback_query(F.data == "subscribe")(cb_subscribe)
    dp.pre_checkout_query()(pre_checkout)
    dp.message(F.successful_payment)(on_paid)
    dp.message(Add.waiting_username)(on_username)

    async def on_startup():
        asyncio.create_task(watcher.watcher_loop(bot, db))
        log.info("watcher started")
        if config.ADMIN_ID:
            try:
                await bot.send_message(config.ADMIN_ID, f"🛰 {config.BOT_NAME} запущен ✅")
            except Exception:
                pass

    dp.startup.register(on_startup)
    log.info("bot starting")
    asyncio.run(dp.start_polling(bot))


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        selftest()
    else:
        main()
