"""The workplace: data model, permissions, rules, simulation and dashboard numbers.

Roles
-----
* employee: sees and edits only their own check-ins and tasks.
* manager:  sees their direct reports (check-ins, tasks, alerts), assigns tasks.
* admin:    sees everyone, manages the employee records.

There is no password login: the demo passes the acting user's id. A real
deployment would put authentication in front and derive the id from the session.
"""

from __future__ import annotations

import json
import random
import sqlite3
import threading
from datetime import date, timedelta
from typing import Any

import pandas as pd

ROLES = ("employee", "manager", "admin")
STATUSES = ("todo", "doing", "done")
PRIORITIES = ("low", "normal", "high")

SCHEMA = """
create table users(
  id integer primary key, name text not null, role text not null, job_role text not null,
  team text not null,
  manager_id integer, active integer not null default 1);
create table checkins(
  id integer primary key, user_id integer not null, day text not null,
  mood integer not null, workload integer not null, done_today text default '',
  blocker text default '', unique(user_id, day));
create table tasks(
  id integer primary key, title text not null, assignee_id integer not null,
  created_by integer not null, created_day text not null, due_day text not null,
  status text not null default 'todo', completed_day text, priority text default 'normal');
create table messages(
  id integer primary key, channel text not null, sender_id integer not null,
  text text not null, day text not null, seq integer not null);
create table notifications(
  id integer primary key, user_id integer not null, kind text not null,
  text text not null, day text not null, read integer not null default 0);
create table daily_metrics(
  user_id integer not null, day text not null, name text not null, value real not null,
  primary key(user_id, day, name));
create table audit(
  id integer primary key, day text not null, actor_id integer not null, action text not null, detail text not null);
create table alerts(
  id integer primary key, key text not null, kind text not null, level text not null,
  team text, subject_id integer, text text not null, evidence text not null,
  day text not null, resolved_day text);
"""

STRUCTURE = {  # team -> (manager name, manager job role, [(employee name, job role)])
    "Sales": ("Arjun Mehta", "Sales Manager",
              [("Neha Rao", "Sales Executive"), ("Karan Shah", "Sales Executive"),
               ("Isha Verma", "Sales Executive"), ("Dev Malhotra", "Sales Executive")]),
    "Support": ("Priya Nair", "Support Lead",
                [("Rohan Das", "Support Agent"), ("Sana Khan", "Support Agent"),
                 ("Vikram Iyer", "Support Agent"), ("Tara Bose", "Support Agent")]),
    "Operations": ("Rahul Joshi", "Operations Manager",
                   [("Anita Pillai", "Operations Coordinator"), ("Farhan Ali", "Operations Coordinator"),
                    ("Divya Menon", "Operations Coordinator"), ("Sameer Gupta", "Operations Coordinator")]),
}
BACK_OFFICE = [("Kavya Reddy", "HR Partner"), ("Imran Sheikh", "Finance Analyst")]  # report to the admin


def _m(name, label, target, unit="", higher=True, lo=0.0, hi=None, whole=True):
    return {"name": name, "label": label, "target": target, "unit": unit,
            "higher_is_better": higher, "lo": lo, "hi": hi, "whole": whole}


#: What each job role sees and what they report each day. This table *is* the "personalised dashboard":
#: the dashboard is generated from it, so adding a role means adding an entry here.
PROFILES: dict[str, dict[str, Any]] = {
    "Sales Executive": {
        "use_cases": ["Track my daily calls and deals against target", "See my open follow-up tasks",
                      "Flag blockers to my manager early"],
        "metrics": [_m("calls_made", "Calls made", 25), _m("deals_closed", "Deals closed", 2)]},
    "Support Agent": {
        "use_cases": ["Track tickets resolved and customer satisfaction", "See my overdue tickets and tasks",
                      "Tell my lead when my workload is too high"],
        "metrics": [_m("tickets_resolved", "Tickets resolved", 14),
                    _m("csat", "Customer satisfaction (1-5)", 4.3, "", True, 1, 5, False)]},
    "Operations Coordinator": {
        "use_cases": ["Track orders processed and error rate", "See delivery and stock tasks due",
                      "Escalate process blockers"],
        "metrics": [_m("orders_processed", "Orders processed", 40),
                    _m("error_rate_pct", "Error rate (%)", 2.0, "%", False, 0, 100, False)]},
    "HR Partner": {
        "use_cases": ["Track candidates screened and interviews held", "Watch company-wide mood and check-in rates",
                      "Spot teams that need a wellbeing conversation"],
        "metrics": [_m("candidates_screened", "Candidates screened", 12), _m("interviews_done", "Interviews done", 3)]},
    "Finance Analyst": {
        "use_cases": ["Track invoices cleared and reconciliations", "See finance tasks due this week",
                      "Raise payment blockers to the admin"],
        "metrics": [_m("invoices_cleared", "Invoices cleared", 18), _m("reconciliations_done", "Reconciliations", 6)]},
    "Sales Manager": {"manages": "Sales Executive", "use_cases": [
        "Team KPIs against target at a glance", "Who is overloaded or silent today", "Assign and track tasks"]},
    "Support Lead": {"manages": "Support Agent", "use_cases": [
        "Team ticket and satisfaction KPIs", "Spot burnout early (mood and workload)", "Assign and track tasks"]},
    "Operations Manager": {"manages": "Operations Coordinator", "use_cases": [
        "Team throughput and error rate", "Backlog and overdue work", "Assign and track tasks"]},
    "Admin": {"use_cases": ["Company-wide view of every team and role", "Add, edit and deactivate people",
                            "Review the access audit log"]},
}
ADMIN_NAME = "Meera Kapoor"
TASK_TITLES = [
    "Update customer follow-up sheet", "Prepare weekly report", "Resolve pending tickets",
    "Reconcile vendor invoices", "Call back lapsed customers", "Review delivery exceptions",
    "Clean the CRM duplicates", "Draft process note", "Audit stock counts", "Train new joiner",
]
BLOCKERS = [
    "Waiting for approval from finance", "Customer data export is failing",
    "Need access to the shared drive", "Unclear priority between two requests",
]
START_DAY = date(2025, 9, 1)  # a Monday
HISTORY_DAYS = 25
STRESS_AFTER_DAY = 30  # the demo's Support team gets overloaded after this many working days


class PermissionDenied(Exception):
    pass


class NotFound(Exception):
    pass


def _clip(x: float, lo: int, hi: int) -> int:
    return int(max(lo, min(hi, round(x))))


class Workplace:
    def __init__(self, seed: int = 7) -> None:
        self.seed = seed
        self.rng = random.Random(seed)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.days: list[str] = []
        self.stress: dict[str, int | None] = {"Support": STRESS_AFTER_DAY}  # team -> first stressed day index
        self._seq = 0
        self._seed_people()
        for _ in range(HISTORY_DAYS):
            self._simulate_day()

    # ------------------------------------------------------------------ helpers
    def _rows(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def _one(self, sql: str, args: tuple = ()) -> dict[str, Any] | None:
        row = self.db.execute(sql, args).fetchone()
        return dict(row) if row else None

    @property
    def today(self) -> str:
        return self.days[-1]

    def user(self, uid: int) -> dict[str, Any]:
        row = self._one("select * from users where id=?", (uid,))
        if not row:
            raise NotFound(f"no such user: {uid}")
        return row

    def _admin_id(self) -> int:
        return self._one("select id from users where role='admin' and active=1")["id"]

    def _scope_ids(self, viewer: dict[str, Any]) -> list[int]:
        if viewer["role"] == "admin":
            rows = self._rows("select id from users where active=1")
        elif viewer["role"] == "manager":
            rows = self._rows(
                "select id from users where active=1 and (manager_id=? or id=?)",
                (viewer["id"], viewer["id"]),
            )
        else:
            rows = [{"id": viewer["id"]}]
        return [r["id"] for r in rows]

    def _notify(self, uid: int, kind: str, text: str) -> None:
        self.db.execute(
            "insert into notifications(user_id,kind,text,day) values(?,?,?,?)",
            (uid, kind, text, self.today),
        )

    def _recipient_for(self, subject: dict[str, Any]) -> int:
        """Who hears about a problem with this person: their manager, else the admin."""
        mid = subject.get("manager_id")
        return mid if mid else self._admin_id()

    # ------------------------------------------------------------------ people
    def _seed_people(self) -> None:
        def add(name, role, job, team, mgr):
            return self.db.execute(
                "insert into users(name,role,job_role,team,manager_id) values(?,?,?,?,?)",
                (name, role, job, team, mgr)).lastrowid

        admin_id = add(ADMIN_NAME, "admin", "Admin", "Leadership", None)
        for team, (mgr, mgr_job, staff) in STRUCTURE.items():
            mid = add(mgr, "manager", mgr_job, team, admin_id)
            for name, job in staff:
                add(name, "employee", job, team, mid)
        for name, job in BACK_OFFICE:
            add(name, "employee", job, "Back Office", admin_id)

    def profile(self, user: dict[str, Any]) -> dict[str, Any]:
        base = PROFILES[user["job_role"]]
        if "manages" in base:
            return {"job_role": user["job_role"], "use_cases": base["use_cases"],
                    "metrics": PROFILES[base["manages"]]["metrics"], "manages": base["manages"]}
        return {"job_role": user["job_role"], "use_cases": base["use_cases"], "metrics": base.get("metrics", [])}

    def log(self, actor_id: int, action: str, detail: str) -> None:
        self.db.execute("insert into audit(day,actor_id,action,detail) values(?,?,?,?)",
                        (self.today, actor_id, action, detail))

    def audit_log(self, viewer_id: int, limit: int = 60) -> list[dict[str, Any]]:
        if self.user(viewer_id)["role"] != "admin":
            raise PermissionDenied("only the admin can read the audit log")
        return self._rows("select a.*, u.name as actor from audit a join users u on u.id=a.actor_id "
                          "order by a.id desc limit ?", (limit,))

    def directory(self, viewer_id: int) -> list[dict[str, Any]]:
        """Names, roles and teams of everyone: what any colleague could see on an org chart."""
        self.user(viewer_id)
        return self._rows("select id,name,role,job_role,team,manager_id,active from users order by id")

    def add_employee(self, actor_id: int, name: str, role: str, job_role: str, team: str,
                     manager_id: int | None) -> dict:
        with self.lock:
            actor = self.user(actor_id)
            if actor["role"] != "admin":
                raise PermissionDenied("only the admin can add employees")
            if not name.strip():
                raise ValueError("name is required")
            if role not in ROLES or role == "admin":
                raise ValueError("role must be employee or manager")
            if job_role not in PROFILES or job_role == "Admin":
                raise ValueError(f"unknown job role: {job_role}")
            if (role == "manager") != ("manages" in PROFILES[job_role]):
                raise ValueError("managers need a manager job role (e.g. Sales Manager) and vice versa")
            if manager_id is not None and self.user(manager_id)["role"] == "employee":
                raise ValueError("manager_id must belong to a manager or the admin")
            uid = self.db.execute(
                "insert into users(name,role,job_role,team,manager_id) values(?,?,?,?,?)",
                (name.strip(), role, job_role, team.strip() or "Unassigned", manager_id or self._admin_id()),
            ).lastrowid
            self.log(actor_id, "add_employee", f"added {name.strip()} as {job_role} in {team.strip()}")
            self._notify(uid, "welcome", f"Welcome, {name.strip()}. Submit your first check-in today.")
            self.db.commit()
            return self.user(uid)

    def update_employee(self, actor_id: int, uid: int, **fields: Any) -> dict:
        with self.lock:
            actor = self.user(actor_id)
            if actor["role"] != "admin":
                raise PermissionDenied("only the admin can edit employee records")
            target = self.user(uid)
            if target["role"] == "admin" and "active" in fields and not fields["active"]:
                raise ValueError("the admin cannot be deactivated")
            allowed = {"name", "team", "manager_id", "active", "job_role"}
            if fields.get("job_role") is not None:
                new_job = fields["job_role"]
                if new_job not in PROFILES or new_job == "Admin" or (
                        ("manages" in PROFILES[new_job]) != (target["role"] == "manager")):
                    raise ValueError("job role does not match this person's access role")
            sets, args = [], []
            for key, val in fields.items():
                if key not in allowed or val is None:
                    continue
                sets.append(f"{key}=?")
                args.append(int(val) if key == "active" else val)
            if sets:
                self.db.execute(f"update users set {','.join(sets)} where id=?", (*args, uid))
                self.log(actor_id, "edit_employee", f"{target['name']}: " + ", ".join(
                    f"{k}={v}" for k, v in fields.items() if k in allowed and v is not None))
                self.db.commit()
            return self.user(uid)

    # ------------------------------------------------------------------ check-ins
    def submit_checkin(self, actor_id: int, mood: int, workload: int, done_today: str = "",
                       blocker: str = "", metrics: dict[str, float] | None = None) -> dict:
        with self.lock:
            actor = self.user(actor_id)
            if actor["role"] == "admin":
                raise PermissionDenied("the admin does not submit check-ins")
            if not actor["active"]:
                raise PermissionDenied("inactive users cannot check in")
            if not (1 <= mood <= 5 and 1 <= workload <= 5):
                raise ValueError("mood and workload must be between 1 and 5")
            specs = {m["name"]: m for m in PROFILES[actor["job_role"]].get("metrics", [])}
            for name, value in (metrics or {}).items():
                if name not in specs:
                    raise ValueError(f"{name!r} is not a metric for {actor['job_role']}")
                spec = specs[name]
                if value < spec["lo"] or (spec["hi"] is not None and value > spec["hi"]):
                    raise ValueError(f"{name} must be between {spec['lo']} and {spec['hi']}")
            self._write_checkin(actor, self.today, mood, workload, done_today.strip(), blocker.strip(), metrics)
            self._evaluate()
            self.db.commit()
            return self._one("select * from checkins where user_id=? and day=?", (actor_id, self.today))

    def _write_checkin(self, user, day, mood, workload, done, blocker, metrics=None) -> None:
        for name, value in (metrics or {}).items():
            self.db.execute("insert or replace into daily_metrics(user_id,day,name,value) values(?,?,?,?)",
                            (user["id"], day, name, float(value)))
        self.db.execute(
            "insert into checkins(user_id,day,mood,workload,done_today,blocker) values(?,?,?,?,?,?) "
            "on conflict(user_id,day) do update set mood=excluded.mood, workload=excluded.workload, "
            "done_today=excluded.done_today, blocker=excluded.blocker",
            (user["id"], day, mood, workload, done, blocker),
        )
        if blocker and day == self.today:
            self._notify(self._recipient_for(user), "blocker", f"{user['name']} is blocked: {blocker}")

    # ------------------------------------------------------------------ tasks
    def create_task(self, actor_id: int, title: str, assignee_id: int, due_in_days: int = 3,
                    priority: str = "normal") -> dict:
        with self.lock:
            actor = self.user(actor_id)
            assignee = self.user(assignee_id)
            if not title.strip():
                raise ValueError("title is required")
            if priority not in PRIORITIES:
                raise ValueError("priority must be low, normal or high")
            if not (0 <= due_in_days <= 60):
                raise ValueError("due_in_days must be between 0 and 60")
            if assignee_id not in self._scope_ids(actor):
                raise PermissionDenied("you can only assign tasks to yourself or your direct reports")
            due = (date.fromisoformat(self.today) + timedelta(days=due_in_days)).isoformat()
            tid = self.db.execute(
                "insert into tasks(title,assignee_id,created_by,created_day,due_day,priority) values(?,?,?,?,?,?)",
                (title.strip(), assignee_id, actor_id, self.today, due, priority),
            ).lastrowid
            if assignee_id != actor_id:
                self._notify(assignee_id, "task", f"New task from {actor['name']}: {title.strip()} (due {due})")
            self.db.commit()
            return self._one("select * from tasks where id=?", (tid,))

    def update_task(self, actor_id: int, task_id: int, status: str) -> dict:
        with self.lock:
            actor = self.user(actor_id)
            task = self._one("select * from tasks where id=?", (task_id,))
            if not task:
                raise NotFound(f"no such task: {task_id}")
            if status not in STATUSES:
                raise ValueError("status must be todo, doing or done")
            if task["assignee_id"] not in self._scope_ids(actor):
                raise PermissionDenied("you cannot change this task")
            done_day = self.today if status == "done" else None
            self.db.execute("update tasks set status=?, completed_day=? where id=?", (status, done_day, task_id))
            if status == "done" and task["created_by"] != actor_id:
                self._notify(task["created_by"], "task", f"{actor['name']} completed: {task['title']}")
            self._evaluate()
            self.db.commit()
            return self._one("select * from tasks where id=?", (task_id,))

    def tasks(self, viewer_id: int) -> list[dict[str, Any]]:
        viewer = self.user(viewer_id)
        ids = self._scope_ids(viewer)
        marks = ",".join("?" * len(ids))
        rows = self._rows(
            f"select t.*, u.name as assignee from tasks t join users u on u.id=t.assignee_id "
            f"where t.assignee_id in ({marks}) and (t.status!='done' or t.completed_day>=?) "
            f"order by t.status='done', t.due_day, t.id",
            (*ids, (date.fromisoformat(self.today) - timedelta(days=7)).isoformat()),
        )
        for r in rows:
            r["overdue"] = r["status"] != "done" and r["due_day"] < self.today
        return rows

    # ------------------------------------------------------------------ chat
    def _check_channel(self, viewer: dict[str, Any], channel: str, reading: bool = False) -> bool:
        """Raise unless allowed. Returns True when the admin is reading someone else's private thread."""
        ok = False
        audited = False
        if channel == "company":
            ok = True
        elif channel.startswith("team:"):
            ok = viewer["role"] == "admin" or viewer["team"] == channel[5:]
        elif channel.startswith("dm:"):
            try:
                a, b = (int(x) for x in channel[3:].split("-"))
            except ValueError:
                raise ValueError("bad direct-message channel") from None
            if a >= b:
                raise ValueError("bad direct-message channel")
            self.user(a), self.user(b)
            ok = viewer["id"] in (a, b)
            if not ok and reading and viewer["role"] == "admin":
                ok = audited = True
        if not ok:
            raise PermissionDenied("you are not a member of this channel")
        return audited

    def channels(self, viewer_id: int) -> list[dict[str, str]]:
        viewer = self.user(viewer_id)
        out = [{"id": "company", "label": "# Company"}]
        teams = [r["team"] for r in self._rows("select distinct team from users where role!='admin' order by team")]
        for t in teams:
            if viewer["role"] == "admin" or viewer["team"] == t:
                out.append({"id": f"team:{t}", "label": f"# {t}"})
        for p in self._rows("select id,name from users where active=1 and id!=? order by name", (viewer_id,)):
            a, b = sorted((viewer_id, p["id"]))
            out.append({"id": f"dm:{a}-{b}", "label": f"@ {p['name']}"})
        return out

    def private_threads(self, viewer_id: int) -> list[dict[str, Any]]:
        """Admin only: which direct-message threads exist (opening one is written to the audit log)."""
        if self.user(viewer_id)["role"] != "admin":
            raise PermissionDenied("only the admin can list private threads")
        out = []
        for r in self._rows("select channel, count(*) n from messages where channel like 'dm:%' group by channel"):
            a, b = (int(x) for x in r["channel"][3:].split("-"))
            out.append({"id": r["channel"], "label": f"{self.user(a)['name']} / {self.user(b)['name']}",
                        "messages": r["n"]})
        return out

    def send_message(self, actor_id: int, channel: str, text: str) -> dict:
        with self.lock:
            actor = self.user(actor_id)
            self._check_channel(actor, channel)
            if not text.strip():
                raise ValueError("message is empty")
            self._seq += 1
            mid = self.db.execute(
                "insert into messages(channel,sender_id,text,day,seq) values(?,?,?,?,?)",
                (channel, actor_id, text.strip()[:500], self.today, self._seq),
            ).lastrowid
            if channel.startswith("dm:"):
                a, b = (int(x) for x in channel[3:].split("-"))
                other = b if a == actor_id else a
                self._notify(other, "message", f"{actor['name']}: {text.strip()[:80]}")
            self.db.commit()
            return self._one("select * from messages where id=?", (mid,))

    def messages(self, viewer_id: int, channel: str, limit: int = 60) -> list[dict[str, Any]]:
        viewer = self.user(viewer_id)
        if self._check_channel(viewer, channel, reading=True):
            self.log(viewer_id, "read_private_chat", f"opened {channel}")
            self.db.commit()
        rows = self._rows(
            "select m.id,m.text,m.day,m.sender_id,u.name as sender from messages m "
            "join users u on u.id=m.sender_id where m.channel=? order by m.seq desc limit ?",
            (channel, limit),
        )
        return rows[::-1]

    # ------------------------------------------------------------------ notifications and alerts
    def notifications(self, viewer_id: int, limit: int = 40) -> list[dict[str, Any]]:
        self.user(viewer_id)
        return self._rows("select * from notifications where user_id=? order by id desc limit ?", (viewer_id, limit))

    def unread_count(self, viewer_id: int) -> int:
        self.user(viewer_id)
        return self._one("select count(*) n from notifications where user_id=? and read=0", (viewer_id,))["n"]

    def mark_read(self, viewer_id: int) -> None:
        with self.lock:
            self.user(viewer_id)
            self.db.execute("update notifications set read=1 where user_id=?", (viewer_id,))
            self.db.commit()

    def alerts(self, viewer_id: int, include_resolved: bool = False) -> list[dict[str, Any]]:
        viewer = self.user(viewer_id)
        if viewer["role"] == "employee":
            return []
        rows = self._rows("select * from alerts order by id desc")
        if viewer["role"] == "manager":
            rows = [r for r in rows if r["team"] == viewer["team"]]
        if not include_resolved:
            rows = [r for r in rows if r["resolved_day"] is None]
        for r in rows:
            r["evidence"] = json.loads(r["evidence"])
        return rows

    # ------------------------------------------------------------------ rules
    def _frames(self) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        users = pd.read_sql_query("select * from users where active=1", self.db)
        ci = pd.read_sql_query("select * from checkins", self.db)
        tk = pd.read_sql_query("select * from tasks", self.db)
        return users, ci, tk

    def _conditions(self) -> list[dict[str, Any]]:
        """Every problem that is true right now. Each carries the numbers that make it true."""
        users, ci, tk = self._frames()
        days = self.days
        if len(days) < 3:
            return []
        last2, last5, prev5 = days[-2:], days[-5:], days[-10:-5]
        conds: list[dict[str, Any]] = []
        staff = users[users.role != "admin"]
        for u in staff.itertuples():
            subject = {"manager_id": u.manager_id}
            to = self._recipient_for(subject)
            mine = ci[ci.user_id == u.id]
            if not mine.day.isin(last2).any():
                conds.append(dict(key=f"missed|{u.id}", kind="missed_checkin", level="warn", team=u.team,
                                  subject_id=u.id, to=[to],
                                  text=f"{u.name} has not checked in for 2 working days",
                                  evidence={"last_checkin": mine.day.max() if len(mine) else None}))
            recent = mine.sort_values("day").tail(3)
            if len(recent) == 3 and (recent.mood <= 2).all():
                conds.append(dict(key=f"mood|{u.id}", kind="low_mood", level="warn", team=u.team,
                                  subject_id=u.id, to=[to],
                                  text=f"{u.name} reported low mood 3 check-ins in a row; have a conversation",
                                  evidence={"moods": recent.mood.tolist()}))
            r5 = mine[mine.day.isin(last5)]
            open_n = int(((tk.assignee_id == u.id) & (tk.status != "done")).sum())
            if len(r5) >= 3 and r5.workload.mean() >= 4 and open_n >= 4:
                conds.append(dict(key=f"load|{u.id}", kind="overload", level="warn", team=u.team,
                                  subject_id=u.id, to=[to],
                                  text=f"{u.name} reports heavy workload with {open_n} open tasks; rebalance",
                                  evidence={"avg_workload_5d": round(float(r5.workload.mean()), 1),
                                            "open_tasks": open_n}))
        today = date.fromisoformat(self.today)
        opent = tk[tk.status != "done"].copy()
        opent["late"] = opent.due_day.map(lambda d: (today - date.fromisoformat(d)).days)
        for u in staff.itertuples():
            late = opent[(opent.assignee_id == u.id) & (opent.late >= 2)]
            if len(late) >= 2:
                to = [int(u.id), self._recipient_for({"manager_id": u.manager_id})]
                conds.append(dict(key=f"overdue|{u.id}", kind="overdue_tasks", level="warn", team=u.team,
                                  subject_id=int(u.id), to=to,
                                  text=f"{u.name} has {len(late)} tasks overdue by 2+ days",
                                  evidence={"task_ids": [int(x) for x in late.id], "max_days_late": int(late.late.max())}))
        for team in staff.team.unique():
            ids = staff[staff.team == team].id
            t_open = tk[tk.assignee_id.isin(ids) & (tk.status != "done")]
            n_late = int((t_open.due_day < self.today).sum())
            mgr = users[(users.team == team) & (users.role == "manager")]
            to = [self._admin_id()] + ([int(mgr.iloc[0].id)] if len(mgr) else [])
            if len(t_open) >= 8 and n_late / len(t_open) >= 0.4:
                conds.append(dict(key=f"backlog|{team}", kind="backlog", level="high", team=team,
                                  subject_id=None, to=to,
                                  text=f"{team} backlog: {n_late} of {len(t_open)} open tasks are overdue",
                                  evidence={"overdue": n_late, "open": int(len(t_open))}))
            cm = ci[ci.user_id.isin(ids)]
            m_now = cm[cm.day.isin(last5)].mood.mean()
            m_prev = cm[cm.day.isin(prev5)].mood.mean()
            if pd.notna(m_now) and pd.notna(m_prev) and m_now <= 2.8 and m_prev - m_now >= 0.7:
                conds.append(dict(key=f"morale|{team}", kind="morale_drop", level="high", team=team,
                                  subject_id=None, to=to,
                                  text=f"{team} average mood fell to {m_now:.1f} from {m_prev:.1f}",
                                  evidence={"mood_last_5d": round(float(m_now), 2),
                                            "mood_prev_5d": round(float(m_prev), 2)}))
        dm = pd.read_sql_query("select * from daily_metrics", self.db)
        for (team, job), grp in staff[staff.role == "employee"].groupby(["team", "job_role"]):
            ids = grp.id
            to = [self._admin_id()] + [int(x) for x in users[(users.team == team) & (users.role == "manager")].id]
            for spec in PROFILES[job].get("metrics", []):
                rows = dm[dm.user_id.isin(ids) & (dm.name == spec["name"]) & dm.day.isin(last5)]
                if len(rows) < 5:
                    continue
                avg = float(rows.value.mean())
                if self._kpi_status(spec, avg) == "bad":
                    conds.append(dict(key=f"kpi|{team}|{spec['name']}", kind="kpi_shortfall", level="high", team=team,
                                      subject_id=None, to=to,
                                      text=f"{team} {job}s: {spec['label']} averaged {avg:.1f} over 5 days "
                                           f"against a target of {spec['target']}",
                                      evidence={"metric": spec["name"], "avg_5d": round(avg, 2),
                                                "target": spec["target"]}))
        return conds

    @staticmethod
    def _kpi_status(spec: dict[str, Any], avg: float) -> str:
        ratio = avg / spec["target"] if spec["higher_is_better"] else spec["target"] / max(avg, 1e-9)
        return "ok" if ratio >= 0.95 else "watch" if ratio >= 0.8 else "bad"

    def _evaluate(self) -> None:
        """Open alerts for new problems, close alerts whose problem has gone, tell the right people."""
        conds = self._conditions()
        active = {c["key"]: c for c in conds}
        open_rows = self._rows("select id,key from alerts where resolved_day is null")
        open_keys = {r["key"] for r in open_rows}
        for r in open_rows:
            if r["key"] not in active:
                self.db.execute("update alerts set resolved_day=? where id=?", (self.today, r["id"]))
        for key, c in active.items():
            if key in open_keys:
                continue
            self.db.execute(
                "insert into alerts(key,kind,level,team,subject_id,text,evidence,day) values(?,?,?,?,?,?,?,?)",
                (key, c["kind"], c["level"], c["team"], c["subject_id"], c["text"],
                 json.dumps(c["evidence"]), self.today),
            )
            for uid in dict.fromkeys(c["to"]):
                self._notify(uid, "alert", c["text"])

    # ------------------------------------------------------------------ simulation (the daily data update)
    def _next_working_day(self) -> str:
        d = date.fromisoformat(self.days[-1]) + timedelta(days=1) if self.days else START_DAY
        while d.weekday() >= 5:
            d += timedelta(days=1)
        return d.isoformat()

    def _stress_level(self, team: str) -> float:
        start = self.stress.get(team)
        if start is None or len(self.days) < start:
            return 0.0
        return min(1.0, (len(self.days) - start + 1) / 4)

    def _sim_metrics(self, user: dict[str, Any], stress: float) -> dict[str, float]:
        r, out = self.rng, {}
        for m in PROFILES[user["job_role"]].get("metrics", []):
            if m["higher_is_better"]:
                v = m["target"] * (1.02 - 0.35 * stress) * r.gauss(1, 0.12)
            else:
                v = m["target"] * (0.9 + 1.2 * stress) * r.gauss(1, 0.15)
            v = max(m["lo"], v if m["hi"] is None else min(m["hi"], v))
            out[m["name"]] = float(round(v)) if m["whole"] else round(v, 1)
        return out

    def _simulate_day(self) -> None:
        with self.lock:
            self.days.append(self._next_working_day())
            day, r = self.today, self.rng
            users = self._rows("select * from users where active=1 and role!='admin'")
            for u in users:
                s = self._stress_level(u["team"])
                if r.random() < 0.94 - 0.30 * s:
                    mood = _clip(r.gauss(3.9 - 1.8 * s, 0.7), 1, 5)
                    load = _clip(r.gauss(2.8 + 1.6 * s, 0.7), 1, 5)
                    blocker = r.choice(BLOCKERS) if r.random() < 0.05 + 0.2 * s else ""
                    self._write_checkin(u, day, mood, load, "Worked through my task list.", blocker,
                                        self._sim_metrics(u, s))
            open_tasks = self._rows("select * from tasks where status!='done'")
            by_id = {u["id"]: u for u in users}
            for t in open_tasks:
                u = by_id.get(t["assignee_id"])
                if not u:
                    continue
                s = self._stress_level(u["team"])
                if r.random() < 0.45 - 0.35 * s:
                    self.db.execute("update tasks set status='done', completed_day=? where id=?", (day, t["id"]))
                elif t["status"] == "todo" and r.random() < 0.4:
                    self.db.execute("update tasks set status='doing' where id=?", (t["id"],))
            for u in users:
                if u["role"] != "employee":
                    continue
                s = self._stress_level(u["team"])
                if r.random() < 0.45 + 0.35 * s:
                    due = (date.fromisoformat(day) + timedelta(days=r.randint(3, 5))).isoformat()
                    self.db.execute(
                        "insert into tasks(title,assignee_id,created_by,created_day,due_day,priority) "
                        "values(?,?,?,?,?,?)",
                        (r.choice(TASK_TITLES), u["id"], u["manager_id"], day, due,
                         r.choice(["low", "normal", "normal", "high"])),
                    )
            self._evaluate()
            self._digest()
            self.db.commit()

    def advance_day(self) -> str:
        self._simulate_day()
        return self.today

    def inject(self, team: str) -> None:
        with self.lock:
            if not self._one("select 1 from users where team=? and role!='admin'", (team,)):
                raise ValueError(f"no such team: {team}")
            self.stress[team] = len(self.days) + 1

    def _digest(self) -> None:
        """One factual line per day, built only from computed numbers, sent to managers and admin."""
        users, ci, tk = self._frames()
        staff = users[users.role != "admin"]
        today_ci = ci[ci.day == self.today]
        open_n = int((tk.status != "done").sum())
        overdue = int(((tk.status != "done") & (tk.due_day < self.today)).sum())
        mood = today_ci.mood.mean()
        text = (f"Daily digest {self.today}: {len(today_ci)} of {len(staff)} checked in, "
                f"{open_n} open tasks ({overdue} overdue)"
                + (f", average mood {mood:.1f}." if pd.notna(mood) else "."))
        for u in users[users.role != "employee"].itertuples():
            self._notify(int(u.id), "digest", text)

    # ------------------------------------------------------------------ dashboards
    def me(self, viewer_id: int) -> dict[str, Any]:
        viewer = self.user(viewer_id)
        ci = self._rows("select * from checkins where user_id=? order by day desc limit 14", (viewer_id,))
        today_ci = next((c for c in ci if c["day"] == self.today), None)
        streak = 0
        have = {c["day"] for c in ci}
        for d in reversed(self.days):
            if d in have:
                streak += 1
            else:
                break
        prof = self.profile(viewer)
        dm = pd.read_sql_query("select m.*, u.team, u.job_role from daily_metrics m join users u on u.id=m.user_id",
                               self.db)
        mine_dm = dm[dm.user_id == viewer_id]
        last7 = self.days[-7:]
        cards = []
        for spec in (prof["metrics"] if "manages" not in prof else []):
            series = mine_dm[mine_dm.name == spec["name"]].sort_values("day")
            peers = dm[(dm.team == viewer["team"]) & (dm.job_role == viewer["job_role"]) & (dm.name == spec["name"])
                       & dm.day.isin(last7)]
            avg7 = float(series[series.day.isin(last7)].value.mean()) if series.day.isin(last7).any() else None
            cards.append({**spec, "latest": float(series.value.iloc[-1]) if len(series) else None,
                          "avg_7d": round(avg7, 2) if avg7 is not None else None,
                          "team_avg_7d": round(float(peers.value.mean()), 2) if len(peers) else None,
                          "status": self._kpi_status(spec, avg7) if avg7 is not None else None,
                          "series": [{"day": d, "value": v} for d, v in zip(series.day.tail(14), series.value.tail(14))]})
        return {"user": viewer, "profile": {**prof, "metrics": cards}, "checked_in_today": today_ci is not None,
                "checkin": today_ci, "streak": streak, "history": ci[::-1]}

    def metrics(self, viewer_id: int) -> dict[str, Any]:
        viewer = self.user(viewer_id)
        users, ci, tk = self._frames()
        ids = set(self._scope_ids(viewer))
        users = users[users.id.isin(ids)]
        staff = users[users.role != "admin"]
        ci = ci[ci.user_id.isin(staff.id)].merge(users[["id", "team"]], left_on="user_id", right_on="id")
        tk = tk[tk.assignee_id.isin(staff.id)].merge(users[["id", "team"]], left_on="assignee_id", right_on="id")
        days = self.days[-30:]
        last7 = self.days[-7:]
        trend = []
        for d in days:
            c = ci[ci.day == d]
            trend.append({
                "day": d,
                "checkin_rate": round(len(c) / len(staff), 3) if len(staff) else 0,
                "mood": round(float(c.mood.mean()), 2) if len(c) else None,
                "workload": round(float(c.workload.mean()), 2) if len(c) else None,
                "completed": int((tk.completed_day == d).sum()),
                "created": int((tk.created_day == d).sum()),
            })
        open_ = tk[tk.status != "done"]
        done = tk[tk.status == "done"]
        on_time = float((done.completed_day <= done.due_day).mean()) if len(done) else None
        teams = []
        for team, grp in staff.groupby("team"):
            ids_t = grp.id
            c7 = ci[ci.user_id.isin(ids_t) & ci.day.isin(last7)]
            t_open = open_[open_.assignee_id.isin(ids_t)]
            teams.append({
                "team": team, "headcount": int(len(grp)),
                "mood": round(float(c7.mood.mean()), 2) if len(c7) else None,
                "workload": round(float(c7.workload.mean()), 2) if len(c7) else None,
                "open_tasks": int(len(t_open)),
                "overdue": int((t_open.due_day < self.today).sum()),
                "completed_7d": int(tk[tk.assignee_id.isin(ids_t)].completed_day.isin(last7).sum()),
            })
        people = []
        if viewer["role"] != "employee":
            for u in staff.itertuples():
                c7 = ci[(ci.user_id == u.id) & ci.day.isin(last7)]
                people.append({
                    "id": int(u.id), "name": u.name, "team": u.team, "job_role": u.job_role,
                    "open_tasks": int(((open_.assignee_id == u.id)).sum()),
                    "workload": round(float(c7.workload.mean()), 1) if len(c7) else None,
                    "mood": round(float(c7.mood.mean()), 1) if len(c7) else None,
                    "checked_in_today": bool(((ci.user_id == u.id) & (ci.day == self.today)).any()),
                })
        today_c = ci[ci.day == self.today]
        board = []
        if viewer["role"] != "employee":
            dm = pd.read_sql_query("select * from daily_metrics", self.db)
            for (team, job), grp in staff[staff.role == "employee"].groupby(["team", "job_role"]):
                for spec in PROFILES[job].get("metrics", []):
                    rows = dm[dm.user_id.isin(grp.id) & (dm.name == spec["name"])]
                    r7 = rows[rows.day.isin(last7)]
                    avg7 = float(r7.value.mean()) if len(r7) else None
                    series = rows.groupby("day").value.mean().reindex(self.days[-14:])
                    board.append({"team": team, "job_role": job, **spec,
                                  "avg_7d": round(avg7, 2) if avg7 is not None else None,
                                  "status": self._kpi_status(spec, avg7) if avg7 is not None else None,
                                  "series": [{"day": d, "value": None if pd.isna(v) else round(float(v), 2)}
                                             for d, v in series.items()]})
        return {
            "today": self.today, "working_days_logged": len(self.days),
            "kpis": {
                "headcount": int(len(staff)),
                "checked_in_today": int(len(today_c)),
                "avg_mood_7d": round(float(ci[ci.day.isin(last7)].mood.mean()), 2) if len(ci) else None,
                "avg_workload_7d": round(float(ci[ci.day.isin(last7)].workload.mean()), 2) if len(ci) else None,
                "open_tasks": int(len(open_)),
                "overdue_tasks": int((open_.due_day < self.today).sum()),
                "completed_7d": int(tk.completed_day.isin(last7).sum()),
                "on_time_rate": round(on_time, 3) if on_time is not None else None,
            },
            "workflow": {s: int((tk.status == s).sum()) for s in ("todo", "doing")}
                        | {"done_7d": int(tk.completed_day.isin(last7).sum())},
            "trend": trend, "teams": teams, "people": people, "kpi_board": board,
        }


_engine: Workplace | None = None


def get_workplace(reset: bool = False) -> Workplace:
    global _engine
    if _engine is None or reset:
        _engine = Workplace()
    return _engine
