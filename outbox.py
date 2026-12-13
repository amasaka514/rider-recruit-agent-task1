"""Single-writer demo. A batch is committed before publishing session state."""
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4


def changes(before, after):
    old, new = before.get("candidate"), after["candidate"]
    events = []

    def add(name, booking=None):
        event = dict(id=uuid4().hex, type=name, candidate_id=new["id"],
                     status=new["status"], occurred_at=datetime.now(timezone.utc).isoformat())
        if booking:
            event["booking_id"] = booking["id"]
        events.append(event)

    if old is None:
        add("candidate.created")
        return events
    if old != new:
        add("candidate.updated")
    if new["status"] == "complete" and old["status"] == "collecting":
        add("candidate.completed")
    if new["status"] == "handoff" and old["status"] != "handoff":
        add("handoff.requested")
    booking = after.get("booking")
    if booking and before.get("booking") != booking:
        add("booking.cancelled" if booking["status"] == "cancelled" else "booking.created", booking)
    return events


def postgres(statement):
    return subprocess.run(["psql","-XAtq","-v","ON_ERROR_STOP=1"], input=statement,
                          text=True, timeout=5, capture_output=True, check=True).stdout.splitlines()


class Outbox:
    def __init__(self):
        self.lock = RLock()
        kind = os.getenv("OUTBOX_BACKEND","memory")
        columns = "event_id TEXT UNIQUE NOT NULL, event_type TEXT NOT NULL, body TEXT NOT NULL, sent INTEGER DEFAULT 0"
        self.db = None
        if kind == "postgres":
            postgres(f"CREATE TABLE IF NOT EXISTS outbox(seq BIGSERIAL PRIMARY KEY,{columns});")
        elif kind in ("sqlite","memory"):
            path = os.getenv("OUTBOX_PATH","events.sqlite3") if kind=="sqlite" else ":memory:"
            self.db = sqlite3.connect(path,check_same_thread=False)
            self.db.execute(f"CREATE TABLE IF NOT EXISTS outbox(seq INTEGER PRIMARY KEY,{columns})")
        else:
            raise ValueError("Unknown OUTBOX_BACKEND")

    def append(self, events):
        if not events:
            return
        rows = [(e["id"],e["type"],json.dumps(e,separators=(",",":"))) for e in events]
        insert = "INSERT INTO outbox(event_id,event_type,body) VALUES "
        with self.lock:
            if self.db is not None:
                with self.db:
                    self.db.executemany(insert+"(?,?,?)", rows)
            else:
                # Encode all values as hex so psql never interprets data as SQL.
                def literal(s):
                    return "convert_from(decode('"+s.encode().hex()+"','hex'),'UTF8')"
                values = ["("+",".join(map(literal,row))+")" for row in rows]
                postgres(insert+",".join(values)+";")

    def pending(self):
        query = "SELECT body FROM outbox WHERE sent=0 ORDER BY seq LIMIT 100;"
        with self.lock:
            if self.db is None:
                return postgres(query)
            return [r[0] for r in self.db.execute(query)]

    def mark_sent(self,event_id):
        with self.lock:
            if self.db is None:
                from uuid import UUID
                postgres(f"UPDATE outbox SET sent=1 WHERE event_id='{UUID(event_id).hex}';")
            else:
                with self.db:
                    self.db.execute("UPDATE outbox SET sent=1 WHERE event_id=?",(event_id,))

