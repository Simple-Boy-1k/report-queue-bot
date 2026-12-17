import csv
import html
import io
from datetime import datetime, timedelta, timezone
from ui import CATEGORIES, STATUS_LABELS

IST = timezone(timedelta(hours=5, minutes=30))

def _stamp() -> str:
    return datetime.now(IST).strftime("%Y%m%d_%H%M")

def _now_label() -> str:
    return datetime.now(IST).strftime("%d-%m-%Y %I:%M %p IST")

def _csv_cell(val) -> str:
    s = str(val if val is not None else "")
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s

def build_csv_bytes(reports: list, filter_name: str = "all") -> io.BytesIO:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Ticket ID", "Status", "Category", "Group Link",
        "Message Link", "Reason", "Assigned To", "Saved By",
        "Created At", "Updated At",
    ])
    for r in reports:
        cat = CATEGORIES.get(r.get("category", ""), r.get("category", ""))
        st = STATUS_LABELS.get(r.get("status", ""), r.get("status", ""))
        assigned = (
            f"{r.get('assigned_label', '')} ({r['assigned_to']})"
            if r.get("assigned_to") else "Unassigned"
        )
        saved_by = (
            f"@{r['username']} ({r.get('user_id', '')})"
            if r.get("username") else str(r.get("user_id", ""))
        )
        writer.writerow([
            _csv_cell(f"#RPT-{r.get('report_id', '')}"),
            _csv_cell(st),
            _csv_cell(cat),
            _csv_cell(r.get("group_link", "")),
            _csv_cell(r.get("msg_link", "")),
            _csv_cell(r.get("reason", "")),
            _csv_cell(assigned),
            _csv_cell(saved_by),
            _csv_cell(r.get("created_at", "")),
            _csv_cell(r.get("updated_at") or "-"),
        ])
    bio = io.BytesIO(buf.getvalue().encode("utf-8-sig"))
    bio.name = f"reports_{filter_name}_{_stamp()}.csv"
    bio.seek(0)
    return bio

def build_complaint_txt_bytes(reports: list, filter_name: str = "all") -> io.BytesIO:
    lines = [
        "OFFICIAL COMPLAINT EVIDENCE BRIEF",
        "================================",
        f"Generated At: {_now_label()}",
        f"Filter: {filter_name.upper()}",
        f"Total Entries: {len(reports)}",
        "Submission Portal: https://cybercrime.gov.in | Emergency: 112",
        "--------------------------------",
        "",
    ]
    for idx, r in enumerate(reports, 1):
        cat = CATEGORIES.get(r.get("category", ""), r.get("category", ""))
        st = STATUS_LABELS.get(r.get("status", ""), r.get("status", ""))
        ev_note = "Yes (photo stored in bot/log channel)" if r.get("evidence_file_id") else "No"
        lines.extend([
            f"{idx}. Ticket #RPT-{r.get('report_id', '')} [{st}]",
            f"   Category : {cat}",
            f"   Group    : {r.get('group_link', '-')}",
            f"   Message  : {r.get('msg_link', '-')}",
            f"   Evidence : {ev_note}",
            f"   Reason   : {r.get('reason', '-')}",
            f"   Logged   : {r.get('created_at', '-')}",
            "",
        ])
    bio = io.BytesIO("\n".join(lines).encode("utf-8"))
    bio.name = f"complaint_brief_{filter_name}_{_stamp()}.txt"
    bio.seek(0)
    return bio

def build_copy_summary_html(reports: list, filter_name: str = "all") -> str:
    header = (
        f"<b>ᴄᴏᴍᴘʟᴀɪɴᴛ ꜱᴜᴍᴍᴀʀʏ ({html.escape(filter_name.upper())})</b>\n"
        f"Total: {len(reports)} | {html.escape(_now_label())}\n\n"
    )
    chunks = []
    used = 0
    shown = 0
    for r in reports:
        cat = CATEGORIES.get(r.get("category", ""), r.get("category", ""))
        reason_short = str(r.get("reason", "")).replace("\n", " ")[:110]
        entry = (
            f"#RPT-{r.get('report_id', '')} | {cat} | {str(r.get('status', '')).upper()}\n"
            f"Group: {r.get('group_link', '-')}\n"
            f"Msg: {r.get('msg_link', '-')}\n"
            f"Reason: {reason_short}\n"
            f"Time: {r.get('created_at', '-')}\n\n"
        )
        if used + len(entry) > 3200:
            break
        chunks.append(html.escape(entry, quote=False))
        used += len(entry)
        shown += 1
    body = "<pre>" + "".join(chunks).strip() + "</pre>"
    footer = ""
    if shown < len(reports):
        left = len(reports) - shown
        footer = f"\n\n<i>+{left} aur tickets hain — poora record dekhne ke liye TXT Brief ya CSV File download kijiye.</i>"
    return header + body + footer
