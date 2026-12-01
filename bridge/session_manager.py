"""Status semantics live here; neither HTTP nor rendering interprets chat text."""
from __future__ import annotations

from dataclasses import dataclass, field
from .weekly_usage import WeeklyUsage
import hashlib
import sqlite3
import time
import uuid

STATES = {"completed", "working", "waiting_input", "unknown"}
REQUEST_KINDS = {"question", "approval", "unknown"}


def select_attention(kinds):
    return next((kind for kind in ("question", "approval", "unknown") if kind in kinds), "unknown")


def aggregate(states):
    states = list(states)
    if not states:
        return "idle"
    for state in ("waiting_input", "working", "unknown"):
        if state in states:
            return state
    return "completed"


@dataclass
class Record:
    id: str
    state: str = "unknown"
    parent: str | None = None
    turn: str | None = None
    activity: float | None = None
    source: str = "runtime"
    reliable: bool = True
    attention: frozenset[str] = field(default_factory=frozenset)


@dataclass
class Pending:
    thread: str
    turn: str | None
    request: str
    request_kind: str = "unknown"


class SessionManager:
    def __init__(self, database=":memory:", clock=time.monotonic):
        self.clock = clock
        self.instance = uuid.uuid4().hex
        self.records: dict[str, Record] = {}
        self.pending: dict[tuple[str, str], Pending] = {}
        self.event_states: dict[str, tuple[str, str | None, float]] = {}
        self.verified = None
        self.healthy = False
        self.error = "not_connected"
        self.revision = 0
        self.db = sqlite3.connect(str(database))
        self.db.execute("CREATE TABLE IF NOT EXISTS slots (id TEXT PRIMARY KEY, slot INTEGER UNIQUE)")
        self.slots = dict(self.db.execute("SELECT id, slot FROM slots"))
        self.active_slots: dict[str, int] = self.slots.copy()
        self.records = {key:Record(key,reliable=False) for key in self.slots}
        self.event_revision = 0
        self.weekly_usage = WeeklyUsage(clock=clock)
        self.activities = {}  # connection -> (source heartbeat, exact item inventory)

    def close(self):
        self.db.close()

    def root(self, thread):
        seen = set()
        while thread in self.records and self.records[thread].parent:
            if thread in seen:
                return thread
            seen.add(thread)
            thread = self.records[thread].parent
        return thread

    def update_runtime(self, records, event_revision=None):
        self.records = {r.id: r for r in records}
        for key,item in list(self.pending.items()):
            if item.thread not in self.records:self.pending.pop(key,None)
        # A successful full query confirms membership. Existing request IDs remain
        # pending until their individual resolution or explicit turn cleanup.
        self.verified = self.clock()
        self.healthy = True
        self.error = None
        if event_revision == self.event_revision:
            self.event_states.clear()
        self.revision += 1
        self._assign_slots()

    def disconnected(self, reason="upstream_unavailable"):
        self.healthy = False
        self.error = reason
        self.activities.clear()

    def _assign_slots(self):
        roots = {self.root(t) for t in self.records}
        # Keep occupied slots; reclaim closed slots before appending new ones.
        kept = {k: v for k, v in self.slots.items() if k in roots}
        used = set(kept.values())
        for root in sorted(roots):
            if root not in kept:
                slot = 0
                while slot in used:
                    slot += 1
                kept[root] = slot
                used.add(slot)
        changed=kept!=self.slots
        self.slots = kept
        self.active_slots = kept.copy()
        if changed:
            with self.db:
                self.db.execute("DELETE FROM slots")
                self.db.executemany("INSERT INTO slots VALUES (?, ?)", kept.items())

    def observe(self, connection, event):
        """Only normalized metadata is accepted, never raw protocol payloads."""
        method, thread = event.get("method"), event.get("thread")
        if not thread:
            return
        turn = event.get("turn")
        self.event_revision += 1
        if method == "request":
            key = (connection, str(event["request"]))
            self.pending[key] = Pending(thread, turn, str(event["request"]), event.get("request_kind","unknown"))
        elif method == "resolved":
            self.pending.pop((connection, str(event["request"])), None)
        elif method in ("turn_started", "turn_completed"):
            for _, items in self.activities.values():
                for key, item in list(items.items()):
                    if item["thread"] == thread and (method == "turn_started" or item.get("turn") == turn):
                        del items[key]
            if method == "turn_completed":
                for key, item in list(self.pending.items()):
                    if item.thread == thread and item.turn == turn:
                        del self.pending[key]
            state = "working" if method == "turn_started" else (
                "completed" if event.get("status") == "completed" else "unknown")
            self.event_states[thread] = (state, turn, self.clock())
        self.revision += 1

    def sync_pending(self, connection, events):
        """An exact relay-side request inventory repairs missed resolutions.

        Inventories contain only requests the relay has actually observed and
        not resolved. An unrelated Codex event cannot clear a request.
        """
        current={(connection,str(e["request"])):Pending(e["thread"],e.get("turn"),str(e["request"]),e.get("request_kind","unknown")) for e in events}
        old={k:v for k,v in self.pending.items() if k[0]==connection}
        if old!=current:
            for key in old:self.pending.pop(key,None)
            self.pending.update(current)
            self.event_revision+=1
            self.revision+=1

    def sync_activities(self, connection, items):
        """Exact live relay inventory. Text freshness and source lease are separate."""
        now = self.clock()
        current = {(i["thread"],i["turn"],i["item"]):dict(i, seen=now-i["age_ms"]/1000) for i in items}
        self.activities[connection] = (now, current)
        # Expired relay connections cannot accumulate forever after CLI exits.
        for key, (heartbeat, _) in list(self.activities.items()):
            if now-heartbeat >= 10:
                del self.activities[key]

    def working_phases(self, groups):
        now = self.clock()
        by_thread = {}
        for heartbeat, items in self.activities.values():
            if now-heartbeat >= 10:
                continue
            for item in items.values():
                thread = item["thread"]
                record = self.records.get(thread)
                if not record or not record.reliable or groups.get(self.root(thread)) != "working":
                    continue
                state, turn, _ = self.event_states.get(thread, (record.state,record.turn,0))
                if state != "working" or (turn is not None and turn != item["turn"]):
                    continue
                if item["phase"] == "tools" or now-item["seen"] < 10:
                    by_thread.setdefault(thread,set()).add(item["phase"])
        phases = set()
        for thread, record in self.records.items():
            state = self.event_states.get(thread,(record.state,None,0))[0]
            if record.reliable and state == "working" and groups.get(self.root(thread)) == "working":
                phases.update(by_thread.get(thread,{"busy"}))
        return sorted(phases) or ["busy"]

    def grouped(self):
        groups: dict[str, list[str]] = {}
        for thread, record in self.records.items():
            root = self.root(thread)
            state = record.state if record.reliable else "unknown"
            if thread in self.event_states:
                state = self.event_states[thread][0]
            # Dormant child histories do not override a completed root turn.
            if record.parent and state == "completed":
                groups.setdefault(root, [])
                continue
            groups.setdefault(root, []).append(state)
        for pending in self.pending.values():
            if pending.thread in self.records:
                groups.setdefault(self.root(pending.thread), []).append("waiting_input")
        return {k: aggregate(v) if v else "unknown" for k, v in groups.items()}

    def snapshot(self, page=0):
        age = None if self.verified is None else max(0, int((self.clock()-self.verified)*1000))
        connected = self.healthy and age is not None and age < 10000
        groups = self.grouped()
        attention = self.group_attention(groups) if connected else {}
        pages = max(1, (max(self.active_slots.values(), default=-1)+24)//24)
        page = min(max(0, page), pages-1)
        counts = {state: 0 for state in STATES}
        for state in groups.values():
            counts[state if connected else "unknown"] += 1
        alerts = sorted({self.active_slots[k]//24 for k,v in groups.items()
                         if v == "waiting_input" and k in self.active_slots}) if connected else []
        next_alert = next((p for p in alerts if p > page), alerts[0] if alerts else 0)
        sessions = []
        phases = self.working_phases(groups) if connected else ["busy"]
        activity = phases[int(self.clock()/5)%len(phases)]
        for thread, slot in sorted(self.active_slots.items(), key=lambda kv: kv[1]):
            if slot//24 == page:
                sessions.append({"id": hashlib.sha256(thread.encode()).hexdigest()[:24],
                                 "slot": slot%24,
                                 "state": groups.get(thread,"unknown") if connected else "unknown",
                                 "attention": attention.get(thread,"none")})
        return {"version": 1, "bridge_instance": self.instance, "snapshot_id": self.revision,
                "monitor_connected": connected, "verified_age_ms": age,
                "state": aggregate(groups.values()) if connected else "unknown",
                "counts": counts, "total_sessions": len(groups), "page": page,
                "page_count": pages, "has_attention": bool(alerts),
                "next_attention_page": next_alert, "sessions": sessions,
                "attention": select_attention(set(attention.values())) if attention else "none",
                "activity": activity if connected and aggregate(groups.values()) == "working" else "busy",
                "weekly_usage": self.weekly_usage.snapshot()}

    def group_attention(self, groups):
        """Resolve attention over all root chats, independently of dot pagination."""
        kinds = {root:set() for root,state in groups.items() if state == "waiting_input"}
        for thread, record in self.records.items():
            root = self.root(thread)
            state = self.event_states.get(thread,(record.state,None,0))[0]
            if root in kinds and record.reliable and state == "waiting_input":
                kinds[root].update(record.attention & REQUEST_KINDS)
        for pending in self.pending.values():
            if pending.thread in self.records and self.root(pending.thread) in kinds:
                kinds[self.root(pending.thread)].add(pending.request_kind)
        return {root:select_attention(values) for root,values in kinds.items()}
