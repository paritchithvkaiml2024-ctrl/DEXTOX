import json
import math
import re
import sqlite3
import time
import uuid
import hashlib
import secrets
import threading
from contextlib import contextmanager
from collections import Counter
from pathlib import Path

from cryptography.fernet import Fernet


def terms(text):
    return re.findall(r"[^\W_]+", text.casefold())


def cosine_counts(left, right):
    numerator = sum(value * right[token] for token, value in left.items())
    return numerator / (math.hypot(*left.values()) * math.hypot(*right.values()) or 1)


class Store:
    def __init__(self, directory, key, retention_days):
        directory = Path(directory)
        directory.mkdir(mode=0o700, exist_ok=True, parents=True)
        self.path = directory / "records.sqlite3"
        self.cipher = Fernet(key)
        self.retention = retention_days * 86400
        self.metric_lock = threading.Lock()
        self.operation_metrics = {}
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 6:
                raise RuntimeError("Database schema is newer than this application.")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS records (
                    patient TEXT, kind TEXT, id TEXT, updated REAL, ciphertext BLOB,
                    PRIMARY KEY (patient, kind, id)
                );
                CREATE TABLE IF NOT EXISTS audit (
                    time REAL, patient TEXT, role TEXT, action TEXT, target TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_records_scope_age
                    ON records(patient, kind, updated DESC);
                CREATE INDEX IF NOT EXISTS idx_audit_scope_time
                    ON audit(patient, time DESC);
                CREATE TABLE IF NOT EXISTS revoked_tokens (
                    digest TEXT PRIMARY KEY, revoked_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_events (
                    id TEXT PRIMARY KEY, actor TEXT NOT NULL, patient TEXT NOT NULL,
                    action TEXT NOT NULL, target TEXT NOT NULL, time REAL NOT NULL,
                    outcome TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_scope_time ON audit_events(patient, time DESC);
                CREATE TABLE IF NOT EXISTS record_versions (
                    patient TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL,
                    version INTEGER NOT NULL, changed REAL NOT NULL, ciphertext BLOB NOT NULL,
                    PRIMARY KEY(patient, kind, id, version)
                );
                CREATE TABLE IF NOT EXISTS credentials (
                    patient TEXT, role TEXT, digest TEXT NOT NULL, PRIMARY KEY(patient, role)
                );
                CREATE TABLE IF NOT EXISTS assignments (patient TEXT PRIMARY KEY, fingerprint TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS reminders (
                    patient TEXT NOT NULL, id TEXT NOT NULL, ciphertext BLOB NOT NULL,
                    PRIMARY KEY(patient, id)
                );
                CREATE TABLE IF NOT EXISTS item_feedback (
                    patient TEXT NOT NULL, target TEXT NOT NULL, role TEXT NOT NULL,
                    ciphertext BLOB NOT NULL, PRIMARY KEY(patient, target, role)
                );
                CREATE TABLE IF NOT EXISTS activity_sessions (
                    patient TEXT NOT NULL, id TEXT NOT NULL, ciphertext BLOB NOT NULL,
                    PRIMARY KEY(patient, id)
                );
                CREATE TABLE IF NOT EXISTS assistance_preferences (
                    patient TEXT PRIMARY KEY, ciphertext BLOB NOT NULL
                );
            """)
            if version < 6:
                db.execute("PRAGMA user_version=6")

    def reminders(self, patient):
        with self.connect(patient) as db:
            rows = db.execute("SELECT ciphertext FROM reminders WHERE patient=?", (patient,)).fetchall()
        return sorted((json.loads(self.cipher.decrypt(row[0])) for row in rows),
                      key=lambda item: (item["due_timestamp"], item["id"]))

    def change_reminder(self, patient, role, action, record_id=None, data=None):
        """Serialize state changes; reads/polling never deliver or create records."""
        if role != "caregiver" and (role != "patient" or action != "complete"):
            raise PermissionError("This reminder action is not permitted.")
        now = time.time()
        with self.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            if record_id:
                row = db.execute("SELECT ciphertext FROM reminders WHERE patient=? AND id=?",
                                 (patient, record_id)).fetchone()
                if not row:
                    raise KeyError(record_id)
                item = json.loads(self.cipher.decrypt(row[0]))
                if role == "patient" and not self._reminder_valid(db, patient, item):
                    raise KeyError(record_id)
            else:
                item = dict(data, id=str(uuid.uuid4()), creator=role, created=now,
                            status="pending", version=0)
            if action == "delete":
                db.execute("DELETE FROM reminders WHERE patient=? AND id=?", (patient, record_id))
                db.execute("DELETE FROM item_feedback WHERE patient=? AND target LIKE ?",
                           (patient, f"%:{record_id}:%"))
            else:
                if action in {"complete", "cancel"}:
                    desired = "completed" if action == "complete" else "cancelled"
                    if item["status"] == desired:
                        return item
                    if item["status"] != "pending":
                        raise ValueError("This reminder is no longer pending.")
                    item["status"] = desired
                if action == "edit":
                    if item["status"] != "pending":
                        raise ValueError("Only pending reminders can be edited.")
                    item.update(data)
                item.update(updated=now, version=item["version"] + 1)
                db.execute("INSERT OR REPLACE INTO reminders VALUES (?, ?, ?)",
                           (patient, item["id"], self.cipher.encrypt(json.dumps(item).encode())))
            self._event(db, patient, role, f"reminder_{action}", item["id"], "success")
        return item

    def _reminder_valid(self, db, patient, item):
        from datetime import datetime
        if not all(item[key] for key in ("approved", "visible", "active")):
            return False
        if item["expires_at"] and datetime.fromisoformat(item["expires_at"].replace("Z", "+00:00")).timestamp() <= time.time():
            return False
        if item["source_memory_id"]:
            row = db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='memory' "
                             "AND id=? AND updated>?", (patient, item["source_memory_id"], time.time() - self.retention)).fetchone()
            if not row:
                return False
            memory = json.loads(self.cipher.decrypt(row[0]))
            if not all(memory[key] for key in ("approved", "visible", "active")):
                return False
            if memory.get("profile_id"):
                profile = db.execute("SELECT ciphertext FROM records WHERE patient=? AND kind='profile' "
                                     "AND id=? AND updated>?", (patient, memory["profile_id"], time.time() - self.retention)).fetchone()
                if not profile or not json.loads(self.cipher.decrypt(profile[0])).get("consent"):
                    return False
        return True

    def feedback(self, patient):
        with self.connect(patient) as db:
            rows = db.execute("SELECT ciphertext FROM item_feedback WHERE patient=?", (patient,)).fetchall()
        return [json.loads(self.cipher.decrypt(row[0])) for row in rows]

    def save_feedback(self, patient, role, item, kind, value):
        target = f"{kind}:{item['id']}:{item['version']}"
        result = dict(target=target, reminder_id=item["id"], version=item["version"],
                      kind=kind, value=value, actor=role, timestamp=time.time())
        with self.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT ciphertext FROM reminders WHERE patient=? AND id=?",
                             (patient, item["id"])).fetchone()
            if not row or json.loads(self.cipher.decrypt(row[0])) != item:
                raise ValueError("The reminder changed. Refresh before giving feedback.")
            if (role == "patient" or kind == "suggestion") and not self._reminder_valid(db, patient, item):
                raise ValueError("This item is no longer available.")
            db.execute("INSERT OR REPLACE INTO item_feedback VALUES (?, ?, ?, ?)",
                       (patient, target, role, self.cipher.encrypt(json.dumps(result).encode())))
            self._event(db, patient, role, "item_feedback", item["id"], "success")
        return result

    def measure(self, patient, key, value=1):
        with self.metric_lock:
            values = self.operation_metrics.setdefault(patient, {})
            values[key] = values.get(key, 0) + value

    def measured(self, patient):
        with self.metric_lock:
            return dict(self.operation_metrics.get(patient, {}))

    @contextmanager
    def connect(self, patient=None):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA busy_timeout=10000")
            with db:
                yield db
        except sqlite3.Error:
            self.measure(patient or "unscoped", "database_failures")
            raise
        finally:
            db.close()

    def purge(self):
        cutoff = time.time() - self.retention
        with self.connect() as db:
            # Payment summaries have an independently configured, encrypted retention deadline.
            # Legacy records without a deadline retain the existing global retention policy.
            for patient, kind, record_id, ciphertext in db.execute("SELECT patient,kind,id,ciphertext FROM records WHERE kind IN ('payment_review','message')").fetchall():
                item = json.loads(self.cipher.decrypt(ciphertext).decode())
                if item.get("retain_until",float("inf")) <= time.time():
                    db.execute("DELETE FROM records WHERE patient=? AND kind=? AND id=?",(patient,kind,record_id))
                    self._event(db,patient,"system",kind+"_retention_expiry",record_id,"success")
            for patient, kind, record_id in db.execute(
                "SELECT patient, kind, id FROM records WHERE updated<=? AND kind!='choice_preference_event'", (cutoff,)).fetchall():
                self._event(db, patient, "system", f"{kind}_expiry", record_id, "success")
            # Explicit personalization consent/corrections are operational preferences,
            # not expiring personal memories. Forgetting a disable event re-enables learning.
            db.execute("DELETE FROM records WHERE updated <= ? AND kind!='choice_preference_event'", (cutoff,))
            db.execute("DELETE FROM audit WHERE time <= ?", (cutoff,))

    def credential(self, patient, role):
        with self.connect(patient) as db:
            row = db.execute("SELECT digest FROM credentials WHERE patient=? AND role=?", (patient, role)).fetchone()
        return row[0] if row else None

    def rotate(self, patient, role, old_token):
        raw = secrets.token_urlsafe(32)
        with self.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT digest FROM credentials WHERE patient=? AND role=?", (patient, role)).fetchone()
            old_digest = hashlib.sha256(old_token.encode()).hexdigest()
            if current and current[0] != old_digest:
                raise PermissionError("Credential changed; authenticate again.")
            db.execute("INSERT OR REPLACE INTO credentials VALUES (?, ?, ?)",
                       (patient, role, hashlib.sha256(raw.encode()).hexdigest()))
            db.execute("INSERT OR IGNORE INTO revoked_tokens VALUES (?, ?)", (old_digest, time.time()))
            self._event(db, patient, role, "token_rotation", "", "success")
        return raw

    def reconcile_assignments(self, accounts):
        with self.connect() as db:
            existing = dict(db.execute("SELECT patient, fingerprint FROM assignments"))
            for patient, roles in accounts.items():
                value = roles["caregiver"]
                fingerprint = (hashlib.sha256(value.encode()).hexdigest() if isinstance(value, str)
                               else value.get("sha256") or hashlib.sha256(value["token"].encode()).hexdigest())
                if patient not in existing:
                    db.execute("INSERT INTO assignments VALUES (?, ?)", (patient, fingerprint))
                    self._event(db, patient, "configuration", "caregiver_assignment", patient, "success")
                elif existing[patient] != fingerprint:
                    db.execute("UPDATE assignments SET fingerprint=? WHERE patient=?", (fingerprint, patient))
                    self._event(db, patient, "configuration", "caregiver_association_change", patient, "success")
            for patient in existing.keys() - accounts.keys():
                db.execute("DELETE FROM assignments WHERE patient=?", (patient,))
                self._event(db, patient, "configuration", "caregiver_removal", patient, "success")

    def audit(self, patient, role, action, target=""):
        with self.connect() as db:
            db.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?)",
                       (time.time(), patient, role, action, target))
            self._event(db, patient, role, action, target,
                        "denied" if action in {"authentication_failure", "unauthorized_access"} else "success")

    @staticmethod
    def _event(db, patient, actor, action, target, outcome):
        db.execute("INSERT INTO audit_events VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (str(uuid.uuid4()), actor, patient, action, target, time.time(), outcome))

    def events_structured(self, patient):
        with self.connect() as db:
            rows = db.execute("SELECT id, actor, patient, action, target, time, outcome "
                              "FROM audit_events WHERE patient=? ORDER BY time DESC LIMIT 50",
                              (patient,)).fetchall()
        keys = ("id", "actor", "patient", "action", "target", "time", "outcome")
        return [dict(zip(keys, row)) for row in rows]

    def revoke_token(self, token, patient, role):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO revoked_tokens VALUES (?, ?)", (digest, time.time()))
            db.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?)",
                       (time.time(), patient, role, "revoke_token", ""))
            self._event(db, patient, role, "revoke_token", "", "success")

    def token_revoked(self, token):
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.connect() as db:
            return db.execute("SELECT 1 FROM revoked_tokens WHERE digest=?", (digest,)).fetchone() is not None

    def events(self, patient):
        with self.connect() as db:
            return db.execute(
                "SELECT time, role, action, target FROM audit WHERE patient=? ORDER BY rowid DESC LIMIT 50",
                (patient,),
            ).fetchall()

    def list(self, patient, kind, limit=-1):
        with self.connect(patient) as db:
            rows = db.execute(
                "SELECT ciphertext FROM records WHERE patient=? AND kind=? AND updated>? ORDER BY updated DESC LIMIT ?",
                (patient, kind, time.time() - self.retention, limit),
            ).fetchall()
        return [json.loads(self.cipher.decrypt(row[0])) for row in rows]

    def save(self, patient, kind, record, record_id=None):
        now = time.time()
        with self.connect(patient) as db:
            db.execute("BEGIN IMMEDIATE")
            created = now
            version = 1
            if record_id:
                row = db.execute(
                    "SELECT ciphertext FROM records WHERE patient=? AND kind=? AND id=? AND updated>?",
                    (patient, kind, record_id, now - self.retention),
                ).fetchone()
                if row is None:
                    raise KeyError(record_id)
                previous = json.loads(self.cipher.decrypt(row[0]))
                created = previous["created"]
                version = previous.get("version", 1) + 1
                db.execute("INSERT INTO record_versions VALUES (?, ?, ?, ?, ?, ?)",
                           (patient, kind, record_id, version - 1, now, row[0]))
            record = dict(record, id=record_id or str(uuid.uuid4()), created=created,
                          updated=now, version=version)
            sealed = self.cipher.encrypt(json.dumps(record).encode())
            db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                       (patient, kind, record["id"], now, sealed))
            db.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?)",
                       (now, patient, "caregiver", f"save_{kind}", record["id"]))
            self._event(db, patient, "caregiver", f"save_{kind}", record["id"], "success")
            if kind == "memory":
                action = ("memory_create" if not record_id else
                          "memory_approve" if record["approved"] and not previous["approved"] else
                          "memory_revoke" if not record["active"] and previous["active"] else
                          "memory_reject" if not record["approved"] and previous["approved"] else
                          "memory_correction")
                self._event(db, patient, "caregiver", action, record["id"], "success")
        return record

    def versions(self, patient, kind, record_id):
        with self.connect() as db:
            rows = db.execute("SELECT ciphertext FROM record_versions WHERE patient=? AND kind=? "
                              "AND id=? ORDER BY version", (patient, kind, record_id)).fetchall()
        return [json.loads(self.cipher.decrypt(row[0])) for row in rows]

    def delete(self, patient, kind, record_id):
        with self.connect(patient) as db:
            if kind == 'profile':
                # Withdrawing biometric consent also removes superseded embeddings.
                # Keep audit metadata, not historical biometric payloads.
                db.execute('DELETE FROM record_versions WHERE patient=? AND kind=? AND id=?',
                           (patient, kind, record_id))
            result = db.execute("DELETE FROM records WHERE patient=? AND kind=? AND id=?",
                                (patient, kind, record_id))
            if result.rowcount:
                db.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?)",
                           (time.time(), patient, "caregiver", f"delete_{kind}", record_id))
                self._event(db, patient, "caregiver", f"delete_{kind}", record_id, "success")
        return bool(result.rowcount)


def searchable(record):
    return " ".join([record["subject"], *record["aliases"], record["relationship"], record["description"]])


class Retrieval:
    MODEL = "BAAI/bge-small-en-v1.5"

    def __init__(self, engine):
        self.embedder = None
        if engine == "qdrant":
            from fastembed import TextEmbedding
            self.embedder = TextEmbedding(self.MODEL)
        elif engine != "lexical":
            raise ValueError("DEXTOX_MEMORY must be lexical or qdrant.")

    def prepare(self, record):
        if self.embedder and all(record[key] for key in ("approved", "visible", "active")):
            record["vector"] = next(iter(self.embedder.embed([searchable(record)]))).tolist()
            record["vector_model"] = self.MODEL
        return record

    def rank(self, query, records):
        if not records:
            return []
        if self.embedder is None:
            query_terms = Counter(terms(query))
            scores = [(cosine_counts(query_terms, Counter(terms(searchable(record)))), record)
                      for record in records]
            return sorted((item for item in scores if item[0] >= .33),
                          key=lambda item: item[0], reverse=True)[:4]

        from qdrant_client import QdrantClient, models
        query_vector = next(iter(self.embedder.query_embed(query))).tolist()
        vectors = [
            record["vector"] if record.get("vector_model") == self.MODEL
            else next(iter(self.embedder.embed([searchable(record)]))).tolist()
            for record in records
        ]
        db = QdrantClient(":memory:")
        try:
            db.create_collection("approved", vectors_config=models.VectorParams(
                size=len(query_vector), distance=models.Distance.COSINE))
            db.upsert("approved", [models.PointStruct(id=index, vector=vector)
                                   for index, vector in enumerate(vectors)])
            hits = db.query_points("approved", query=query_vector, limit=4,
                                   score_threshold=.77).points
            return [(hit.score, records[hit.id]) for hit in hits]
        finally:
            db.close()
