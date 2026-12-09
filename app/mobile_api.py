"""JSON API for the iPhone app (/api/v1/...).

Token auth: Settings > iPhone app creates a token (settings key `mobile_token`).
The phone sends it as `Authorization: Bearer <token>`. Off until a token exists.

The app keeps no data of its own: it reads from here and schedules local
notifications from /api/v1/reminders, so no Apple push service is involved.
"""
import hmac
from datetime import datetime, timedelta

from flask import Blueprint, request

API_VERSION = 1


def create(hub):
    """Build the blueprint. `hub` is the app module, so helpers are shared, not copied."""
    bp = Blueprint("mobile_api", __name__, url_prefix="/api/v1")

    # ------------------------------------------------------------ helpers

    def token():
        return (hub.settings().get("mobile_token") or "").strip()

    @bp.before_request
    def check_token():
        real = token()
        if not real:
            return {"error": "The iPhone app is switched off. Turn it on in Settings > iPhone app."}, 403
        auth = request.headers.get("Authorization", "")
        given = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not given or not hmac.compare_digest(given.encode(), real.encode()):
            return {"error": "That token doesn't match. Pair the app again from Settings > iPhone app."}, 401
        return None

    def iso(local_str):
        """'2026-12-09T13:30' (hub local time) -> ISO 8601 with offset, or None."""
        if not local_str:
            return None
        try:
            dt = datetime.fromisoformat(local_str)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=hub.TZ)
        return dt.isoformat(timespec="seconds")

    def at(d, hh, mm=0):
        return datetime(d.year, d.month, d.day, hh, mm, tzinfo=hub.TZ)

    def body():
        return request.get_json(silent=True) or {}

    def task_json(t, counts=None):
        due = t["due_date"] or None
        done_steps, total_steps = (counts if counts is not None else hub.step_counts()).get(t["id"], (0, 0))
        overdue = bool(due and t["status"] not in ("done", "backlog") and due < hub.today().isoformat())
        return {
            "id": t["id"], "title": t["title"], "status": t["status"], "priority": t["priority"] or "normal",
            "due_date": due, "overdue": overdue, "notes": t["notes"] or "",
            "repeat": t["repeat"] or "", "repeat_label": hub.repeat_label(t) if t["repeat"] else "",
            "completed_at": t["completed_at"], "steps_done": done_steps or 0, "steps_total": total_steps or 0,
        }

    def event_json(e):
        return {
            "id": e["id"], "title": e["label"] or e["title"] or "Meeting", "start": iso(e["start"]),
            "end": iso(e["end"]), "all_day": bool(e["all_day"]), "location": e["location"] or "",
            "online": bool(e["online"]), "note_id": e["note_id"],
        }

    def note_summary(n):
        text = (n["body"] or "").strip()
        first = next((ln.strip("# ").strip() for ln in text.splitlines() if ln.strip()), "")
        return {
            "id": n["id"], "title": n["title"], "kind": n["kind"], "kind_label": hub.NOTE_KINDS.get(n["kind"], "Notes"),
            "date": n["note_date"] or (n["created_at"] or "")[:10] or None, "pinned": bool(n["pinned"]),
            "tags": n["tags"] or "", "preview": first[:160],
        }

    def timer_json():
        s = hub.settings()
        started = s.get("timer_start") or ""
        return {"running": bool(started), "started_at": iso(started) if started else None,
                "activity": s.get("timer_activity", ""), "description": s.get("timer_description", "")}

    def timesheet_due(t):
        """Week the timesheet is next due for, if it has hours and isn't marked submitted."""
        subs = hub.submitted_weeks()
        same_week = hub.settings().get("timesheet_due_day") == "fri"
        ws = hub.week_start(t)
        out = []
        for wk in (ws - timedelta(days=7), ws):
            due = wk + timedelta(days=4 if same_week else 7)
            if wk.isoformat() in subs or due < t:
                continue
            out.append({"week_start": wk.isoformat(), "due": due.isoformat(),
                        "hours": hub.hours_between(wk, wk + timedelta(days=6))})
        return out

    # ------------------------------------------------------------ read

    @bp.get("/ping")
    def ping():
        s = hub.settings()
        return {"ok": True, "api_version": API_VERSION, "name": s.get("your_name", ""),
                "project": s.get("project_name", ""), "timezone": str(hub.TZ)}

    @bp.get("/today")
    def today_summary():
        t = hub.today()
        n = hub.now()
        q = hub.db().execute
        ws = hub.week_start(t)
        days = []
        for i in range(7):
            d = ws + timedelta(days=i)
            h = q("SELECT COALESCE(SUM(hours),0) FROM time_entries WHERE entry_date=?", (d.isoformat(),)).fetchone()[0]
            days.append({"date": d.isoformat(), "hours": round(h, 2), "is_today": d == t})
        meetings = q("SELECT * FROM events WHERE cancelled=0 AND all_day=0 AND end >= ? AND substr(start,1,10)=? "
                     "ORDER BY start", (n.strftime("%Y-%m-%dT%H:%M"), t.isoformat())).fetchall()
        nxt = q("SELECT * FROM events WHERE cancelled=0 AND all_day=0 AND end >= ? ORDER BY start LIMIT 1",
                (n.strftime("%Y-%m-%dT%H:%M"),)).fetchone()
        due = q("SELECT * FROM tasks WHERE status NOT IN ('done', 'backlog') AND due_date != '' AND due_date IS NOT NULL AND due_date <= ? "
                "ORDER BY due_date, CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END",
                (t.isoformat(),)).fetchall()
        doing = q("SELECT * FROM tasks WHERE status='doing' ORDER BY due_date").fetchall()
        tracker = hub.tracker_reminder()
        hr = n.hour
        greeting = "Good morning" if hr < 12 else ("Good afternoon" if hr < 17 else "Good evening")
        sheets = [s for s in timesheet_due(t) if s["hours"]]
        nt = hub.next_thing()
        one = None
        if nt:
            one = {"task": task_json(nt["task"]), "picked": nt["picked"], "overdue": nt["overdue"],
                   "next_step": nt["step"]["title"] if nt["step"] else None,
                   "steps_done": nt["done_steps"], "steps_total": len(nt["steps"])}
        fs = hub.focus_state()
        focus = None
        if fs and fs["left"] > 0:
            focus = {"end": iso(fs["end"]), "minutes": fs["minutes"], "task_title": fs["task"]["title"] if fs["task"] else None}
        return {
            "one_thing": one, "focus": focus, "open_captures": hub.open_captures_count(),
            "date": t.isoformat(), "greeting": greeting, "name": hub.settings().get("your_name", ""),
            "week": {"start": ws.isoformat(), "hours": round(sum(d["hours"] for d in days), 2),
                     "target": hub.fnum(hub.settings().get("week_target_hours"), 38), "days": days},
            "next_meeting": event_json(nxt) if nxt else None,
            "meetings_today": [event_json(e) for e in meetings],
            "tasks_due": [task_json(r) for r in due],
            "tasks_doing": [task_json(r) for r in doing if r["id"] not in {d["id"] for d in due}],
            "timer": timer_json(), "activities": hub.activities(),
            "tracker": tracker and {"due": iso(tracker["due"]), "overdue": tracker["overdue"], "url": tracker["url"]},
            "timesheet": sheets[0] if sheets else None,
        }

    @bp.get("/events")
    def events():
        days = max(1, min(request.args.get("days", 14, type=int), 60))
        n = hub.now()
        hi = (n.date() + timedelta(days=days)).isoformat()
        rows = hub.db().execute("SELECT * FROM events WHERE cancelled=0 AND end >= ? AND substr(start,1,10) <= ? "
                                "ORDER BY start", (n.strftime("%Y-%m-%dT%H:%M"), hi)).fetchall()
        return {"events": [event_json(e) for e in rows], "synced_at": hub.settings().get("ics_last_sync") or None}

    @bp.get("/tasks")
    def tasks():
        sql = "SELECT * FROM tasks"
        if request.args.get("include_done") != "1":
            sql += " WHERE status != 'done'"
        sql += (" ORDER BY CASE status WHEN 'doing' THEN 0 WHEN 'todo' THEN 1 WHEN 'backlog' THEN 2 ELSE 3 END, "
                "CASE WHEN due_date IS NULL OR due_date='' THEN 1 ELSE 0 END, due_date, "
                "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id")
        counts = hub.step_counts()
        return {"tasks": [task_json(r, counts) for r in hub.db().execute(sql).fetchall()]}

    @bp.get("/notes")
    def notes():
        qtext = request.args.get("q", "").strip()
        limit = max(1, min(request.args.get("limit", 60, type=int), 200))
        sql, params = "SELECT * FROM notes WHERE 1=1", []
        if qtext:
            sql += " AND (title LIKE ? OR body LIKE ? OR tags LIKE ? OR attendees LIKE ?)"
            params += [f"%{qtext}%"] * 4
        sql += " ORDER BY pinned DESC, COALESCE(NULLIF(note_date,''), substr(created_at,1,10)) DESC, id DESC LIMIT ?"
        rows = hub.db().execute(sql, params + [limit]).fetchall()
        return {"notes": [note_summary(n) for n in rows]}

    @bp.get("/notes/<int:nid>")
    def note(nid):
        n = hub.db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
        if not n:
            return {"error": "Note not found"}, 404
        out = note_summary(n)
        points, auto = hub.note_tldr(n)
        out.update({"body": n["body"] or "", "attendees": n["attendees"] or "", "updated_at": n["updated_at"],
                    "tldr": points, "tldr_auto": auto})
        return out

    @bp.get("/reminders")
    def reminders():
        """Everything the phone should remind about in the next few days, already timed.

        The app replaces all its scheduled notifications with this list each refresh.
        iOS keeps at most 64 pending per app, so the list is capped and sorted soonest first.
        """
        days = max(1, min(request.args.get("days", 7, type=int), 14))
        lead = max(0, min(request.args.get("meeting_lead", 10, type=int), 120))
        task_hour = max(5, min(request.args.get("task_hour", 9, type=int), 12))
        kinds = set((request.args.get("kinds") or "meetings,tasks,timesheet,tracker").split(","))
        n = hub.now()
        t = n.date()
        horizon = n + timedelta(days=days)
        out = []
        q = hub.db().execute

        if "meetings" in kinds:
            for e in q("SELECT * FROM events WHERE cancelled=0 AND all_day=0 AND start >= ? AND start <= ? ORDER BY start",
                       (n.strftime("%Y-%m-%dT%H:%M"), horizon.strftime("%Y-%m-%dT%H:%M"))).fetchall():
                start = datetime.fromisoformat(e["start"]).replace(tzinfo=hub.TZ)
                fire = start - timedelta(minutes=lead)
                when = "now" if lead == 0 else f"in {lead} min"
                where = "Online" if e["online"] else (e["location"] or "")
                out.append({"id": f"event-{e['ev_key']}", "kind": "meeting", "fire_at": fire,
                            "title": e["label"] or e["title"] or "Meeting",
                            "body": f"Starts {when}, {start.strftime('%-I:%M %p').lower()}" + (f" · {where}" if where else ""),
                            "link": f"event/{e['id']}"})

        if "tasks" in kinds:
            for r in q("SELECT * FROM tasks WHERE status NOT IN ('done', 'backlog') AND due_date != '' AND due_date IS NOT NULL "
                       "AND due_date >= ? AND due_date <= ?", (t.isoformat(), horizon.date().isoformat())).fetchall():
                d = hub.parse_date(r["due_date"])
                out.append({"id": f"task-{r['id']}-{r['due_date']}", "kind": "task", "fire_at": at(d, task_hour),
                            "title": r["title"], "body": "Due today" + (" · High priority" if r["priority"] == "high" else ""),
                            "link": f"task/{r['id']}"})

        if "timesheet" in kinds:
            for s in timesheet_due(t):
                d = hub.parse_date(s["due"])
                ws = hub.parse_date(s["week_start"])
                detail = hub.settings().get("timesheet_due", "").strip()
                out.append({"id": f"timesheet-{s['week_start']}", "kind": "timesheet", "fire_at": at(d, task_hour),
                            "title": "Timesheet due today",
                            "body": f"Week of {hub.au_date(ws.isoformat())}" + (f" · {detail}" if detail else ""),
                            "link": "today"})

        if "tracker" in kinds:
            s_ = hub.settings()
            day = s_.get("tracker_day", "thu")
            if day in hub.WEEKDAYS:
                try:
                    hh, mm = (int(x) for x in (s_.get("tracker_time") or "12:00").split(":")[:2])
                except ValueError:
                    hh, mm = 12, 0
                for i in range(days + 1):
                    d = t + timedelta(days=i)
                    if hub.WEEKDAYS[d.weekday()] != day:
                        continue
                    if s_.get("tracker_done_week") == hub.week_start(d).isoformat():
                        continue
                    fire = at(d, hh, mm) - timedelta(minutes=60)
                    out.append({"id": f"tracker-{d.isoformat()}", "kind": "tracker", "fire_at": fire,
                                "title": "Update the deliverable tracker",
                                "body": f"Due at {at(d, hh, mm).strftime('%-I:%M %p').lower()}", "link": "today"})

        fs = hub.focus_state()
        if fs and fs["left"] > 0:
            out.append({"id": f"focus-{fs['end']}", "kind": "focus", "fire_at": datetime.fromisoformat(fs["end"]),
                        "title": "Focus block done", "body": (fs["task"]["title"] if fs["task"] else "Time for a break."),
                        "link": "today"})

        out = [r for r in out if r["fire_at"] > n]
        out.sort(key=lambda r: r["fire_at"])
        out = out[:50]
        for r in out:
            r["fire_at"] = r["fire_at"].isoformat(timespec="seconds")
        return {"generated_at": n.isoformat(timespec="seconds"), "reminders": out}

    # ------------------------------------------------------------ write

    @bp.post("/tasks")
    def task_create():
        b = body()
        title = (b.get("title") or "").strip()
        if not title:
            return {"error": "Give the task a title."}, 400
        due = hub.parse_date(b.get("due_date"))
        priority = b.get("priority") if b.get("priority") in ("low", "normal", "high") else "normal"
        cur = hub.db().execute("INSERT INTO tasks(title, status, priority, due_date, notes, repeat, repeat_until, created_at) "
                               "VALUES (?,?,?,?,?,'','',?)",
                               (title, "backlog" if b.get("status") == "backlog" else "todo", priority, due.isoformat() if due else "", (b.get("notes") or "").strip(),
                                hub.now().isoformat()))
        hub.db().commit()
        row = hub.db().execute("SELECT * FROM tasks WHERE id=?", (cur.lastrowid,)).fetchone()
        return task_json(row), 201

    @bp.post("/tasks/<int:tid>/status")
    def task_status(tid):
        status = body().get("status")
        if status not in hub.TASK_STATUSES:
            return {"error": "Status must be backlog, todo, doing or done."}, 400
        conn = hub.db()
        t = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        if not t:
            return {"error": "Task not found"}, 404
        stamp = hub.now().isoformat()
        rolled = False
        if status == "done" and t["repeat"]:
            due = hub.parse_date(t["due_date"]) or hub.today()
            nxt = hub.next_due(due, t["repeat"], hub.public_holidays())
            until = hub.parse_date(t["repeat_until"])
            if nxt and (not until or nxt <= until):
                conn.execute("UPDATE tasks SET status='todo', due_date=?, last_done=? WHERE id=?", (nxt.isoformat(), stamp, tid))
                rolled = True
            else:
                conn.execute("UPDATE tasks SET last_done=? WHERE id=?", (stamp, tid))
        if not rolled:
            conn.execute("UPDATE tasks SET status=?, completed_at=? WHERE id=?",
                         (status, stamp if status == "done" else None, tid))
        conn.commit()
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
        return {**task_json(row), "rolled": rolled}

    @bp.post("/timer/start")
    def timer_start():
        b = body()
        hub.start_timer((b.get("activity") or "").strip(), (b.get("description") or "").strip())
        hub.db().commit()
        return timer_json()

    @bp.post("/timer/stop")
    def timer_stop():
        desc = body().get("description")
        hours = hub.stop_timer(desc if desc else None)
        hub.db().commit()
        return {**timer_json(), "logged_hours": round(hours, 2) if hours else 0}

    @bp.post("/capture")
    def capture():
        text = (body().get("body") or "").strip()
        if not text:
            return {"error": "Type something first."}, 400
        if hub.looks_secret(text):
            return {"error": "That looks like a password or code, so it wasn't saved."}, 400
        hub.db().execute("INSERT INTO captures(body, created_at) VALUES (?,?)", (text[:4000], hub.now().isoformat()))
        hub.db().commit()
        return {"ok": True, "open": hub.open_captures_count()}, 201

    @bp.post("/timer/discard")
    def timer_discard():
        for k in ("timer_start", "timer_activity", "timer_description"):
            hub.set_setting(k, "")
        hub.db().commit()
        return timer_json()

    return bp
