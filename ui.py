import html
import re
from telebot import types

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

def main_menu_kb(is_owner: bool = False) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("Submit Report", callback_data="menu:report"),
        types.InlineKeyboardButton("My Reports", callback_data="menu:my"),
    )
    kb.add(
        types.InlineKeyboardButton("Track Status", callback_data="menu:status"),
        types.InlineKeyboardButton("Official Steps", callback_data="menu:tips"),
    )
    if is_owner:
        kb.add(types.InlineKeyboardButton("Owner Panel", callback_data="menu:admin"))
    return kb

def category_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(*[types.InlineKeyboardButton(v, callback_data=f"cat:{k}") for k, v in CATEGORIES.items()])
    kb.add(types.InlineKeyboardButton("Cancel", callback_data="step:cancel"))
    return kb

def msg_link_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("Skip", callback_data="step:skip_msg"),
        types.InlineKeyboardButton("Cancel", callback_data="step:cancel"),
    )
    return kb

def cancel_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("Cancel", callback_data="step:cancel"))
    return kb

def confirm_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("Confirm & Submit", callback_data="step:confirm"),
        types.InlineKeyboardButton("Cancel", callback_data="step:cancel"),
    )
    return kb

def admin_menu_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("Pending Queue", callback_data="adm:pending"),
        types.InlineKeyboardButton("Refresh Stats", callback_data="adm:stats"),
    )
    kb.add(types.InlineKeyboardButton("Back to Home", callback_data="menu:home"))
    return kb

def pending_list_kb(reports: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    btns = [
        types.InlineKeyboardButton(f"#RPT-{r['report_id']} ({r['category']})", callback_data=f"adm:view:{r['report_id']}")
        for r in reports
    ]
    if btns:
        kb.add(*btns)
    kb.add(types.InlineKeyboardButton("Owner Panel", callback_data="menu:admin"))
    return kb

def review_kb(report: dict, include_actions: bool = True) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    link_btns = []
    if str(report.get("group_link", "")).startswith("https://t.me/"):
        link_btns.append(types.InlineKeyboardButton("Open Group", url=report["group_link"]))
    if str(report.get("msg_link", "")).startswith("https://t.me/"):
        link_btns.append(types.InlineKeyboardButton("Open Message", url=report["msg_link"]))
    if link_btns:
        kb.add(*link_btns)
    if include_actions and report.get("status") == "pending":
        rid = report["report_id"]
        kb.add(
            types.InlineKeyboardButton("Mark Verified", callback_data=f"adm:verify:{rid}"),
            types.InlineKeyboardButton("Reject", callback_data=f"adm:reject:{rid}"),
        )
    return kb

def format_report_card(r: dict) -> str:
    cat = CATEGORIES.get(r["category"], r["category"])
    st = STATUS_LABELS.get(r["status"], r["status"])
    utag = f"@{esc(r['username'])}" if r.get("username") else f"<code>{r['user_id']}</code>"
    group_safe = esc(str(r.get("group_link", ""))[:120])
    msg_safe = esc(str(r.get("msg_link", ""))[:120])
    reason_safe = esc(str(r.get("reason", ""))[:300])
    lines = [
        f"<b>ʀᴇᴘᴏʀᴛ ᴛɪᴄᴋᴇᴛ #RPT-{r['report_id']}</b>",
        "<blockquote>"
        f"<b>Status:</b> {esc(st)}\n"
        f"<b>Category:</b> {esc(cat)}\n"
        f"<b>By:</b> {utag} (<code>{r['user_id']}</code>)\n"
        f"<b>Group:</b> {group_safe}\n"
        f"<b>Message:</b> {msg_safe}\n"
        f"<b>Reason:</b> {reason_safe}\n"
        f"<b>Time:</b> {esc(r['created_at'])}"
        "</blockquote>",
    ]
    if r.get("updated_at"):
        lines.append(f"<i>Updated: {esc(r['updated_at'])}</i>")
    return "\n".join(lines)
