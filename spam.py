import asyncio
import logging
from datetime import datetime
from typing import Optional

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton,
    CallbackQuery,
)
import aiosqlite

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Chisinau")
except Exception:
    TZ = None

BOT_TOKEN = "8346390980:AAEsyowSTuELK4drsDPt-4oSVLKGDXsEwsQ"
OWNER_CHAT_ID = 8150381824
DB_PATH = "users.db"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

user_logger = logging.getLogger("user_messages")
user_logger.setLevel(logging.INFO)
fh = logging.FileHandler("user_messages.log", encoding="utf-8")
fh.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
user_logger.addHandler(fh)
user_logger.propagate = False

start_logger = logging.getLogger("user_start")
start_logger.setLevel(logging.INFO)
fh2 = logging.FileHandler("user_start.log", encoding="utf-8")
fh2.setFormatter(logging.Formatter("%(asctime)s - %(message)s"))
start_logger.addHandler(fh2)
start_logger.propagate = False

user_messages_times: dict[int, list[datetime]] = {}
muted_users: set[int] = set()


def _today_str() -> str:
    now = datetime.now(TZ) if TZ else datetime.now()
    return now.date().isoformat()


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                last_start_date TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS muted_users (
                user_id INTEGER PRIMARY KEY
            )
        """)
        await db.commit()

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM muted_users") as cur:
            rows = await cur.fetchall()
            for (user_id,) in rows:
                muted_users.add(user_id)
    logger.info(f"Loaded muted users from DB: {muted_users}")


async def get_last_start(user_id: int) -> Optional[str]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT last_start_date FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else None


async def update_user(user_id: int, first_name: str, username: Optional[str], date_str: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO users (user_id, first_name, username, last_start_date)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                first_name = excluded.first_name,
                username = excluded.username,
                last_start_date = excluded.last_start_date
        """, (user_id, first_name, username, date_str))
        await db.commit()


main_keyboard = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="🆘 Помощь")]],
    resize_keyboard=True
)

HELP_TEXT = (
    "⚠️  <b>Bots Help:</b>\n"
    "Если у вас блок сообщений,\n"
    " напишите боту сообщение,\n"
    "     а оно передастся мне.\n\n"
    "     <b>Owner:</b> \n"
    "   @aetheryx_obnal\n"
    "     <b>Chanel:</b> \n"
    "https://t.me/+_He4fuzNUXIwZGUy\n"
    "     <b>Chat:</b> \n"
    "   @aetheryx_team"
)


async def on_start(message: Message) -> None:
    user_id = message.from_user.id
    today = _today_str()
    now_time = datetime.now(TZ) if TZ else datetime.now()
    last_seen = await get_last_start(user_id)

    if last_seen == today:
        text = "🔸 Теперь появились вспомогательные кнопки?"
    else:
        await update_user(user_id, message.from_user.first_name, message.from_user.username, today)
        text = "🔸 Доброго времени.\n🔸 Бот готов к использованию."

    start_logger.info(
        f"id={user_id}, name={message.from_user.first_name}, username={message.from_user.username or '—'}, time={now_time.strftime('%Y-%m-%d %H:%M:%S')}"
    )

    await message.answer(text, reply_markup=main_keyboard)


async def on_help(message: Message) -> None:
    await message.answer(HELP_TEXT, parse_mode="HTML")


async def mute_user_db(user_id: int):
    muted_users.add(user_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO muted_users (user_id) VALUES (?)", (user_id,))
        await db.commit()


async def unmute_user_db(user_id: int):
    muted_users.discard(user_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM muted_users WHERE user_id = ?", (user_id,))
        await db.commit()


async def forward_to_owner(message: Message):
    if message.from_user.id in {OWNER_CHAT_ID} | muted_users:
        return
    if not message.text:
        await message.answer("Отправьте, пожалуйста, текстовое сообщение.")
        return

    now = datetime.now()
    times = [t for t in user_messages_times.get(message.from_user.id, []) if (now - t).total_seconds() <= 5]
    times.append(now)
    user_messages_times[message.from_user.id] = times
    if len(times) >= 3:
        await mute_user_db(message.from_user.id)
        await message.answer("Вы замучены за спам. Чтобы размутиться, напишите @aetheryx_obnal")
        return

    username_display = f"@{message.from_user.username}" if message.from_user.username else "—"
    owner_buttons = InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="Напишу", callback_data=f"reply_write:{message.from_user.id}:{message.message_id}"),
            InlineKeyboardButton(text="Не нуждаюсь", callback_data=f"reply_no:{message.from_user.id}:{message.message_id}")
        ]]
    )

    text = (
        "Сообщение от пользователя!\n\n"
        f"username: {username_display}\n"
        f"id: {message.from_user.id}\n"
        f"message: {message.text}"
    )

    user_logger.info(f"{message.from_user.username or '—'} ({message.from_user.id}): {message.text}")

    try:
        await message.bot.send_message(OWNER_CHAT_ID, text, reply_markup=owner_buttons)
        await message.answer("✅ Сообщение отправлено, ожидайте ответа.")
    except Exception as e:
        logger.error(f"Не удалось переслать сообщение: {e}")
        await message.answer("❌ Ошибка: сообщение не отправлено.")


async def handle_callback(query: CallbackQuery):
    data = query.data
    if not data or data.count(":") != 2:
        return
    action, user_id_str, msg_id_str = data.split(":")
    try:
        user_id = int(user_id_str)
        reply_to_id = int(msg_id_str)
    except ValueError:
        return

    text_map = {
        "reply_write": "Aetheryx'y понравилось ваше предложение\nСкоро он вам напишет.",
        "reply_no": "Aetheryx не нуждается в вашем предложении."
    }
    if action in text_map:
        await query.bot.send_message(user_id, text_map[action], reply_to_message_id=reply_to_id)

    try:
        await query.message.edit_reply_markup(None)
        await query.message.reply("✅ Вопрос закрыт.")
    except Exception as e:
        logger.warning(f"Не удалось закрыть вопрос: {e}")

    await query.answer()


async def message_all(message: Message):
    if message.from_user.id != OWNER_CHAT_ID:
        return await message.answer("❌ Только владелец может использовать эту команду.")

    text_to_send = message.text.partition(" ")[2]
    if not text_to_send.strip():
        return await message.answer("❌ Укажите текст после команды.")

    # форматируем сообщение как рекламу
    formatted_text = f"🪧 Reklama:\n\n\"{text_to_send.strip()}\""

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users") as cur:
            rows = await cur.fetchall()
            for (user_id,) in rows:
                try:
                    await message.bot.send_message(user_id, formatted_text)
                except Exception as e:
                    logger.warning(f"Не удалось отправить пользователю {user_id}: {e}")

    await message.answer("✅ Реклама отправлена всем пользователям.")


async def unmute_user(message: Message):
    if message.from_user.id != OWNER_CHAT_ID:
        return await message.answer("❌ Только владелец может использовать эту команду.")

    parts = message.text.strip().split()
    if len(parts) != 2:
        return await message.answer("Использование: /unmute username")

    username_to_unmute = parts[1].lstrip("@")
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users WHERE username = ?", (username_to_unmute,)) as cur:
            row = await cur.fetchone()
            if row:
                await unmute_user_db(row[0])
                return await message.answer(f"✅ Пользователь @{username_to_unmute} размучен.")
    await message.answer("❌ Пользователь не найден.")


async def auto_reklama(bot: Bot):
    while True:
        await asyncio.sleep(168 * 60 * 60)
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT user_id FROM users") as cur:
                rows = await cur.fetchall()


async def main():
    await init_db()
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    dp.message.register(on_start, CommandStart())
    dp.message.register(on_help, F.text == "🆘 Помощь")
    dp.message.register(message_all, Command("messageall"))
    dp.message.register(unmute_user, Command("unmute"))

    dp.message.register(forward_to_owner, F.text & ~F.text.startswith("/"))
    dp.callback_query.register(handle_callback)

    asyncio.create_task(auto_reklama(bot))

    logger.info("Bot started.")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")
