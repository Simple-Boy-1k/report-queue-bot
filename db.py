import json
import logging
import os
import re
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
        self._data = {
            "last_id": 0, "last_tpl_id": 0, "assign_idx": 0,
            "reports": [], "admins": [], "templates": [],
        }
        if mongo_uri:
            try:
                client = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
                client.admin.command("ping")
                self.db = client[db_name]
                self.reports = self.db["reports"]
                self.admins = self.db["admins"]
                self.templates = self.db["templates"]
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
                self._data = {}
        self._data.setdefault("last_id", 0)
        self._data.setdefault("last_tpl_id", 0)
        self._data.setdefault("assign_idx", 0)
        self._data.setdefault("reports", [])
        self._data.setdefault("admins", [])
        self._data.setdefault("templates", [])

    def _save_local(self) -> None:
        with open(LOCAL_FILE, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def _next_id(self, counter_name: str = "report_id") -> int:
        if self.use_mongo:
            doc = self.counters.find_one_and_update(
                {"_id": counter_name}, {"$inc": {"seq": 1}},
                upsert=True, return_document=ReturnDocument.AFTER,
            )
            return int(doc["seq"])
        key = "last_id" if counter_name == "report_id" else "last_tpl_id"
        with self._lock:
            self._data[key] = int(self._data.get(key, 0)) + 1
            self._save_local()
            return self._data[key]

    def add_admin(self, user_id: int, added_by: int, username: str = "", first_name: str = "") -> None:
        uid = int(user_id)
        if self.use_mongo:
            set_fields = {"added_by": int(added_by)}
            insert_fields = {"active": True, "assigned_count": 0, "added_at": now_ist()}
            if username:
                set_fields["username"] = username
            else:
                insert_fields["username"] = ""
            if first_name:
                set_fields["first_name"] = first_name
            else:
                insert_fields["first_name"] = ""
            self.admins.update_one(
                {"user_id": uid},
                {"$set": set_fields, "$setOnInsert": insert_fields},
                upsert=True,
            )
            return
        with self._lock:
            for a in self._data["admins"]:
                if a["user_id"] == uid:
                    a["added_by"] = int(added_by)
                    if username:
                        a["username"] = username
                    if first_name:
                        a["first_name"] = first_name
                    a.setdefault("active", True)
                    a.setdefault("assigned_count", 0)
                    self._save_local()
                    return
            self._data["admins"].append({
                "user_id": uid, "added_by": int(added_by),
                "username": username or "", "first_name": first_name or "",
                "active": True, "assigned_count": 0, "added_at": now_ist(),
            })
            self._save_local()

    def toggle_admin(self, user_id: int):
        uid = int(user_id)
        if self.use_mongo:
            doc = self.admins.find_one({"user_id": uid}, {"_id": 0})
            if not doc:
                return None
            return self.admins.find_one_and_update(
                {"user_id": uid},
                {"$set": {"active": not bool(doc.get("active", True))}},
                projection={"_id": 0},
                return_document=ReturnDocument.AFTER,
            )
        with self._lock:
            for a in self._data["admins"]:
                if a["user_id"] == uid:
                    a["active"] = not bool(a.get("active", True))
                    self._save_local()
                    return dict(a)
        return None

    def remove_admin(self, user_id: int) -> bool:
        uid = int(user_id)
        if self.use_mongo:
            return self.admins.delete_one({"user_id": uid}).deleted_count > 0
        with self._lock:
            before = len(self._data["admins"])
            self._data["admins"] = [a for a in self._data["admins"] if a["user_id"] != uid]
            if len(self._data["admins"]) < before:
                self._save_local()
                return True
            return False

    def is_admin(self, user_id: int) -> bool:
        uid = int(user_id)
        if self.use_mongo:
            return self.admins.find_one({"user_id": uid}, {"_id": 1}) is not None
        with self._lock:
            return any(a["user_id"] == uid for a in self._data["admins"])

    def list_admins(self) -> list:
        if self.use_mongo:
            items = list(self.admins.find({}, {"_id": 0}).sort("user_id", 1))
        else:
            with self._lock:
                items = sorted([dict(a) for a in self._data["admins"]], key=lambda x: x["user_id"])
        for a in items:
            a.setdefault("active", True)
            a.setdefault("assigned_count", 0)
        return items

    def pick_next_admin(self, exclude_id: int = None):
        if self.use_mongo:
            q = {"$or": [{"active": True}, {"active": {"$exists": False}}]}
            active = list(self.admins.find(q, {"_id": 0}).sort("user_id", 1))
            if not active:
                return None
            pool = (
                [a for a in active if a["user_id"] != int(exclude_id)]
                if exclude_id is not None and len(active) > 1
                else active
            ) or active
            seq = self.counters.find_one_and_update(
                {"_id": "assign_idx"}, {"$inc": {"seq": 1}},
                upsert=True, return_document=ReturnDocument.AFTER,
            )
            chosen = pool[(int(seq["seq"]) - 1) % len(pool)]
            self.admins.update_one({"user_id": chosen["user_id"]}, {"$inc": {"assigned_count": 1}})
            chosen["assigned_count"] = int(chosen.get("assigned_count", 0)) + 1
            return chosen
        with self._lock:
            active = sorted(
                [a for a in self._data["admins"] if a.get("active", True)],
                key=lambda x: x["user_id"],
            )
            if not active:
                return None
            pool = (
                [a for a in active if a["user_id"] != int(exclude_id)]
                if exclude_id is not None and len(active) > 1
                else active
            ) or active
            idx = int(self._data.get("assign_idx", 0))
            chosen = pool[idx % len(pool)]
            self._data["assign_idx"] = idx + 1
            chosen["assigned_count"] = int(chosen.get("assigned_count", 0)) + 1
            self._save_local()
            return dict(chosen)

    def save_report(
        self, user_id, username, category, group_link, msg_link, reason,
        evidence_file_id="", assigned_to=None, assigned_label="",
    ) -> dict:
        rid = self._next_id("report_id")
        doc = {
            "report_id": rid, "user_id": int(user_id),
            "username": username or "", "category": category,
            "group_link": group_link, "msg_link": msg_link,
            "reason": str(reason)[:400], "evidence_file_id": evidence_file_id or "",
            "status": "pending", "reviewed_by": None,
            "assigned_to": int(assigned_to) if assigned_to is not None else None,
            "assigned_label": str(assigned_label or "")[:40],
            "created_at": now_ist(), "updated_at": None,
        }
        if self.use_mongo:
            self.reports.insert_one(dict(doc))
            return doc
        with self._lock:
            self._data["reports"].append(doc)
            self._save_local()
            return dict(doc)

    def assign_report(self, report_id: int, assigned_to: int, assigned_label: str):
        rid, now = int(report_id), now_ist()
        update = {
            "assigned_to": int(assigned_to),
            "assigned_label": str(assigned_label or "")[:40],
            "updated_at": now,
        }
        if self.use_mongo:
            return self.reports.find_one_and_update(
                {"report_id": rid}, {"$set": update},
                projection={"_id": 0}, return_document=ReturnDocument.AFTER,
            )
        with self._lock:
            for r in self._data["reports"]:
                if r["report_id"] == rid:
                    r.update(update)
                    self._save_local()
                    return dict(r)
        return None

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

    def delete_report(self, report_id: int) -> bool:
        rid = int(report_id)
        if self.use_mongo:
            return self.reports.delete_one({"report_id": rid}).deleted_count > 0
        with self._lock:
            before = len(self._data["reports"])
            self._data["reports"] = [r for r in self._data["reports"] if r["report_id"] != rid]
            if len(self._data["reports"]) < before:
                self._save_local()
                return True
            return False

    def clear_reports(self, status: str = None) -> int:
        if self.use_mongo:
            q = {"status": status} if status in ("pending", "verified", "rejected") else {}
            return self.reports.delete_many(q).deleted_count
        with self._lock:
            before = len(self._data["reports"])
            if status in ("pending", "verified", "rejected"):
                self._data["reports"] = [r for r in self._data["reports"] if r["status"] != status]
            else:
                self._data["reports"] = []
            removed = before - len(self._data["reports"])
            if removed:
                self._save_local()
            return removed

    def list_reports(self, status: str = None, assigned_to: int = None, limit: int = 12) -> list:
        valid = status if status in ("pending", "verified", "rejected") else None
        if self.use_mongo:
            q = {}
            if valid:
                q["status"] = valid
            if assigned_to is not None:
                q["assigned_to"] = int(assigned_to)
            return list(self.reports.find(q, {"_id": 0}).sort("report_id", -1).limit(limit))
        with self._lock:
            items = [
                dict(r) for r in reversed(self._data["reports"])
                if (not valid or r["status"] == valid)
                and (assigned_to is None or r.get("assigned_to") == int(assigned_to))
            ]
            return items[:limit]

    def export_all_reports(self, status: str = None) -> list:
        valid = status if status in ("pending", "verified", "rejected") else None
        if self.use_mongo:
            q = {"status": valid} if valid else {}
            return list(self.reports.find(q, {"_id": 0}).sort("report_id", 1))
        with self._lock:
            return [
                dict(r) for r in self._data["reports"]
                if not valid or r.get("status") == valid
            ]

    def find_duplicate(self, group_link: str, msg_link: str = "") -> tuple:
        gl = (group_link or "").strip().lower().rstrip("/")
        ml = (msg_link or "").strip().lower().rstrip("/")
        skip_msgs = ("", "n/a", "screenshot attached")
        if self.use_mongo:
            if ml and ml not in skip_msgs:
                exact = self.reports.find_one(
                    {"msg_link": {"$regex": f"^{re.escape(ml)}$", "$options": "i"}},
                    {"_id": 0}, sort=[("report_id", -1)],
                )
                if exact:
                    return exact, "message"
            if gl:
                grp = self.reports.find_one(
                    {"group_link": {"$regex": f"^{re.escape(gl)}$", "$options": "i"}},
                    {"_id": 0}, sort=[("report_id", -1)],
                )
                if grp:
                    return grp, "group"
            return None, ""
        with self._lock:
            if ml and ml not in skip_msgs:
                for r in reversed(self._data["reports"]):
                    if str(r.get("msg_link", "")).strip().lower().rstrip("/") == ml:
                        return dict(r), "message"
            if gl:
                for r in reversed(self._data["reports"]):
                    if str(r.get("group_link", "")).strip().lower().rstrip("/") == gl:
                        return dict(r), "group"
        return None, ""

    def search_reports(self, query: str, limit: int = 12) -> list:
        q = (query or "").strip()
        if not q:
            return []
        rid_raw = q.upper().replace("#RPT-", "").replace("RPT-", "").replace("#", "").strip()
        clean_user = q.lstrip("@").strip() or q
        if self.use_mongo:
            ors = [
                {"group_link": {"$regex": re.escape(clean_user), "$options": "i"}},
                {"msg_link": {"$regex": re.escape(q), "$options": "i"}},
                {"reason": {"$regex": re.escape(q), "$options": "i"}},
                {"category": {"$regex": re.escape(q), "$options": "i"}},
                {"assigned_label": {"$regex": re.escape(q), "$options": "i"}},
            ]
            if rid_raw.isdigit() and len(rid_raw) <= 9:
                ors.insert(0, {"report_id": int(rid_raw)})
            return list(self.reports.find({"$or": ors}, {"_id": 0}).sort("report_id", -1).limit(limit))
        ql, ul = q.lower(), clean_user.lower()
        out = []
        with self._lock:
            for r in reversed(self._data["reports"]):
                if rid_raw.isdigit() and len(rid_raw) <= 9 and int(r.get("report_id", -1)) == int(rid_raw):
                    out.append(dict(r))
                    continue
                hay = " ".join([
                    str(r.get("group_link", "")),
                    str(r.get("msg_link", "")),
                    str(r.get("reason", "")),
                    str(r.get("category", "")),
                    str(r.get("assigned_label", "")),
                ]).lower()
                if ql in hay or ul in str(r.get("group_link", "")).lower():
                    out.append(dict(r))
        return out[:limit]

    def save_template(self, title: str, category: str, reason: str, created_by: int) -> dict:
        tid = self._next_id("template_id")
        doc = {
            "template_id": tid, "title": str(title).strip()[:40],
            "category": category, "reason": str(reason).strip()[:400],
            "created_by": int(created_by), "created_at": now_ist(),
        }
        if self.use_mongo:
            self.templates.insert_one(dict(doc))
            return doc
        with self._lock:
            self._data["templates"].append(doc)
            self._save_local()
            return dict(doc)

    def get_template(self, template_id: int):
        tid = int(template_id)
        if self.use_mongo:
            return self.templates.find_one({"template_id": tid}, {"_id": 0})
        with self._lock:
            for t in self._data["templates"]:
                if t["template_id"] == tid:
                    return dict(t)
        return None

    def list_templates(self, limit: int = 16) -> list:
        if self.use_mongo:
            return list(self.templates.find({}, {"_id": 0}).sort("template_id", -1).limit(limit))
        with self._lock:
            return [dict(t) for t in reversed(self._data["templates"])][:limit]

    def delete_template(self, template_id: int) -> bool:
        tid = int(template_id)
        if self.use_mongo:
            return self.templates.delete_one({"template_id": tid}).deleted_count > 0
        with self._lock:
            before = len(self._data["templates"])
            self._data["templates"] = [t for t in self._data["templates"] if t["template_id"] != tid]
            if len(self._data["templates"]) < before:
                self._save_local()
                return True
            return False

    def get_stats(self) -> dict:
        if self.use_mongo:
            aq = {"$or": [{"active": True}, {"active": {"$exists": False}}]}
            return {
                "total": self.reports.count_documents({}),
                "pending": self.reports.count_documents({"status": "pending"}),
                "verified": self.reports.count_documents({"status": "verified"}),
                "rejected": self.reports.count_documents({"status": "rejected"}),
                "admins": self.admins.count_documents({}),
                "active_admins": self.admins.count_documents(aq),
                "templates": self.templates.count_documents({}),
            }
        with self._lock:
            reps, adms = self._data["reports"], self._data["admins"]
            return {
                "total": len(reps),
                "pending": sum(1 for r in reps if r["status"] == "pending"),
                "verified": sum(1 for r in reps if r["status"] == "verified"),
                "rejected": sum(1 for r in reps if r["status"] == "rejected"),
                "admins": len(adms),
                "active_admins": sum(1 for a in adms if a.get("active", True)),
                "templates": len(self._data["templates"]),
            }
