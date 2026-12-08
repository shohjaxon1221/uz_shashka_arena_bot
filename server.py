import asyncio
import json
import os
import secrets
from contextlib import asynccontextmanager
from typing import Dict, List, Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    WebAppInfo,
)
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://example.com").rstrip("/")
BOT_USERNAME = os.getenv("BOT_USERNAME", "uz_shashka_arena_bot").lstrip("@")
APP_SHORT_NAME = os.getenv("APP_SHORT_NAME", "").strip("/")


def mini_app_link(room_code: str) -> str:
    if APP_SHORT_NAME:
        return f"https://t.me/{BOT_USERNAME}/{APP_SHORT_NAME}?startapp={room_code}"
    return f"https://t.me/{BOT_USERNAME}?startapp={room_code}"
PLAYERS_FILE = "players.json"


def load_players() -> dict:
    if os.path.exists(PLAYERS_FILE):
        try:
            with open(PLAYERS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_players(data: dict):
    try:
        with open(PLAYERS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


players_db: dict = load_players()


def gen_room_code() -> str:
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "SH-" + "".join(secrets.choice(chars) for _ in range(4))


# rooms[room_id] = [{"ws": WebSocket, "name": str, "color": str, "uid": str, ...}]
rooms: Dict[str, List[dict]] = {}
room_states: Dict[str, dict] = {}
room_roles: Dict[str, Dict[str, str]] = {}
# group_lobbies[room_id] = {"chat_id": int, "message_id": int, "white": (id, name), "black": (id, name)|None, "status": str}
group_lobbies: Dict[str, dict] = {}
# matchmaking queue
match_queue: List[dict] = []

bot_instance: Optional[Bot] = None
router = Router()


async def update_group_lobby_message(room_code: str, status_line: str):
    lobby = group_lobbies.get(room_code)
    if not lobby or not bot_instance:
        return
    w_name = lobby["white"][1] if lobby.get("white") else "Kutilmoqda..."
    b_name = lobby["black"][1] if lobby.get("black") else "Kutilmoqda..."
    buttons = []
    if not lobby.get("black"):
        buttons.append([InlineKeyboardButton(text="⚫ Dushman bo'lib kirish (2-o'yinchi)", callback_data=f"join:{room_code}")])
    buttons.append([InlineKeyboardButton(text="🚀 O'yinni ochish (Mini App)", url=mini_app_link(room_code))])
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    text = (
        f"♟️ <b>Guruh Shashka O'yini</b>\n"
        f"🆔 Xona: <code>{room_code}</code>\n\n"
        f"⚪ 1-o'yinchi: <b>{w_name}</b>\n"
        f"⚫ 2-o'yinchi: <b>{b_name}</b>\n\n"
        f"📢 Holat: <i>{status_line}</i>"
    )
    try:
        await bot_instance.edit_message_text(
            chat_id=lobby["chat_id"],
            message_id=lobby["message_id"],
            text=text,
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.message(CommandStart())
async def cmd_start(message: Message):
    args = message.text.split(maxsplit=1)
    room_code = args[1].strip() if len(args) > 1 else gen_room_code()
    app_url = f"{WEBAPP_URL}/?room={room_code}&color=w&bot={BOT_USERNAME}"
    share_link = mini_app_link(room_code)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="♟️ Shashkani ochish", web_app=WebAppInfo(url=app_url))],
            [
                InlineKeyboardButton(
                    text="👥 Do'stni taklif qilish",
                    url=f"https://t.me/share/url?url={share_link}&text=Men%20bilan%20Shashka%20o'yna!",
                )
            ],
        ]
    )
    await message.answer(
        f"♟️ <b>Shashka Arena</b>\n\n"
        f"Xona kodi: <code>{room_code}</code>\n"
        f"O'yinni boshlash uchun pastdagi tugmani bosing yoki do'stingizga taklif yuboring:",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.message(Command("shashka"))
async def cmd_group_shashka(message: Message):
    room_code = gen_room_code()
    user = message.from_user
    sent = await message.answer(
        f"♟️ <b>Guruh Shashka O'yini</b>\n"
        f"🆔 Xona: <code>{room_code}</code>\n\n"
        f"⚪ 1-o'yinchi: <b>{user.full_name}</b>\n"
        f"⚫ 2-o'yinchi: <i>Kutilmoqda...</i>\n\n"
        f"📢 Holat: <i>{user.full_name} yangi o'yin boshladi!</i>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⚫ Dushman bo'lib kirish (2-o'yinchi)", callback_data=f"join:{room_code}")],
                [InlineKeyboardButton(text="🚀 O'yinni ochish (Mini App)", url=mini_app_link(room_code))],
            ]
        ),
        parse_mode="HTML",
    )
    group_lobbies[room_code] = {
        "chat_id": sent.chat.id,
        "message_id": sent.message_id,
        "white": (user.id, user.full_name),
        "black": None,
    }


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
    await update_group_lobby_message(room_code, f"🟢 2 kishi jam bo'ldi! {user.full_name} qo'shildi.")
    if bot_instance:
        w_id, w_name = lobby["white"]
        try:
            await bot_instance.send_message(
                chat_id=lobby["chat_id"],
                text=f"🎮 <a href='tg://user?id={w_id}'>{w_name}</a> va <b>{user.full_name}</b> — 2 kishi jam bo'ldi! O'yinni oching:",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[InlineKeyboardButton(text="🚀 O'yinni boshlash (Mini App)", url=mini_app_link(room_code))]]
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass
    try:
        await callback.answer(url=mini_app_link(room_code))
    except Exception:
        await callback.answer("Siz qo'shildingiz! Mini Appni oching.")


@router.inline_query()
async def inline_challenge(query: InlineQuery):
    room_code = gen_room_code()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="♟️ Qabul qilish va o'ynash", url=mini_app_link(room_code))]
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


@router.pre_checkout_query()
async def process_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)


@router.message(F.successful_payment)
async def process_successful_payment(message: Message):
    uid = str(message.from_user.id)
    prof = players_db.setdefault(uid, {"vip": False, "points": 0, "wins": 0, "losses": 0})
    prof["vip"] = True
    prof["points"] = max(prof.get("points", 0), 500)
    save_players(players_db)
    await message.answer("⭐ Tabriklaymiz! VIP Rank tizimi ochildi (Mis → Briliant).")


# --- FastAPI + Bot Lifespan ---
bot_task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_task, bot_instance
    if BOT_TOKEN:
        bot_instance = Bot(token=BOT_TOKEN)
        dp = Dispatcher()
        dp.include_router(router)
        bot_task = asyncio.create_task(dp.start_polling(bot_instance))
    yield
    if bot_task:
        bot_task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def serve_mini_app():
    with open("index.html", "r", encoding="utf-8") as f:
        html = f.read()
    inject = f'<script>window.__BOT_USERNAME__ = "{BOT_USERNAME}"; window.__APP_SHORT_NAME__ = "{APP_SHORT_NAME}";</script></head>'
    html = html.replace("</head>", inject, 1)
    return HTMLResponse(content=html)


@app.get("/api/create_vip_invoice")
async def create_vip_invoice(user_id: int = 0):
    if not bot_instance:
        return JSONResponse({"error": "Bot ulanmagan"}, status_code=400)
    try:
        link = await bot_instance.create_invoice_link(
            title="Shashka Arena VIP Rank",
            description="Mis, Kumush, Oltin, Olmos va Briliant (10 000 achko) ranklarini oching!",
            payload=f"vip:{user_id}",
            currency="XTR",
            prices=[LabeledPrice(label="VIP Rank", amount=50)],
        )
        return {"invoice_url": link}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.websocket("/ws/matchmake")
async def ws_matchmake(websocket: WebSocket, name: str = "O'yinchi"):
    await websocket.accept()
    entry = {"ws": websocket, "name": name}
    match_queue.append(entry)
    try:
        if len(match_queue) >= 2:
            p1 = match_queue.pop(0)
            p2 = match_queue.pop(0)
            code = gen_room_code()
            await p1["ws"].send_text(json.dumps({"type": "matched", "room": code, "color": "w"}))
            await p2["ws"].send_text(json.dumps({"type": "matched", "room": code, "color": "b"}))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if entry in match_queue:
            match_queue.remove(entry)


@app.websocket("/ws/{room_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    room_id: str,
    name: str = "O'yinchi",
    color: str = "w",
    uid: str = "0",
    vip: int = 0,
    pts: int = 0,
    sticker: str = "",
):
    await websocket.accept()
    room_id = room_id.upper()
    peers = rooms.setdefault(room_id, [])

    saved = players_db.get(uid, {})
    is_vip = bool(vip) or bool(saved.get("vip", False))
    real_pts = saved.get("points", pts)

    roles = room_roles.setdefault(room_id, {})
    lobby = group_lobbies.get(room_id)
    if uid and str(uid) != "0" and str(uid) in roles:
        assigned_color = roles[str(uid)]
    elif lobby:
        if lobby.get("white") and str(lobby["white"][0]) == str(uid):
            assigned_color = "w"
        elif lobby.get("black") and str(lobby["black"][0]) == str(uid):
            assigned_color = "b"
        elif len(peers) == 0:
            assigned_color = "w"
        else:
            assigned_color = "b" if any(p["color"] == "w" for p in peers) else "w"
    else:
        if len(peers) == 0:
            assigned_color = "w" if color not in ("w", "b") else color
        else:
            assigned_color = "b" if any(p["color"] == "w" for p in peers) else "w"
    if uid and str(uid) != "0":
        roles[str(uid)] = assigned_color

    conn = {
        "ws": websocket,
        "name": name,
        "color": assigned_color,
        "uid": uid,
        "vip": is_vip,
        "points": real_pts,
        "wins": saved.get("wins", 0),
        "losses": saved.get("losses", 0),
        "sticker": sticker,
    }
    peers.append(conn)
    await websocket.send_text(json.dumps({"type": "init_color", "color": assigned_color}))
    if room_id in room_states:
        await websocket.send_text(json.dumps({"type": "sync_state", "state": room_states[room_id]}))

    for p in peers:
        if p["ws"] is not websocket:
            try:
                await p["ws"].send_text(json.dumps({"type": "peer_joined", **{k: v for k, v in conn.items() if k != "ws"}}))
                await websocket.send_text(json.dumps({"type": "peer_joined", **{k: v for k, v in p.items() if k != "ws"}}))
            except Exception:
                pass

    if room_id in group_lobbies:
        lobby = group_lobbies[room_id]
        if assigned_color == "b" and not lobby.get("black"):
            lobby["black"] = (uid, name)
        if len(peers) >= 2:
            asyncio.create_task(update_group_lobby_message(room_id, "🟢 O'yin boshlandi!"))
        elif lobby.get("black"):
            asyncio.create_task(update_group_lobby_message(room_id, f"🟢 {lobby['black'][1]} qo'shildi!"))

    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            if data.get("type") == "ping":
                await websocket.send_text(json.dumps({"type": "pong", "t": data.get("t")}))
                continue
            if data.get("type") == "move" and data.get("state"):
                room_states[room_id] = data["state"]
            elif data.get("type") == "rematch":
                room_states.pop(room_id, None)
            elif data.get("type") == "game_over":
                if room_id in room_states:
                    room_states[room_id]["gameOver"] = True
                if room_id in group_lobbies and not group_lobbies[room_id].get("announced"):
                    group_lobbies[room_id]["announced"] = True
                    reason = data.get("reason", "O'yin tugadi")
                    w_name = data.get("winner_name", "G'olib")
                    asyncio.create_task(update_group_lobby_message(room_id, f"🏆 G'olib: {w_name} ({reason})"))
                    if bot_instance:
                        chat_id = group_lobbies[room_id]["chat_id"]
                        asyncio.create_task(
                            bot_instance.send_message(
                                chat_id=chat_id,
                                text=f"🏆 <b>Shashka O'yini Yakunlandi!</b>\n🆔 Xona: <code>{room_id}</code>\n👑 G'olib: <b>{w_name}</b>\n📌 Sabab: <i>{reason}</i>",
                                parse_mode="HTML",
                            )
                        )

            for p in list(peers):
                if p["ws"] is not websocket:
                    try:
                        await p["ws"].send_text(raw)
                    except Exception:
                        pass
    except WebSocketDisconnect:
        if conn in peers:
            peers.remove(conn)
        for p in list(peers):
            try:
                await p["ws"].send_text(json.dumps({"type": "peer_left"}))
            except Exception:
                pass
        if not peers:
            rooms.pop(room_id, None)
