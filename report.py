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

def is_owner(user_id: int) -> bool:
    return int(user_id) == config.OWNER_ID

def has_access(user_id: int) -> bool:
    return is_owner(user_id) or db.is_admin(user_id)

def set_state(user_id: int, data: dict) -> None:
    with state_lock:
        user_states[user_id] = data

def get_state(user_id: int):
    with state_lock:
        return user_states.get(user_id)

def pop_state(user_id: int):
    with state_lock:
        return user_states.pop(user_id, None)

def fetch_user_meta(user_id: int) -> tuple:
    try:
        chat = bot.get_chat(int(user_id))
        return (chat.username or "", chat.first_name or "")
    except Exception:
        return ("", "")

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

def home_text(first_name: str, uid: int) -> str:
    role = "Owner" if is_owner(uid) else "Admin"
    mode = "MongoDB" if db.use_mongo else "Local JSON"
    return (
        "<b>ʀᴇᴘᴏʀᴛ ɪɴᴛᴀᴋᴇ & ᴠᴀᴜʟᴛ ʙᴏᴛ</b>\n<blockquote>"
        f"Welcome <b>{ui.esc(first_name)}</b>!\n"
        f"<b>Role:</b> {role} | <b>Storage:</b> {mode}\n\n"
        "• <b>Fast Flow:</b> Seedha <code>t.me/...</code> link ya <code>@username</code> bhejiye — reason dalte hi ticket + copy-ready complaint ban jayega.\n"
        "• <b>Search:</b> <code>/search keyword</code> | <b>Export:</b> <code>/export</code></blockquote>"
    )

def stats_text() -> str:
    s = db.get_stats()
    mode = "MongoDB" if db.use_mongo else "Local JSON"
    return (
        "<b>ʀᴇᴘᴏʀᴛ ꜱᴛᴀᴛꜱ</b>\n<blockquote>"
        f"<b>Total Reports:</b> {s['total']}\n<b>Pending:</b> {s['pending']}\n"
        f"<b>Verified:</b> {s['verified']}\n<b>Rejected:</b> {s['rejected']}\n"
        f"<b>Saved Templates:</b> {s['templates']}\n"
        f"<b>Admins (ON/Total):</b> {s['active_admins']}/{s['admins']}\n"
        f"<b>Storage:</b> {mode}</blockquote>"
    )

def export_panel_text() -> str:
    s = db.get_stats()
    return (
        "<b>ᴇxᴘᴏʀᴛ & ᴄᴏᴍᴘʟᴀɪɴᴛ ʙʀɪᴇꜰ</b>\n<blockquote>"
        f"<b>All Tickets:</b> {s['total']} | <b>Verified:</b> {s['verified']}\n\n"
        "• <b>Copy Summary:</b> Ek click mein copy-ready text.\n"
        "• <b>CSV File:</b> Excel / Sheets backup ke liye.\n"
        "• <b>TXT Brief:</b> <code>cybercrime.gov.in</code> ya official complaint mein attach karne ke liye.</blockquote>"
    )

def fast_intake_text(state: dict) -> str:
    cat_label = ui.CATEGORIES.get(state.get("category", "drugs"), "Illegal Drugs")
    lines = [
        "<b>ꜰᴀꜱᴛ ʀᴇᴘᴏʀᴛ ɪɴᴛᴀᴋᴇ</b>\n<blockquote>"
        f"<b>Group:</b> {ui.esc(state['group_link'])}\n"
        f"<b>Message:</b> {ui.esc(state['msg_link'])}\n"
        f"<b>Category:</b> {ui.esc(cat_label)}"
    ]
    if state.get("evidence_file_id"):
        lines.append("\n<b>Screenshot:</b> Attached")
    lines.append("</blockquote>\n\nAb <b>report reason</b> likh kar bhejiye (ya photo caption mein reason bhejiye). Category badalni ho to niche tap kijiye.")
    if state.get("dup_note"):
        lines.append(f"\n\n<i>{ui.esc(state['dup_note'])}</i>")
    return "\n".join(lines)

def admins_panel_text() -> str:
    admins = db.list_admins()
    lines = [
        "<b>ᴍᴀɴᴀɢᴇ ᴀᴅᴍɪɴꜱ (ᴏᴡɴᴇʀ ᴏɴʟʏ)</b>\n<blockquote>",
        f"<b>Owner ID:</b> <code>{config.OWNER_ID}</code>",
    ]
    if admins:
        lines.append(f"<b>Added Admins ({len(admins)}):</b>")
        for a in admins:
            st = "ON" if a.get("active", True) else "OFF"
            cnt = int(a.get("assigned_count", 0))
            lines.append(f"• {ui.esc(ui.admin_label(a))} (<code>{a['user_id']}</code>) — <b>{st}</b> | Tickets: {cnt}")
        lines.append("\nTap ON/OFF button to toggle auto-assign duty.")
    else:
        lines.append("Abhi koi extra admin add nahi hai.")
    lines.append("</blockquote>")
    return "\n".join(lines)

def notify_assigned_admin(admin_id: int, report: dict) -> bool:
    try:
        card = f"<b>ɴᴇᴡ ᴛɪᴄᴋᴇᴛ ᴀꜱꜱɪɢɴᴇᴅ</b>\n{ui.format_report_card(report)}"
        kb = ui.report_detail_kb(report, include_back=True)
        if report.get("evidence_file_id"):
            bot.send_photo(admin_id, report["evidence_file_id"], caption=card, reply_markup=kb)
        else:
            bot.send_message(admin_id, card, reply_markup=kb, disable_web_page_preview=True)
        return True
    except Exception as exc:
        logging.warning("Assign DM fail (%s): %s", admin_id, exc)
        return False

def send_report_to_log(report: dict) -> None:
    if config.LOG_CHANNEL_ID == 0:
        return
    card, kb = ui.format_report_card(report), ui.report_detail_kb(report, include_back=False)
    try:
        if report.get("evidence_file_id"):
            bot.send_photo(config.LOG_CHANNEL_ID, report["evidence_file_id"], caption=card, reply_markup=kb)
        else:
            bot.send_message(config.LOG_CHANNEL_ID, card, reply_markup=kb, disable_web_page_preview=True)
    except Exception as exc:
        logging.error("Log channel send error: %s", exc)

def finalize_save(chat_id: int, uid: int, username: str, state: dict, send_copy: bool = True, edit_call=None) -> dict:
    assignee = db.pick_next_admin()
    a_id = assignee["user_id"] if assignee else None
    a_lbl = ui.admin_label(assignee) if assignee else ""
    saved = db.save_report(
        uid, username or "", state["category"],
        state["group_link"], state["msg_link"], state["reason"],
        state.get("evidence_file_id", ""), a_id, a_lbl,
    )
    send_report_to_log(saved)
    if assignee:
        dm_ok = notify_assigned_admin(a_id, saved)
        dm_note = " (DM sent)" if dm_ok else " (DM failed — admin /start karein)"
        assign_info = f"{ui.esc(a_lbl)} (<code>{a_id}</code>){dm_note}"
    else:
        assign_info = "Unassigned (No Duty ON admin)"
    done_text = (
        f"<b>Report Save Ho Gayi!</b>\n<blockquote>"
        f"<b>Ticket ID:</b> <code>#RPT-{saved['report_id']}</code>\n"
        f"<b>Category:</b> {ui.esc(ui.CATEGORIES.get(saved['category'], saved['category']))}\n"
        f"<b>Assigned:</b> {assign_info}\n"
        f"<b>Check:</b> <code>/status {saved['report_id']}</code></blockquote>"
    )
    kb = ui.after_save_kb(saved["report_id"])
    if edit_call is not None:
        safe_edit(edit_call, done_text, kb)
    else:
        bot.send_message(chat_id, done_text, reply_markup=kb, disable_web_page_preview=True)
    if send_copy:
        bot.send_message(
            chat_id, ui.format_copy_complaint(saved),
            reply_markup=ui.copy_complaint_kb(saved), disable_web_page_preview=True,
        )
    return saved

def show_reports_list(call, flt: str = "all") -> None:
    if flt == "assigned":
        items = db.list_reports(assigned_to=call.from_user.id, limit=12)
    else:
        items = db.list_reports(status=None if flt == "all" else flt, limit=12)
    title = f"<b>ꜱᴀᴠᴇᴅ ʀᴇᴘᴏʀᴛꜱ ({flt.upper()})</b>\n<blockquote>"
    body = "Is filter mein koi report nahi hai.</blockquote>" if not items else f"Total shown: {len(items)}. Details, Copy Complaint, Verify, Reject, Reassign ya Delete ke liye tap kijiye.</blockquote>"
    safe_edit(call, title + body, ui.reports_list_kb(items, flt, is_owner(call.from_user.id)))

def render_search_results(chat_id: int, query: str) -> None:
    rows = db.search_reports(query, limit=12)
    if not rows:
        bot.send_message(
            chat_id,
            f"<b>ꜱᴇᴀʀᴄʜ:</b> <code>{ui.esc(query[:60])}</code>\n<blockquote>Koi matching report nahi mili.</blockquote>",
            reply_markup=ui.search_results_kb([]),
        )
        return
    bot.send_message(
        chat_id,
        f"<b>ꜱᴇᴀʀᴄʜ:</b> <code>{ui.esc(query[:60])}</code>\n<blockquote>{len(rows)} ticket(s) mile. Details open karne ke liye tap kijiye.</blockquote>",
        reply_markup=ui.search_results_kb(rows),
    )

def send_export(chat_id: int, kind: str, flt: str) -> bool:
    rows = db.export_all_reports(None if flt == "all" else flt)
    if not rows:
        return False
    if kind == "copy":
        summary = exporter.build_copy_summary_html(rows, flt)
        bot.send_message(chat_id, summary, reply_markup=ui.export_menu_kb(), disable_web_page_preview=True)
    elif kind == "csv":
        bio = exporter.build_csv_bytes(rows, flt)
        bot.send_document(
            chat_id, bio,
            caption=f"<b>CSV Export ({flt.upper()})</b>\nTotal Tickets: {len(rows)}",
            reply_markup=ui.export_menu_kb(),
        )
    else:
        bio = exporter.build_complaint_txt_bytes(rows, flt)
        bot.send_document(
            chat_id, bio,
            caption=f"<b>Complaint Brief ({flt.upper()})</b>\nTotal Tickets: {len(rows)}\n<i>Official complaint (cybercrime.gov.in) mein attach karne ke liye ready.</i>",
            reply_markup=ui.export_menu_kb(),
        )
    return True

def show_templates_list(call) -> None:
    items = db.list_templates(limit=16)
    body = "Apne saved report reasons select kijiye ya naya template add kijiye." if items else "Abhi koi template save nahi hai."
    safe_edit(call, f"<b>ʀᴇᴘᴏʀᴛ ᴛᴇᴍᴘʟᴀᴛᴇꜱ</b>\n<blockquote>{body}</blockquote>", ui.templates_list_kb(items))

def show_admins_panel(call) -> None:
    safe_edit(call, admins_panel_text(), ui.admins_kb(db.list_admins()))

@bot.message_handler(
    content_types=["text", "photo", "document", "video", "sticker"],
    func=lambda m: (
        m.from_user is not None
        and not has_access(m.from_user.id)
        and (m.chat.type == "private" or (m.text or "").startswith("/"))
    ),
)
def block_unauthorized(message):
    bot.send_message(
        message.chat.id,
        "<b>Access Denied</b>\n<blockquote>Ye bot sirf Owner aur authorized Admins ke liye hai.</blockquote>",
    )

@bot.message_handler(commands=["start"])
def cmd_start(message):
    uid = message.from_user.id
    pop_state(uid)
    bot.send_message(message.chat.id, home_text(message.from_user.first_name or "Admin", uid), reply_markup=ui.main_menu_kb(is_owner(uid)))

@bot.message_handler(commands=["cancel"])
def cmd_cancel(message):
    uid = message.from_user.id
    pop_state(uid)
    bot.send_message(message.chat.id, "Active draft cancel ho gaya.", reply_markup=ui.main_menu_kb(is_owner(uid)))

@bot.message_handler(commands=["report", "save"])
def cmd_save_report(message):
    set_state(message.from_user.id, {"step": "category"})
    bot.send_message(message.chat.id, "<b>Step 1/4:</b> Report category select kijiye:", reply_markup=ui.category_kb("cat"))

@bot.message_handler(commands=["saved"])
def cmd_saved(message):
    items = db.list_reports(None, limit=12)
    msg = f"<b>ꜱᴀᴠᴇᴅ ʀᴇᴘᴏʀᴛꜱ (ALL)</b>\n<blockquote>Total shown: {len(items)}</blockquote>"
    bot.send_message(message.chat.id, msg, reply_markup=ui.reports_list_kb(items, "all", is_owner(message.from_user.id)))

@bot.message_handler(commands=["assigned"])
def cmd_assigned(message):
    items = db.list_reports(assigned_to=message.from_user.id, limit=12)
    msg = f"<b>ᴍʏ ᴀꜱꜱɪɢɴᴇᴅ ᴛɪᴄᴋᴇᴛꜱ</b>\n<blockquote>Total shown: {len(items)}</blockquote>"
    bot.send_message(message.chat.id, msg, reply_markup=ui.reports_list_kb(items, "assigned", is_owner(message.from_user.id)))

@bot.message_handler(commands=["search"])
def cmd_search(message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        set_state(message.from_user.id, {"step": "search_query"})
        bot.send_message(
            message.chat.id,
            "<b>Search Tickets:</b>\nKeyword, <code>@username</code>, <code>t.me/...</code> link ya Ticket ID (e.g. <code>1</code>) bhejiye:",
            reply_markup=ui.cancel_kb(),
        )
        return
    render_search_results(message.chat.id, parts[1].strip())

@bot.message_handler(commands=["export"])
def cmd_export(message):
    parts = (message.text or "").split()
    if len(parts) >= 2 and parts[1].lower() in ("csv", "txt", "copy"):
        kind = parts[1].lower()
        flt = parts[2].lower() if len(parts) >= 3 and parts[2].lower() in ("all", "verified", "pending") else "all"
        ok = send_export(message.chat.id, kind, flt)
        if not ok:
            bot.send_message(message.chat.id, "Is filter mein export ke liye koi report nahi hai.", reply_markup=ui.export_menu_kb())
        return
    bot.send_message(message.chat.id, export_panel_text(), reply_markup=ui.export_menu_kb())

@bot.message_handler(commands=["templates"])
def cmd_templates(message):
    items = db.list_templates(limit=16)
    body = "Saved template chuno ya naya add kijiye." if items else "Abhi koi template save nahi hai."
    bot.send_message(message.chat.id, f"<b>ʀᴇᴘᴏʀᴛ ᴛᴇᴍᴘʟᴀᴛᴇꜱ</b>\n<blockquote>{body}</blockquote>", reply_markup=ui.templates_list_kb(items))

@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    bot.send_message(message.chat.id, stats_text(), reply_markup=ui.stats_kb())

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
    card, kb = ui.format_report_card(report), ui.report_detail_kb(report)
    if report.get("evidence_file_id"):
        bot.send_photo(message.chat.id, report["evidence_file_id"], caption=card, reply_markup=kb)
    else:
        bot.send_message(message.chat.id, card, reply_markup=kb, disable_web_page_preview=True)

@bot.message_handler(commands=["admin", "admins"])
def cmd_admins(message):
    if not is_owner(message.from_user.id):
        bot.send_message(message.chat.id, "Ye command sirf Bot Owner ke liye hai.")
        return
    bot.send_message(message.chat.id, admins_panel_text(), reply_markup=ui.admins_kb(db.list_admins()))

@bot.message_handler(commands=["addadmin"])
def cmd_addadmin(message):
    if not is_owner(message.from_user.id):
        bot.send_message(message.chat.id, "Sirf Bot Owner admin add kar sakta hai.")
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.send_message(message.chat.id, "Use: <code>/addadmin 1234567890</code>")
        return
    target = int(parts[1])
    if target == config.OWNER_ID:
        bot.send_message(message.chat.id, "Owner pehle se full access par hai.")
        return
    uname, fname = fetch_user_meta(target)
    db.add_admin(target, message.from_user.id, uname, fname)
    try:
        bot.send_message(target, "Aapko is Report Bot mein <b>Admin</b> permission mili hai. /start bhejiye.")
    except Exception:
        pass
    bot.send_message(message.chat.id, f"Admin added (Duty ON): <code>{target}</code>\n\n{admins_panel_text()}", reply_markup=ui.admins_kb(db.list_admins()))

@bot.message_handler(commands=["toggleadmin"])
def cmd_toggleadmin(message):
    if not is_owner(message.from_user.id):
        bot.send_message(message.chat.id, "Sirf Bot Owner duty toggle kar sakta hai.")
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.send_message(message.chat.id, "Use: <code>/toggleadmin 1234567890</code>")
        return
    updated = db.toggle_admin(int(parts[1]))
    if not updated:
        bot.send_message(message.chat.id, "Ye ID admin list mein nahi mili.")
        return
    st = "ON" if updated.get("active", True) else "OFF"
    bot.send_message(message.chat.id, f"Admin <code>{parts[1]}</code> Duty: <b>{st}</b>\n\n{admins_panel_text()}", reply_markup=ui.admins_kb(db.list_admins()))

@bot.message_handler(commands=["deladmin"])
def cmd_deladmin(message):
    if not is_owner(message.from_user.id):
        bot.send_message(message.chat.id, "Sirf Bot Owner admin remove kar sakta hai.")
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.send_message(message.chat.id, "Use: <code>/deladmin 1234567890</code>")
        return
    ok = db.remove_admin(int(parts[1]))
    txt = f"Admin removed: <code>{parts[1]}</code>" if ok else "Ye ID admin list mein nahi mili."
    bot.send_message(message.chat.id, f"{txt}\n\n{admins_panel_text()}", reply_markup=ui.admins_kb(db.list_admins()))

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
        if not has_access(uid):
            ack("Access Denied! Sirf Owner/Admin allow hai.", True)
            return

        if data == "menu:home":
            pop_state(uid)
            safe_edit(call, home_text(call.from_user.first_name or "Admin", uid), ui.main_menu_kb(is_owner(uid)))
        elif data == "menu:save":
            set_state(uid, {"step": "category"})
            safe_edit(call, "<b>Step 1/4:</b> Report category select kijiye:", ui.category_kb("cat"))
        elif data == "menu:saved":
            pop_state(uid)
            show_reports_list(call, "all")
        elif data == "menu:assigned":
            pop_state(uid)
            show_reports_list(call, "assigned")
        elif data == "menu:search":
            set_state(uid, {"step": "search_query"})
            safe_edit(call, "<b>Search Tickets:</b>\nKeyword, <code>@username</code>, <code>t.me/...</code> link ya Ticket ID bhejiye:", ui.cancel_kb())
        elif data == "menu:export":
            pop_state(uid)
            safe_edit(call, export_panel_text(), ui.export_menu_kb())
        elif data == "menu:templates":
            pop_state(uid)
            show_templates_list(call)
        elif data == "menu:stats":
            pop_state(uid)
            safe_edit(call, stats_text(), ui.stats_kb())
        elif data == "menu:tips":
            tips = (
                "<b>ᴏꜰꜰɪᴄɪᴀʟ ʀᴇᴘᴏʀᴛɪɴɢ ꜱᴛᴇᴘꜱ</b>\n<blockquote>"
                "1. Bot ko seedha group link bhej kar ticket + copy-ready complaint banaiye.\n"
                "2. Telegram app mein <b>Open Group → Report</b> dabakar wahi text paste kijiye.\n"
                "3. Serious case mein <b>Export Brief → TXT</b> banakar <b>cybercrime.gov.in</b> par attach kijiye ya <b>112</b> call kijiye.</blockquote>"
            )
            safe_edit(call, tips, ui.main_menu_kb(is_owner(uid)))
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
                has_tpl = bool(db.list_templates(limit=1))
                safe_edit(call, fast_intake_text(snap), ui.fast_intake_kb(cat, has_tpl))
                ack(f"Category: {ui.CATEGORIES[cat]}")
        elif data == "ftpl:open":
            st = get_state(uid)
            if not st or st.get("step") != "fast_reason":
                ack("Active draft nahi mila.", True)
                return
            tpls = db.list_templates(limit=16)
            if not tpls:
                ack("Abhi koi saved template nahi hai.", True)
                return
            safe_edit(call, "<b>Template chuniye:</b>\nTap karte hi reason apply hokar ticket save + copy text ban jayega.", ui.fast_templates_kb(tpls))
        elif data == "ftpl:back":
            st = get_state(uid)
            if st and st.get("step") == "fast_reason":
                safe_edit(call, fast_intake_text(st), ui.fast_intake_kb(st.get("category", "drugs"), bool(db.list_templates(limit=1))))
        elif data.startswith("ftpl:apply:"):
            parts = data.split(":")
            tpl = db.get_template(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not tpl:
                ack("Template nahi mila.", True)
                return
            with state_lock:
                st = user_states.get(uid)
                if not st or st.get("step") != "fast_reason":
                    return
                st = user_states.pop(uid)
            st["category"] = tpl["category"]
            st["reason"] = tpl["reason"]
            finalize_save(call.message.chat.id, uid, call.from_user.username or "", st, send_copy=True, edit_call=call)
        elif data.startswith("exp:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[1] in ("copy", "csv", "txt") and parts[2] in ("all", "verified", "pending"):
                ack("Export taiyaar ho raha hai...")
                ok = send_export(call.message.chat.id, parts[1], parts[2])
                if not ok:
                    bot.send_message(call.message.chat.id, "Is filter mein export ke liye koi report nahi hai.", reply_markup=ui.export_menu_kb())
        elif data == "menu:admins" or data.startswith("adm:"):
            if not is_owner(uid):
                ack("Sirf Bot Owner allow hai!", True)
                return
            if data == "menu:admins":
                pop_state(uid)
                show_admins_panel(call)
            elif data == "adm:add":
                set_state(uid, {"step": "add_admin"})
                safe_edit(call, "<b>Add Admin:</b> Naye admin ka numeric Telegram User ID bhejiye:", ui.cancel_kb())
            elif data.startswith("adm:toggle:"):
                parts = data.split(":")
                if len(parts) == 3 and parts[2].isdigit():
                    updated = db.toggle_admin(int(parts[2]))
                    if updated:
                        st = "ON" if updated.get("active", True) else "OFF"
                        ack(f"Duty {st}: {ui.admin_label(updated)}", False)
                    show_admins_panel(call)
            elif data.startswith("adm:delask:"):
                parts = data.split(":")
                if len(parts) == 3 and parts[2].isdigit():
                    safe_edit(call, f"<b>Remove Admin <code>{parts[2]}</code>?</b>", ui.yes_no_kb(f"adm:del:{parts[2]}", "menu:admins", "Yes, Remove"))
            elif data.startswith("adm:del:"):
                parts = data.split(":")
                if len(parts) == 3 and parts[2].isdigit():
                    db.remove_admin(int(parts[2]))
                show_admins_panel(call)
        elif data.startswith("rep:list:"):
            flt = data.split(":", 2)[2]
            if flt not in ("all", "pending", "verified", "rejected", "assigned"):
                flt = "all"
            show_reports_list(call, flt)
        elif data.startswith("rep:view:"):
            parts = data.split(":")
            report = db.get_report(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not report:
                safe_edit(call, "Report nahi mila ya delete ho chuka hai.", ui.stats_kb())
                return
            card, kb = ui.format_report_card(report), ui.report_detail_kb(report)
            if report.get("evidence_file_id"):
                bot.send_photo(call.message.chat.id, report["evidence_file_id"], caption=card, reply_markup=kb)
            else:
                safe_edit(call, card, kb)
        elif data.startswith("rep:copy:"):
            parts = data.split(":")
            report = db.get_report(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not report:
                ack("Report nahi mila.", True)
                return
            ack("Copy text niche bhej diya!")
            bot.send_message(call.message.chat.id, ui.format_copy_complaint(report), reply_markup=ui.copy_complaint_kb(report), disable_web_page_preview=True)
        elif data.startswith("rep:verify:") or data.startswith("rep:reject:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                st = "verified" if parts[1] == "verify" else "rejected"
                updated = db.update_status(int(parts[2]), st, uid)
                if updated:
                    in_log = call.message.chat.id == config.LOG_CHANNEL_ID
                    safe_edit(call, ui.format_report_card(updated), ui.report_detail_kb(updated, include_back=not in_log))
        elif data.startswith("rep:reassign:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                rid = int(parts[2])
                report = db.get_report(rid)
                if not report:
                    ack("Report nahi mila.", True)
                    return
                chosen = db.pick_next_admin(exclude_id=report.get("assigned_to"))
                if not chosen:
                    ack("Koi Duty ON admin nahi hai! Manage Admins se ON kijiye.", True)
                    return
                lbl = ui.admin_label(chosen)
                updated = db.assign_report(rid, chosen["user_id"], lbl)
                if updated:
                    notify_assigned_admin(chosen["user_id"], updated)
                    in_log = call.message.chat.id == config.LOG_CHANNEL_ID
                    safe_edit(call, ui.format_report_card(updated), ui.report_detail_kb(updated, include_back=not in_log))
                    ack(f"Assigned to {lbl}", False)
        elif data.startswith("rep:delask:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                safe_edit(call, f"<b>Delete #RPT-{parts[2]}?</b>\nYe permanently remove ho jayega.", ui.yes_no_kb(f"rep:del:{parts[2]}", f"rep:view:{parts[2]}"))
        elif data.startswith("rep:del:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                db.delete_report(int(parts[2]))
                safe_edit(call, f"<b>Report #RPT-{parts[2]} delete ho gaya.</b>", ui.stats_kb())
        elif data == "rep:clearask:rejected":
            safe_edit(call, "<b>Saare Rejected reports clear karein?</b>", ui.yes_no_kb("rep:clear:rejected", "rep:list:rejected", "Yes, Clear"))
        elif data == "rep:clear:rejected":
            n = db.clear_reports("rejected")
            safe_edit(call, f"<b>{n} rejected reports delete ho gaye.</b>", ui.stats_kb())
        elif data in ("rep:clearask:all", "rep:clear:all"):
            if not is_owner(uid):
                ack("Sirf Bot Owner Clear All kar sakta hai!", True)
                return
            if data == "rep:clearask:all":
                safe_edit(call, "<b>WARNING: Saare saved reports delete karein?</b>", ui.yes_no_kb("rep:clear:all", "rep:list:all", "Yes, Clear All"))
            else:
                n = db.clear_reports(None)
                safe_edit(call, f"<b>All clear: {n} reports delete ho gaye.</b>", ui.stats_kb())
        elif data == "tpl:add":
            set_state(uid, {"step": "tpl_category"})
            safe_edit(call, "<b>New Template (1/3):</b> Category select kijiye:", ui.category_kb("tplcat"))
        elif data.startswith("tplcat:"):
            cat = data.split(":", 1)[1]
            if cat in ui.CATEGORIES:
                set_state(uid, {"step": "tpl_title", "category": cat})
                safe_edit(call, f"<b>Category:</b> {ui.esc(ui.CATEGORIES[cat])}\n\n<b>New Template (2/3):</b> Short title bhejiye (max 40 chars):", ui.cancel_kb())
        elif data.startswith("tpl:view:"):
            parts = data.split(":")
            tpl = db.get_template(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not tpl:
                show_templates_list(call)
                return
            safe_edit(call, ui.format_template_card(tpl), ui.template_detail_kb(tpl["template_id"]))
        elif data.startswith("tpl:use:"):
            parts = data.split(":")
            tpl = db.get_template(int(parts[2])) if len(parts) == 3 and parts[2].isdigit() else None
            if not tpl:
                show_templates_list(call)
                return
            set_state(uid, {"step": "group_link", "category": tpl["category"], "preset_reason": tpl["reason"]})
            safe_edit(call, f"<b>Template Active:</b> {ui.esc(tpl['title'])}\n\n<b>Step 1/2:</b> Group/Channel link ya <code>@username</code> bhejiye:", ui.cancel_kb())
        elif data.startswith("tpl:delask:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                safe_edit(call, f"<b>Delete Template #{parts[2]}?</b>", ui.yes_no_kb(f"tpl:del:{parts[2]}", f"tpl:view:{parts[2]}"))
        elif data.startswith("tpl:del:"):
            parts = data.split(":")
            if len(parts) == 3 and parts[2].isdigit():
                db.delete_template(int(parts[2]))
            show_templates_list(call)
        elif data.startswith("cat:"):
            cat = data.split(":", 1)[1]
            if cat in ui.CATEGORIES:
                set_state(uid, {"step": "group_link", "category": cat})
                safe_edit(call, f"<b>Category:</b> {ui.esc(ui.CATEGORIES[cat])}\n\n<b>Step 2/4:</b> Group/Channel link ya <code>@username</code> bhejiye:", ui.cancel_kb())
        elif data == "step:skip_msg":
            state = get_state(uid)
            if state and state.get("step") == "msg_link":
                state.update({"msg_link": "N/A", "evidence_file_id": ""})
                if state.get("preset_reason"):
                    state.update({"reason": state["preset_reason"], "step": "confirm"})
                    set_state(uid, state)
                    preview = (
                        "<b>Confirm Report</b>\n<blockquote>"
                        f"<b>Category:</b> {ui.esc(ui.CATEGORIES.get(state['category'], state['category']))}\n"
                        f"<b>Group:</b> {ui.esc(state['group_link'])}\n"
                        "<b>Message:</b> N/A\n"
                        f"<b>Reason:</b> {ui.esc(state['reason'])}\n"
                        "<b>Assign:</b> Auto (next Duty ON admin)</blockquote>"
                    )
                    safe_edit(call, preview, ui.confirm_kb())
                else:
                    state["step"] = "reason"
                    set_state(uid, state)
                    safe_edit(call, "<b>Step 4/4:</b> Report reason/detail likhiye (max 400 chars):", ui.cancel_kb())
        elif data == "step:cancel":
            pop_state(uid)
            safe_edit(call, "Active draft cancel ho gaya.", ui.main_menu_kb(is_owner(uid)))
        elif data == "step:confirm":
            with state_lock:
                state = user_states.get(uid)
                if not state or state.get("step") != "confirm":
                    return
                state = user_states.pop(uid)
            finalize_save(call.message.chat.id, uid, call.from_user.username or "", state, send_copy=True, edit_call=call)
    finally:
        ack()

def send_confirm_preview(chat_id: int, state: dict, dup_note: str = "") -> None:
    preview = (
        "<b>Confirm Report</b>\n<blockquote>"
        f"<b>Category:</b> {ui.esc(ui.CATEGORIES.get(state['category'], state['category']))}\n"
        f"<b>Group:</b> {ui.esc(state['group_link'])}\n"
        f"<b>Message:</b> {ui.esc(state['msg_link'])}\n"
        f"<b>Reason:</b> {ui.esc(state['reason'])}\n"
        "<b>Assign:</b> Auto (next Duty ON admin)</blockquote>"
    )
    if dup_note:
        preview += f"\n\n<i>{ui.esc(dup_note)}</i>"
    bot.send_message(chat_id, preview, reply_markup=ui.confirm_kb(), disable_web_page_preview=True)

@bot.message_handler(
    content_types=["text", "photo"],
    func=lambda m: (
        m.chat.type == "private" and m.from_user is not None
        and has_access(m.from_user.id)
        and get_state(m.from_user.id) is not None
        and not (m.text or "").startswith("/")
    ),
)
def handle_steps(message):
    uid, state = message.from_user.id, get_state(message.from_user.id)
    if not state:
        return
    step = state.get("step")
    text = (message.text or "").strip()

    if step == "fast_reason":
        if message.photo:
            cap = (message.caption or "").strip()
            if len(cap) < 5:
                with state_lock:
                    cur = user_states.get(uid)
                    if cur and cur.get("step") == "fast_reason":
                        cur["evidence_file_id"] = message.photo[-1].file_id
                        snap = dict(cur)
                    else:
                        return
                bot.send_message(message.chat.id, "Screenshot attach ho gaya! Ab kam se kam 5 characters ka reason likh kar bhejiye.", reply_markup=ui.fast_intake_kb(snap.get("category", "drugs"), bool(db.list_templates(limit=1))))
                return
            reason_val = cap[:400]
            ev_id = message.photo[-1].file_id
        else:
            if len(text) < 5:
                bot.send_message(message.chat.id, "Kam se kam 5 characters ka report reason likhiye.", reply_markup=ui.cancel_kb())
                return
            reason_val = text[:400]
            ev_id = state.get("evidence_file_id", "")
        with state_lock:
            cur = user_states.get(uid)
            if not cur or cur.get("step") != "fast_reason":
                return
            saved_state = user_states.pop(uid)
        saved_state["reason"] = reason_val
        saved_state["evidence_file_id"] = ev_id
        finalize_save(message.chat.id, uid, message.from_user.username or "", saved_state, send_copy=True)
    elif step == "search_query":
        if not text:
            bot.send_message(message.chat.id, "Keyword, <code>@username</code>, link ya Ticket ID text mein bhejiye.", reply_markup=ui.cancel_kb())
            return
        pop_state(uid)
        render_search_results(message.chat.id, text)
    elif step == "add_admin" and is_owner(uid):
        if not text.isdigit():
            bot.send_message(message.chat.id, "Valid numeric Telegram User ID bhejiye.", reply_markup=ui.cancel_kb())
            return
        target = int(text)
        if target == config.OWNER_ID:
            pop_state(uid)
            bot.send_message(message.chat.id, "Owner pehle se authorized hai.", reply_markup=ui.admins_kb(db.list_admins()))
            return
        uname, fname = fetch_user_meta(target)
        db.add_admin(target, uid, uname, fname)
        pop_state(uid)
        try:
            bot.send_message(target, "Aapko is Report Bot mein <b>Admin</b> permission mili hai. /start bhejiye.")
        except Exception:
            pass
        bot.send_message(message.chat.id, f"Admin added (Duty ON): <code>{target}</code>\n\n{admins_panel_text()}", reply_markup=ui.admins_kb(db.list_admins()))
    elif step == "tpl_title":
        if len(text) < 2:
            bot.send_message(message.chat.id, "Kam se kam 2 characters ka title likhiye.", reply_markup=ui.cancel_kb())
            return
        state.update({"title": text[:40], "step": "tpl_reason"})
        set_state(uid, state)
        bot.send_message(message.chat.id, "<b>New Template (3/3):</b> Ab saved reason/text likhiye (max 400 chars):", reply_markup=ui.cancel_kb())
    elif step == "tpl_reason":
        if len(text) < 5:
            bot.send_message(message.chat.id, "Kam se kam 5 characters ka reason likhiye.", reply_markup=ui.cancel_kb())
            return
        saved = db.save_template(state["title"], state["category"], text[:400], uid)
        pop_state(uid)
        bot.send_message(message.chat.id, f"<b>Template Saved!</b>\n{ui.format_template_card(saved)}", reply_markup=ui.template_detail_kb(saved["template_id"]))
    elif step == "group_link":
        link = ui.normalize_tg_link(text)
        if not link:
            bot.send_message(message.chat.id, "Valid Telegram link ya <code>@username</code> bhejiye.", reply_markup=ui.cancel_kb())
            return
        state.update({"group_link": link, "step": "msg_link"})
        set_state(uid, state)
        dup, _ = db.find_duplicate(link)
        note = ""
        if dup:
            note = f"\n\n<i>Note: Is group ka ticket <code>#RPT-{dup['report_id']}</code> ({ui.esc(dup['status'])}) pehle se saved hai. Naya message ho to continue kijiye.</i>"
        bot.send_message(message.chat.id, f"<b>Step 3/4:</b> Message link bhejiye, screenshot photo bhejiye, ya <b>Skip</b> dabaiye:{note}", reply_markup=ui.msg_link_kb())
    elif step == "msg_link":
        if message.photo:
            state["evidence_file_id"] = message.photo[-1].file_id
            state["msg_link"] = ui.normalize_tg_link(message.caption or "") or "Screenshot attached"
        else:
            msg_link = ui.normalize_tg_link(text)
            if not msg_link:
                bot.send_message(message.chat.id, "Valid message link ya screenshot bhejiye, ya <b>Skip</b> dabaiye.", reply_markup=ui.msg_link_kb())
                return
            state.update({"msg_link": msg_link, "evidence_file_id": ""})
        dup, mtype = db.find_duplicate(state["group_link"], state["msg_link"])
        dup_note = ""
        if dup and mtype == "message":
            dup_note = f"Warning: Ye exact message link pehle se #RPT-{dup['report_id']} mein saved hai!"
        if state.get("preset_reason"):
            state.update({"reason": state["preset_reason"], "step": "confirm"})
            set_state(uid, state)
            send_confirm_preview(message.chat.id, state, dup_note)
        else:
            state["step"] = "reason"
            set_state(uid, state)
            extra = f"\n\n<i>{ui.esc(dup_note)}</i>" if dup_note else ""
            bot.send_message(message.chat.id, f"<b>Step 4/4:</b> Short reason/detail likhiye (max 400 chars):{extra}", reply_markup=ui.cancel_kb())
    elif step == "reason":
        if len(text) < 5:
            bot.send_message(message.chat.id, "Kam se kam 5 characters ka reason likhiye.", reply_markup=ui.cancel_kb())
            return
        state.update({"reason": text[:400], "step": "confirm"})
        set_state(uid, state)
        send_confirm_preview(message.chat.id, state)

@bot.message_handler(
    content_types=["text", "photo"],
    func=lambda m: (
        m.chat.type == "private"
        and m.from_user is not None
        and not (m.text or "").startswith("/")
        and ui.split_tg_link((m.text or m.caption or "").strip())[0] is not None
        and has_access(m.from_user.id)
        and get_state(m.from_user.id) is None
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
        kind = "exact message link" if mtype == "message" else "group link"
        dup_note = f"Note: Ye {kind} pehle se #RPT-{dup['report_id']} ({dup['status']}) mein saved hai."
    state = {
        "step": "fast_reason",
        "category": "drugs",
        "group_link": gl,
        "msg_link": ml,
        "evidence_file_id": ev_id,
        "dup_note": dup_note,
    }
    set_state(uid, state)
    has_tpl = bool(db.list_templates(limit=1))
    bot.send_message(
        message.chat.id, fast_intake_text(state),
        reply_markup=ui.fast_intake_kb("drugs", has_tpl),
        disable_web_page_preview=True,
    )

if __name__ == "__main__":
    logging.info("Bot start ho raha hai...")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
