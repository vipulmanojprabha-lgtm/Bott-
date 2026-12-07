import asyncio
import html
import logging
import os
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.error import BadRequest, Forbidden, TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
)

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("vipul_leave_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "6054005253").strip())
GROUP_ID = int(os.getenv("GROUP_ID", "-1003976156078").strip())
VIP_GROUP_LINK = os.getenv("VIP_GROUP_LINK", "https://t.me/+nQIMjGjxR6gzNDJl").strip()
DB_PATH = os.getenv("DB_PATH", "users.db").strip() or "users.db"
PORT = int(os.getenv("PORT", "10000").strip())

DEFAULT_LEAVE_MESSAGE = """<tg-emoji emoji-id="5440431182602842059">👋</tg-emoji> क्या हाल है, {first_name} भाई!

<b>आपने शायद गलती से हमारा VIP Group Leave कर दिया है।</b> <tg-emoji emoji-id="5463137996091962323">😭</tg-emoji>

<i>कोई बात नहीं! मैं नीचे दोबारा VIP Group का लिंक दे रहा हूँ।</i>

<tg-emoji emoji-id="6323267435487041753">❤️‍🔥</tg-emoji> <b>एक बार फिर से Join कर लीजिए और हमारे VIP Group के Trading Signals और Predictions का फायदा उठाइए।</b>

👇 नीचे दिए गए बटन पर क्लिक करके वापस आ जाइए!"""


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Bot is alive")

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def start_health_server() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Health server running on port %s", PORT)


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS left_users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            left_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            notified INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """
    )
    cur.execute(
        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
        ("leave_message", DEFAULT_LEAVE_MESSAGE),
    )
    cur.execute(
        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
        ("vip_link", VIP_GROUP_LINK),
    )
    conn.commit()
    conn.close()


def get_setting(key: str, default: str) -> str:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row and row[0] else default


def record_left_user(user_id: int, first_name: str, username: str | None) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO left_users (user_id, first_name, username, left_at, notified)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP, 0)
        ON CONFLICT(user_id) DO UPDATE SET
            first_name = excluded.first_name,
            username = excluded.username,
            left_at = CURRENT_TIMESTAMP,
            notified = 0
        """,
        (user_id, first_name or "Member", username or ""),
    )
    conn.commit()
    conn.close()


def mark_user_active(user_id: int) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE left_users SET notified = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def get_pending_left_users() -> list[tuple[int, str]]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT user_id, first_name FROM left_users WHERE notified = 0")
    rows = cur.fetchall()
    conn.close()
    return [(r[0], r[1] or "Member") for r in rows]


def mark_notified(user_id: int) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE left_users SET notified = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def strip_custom_emoji_tags(text: str) -> str:
    return re.sub(
        r"<tg-emoji\b[^>]*>(.*?)</tg-emoji>",
        r"\1",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )


def build_leave_text(first_name: str) -> str:
    template = get_setting("leave_message", DEFAULT_LEAVE_MESSAGE)
    safe_name = html.escape(first_name or "Member")
    return template.replace("{first_name}", safe_name)


def build_leave_keyboard() -> InlineKeyboardMarkup:
    link = get_setting("vip_link", VIP_GROUP_LINK)
    if not link.startswith(("http://", "https://", "tg://")):
        link = "https://t.me/+nQIMjGjxR6gzNDJl"
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔥 Join VIP Again", url=link)]])


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "📢 Broadcast Left Users", callback_data="broadcast_left_users"
                )
            ],
            [
                InlineKeyboardButton(
                    "📊 Left Users Count", callback_data="left_users_stats"
                ),
                InlineKeyboardButton(
                    "🧪 Test Leave Msg (Me)", callback_data="test_leave_me"
                ),
            ],
        ]
    )


async def send_safe_html_message(
    bot, chat_id: int, text: str, reply_markup=None
) -> None:
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
        )
    except BadRequest as exc:
        err_msg = str(exc).lower()
        if "custom emoji" in err_msg or "parse entities" in err_msg:
            logger.warning("Custom emoji rejected by Telegram, sending fallback text: %s", exc)
            fallback_text = strip_custom_emoji_tags(text)
            await bot.send_message(
                chat_id=chat_id,
                text=fallback_text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
            )
        else:
            raise


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat or chat.type != "private":
        return

    if user.id == ADMIN_ID:
        await update.message.reply_text(
            "<b>Admin Panel — VIPUL X TRADER VIP</b>\n\n"
            f"Channel ID: <code>{GROUP_ID}</code>\n"
            "नीचे दिए गए बटन से Left Users को Broadcast भेजें या मैसेज टेस्ट करें:",
            parse_mode=ParseMode.HTML,
            reply_markup=admin_panel_keyboard(),
        )
    else:
        await update.message.reply_text(
            "स्वागत है! आप <b>𝐕𝐈𝐏𝐔𝐋 𝐗 𝐓𝐑𝐀𝐃𝐄𝐑 ᵛᶦᵖ</b> से जुड़े अपडेट्स यहाँ प्राप्त कर सकते हैं।",
            parse_mode=ParseMode.HTML,
        )


async def test_leave_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != ADMIN_ID:
        return
    await send_safe_html_message(
        context.bot,
        chat_id=user.id,
        text=build_leave_text(user.first_name or "Vipul"),
        reply_markup=build_leave_keyboard(),
    )


async def broadcast_left_users_now(
    context: ContextTypes.DEFAULT_TYPE, notify_chat_id: int
) -> None:
    pending_users = get_pending_left_users()
    if not pending_users:
        await context.bot.send_message(
            chat_id=notify_chat_id,
            text="कोई नया Left User पेंडिंग नहीं है जिसे मैसेज भेजना हो।",
        )
        return

    sent_count = 0
    failed_count = 0

    for user_id, first_name in pending_users:
        text = build_leave_text(first_name)
        keyboard = build_leave_keyboard()
        try:
            await send_safe_html_message(
                context.bot,
                chat_id=user_id,
                text=text,
                reply_markup=keyboard,
            )
            mark_notified(user_id)
            sent_count += 1
            await asyncio.sleep(0.05)
        except Forbidden:
            failed_count += 1
            logger.info("User %s blocked bot or never started DM", user_id)
        except TelegramError as exc:
            failed_count += 1
            logger.warning("Failed to send leave DM to %s: %s", user_id, exc)

    await context.bot.send_message(
        chat_id=notify_chat_id,
        text=(
            f"<b>Left Users Broadcast पूरा हुआ</b>\n\n"
            f"✅ भेजा गया: <b>{sent_count}</b>\n"
            f"⚠️ नहीं भेजा जा सका: <b>{failed_count}</b>"
        ),
        parse_mode=ParseMode.HTML,
    )


async def broadcast_left_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != ADMIN_ID or not update.effective_chat:
        return
    await broadcast_left_users_now(context, update.effective_chat.id)


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user or not query.message:
        return

    if query.from_user.id != ADMIN_ID:
        await query.answer("केवल Admin ही इस बटन का उपयोग कर सकता है।", show_alert=True)
        return

    await query.answer()

    if query.data == "broadcast_left_users":
        await query.message.reply_text("⏳ Left users को मैसेज भेजा जा रहा है...")
        await broadcast_left_users_now(context, query.message.chat_id)
    elif query.data == "left_users_stats":
        pending = get_pending_left_users()
        await query.message.reply_text(
            f"📊 अभी <b>{len(pending)}</b> left users broadcast के लिए तैयार हैं।",
            parse_mode=ParseMode.HTML,
        )
    elif query.data == "test_leave_me":
        await send_safe_html_message(
            context.bot,
            chat_id=query.from_user.id,
            text=build_leave_text(query.from_user.first_name or "Vipul"),
            reply_markup=build_leave_keyboard(),
        )


async def track_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cmu = update.chat_member
    if not cmu or cmu.chat.id != GROUP_ID:
        return

    old_status = cmu.old_chat_member.status
    new_status = cmu.new_chat_member.status
    member = cmu.new_chat_member.user

    if not member or member.is_bot:
        return

    active_statuses = {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.OWNER,
        ChatMemberStatus.RESTRICTED,
    }
    left_statuses = {
        ChatMemberStatus.LEFT,
        ChatMemberStatus.BANNED,
    }

    if old_status in active_statuses and new_status in left_statuses:
        record_left_user(member.id, member.first_name, member.username)
        logger.info("Recorded left user %s (%s)", member.id, member.first_name)
    elif old_status in left_statuses and new_status in active_statuses:
        mark_user_active(member.id)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Bot error: %s", context.error)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN missing in environment variables.")

    init_db()
    start_health_server()

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("test_leave", test_leave_cmd))
    app.add_handler(CommandHandler("broadcast_left", broadcast_left_cmd))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(ChatMemberHandler(track_chat_member, ChatMemberHandler.CHAT_MEMBER))
    app.add_error_handler(error_handler)

    logger.info("Bot starting polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
