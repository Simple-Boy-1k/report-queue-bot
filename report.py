import logging
import threading
import telebot
from telebot.apihelper import ApiTelegramException
import config
import exporter
import ui
from db import Database

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
config.validate_config()

bot = telebot.TeleBot(config.BOT_TOKEN, parse_mode="HTML", threaded=True)
db = Database(config.MONGO_URI, config.DB_NAME)
user_states = {}
state_lock = threading.Lock()

def is_owner(uid: int) -> bool:
    return int(uid) == config.OWNER_ID

def set_state(uid: int, data: dict) -> None:
    with state_lock:
        user_states[uid] = data

def get_state(uid: int):
    with state_lock:
        return user_states.get(uid)

def pop_state(uid: int):
    with state_lock:
        return user_states.pop(uid, None)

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

def show_screen(call, text: str, reply_markup=None) -> None:
    if call.message.photo:
        bot.send_message(call.message.chat.id, text, reply_markup=reply_markup, disable_web_page_preview=True)
    else:
        safe_edit(call, text, reply_markup)

def home_text(name: str) -> str:
    mode = "MongoDB" if db.use_mongo else "Local JSON"
    total = db.get_stats()["total"]
    return (
        "<b>ᴘʀᴏᴏꜰ ᴠᴀᴜʟᴛ ʙᴏᴛ</b>\n<blockquote>"
        f"Welcome <b>{ui.esc(name)}</b>!\n"
        f"<b>Saved Proofs:</b> {total} | <b>Storage:</b> {mode}\n\n"
        "• Seedha <code>t.me/...</code> link ya <code>@username</code> bhej kar bhi proof save kar sakte ho.</blockquote>"
    )

def fast_text(state: dict) -> str:
    cat = ui.CATEGORIES.get(state.get("category", "drugs"), "Illegal Drugs")
    lines = [
        "<b>ꜰᴀꜱᴛ ꜱᴀᴠᴇ</b>\n<blockquote>"
        f"<b>Group:</b> {ui.esc(state['group_link'])}\n"
        f"<b>Message:</b> {ui.esc(state['msg_link'])}\n"
        f"<b>Category:</b> {ui.esc(cat)}"
    ]
    if state.get("evidence_file_id"):
        lines.append("\n<b>Screenshot:</b> Attached")
    lines.append("</blockquote>\n\nAb <b>reason</b> likh kar bhejiye (ya photo caption mein reason daaliye):")
    if state.get("dup_note"):
        lines.append(f"\n\n<i>{ui.esc(state['dup_note'])}</i>")
    return "\n".join(lines)

def send_to_log(report: dict) -> None:
    if config.LOG_CHANNEL_ID == 0:
        return
    card, kb = ui.format_ticket(report), ui.ticket_kb(report, include_back=False)
    try:
        if report.get("evidence_file_id"):
            bot.send_photo(config.LOG_CHANNEL_ID, report["evidence_file_id"], caption=card, reply_markup=kb)
        else:
            bot.send_message(config.LOG_CHANNEL_ID, card, reply_markup=kb, disable_web_page_preview=True)
    except Exception as exc:
        logging.error("Log send fail: %s", exc)

def save_and_reply(chat_id: int, uid: int, username: str, state: dict) -> None:
    saved = db.save_report(
        uid, username or "", state["category"],
        state["group_link"], state["msg_link"], state["reason"],
        state.get("evidence_file_id", ""),
    )
    send_to_log(saved)
    card = f"<b>ꜱᴀᴠᴇᴅ!</b>\n{ui.format_ticket(saved)}"
    kb = ui.after_save_kb(saved["report_id"])
    if saved.get("evidence_file_id"):
        bot.send_photo(chat_id, saved["evidence_file_id"], caption=card, reply_markup=kb)
    else:
        bot.send_message(chat_id, card, reply_markup=kb, disable_web_page_preview=True)
    bot.send_message(
        chat_id, ui.format_copy_text(saved),
        reply_markup=ui.copy_kb(saved), disable_web_page_preview=True,
    )

def show_list(call) -> None:
    items = db.list_reports(None, limit=16)
    body = "Abhi koi proof save nahi hai." if not items else f"Total shown: {len(items)}. Open karne ke liye button dabaiye."
    show_screen(call, f"<b>ꜱᴀᴠᴇᴅ ʟɪꜱᴛ</b>\n<blockquote>{body}</blockquote>", ui.list_kb(items))

def render_search(chat_id: int, query: str) -> None:
    rows = db.search_reports(query, limit=16)
    body = "Koi matching proof nahi mila." if not rows else f"{len(rows)} result(s) mile. Open karne ke liye tap kijiye."
    bot.send_message(
        chat_id,
        f"<b>ꜱᴇᴀʀᴄʜ:</b> <code>{ui.esc(query[:60])}</code>\n<blockquote>{body}</blockquote>",
        reply_markup=ui.search_kb(rows),
    )

def send_export(chat_id: int, kind: str) -> bool:
    rows = db.export_all_reports(None)
    if not rows:
        return False
    if kind == "copy":
        bot.send_message(chat_id, exporter.build_copy_summary_html(rows, "all"), reply_markup=ui.export_kb(), disable_web_page_preview=True)
    elif kind == "csv":
        bot.send_document(chat_id, exporter.build_csv_bytes(rows, "all"), caption=f"<b>CSV Export</b> — {len(rows)} proof(s)", reply_markup=ui.export_kb())
    else:
        bot.send_document(chat_id, exporter.build_complaint_txt_bytes(rows, "all"), caption=f"<b>TXT Brief</b> — {len(rows)} proof(s)\n<i>cybercrime.gov.in complaint ke liye ready.</i>", reply_markup=ui.export_kb())
    return True

@bot.message_handler(
    content_types=["text", "photo", "document", "video", "sticker"],
    func=lambda m: (
        m.from_user is not None
        and not is_owner(m.from_user.id)
        and (m.chat.type == "private" or (m.text or "").startswith("/"))
    ),
)
def block_unauthorized(message):
    bot.send_message(message.chat.id, "<b>Access Denied</b>\n<blockquote>Ye bot sirf Owner ke liye hai.</blockquote>")

@bot.message_handler(commands=["start"])
def cmd_start(message):
    pop_state(message.from_user.id)
    bot.send_message(message.chat.id, home_text(message.from_user.first_name or "Owner"), reply_markup=ui.main_menu_kb())

@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    pop_state(message.from_user.id)
    bot.send_message(message.chat.id, "Cancel ho gaya.", reply_markup=ui.main_menu_kb())

@bot.message_handler(commands=["save", "report"])
def cmd_save(message):
    set_state(message.from_user.id, {"step": "category"})
    bot.send_message(message.chat.id, "<b>Step 1/4:</b> Category select kijiye:", reply_markup=ui.category_kb())

@bot.message_handler(commands=["list", "saved"])
def cmd_list(message):
    items = db.list_reports(None, limit=16)
    body = "Abhi koi proof save nahi hai." if not items else f"Total shown: {len(items)}"
    bot.send_message(message.chat.id, f"<b>ꜱᴀᴠᴇᴅ ʟɪꜱᴛ</b>\n<blockquote>{body}</blockquote>", reply_markup=ui.list_kb(items))

@bot.message_handler(commands=["search"])
def cmd_search(message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        set_state(message.from_user.id, {"step": "search_query"})
        bot.send_message(message.chat.id, "<b>Search:</b> Keyword, <code>@username</code>, link ya Ticket ID bhejiye:", reply_markup=ui.cancel_kb())
        return
    render_search(message.chat.id, parts[1].strip())

@bot.message_handler(commands=["export"])
def cmd_export(message):
    parts = (message.text or "").split()
    if len(parts) >= 2 and parts[1].lower() in ("copy", "csv", "txt"):
        if not send_export(message.chat.id, parts[1].lower()):
            bot.send_message(message.chat.id, "Export ke liye abhi koi proof save nahi hai.", reply_markup=ui.export_kb())
        return
    total = db.get_stats()["total"]
    bot.send_message(message.chat.id, f"<b>ᴇxᴘᴏʀᴛ</b>\n<blockquote><b>Total Saved:</b> {total}\nCopy text, CSV ya TXT Brief chuniye:</blockquote>", reply_markup=ui.export_kb())

@bot.message_handler(commands=["status"])
def cmd_status(message):
    parts = (message.text or "").split()
    if len(parts) < 2:
        bot.send_message(message.chat.id, "Use: <code>/status 1</code>")
        return
    raw = parts[1].upper().replace("#RPT-", "").replace("RPT-", "").strip()
    report = db.get_report(int(raw)) if raw.isdigit() and len(raw) <= 9 else None
    if not report:
        bot.send_message(message.chat.id, f"Ticket #RPT-{ui.esc(raw)} nahi mila.")
        return
    card, kb = ui.format_ticket(report), ui.ticket_kb(report)
    if report.get("evidence_file_id"):
        bot.send_photo(message.chat.id, report["evidence_file_id"], caption=card, reply_markup=kb)
    else:
        bot.send_message(message.chat.id, card, reply_markup=kb, disable_web_page_preview=True)

@bot.callback_query_handler(func=lambda c: True)
def handle_callback(call):
    uid, data = call.from_user.id, call.data or ""
    answered = {"done": False}
    def ack(text=None, alert=False):
        if answered["done"]:
            return
        answered["done"] = True
        try:
            bot.answer_callback_query(call.id, text=text, show_alert=alert)
        except ApiTelegramException:
            pass

    try:
        if not is_owner(uid):
            ack("Access Denied! Sirf Owner allow hai.", True)
            return

        if data == "menu:home":
            pop_state(uid)
            show_screen(call, home_text(call.from_user.first_name or "Owner"), ui.main_menu_kb())
        elif data == "menu:save":
            set_state(uid, {"step": "category"})
            show_screen(call, "<b>Step 1/4:</b> Category select kijiye:", ui.category_kb())
        elif data == "menu:list":
            pop_state(uid)
            show_list(call)
        elif data == "menu:search":
            set_state(uid, {"step": "search_query"})
            show_screen(call, "<b>Search:</b> Keyword, <code>@username</code>, link ya Ticket ID bhejiye:", ui.cancel_kb())
        elif data == "menu:export":
            pop_state(uid)
            total = db.get_stats()["total"]
            show_screen(call, f"<b>ᴇxᴘᴏʀᴛ</b>\n<blockquote><b>Total Saved:</b> {total}\nCopy text, CSV ya TXT Brief chuniye:</blockquote>", ui.export_kb())
        elif data.startswith("cat:"):
            cat = data.split(":", 1)[1]
            if cat in ui.CATEGORIES:
                set_state(uid, {"step": "group_link", "category": cat})
                show_screen(call, f"<b>Category:</b> {ui.esc(ui.CATEGORIES[cat])}\n\n<b>Step 2/4:</b> Group/Channel link ya <code>@username</code> bhejiye:", ui.cancel_kb())
        elif data.startswith("fcat:"):
            cat = data.split(":", 1)[1]
            if cat in ui.CATEGORIES:
                with state_lock:
                    st = user_states.get(uid)
                    if not st or st.get("step") != "fast_reason":
                        ack("Active draft nahi mila.", True)
                        return
                    st["category"] = cat
                    snap = dict(st)
                safe_edit(call, fast_text(snap), ui.fast_cat_kb(cat))
                ack(ui.CATEGORIES[cat])
        elif data.startswith("exp:"):
            kind = data.split(":", 1)[1]
            if kind in ("copy", "csv", "txt"):
                ack("Export taiyaar ho raha hai...")
                if not send_export(call.message.chat.id, kind):
                    bot.send_message(call.message.chat.id, "Export ke liye abhi koi proof save nahi hai.", reply_markup=ui.export_kb())
        elif data.startswith("rep:view:"):
            parts = data.split(":")
            report = db.get_report(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not report:
                show_screen(call, "Ticket nahi mila ya delete ho chuka hai.", ui.main_menu_kb())
                return
            card, kb = ui.format_ticket(report), ui.ticket_kb(report)
            if report.get("evidence_file_id"):
                bot.send_photo(call.message.chat.id, report["evidence_file_id"], caption=card, reply_markup=kb)
            else:
                show_screen(call, card, kb)
        elif data.startswith("rep:copy:"):
            parts = data.split(":")
            report = db.get_report(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not report:
                ack("Ticket nahi mila.", True)
                return
            ack("Copy text niche bhej diya!")
            bot.send_message(call.message.chat.id, ui.format_copy_text(report), reply_markup=ui.copy_kb(report), disable_web_page_preview=True)
        elif data.startswith("rep:delask:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                show_screen(call, f"<b>Delete #RPT-{parts[2]}?</b>\nYe permanently remove ho jayega.", ui.yes_no_kb(f"rep:del:{parts[2]}", f"rep:view:{parts[2]}"))
        elif data.startswith("rep:del:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                db.delete_report(int(parts[2]))
                show_screen(call, f"<b>#RPT-{parts[2]} delete ho gaya.</b>", ui.main_menu_kb())
        elif data == "rep:clearask":
            show_screen(call, "<b>Saare saved proofs permanently delete karein?</b>", ui.yes_no_kb("rep:clear", "menu:list", "Yes, Clear All"))
        elif data == "rep:clear":
            n = db.clear_reports(None)
            show_screen(call, f"<b>{n} proof(s) delete ho gaye.</b>", ui.main_menu_kb())
        elif data == "step:skip_msg":
            st = get_state(uid)
            if st and st.get("step") == "msg_link":
                st.update({"msg_link": "N/A", "evidence_file_id": "", "step": "reason"})
                set_state(uid, st)
                show_screen(call, "<b>Step 4/4:</b> Report reason likhiye (max 400 chars):", ui.cancel_kb())
        elif data == "step:cancel":
            pop_state(uid)
            show_screen(call, home_text(call.from_user.first_name or "Owner"), ui.main_menu_kb())
    finally:
        ack()

@bot.message_handler(
    content_types=["text", "photo"],
    func=lambda m: (
        m.chat.type == "private" and m.from_user is not None
        and is_owner(m.from_user.id)
        and get_state(m.from_user.id) is not None
        and not (m.text or "").startswith("/")
    ),
)
def handle_steps(message):
    uid, state = message.from_user.id, get_state(message.from_user.id)
    if not state:
        return
    step, text = state.get("step"), (message.text or "").strip()

    if step == "fast_reason":
        if message.photo:
            cap = (message.caption or "").strip()
            if len(cap) < 5:
                with state_lock:
                    cur = user_states.get(uid)
                    if not cur or cur.get("step") != "fast_reason":
                        return
                    cur["evidence_file_id"] = message.photo[-1].file_id
                    cat_now = cur.get("category", "drugs")
                bot.send_message(message.chat.id, "Screenshot attach ho gaya! Ab kam se kam 5 chars ka reason likhiye:", reply_markup=ui.fast_cat_kb(cat_now))
                return
            reason_val, ev_id = cap[:400], message.photo[-1].file_id
        else:
            if len(text) < 5:
                bot.send_message(message.chat.id, "Kam se kam 5 characters ka reason likhiye.", reply_markup=ui.cancel_kb())
                return
            reason_val, ev_id = text[:400], state.get("evidence_file_id", "")
        with state_lock:
            cur = user_states.get(uid)
            if not cur or cur.get("step") != "fast_reason":
                return
            saved_state = user_states.pop(uid)
        saved_state.update({"reason": reason_val, "evidence_file_id": ev_id})
        save_and_reply(message.chat.id, uid, message.from_user.username or "", saved_state)
    elif step == "search_query":
        if not text:
            bot.send_message(message.chat.id, "Keyword, <code>@username</code>, link ya Ticket ID bhejiye.", reply_markup=ui.cancel_kb())
            return
        pop_state(uid)
        render_search(message.chat.id, text)
    elif step == "group_link":
        link = ui.normalize_tg_link(text)
        if not link:
            bot.send_message(message.chat.id, "Valid Telegram link ya <code>@username</code> bhejiye.", reply_markup=ui.cancel_kb())
            return
        state.update({"group_link": link, "step": "msg_link"})
        set_state(uid, state)
        dup, _ = db.find_duplicate(link)
        note = f"\n\n<i>Note: Is group ka #RPT-{dup['report_id']} pehle se saved hai.</i>" if dup else ""
        bot.send_message(message.chat.id, f"<b>Step 3/4:</b> Message link ya screenshot bhejiye, ya <b>Skip</b> dabaiye:{note}", reply_markup=ui.msg_step_kb())
    elif step == "msg_link":
        if message.photo:
            state["evidence_file_id"] = message.photo[-1].file_id
            state["msg_link"] = ui.normalize_tg_link(message.caption or "") or "Screenshot attached"
        else:
            msg_link = ui.normalize_tg_link(text)
            if not msg_link:
                bot.send_message(message.chat.id, "Valid message link ya screenshot bhejiye, ya <b>Skip</b> dabaiye.", reply_markup=ui.msg_step_kb())
                return
            state.update({"msg_link": msg_link, "evidence_file_id": ""})
        dup, mtype = db.find_duplicate(state["group_link"], state["msg_link"])
        extra = f"\n\n<i>Warning: Ye message pehle se #RPT-{dup['report_id']} mein saved hai.</i>" if dup and mtype == "message" else ""
        state["step"] = "reason"
        set_state(uid, state)
        bot.send_message(message.chat.id, f"<b>Step 4/4:</b> Reason likhiye (max 400 chars):{extra}", reply_markup=ui.cancel_kb())
    elif step == "reason":
        if len(text) < 5:
            bot.send_message(message.chat.id, "Kam se kam 5 characters ka reason likhiye.", reply_markup=ui.cancel_kb())
            return
        with state_lock:
            cur = user_states.get(uid)
            if not cur or cur.get("step") != "reason":
                return
            saved_state = user_states.pop(uid)
        saved_state["reason"] = text[:400]
        save_and_reply(message.chat.id, uid, message.from_user.username or "", saved_state)

@bot.message_handler(
    content_types=["text", "photo"],
    func=lambda m: (
        m.chat.type == "private"
        and m.from_user is not None
        and is_owner(m.from_user.id)
        and get_state(m.from_user.id) is None
        and not (m.text or "").startswith("/")
        and ui.split_tg_link((m.text or m.caption or "").strip())[0] is not None
    ),
)
def handle_direct_link(message):
    uid = message.from_user.id
    raw = (message.text or message.caption or "").strip()
    gl, ml = ui.split_tg_link(raw)
    if not gl:
        return
    ev_id = message.photo[-1].file_id if message.photo else ""
    dup, mtype = db.find_duplicate(gl, "" if ml == "N/A" else ml)
    dup_note = ""
    if dup:
        kind = "message link" if mtype == "message" else "group link"
        dup_note = f"Note: Ye {kind} pehle se #RPT-{dup['report_id']} mein saved hai."
    state = {
        "step": "fast_reason", "category": "drugs",
        "group_link": gl, "msg_link": ml,
        "evidence_file_id": ev_id, "dup_note": dup_note,
    }
    set_state(uid, state)
    bot.send_message(message.chat.id, fast_text(state), reply_markup=ui.fast_cat_kb("drugs"), disable_web_page_preview=True)

if __name__ == "__main__":
    logging.info("Clean 4-button bot start ho raha hai...")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
