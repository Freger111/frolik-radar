import os

# --- Telegram ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "")          # из .env или окружения
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

# --- Бренд ---
BOT_NAME = "Frolik Radar"
VERSION = "0.2.7"
ABOUT_TEXT = "🛰 Охотник за никами: следит и мгновенно сообщает, когда ник освобождается. Лови!"
DESCRIPTION_TEXT = (
    "🛰 Frolik Radar — радар за никнеймами Telegram.\n"
    "Добавь ник — бот следит за ним 24/7 и мгновенно пришлёт алерт, когда он освободится, "
    "со ссылкой для захвата в один тап.\n\n"
    "🟢 Free: 3 слежки, проверка раз в 10 минут\n"
    "⭐ Premium: 20 слежек и проверка каждую минуту — 100 ⭐ за 30 дней\n"
    "🎁 +2 слежки за каждого друга\n"
    "🔥 Лента «Освободились» и 🎲 генератор ников\n\n"
    "🛟 Поддержка: @fr0Li"
)
AVATAR_FILE = os.getenv("AVATAR_FILE", "assets/avatar_512.png")
AUTO_SETUP_PROFILE = os.getenv("SET_PROFILE", "1") == "1"  # ставить профиль при старте
TAGLINE = "Лови ник, как только он освободится"
SUPPORT_USERNAME = "fr0Li"   # поддержка

# --- Продукт ---
FREE_WATCHES = 3          # слежек бесплатно (базово)
REF_BONUS_PER_FRIEND = 2  # +2 слежки за каждого приглашённого
REF_BONUS_CAP = 10        # максимальный бонус от рефералки
PREMIUM_WATCHES = 20
PREMIUM_PRICE_STARS = 100
PREMIUM_DAYS = 30

# --- Проверки ---
FREE_INTERVAL = 600       # сек между автопроверками (free)
PREMIUM_INTERVAL = 60     # сек между автопроверками (premium)
CHECKS_PER_CYCLE = 30
POLITE_DELAY = 0.7
CYCLE_SECONDS = 20
DB_PATH = os.getenv("DB_PATH", "data/bot.db")
