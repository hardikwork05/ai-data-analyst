# Workplace: role-based workforce system with early-warning alerts

A small company system where **every job role gets its own dashboard**, people talk through
**chat**, and one **admin** sees and controls everything. A daily data update feeds it, and plain
rules turn that data into alerts and notifications. No AI model is needed to run it; every alert
points at the numbers that caused it.

## The pipeline (what happens, in order)

```
daily data in ─▶ stored (SQLite) ─▶ rules check the data ─▶ alerts + notifications ─▶ dashboards
 check-ins, tasks,    one table per      7 readable rules       open when a rule fires,      one view per
 role metrics, chat   kind of thing      (see below)            close when it clears         job role
```

1. **Daily data update.** Employees submit a 1-minute check-in (mood, workload, what they got done, any
   blocker, and the 1–2 numbers their job is measured on). Managers assign tasks. In the demo the button
   *Run daily update* simulates the next working day of this data.
2. **Store.** Users, check-ins, daily role metrics, tasks, messages, notifications, alerts, audit log.
3. **Rules.** After every change the rules run over the stored data (below).
4. **Alerts and notifications.** A new problem opens an alert and tells the right people (the person's
   manager, the admin, or the person themself). When the problem is gone the alert closes by itself.
   A daily digest line goes to managers and admin, built only from computed numbers.
5. **Dashboards.** Each role's page is built from its profile, so a new role is one entry in `PROFILES`.

## Who sees what

| | Employee | Manager | Admin |
|---|---|---|---|
| Own check-ins, tasks, KPIs | yes | yes | n/a |
| Team members' check-ins, tasks, mood | no | own team | everyone |
| Alerts | no (gets notifications) | own team | all |
| Assign tasks | to self | to self and direct reports | to anyone |
| Team channel | own team | own team | all teams |
| Direct messages | own threads | own threads | **can open any thread, every access is logged** |
| Add / edit / deactivate people | no | no | yes |
| Audit log | no | no | yes |

Chat shows a notice that DMs can be opened by the admin for audit. Whether to allow that is a company
policy decision: remove the admin branch in `_check_channel` to make DMs strictly private.

## Job roles and their dashboards

| Job role | Reports daily | Dashboard use cases |
|---|---|---|
| Sales Executive | calls made, deals closed | targets vs actual, follow-up tasks, blockers |
| Support Agent | tickets resolved, customer satisfaction | queue and satisfaction, overdue work, workload |
| Operations Coordinator | orders processed, error rate % | throughput and errors, delivery tasks |
| HR Partner | candidates screened, interviews done | hiring flow, company mood, teams needing attention |
| Finance Analyst | invoices cleared, reconciliations | finance tasks, payment blockers |
| Sales Manager / Support Lead / Operations Manager | (team's numbers) | team KPIs vs target, who is overloaded or silent, assign tasks |
| Admin | – | whole company, people and access, audit |

## The alert rules

| Rule | Fires when | Goes to |
|---|---|---|
| missed check-in | no check-in for 2 working days | manager |
| low mood | mood ≤ 2 on 3 check-ins in a row | manager |
| overload | average workload ≥ 4 over 5 days and ≥ 4 open tasks | manager |
| overdue tasks | 2+ tasks overdue by 2+ days | the person and manager |
| team backlog | ≥ 40% of a team's open tasks overdue (≥ 8 open) | admin and manager |
| team morale drop | 5-day average mood ≤ 2.8 and down ≥ 0.7 vs the prior 5 days | admin and manager |
| KPI shortfall | a role's 5-day average is under 80% of target | admin and manager |

## Run it

```bash
cd backend
SECRET_KEY=<any 32+ chars> uvicorn app.main:app --port 8000
# open http://localhost:8000/api/v1/workforce/app
```

Pick a person in the *Signed in as* menu to see their dashboard. Click *Run daily update* (or tick
*auto*) to feed in new days; around the 5th update the demo's Support team becomes overloaded and the
alerts appear for the Support lead and the admin, and nobody else. The admin can also press
*Overload a team* to start the scenario on any team.

Tests: `pytest tests/test_workforce.py` (24 tests: permissions, chat privacy, rules, API).
Measured results: `python -m evaluation.workforce_benchmark`.

## Measured results (30 simulated companies, `evaluation/workforce_benchmark.py`)

| Question | Result |
|---|---|
| Was the planted Support overload caught? | 30 of 30 companies |
| How soon after it started? | median **4 working days** (fastest 1, slowest 5) |
| What fired first? | KPI shortfall 22 times, low mood 3, overload 2, backlog 2, morale drop 1 |
| False alarms with no overload (43 working days each) | team-level 0.13 per company; person-level 0.00 |

Reading this honestly: the overload is strong and planted, so catching it is the easy case; the
calm-run numbers say the rules stay quiet when nothing is wrong. A real firm will be messier, and the
thresholds would need tuning on its own data.

## Honest limits

* **Demo data is simulated.** The company, people and numbers are generated; the results describe how
  the rules behave on data with a known planted problem, not on a real firm.
* **No real login.** The demo picks the acting user from a menu. A real deployment needs authentication
  in front; the permission checks in the service stay the same.
* **Monitoring is sensitive.** Mood and workload are personal. Tell employees what is collected and who
  sees it, and treat alerts as a prompt for a conversation, never as a verdict.
* **One company, one process.** Data lives in memory (SQLite `:memory:`) and resets on restart.
* **Thresholds are judgement calls.** They are plain numbers at the top of the rules, easy to change;
  the benchmark shows the trade-off they make.
