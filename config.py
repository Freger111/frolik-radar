import os

# --- Telegram ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "")          # из .env или окружения
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

# --- Бренд ---
BOT_NAME = "Frolik Radar"
TAGLINE = "Лови ник, как только он освободится"

# --- Продукт ---
FREE_WATCHES = 3          # слежек бесплатно
PREMIUM_WATCHES = 20      # слежек на премиуме
PREMIUM_PRICE_STARS = 100 # цена подписки в Stars
PREMIUM_DAYS = 30

# --- Проверки ---
FREE_INTERVAL = 600       # сек между автопроверками (free)
PREMIUM_INTERVAL = 60     # сек между автопроверками (premium)
CHECKS_PER_CYCLE = 30
POLITE_DELAY = 0.7
CYCLE_SECONDS = 20
DB_PATH = os.getenv("DB_PATH", "data/bot.db")
