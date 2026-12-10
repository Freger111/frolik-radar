# Frolik Radar — бот-охотник за никнеймами Telegram

> 🛰 Лови ник, как только он освободится.

Слежит за username и присылает алерт, когда ник освобождается, вместе
с диплинком t.me/setusername?domain=ник для мгновенного захвата.
Монетизация: Telegram Stars (free-лимиты / Premium).

## Бренд
- Палитра: фон #0A0E14, неон #3DF07A, циан #40DCFF, приглушённый #A0C8D2
- Шрифт: JetBrains Mono (головной), резерв DejaVu Sans Mono
- Активы: assets/logo_512.png (аватар бота), assets/banner_1280.png (обложка канала)
- Тон: короткий, техничный, без пафоса; эмодзи-маркеры 🛰 🟢 🔴 ⭐

## Состав
- `bot.py` — бот, меню, FSM, оплата Stars, админ-статистика
- `watcher.py` — фоновый цикл проверок и алерты
- `checker.py` — детект занятости ника через t.me
- `database.py` — SQLite (users, watches)
- `config.py` — бренд, лимиты, тарифы, интервалы (можно переопределять env)
- `.env.example` — шаблон окружения (секреты сюда не пушить)

## Запуск на VPS
```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# заполни BOT_TOKEN и ADMIN_ID в .env
set -a; source .env; set +a
python3 bot.py selftest   # самотест
python3 bot.py
```

systemd-юнит (пример):
```ini
[Unit]
Description=Frolik Radar bot
After=network.target

[Service]
WorkingDirectory=/opt/frolik
EnvironmentFile=/opt/frolik/.env
ExecStart=/opt/frolik/venv/bin/python3 bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```

## Калибровка детекта (обязательно перед продом)
Среда, в которой писался каркас, не имела доступа к t.me, поэтому эвристику надо
сверить с живой разметкой одной командой с VPS:
```bash
curl -s https://t.me/telegram | grep -o "tgme_page_action" | head -1   # занятый канал
curl -s https://t.me/zzzz_free_test_nick_qq | grep -o 'og:title[^>]*'  # свободный
```
Ожидаемое поведение: свободный ник отдаёт заглушку с og:title = «Telegram: Contact @ник»
без `tgme_page_extra`/`tgme_page_action`; занятый содержит один из этих классов.
Если разметка иная — правится только `_classify()` в `checker.py`, остальное не трогаем.
Алерт срабатывает только при переходе taken→free, «unknown» алерты не шлёт —
так бот не врёт пользователям при сетевых сбоях.

## Важно знать
- Telegram после деактивации аккаунта может какое-то время удерживать username —
  «свежие» брошенные ники иногда освобождаются с задержкой. Бот ловит момент
  фактической доступности, что и является продуктом.
- Захват ника всегда ручной: бот не может установить username за пользователя,
  поэтому алерт сразу даёт диплинк `t.me/setusername?domain=ник`.
- Не агрессивь поллер: интервалы в config.py вежливые; при ошибках и лимитах
  проверка возвращает «unknown», а не ложный статус.
- Оплата — Stars (XTR): без юрлица и эквайринга.

## Первые шаги запуска
1. Подними бота, прогони самотест и калибровку детекта.
2. Поставь аватар assets/logo_512.png, обложку assets/banner_1280.png,
   описание канала из слогана.
3. Первым пользователям — бесплатный Premium на неделю за отзыв (пока вручную
   через SQL: UPDATE users SET premium_until=<unix+7дней> WHERE user_id=...;
   могу добавить /grant в следующей ревизии).
4. Канал бота = витрина: посты «какие ники освободились сегодня» (агрегат из БД)
   дают бесплатный органический трафик и триггер на подписку.
5. Пересечение с BossVPN: паттерн рефералки 2.0 у тебя уже есть — можно добавить
   «+2 слежки за друга».
