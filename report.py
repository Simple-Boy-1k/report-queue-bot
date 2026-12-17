import logging
import threading
import telebot
from telebot.apihelper import ApiTelegramException
import config
import ui
from db import Database

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
config.validate_config()

bot = telebot.TeleBot(config.BOT_TOKEN, parse_mode="HTML", threaded=True)
db = Database(config.MONGO_URI, config.DB_NAME)
user_states = {}
state_lock = threading.Lock()

def is_owner(user_id: int) -> bool:
    return int(user_id) == config.OWNER_ID

def set_state(user_id: int, data: dict) -> None:
    with state_lock:
        user_states[user_id] = data

def get_state(user_id: int):
    with state_lock:
        return user_states.get(user_id)

def pop_state(user_id: int):
    with state_lock:
        return user_states.pop(user_id, None)

def safe_edit(call, text: str, reply_markup=None) -> None:
    try:
        if call.message.photo:
            bot.edit_message_caption(
                chat_id=call.message.chat.id, message_id=call.message.message_id,
                caption=text, reply_markup=reply_markup,
            )
        else:
            bot.edit_message_text(
                chat_id=call.message.chat.id, message_id=call.message.message_id,
                text=text, reply_markup=reply_markup, disable_web_page_preview=True,
            )
    except ApiTelegramException as exc:
        if "message is not modified" not in str(exc).lower():
            logging.warning("Edit fail: %s", exc)

def home_text(first_name: str) -> str:
    mode = "MongoDB" if db.use_mongo else "Local JSON"
    return (
        "<b>ʀᴇᴘᴏʀᴛ ɪɴᴛᴀᴋᴇ & ʀᴇᴠɪᴇᴡ ʙᴏᴛ</b>\n"
        f"<blockquote>Welcome <b>{ui.esc(first_name)}</b>!\n"
        "Suspicious group, message ya screenshot submit karo.\n"
        "Admin verify karke log channel mein track karega.\n"
        f"<b>Storage:</b> {mode}</blockquote>"
    )

def admin_stats_text() -> str:
    s = db.get_stats()
    mode = "MongoDB" if db.use_mongo else "Local JSON"
    return (
        "<b>ᴏᴡɴᴇʀ ᴘᴀɴᴇʟ</b>\n<blockquote>"
        f"<b>Total Reports:</b> {s['total']}\n<b>Pending:</b> {s['pending']}\n"
        f"<b>Verified:</b> {s['verified']}\n<b>Rejected:</b> {s['rejected']}\n"
        f"<b>Users:</b> {s['users']}\n<b>Storage:</b> {mode}</blockquote>"
    )

def send_report_to_log(report: dict) -> None:
    if config.LOG_CHANNEL_ID == 0:
        return
    card, kb = ui.format_report_card(report), ui.review_kb(report, include_actions=True)
    try:
        if report.get("evidence_file_id"):
            bot.send_photo(config.LOG_CHANNEL_ID, report["evidence_file_id"], caption=card, reply_markup=kb)
        else:
            bot.send_message(config.LOG_CHANNEL_ID, card, reply_markup=kb, disable_web_page_preview=True)
    except Exception as exc:
        logging.error("Log channel send error: %s", exc)

def track_user(message) -> None:
    u = message.from_user
    if u:
        db.add_user(u.id, u.username or "", u.first_name or "")

@bot.message_handler(commands=["start"])
def cmd_start(message):
    track_user(message)
    pop_state(message.from_user.id)
    bot.send_message(
        message.chat.id, home_text(message.from_user.first_name or "User"),
        reply_markup=ui.main_menu_kb(is_owner(message.from_user.id)),
    )

@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    pop_state(message.from_user.id)
    bot.send_message(
        message.chat.id, "Active report draft cancel ho gaya.",
        reply_markup=ui.main_menu_kb(is_owner(message.from_user.id)),
    )

@bot.message_handler(commands=["report"])
def cmd_report(message):
    track_user(message)
    set_state(message.from_user.id, {"step": "category"})
    bot.send_message(message.chat.id, "<b>Step 1/4:</b> Report category select karo:", reply_markup=ui.category_kb())

@bot.message_handler(commands=["myreports"])
def cmd_myreports(message):
    track_user(message)
    items = db.get_user_reports(message.from_user.id, limit=5)
    if not items:
        bot.send_message(message.chat.id, "Tumne abhi tak koi report submit nahi ki.")
        return
    lines = ["<b>ᴛᴜᴍʜᴀʀɪ ʀᴇᴄᴇɴᴛ ʀᴇᴘᴏʀᴛꜱ</b>\n<blockquote>"]
    for r in items:
        lines.append(f"• <b>#RPT-{r['report_id']}</b> — {ui.esc(ui.STATUS_LABELS.get(r['status'], r['status']))} ({ui.esc(r['category'])})")
    lines.append("</blockquote>")
    bot.send_message(message.chat.id, "\n".join(lines))

@bot.message_handler(commands=["status"])
def cmd_status(message):
    track_user(message)
    parts = (message.text or "").split()
    if len(parts) < 2:
        bot.send_message(message.chat.id, "Use: <code>/status 1</code> (ticket number dalo).")
        return
    raw_id = parts[1].upper().replace("#RPT-", "").replace("RPT-", "").strip()
    if not raw_id.isdigit():
        bot.send_message(message.chat.id, "Valid numeric ticket ID dalo. Example: <code>/status 1</code>")
        return
    report = db.get_report(int(raw_id))
    if not report:
        bot.send_message(message.chat.id, f"Ticket #RPT-{raw_id} nahi mila.")
        return
    if report["user_id"] != message.from_user.id and not is_owner(message.from_user.id):
        bot.send_message(message.chat.id, "Sirf apna ticket ya owner sab ticket dekh sakta hai.")
        return
    bot.send_message(
        message.chat.id, ui.format_report_card(report),
        reply_markup=ui.review_kb(report, include_actions=is_owner(message.from_user.id)),
        disable_web_page_preview=True,
    )

@bot.message_handler(commands=["admin"])
def cmd_admin(message):
    if not is_owner(message.from_user.id):
        bot.send_message(message.chat.id, "Ye command sirf bot owner ke liye hai.")
        return
    bot.send_message(message.chat.id, admin_stats_text(), reply_markup=ui.admin_menu_kb())

@bot.callback_query_handler(func=lambda c: True)
def handle_callback(call):
    uid, data = call.from_user.id, call.data or ""
    try:
        bot.answer_callback_query(call.id)
    except ApiTelegramException:
        pass

    if data == "menu:home":
        pop_state(uid)
        safe_edit(call, home_text(call.from_user.first_name or "User"), ui.main_menu_kb(is_owner(uid)))
    elif data == "menu:report":
        set_state(uid, {"step": "category"})
        safe_edit(call, "<b>Step 1/4:</b> Report category select karo:", ui.category_kb())
    elif data == "menu:my":
        items = db.get_user_reports(uid, limit=5)
        if not items:
            safe_edit(call, "Tumne abhi tak koi report submit nahi ki.", ui.main_menu_kb(is_owner(uid)))
            return
        lines = ["<b>ᴛᴜᴍʜᴀʀɪ ʀᴇᴄᴇɴᴛ ʀᴇᴘᴏʀᴛꜱ</b>\n<blockquote>"]
        for r in items:
            lines.append(f"• <b>#RPT-{r['report_id']}</b> — {ui.esc(ui.STATUS_LABELS.get(r['status'], r['status']))} ({ui.esc(r['category'])})")
        lines.append("</blockquote>")
        safe_edit(call, "\n".join(lines), ui.main_menu_kb(is_owner(uid)))
    elif data == "menu:status":
        safe_edit(call, "Ticket check karne ke liye bhejo:\n<code>/status 1</code>", ui.main_menu_kb(is_owner(uid)))
    elif data == "menu:tips":
        tips = (
            "<b>ᴏꜰꜰɪᴄɪᴀʟ ʀᴇᴘᴏʀᴛɪɴɢ ꜱᴛᴇᴘꜱ</b>\n<blockquote>"
            "1. Telegram mein offending message par tap karke <b>Report</b> chuno.\n"
            "2. Evidence links aur screenshots safe rakho.\n"
            "3. Serious crime ke liye <b>cybercrime.gov.in</b> par complaint karo ya <b>112</b> call karo.</blockquote>"
        )
        safe_edit(call, tips, ui.main_menu_kb(is_owner(uid)))
    elif data in ("menu:admin", "adm:stats") and is_owner(uid):
        safe_edit(call, admin_stats_text(), ui.admin_menu_kb())
    elif data == "adm:pending" and is_owner(uid):
        pending = db.get_pending(limit=10)
        if not pending:
            safe_edit(call, "<b>Pending Queue khali hai.</b>", ui.admin_menu_kb())
            return
        safe_edit(call, f"<b>Pending Reports ({len(pending)}):</b> Ticket chuno.", ui.pending_list_kb(pending))
    elif data.startswith("adm:view:") and is_owner(uid):
        parts = data.split(":")
        raw = parts[2] if len(parts) == 3 else ""
        report = db.get_report(int(raw)) if raw.isdigit() else None
        if not report:
            safe_edit(call, "Ticket nahi mila.", ui.admin_menu_kb())
            return
        card, kb = ui.format_report_card(report), ui.review_kb(report, include_actions=True)
        if report.get("evidence_file_id"):
            bot.send_photo(call.message.chat.id, report["evidence_file_id"], caption=card, reply_markup=kb)
        else:
            bot.send_message(call.message.chat.id, card, reply_markup=kb, disable_web_page_preview=True)
    elif (data.startswith("adm:verify:") or data.startswith("adm:reject:")) and is_owner(uid):
        parts = data.split(":")
        if len(parts) != 3 or not parts[2].isdigit():
            return
        st = "verified" if parts[1] == "verify" else "rejected"
        updated = db.update_status(int(parts[2]), st, uid)
        if not updated:
            return
        safe_edit(call, ui.format_report_card(updated), ui.review_kb(updated, include_actions=False))
        try:
            bot.send_message(updated["user_id"], f"Ticket <b>#RPT-{updated['report_id']}</b> update hua: <b>{ui.esc(ui.STATUS_LABELS.get(st, st))}</b>")
        except Exception as exc:
            logging.warning("User notify fail: %s", exc)
    elif data.startswith("cat:"):
        cat = data.split(":", 1)[1]
        if cat in ui.CATEGORIES:
            set_state(uid, {"step": "group_link", "category": cat})
            safe_edit(call, f"<b>Category:</b> {ui.esc(ui.CATEGORIES[cat])}\n\n<b>Step 2/4:</b> Group/Channel link ya <code>@username</code> bhejo:", ui.cancel_kb())
    elif data == "step:skip_msg":
        state = get_state(uid)
        if state and state.get("step") == "msg_link":
            state.update({"msg_link": "N/A", "evidence_file_id": "", "step": "reason"})
            set_state(uid, state)
            safe_edit(call, "<b>Step 4/4:</b> Short reason/detail likho (max 400 chars):", ui.cancel_kb())
    elif data == "step:cancel":
        pop_state(uid)
        safe_edit(call, "Report draft cancel ho gaya.", ui.main_menu_kb(is_owner(uid)))
    elif data == "step:confirm":
        with state_lock:
            state = user_states.get(uid)
            if not state or state.get("step") != "confirm":
                return
            state = user_states.pop(uid)
        saved = db.save_report(
            uid, call.from_user.username or "", state["category"],
            state["group_link"], state["msg_link"], state["reason"], state.get("evidence_file_id", ""),
        )
        send_report_to_log(saved)
        safe_edit(
            call,
            f"<b>Report Submit Ho Gayi!</b>\n<blockquote><b>Ticket ID:</b> <code>#RPT-{saved['report_id']}</code>\n"
            f"<b>Status:</b> Pending Review\nCheck: <code>/status {saved['report_id']}</code></blockquote>",
            ui.main_menu_kb(is_owner(uid)),
        )

@bot.message_handler(
    content_types=["text", "photo"],
    func=lambda m: (
        m.chat.type == "private" and m.from_user is not None
        and get_state(m.from_user.id) is not None
        and not (m.text or "").startswith("/")
    ),
)
def handle_steps(message):
    uid, state = message.from_user.id, get_state(message.from_user.id)
    if not state:
        return
    step = state.get("step")
    if step == "group_link":
        link = ui.normalize_tg_link(message.text or "")
        if not link:
            bot.send_message(message.chat.id, "Valid Telegram link ya <code>@username</code> bhejo.", reply_markup=ui.cancel_kb())
            return
        state.update({"group_link": link, "step": "msg_link"})
        set_state(uid, state)
        bot.send_message(message.chat.id, "<b>Step 3/4:</b> Message link bhejo, screenshot bhejo, ya <b>Skip</b> dabao:", reply_markup=ui.msg_link_kb())
    elif step == "msg_link":
        if message.photo:
            state["evidence_file_id"] = message.photo[-1].file_id
            state["msg_link"] = ui.normalize_tg_link(message.caption or "") or "Screenshot attached"
        else:
            msg_link = ui.normalize_tg_link(message.text or "")
            if not msg_link:
                bot.send_message(message.chat.id, "Valid message link ya screenshot bhejo, ya <b>Skip</b> dabao.", reply_markup=ui.msg_link_kb())
                return
            state.update({"msg_link": msg_link, "evidence_file_id": ""})
        state["step"] = "reason"
        set_state(uid, state)
        bot.send_message(message.chat.id, "<b>Step 4/4:</b> Short reason/detail likho (max 400 chars):", reply_markup=ui.cancel_kb())
    elif step == "reason":
        text = (message.text or "").strip()
        if len(text) < 5:
            bot.send_message(message.chat.id, "Kam se kam 5 characters ka reason likho.", reply_markup=ui.cancel_kb())
            return
        state.update({"reason": text[:400], "step": "confirm"})
        set_state(uid, state)
        preview = (
            "<b>Confirm Report</b>\n<blockquote>"
            f"<b>Category:</b> {ui.esc(ui.CATEGORIES.get(state['category'], state['category']))}\n"
            f"<b>Group:</b> {ui.esc(state['group_link'])}\n"
            f"<b>Message:</b> {ui.esc(state['msg_link'])}\n"
            f"<b>Reason:</b> {ui.esc(state['reason'])}</blockquote>"
        )
        bot.send_message(message.chat.id, preview, reply_markup=ui.confirm_kb(), disable_web_page_preview=True)

if __name__ == "__main__":
    logging.info("Bot start ho raha hai...")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
