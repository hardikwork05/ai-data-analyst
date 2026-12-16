"""Tests for the workforce workspace: permissions, rules, chat privacy, and the API."""

from __future__ import annotations

import warnings

import pytest
from fastapi.testclient import TestClient

from app.services.workforce import NotFound, PermissionDenied, Workplace

warnings.filterwarnings("ignore")


@pytest.fixture()
def w():
    return Workplace(seed=7)


def uid(w: Workplace, name: str) -> int:
    return next(u["id"] for u in w.directory(1) if u["name"] == name)


ADMIN = 1


# ---------------------------------------------------------------- structure
def test_every_job_role_has_a_profile_and_the_admin_sees_all(w):
    jobs = {u["job_role"] for u in w.directory(ADMIN)}
    assert {"Sales Executive", "Support Agent", "Operations Coordinator", "HR Partner",
            "Finance Analyst", "Sales Manager", "Support Lead", "Operations Manager", "Admin"} <= jobs
    assert len(w.metrics(ADMIN)["people"]) == 17


def test_dashboards_differ_by_job_role(w):
    agent = w.me(uid(w, "Rohan Das"))["profile"]
    seller = w.me(uid(w, "Neha Rao"))["profile"]
    finance = w.me(uid(w, "Imran Sheikh"))["profile"]
    assert [m["name"] for m in agent["metrics"]] == ["tickets_resolved", "csat"]
    assert [m["name"] for m in seller["metrics"]] == ["calls_made", "deals_closed"]
    assert [m["name"] for m in finance["metrics"]] == ["invoices_cleared", "reconciliations_done"]
    assert agent["use_cases"] != seller["use_cases"]


# ---------------------------------------------------------------- permissions
def test_employee_sees_only_own_data(w):
    rohan = uid(w, "Rohan Das")
    assert w.alerts(rohan) == []
    assert w.metrics(rohan)["people"] == []
    assert {t["assignee_id"] for t in w.tasks(rohan)} <= {rohan}


def test_manager_sees_only_their_team(w):
    priya = uid(w, "Priya Nair")
    teams = {p["team"] for p in w.metrics(priya)["people"]}
    assert teams == {"Support"}
    assert {t["assignee_id"] for t in w.tasks(priya)} <= {p["id"] for p in w.metrics(priya)["people"]}


def test_task_assignment_rules(w):
    arjun, neha, rohan = uid(w, "Arjun Mehta"), uid(w, "Neha Rao"), uid(w, "Rohan Das")
    assert w.create_task(arjun, "Prepare quote", neha)["assignee_id"] == neha
    with pytest.raises(PermissionDenied):
        w.create_task(arjun, "Not my team", rohan)
    with pytest.raises(PermissionDenied):
        w.create_task(neha, "Assign to peer", uid(w, "Karan Shah"))
    assert w.create_task(neha, "My own", neha)["created_by"] == neha
    assert any(n["kind"] == "task" for n in w.notifications(neha))


def test_only_admin_edits_people_and_changes_are_audited(w):
    with pytest.raises(PermissionDenied):
        w.add_employee(uid(w, "Arjun Mehta"), "X", "employee", "Sales Executive", "Sales", None)
    row = w.add_employee(ADMIN, "Zoya Khan", "employee", "Support Agent", "Support", uid(w, "Priya Nair"))
    assert row["job_role"] == "Support Agent" and row["active"] == 1
    with pytest.raises(ValueError):
        w.add_employee(ADMIN, "Bad", "employee", "Sales Manager", "Sales", None)  # manager role mismatch
    with pytest.raises(ValueError):
        w.add_employee(ADMIN, "Bad", "employee", "Astronaut", "Sales", None)
    w.update_employee(ADMIN, row["id"], active=False)
    assert row["id"] not in {p["id"] for p in w.metrics(ADMIN)["people"]}
    actions = [a["action"] for a in w.audit_log(ADMIN)]
    assert "add_employee" in actions and "edit_employee" in actions
    with pytest.raises(PermissionDenied):
        w.audit_log(uid(w, "Priya Nair"))


def test_admin_cannot_be_deactivated(w):
    with pytest.raises(ValueError):
        w.update_employee(ADMIN, ADMIN, active=False)


# ---------------------------------------------------------------- check-ins
def test_checkin_validation_and_upsert(w):
    rohan = uid(w, "Rohan Das")
    with pytest.raises(ValueError):
        w.submit_checkin(rohan, 6, 3)
    with pytest.raises(ValueError):
        w.submit_checkin(rohan, 3, 3, metrics={"calls_made": 10})  # not a Support Agent metric
    with pytest.raises(ValueError):
        w.submit_checkin(rohan, 3, 3, metrics={"csat": 9})
    with pytest.raises(PermissionDenied):
        w.submit_checkin(ADMIN, 3, 3)
    w.submit_checkin(rohan, 3, 3, metrics={"tickets_resolved": 10, "csat": 4.0})
    w.submit_checkin(rohan, 4, 2, metrics={"tickets_resolved": 12, "csat": 4.2})
    mine = w.me(rohan)
    assert mine["checkin"]["mood"] == 4
    assert sum(1 for c in mine["history"] if c["day"] == w.today) == 1
    latest = {m["name"]: m["latest"] for m in mine["profile"]["metrics"]}
    assert latest == {"tickets_resolved": 12.0, "csat": 4.2}


def test_blocker_notifies_the_manager(w):
    rohan, priya = uid(w, "Rohan Das"), uid(w, "Priya Nair")
    before = len(w.notifications(priya, 500))
    w.submit_checkin(rohan, 3, 3, blocker="Waiting for the refund approval")
    new = w.notifications(priya, 500)[: len(w.notifications(priya, 500)) - before]
    assert any("refund approval" in n["text"] for n in new)


# ---------------------------------------------------------------- chat
def test_private_chat_is_private_but_admin_access_is_logged(w):
    neha, karan, arjun = uid(w, "Neha Rao"), uid(w, "Karan Shah"), uid(w, "Arjun Mehta")
    a, b = sorted((neha, arjun))
    ch = f"dm:{a}-{b}"
    w.send_message(neha, ch, "Can we move the call to 4pm?")
    assert w.messages(arjun, ch)[-1]["text"].startswith("Can we move")
    with pytest.raises(PermissionDenied):
        w.messages(karan, ch)
    with pytest.raises(PermissionDenied):
        w.send_message(ADMIN, ch, "I am butting in")
    assert w.messages(ADMIN, ch)  # the admin can read...
    assert any(e["action"] == "read_private_chat" for e in w.audit_log(ADMIN))  # ...and it is recorded
    assert ch in {t["id"] for t in w.private_threads(ADMIN)}
    with pytest.raises(PermissionDenied):
        w.private_threads(neha)
    assert any(n["kind"] == "message" for n in w.notifications(arjun))


def test_team_channels_are_limited_to_members_and_admin(w):
    neha, rohan = uid(w, "Neha Rao"), uid(w, "Rohan Das")
    w.send_message(neha, "team:Sales", "Pipeline review at 3")
    assert w.messages(uid(w, "Arjun Mehta"), "team:Sales")
    assert w.messages(ADMIN, "team:Sales")
    with pytest.raises(PermissionDenied):
        w.messages(rohan, "team:Sales")
    assert "team:Sales" not in {c["id"] for c in w.channels(rohan)}
    assert w.send_message(rohan, "company", "Hello everyone")["text"] == "Hello everyone"
    with pytest.raises(ValueError):
        w.send_message(rohan, "company", "   ")


# ---------------------------------------------------------------- rules
def test_overdue_alert_opens_notifies_and_resolves(w):
    rohan, priya = uid(w, "Rohan Das"), uid(w, "Priya Nair")
    for i in range(2):
        w.db.execute("insert into tasks(title,assignee_id,created_by,created_day,due_day) values(?,?,?,?,?)",
                     (f"old {i}", rohan, priya, "2025-09-01", "2025-09-02"))
    w.db.commit()
    w._evaluate()
    alert = next(a for a in w.alerts(priya) if a["kind"] == "overdue_tasks" and a["subject_id"] == rohan)
    assert alert["evidence"]["max_days_late"] >= 2
    assert any("overdue" in n["text"] for n in w.notifications(rohan))
    assert any("overdue" in n["text"] for n in w.notifications(priya))
    for t in w.tasks(rohan):
        if t["title"].startswith("old"):
            w.update_task(rohan, t["id"], "done")
    assert not any(a["kind"] == "overdue_tasks" and a["subject_id"] == rohan for a in w.alerts(priya))
    assert any(a["resolved_day"] for a in w.alerts(priya, include_resolved=True))


def test_alerts_do_not_repeat_every_day(w):
    for _ in range(6):
        w.advance_day()
    keys = [a["key"] for a in w.alerts(ADMIN, include_resolved=True)]
    open_keys = [a["key"] for a in w.alerts(ADMIN)]
    assert len(open_keys) == len(set(open_keys))
    notified = [n for n in w.notifications(ADMIN, 1000) if n["kind"] == "alert"]
    assert len(notified) <= len(keys)


def test_overload_scenario_is_caught_in_the_right_team_only(w):
    for _ in range(12):
        w.advance_day()
    support = [a for a in w.alerts(ADMIN) if a["team"] == "Support"]
    kinds = {a["kind"] for a in support}
    assert kinds & {"morale_drop", "low_mood", "overload", "backlog", "kpi_shortfall"}
    # other teams' morale and KPIs stay quiet
    assert not [a for a in w.alerts(ADMIN) if a["team"] in ("Sales", "Operations")
                and a["kind"] in ("morale_drop", "kpi_shortfall")]
    # a Sales manager does not see Support's alerts, the Support lead does
    assert not [a for a in w.alerts(uid(w, "Arjun Mehta")) if a["team"] == "Support"]
    assert w.alerts(uid(w, "Priya Nair"))


def test_scenario_is_detected_within_a_week_of_starting(w):
    for _ in range(5):  # day 30 is when the Support team's stress begins
        w.advance_day()
    started = len(w.days)
    first = None
    for _ in range(8):
        w.advance_day()
        if any(a["team"] == "Support" and a["kind"] in ("morale_drop", "low_mood", "overload", "kpi_shortfall")
               for a in w.alerts(ADMIN)):
            first = len(w.days)
            break
    assert first is not None and first - started <= 8


def test_calm_history_is_quiet(w):
    assert len([a for a in w.alerts(ADMIN) if a["level"] == "high"]) == 0


def test_inject_starts_a_scenario_on_demand(w):
    w.inject("Sales")
    for _ in range(9):
        w.advance_day()
    assert any(a["team"] == "Sales" for a in w.alerts(ADMIN))
    with pytest.raises(ValueError):
        w.inject("Nowhere")


def test_daily_digest_goes_to_managers_and_admin_only(w):
    w.advance_day()
    assert any(n["kind"] == "digest" for n in w.notifications(ADMIN))
    assert any(n["kind"] == "digest" for n in w.notifications(uid(w, "Priya Nair")))
    assert not any(n["kind"] == "digest" for n in w.notifications(uid(w, "Rohan Das")))
    assert "checked in" in next(n for n in w.notifications(ADMIN) if n["kind"] == "digest")["text"]


def test_same_seed_gives_same_world():
    a, b = Workplace(seed=3), Workplace(seed=3)
    for _ in range(10):
        a.advance_day()
        b.advance_day()
    assert [x["text"] for x in a.alerts(1)] == [x["text"] for x in b.alerts(1)]


def test_unknown_user_is_not_found(w):
    with pytest.raises(NotFound):
        w.me(9999)


# ---------------------------------------------------------------- API
@pytest.fixture()
def client():
    from app.main import app
    from app.services.workforce import get_workplace

    get_workplace(reset=True)
    return TestClient(app)


P = "/api/v1/workforce"


def test_api_state_differs_by_role(client):
    admin = client.get(f"{P}/state", params={"as_user": 1}).json()
    assert admin["me"]["user"]["role"] == "admin" and admin["private_threads"] is not None
    assert len(admin["metrics"]["people"]) == 17
    rohan = client.get(f"{P}/state", params={"as_user": 9}).json()
    assert rohan["me"]["user"]["job_role"] == "Support Agent"
    assert "private_threads" not in rohan and rohan["alerts"] == [] and rohan["metrics"]["people"] == []


def test_api_checkin_task_chat_flow(client):
    r = client.post(f"{P}/checkin", params={"as_user": 9},
                    json={"mood": 4, "workload": 3, "metrics": {"tickets_resolved": 13, "csat": 4.4}})
    assert r.status_code == 200
    assert client.post(f"{P}/checkin", params={"as_user": 9}, json={"mood": 9, "workload": 3}).status_code == 422
    t = client.post(f"{P}/tasks", params={"as_user": 7}, json={"title": "Review queue", "assignee_id": 9})
    assert t.status_code == 201
    assert client.patch(f"{P}/tasks/{t.json()['id']}", params={"as_user": 9}, json={"status": "done"}).json()["status"] == "done"
    assert client.post(f"{P}/tasks", params={"as_user": 9}, json={"title": "x", "assignee_id": 10}).status_code == 403
    assert client.post(f"{P}/messages", params={"as_user": 9}, json={"channel": "team:Support", "text": "hi"}).status_code == 201
    assert client.get(f"{P}/messages", params={"as_user": 3, "channel": "team:Support"}).status_code == 403
    assert client.get(f"{P}/state", params={"as_user": 999}).status_code == 404


def test_api_admin_controls_and_daily_update(client):
    assert client.post(f"{P}/employees", params={"as_user": 8},
                       json={"name": "N", "job_role": "Support Agent", "team": "Support"}).status_code == 403
    ok = client.post(f"{P}/employees", params={"as_user": 1},
                     json={"name": "Zoya Khan", "job_role": "Support Agent", "team": "Support", "manager_id": 7})
    assert ok.status_code == 201
    assert client.patch(f"{P}/employees/{ok.json()['id']}", params={"as_user": 1}, json={"active": False}).status_code == 200
    assert client.get(f"{P}/audit", params={"as_user": 1}).status_code == 200
    assert client.get(f"{P}/audit", params={"as_user": 8}).status_code == 403
    day = client.post(f"{P}/advance", params={"as_user": 1}).json()["today"]
    assert client.get(f"{P}/state", params={"as_user": 1}).json()["today"] == day
    assert client.post(f"{P}/inject", params={"as_user": 8}, json={"team": "Sales"}).status_code == 403
    assert client.post(f"{P}/inject", params={"as_user": 1}, json={"team": "Sales"}).status_code == 200
    assert client.post(f"{P}/reset", params={"as_user": 9}).status_code == 403


def test_page_is_served(client):
    r = client.get(f"{P}/app")
    assert r.status_code == 200 and "Workplace" in r.text
