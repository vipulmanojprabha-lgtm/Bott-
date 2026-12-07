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
    MessageHandler,
    filters,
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
logger = logging.getLogger("vipul_trader_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "6054005253").strip())
GROUP_ID = int(os.getenv("GROUP_ID", "-1003976156078").strip())
DB_PATH = os.getenv("DB_PATH", "users.db").strip() or "users.db"
PORT = int(os.getenv("PORT", "10000").strip())

DEFAULT_VIP_LINK = (
    os.getenv("VIP_GROUP_LINK")
    or os.getenv("VIP_CHANNEL_LINK")
    or "https://t.me/+nQIMjGjxR6gzNDJl"
).strip()
DEFAULT_LEAVE_BTN_TEXT = "🔥 Join VIP Channel Again"
DEFAULT_LEAVE_BTN_URL = DEFAULT_VIP_LINK
DEFAULT_REG_LINK = "https://www.khelv19.com/#/register?invitationCode=89414517627"
DEFAULT_PANEL_LINK = "https://www.khelv19.com/#/register?invitationCode=89414517627"
DEFAULT_ADMIN_LINK = "https://t.me/myselfvipulkumar"

DEFAULT_WELCOME_MESSAGE = """<b>👑 WELCOME TO VIPUL X TRADER VIP 👑</b>

स्वागत है, <b>{first_name}</b> भाई! 🎉
<b>𝐕𝐈𝐏𝐔𝐋 𝐗 𝐓𝐑𝐀𝐃𝐄𝐑 ᵛᶦᵖ</b> में आपका स्वागत है।

📊 यहाँ आपको मिलेंगे:
• Daily Prediction Sessions &amp; Updates
• Gift Code Alerts &amp; Sure Shot Guidance
• Direct Admin Support

📩 किसी भी सहायता के लिए संपर्क करें: <b>@myselfvipulkumar</b>"""

DEFAULT_LEAVE_MESSAGE = """<tg-emoji emoji-id="5440431182602842059">👋</tg-emoji> क्या हाल है, {first_name} भाई!

<b>आपने शायद गलती से हमारा VIP Group Leave कर दिया है।</b> <tg-emoji emoji-id="5463137996091962323">😭</tg-emoji>

<i>कोई बात नहीं! मैं नीचे दोबारा VIP Channel और जरूरी लिंक्स दे रहा हूँ।</i>

<tg-emoji emoji-id="6323267435487041753">❤️‍🔥</tg-emoji> <b>एक बार फिर से Join कर लीजिए और हमारे VIP Channel के Trading Signals और Predictions का फायदा उठाइए।</b>

👇 नीचे दिए गए बटन पर क्लिक करके वापस आ जाइए!"""


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def do_HEAD(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def start_health_server() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    logger.info("Health server listening on port %s", PORT)


def get_conn() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS started_users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS left_users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            left_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            leave_sent INTEGER DEFAULT 0,
            rewelcomed INTEGER DEFAULT 0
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

    defaults = {
        "welcome_message": DEFAULT_WELCOME_MESSAGE,
        "leave_message": DEFAULT_LEAVE_MESSAGE,
        "leave_btn_text": DEFAULT_LEAVE_BTN_TEXT,
        "leave_btn_url": DEFAULT_LEAVE_BTN_URL,
        "vip_link": DEFAULT_VIP_LINK,
        "reg_link": DEFAULT_REG_LINK,
        "panel_link": DEFAULT_PANEL_LINK,
        "admin_link": DEFAULT_ADMIN_LINK,
    }
    for k, v in defaults.items():
        cur.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (k, v),
        )

    conn.commit()
    conn.close()


def get_setting(key: str, default: str) -> str:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row and row[0] else default


def set_setting(key: str, value: str) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO settings (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )
    conn.commit()
    conn.close()


def record_started_user(user_id: int, first_name: str, username: str | None) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO started_users (user_id, first_name, username, started_at)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(user_id) DO UPDATE SET
            first_name = excluded.first_name,
            username = excluded.username
        """,
        (user_id, first_name or "Member", username or ""),
    )
    conn.commit()
    conn.close()


def get_started_users() -> list[tuple[int, str, str, str]]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, first_name, username, started_at FROM started_users ORDER BY started_at DESC"
    )
    rows = cur.fetchall()
    conn.close()
    return [
        (r[0], r[1] or "Member", r[2] or "", str(r[3] or ""))
        for r in rows
    ]


def record_left_user(user_id: int, first_name: str, username: str | None) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO left_users (user_id, first_name, username, left_at, leave_sent, rewelcomed)
        VALUES (?, ?, ?, CURRENT_TIMESTAMP, 0, 0)
        ON CONFLICT(user_id) DO UPDATE SET
            first_name = excluded.first_name,
            username = excluded.username,
            left_at = CURRENT_TIMESTAMP,
            leave_sent = 0,
            rewelcomed = 0
        """,
        (user_id, first_name or "Member", username or ""),
    )
    conn.commit()
    conn.close()


def mark_leave_sent(user_id: int) -> None:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE left_users SET leave_sent = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def get_left_users() -> list[tuple[int, str, str, str, int, int]]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT user_id, first_name, username, left_at, leave_sent, rewelcomed
        FROM left_users
        ORDER BY left_at DESC
        """
    )
    rows = cur.fetchall()
    conn.close()
    return [
        (
            r[0],
            r[1] or "Member",
            r[2] or "",
            str(r[3] or ""),
            int(r[4] or 0),
            int(r[5] or 0),
        )
        for r in rows
    ]


def consume_leave_sent_for_rejoin(user_id: int) -> tuple[bool, str, str]:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT first_name, username, leave_sent, rewelcomed FROM left_users WHERE user_id = ?",
        (user_id,),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return False, "Member", ""

    first_name = row[0] or "Member"
    username = row[1] or ""
    leave_sent = int(row[2] or 0)
    rewelcomed = int(row[3] or 0)

    if leave_sent == 1 and rewelcomed == 0:
        cur.execute(
            "UPDATE left_users SET rewelcomed = 1 WHERE user_id = ?",
            (user_id,),
        )
        conn.commit()
        conn.close()
        return True, first_name, username

    conn.close()
    return False, first_name, username


def strip_custom_emoji_tags(text: str) -> str:
    return re.sub(
        r"<tg-emoji\b[^>]*>(.*?)</tg-emoji>",
        r"\1",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )


def format_template(template: str, first_name: str) -> str:
    safe_name = html.escape(first_name or "Member")
    return template.replace("{first_name}", safe_name)


def is_valid_url(url: str) -> bool:
    return url.startswith(("http://", "https://", "tg://"))


def build_action_keyboard(include_leave_button: bool = False) -> InlineKeyboardMarkup:
    vip_link = get_setting("vip_link", DEFAULT_VIP_LINK).strip()
    reg_link = get_setting("reg_link", DEFAULT_REG_LINK).strip()
    panel_link = get_setting("panel_link", DEFAULT_PANEL_LINK).strip()
    admin_link = get_setting("admin_link", DEFAULT_ADMIN_LINK).strip()

    rows: list[list[InlineKeyboardButton]] = []

    if include_leave_button:
        leave_btn_text = get_setting("leave_btn_text", DEFAULT_LEAVE_BTN_TEXT).strip() or DEFAULT_LEAVE_BTN_TEXT
        leave_btn_url = get_setting("leave_btn_url", vip_link or DEFAULT_LEAVE_BTN_URL).strip()
        if is_valid_url(leave_btn_url):
            rows.append([InlineKeyboardButton(leave_btn_text, url=leave_btn_url)])

    if is_valid_url(vip_link):
        rows.append([InlineKeyboardButton("👑 Join VIP Channel", url=vip_link)])
    if is_valid_url(reg_link):
        rows.append([InlineKeyboardButton("📝 Registration Link", url=reg_link)])
    if is_valid_url(panel_link):
        rows.append([InlineKeyboardButton("🎯 Sure Shot Panel", url=panel_link)])
    if is_valid_url(admin_link):
        rows.append([InlineKeyboardButton("💬 Contact Admin", url=admin_link)])

    return InlineKeyboardMarkup(rows)


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "📩 Broadcast Leave to Left Users",
                    callback_data="broadcast_leave_left",
                )
            ],
            [
                InlineKeyboardButton(
                    "🚀 Broadcast Leave to All Started Users",
                    callback_data="broadcast_leave_started",
                )
            ],
            [
                InlineKeyboardButton(
                    "📋 View Left Users List", callback_data="view_left_users"
                ),
                InlineKeyboardButton(
                    "👥 Start Users Stats", callback_data="start_users_stats"
                ),
            ],
            [
                InlineKeyboardButton(
                    "✏️ Edit Welcome Msg", callback_data="edit_welcome_msg"
                ),
                InlineKeyboardButton(
                    "✏️ Edit Leave Msg", callback_data="edit_leave_msg"
                ),
            ],
            [
                InlineKeyboardButton(
                    "🔘 Edit Leave Button Text", callback_data="edit_leave_btn_text"
                ),
                InlineKeyboardButton(
                    "🔗 Edit Leave Button Link", callback_data="edit_leave_btn_url"
                ),
            ],
            [
                InlineKeyboardButton(
                    "👑 Set VIP Channel", callback_data="edit_vip_link"
                ),
                InlineKeyboardButton(
                    "🔗 Edit Reg Link", callback_data="edit_reg_link"
                ),
            ],
            [
                InlineKeyboardButton(
                    "🔗 Edit Panel Link", callback_data="edit_panel_link"
                ),
                InlineKeyboardButton(
                    "🔗 Edit Contact Admin Link", callback_data="edit_admin_link"
                ),
            ],
            [
                InlineKeyboardButton(
                    "❌ Cancel Edit", callback_data="cancel_edit"
                ),
            ],
        ]
    )


async def send_safe_html(
    bot, chat_id: int, text: str, reply_markup=None
) -> None:
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=ParseMode.HTML,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except BadRequest as exc:
        err_msg = str(exc).lower()
        if "custom emoji" in err_msg or "parse entities" in err_msg:
            logger.warning("Custom emoji fallback triggered: %s", exc)
            cleaned = strip_custom_emoji_tags(text)
            await bot.send_message(
                chat_id=chat_id,
                text=cleaned,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        else:
            raise


async def send_chunked_text(bot, chat_id: int, text: str) -> None:
    max_len = 3900
    if len(text) <= max_len:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        return

    lines = text.splitlines()
    chunk = ""
    for line in lines:
        candidate = f"{chunk}\n{line}" if chunk else line
        if len(candidate) > max_len:
            if chunk:
                await bot.send_message(
                    chat_id=chat_id,
                    text=chunk,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
            chunk = line
        else:
            chunk = candidate

    if chunk:
        await bot.send_message(
            chat_id=chat_id,
            text=chunk,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )


def admin_summary_text() -> str:
    started_count = len(get_started_users())
    left_rows = get_left_users()
    left_count = len(left_rows)
    pending_left = sum(1 for r in left_rows if r[4] == 0)
    vip_link = html.escape(get_setting("vip_link", DEFAULT_VIP_LINK))
    leave_btn_text = html.escape(get_setting("leave_btn_text", DEFAULT_LEAVE_BTN_TEXT))
    leave_btn_url = html.escape(get_setting("leave_btn_url", DEFAULT_LEAVE_BTN_URL))
    return (
        "<b>🛠 Admin Panel — VIPUL X TRADER VIP</b>\n\n"
        f"• Channel ID: <code>{GROUP_ID}</code>\n"
        f"• VIP Channel Link: <code>{vip_link}</code>\n"
        f"• Leave Button: <b>{leave_btn_text}</b> -> <code>{leave_btn_url}</code>\n"
        f"• Total Started Users: <b>{started_count}</b>\n"
        f"• Recorded Left Users: <b>{left_count}</b> (Pending: <b>{pending_left}</b>)\n\n"
        "नीचे दिए गए बटन से मैसेज, लेफ्ट यूज़र बटन, लिंक्स या ब्रॉडकास्ट मैनेज करें:"
    )


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    if not user or not chat or chat.type != "private":
        return

    record_started_user(user.id, user.first_name or "Member", user.username)

    if user.id == ADMIN_ID:
        await update.message.reply_text(
            admin_summary_text(),
            parse_mode=ParseMode.HTML,
            reply_markup=admin_panel_keyboard(),
        )
    else:
        welcome_tpl = get_setting("welcome_message", DEFAULT_WELCOME_MESSAGE)
        msg_text = format_template(welcome_tpl, user.first_name or "Member")
        await send_safe_html(
            context.bot,
            chat_id=user.id,
            text=msg_text,
            reply_markup=build_action_keyboard(include_leave_button=False),
        )


async def admin_panel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != ADMIN_ID:
        return
    await update.message.reply_text(
        admin_summary_text(),
        parse_mode=ParseMode.HTML,
        reply_markup=admin_panel_keyboard(),
    )


async def broadcast_leave_to_left_users(
    context: ContextTypes.DEFAULT_TYPE, notify_chat_id: int
) -> None:
    left_rows = get_left_users()
    if not left_rows:
        await context.bot.send_message(
            chat_id=notify_chat_id,
            text="अभी तक कोई Left User रिकॉर्ड नहीं हुआ है।",
        )
        return

    leave_tpl = get_setting("leave_message", DEFAULT_LEAVE_MESSAGE)
    keyboard = build_action_keyboard(include_leave_button=True)

    sent = 0
    blocked_or_no_dm = 0
    other_failed = 0

    for user_id, first_name, _username, _left_at, _leave_sent, _rewelcomed in left_rows:
        text = format_template(leave_tpl, first_name)
        try:
            await send_safe_html(
                context.bot,
                chat_id=user_id,
                text=text,
                reply_markup=keyboard,
            )
            mark_leave_sent(user_id)
            sent += 1
            await asyncio.sleep(0.05)
        except Forbidden:
            blocked_or_no_dm += 1
            logger.info("Cannot DM left user %s (no /start or blocked)", user_id)
        except TelegramError as exc:
            other_failed += 1
            logger.warning("Leave broadcast failed for left user %s: %s", user_id, exc)

    await context.bot.send_message(
        chat_id=notify_chat_id,
        text=(
            "<b>📩 Left Users Broadcast पूरा हुआ</b>\n\n"
            f"• कुल Left Users: <b>{len(left_rows)}</b>\n"
            f"• सफलतापूर्वक भेजा गया: <b>{sent}</b>\n"
            f"• DM बंद / /start नहीं किया: <b>{blocked_or_no_dm}</b>\n"
            f"• अन्य एरर: <b>{other_failed}</b>"
        ),
        parse_mode=ParseMode.HTML,
    )


async def broadcast_leave_to_started_users(
    context: ContextTypes.DEFAULT_TYPE, notify_chat_id: int
) -> None:
    users = get_started_users()
    if not users:
        await context.bot.send_message(
            chat_id=notify_chat_id,
            text="अभी तक किसी भी यूज़र ने बॉट को /start नहीं किया है।",
        )
        return

    leave_tpl = get_setting("leave_message", DEFAULT_LEAVE_MESSAGE)
    keyboard = build_action_keyboard(include_leave_button=True)

    sent = 0
    failed = 0

    for user_id, first_name, _username, _started_at in users:
        text = format_template(leave_tpl, first_name)
        try:
            await send_safe_html(
                context.bot,
                chat_id=user_id,
                text=text,
                reply_markup=keyboard,
            )
            mark_leave_sent(user_id)
            sent += 1
            await asyncio.sleep(0.05)
        except Forbidden:
            failed += 1
        except TelegramError as exc:
            failed += 1
            logger.warning("Broadcast failed for %s: %s", user_id, exc)

    await context.bot.send_message(
        chat_id=notify_chat_id,
        text=(
            "<b>📢 Leave Message Broadcast (All Started Users) पूरा हुआ</b>\n\n"
            f"• कुल /start Users: <b>{len(users)}</b>\n"
            f"• सफलतापूर्वक भेजा गया: <b>{sent}</b>\n"
            f"• नहीं भेजा जा सका: <b>{failed}</b>"
        ),
        parse_mode=ParseMode.HTML,
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.from_user or not query.message:
        return

    if query.from_user.id != ADMIN_ID:
        await query.answer("केवल Admin ही इस विकल्प का उपयोग कर सकता है।", show_alert=True)
        return

    await query.answer()
    data = query.data or ""
    chat_id = query.message.chat_id

    if data == "cancel_edit":
        context.user_data.pop("awaiting_input", None)
        await context.bot.send_message(
            chat_id=chat_id,
            text="✅ एडिट मोड कैंसिल कर दिया गया है।",
            reply_markup=admin_panel_keyboard(),
        )
        return

    if data == "start_users_stats":
        users = get_started_users()
        if not users:
            await context.bot.send_message(
                chat_id=chat_id,
                text="📊 अभी तक किसी यूज़र का /start रिकॉर्ड नहीं है।",
            )
            return

        lines = [f"<b>👥 Started Users ({len(users)})</b>\n"]
        for idx, (uid, fname, uname, s_at) in enumerate(users[:100], start=1):
            u_str = f"@{html.escape(uname)}" if uname else "No username"
            lines.append(
                f"{idx}. <b>{html.escape(fname)}</b> ({u_str}) — <code>{uid}</code> | <i>{html.escape(s_at)}</i>"
            )
        if len(users) > 100:
            lines.append(f"\n...और {len(users) - 100} users।")

        await send_chunked_text(context.bot, chat_id, "\n".join(lines))
        return

    if data == "view_left_users":
        left_list = get_left_users()
        if not left_list:
            await context.bot.send_message(
                chat_id=chat_id,
                text="📋 अभी तक कोई Left User रिकॉर्ड नहीं हुआ है।",
            )
            return

        lines = [f"<b>📋 Left Users List ({len(left_list)})</b>\n"]
        for idx, (uid, fname, uname, l_at, l_sent, re_wel) in enumerate(left_list, start=1):
            u_str = f"@{html.escape(uname)}" if uname else "No username"
            sent_badge = "Leave Sent ✅" if l_sent else "Pending ⏳"
            re_badge = " | Rejoined & Welcomed 🎉" if re_wel else ""
            lines.append(
                f"{idx}. <b>{html.escape(fname)}</b> ({u_str}) — <code>{uid}</code>\n"
                f"    🕒 {html.escape(l_at)} | {sent_badge}{re_badge}"
            )

        await send_chunked_text(context.bot, chat_id, "\n".join(lines))
        return

    if data == "broadcast_leave_left":
        await context.bot.send_message(
            chat_id=chat_id,
            text="⏳ सभी Left Users को Leave Message भेजा जा रहा है...",
        )
        await broadcast_leave_to_left_users(context, chat_id)
        return

    if data == "broadcast_leave_started":
        await context.bot.send_message(
            chat_id=chat_id,
            text="⏳ सभी /start users को Leave Message भेजा जा रहा है...",
        )
        await broadcast_leave_to_started_users(context, chat_id)
        return

    prompts = {
        "edit_welcome_msg": (
            "welcome_message",
            "✏️ नया <b>Welcome Message</b> भेजें (HTML और <code>{first_name}</code> इस्तेमाल कर सकते हैं):",
        ),
        "edit_leave_msg": (
            "leave_message",
            "✏️ नया <b>Leave Message</b> भेजें (HTML, <code>{first_name}</code> और <code>&lt;tg-emoji&gt;</code> इस्तेमाल कर सकते हैं):",
        ),
        "edit_leave_btn_text": (
            "leave_btn_text",
            "🔘 <b>Leave Button</b> का नया नाम/टेक्स्ट भेजें (जैसे <code>🔥 Join VIP Channel Again</code>):",
        ),
        "edit_leave_btn_url": (
            "leave_btn_url",
            "🔗 <b>Leave Button</b> का नया लिंक भेजें (<code>https://...</code> से शुरू होना चाहिए):",
        ),
        "edit_vip_link": (
            "vip_link",
            "👑 नया <b>VIP Channel Link</b> भेजें (जैसे <code>https://t.me/+nQIMjGjxR6gzNDJl</code>):",
        ),
        "edit_reg_link": (
            "reg_link",
            "🔗 नया <b>Registration Link</b> भेजें (<code>https://...</code> से शुरू होना चाहिए):",
        ),
        "edit_panel_link": (
            "panel_link",
            "🔗 नया <b>Sure Shot Panel Link</b> भेजें (<code>https://...</code> से शुरू होना चाहिए):",
        ),
        "edit_admin_link": (
            "admin_link",
            "🔗 नया <b>Contact to Admin Link</b> भेजें (जैसे <code>https://t.me/myselfvipulkumar</code>):",
        ),
    }

    if data in prompts:
        setting_key, prompt_text = prompts[data]
        context.user_data["awaiting_input"] = setting_key
        current_val = get_setting(setting_key, "")
        await context.bot.send_message(
            chat_id=chat_id,
            text=(
                f"{prompt_text}\n\n"
                f"<b>वर्तमान मान:</b>\n<code>{html.escape(current_val)}</code>"
            ),
            parse_mode=ParseMode.HTML,
        )


async def handle_admin_text_input(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    user = update.effective_user
    chat = update.effective_chat
    msg = update.effective_message
    if not user or not chat or not msg or chat.type != "private":
        return

    if user.id != ADMIN_ID:
        return

    setting_key = context.user_data.get("awaiting_input")
    if not setting_key:
        return

    raw_text = (msg.text or "").strip()
    if not raw_text:
        await msg.reply_text("⚠️ खाली टेक्स्ट मान्य नहीं है। कृपया सही टेक्स्ट या लिंक भेजें।")
        return

    url_keys = {"leave_btn_url", "vip_link", "reg_link", "panel_link", "admin_link"}
    if setting_key in url_keys and not is_valid_url(raw_text):
        await msg.reply_text(
            "⚠️ लिंक <code>https://</code>, <code>http://</code> या <code>tg://</code> से शुरू होना चाहिए। कृपया दोबारा भेजें।",
            parse_mode=ParseMode.HTML,
        )
        return

    set_setting(setting_key, raw_text)
    context.user_data.pop("awaiting_input", None)

    await msg.reply_text(
        f"✅ <b>{html.escape(setting_key)}</b> सफलतापूर्वक अपडेट हो गया!",
        parse_mode=ParseMode.HTML,
        reply_markup=admin_panel_keyboard(),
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
        record_left_user(member.id, member.first_name or "Member", member.username)
        logger.info("Recorded left user %s (%s)", member.id, member.first_name)

    elif old_status in left_statuses and new_status in active_statuses:
        should_welcome, saved_name, _saved_uname = consume_leave_sent_for_rejoin(member.id)
        if should_welcome:
            display_name = member.first_name or saved_name or "Member"
            welcome_tpl = get_setting("welcome_message", DEFAULT_WELCOME_MESSAGE)
            welcome_text = format_template(welcome_tpl, display_name)
            try:
                await send_safe_html(
                    context.bot,
                    chat_id=member.id,
                    text=welcome_text,
                    reply_markup=build_action_keyboard(include_leave_button=False),
                )
                logger.info("Sent rejoin welcome DM to %s", member.id)
            except Forbidden:
                logger.info("Cannot DM rejoined user %s (no /start or blocked)", member.id)
            except TelegramError as exc:
                logger.warning("Failed rejoin welcome DM to %s: %s", member.id, exc)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Exception in bot: %s", context.error)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable missing.")

    init_db()
    start_health_server()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("admin", admin_panel_cmd))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, handle_admin_text_input)
    )
    app.add_handler(ChatMemberHandler(track_chat_member, ChatMemberHandler.CHAT_MEMBER))
    app.add_error_handler(error_handler)

    logger.info("Bot polling started...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
