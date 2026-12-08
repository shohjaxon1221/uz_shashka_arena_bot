# Shashka Telegram Mini App + Multiplay Bot

Ushbu loyiha Telegram guruhlarida, do'stlar bilan shaxsiy chatda va botga qarshi **Rus shashkasi**ni o'ynash uchun tayyor server va Mini Appni o'z ichiga oladi.

## 1. Bot yaratish (@BotFather)
1. Telegramda `@BotFather` ga kiring va `/newbot` buyrug'ini yuboring.
2. Botga nom va username bering, sizga `BOT_TOKEN` beriladi.
3. Guruhlarda ishlashi uchun `/setprivacy` -> `Disable` qiling.
4. Do'stlarga chaqiruv yuborish (inline rejim) uchun `/setinline` -> `Turn on` qiling.

## 2. Serverga joylash (Render / Railway / VPS)
Telegram Mini App ishlashi uchun **HTTPS** manzil kerak (masalan: `https://shashka-bot.onrender.com`).

Muhit o'zgaruvchilarini (Environment Variables) kiriting:
- `BOT_TOKEN` = `@BotFather` bergan token
- `WEBAPP_URL` = HTTPS server manzilingiz (oxirida `/` siz, masalan `https://shashka-bot.onrender.com`)
- `BOT_USERNAME` = Botingiz username'i (`@` siz)

## 3. Ishga tushirish
```bash
pip install -r requirements.txt
uvicorn server:app --host 0.0.0.0 --port 8000
```

## 4. Buyruqlar
- **Shaxsiy chatda:** `/start` — O'yinni ochish va do'stga taklif havolasi yaratish.
- **Guruhda:** `/shashka` — Guruh a'zolari uchun 2 kishilik shashka xonasini ochish.
- **Istalgan chatda:** `@bot_username` deb yozing va do'stingizga taklif kartasini yuboring.
