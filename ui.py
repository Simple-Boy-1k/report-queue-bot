import html
import re
from telebot import types

class ColorButton(types.InlineKeyboardButton):
    def __init__(self, text, style=None, **kwargs):
        super().__init__(text, **kwargs)
        self._btn_style = style

    def to_dict(self):
        data = super().to_dict()
        if self._btn_style in ("primary", "success", "danger"):
            data["style"] = self._btn_style
        return data

def btn(text: str, style: str = "primary", callback_data: str = None, url: str = None) -> ColorButton:
    kw = {}
    if callback_data is not None:
        kw["callback_data"] = callback_data
    if url is not None:
        kw["url"] = url
    return ColorButton(text, style=style, **kw)

CATEGORIES = {
    "drugs": "Illegal Drugs",
    "scam": "Scam / Fraud",
    "violence": "Violence / Threats",
    "spam": "Spam / Malware",
    "other": "Other",
}
STATUS_LABELS = {
    "pending": "Pending Review",
    "verified": "Verified",
    "rejected": "Rejected",
}
TG_PATTERN = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/"
    r"((?:c/\d+/\d+(?:/\d+)?)|(?:joinchat/[A-Za-z0-9_-]+)|"
    r"(?:\+[A-Za-z0-9_-]+)|(?:[A-Za-z0-9_]{4,32}(?:/\d+(?:/\d+)?)?))$"
)
USERNAME_PATTERN = re.compile(r"^@([A-Za-z0-9_]{4,32})$")

def esc(value) -> str:
    return html.escape(str(value or ""), quote=True)

def admin_label(a: dict) -> str:
    if a.get("username"):
        return f"@{a['username']}"
    if a.get("first_name"):
        return str(a["first_name"])[:24]
    return str(a["user_id"])

def normalize_tg_link(raw: str):
    if not raw:
        return None
    text = raw.strip().split("?")[0].rstrip("/")
    m_user = USERNAME_PATTERN.match(text)
    if m_user:
        return f"https://t.me/{m_user.group(1)}"
    m_link = TG_PATTERN.match(text)
    if m_link:
        return f"https://t.me/{m_link.group(1)}"
    return None

def split_tg_link(raw: str) -> tuple:
    full = normalize_tg_link(raw)
    if not full:
        return None, None
    path = full.split("https://t.me/", 1)[1]
    if path.startswith(("+", "joinchat/")):
        return full, "N/A"
    if path.startswith("c/"):
        return full, full
    if "/" in path:
        return f"https://t.me/{path.split('/', 1)[0]}", full
    return full, "N/A"

def main_menu_kb(is_owner: bool = False) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Save Report", "success", callback_data="menu:save"),
        btn("Saved Reports", "primary", callback_data="menu:saved"),
    )
    kb.row(
        btn("My Assigned", "primary", callback_data="menu:assigned"),
        btn("Templates", "primary", callback_data="menu:templates"),
    )
    kb.row(
        btn("Search", "primary", callback_data="menu:search"),
        btn("Export Brief", "success", callback_data="menu:export"),
    )
    kb.row(
        btn("Stats", "primary", callback_data="menu:stats"),
        btn("Official Steps", "primary", callback_data="menu:tips"),
    )
    if is_owner:
        kb.row(btn("Manage Admins", "danger", callback_data="menu:admins"))
    return kb

def category_kb(prefix: str = "cat") -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(*[btn(v, "primary", callback_data=f"{prefix}:{k}") for k, v in CATEGORIES.items()])
    kb.row(btn("Cancel", "danger", callback_data="step:cancel"))
    return kb

def fast_intake_kb(active_cat: str = "drugs", has_templates: bool = False) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    cat_btns = [
        btn(f"• {v} •", "success", callback_data=f"fcat:{k}")
        if k == active_cat else btn(v, "primary", callback_data=f"fcat:{k}")
        for k, v in CATEGORIES.items()
    ]
    kb.add(*cat_btns)
    bottom = []
    if has_templates:
        bottom.append(btn("Use Template", "success", callback_data="ftpl:open"))
    bottom.append(btn("Cancel", "danger", callback_data="step:cancel"))
    kb.row(*bottom)
    return kb

def fast_templates_kb(templates: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    btns = [btn(t["title"][:22], "success", callback_data=f"ftpl:apply:{t['template_id']}") for t in templates]
    if btns:
        kb.add(*btns)
    kb.row(
        btn("Back", "primary", callback_data="ftpl:back"),
        btn("Cancel", "danger", callback_data="step:cancel"),
    )
    return kb

def msg_link_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Skip", "primary", callback_data="step:skip_msg"),
        btn("Cancel", "danger", callback_data="step:cancel"),
    )
    return kb

def cancel_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(btn("Cancel", "danger", callback_data="step:cancel"))
    return kb

def confirm_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Confirm & Save", "success", callback_data="step:confirm"),
        btn("Cancel", "danger", callback_data="step:cancel"),
    )
    return kb

def yes_no_kb(yes_cb: str, no_cb: str, yes_label: str = "Yes, Delete") -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn(yes_label, "danger", callback_data=yes_cb),
        btn("No, Back", "primary", callback_data=no_cb),
    )
    return kb

def reports_list_kb(reports: list, active: str = "all", is_owner: bool = False) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    def fl(name, key):
        return f"• {name} •" if active == key else name
    kb.row(
        btn(fl("All", "all"), "primary", callback_data="rep:list:all"),
        btn(fl("Pending", "pending"), "primary", callback_data="rep:list:pending"),
    )
    kb.row(
        btn(fl("Verified", "verified"), "success", callback_data="rep:list:verified"),
        btn(fl("Rejected", "rejected"), "danger", callback_data="rep:list:rejected"),
    )
    kb.row(
        btn(fl("My Assigned", "assigned"), "primary", callback_data="rep:list:assigned"),
        btn("Search", "primary", callback_data="menu:search"),
    )
    items = []
    for r in reports:
        st_color = "success" if r["status"] == "verified" else ("danger" if r["status"] == "rejected" else "primary")
        items.append(btn(f"#RPT-{r['report_id']} | {r['category']}", st_color, callback_data=f"rep:view:{r['report_id']}"))
    if items:
        kb.add(*items)
    clear_row = [btn("Clear Rejected", "danger", callback_data="rep:clearask:rejected")]
    if is_owner:
        clear_row.append(btn("Clear All", "danger", callback_data="rep:clearask:all"))
    kb.row(*clear_row)
    kb.row(btn("Back to Home", "primary", callback_data="menu:home"))
    return kb

def search_results_kb(reports: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    items = []
    for r in reports:
        st_color = "success" if r["status"] == "verified" else ("danger" if r["status"] == "rejected" else "primary")
        items.append(btn(f"#RPT-{r['report_id']} | {r['category']}", st_color, callback_data=f"rep:view:{r['report_id']}"))
    if items:
        kb.add(*items)
    kb.row(
        btn("Search Again", "primary", callback_data="menu:search"),
        btn("Back to Home", "primary", callback_data="menu:home"),
    )
    return kb

def export_menu_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Copy Summary (All)", "primary", callback_data="exp:copy:all"),
        btn("Copy Verified", "success", callback_data="exp:copy:verified"),
    )
    kb.row(
        btn("CSV File (All)", "primary", callback_data="exp:csv:all"),
        btn("CSV (Verified)", "success", callback_data="exp:csv:verified"),
    )
    kb.row(
        btn("TXT Brief (All)", "primary", callback_data="exp:txt:all"),
        btn("TXT (Verified)", "success", callback_data="exp:txt:verified"),
    )
    kb.row(btn("Back to Home", "primary", callback_data="menu:home"))
    return kb

def report_detail_kb(report: dict, include_back: bool = True) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    links = []
    gl = str(report.get("group_link", ""))
    ml = str(report.get("msg_link", ""))
    if gl.startswith("https://t.me/"):
        links.append(btn("Open Group", "primary", url=gl))
    if ml.startswith("https://t.me/") and ml != gl:
        links.append(btn("Open Message", "primary", url=ml))
    if links:
        kb.row(*links)
    rid, st = report["report_id"], report.get("status")
    actions = []
    if st != "verified":
        actions.append(btn("Verify", "success", callback_data=f"rep:verify:{rid}"))
    if st != "rejected":
        actions.append(btn("Reject", "danger", callback_data=f"rep:reject:{rid}"))
    if actions:
        kb.row(*actions)
    kb.row(
        btn("Copy Complaint", "success", callback_data=f"rep:copy:{rid}"),
        btn("Reassign", "primary", callback_data=f"rep:reassign:{rid}"),
    )
    bottom = [btn("Delete", "danger", callback_data=f"rep:delask:{rid}")]
    if include_back:
        bottom.append(btn("Back to List", "primary", callback_data="rep:list:all"))
    kb.row(*bottom)
    return kb

def copy_complaint_kb(report: dict) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    links = []
    gl = str(report.get("group_link", ""))
    ml = str(report.get("msg_link", ""))
    if gl.startswith("https://t.me/"):
        links.append(btn("Open Group", "primary", url=gl))
    if ml.startswith("https://t.me/") and ml != gl:
        links.append(btn("Open Message", "primary", url=ml))
    if links:
        kb.row(*links)
    kb.row(
        btn("View Ticket", "primary", callback_data=f"rep:view:{report['report_id']}"),
        btn("Export Brief", "success", callback_data="menu:export"),
    )
    return kb

def templates_list_kb(templates: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    btns = [btn(t["title"][:22], "primary", callback_data=f"tpl:view:{t['template_id']}") for t in templates]
    if btns:
        kb.add(*btns)
    kb.row(
        btn("Add Template", "success", callback_data="tpl:add"),
        btn("Back to Home", "primary", callback_data="menu:home"),
    )
    return kb

def template_detail_kb(tid: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Use in Report", "success", callback_data=f"tpl:use:{tid}"),
        btn("Delete", "danger", callback_data=f"tpl:delask:{tid}"),
    )
    kb.row(btn("Back to Templates", "primary", callback_data="menu:templates"))
    return kb

def admins_kb(admins: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(btn("Add Admin", "success", callback_data="adm:add"))
    for a in admins:
        uid = a["user_id"]
        active = a.get("active", True)
        short = (a.get("first_name") or a.get("username") or str(uid))[:12]
        cnt = int(a.get("assigned_count", 0))
        t_txt = f"{short} • ON ({cnt})" if active else f"{short} • OFF ({cnt})"
        t_style = "success" if active else "danger"
        kb.row(
            btn(t_txt, t_style, callback_data=f"adm:toggle:{uid}"),
            btn("Remove", "danger", callback_data=f"adm:delask:{uid}"),
        )
    kb.row(btn("Back to Home", "primary", callback_data="menu:home"))
    return kb

def stats_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Refresh Stats", "primary", callback_data="menu:stats"),
        btn("Export Brief", "success", callback_data="menu:export"),
    )
    kb.row(btn("Back to Home", "primary", callback_data="menu:home"))
    return kb

def after_save_kb(rid: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("View Ticket", "primary", callback_data=f"rep:view:{rid}"),
        btn("Copy Complaint", "success", callback_data=f"rep:copy:{rid}"),
    )
    kb.row(
        btn("Save Another", "success", callback_data="menu:save"),
        btn("Back to Home", "primary", callback_data="menu:home"),
    )
    return kb

def format_report_card(r: dict) -> str:
    cat = CATEGORIES.get(r["category"], r["category"])
    st = STATUS_LABELS.get(r["status"], r["status"])
    utag = f"@{esc(r['username'])}" if r.get("username") else f"<code>{r['user_id']}</code>"
    if r.get("assigned_to"):
        albl = esc(str(r.get("assigned_label") or r["assigned_to"])[:32])
        assigned_line = f"{albl} (<code>{r['assigned_to']}</code>)"
    else:
        assigned_line = "Unassigned (No ON admin)"
    lines = [
        f"<b>ʀᴇᴘᴏʀᴛ ᴛɪᴄᴋᴇᴛ #RPT-{r['report_id']}</b>",
        "<blockquote>"
        f"<b>Status:</b> {esc(st)}\n"
        f"<b>Category:</b> {esc(cat)}\n"
        f"<b>Assigned To:</b> {assigned_line}\n"
        f"<b>Saved By:</b> {utag} (<code>{r['user_id']}</code>)\n"
        f"<b>Group:</b> {esc(str(r.get('group_link', ''))[:120])}\n"
        f"<b>Message:</b> {esc(str(r.get('msg_link', ''))[:120])}\n"
        f"<b>Reason:</b> {esc(str(r.get('reason', ''))[:280])}\n"
        f"<b>Time:</b> {esc(r['created_at'])}"
        "</blockquote>",
    ]
    if r.get("updated_at"):
        lines.append(f"<i>Updated: {esc(r['updated_at'])}</i>")
    return "\n".join(lines)

def format_copy_complaint(r: dict) -> str:
    cat = CATEGORIES.get(r.get("category", ""), r.get("category", ""))
    ev = "Screenshot attached (saved in bot/log channel)" if r.get("evidence_file_id") else "None"
    raw_block = (
        f"Report Ticket: #RPT-{r.get('report_id', '')}\n"
        f"Category: {cat}\n"
        f"Group/Channel: {r.get('group_link', '-')}\n"
        f"Message Link: {r.get('msg_link', 'N/A')}\n"
        f"Evidence: {ev}\n"
        f"Date/Time: {r.get('created_at', '-')}\n"
        f"Details: {str(r.get('reason', '-')).strip()}"
    )[:3500]
    return (
        f"<b>ᴄᴏᴘʏ-ʀᴇᴀᴅʏ ᴄᴏᴍᴘʟᴀɪɴᴛ (#RPT-{r.get('report_id', '')})</b>\n"
        f"<pre>{html.escape(raw_block, quote=False)}</pre>\n"
        "<i>Box par tap karke copy kijiye — Telegram Report box ya cybercrime.gov.in (emergency: 112) mein paste karne ke liye ready.</i>"
    )

def format_template_card(t: dict) -> str:
    cat = CATEGORIES.get(t["category"], t["category"])
    return (
        f"<b>ꜱᴀᴠᴇᴅ ᴛᴇᴍᴘʟᴀᴛᴇ #{t['template_id']}</b>\n<blockquote>"
        f"<b>Title:</b> {esc(t['title'])}\n"
        f"<b>Category:</b> {esc(cat)}\n"
        f"<b>Reason:</b> {esc(str(t['reason'])[:350])}\n"
        f"<b>Saved At:</b> {esc(t['created_at'])}"
        "</blockquote>"
    )
