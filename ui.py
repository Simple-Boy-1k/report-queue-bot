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

def main_menu_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Save Proof", "success", callback_data="menu:save"),
        btn("Saved List", "primary", callback_data="menu:list"),
    )
    kb.row(
        btn("Search", "primary", callback_data="menu:search"),
        btn("Export", "success", callback_data="menu:export"),
    )
    return kb

def category_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(*[btn(v, "primary", callback_data=f"cat:{k}") for k, v in CATEGORIES.items()])
    kb.row(btn("Cancel", "danger", callback_data="step:cancel"))
    return kb

def fast_cat_kb(active_cat: str = "drugs") -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    btns = [
        btn(f"• {v} •", "success", callback_data=f"fcat:{k}")
        if k == active_cat else btn(v, "primary", callback_data=f"fcat:{k}")
        for k, v in CATEGORIES.items()
    ]
    kb.add(*btns)
    kb.row(btn("Cancel", "danger", callback_data="step:cancel"))
    return kb

def msg_step_kb() -> types.InlineKeyboardMarkup:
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

def yes_no_kb(yes_cb: str, no_cb: str, yes_label: str = "Yes, Delete") -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn(yes_label, "danger", callback_data=yes_cb),
        btn("No, Back", "primary", callback_data=no_cb),
    )
    return kb

def list_kb(reports: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    if reports:
        kb.add(*[btn(f"#RPT-{r['report_id']} | {r['category']}", "primary", callback_data=f"rep:view:{r['report_id']}") for r in reports])
        kb.row(
            btn("Clear All", "danger", callback_data="rep:clearask"),
            btn("Home", "primary", callback_data="menu:home"),
        )
    else:
        kb.row(
            btn("Save Proof", "success", callback_data="menu:save"),
            btn("Home", "primary", callback_data="menu:home"),
        )
    return kb

def search_kb(reports: list) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup(row_width=2)
    if reports:
        kb.add(*[btn(f"#RPT-{r['report_id']} | {r['category']}", "primary", callback_data=f"rep:view:{r['report_id']}") for r in reports])
    kb.row(
        btn("Search Again", "primary", callback_data="menu:search"),
        btn("Home", "primary", callback_data="menu:home"),
    )
    return kb

def export_kb() -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("Copy Summary", "primary", callback_data="exp:copy"),
        btn("CSV File", "primary", callback_data="exp:csv"),
    )
    kb.row(
        btn("TXT Brief", "success", callback_data="exp:txt"),
        btn("Home", "primary", callback_data="menu:home"),
    )
    return kb

def _link_buttons(report: dict) -> list:
    links = []
    gl = str(report.get("group_link", ""))
    ml = str(report.get("msg_link", ""))
    if gl.startswith("https://t.me/"):
        links.append(btn("Open Group", "primary", url=gl))
    if ml.startswith("https://t.me/") and ml != gl:
        links.append(btn("Open Message", "primary", url=ml))
    return links

def ticket_kb(report: dict, include_back: bool = True) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    links = _link_buttons(report)
    if links:
        kb.row(*links)
    rid = report["report_id"]
    kb.row(
        btn("Copy Text", "success", callback_data=f"rep:copy:{rid}"),
        btn("Delete", "danger", callback_data=f"rep:delask:{rid}"),
    )
    if include_back:
        kb.row(
            btn("Back to List", "primary", callback_data="menu:list"),
            btn("Home", "primary", callback_data="menu:home"),
        )
    return kb

def copy_kb(report: dict) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    links = _link_buttons(report)
    if links:
        kb.row(*links)
    kb.row(
        btn("View Ticket", "primary", callback_data=f"rep:view:{report['report_id']}"),
        btn("Home", "primary", callback_data="menu:home"),
    )
    return kb

def after_save_kb(rid: int) -> types.InlineKeyboardMarkup:
    kb = types.InlineKeyboardMarkup()
    kb.row(
        btn("View Ticket", "primary", callback_data=f"rep:view:{rid}"),
        btn("Copy Text", "success", callback_data=f"rep:copy:{rid}"),
    )
    kb.row(
        btn("Save Another", "success", callback_data="menu:save"),
        btn("Home", "primary", callback_data="menu:home"),
    )
    return kb

def format_ticket(r: dict) -> str:
    cat = CATEGORIES.get(r["category"], r["category"])
    return (
        f"<b>ᴛɪᴄᴋᴇᴛ #RPT-{r['report_id']}</b>\n"
        "<blockquote>"
        f"<b>Category:</b> {esc(cat)}\n"
        f"<b>Group:</b> {esc(str(r.get('group_link', ''))[:120])}\n"
        f"<b>Message:</b> {esc(str(r.get('msg_link', ''))[:120])}\n"
        f"<b>Reason:</b> {esc(str(r.get('reason', ''))[:380])}\n"
        f"<b>Saved:</b> {esc(r.get('created_at', '-'))}"
        "</blockquote>"
    )

def format_copy_text(r: dict) -> str:
    cat = CATEGORIES.get(r.get("category", ""), r.get("category", ""))
    ev = "Screenshot saved in bot" if r.get("evidence_file_id") else "None"
    raw = (
        f"Ticket: #RPT-{r.get('report_id', '')}\n"
        f"Category: {cat}\n"
        f"Group/Channel: {r.get('group_link', '-')}\n"
        f"Message Link: {r.get('msg_link', 'N/A')}\n"
        f"Evidence: {ev}\n"
        f"Date/Time: {r.get('created_at', '-')}\n"
        f"Details: {str(r.get('reason', '-')).strip()}"
    )[:3500]
    return (
        f"<b>ᴄᴏᴘʏ-ʀᴇᴀᴅʏ ᴛᴇxᴛ (#RPT-{r.get('report_id', '')})</b>\n"
        f"<pre>{html.escape(raw, quote=False)}</pre>\n"
        "<i>Box par tap karke copy kijiye — Telegram Report ya cybercrime.gov.in (112) mein paste karne ke liye.</i>"
    )
