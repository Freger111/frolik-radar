import asyncio
import json
import logging
import os
import random
import time

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    CopyTextButton,
    FSInputFile,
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
import sharecard
import watcher

os.makedirs("data", exist_ok=True)  # для bot.log и БД
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("data/bot.log", encoding="utf-8")],
)
log = logging.getLogger("bot")

db = database.Database(config.DB_PATH)
SUPPORT_URL = f"https://t.me/{config.SUPPORT_USERNAME}"

CLAIM_HOWTO = "Забрать ник: копируй кнопкой ниже → Настройки → Изменить профиль → Username → вставь."

WELCOME = config.WELCOME

HELP_TEXT = (
    f"<b>{config.BOT_NAME} — как это работает</b> 🛰\n\n"
    "1️⃣ Добавляешь ник (или несколько)\n"
    "2️⃣ Радар проверяет его по расписанию\n"
    "3️⃣ Как только ник освобождается — мгновенный алерт с ссылкой "
    "t.me/setusername?domain=ник\n\n"
    f"🟢 <b>Free</b> — до {config.FREE_WATCHES} слежек"
    f" (+{config.REF_BONUS_PER_FRIEND} за каждого друга), проверка раз в "
    f"~{config.FREE_INTERVAL // 60} мин\n"
    f"⭐ <b>Premium</b> — {config.PREMIUM_PRICE_STARS} ⭐ / {config.PREMIUM_DAYS} дн: до "
    f"{config.PREMIUM_WATCHES} слежек, проверка каждые ~{config.PREMIUM_INTERVAL // 60} мин, "
    "кнопка «Проверить сейчас»\n\n"
    "🔥 В разделе «Освободились» — ники, за которыми следил кто-то из "
    "пользователей и которые только что стали свободны.\n"
    f"🛟 Поддержка: @{config.SUPPORT_USERNAME}\n\n"
    "⚠️ Захват ника всегда твой: жми ссылку из алерта и устанавливай ник — "
    "счёт идёт на секунды."
)

PREMIUM_TEXT = (
    "⭐ <b>Frolik Radar Premium</b>\n\n"
    f"💎 До {config.PREMIUM_WATCHES} слежек одновременно\n"
    f"⚡️ Проверка каждые ~{config.PREMIUM_INTERVAL // 60} мин\n"
    "🔄 Кнопка «Проверить сейчас» на любой слежке\n"
    "🚀 Приоритет в очереди проверок\n\n"
    f"Цена: {config.PREMIUM_PRICE_STARS} ⭐ за {config.PREMIUM_DAYS} дней."
)


# ---------- клавиатуры ----------
def main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            btn("👁 Слежки", "primary", callback_data="list"),
            btn("➕ Добавить ник", "success", callback_data="add"),
        ],
        [
            btn("🔥 Освободились", "primary", callback_data="recent"),
            btn("🎲 Генератор", "primary", callback_data="gen"),
        ],
        [
            btn("⭐ Топ-ники", "primary", callback_data="topnicks"),
        ],
        [
            btn("⭐ Premium", "success", callback_data="prem"),
            btn("🎁 Пригласить", "primary", callback_data="invite"),
        ],
        [
            btn("🛟 Поддержка", url=SUPPORT_URL),
            btn("ℹ️ Как работает", callback_data="how"),
        ],
    ])


def watch_kb(username: str, is_premium: bool) -> InlineKeyboardMarkup:
    rows = []
    if is_premium:
        rows.append([btn("🔄 Проверить сейчас", "primary", callback_data=f"check:{username}")])
    rows.append([
        btn("🟢 Копировать ник", "success", copy_text=CopyTextButton(text=f"@{username}")),
        btn("⚡️ Быстрый переход", url=f"https://t.me/setusername?domain={username}"),
    ])
    rows.append([btn("🗑 Удалить", "danger", callback_data=f"del:{username}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)



# ---------- кнопки со стилями (Bot API 9.4: primary/success/danger) ----------
_STYLE_OK = None


def _style_supported() -> bool:
    global _STYLE_OK
    if _STYLE_OK is None:
        try:
            InlineKeyboardButton(text="t", callback_data="c", style="primary")
            _STYLE_OK = True
        except Exception:
            _STYLE_OK = False
    return _STYLE_OK


def btn(text: str, style: str | None = None, **kw) -> InlineKeyboardButton:
    """Кнопка с опциональным цветом; на старых версиях aiogram стиль тихо отбрасывается."""
    if style and _style_supported():
        kw["style"] = style
    return InlineKeyboardButton(text=text, **kw)


STATUS_EMOJI = {"free": "🟢", "taken": "🔴", "unknown": "⚪️"}


# ---------- FSM ----------
class Add(StatesGroup):
    waiting_username = State()


# ---------- утилиты ----------
def watch_limit(user_id: int) -> int:
    if db.is_premium(user_id):
        return config.PREMIUM_WATCHES + config.REF_BONUS_PER_FRIEND * min(
            db.count_refs(user_id), config.REF_BONUS_CAP)
    return config.FREE_WATCHES + config.REF_BONUS_PER_FRIEND * min(
        db.count_refs(user_id), config.REF_BONUS_CAP)


GEN_PRE = ["boss", "neo", "dark", "ghost", "cyber", "fast", "lucky", "star",
           "prime", "hyper", "pixel", "moon", "sly", "echo", "vex"]
GEN_SUF = ["hunter", "wave", "core", "x", "ox", "flow", "nova", "byte",
           "storm", "zone", "prime", "q", "fox", "kit", "ray"]


def gen_names(n: int = 3):
    out = set()
    while len(out) < n:
        name = random.choice(GEN_PRE) + random.choice(GEN_SUF)
        if random.random() < 0.4:
            name += str(random.randint(2, 99))
        if checker.valid_username(name):
            out.add(name)
    return sorted(out)[:n]


# ---------- хендлеры ----------
async def cmd_start(message: Message, command: CommandObject | None = None):
    is_new = db.ensure_user(message.from_user.id, message.from_user.username)
    # рефералка: только для новых пользователей
    if is_new and command and command.args:
        raw = command.args.strip()
        if raw.startswith("ref") and raw[3:].isdigit():
            referrer = int(raw[3:])
            if referrer != message.from_user.id:
                db.set_referrer(message.from_user.id, referrer)
    banner = "assets/banner_1280.png"
    if os.path.exists(banner):
        try:
            await message.answer_photo(
                FSInputFile(banner),
                caption=WELCOME,
                reply_markup=main_kb(),
            )
            return
        except Exception:
            log.exception("banner send failed, fallback to text")
    await message.answer(WELCOME, reply_markup=main_kb())


async def cb_how(cb: CallbackQuery):
    await cb.message.answer(HELP_TEXT, disable_web_page_preview=True)
    await cb.answer()


async def cb_support(cb: CallbackQuery):
    await cb.message.answer(
        f"🛟 <b>Поддержка Frolik Radar</b>\n\n"
        f"Пиши напрямую: @{config.SUPPORT_USERNAME}\n"
        "Вопросы по оплате, баги, идеи — отвечаем быстро.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"💬 Написать @{config.SUPPORT_USERNAME}", url=SUPPORT_URL)],
        ]),
    )
    await cb.answer()


async def cb_premium(cb: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn(f"⭐ Оформить за {config.PREMIUM_PRICE_STARS} ⭐", "success", callback_data="subscribe")],
        [btn("🛟 Вопрос по оплате", url=SUPPORT_URL)],
    ])
    await cb.message.answer(PREMIUM_TEXT, reply_markup=kb)
    await cb.answer()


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
        "⭐ Premium активирован! Спасибо за поддержку. 🛰\n"
        f"Действует до {time.strftime('%d.%m.%Y', time.localtime(until))}."
    )


# ---------- слежки ----------
async def cb_add(cb: CallbackQuery, state: FSMContext):
    limit = watch_limit(cb.from_user.id)
    if db.count_watches(cb.from_user.id) >= limit:
        await cb.message.answer(
            f"🚧 Лимит слежек: {limit}.\n"
            "⭐ Premium — больше слежек и быстрее проверки.\n"
            f"🎁 Или пригласи друга: +{config.REF_BONUS_PER_FRIEND} слежки за каждого.")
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
            f"🎯 Радар взял <code>@{name}</code> на прицел. "
            "Как только ник освободится — сразу напишу.")
    await state.clear()


async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Ок.")


async def cmd_help(message: Message):
    await message.answer(HELP_TEXT, disable_web_page_preview=True)


async def fallback(message: Message, state: FSMContext):
    """Любое сообщение вне FSM — короткая подсказка, чтобы юзер не завис в воздухе."""
    await state.clear()
    await message.answer("🤔 Не понял это — используй меню 👇", reply_markup=main_kb())


async def cb_list(cb: CallbackQuery):
    rows = db.list_watches(cb.from_user.id)
    if not rows:
        await cb.message.answer(
            "Слежек пока нет. Добавь свою — или возьми сочный ник из топа:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [btn("⭐ Топ-ники", "primary", callback_data="topnicks")],
                [btn("➕ Добавить ник", "success", callback_data="add")],
            ]))
        await cb.answer()
        return
    lines = ["<b>👁 Радар на прицеле</b>\n"]
    for w in rows:
        lines.append(f"{STATUS_EMOJI.get(w['status'], '⚪️')} @{w['username']}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn(f"@{w['username']}", "primary", callback_data=f"info:{w['username']}")]
        for w in rows
    ] + [[btn("➕ Добавить ник", "success", callback_data="add")]])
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
        f"@{w['username']}\n"
        f"Статус: {STATUS_EMOJI.get(w['status'], '⚪️')} {w['status']}\n"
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
        await cb.answer("Мгновенная проверка — на Premium ⭐", show_alert=True)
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
    await cb.message.answer(f"{emoji} @{w['username']}: {text}\n\n{CLAIM_HOWTO}",
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                                [btn("🟢 Копировать ник", "success",
                                     copy_text=CopyTextButton(text=f"@{w['username']}")),
                                 btn("⚡️ Быстрый переход",
                                     url=f"https://t.me/setusername?domain={w['username']}")],
                                [btn("📸 Карточка-хвастун", "primary",
                                     callback_data=f"card:{w['username']}")],
                                [btn("🧬 Похожие", "primary",
                                     callback_data=f"sim:{w['username']}")],
                            ]) if status == "free" else None,
                            disable_web_page_preview=True)
    await cb.answer()


# ---------- лента освобождений ----------
async def cb_recent(cb: CallbackQuery):
    events = db.recent_events(hours=48, limit=8)
    if not events:
        await cb.message.answer(
            "🔥 Пока никто не поймал освобождение.\n"
            "Добавь слежку — твой ник может быть следующим!",
            reply_markup=main_kb())
        await cb.answer()
        return
    lines = ["<b>🔥 Освободились недавно</b>", CLAIM_HOWTO, ""]
    for e in events:
        ts = time.strftime("%d.%m %H:%M", time.localtime(e["freed_at"]))
        ju = "🔥 " if checker.juicy(e["username"]) else "🟢 "
        lines.append(f"{ju}@{e['username']} — {ts}")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn(f"🟢 Копировать @{e['username']}", "success",
             copy_text=CopyTextButton(text=f"@{e['username']}"))]
        for e in events
    ] + [[btn("👁 Следить за своим", "primary", callback_data="list")]])
    await cb.message.answer("\n".join(lines), reply_markup=kb, disable_web_page_preview=True)
    await cb.answer()


# ---------- генератор ----------
async def cb_gen(cb: CallbackQuery):
    """Генератор со слот-анимацией: барабан крутится, потом три варианта."""
    await cb.answer("🎰 Крутим барабан…")
    msg = await cb.message.answer("🎰 <b>Крутим барабан…</b>")
    for _ in range(3):
        tmp = gen_names(1)[0]
        try:
            await msg.edit_text(f"🎰 <code>@{tmp}</code>")
            await asyncio.sleep(0.45)
        except Exception:
            break
    names = gen_names(3)
    final = ("🎲 <b>Идеи ников</b>\n\n" + "\n".join(f"• @{n}" for n in names),
             InlineKeyboardMarkup(inline_keyboard=[
                [btn(f"🔎 Проверить @{n}", "primary", callback_data=f"chk:{n}")]
                for n in names
             ] + [[btn("🎲 Ещё варианты", "primary", callback_data="gen")]]))
    try:
        await msg.edit_text(final[0], reply_markup=final[1])
    except Exception:
        await cb.message.answer(final[0], reply_markup=final[1])


async def cb_checkgen(cb: CallbackQuery):
    name = cb.data.split(":", 1)[1]
    import aiohttp
    async with aiohttp.ClientSession() as session:
        status = await checker.check_username(session, name)
    if status == "free":
        await cb.message.answer(
            f"🟢 <code>@{name}</code> свободен!\n\n{CLAIM_HOWTO}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [btn("🟢 Копировать ник", "success",
                     copy_text=CopyTextButton(text=f"@{name}")),
                 btn("⚡️ Быстрый переход", url=f"https://t.me/setusername?domain={name}")],
                [btn("👁 Поставить на слежку", "primary", callback_data=f"track:{name}")],
                [btn("📸 Карточка-хвастун", "primary", callback_data=f"card:{name}")],
                [btn("🧬 Похожие", "primary", callback_data=f"sim:{name}")],
            ]),
            disable_web_page_preview=True)
    elif status == "taken":
        await cb.message.answer(
            f"🔴 @{name} уже занят. Похожие — одна кнопка:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [btn("🧬 Похожие ники", "primary", callback_data=f"sim:{name}")],
                [btn("🎲 Ещё варианты", "primary", callback_data="gen")],
            ]))
    else:
        await cb.message.answer(f"⚪️ @{name}: не удалось проверить, попробуй позже.")
    await cb.answer()


async def cb_track(cb: CallbackQuery):
    name = cb.data.split(":", 1)[1]
    limit = watch_limit(cb.from_user.id)
    if db.count_watches(cb.from_user.id) >= limit:
        await cb.message.answer(f"🚧 Лимит слежек: {limit}. ⭐ Premium или 🎁 пригласи друга.")
        await cb.answer()
        return
    if not db.add_watch(cb.from_user.id, name):
        await cb.message.answer("Радар уже следит за этим ником 👀")
        return
    await cb.message.answer(f"🎯 Радар взял <code>@{name}</code> на прицел.")
    await cb.answer()


# ---------- рефералка ----------
async def cb_invite(cb: CallbackQuery):
    me = await cb.bot.me()
    link = f"https://t.me/{me.username}?start=ref{cb.from_user.id}"
    refs = db.count_refs(cb.from_user.id)
    bonus = config.REF_BONUS_PER_FRIEND * min(refs, config.REF_BONUS_CAP)
    await cb.message.answer(
        f"🎁 <b>Приглашай друзей</b>\n\n"
        f"За каждого нового пользователя: <b>+{config.REF_BONUS_PER_FRIEND} слежки</b>.\n"
        f"Твоя ссылка (ткни, чтобы скопировать):\n<code>{link}</code>\n\n"
        f"👥 Приглашено: {refs} → бонусные слежки: +{bonus}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [btn("🔗 Поделиться ссылкой", "primary",
                 url=f"https://t.me/share/url?url={link}&text=Лови освобождающиеся ники с Frolik Radar!")],
        ]),
        disable_web_page_preview=True)
    await cb.answer()


async def cmd_support(message: Message):
    await message.answer(
        f"🛟 Поддержка: @{config.SUPPORT_USERNAME}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [btn("💬 Написать", "primary", url=SUPPORT_URL)],
        ]))


async def cmd_debug(message: Message):
    """Калибровка детекта: только админ. /debug <ник>"""
    if message.from_user.id != config.ADMIN_ID:
        return
    import aiohttp
    raw = (message.text or "").strip()
    parts = raw.split(None, 1)
    args = parts[1].strip().lstrip("@").lower() if len(parts) > 1 else ""
    if not args:
        await message.answer("Использование: /debug <ник> — покажет, что радар видит на t.me")
        return
    if not checker.valid_username(args):
        await message.answer("Не похоже на username. Формат: /debug <ник> (без @)")
        return
    async with aiohttp.ClientSession() as session:
        info = await checker.debug_info(session, args)
    if "error" in info:
        await message.answer(f"🔍 t.me/{args}\nОшибка запроса: {info['error']}")
        return
    if info.get("http") != 200:
        await message.answer(f"🔍 t.me/{args}\nHTTP: {info['http']} → unknown")
        return
    verdict_hint = {
        "free": "🟢 свободен",
        "taken": "🔴 занят (или резерв Telegram)",
        "unknown": "⚪️ неопределённо",
    }.get(info["status"], info["status"])
    await message.answer(
        f"🔍 <b>t.me/{args}</b>\n\n"
        f"Вердикт: {verdict_hint}\n"
        f"og:title: <code>{info.get('og_title') or '—'}</code>\n"
        f"tgme_page_action: {'да' if info.get('has_action') else 'нет'}\n"
        f"tgme_page_extra: {'да' if info.get('has_extra') else 'нет'}\n"
        f"tgme_page_title: {'да' if info.get('has_page_title') else 'нет'}\n"
        f"og:description: <code>{info.get('og_description') or '—'}</code>\n"
        f"Размер страницы: {info.get('html_bytes')} байт\n\n"
        "Если Telegram сам даёт поставить ник "
        f"(t.me/setusername?domain={args}), а радар пишет «занято» — пришли мне этот вывод: "
        "поправим классификацию под реальную разметку.",
        disable_web_page_preview=True)


async def cmd_stats(message: Message):
    if message.from_user.id != config.ADMIN_ID:
        return
    users, premium, watches, freed = db.stats()
    await message.answer(
        f"📊 Frolik Radar v{config.VERSION}\n"
        f"👥 Пользователей: {users}\n⭐ Premium: {premium}\n"
        f"👁 Слежек: {watches}\n🔥 Освобождений поймано: {freed}")


# ---------- v0.3: топ-ники, карточка-хвастун, тишина, grant ----------
async def cb_topnicks(cb: CallbackQuery):
    rows = [[btn(f"👁 @{n}", "primary", callback_data=f"track:{n}")]
            for n in config.TOP_NICKS[:6]]
    rows.append([btn("🎲 Ещё варианты", "primary", callback_data="gen"),
                 btn("➕ Свой ник", "success", callback_data="add")])
    await cb.message.answer(
        "⭐ <b>Топ-ники</b>\n"
        "Сочные короткие имена — положи на радар одним тапом:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        disable_web_page_preview=True)
    await cb.answer()


async def cb_card(cb: CallbackQuery):
    name = cb.data.split(":", 1)[1]
    if not checker.valid_username(name):
        await cb.answer("Странное имя — карточку не сделаю", show_alert=True)
        return
    me = await cb.bot.me()
    try:
        path = sharecard.make_card(name, me.username or "RadarNameAi")
        await cb.message.answer_photo(
            FSInputFile(path),
            caption=f"🎉 <code>@{name}</code> — теперь твой!\n{CLAIM_HOWTO}",
            disable_web_page_preview=True)
    except Exception:
        log.exception("card failed")
        await cb.message.answer("📸 Карточку сделать не удалось — попробуй позже.")
    await cb.answer()


async def cmd_card(message: Message):
    raw = (message.text or "").strip()
    parts = raw.split(None, 1)
    if len(parts) < 2:
        await message.answer("Использование: /card <ник> — сгенерирую карточку-хвастун")
        return
    name = parts[1].strip().lstrip("@").lower()
    if not checker.valid_username(name):
        await message.answer("Не похоже на username. Формат: /card <ник> (без @)")
        return
    me = await message.bot.me()
    try:
        path = sharecard.make_card(name, me.username or "RadarNameAi")
        await message.answer_photo(
            FSInputFile(path),
            caption=f"🎉 <code>@{name}</code> — теперь твой!\n{CLAIM_HOWTO}",
            disable_web_page_preview=True)
    except Exception:
        log.exception("card failed")
        await message.answer("📸 Карточку сделать не удалось — попробуй позже.")


async def cmd_mute(message: Message):
    state = db.toggle_mute(message.from_user.id)
    if state:
        await message.answer("🔕 <b>Тишина включена.</b>\nАлерты освобождений приходить не будут.\n/mute — включить обратно.")
    else:
        await message.answer("🔔 <b>Алерты снова включены.</b>\nРадор будет докладывать о каждом освобождении.")


async def cmd_grant(message: Message):
    """Ручная выдача Premium: /grant <user_id> [days]. Только админ."""
    if message.from_user.id != config.ADMIN_ID:
        return
    parts = (message.text or "").strip().split()
    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Использование: /grant <user_id> [days]")
        return
    uid = int(parts[1])
    days = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else config.PREMIUM_DAYS
    until = db.set_premium(uid, days)
    dt = time.strftime("%d.%m.%Y", time.localtime(until))
    await message.answer(f"✅ Premium выдан: user_id <code>{uid}</code>\n⭐ До {dt} ({days} дн)")
    try:
        await message.bot.send_message(
            uid,
            f"⭐ Тебе выдали Premium на {days} дней!\n"
            f"До {dt}. Развлекайся с радаром 🛰")
    except Exception:
        log.info("grant notify %s failed", uid)


# ---------- v0.3.1: похожие ники ----------
def similar_names(base: str) -> list:
    """Вариации ника: суффиксы, префиксы и склейки."""
    out = []
    cands = [
        f"{base}_off", f"{base}_og", f"{base}_real", f"{base}_hq",
        f"{base}_vip", f"{base}_own", f"get_{base}", f"my_{base}",
        f"im_{base}", f"its_{base}", f"just_{base}", f"the_{base}",
        f"{base}x", f"{base}tv", f"{base}official",
    ]
    for c in cands:
        if checker.valid_username(c) and c not in out:
            out.append(c)
    out.sort(key=len)
    return out[:6]


async def run_similar(bot, chat_id: int, name: str):
    """Проверяет вариации ника и показывает свободные."""
    cands = similar_names(name)
    if not cands:
        await bot.send_message(chat_id, f"🧬 Для @{name} не нашлось похожих вариантов.")
        return
    progress = await bot.send_message(chat_id, f"🧬 <b>Похожие на @{name}</b>\n\nПроверяю варианты…")
    results = []
    import aiohttp
    async with aiohttp.ClientSession() as session:
        for c in cands:
            status = await checker.check_username(session, c)
            results.append((c, status))
            await asyncio.sleep(0.4)
    free = [c for c, s in results if s == "free"]
    taken = [c for c, s in results if s != "free"]
    lines = [f"🧬 <b>Похожие на @{name}</b>", ""]
    lines += [f"🟢 @{c} — свободен!" for c in free]
    lines += [f"🔴 @{c} — занят" for c in taken]
    if not free:
        lines.append("\nВсе варианты заняты — крути ещё 🔄")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [btn(f"👁 @{c} на слежку", "success", callback_data=f"track:{c}")]
        for c in free[:3]
    ] + [[btn("🔄 Ещё похожие", "primary", callback_data=f"sim:{name}"),
          btn("🎲 Генератор", "primary", callback_data="gen")]])
    try:
        await progress.edit_text("\n".join(lines), reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        await bot.send_message(chat_id, "\n".join(lines), reply_markup=kb, disable_web_page_preview=True)


async def cb_sim(cb: CallbackQuery):
    name = cb.data.split(":", 1)[1]
    if not checker.valid_username(name):
        await cb.answer("Не похоже на username", show_alert=True)
        return
    await cb.answer("🧬 Ищу похожие…")
    await run_similar(cb.bot, cb.message.chat.id, name)


async def cmd_similar(message: Message):
    parts = (message.text or "").strip().split(None, 1)
    if len(parts) < 2:
        await message.answer("Использование: /similar <ник> — найду свободные вариации (без @)")
        return
    name = parts[1].strip().lstrip("@").lower()
    if not checker.valid_username(name):
        await message.answer("Не похоже на username. Формат: /similar <ник>")
        return
    await message.answer("🧬 Смотрю вариации…")
    await run_similar(message.bot, message.chat.id, name)


# ---------- самотест ----------
def selftest():
    assert checker.valid_username("abcde") and checker.valid_username("Nick_1")
    assert not checker.valid_username("abcd") and not checker.valid_username("1abc")
    assert not checker.valid_username("a b")
    free_stub = '<html><head><meta property="og:title" content="Telegram: Contact @abcd"/></head></html>'
    taken_stub = '<html><a class="tgme_page_action" href="tg://resolve?domain=telegram">SEND MESSAGE</a></html>'
    ref_stub = '<meta property="og:title" content="Telegram: Contact @REFNAME"/>'
    free_stub = ref_stub.replace("REFNAME", "abcd")
    taken_stub = ('<html><a class="tgme_page_action" href="tg://resolve?domain=telegram">SEND</a>'
                  '<meta property="og:title" content="My Channel"/></html>')
    assert checker._classify_pair(free_stub, ref_stub, "abcd", "REFNAME") == "free"
    assert checker._classify_pair(taken_stub, ref_stub, "abcd", "REFNAME") == "taken"
    assert checker._legacy_classify(free_stub) == "free"
    assert checker._legacy_classify(taken_stub) == "taken"
    assert checker._legacy_classify("<html>пусто</html>") == "unknown"
    assert "tgme_page_action" in checker.MARKERS
    from aiogram.types import CopyTextButton as _CTB
    _b = btn("Коп", "success", copy_text=_CTB(text="@abcd"))
    assert _b.copy_text is not None and _b.copy_text.text == "@abcd"
    d = database.Database(":memory:")
    d.ensure_user(1)
    assert d.add_watch(1, "foobar") is True
    assert d.add_watch(1, "foobar") is False
    assert d.count_watches(1) == 1
    d.set_premium(1, 30)
    assert d.is_premium(1) is True
    due = d.due_watches(10)
    assert len(due) == 1 and due[0]["username"] == "foobar"
    # лента
    d.add_event("free_nick")
    assert len(d.recent_events(48)) == 1
    # рефералка
    assert d.ensure_user(2) is True
    assert d.set_referrer(2, 1) is True
    assert d.set_referrer(2, 99) is False  # не перезаписывать
    assert d.count_refs(1) == 1
    # генератор
    names = bot_gen_names()
    assert len(names) == 3 and all(checker.valid_username(n) for n in names)
    assert config.SUPPORT_USERNAME == "fr0Li"
    b1 = btn("Проверить", "success", callback_data="c")
    b2 = InlineKeyboardButton(text="Без стиля", callback_data="c")
    assert getattr(b1, "style", None) == "success" or not _style_supported()
    assert getattr(b2, "style", None) in (None, "primary", "success", "danger", "")
    assert config.VERSION.startswith("0.3.")
    assert len(config.WELCOME) <= 1024, len(config.WELCOME)
    assert CLAIM_HOWTO and "Username" in CLAIM_HOWTO
    assert len(config.ABOUT_TEXT) <= 120, len(config.ABOUT_TEXT)
    assert len(config.DESCRIPTION_TEXT) <= 512, len(config.DESCRIPTION_TEXT)
    # v0.3 фичи
    assert checker.juicy("aura") and not checker.juicy("boss123") and not checker.juicy("my_name")
    assert d.toggle_mute(1) is True and d.get_muted(1) is True
    assert d.toggle_mute(1) is False and d.get_muted(1) is False
    assert all(checker.valid_username(n) for n in config.TOP_NICKS)
    import sharecard, tempfile
    card_path = sharecard.make_card("testnick", "testbot", out_dir=tempfile.mkdtemp())
    assert os.path.exists(card_path) and os.path.getsize(card_path) > 10000
    sim = similar_names("vova")
    assert sim and len(sim) <= 6 and len(set(sim)) == len(sim)
    assert all(checker.valid_username(s) for s in sim)
    print(f"selftest OK (Frolik Radar v{config.VERSION}, self-calibrating detect)")


def bot_gen_names():
    import random as _r
    out = set()
    while len(out) < 3:
        name = _r.choice(GEN_PRE) + _r.choice(GEN_SUF)
        if _r.random() < 0.4:
            name += str(_r.randint(2, 99))
        if checker.valid_username(name):
            out.add(name)
    return sorted(out)[:3]


def main():
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан — заполни .env (см. README)")
    bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())

    dp.message(CommandStart())(cmd_start)
    dp.message(Command("cancel"))(cmd_cancel)
    dp.message(Command("stats"))(cmd_stats)
    dp.message(Command("debug"))(cmd_debug)
    dp.message(Command("grant"))(cmd_grant)
    dp.message(Command("mute"))(cmd_mute)
    dp.message(Command("card"))(cmd_card)
    dp.callback_query(F.data == "topnicks")(cb_topnicks)
    dp.callback_query(F.data.startswith("card:"))(cb_card)
    dp.callback_query(F.data.startswith("sim:"))(cb_sim)
    dp.message(Command("similar"))(cmd_similar)
    dp.message(Command("support"))(cmd_support)
    dp.callback_query(F.data == "how")(cb_how)
    dp.callback_query(F.data == "support")(cb_support)
    dp.callback_query(F.data == "prem")(cb_premium)
    dp.callback_query(F.data == "subscribe")(cb_subscribe)
    dp.callback_query(F.data == "add")(cb_add)
    dp.callback_query(F.data == "list")(cb_list)
    dp.callback_query(F.data == "recent")(cb_recent)
    dp.callback_query(F.data == "gen")(cb_gen)
    dp.callback_query(F.data.startswith("chk:"))(cb_checkgen)
    dp.callback_query(F.data.startswith("track:"))(cb_track)
    dp.callback_query(F.data.startswith("info:"))(cb_info)
    dp.callback_query(F.data.startswith("del:"))(cb_del)
    dp.callback_query(F.data.startswith("check:"))(cb_check)
    dp.callback_query(F.data == "invite")(cb_invite)
    dp.pre_checkout_query()(pre_checkout)
    dp.message(F.successful_payment)(on_paid)
    dp.message(Command("help"))(cmd_help)
    dp.message(Add.waiting_username)(on_username)
    dp.message(fallback)

    async def apply_profile():
        if not config.AUTO_SETUP_PROFILE:
            return
        base = f"https://api.telegram.org/bot{config.BOT_TOKEN}"
        try:
            async with aiohttp.ClientSession() as session:
                for method, params in [
                    ("setMyName", {"name": config.BOT_NAME}),
                    ("setMyDescription", {"description": config.DESCRIPTION_TEXT}),
                    ("setMyShortDescription", {"short_description": config.ABOUT_TEXT}),
                ]:
                    async with session.post(f"{base}/{method}", json=params) as resp:
                        r = await resp.json()
                        log.info("profile %s: ok=%s %s", method, r.get("ok"), r.get("description") or "")
                if os.path.exists(config.AVATAR_FILE):
                    form = aiohttp.FormData()
                    form.add_field("photo", open(config.AVATAR_FILE, "rb"),
                                   filename="avatar.png", content_type="image/png")
                    async with session.post(f"{base}/setMyProfilePhoto", data=form) as resp:
                        r = await resp.json()
                        log.info("profile setMyProfilePhoto: ok=%s %s",
                                 r.get("ok"), r.get("description") or "")
                else:
                    log.warning("avatar file missing: %s", config.AVATAR_FILE)
        except Exception:
            log.exception("apply_profile failed")

    async def on_startup():
        asyncio.create_task(watcher.watcher_loop(bot, db))
        log.info("watcher started")
        await apply_profile()
        if config.ADMIN_ID:
            try:
                await bot.send_message(config.ADMIN_ID, f"🛰 {config.BOT_NAME} v{config.VERSION} запущен ✅")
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
