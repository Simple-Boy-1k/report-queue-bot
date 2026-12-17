import os
import re
from dotenv import load_dotenv

load_dotenv()

def _parse_int(val: str) -> int:
    val = (val or "").strip()
    return int(val) if re.fullmatch(r"-?\d+", val) else 0

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
MONGO_URI = os.getenv("MONGO_URI", "").strip()
DB_NAME = os.getenv("DB_NAME", "report_queue_bot").strip()
OWNER_ID = _parse_int(os.getenv("OWNER_ID", ""))
LOG_CHANNEL_ID = _parse_int(os.getenv("LOG_CHANNEL_ID", ""))

def validate_config() -> None:
    errors = []
    if not BOT_TOKEN:
        errors.append("BOT_TOKEN missing hai (Config Vars ya .env check karo).")
    if OWNER_ID == 0:
        errors.append("OWNER_ID missing ya invalid hai (numeric ID dalo).")
    if errors:
        raise ValueError("\n".join(errors))
