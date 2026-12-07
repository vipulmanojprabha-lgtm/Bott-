import os
import json
import asyncio
from datetime import datetime, timezone, timedelta
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ChatJoinRequestHandler,
    ChatMemberHandler,
    ContextTypes,
)

IST = timezone(timedelta(hours=5, minutes=30))
DATA_FILE = "bot_data.json"


def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                data.setdefault("start_users", {})
                data.setdefault("left_users", {})
                data.setdefault("channel_id", os.getenv("CHANNEL_ID", "").strip())
                data.setdefault("welcome_msg", "👋 Welcome {name}! Aapka /start record ho gaya hai.")
                data.setdefault("farewell_msg", "😔 {name} channel se leave kar gaye hain.")
                return data
        except Exception:
            pass
    return {
        "start_users": {},
        "left_users": {},
        "channel_id": os.getenv("CHANNEL_ID", "").strip(),
        "welcome_msg": "👋 Welcome {name}! Aapka /start record ho gaya hai.",
        "farewell_msg": "😔 {name} channel se leave kar gaye hain.",
    }


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


BOT_DATA = load_data()


def get_admin_ids():
    raw = os.getenv("ADMIN_IDS", "")
    ids = set()
    for part in raw.split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            ids.add(int(part))
    return ids


def now_ist_str():
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
    uid = str(user.id)
    full_name = user.full_name or user.username or f"User {uid}"
    BOT_DATA["start_users"][uid] = {
        "id": user.id,
        "name": full_name,
        "username": user.username or "",
        "time": now_ist_str(),
    }
    save_data(BOT_DATA)

    msg = BOT_DATA["welcome_msg"].replace("{name}", full_name).replace("{id}", uid)
    await update.message.reply_text(msg)


async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req = update.chat_join_request
    if not req or not req.from_user:
        return
    user = req.from_user
    full_name = user.full_name or user.username or f"User {user.id}"
    try:
        await req.approve()
    except Exception:
        pass
    try:
        msg = BOT_DATA["welcome_msg"].replace("{name}", full_name).replace("{id}", str(user.id))
        await context.bot.send_message(chat_id=user.id, text=msg)
    except Exception:
        pass


async def handle_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cmu = update.chat_member
    if not cmu:
        return

    target_ch = str(BOT_DATA.get("channel_id") or "").strip()
    if target_ch and str(cmu.chat.id) != target_ch:
        return

    old_status = cmu.old_chat_member.status
    new_status = cmu.new_chat_member.status
    user = cmu.new_chat_member.user or cmu.old_chat_member.user
    if not user or user.is_bot:
        return

    uid = str(user.id)
    full_name = user.full_name or user.username or f"User {uid}"

    # Member joined
    if old_status in ("left", "kicked") and new_status in ("member", "administrator", "restricted"):
        BOT_DATA["left_users"].pop(uid, None)
        save_data(BOT_DATA)
        try:
            msg = BOT_DATA["welcome_msg"].replace("{name}", full_name).replace("{id}", uid)
            await context.bot.send_message(chat_id=user.id, text=msg)
        except Exception:
            pass

    # Member left / removed
    elif old_status in ("member", "administrator", "restricted") and new_status in ("left", "kicked"):
        BOT_DATA["left_users"][uid] = {
            "id": user.id,
            "name": full_name,
            "username": user.username or "",
            "time": now_ist_str(),
        }
        save_data(BOT_DATA)
        try:
            msg = BOT_DATA["farewell_msg"].replace("{name}", full_name).replace("{id}", uid)
            await context.bot.send_message(chat_id=user.id, text=msg)
        except Exception:
            pass


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return
    admin_ids = get_admin_ids()
    if admin_ids and user.id not in admin_ids:
        await update.message.reply_text("⛔ Aap admin nahi hain.")
        return

    args = context.args or []
    if not args:
        s_count = len(BOT_DATA["start_users"])
        l_count = len(BOT_DATA["left_users"])
        ch = BOT_DATA.get("channel_id") or "Not Set"
        text = (
            f"👑 *ADMIN PANEL*\n"
            f"• Start Users: *{s_count}*\n"
            f"• Left Users: *{l_count}*\n"
            f"• Channel ID: `{ch}`\n\n"
            f"*Commands:*\n"
            f"`/admin starts` — Start user list\n"
            f"`/admin lefts` — Left user list\n"
            f"`/admin setchannel -100...` — Set channel ID\n"
            f"`/admin setwelcome Naya text` — Welcome DM badlein\n"
            f"`/admin setfarewell Naya text` — Farewell DM badlein\n"
            f"`/admin broadcast Sabko message` — Sab start users ko DM\n"
            f"`/admin broadcast_left Left ko message` — Sirf left users ko DM"
        )
        await update.message.reply_text(text, parse_mode="Markdown")
        return

    sub = args[0].lower()

    if sub == "starts":
        items = list(BOT_DATA["start_users"].values())[-20:]
        if not items:
            await update.message.reply_text("Koi start user nahi mila.")
            return
        lines = [f"• {u['name']} (`{u['id']}`) — {u['time']}" for u in items]
        await update.message.reply_text("📋 *Start Users (Last 20):*\n" + "\n".join(lines), parse_mode="Markdown")

    elif sub == "lefts":
        items = list(BOT_DATA["left_users"].values())[-20:]
        if not items:
            await update.message.reply_text("Koi left user nahi mila.")
            return
        lines = [f"• {u['name']} (`{u['id']}`) — {u['time']}" for u in items]
        await update.message.reply_text("🚪 *Left Users (Last 20):*\n" + "\n".join(lines), parse_mode="Markdown")

    elif sub == "setchannel" and len(args) >= 2:
        BOT_DATA["channel_id"] = args[1].strip()
        save_data(BOT_DATA)
        await update.message.reply_text(f"✅ Channel ID set: `{BOT_DATA['channel_id']}`", parse_mode="Markdown")

    elif sub == "setwelcome" and len(args) >= 2:
        BOT_DATA["welcome_msg"] = " ".join(args[1:])
        save_data(BOT_DATA)
        await update.message.reply_text("✅ Welcome message update ho gaya.")

    elif sub == "setfarewell" and len(args) >= 2:
        BOT_DATA["farewell_msg"] = " ".join(args[1:])
        save_data(BOT_DATA)
        await update.message.reply_text("✅ Farewell message update ho gaya.")

    elif sub == "broadcast" and len(args) >= 2:
        msg = " ".join(args[1:])
        sent, failed = 0, 0
        for uid_str in list(BOT_DATA["start_users"].keys()):
            try:
                await context.bot.send_message(chat_id=int(uid_str), text=msg)
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed += 1
        await update.message.reply_text(f"📢 Broadcast done. Sent: {sent}, Failed: {failed}")

    elif sub == "broadcast_left" and len(args) >= 2:
        msg = " ".join(args[1:])
        sent, failed = 0, 0
        for uid_str in list(BOT_DATA["left_users"].keys()):
            try:
                await context.bot.send_message(chat_id=int(uid_str), text=msg)
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed += 1
        await update.message.reply_text(f"📢 Left Broadcast done. Sent: {sent}, Failed: {failed}")

    else:
        await update.message.reply_text("⚠️ Galat command format. Sirf `/admin` likh kar commands dekhein.", parse_mode="Markdown")


def main():
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN environment variable set nahi hai!")

    app = ApplicationBuilder().token(token).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(ChatJoinRequestHandler(handle_join_request))
    app.add_handler(ChatMemberHandler(handle_chat_member, ChatMemberHandler.CHAT_MEMBER))

    print("Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
