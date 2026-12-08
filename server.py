import asyncio
import json
import os
import secrets
import string
from contextlib import asynccontextmanager
from typing import Dict, List

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
    WebAppInfo,
)
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com").rstrip("/")
BOT_USERNAME = os.getenv("BOT_USERNAME", "ShashkaOnlineBot").lstrip("@")


def gen_room_code() -> str:
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "SH-" + "".join(secrets.choice(chars) for _ in range(4))


# --- In-Memory Multiplayer Rooms ---
# rooms[room_id] = {"players": [(ws, name, color), ...]}
rooms: Dict[str, List[dict]] = {}
# group_lobbies[room_id] = {"white": (id, name) | None, "black": (id, name) | None}
group_lobbies: Dict[str, dict] = {}

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    args = message.text.split(maxsplit=1)
    room_code = args[1].strip() if len(args) > 1 else gen_room_code()
    app_url = f"{WEBAPP_URL}/?room={room_code}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="♟️ Shashkani ochish", web_app=WebAppInfo(url=app_url))],
            [
                InlineKeyboardButton(
                    text="👥 Do'stni taklif qilish",
                    url=f"https://t.me/share/url?url=https://t.me/{BOT_USERNAME}?startapp={room_code}&text=Men%20bilan%20Shashka%20o'yna!",
                )
            ],
        ]
    )
    await message.answer(
        f"♟️ <b>Shashka O'yini</b>\n\n"
        f"Xona kodi: <code>{room_code}</code>\n"
        f"O'yinni boshlash uchun quyidagi tugmani bosing yoki havolani do'stingizga yuboring:",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.message(Command("shashka"))
async def cmd_group_shashka(message: Message):
    room_code = gen_room_code()
    user = message.from_user
    group_lobbies[room_code] = {
        "white": (user.id, user.full_name),
        "black": None,
    }
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⚫ Qo'shilish (2-o'yinchi)", callback_data=f"join:{room_code}")],
            [InlineKeyboardButton(text="🚀 O'yinni ochish (Mini App)", url=f"https://t.me/{BOT_USERNAME}?startapp={room_code}")],
        ]
    )
    await message.answer(
        f"♟️ <b>Guruh Shashka O'yini</b>\n"
        f"🆔 Xona: <code>{room_code}</code>\n\n"
        f"⚪ 1-o'yinchi: <b>{user.full_name}</b>\n"
        f"⚫ 2-o'yinchi: <i>Kutilmoqda...</i>",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("join:"))
async def cb_join_group(callback: CallbackQuery):
    room_code = callback.data.split(":", 1)[1]
    lobby = group_lobbies.get(room_code)
    if not lobby:
        await callback.answer("Bu xona topilmadi yoki eskirgan.", show_alert=True)
        return

    user = callback.from_user
    if lobby["white"][0] == user.id:
        await callback.answer("Siz allaqachon 1-o'yinchisiz (Oq)!", show_alert=False)
        return
    if lobby["black"] and lobby["black"][0] != user.id:
        await callback.answer("Xona to'lgan!", show_alert=True)
        return

    lobby["black"] = (user.id, user.full_name)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 O'yinga kirish (Mini App)", url=f"https://t.me/{BOT_USERNAME}?startapp={room_code}")]
        ]
    )
    await callback.message.edit_text(
        f"♟️ <b>Guruh Shashka O'yini — Tayyor!</b>\n"
        f"🆔 Xona: <code>{room_code}</code>\n\n"
        f"⚪ 1-o'yinchi: <b>{lobby['white'][1]}</b>\n"
        f"⚫ 2-o'yinchi: <b>{lobby['black'][1]}</b>\n\n"
        f"Ikkala o'yinchi ham pastdagi tugma orqali o'yinni ochishi mumkin:",
        reply_markup=kb,
        parse_mode="HTML",
    )
    await callback.answer("Siz 2-o'yinchi sifatida qo'shildingiz!")


@router.inline_query()
async def inline_challenge(query: InlineQuery):
    room_code = gen_room_code()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="♟️ Qabul qilish va o'ynash", url=f"https://t.me/{BOT_USERNAME}?startapp={room_code}")]
        ]
    )
    result = InlineQueryResultArticle(
        id=room_code,
        title="♟️ Do'stni Shashkaga chaqirish",
        description=f"Yangi xona ({room_code}) yaratish va taklif yuborish",
        input_message_content=InputTextMessageContent(
            message_text=f"♟️ <b>Shashka o'ynaymizmi?</b>\n🆔 Xona: <code>{room_code}</code>\nPastdagi tugmani bosing!",
            parse_mode="HTML",
        ),
        reply_markup=kb,
    )
    await query.answer([result], cache_time=1, is_personal=True)


# --- FastAPI + Bot Lifespan ---
bot_task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_task
    if BOT_TOKEN:
        bot = Bot(token=BOT_TOKEN)
        dp = Dispatcher()
        dp.include_router(router)
        bot_task = asyncio.create_task(dp.start_polling(bot))
    yield
    if bot_task:
        bot_task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def serve_mini_app():
    return FileResponse("index.html", media_type="text/html")


@app.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str, name: str = "O'yinchi", color: str = "w"):
    await websocket.accept()
    room_id = room_id.upper()
    peers = rooms.setdefault(room_id, [])
    conn = {"ws": websocket, "name": name, "color": color}
    peers.append(conn)

    # Notify existing peers
    for p in peers:
        if p["ws"] is not websocket:
            try:
                await p["ws"].send_text(json.dumps({"type": "peer_joined", "name": name, "color": color}))
                await websocket.send_text(json.dumps({"type": "peer_joined", "name": p["name"], "color": p["color"]}))
            except Exception:
                pass

    try:
        while True:
            raw = await websocket.receive_text()
            for p in list(peers):
                if p["ws"] is not websocket:
                    try:
                        await p["ws"].send_text(raw)
                    except Exception:
                        pass
    except WebSocketDisconnect:
        if conn in peers:
            peers.remove(conn)
        if not peers:
            rooms.pop(room_id, None)
