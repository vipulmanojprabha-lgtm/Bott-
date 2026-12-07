import html
import os
import sqlite3
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ================= CONFIG =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
GROUP_ID_RAW = os.getenv("GROUP_ID", "").strip()
GROUP_ID = int(GROUP_ID_RAW) if GROUP_ID_RAW else None
VIP_GROUP_LINK_ENV = os.getenv("VIP_GROUP_LINK", "").strip()
DB_FILE = "bot_data.db"

DEFAULT_WELCOME_MSG = (
    "👋 क्या हाल है, {user_name} भाई!\n\n"
    "🔥 Welcome To VIPUL X TRADER VIP GROUP!\n\n"
    "हमारे VIP Group में आपका स्वागत है। यहाँ आपको बेहतरीन Trading Signals और High-Quality Predictions देखने को मिलेंगे।\n\n"
    "हमारा मकसद है कि आप बेहतर Trading Decisions ले सकें और लगातार सीखते हुए आगे बढ़ें। ❤️\n\n"
    "👇 नीचे दिए गए VIP GROUP बटन पर क्लिक करके हमारे VIP Group से जुड़ जाइए!"
)

DEFAULT_FAREWELL_MSG = (
    "👋 क्या हाल है, {user_name} भाई!\n\n"
    "आपने शायद गलती से हमारा VIP Group Leave कर दिया है। 😢\n\n"
    "कोई बात नहीं! मैं नीचे दोबारा VIP Group का लिंक दे रहा हूँ।\n\n"
    "🔥 एक बार फिर से Join कर लीजिए और हमारे VIP Group के Trading Signals और Predictions का फायदा उठाइए।\n\n"
    "👇 नीचे दिए गए बटन पर क्लिक करके वापस आ जाइए!"
)


# ================= DATABASE =================
def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS started_users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            started_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS left_users (
            user_id INTEGER PRIMARY KEY,
            first_name TEXT,
            username TEXT,
            left_at TEXT DEFAULT CURRENT_TIMESTAMP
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
        "register_link": VIP_GROUP_LINK_ENV or "https://t.me/+nQIMjGjxR6gzNDJl",
        "panel_link": "https://t.me/myselfvipulkumar",
        "admin_link": "https://t.me/myselfvipulkumar",
        "welcome_msg": DEFAULT_WELCOME_MSG,
        "farewell_msg": DEFAULT_FAREWELL_MSG,
    }

    for k, v in defaults.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()


def get_setting(key: str) -> str:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else ""


def set_setting(key: str, value: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()
    conn.close()


def add_started_user(user_id: int, first_name: str, username: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO started_users (user_id, first_name, username)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            first_name = excluded.first_name,
            username = excluded.username
        """,
        (user_id, first_name or "", username or ""),
    )
    cur.execute("DELETE FROM left_users WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def add_left_user(user_id: int, first_name: str, username: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO left_users (user_id, first_name, username)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            first_name = excluded.first_name,
            username = excluded.username,
            left_at = CURRENT_TIMESTAMP
        """,
        (user_id, first_name or "", username or ""),
    )
    conn.commit()
    conn.close()


def get_started_users():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id, first_name, username FROM started_users ORDER BY started_at DESC")
    rows = cur.fetchall()
    conn.close()
    return rows


def get_left_users():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT user_id, first_name, username, left_at FROM left_users ORDER BY left_at DESC")
    rows = cur.fetchall()
    conn.close()
    return rows


def is_admin(user_id: int) -> bool:
    return ADMIN_ID != 0 and user_id == ADMIN_ID


# ================= KEYBOARDS & MESSAGE FORMATTERS =================
def get_vip_group_url() -> str:
    if VIP_GROUP_LINK_ENV.startswith(("http://", "https://")):
        return VIP_GROUP_LINK_ENV
    stored = get_setting("register_link").strip()
    if stored.startswith(("http://", "https://")):
        return stored
    return "https://t.me/+nQIMjGjxR6gzNDJl"


def build_welcome_keyboard() -> InlineKeyboardMarkup:
    vip_url = get_vip_group_url()
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("🔐 JOIN VIP GROUP", url=vip_url)]]
    )


def build_farewell_keyboard() -> InlineKeyboardMarkup:
    vip_url = get_vip_group_url()
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❤️ REJOIN VIP GROUP", url=vip_url)]]
    )


def build_action_keyboard() -> InlineKeyboardMarkup:
    register_url = get_vip_group_url()
    panel_url = get_setting("panel_link").strip()
    admin_url = get_setting("admin_link").strip()

    rows = []
    top_row = []
    if panel_url.startswith(("http://", "https://")):
        top_row.append(InlineKeyboardButton("⚡ 𝐒𝐮𝐫𝐞𝐒𝐡𝐨𝐭 𝐏𝐚𝐧𝐞𝐥 🔥", url=panel_url))
    if register_url.startswith(("http://", "https://")):
        top_row.append(InlineKeyboardButton("🔐 JOIN VIP GROUP", url=register_url))
    if top_row:
        rows.append(top_row)

    if admin_url.startswith(("http://", "https://")):
        rows.append([InlineKeyboardButton("🛡️ 𝐒𝐮𝐩𝐩𝐨𝐫𝐭 / 𝐀𝐝𝐦𝐢𝐧 📞", url=admin_url)])

    return InlineKeyboardMarkup(rows)


def build_admin_panel_keyboard() -> InlineKeyboardMarkup:
    started_count = len(get_started_users())
    left_count = len(get_left_users())

    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"📋 𝐒𝐭𝐚𝐫𝐭 𝐔𝐬𝐞𝐫𝐬 ({started_count})", callback_data="admin_start_list"),
                InlineKeyboardButton(f"🚪 𝐋𝐞𝐟𝐭 𝐔𝐬𝐞𝐫𝐬 ({left_count})", callback_data="admin_left_list"),
            ],
            [
                InlineKeyboardButton("👋 𝐄𝐝𝐢𝐭 𝐖𝐞𝐥𝐜𝐨𝐦𝐞", callback_data="set_welcome_msg"),
                InlineKeyboardButton("💔 𝐄𝐝𝐢𝐭 𝐅𝐚𝐫𝐞𝐰𝐞𝐥𝐥", callback_data="set_farewell_msg"),
            ],
            [
                InlineKeyboardButton("🟢 𝐒𝐞𝐭 𝐕𝐈𝐏 𝐆𝐫𝐨𝐮𝐩 𝐋𝐢𝐧𝐤", callback_data="set_register_link"),
                InlineKeyboardButton("⚡ 𝐒𝐞𝐭 𝐏𝐚𝐧𝐞𝐥 𝐋𝐢𝐧𝐤", callback_data="set_panel_link"),
            ],
            [
                InlineKeyboardButton("🛡️ 𝐒𝐞𝐭 𝐀𝐝𝐦𝐢𝐧 𝐋𝐢𝐧𝐤", callback_data="set_admin_link"),
                InlineKeyboardButton("📣 𝐁𝐫𝐨𝐚𝐝𝐜𝐚𝐬𝐭 𝐀𝐥𝐥", callback_data="start_broadcast"),
            ],
            [
                InlineKeyboardButton("🧪 𝐓𝐞𝐬𝐭 𝐖𝐞𝐥𝐜𝐨𝐦𝐞 & 𝐅𝐚𝐫𝐞𝐰𝐞𝐥𝐥", callback_data="preview_farewell"),
            ],
        ]
    )


def format_custom_message(template: str, first_name: str, username: str) -> str:
    clean_first_name = (first_name or "").strip() or (username or "").strip() or "Dost"
    safe_user_name = html.escape(clean_first_name)
    safe_user = f"@{html.escape(username)}" if username else safe_user_name
    return (
        template.replace("{user_name}", safe_user_name)
        .replace("{name}", safe_user_name)
        .replace("{username}", safe_user)
    )


async def send_welcome_for_member(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user):
    if not user or user.is_bot:
        return

    welcome_tpl = get_setting("welcome_msg") or DEFAULT_WELCOME_MSG
    welcome_text = format_custom_message(welcome_tpl, user.first_name or "", user.username or "")
    keyboard = build_welcome_keyboard()

    # Pehle user ke DM mein bhejne ka try karein; DM block/unavailable ho to group mein bhejein
    try:
        await context.bot.send_message(
            chat_id=user.id,
            text=welcome_text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    except Exception:
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=welcome_text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
                disable_web_page_preview=True,
            )
        except Exception:
            pass


async def send_farewell_for_member(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user):
    if not user or user.is_bot:
        return

    add_left_user(user.id, user.first_name or "", user.username or "")
    farewell_tpl = get_setting("farewell_msg") or DEFAULT_FAREWELL_MSG
    farewell_text = format_custom_message(farewell_tpl, user.first_name or "", user.username or "")
    keyboard = build_farewell_keyboard()

    # Bot ke zariye user ko DM bhejne ka try karein; DM possible na ho to group mein fallback bhejein
    try:
        await context.bot.send_message(
            chat_id=user.id,
            text=farewell_text,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    except Exception:
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=farewell_text,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
                disable_web_page_preview=True,
            )
        except Exception:
            pass


# ================= HANDLERS =================
async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    user = update.effective_user
    add_started_user(user.id, user.first_name or "", user.username or "")

    welcome_tpl = get_setting("welcome_msg") or DEFAULT_WELCOME_MSG
    text = format_custom_message(welcome_tpl, user.first_name or "", user.username or "")

    await update.message.reply_text(
        text=text,
        parse_mode=ParseMode.HTML,
        reply_markup=build_welcome_keyboard(),
        disable_web_page_preview=True,
    )


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Yeh panel sirf Admin ke liye hai.")
        return

    context.user_data.pop("awaiting_input", None)
    await update.message.reply_text(
        "🎛️ <b>Admin Control Panel</b>\n"
        "Yahan se aap Start Users list, Left Users list, Links, Welcome/Farewell message aur Broadcast manage kar sakte hain.\n\n"
        "💡 <i>Custom Emoji Tip:</i> Message mein <code>&lt;tg-emoji emoji-id=\"YOUR_EMOJI_ID\"&gt;🔥&lt;/tg-emoji&gt;</code> likhein.",
        parse_mode=ParseMode.HTML,
        reply_markup=build_admin_panel_keyboard(),
    )


async def track_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.chat_member:
        return

    cm = update.chat_member
    if GROUP_ID is not None and cm.chat.id != GROUP_ID:
        return

    old_status = cm.old_chat_member.status
    new_status = cm.new_chat_member.status
    user = cm.new_chat_member.user

    if not user or user.is_bot:
        return

    non_member_statuses = {ChatMemberStatus.LEFT, ChatMemberStatus.BANNED}
    active_statuses = {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.OWNER,
        ChatMemberStatus.RESTRICTED,
    }

    # Naya member VIP Group mein join hua
    if old_status in non_member_statuses and new_status in active_statuses:
        await send_welcome_for_member(context, cm.chat.id, user)

    # Member ne VIP Group leave kiya ya remove/ban hua
    elif old_status in active_statuses and new_status in non_member_statuses:
        await send_farewell_for_member(context, cm.chat.id, user)


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return

    await query.answer()

    if not is_admin(query.from_user.id):
        await query.message.reply_text("⛔ Sirf Admin hi is button ka use kar sakta hai.")
        return

    data = query.data

    if data == "admin_start_list":
        users = get_started_users()
        if not users:
            await query.message.reply_text("📭 Abhi tak kisi user ne bot ko /start nahi kiya hai.")
            return

        lines = [f"📋 <b>Start Click Users List ({len(users)}):</b>\n"]
        for idx, (uid, fname, uname) in enumerate(users, start=1):
            safe_name = html.escape(fname or "No Name")
            u_str = f"@{html.escape(uname)}" if uname else "No Username"
            lines.append(f"{idx}. {safe_name} ({u_str}) — <code>{uid}</code>")

        chunk = ""
        for line in lines:
            if len(chunk) + len(line) + 1 > 3900:
                await query.message.reply_text(chunk, parse_mode=ParseMode.HTML)
                chunk = line + "\n"
            else:
                chunk += line + "\n"
        if chunk.strip():
            await query.message.reply_text(chunk, parse_mode=ParseMode.HTML)

    elif data == "admin_left_list":
        users = get_left_users()
        if not users:
            await query.message.reply_text("✅ Abhi tak kisi user ne group leave nahi kiya hai.")
            return

        lines = [f"🚪 <b>Group Leave Users List ({len(users)}):</b>\n"]
        for idx, (uid, fname, uname, left_at) in enumerate(users, start=1):
            safe_name = html.escape(fname or "No Name")
            u_str = f"@{html.escape(uname)}" if uname else "No Username"
            lines.append(f"{idx}. {safe_name} ({u_str}) — <code>{uid}</code>\n    🕒 <i>{html.escape(str(left_at))}</i>")

        chunk = ""
        for line in lines:
            if len(chunk) + len(line) + 1 > 3900:
                await query.message.reply_text(chunk, parse_mode=ParseMode.HTML)
                chunk = line + "\n"
            else:
                chunk += line + "\n"
        if chunk.strip():
            await query.message.reply_text(chunk, parse_mode=ParseMode.HTML)

    elif data == "set_welcome_msg":
        context.user_data["awaiting_input"] = "welcome_msg"
        await query.message.reply_text(
            "✍️ Apna naya <b>Welcome Message</b> bhejein.\n"
            "Aap <code>{user_name}</code>, <code>{username}</code> aur "
            "<code>&lt;tg-emoji emoji-id=\"ID\"&gt;🔥&lt;/tg-emoji&gt;</code> use kar sakte hain.",
            parse_mode=ParseMode.HTML,
        )

    elif data == "set_farewell_msg":
        context.user_data["awaiting_input"] = "farewell_msg"
        await query.message.reply_text(
            "✍️ Apna naya <b>Farewell Message</b> bhejein.\n"
            "Aap <code>{user_name}</code>, <code>{username}</code> aur "
            "<code>&lt;tg-emoji emoji-id=\"ID\"&gt;💔&lt;/tg-emoji&gt;</code> use kar sakte hain.",
            parse_mode=ParseMode.HTML,
        )

    elif data == "set_register_link":
        context.user_data["awaiting_input"] = "register_link"
        await query.message.reply_text("🟢 Naya <b>VIP Group Link</b> (https://...) bhejein:", parse_mode=ParseMode.HTML)

    elif data == "set_panel_link":
        context.user_data["awaiting_input"] = "panel_link"
        await query.message.reply_text("⚡ Naya <b>SureShot Panel Link</b> (https://...) bhejein:", parse_mode=ParseMode.HTML)

    elif data == "set_admin_link":
        context.user_data["awaiting_input"] = "admin_link"
        await query.message.reply_text("🛡️ Naya <b>Support / Admin Link</b> (https://...) bhejein:", parse_mode=ParseMode.HTML)

    elif data == "start_broadcast":
        context.user_data["awaiting_input"] = "broadcast_msg"
        await query.message.reply_text(
            "📣 Jo message sabhi Start Users ko bot ke through bhejna hai, woh abhi bhejein.\n"
            "Custom emoji tags (<code>&lt;tg-emoji emoji-id=\"ID\"&gt;⚡&lt;/tg-emoji&gt;</code>) bhi kaam karenge.",
            parse_mode=ParseMode.HTML,
        )

    elif data == "preview_farewell":
        sample_name = query.from_user.first_name or "Vipul"
        sample_user = query.from_user.username or "myselfvipulkumar"
        welcome_text = format_custom_message(
            get_setting("welcome_msg") or DEFAULT_WELCOME_MSG, sample_name, sample_user
        )
        farewell_text = format_custom_message(
            get_setting("farewell_msg") or DEFAULT_FAREWELL_MSG, sample_name, sample_user
        )
        await query.message.reply_text(
            welcome_text,
            parse_mode=ParseMode.HTML,
            reply_markup=build_welcome_keyboard(),
            disable_web_page_preview=True,
        )
        await query.message.reply_text(
            farewell_text,
            parse_mode=ParseMode.HTML,
            reply_markup=build_farewell_keyboard(),
            disable_web_page_preview=True,
        )


async def text_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.effective_user:
        return

    if not is_admin(update.effective_user.id):
        return

    mode = context.user_data.get("awaiting_input")
    if not mode:
        return

    raw_text = update.message.text or ""
    context.user_data.pop("awaiting_input", None)

    if mode in {"welcome_msg", "farewell_msg"}:
        set_setting(mode, raw_text)
        label = "Welcome Message" if mode == "welcome_msg" else "Farewell Message"
        await update.message.reply_text(
            f"✅ <b>{label} update ho gaya!</b>\n\n<b>Preview:</b>\n{raw_text}",
            parse_mode=ParseMode.HTML,
            reply_markup=build_admin_panel_keyboard(),
        )

    elif mode in {"register_link", "panel_link", "admin_link"}:
        clean_url = raw_text.strip()
        if not clean_url.startswith(("http://", "https://")):
            await update.message.reply_text(
                "❌ Link <code>https://</code> ya <code>http://</code> se shuru hona chahiye. Dobara `/admin` se try karein.",
                parse_mode=ParseMode.HTML,
            )
            return
        set_setting(mode, clean_url)
        await update.message.reply_text(
            f"✅ Link update ho gaya:\n<code>{html.escape(clean_url)}</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=build_admin_panel_keyboard(),
        )

    elif mode == "broadcast_msg":
        users = get_started_users()
        sent = 0
        failed = 0
        kb = build_action_keyboard()

        for uid, fname, uname in users:
            personalized = format_custom_message(raw_text, fname or "", uname or "")
            try:
                await context.bot.send_message(
                    chat_id=uid,
                    text=personalized,
                    parse_mode=ParseMode.HTML,
                    reply_markup=kb,
                    disable_web_page_preview=True,
                )
                sent += 1
            except Exception:
                failed += 1

        await update.message.reply_text(
            f"📣 <b>Broadcast Complete!</b>\n"
            f"✅ Sent via Bot: <b>{sent}</b>\n"
            f"❌ Failed: <b>{failed}</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=build_admin_panel_keyboard(),
        )


def main():
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN missing hai! Environment variable ya .env mein BOT_TOKEN set karein.")

    init_db()
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(ChatMemberHandler(track_chat_member, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler))

    print("Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
  
