import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from pymongo import MongoClient, ReturnDocument

IST = timezone(timedelta(hours=5, minutes=30))
LOCAL_FILE = "reports_data.json"

def now_ist() -> str:
    return datetime.now(IST).strftime("%d-%m-%Y %I:%M %p IST")

class Database:
    def __init__(self, mongo_uri: str, db_name: str):
        self.use_mongo = False
        self._lock = threading.Lock()
        self._data = {"last_id": 0, "reports": [], "users": {}}
        if mongo_uri:
            try:
                client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
                client.admin.command("ping")
                self.db = client[db_name]
                self.reports = self.db["reports"]
                self.users = self.db["users"]
                self.counters = self.db["counters"]
                self.use_mongo = True
                logging.info("MongoDB connected (%s).", db_name)
            except Exception as exc:
                logging.warning("MongoDB fail (%s). Local JSON ON.", exc)
        if not self.use_mongo:
            self._load_local()
            logging.info("Local storage active: %s", LOCAL_FILE)

    def _load_local(self) -> None:
        if os.path.exists(LOCAL_FILE):
            try:
                with open(LOCAL_FILE, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except Exception:
                self._data = {"last_id": 0, "reports": [], "users": {}}

    def _save_local(self) -> None:
        with open(LOCAL_FILE, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def _next_id(self) -> int:
        if self.use_mongo:
            doc = self.counters.find_one_and_update(
                {"_id": "report_id"}, {"$inc": {"seq": 1}},
                upsert=True, return_document=ReturnDocument.AFTER,
            )
            return int(doc["seq"])
        with self._lock:
            self._data["last_id"] += 1
            self._save_local()
            return self._data["last_id"]

    def add_user(self, user_id: int, username: str, first_name: str) -> None:
        uid = int(user_id)
        if self.use_mongo:
            self.users.update_one(
                {"user_id": uid},
                {"$set": {"username": username or "", "first_name": first_name or "", "last_seen": now_ist()}},
                upsert=True,
            )
            return
        with self._lock:
            self._data["users"][str(uid)] = {
                "user_id": uid, "username": username or "",
                "first_name": first_name or "", "last_seen": now_ist(),
            }
            self._save_local()

    def save_report(self, user_id, username, category, group_link, msg_link, reason, evidence_file_id="") -> dict:
        rid = self._next_id()
        doc = {
            "report_id": rid, "user_id": int(user_id),
            "username": username or "", "category": category,
            "group_link": group_link, "msg_link": msg_link,
            "reason": str(reason)[:400], "evidence_file_id": evidence_file_id or "",
            "status": "pending", "reviewed_by": None,
            "created_at": now_ist(), "updated_at": None,
        }
        if self.use_mongo:
            self.reports.insert_one(dict(doc))
            return doc
        with self._lock:
            self._data["reports"].append(doc)
            self._save_local()
            return dict(doc)

    def get_report(self, report_id: int):
        rid = int(report_id)
        if self.use_mongo:
            return self.reports.find_one({"report_id": rid}, {"_id": 0})
        with self._lock:
            for r in self._data["reports"]:
                if r["report_id"] == rid:
                    return dict(r)
        return None

    def update_status(self, report_id: int, status: str, reviewed_by: int):
        rid, now = int(report_id), now_ist()
        if self.use_mongo:
            return self.reports.find_one_and_update(
                {"report_id": rid},
                {"$set": {"status": status, "reviewed_by": int(reviewed_by), "updated_at": now}},
                projection={"_id": 0}, return_document=ReturnDocument.AFTER,
            )
        with self._lock:
            for r in self._data["reports"]:
                if r["report_id"] == rid:
                    r["status"], r["reviewed_by"], r["updated_at"] = status, int(reviewed_by), now
                    self._save_local()
                    return dict(r)
        return None

    def get_pending(self, limit: int = 10) -> list:
        if self.use_mongo:
            return list(self.reports.find({"status": "pending"}, {"_id": 0}).sort("report_id", 1).limit(limit))
        with self._lock:
            return [dict(r) for r in self._data["reports"] if r["status"] == "pending"][:limit]

    def get_user_reports(self, user_id: int, limit: int = 5) -> list:
        uid = int(user_id)
        if self.use_mongo:
            return list(self.reports.find({"user_id": uid}, {"_id": 0}).sort("report_id", -1).limit(limit))
        with self._lock:
            return [dict(r) for r in reversed(self._data["reports"]) if r["user_id"] == uid][:limit]

    def get_stats(self) -> dict:
        if self.use_mongo:
            return {
                "total": self.reports.count_documents({}),
                "pending": self.reports.count_documents({"status": "pending"}),
                "verified": self.reports.count_documents({"status": "verified"}),
                "rejected": self.reports.count_documents({"status": "rejected"}),
                "users": self.users.count_documents({}),
            }
        with self._lock:
            reps = self._data["reports"]
            return {
                "total": len(reps),
                "pending": sum(1 for r in reps if r["status"] == "pending"),
                "verified": sum(1 for r in reps if r["status"] == "verified"),
                "rejected": sum(1 for r in reps if r["status"] == "rejected"),
                "users": len(self._data["users"]),
            }
