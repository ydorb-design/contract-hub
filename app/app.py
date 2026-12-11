"""Contract Hub: a small self-hosted hub for one contract.

Notes, meeting notes, contacts, links, files, tasks, timesheet and pay (PAYG).
Single user, SQLite, no build step.
"""
import csv
import hmac
import io
import json
import os
import re
import sqlite3
import sys
import uuid
import zipfile
from datetime import date, datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo

import markdown as md

import calsync
import inbox
import transcript as transcript_mod
import xml.etree.ElementTree as etree
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
                   request, send_file, send_from_directory, session, url_for)
from markupsafe import Markup
from werkzeug.utils import secure_filename

DATA_DIR = os.environ.get("DATA_DIR", "/data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
AUDIO_DIR = os.path.join(DATA_DIR, "audio")
DB_PATH = os.path.join(DATA_DIR, "hub.db")
TZ = ZoneInfo(os.environ.get("TZ", "Australia/Sydney"))
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(AUDIO_DIR, exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or "dev-only-change-me",
    MAX_CONTENT_LENGTH=int(os.environ.get("MAX_UPLOAD_MB", "200")) * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)

# Tasmanian statewide public holidays (Service Tasmania list). Edit in Settings to suit your area.
TAS_HOLIDAYS = "\n".join([
    "2026-01-01 New Year's Day", "2026-01-26 Australia Day", "2026-03-09 Eight Hours Day",
    "2026-04-03 Good Friday", "2026-04-06 Easter Monday", "2026-04-07 Easter Tuesday",
    "2026-06-08 King's Birthday", "2026-12-25 Christmas Day", "2026-12-28 Boxing Day",
    "2027-01-01 New Year's Day", "2027-01-26 Australia Day", "2027-03-08 Eight Hours Day",
    "2027-03-26 Good Friday", "2027-03-29 Easter Monday", "2027-03-30 Easter Tuesday",
    "2027-06-14 King's Birthday", "2027-12-27 Christmas Day", "2027-12-28 Boxing Day",
])
API_TOKEN = os.environ.get("API_TOKEN", "").strip()

DEFAULT_SETTINGS = {
    "agency_name": os.environ.get("AGENCY_NAME", "NRI/Pragma"),
    "client_name": os.environ.get("CLIENT_NAME", "Client TBC"),
    "project_name": "UX/UI design contract",
    "contract_start": "",
    "contract_end": "",
    "hourly_rate": "0",
    "rounding_minutes": "15",
    "week_target_hours": "38",
    "activities": "Design\nResearch\nWorkshops\nMeetings\nDesign system\nAdmin",
    "your_name": "",
    "employee_id": "",
    "approver_name": "",
    "pay_frequency": "fortnightly",
    "pay_period_start": "",
    "super_rate": "12",
    "rate_includes_super": "0",
    "timesheet_due": "",
    "timesheet_due_day": "mon",
    "starter_imported": "",
    "timer_start": "",
    "timer_activity": "",
    "timer_description": "",
    "claims_tax_free_threshold": "1",
    "ics_url": "",
    "ics_last_sync": "",
    "ics_last_status": "",
    "ics_last_ok": "",
    "public_holidays": TAS_HOLIDAYS,
    "tracker_day": "thu",
    "tracker_time": "12:00",
    "tracker_url": "",
    "tracker_done_week": "",
    "focus_task_id": "",
    "focus_skip": "",
    "focus_end": "",
    "focus_minutes": "25",
    "focus_logs": "",
    "nudges_on": "1",
    "nudge_meeting_minutes": "5",
    "nudge_tracker_times": "10:30, 11:30",
    "nri_data_deleted": "",
    "inbox_last_check": "",
    "inbox_status": "",
    "inbox_ok": "",
    "podcast_token": "",
    "podcast_base_url": "",
    "mobile_token": "",
    "mobile_base_url": "",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'note', title TEXT NOT NULL,
  note_date TEXT, attendees TEXT, tags TEXT, body TEXT, pinned INTEGER DEFAULT 0,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT, company TEXT,
  email TEXT, phone TEXT, notes TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS links (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL,
  category TEXT, notes TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, stored_name TEXT NOT NULL, original_name TEXT NOT NULL,
  size INTEGER, category TEXT, notes TEXT, uploaded_at TEXT);
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'todo',
  priority TEXT DEFAULT 'normal', due_date TEXT, notes TEXT,
  created_at TEXT, completed_at TEXT);
CREATE TABLE IF NOT EXISTS invoices (
  id INTEGER PRIMARY KEY, number TEXT NOT NULL, issue_date TEXT, due_date TEXT,
  period_from TEXT, period_to TEXT, hours REAL, rate REAL, subtotal REAL,
  gst REAL, total REAL, status TEXT DEFAULT 'draft', detail TEXT DEFAULT 'entries',
  snapshot TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS payslips (
  id INTEGER PRIMARY KEY, pay_date TEXT, period_from TEXT, period_to TEXT,
  hours_paid REAL, gross REAL, tax REAL, net REAL, super REAL, notes TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY, period_from TEXT NOT NULL UNIQUE, period_to TEXT, hours REAL,
  submitted_at TEXT);
CREATE TABLE IF NOT EXISTS time_entries (
  id INTEGER PRIMARY KEY, entry_date TEXT NOT NULL, start_time TEXT, end_time TEXT,
  hours REAL NOT NULL, activity TEXT, description TEXT, billable INTEGER DEFAULT 1,
  invoice_id INTEGER REFERENCES invoices(id) ON DELETE SET NULL, created_at TEXT);
CREATE INDEX IF NOT EXISTS idx_time_date ON time_entries(entry_date);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, ev_key TEXT NOT NULL UNIQUE, uid TEXT, title TEXT, label TEXT,
  start TEXT NOT NULL, end TEXT, all_day INTEGER DEFAULT 0, location TEXT, online INTEGER DEFAULT 0,
  recurring INTEGER DEFAULT 0, cancelled INTEGER DEFAULT 0,
  note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL, updated_at TEXT);
CREATE INDEX IF NOT EXISTS idx_events_start ON events(start);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY, system TEXT NOT NULL, status TEXT DEFAULT 'pending', sign_in TEXT, url TEXT,
  valid_until TEXT, contact TEXT, notes TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS inbox_files (
  id INTEGER PRIMARY KEY, path TEXT NOT NULL, sha TEXT NOT NULL, imported_at TEXT, summary TEXT, error TEXT,
  dismissed INTEGER DEFAULT 0, UNIQUE(path, sha));
CREATE TABLE IF NOT EXISTS briefings (
  id INTEGER PRIMARY KEY, file TEXT NOT NULL UNIQUE, title TEXT NOT NULL, description TEXT,
  published TEXT, duration INTEGER DEFAULT 0, series TEXT, sort INTEGER DEFAULT 0, note_title TEXT,
  listened_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY, body TEXT NOT NULL, sender TEXT, received TEXT, url TEXT,
  pinned INTEGER DEFAULT 1, created_at TEXT);
CREATE TABLE IF NOT EXISTS boards (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS stickies (
  id INTEGER PRIMARY KEY, board_id INTEGER NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
  kind TEXT DEFAULT 'sticky', body TEXT, color TEXT DEFAULT 'yellow', x INTEGER DEFAULT 0, y INTEGER DEFAULT 0,
  z INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS idx_stickies_board ON stickies(board_id);
CREATE TABLE IF NOT EXISTS task_steps (
  id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, title TEXT NOT NULL,
  done INTEGER DEFAULT 0, sort INTEGER DEFAULT 0, created_at TEXT);
CREATE INDEX IF NOT EXISTS idx_steps_task ON task_steps(task_id);
CREATE TABLE IF NOT EXISTS captures (
  id INTEGER PRIMARY KEY, body TEXT NOT NULL, created_at TEXT, done_at TEXT);
CREATE TABLE IF NOT EXISTS audio_files (
  name TEXT PRIMARY KEY, sha TEXT, size INTEGER, synced_at TEXT);
"""


# ---------------------------------------------------------------- helpers

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(time_entries)")}
    if "event_id" not in cols:
        conn.execute("ALTER TABLE time_entries ADD COLUMN event_id INTEGER")
    tcols = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
    for col in ("repeat", "repeat_until", "last_done"):
        if col not in tcols:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {col} TEXT DEFAULT ''")
    if "tldr" not in {r[1] for r in conn.execute("PRAGMA table_info(notes)")}:
        conn.execute("ALTER TABLE notes ADD COLUMN tldr TEXT DEFAULT ''")
    for k, v in DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, v))
    conn.execute("UPDATE settings SET value=? WHERE key='podcast_token' AND value=''", (new_podcast_token(),))
    conn.commit()
    conn.close()


def new_podcast_token():
    import secrets
    return secrets.token_urlsafe(24)


def now():
    return datetime.now(TZ)


def today():
    return now().date()


def settings():
    if "settings" not in g:
        g.settings = {r["key"]: r["value"] for r in db().execute("SELECT key, value FROM settings")}
    return g.settings


def set_setting(key, value):
    db().execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    g.pop("settings", None)


def fnum(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_date(value, default=None):
    if not value:
        return default
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return default


def week_start(d):
    return d - timedelta(days=d.weekday())  # Monday


def pay_period(d, offset=0):
    """Return (start, end) of the pay period containing d, shifted by offset periods."""
    s_ = settings()
    freq = s_.get("pay_frequency", "fortnightly")
    if freq == "monthly":
        start = d.replace(day=1)
        for _ in range(abs(offset)):
            start = (start - timedelta(days=1)).replace(day=1) if offset < 0 else (start + timedelta(days=32)).replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return start, end
    length = 7 if freq == "weekly" else 14
    anchor = parse_date(s_.get("pay_period_start")) or parse_date(s_.get("contract_start")) or week_start(d)
    n = (d - anchor).days // length + offset
    start = anchor + timedelta(days=n * length)
    return start, start + timedelta(days=length - 1)


def pay_split(hours):
    """Expected (gross wages, super) for hours, honouring 'rate includes super'."""
    s_ = settings()
    total = hours * fnum(s_.get("hourly_rate"))
    sr = fnum(s_.get("super_rate"), 12) / 100
    if s_.get("rate_includes_super") == "1":
        gross = total / (1 + sr)
        return round(gross, 2), round(total - gross, 2)
    return round(total, 2), round(total * sr, 2)


def submitted_weeks():
    return {r["period_from"]: r for r in db().execute("SELECT * FROM submissions")}


def working_days_left(end):
    t = today()
    if not end or end < t:
        return 0
    return sum(1 for i in range((end - t).days + 1) if (t + timedelta(days=i)).weekday() < 5)


def fy_start(d):
    """Start of the Australian financial year (1 July) containing d."""
    return date(d.year if d.month >= 7 else d.year - 1, 7, 1)


def hours_between(start, end):
    return db().execute("SELECT COALESCE(SUM(hours),0) FROM time_entries WHERE billable=1 AND entry_date BETWEEN ? AND ?",
                        (start.isoformat(), end.isoformat())).fetchone()[0]


def activities():
    return [a.strip() for a in settings().get("activities", "").splitlines() if a.strip()]


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if APP_PASSWORD and not session.get("authed"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


# ---------------------------------------------------------------- template filters

@app.template_filter("au_date")
def au_date(value, long=False):
    d = parse_date(value) if isinstance(value, str) else value
    if not d:
        return ""
    return d.strftime("%a %-d %b %Y") if long else d.strftime("%d/%m/%Y")


@app.template_filter("money")
def money(value):
    return "${:,.2f}".format(fnum(value))


@app.template_filter("hrs")
def hrs(value):
    v = fnum(value)
    return f"{v:.2f}".rstrip("0").rstrip(".") if v % 1 else f"{int(v)}"


@app.template_filter("hm")
def hm(value):
    total = round(fnum(value) * 60)
    return f"{total // 60}:{total % 60:02d}"


# ---------------------------------------------------------------- [[wikilinks]]

WIKILINK_RE = re.compile(r"\[\[([^\[\]\n]+?)\]\]")


def split_wikilink(inner):
    """'Target#Heading|Alias' -> (target, label)."""
    target, _, alias = inner.partition("|")
    target = target.split("#", 1)[0].strip()
    return target, (alias.strip() or target)


def link_targets():
    """Every linkable item, keyed by lower-case title. Notes win over contacts, contacts over tasks."""
    if "link_targets" not in g:
        targets = {}
        for r in db().execute("SELECT id, title FROM boards"):
            targets[r["title"].strip().lower()] = ("board", r["id"], r["title"])
        for r in db().execute("SELECT id, title FROM tasks"):
            targets[r["title"].strip().lower()] = ("task", r["id"], r["title"])
        for r in db().execute("SELECT id, system FROM accounts"):
            targets[r["system"].strip().lower()] = ("account", r["id"], r["system"])
        for r in db().execute("SELECT id, name FROM contacts"):
            targets[r["name"].strip().lower()] = ("contact", r["id"], r["name"])
        for r in db().execute("SELECT id, label FROM events WHERE label IS NOT NULL AND cancelled=0"):
            targets[r["label"].strip().lower()] = ("meeting", r["id"], r["label"])
        for r in db().execute("SELECT id, title, kind FROM notes"):
            targets[r["title"].strip().lower()] = ("note", r["id"], r["title"])
        g.link_targets = targets
    return g.link_targets


def target_url(kind, tid):
    if kind == "note":
        title = daily_titles().get(tid)
        return url_for("day_view", day=title) if title else url_for("note_view", nid=tid)
    if kind == "contact":
        return url_for("contact_view", cid=tid)
    if kind == "meeting":
        return url_for("meeting_view", eid=tid)
    if kind == "account":
        return url_for("admin_page") + f"#account-{tid}"
    if kind == "board":
        return url_for("board_view", bid=tid)
    return url_for("tasks", edit=tid) + "#form"


class WikiLinkProcessor(InlineProcessor):
    def handleMatch(self, m, data):
        target, label = split_wikilink(m.group(1))
        el = etree.Element("a")
        el.text = label
        hit = link_targets().get(target.lower()) if target else None
        if hit:
            el.set("href", target_url(hit[0], hit[1]))
            el.set("class", f"wikilink wikilink-{hit[0]}")
        elif ISO_DATE_RE.fullmatch(target):
            el.set("href", url_for("day_view", day=target))
            el.set("class", "wikilink wikilink-day")
        else:
            el.set("href", url_for("note_edit", title=target))
            el.set("class", "wikilink wikilink-missing")
            el.set("title", f"No note called \u201c{target}\u201d yet. Click to create it.")
        return el, m.start(0), m.end(0)


ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
# #tag: starts with a letter, may contain letters, digits, - _ and / (nested). Not inside words, URLs or [[links]].
TAG_RE = re.compile(r"(?<![\w&/#\[\\])#([A-Za-z][\w-]*(?:/[\w-]+)*)")
TAG_MD_RE = re.compile(r"(?<![\w&/#\[])\\?#([A-Za-z][\w-]*(?:/[\w-]+)*)")
HEX_RE = re.compile(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}")


def is_tag(word):
    return not (HEX_RE.fullmatch(word) and any(c.isdigit() for c in word))


def daily_titles():
    if "daily_titles" not in g:
        g.daily_titles = {r["id"]: r["title"] for r in db().execute("SELECT id, title FROM notes WHERE kind='daily'")}
    return g.daily_titles


class TagProcessor(InlineProcessor):
    def handleMatch(self, m, data):
        tag = m.group(1)
        if not is_tag(tag):
            return None, None, None
        el = etree.Element("a")
        el.text = "#" + tag
        el.set("href", url_for("tag_view", tag=tag.lower()))
        el.set("class", "tag")
        return el, m.start(0), m.end(0)


from markdown.preprocessors import Preprocessor


class TagLinePreprocessor(Preprocessor):
    """'#tag' at the start of a line is a tag, not a heading (headings need '# ')."""
    def run(self, lines):
        return [re.sub(r"^( {0,3})#(?=[A-Za-z])", r"\1\\#", ln) for ln in lines]


class WikiLinkExtension(Extension):
    def extendMarkdown(self, mdi):
        mdi.inlinePatterns.register(WikiLinkProcessor(WIKILINK_RE.pattern, mdi), "wikilink", 175)
        mdi.inlinePatterns.register(TagProcessor(TAG_MD_RE.pattern, mdi), "tag", 185)
        mdi.preprocessors.register(TagLinePreprocessor(mdi), "taglines", 19)


@app.template_filter("plain_links")
def plain_links(text):
    """Show [[Target|Alias]] as plain text (for previews)."""
    return WIKILINK_RE.sub(lambda m: split_wikilink(m.group(1))[1], text or "")


def backlinks(title, exclude=None):
    """Items whose text links to `title`: list of dicts with kind, url, title, snippet."""
    want = title.strip().lower()
    out = []
    sources = [("note", r["id"], r["title"], r["body"], NOTE_KINDS.get(r["kind"], "Note"))
               for r in db().execute("SELECT id, title, body, kind FROM notes ORDER BY note_date DESC, id DESC")]
    sources += [("task", r["id"], r["title"], r["notes"], "Task") for r in db().execute("SELECT id, title, notes FROM tasks")]
    sources += [("contact", r["id"], r["name"], r["notes"], "Contact") for r in db().execute("SELECT id, name, notes FROM contacts")]
    sources += [("account", r["id"], r["system"], r["notes"], "Access") for r in db().execute("SELECT id, system, notes FROM accounts")]
    sources += [("board", r["id"], r["title"], r["body"], "Board") for r in db().execute(
        "SELECT b.id, b.title, group_concat(s.body, char(10)) AS body FROM boards b JOIN stickies s ON s.board_id=b.id GROUP BY b.id")]
    for kind, sid, stitle, text, label in sources:
        if (kind, sid) == exclude or not text or "[[" not in text:
            continue
        for line in text.splitlines():
            if any(split_wikilink(m.group(1))[0].lower() == want for m in WIKILINK_RE.finditer(line)):
                if line.strip().startswith("|"):
                    line = " · ".join(c.strip() for c in line.strip().strip("|").split("|") if c.strip())
                snippet = plain_links(re.sub(r"^\s*(?:[-*+]\s+(?:\[[ xX]\]\s+)?|#+\s+|\d+\.\s+)", "", line)).strip()
                out.append({"kind": kind, "url": target_url(kind, sid), "title": stitle, "label": label,
                            "snippet": snippet[:180]})
                break
    return out


def rename_links(old, new):
    """Keep [[links]] working when something is renamed."""
    old, new = old.strip(), new.strip()
    if not old or not new or old == new:
        return
    pat = re.compile(r"\[\[" + re.escape(old) + r"(?=(?:#[^\]|]*)?(?:\|[^\]]*)?\]\])", re.I)
    for table, col in (("notes", "body"), ("tasks", "notes"), ("contacts", "notes"), ("accounts", "notes"), ("stickies", "body")):
        for r in db().execute(f"SELECT id, {col} FROM {table} WHERE {col} LIKE ?", (f"%[[{old}%",)).fetchall():
            db().execute(f"UPDATE {table} SET {col}=? WHERE id=?", (pat.sub("[[" + new, r[col]), r["id"]))


@app.route("/api/link-targets")
@login_required
def api_link_targets():
    labels = {"note": "Note", "contact": "Contact", "task": "Task", "meeting": "Meeting", "account": "Access", "board": "Board"}
    items = sorted(link_targets().values(), key=lambda t: ({"note": 0, "contact": 1, "meeting": 2, "account": 3, "board": 4, "task": 5}[t[0]], t[2].lower()))
    return {"items": [{"title": t[2], "type": labels[t[0]]} for t in items]}


@app.template_filter("markdown")
def render_markdown(text):
    html = md.markdown(text or "", extensions=["extra", "sane_lists", "nl2br", WikiLinkExtension()])
    # Render GitHub-style checkboxes
    html = html.replace("<li>[ ] ", '<li class="check"><input type="checkbox" disabled> ')
    html = html.replace("<li>[x] ", '<li class="check"><input type="checkbox" checked disabled> ')
    return Markup(html)


@app.template_filter("wikilinks_inline")
def wikilinks_inline(text):
    """One line of text with [[links]] rendered, no wrapping paragraph."""
    html = str(render_markdown(text or ""))
    html = re.sub(r"^<p>(.*)</p>$", r"\1", html.strip(), flags=re.S)
    return Markup(html)


@app.template_filter("filesize")
def filesize(n):
    n = fnum(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


@app.context_processor
def inject_globals():
    if request.endpoint in ("login", "static"):
        return {"auth_enabled": bool(APP_PASSWORD)}
    s = settings()
    timer_elapsed = None
    if s.get("timer_start"):
        started = datetime.fromisoformat(s["timer_start"])
        timer_elapsed = int((now() - started).total_seconds())
    return {"s": s, "timer_elapsed": timer_elapsed, "today_iso": today().isoformat(),
            "auth_enabled": bool(APP_PASSWORD), "activity_list": activities(), "focus": focus_state()}


# ---------------------------------------------------------------- auth

@app.route("/login", methods=["GET", "POST"])
def login():
    if not APP_PASSWORD:
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        if request.form.get("password") == APP_PASSWORD:
            session.permanent = True
            session["authed"] = True
            nxt = request.args.get("next", "/")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")
        error = "That password didn't match."
    return render_template("login.html", error=error)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- dashboard

@app.route("/")
@login_required
def dashboard():
    t = today()
    ws = week_start(t)
    ms = t.replace(day=1)
    q = db().execute
    week_hours = q("SELECT COALESCE(SUM(hours),0) FROM time_entries WHERE entry_date BETWEEN ? AND ?",
                   (ws.isoformat(), (ws + timedelta(days=6)).isoformat())).fetchone()[0]
    me = (ms + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    month_hours = q("SELECT COALESCE(SUM(hours),0) FROM time_entries WHERE entry_date BETWEEN ? AND ?",
                    (ms.isoformat(), me.isoformat())).fetchone()[0]
    ps, pe = pay_period(t)
    period_hours = hours_between(ps, pe)
    last_slip = q("SELECT * FROM payslips ORDER BY pay_date DESC, id DESC LIMIT 1").fetchone()
    tasks = q("SELECT * FROM tasks WHERE status NOT IN ('done', 'backlog') ORDER BY "
              "CASE status WHEN 'doing' THEN 0 ELSE 1 END, "
              "CASE WHEN due_date IS NULL OR due_date='' THEN 1 ELSE 0 END, due_date, "
              "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END LIMIT 8").fetchall()
    notes = q("SELECT * FROM notes ORDER BY pinned DESC, COALESCE(note_date, created_at) DESC LIMIT 6").fetchall()
    recent_time = q("SELECT * FROM time_entries ORDER BY entry_date DESC, id DESC LIMIT 5").fetchall()
    days = []
    for i in range(7):
        d = ws + timedelta(days=i)
        h = q("SELECT COALESCE(SUM(hours),0) FROM time_entries WHERE entry_date=?", (d.isoformat(),)).fetchone()[0]
        days.append({"date": d, "hours": h, "is_today": d == t})
    subs = submitted_weeks()
    same_week = settings().get("timesheet_due_day") == "fri"
    reminder = None
    for wk in (ws - timedelta(days=7), ws):
        due = wk + timedelta(days=4 if same_week else 7)
        wk_hours = hours_between(wk, wk + timedelta(days=6))
        if wk_hours and wk.isoformat() not in subs and t >= due - timedelta(days=1):
            reminder = {"ws": wk, "we": wk + timedelta(days=6), "hours": wk_hours, "due": due,
                        "overdue": t > due}
            break
    end = parse_date(settings().get("contract_end"))
    meetings = q("SELECT * FROM events WHERE cancelled=0 AND all_day=0 AND end >= ? ORDER BY start LIMIT 6",
                 (now().strftime("%Y-%m-%dT%H:%M"),)).fetchall()
    hr = now().hour
    greeting = "Good morning" if hr < 12 else ("Good afternoon" if hr < 17 else "Good evening")
    open_count = q("SELECT COUNT(*) FROM tasks WHERE status NOT IN ('done', 'backlog')").fetchone()[0]
    overdue_count = q("SELECT COUNT(*) FROM tasks WHERE status NOT IN ('done', 'backlog') AND due_date IS NOT NULL AND due_date != '' AND due_date < ?",
                      (t.isoformat(),)).fetchone()[0]
    return render_template("dashboard.html", greeting=greeting, open_count=open_count, overdue_count=overdue_count, inbox_note=inbox_notice(), tracker=tracker_reminder(), contract_end=end_of_contract_status(), meetings=meetings, calendar_on=bool(settings().get("ics_url")), week_hours=week_hours, month_hours=month_hours,
                           ps=ps, pe=pe, period_hours=period_hours, period_gross=pay_split(period_hours)[0],
                           month_gross=pay_split(month_hours)[0], reminder=reminder,
                           days_left=working_days_left(end) if end else None,
                           last_slip=last_slip,
                           tasks=tasks, notes=notes, recent_time=recent_time, days=days,
                           target=fnum(settings().get("week_target_hours"), 38))


# ---------------------------------------------------------------- timer

@app.route("/timer/start", methods=["POST"])
@login_required
def timer_start():
    if not settings().get("timer_start"):
        set_setting("timer_start", now().isoformat(timespec="seconds"))
        set_setting("timer_activity", request.form.get("activity", ""))
        set_setting("timer_description", request.form.get("description", "").strip())
        db().commit()
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/timer/stop", methods=["POST"])
@login_required
def timer_stop():
    step = max(1, int(fnum(settings().get("rounding_minutes"), 15)))
    logged = stop_timer(request.form.get("description"))
    if logged is not None:
        if settings().get("focus_logs") == "1":
            set_setting("focus_logs", "")
        db().commit()
        flash(f"Logged {hm(logged)} (rounded to {step} min).")
    return redirect(request.referrer or url_for("timesheet"))


@app.route("/timer/discard", methods=["POST"])
@login_required
def timer_discard():
    for k in ("timer_start", "timer_activity", "timer_description"):
        set_setting(k, "")
    db().commit()
    flash("Timer discarded.")
    return redirect(request.referrer or url_for("dashboard"))


# ---------------------------------------------------------------- timesheet

def entry_from_form(form):
    d = parse_date(form.get("entry_date"), today())
    start, end = form.get("start_time", "").strip(), form.get("end_time", "").strip()
    hours = fnum(form.get("hours"), 0)
    if start and end:
        try:
            st = datetime.strptime(start, "%H:%M")
            et = datetime.strptime(end, "%H:%M")
            diff = (et - st).total_seconds() / 3600
            if diff < 0:
                diff += 24
            brk = fnum(form.get("break_minutes"), 0) / 60
            hours = round(max(diff - brk, 0), 2)
        except ValueError:
            pass
    return {"entry_date": d.isoformat(), "start_time": start, "end_time": end, "hours": hours,
            "activity": form.get("activity", ""), "description": form.get("description", "").strip(),
            "billable": 1 if form.get("billable") else 0}


@app.route("/time")
@login_required
def timesheet():
    anchor = parse_date(request.args.get("week"), today())
    ws = week_start(anchor)
    we = ws + timedelta(days=6)
    rows = db().execute("SELECT * FROM time_entries "
                        "WHERE entry_date BETWEEN ? AND ? ORDER BY entry_date, start_time, id",
                        (ws.isoformat(), we.isoformat())).fetchall()
    days = []
    for i in range(7):
        d = ws + timedelta(days=i)
        entries = [r for r in rows if r["entry_date"] == d.isoformat()]
        days.append({"date": d, "entries": entries, "total": sum(r["hours"] for r in entries)})
    logged = {r["event_id"] for r in rows if r["event_id"]}
    holidays = public_holidays()
    day_hours = fnum(settings().get("week_target_hours"), 40) / 5 or 8
    for dd in days:
        iso = dd["date"].isoformat()
        dd["suggested"] = [e for e in meeting_suggestions(iso, iso) if e["id"] not in logged]
        dd["fill"] = (round(day_hours - dd["total"], 2) if dd["date"].weekday() < 5 and dd["date"] not in holidays
                      and dd["date"] <= today() and dd["total"] < day_hours else 0)
    suggested_count = sum(len(dd["suggested"]) for dd in days)
    total = sum(r["hours"] for r in rows)
    billable = sum(r["hours"] for r in rows if r["billable"])
    by_activity = {}
    for r in rows:
        by_activity[r["activity"] or "Unassigned"] = by_activity.get(r["activity"] or "Unassigned", 0) + r["hours"]
    return render_template("timesheet.html", days=days, ws=ws, we=we, total=total, billable=billable,
                           suggested_count=suggested_count, day_hours=day_hours, meeting_activity=meeting_activity(),
                           by_activity=sorted(by_activity.items(), key=lambda x: -x[1]),
                           prev_week=(ws - timedelta(days=7)).isoformat(),
                           next_week=(ws + timedelta(days=7)).isoformat(),
                           billable_gross=pay_split(billable)[0],
                           submission=submitted_weeks().get(ws.isoformat()),
                           target=fnum(settings().get("week_target_hours"), 38))


def meeting_activity():
    acts = activities()
    return next((a for a in acts if a.lower() in ("meetings", "meeting")), acts[0] if acts else "Meetings")


def meeting_suggestions(lo, hi):
    """Calendar meetings between two dates (inclusive) that could become time entries."""
    return db().execute("SELECT * FROM events WHERE cancelled=0 AND all_day=0 AND substr(start,1,10) BETWEEN ? AND ? "
                        "AND id NOT IN (SELECT event_id FROM time_entries WHERE event_id IS NOT NULL) ORDER BY start",
                        (lo, hi)).fetchall()


@app.route("/time/from-calendar", methods=["POST"])
@login_required
def time_from_calendar():
    ids = [int(x) for x in request.form.getlist("event_id") if x.isdigit()]
    week = parse_date(request.form.get("week"), today())
    if ids:
        rows = [r for r in meeting_suggestions("0000", "9999") if r["id"] in ids]
    else:
        ws = week_start(week)
        rows = meeting_suggestions(ws.isoformat(), (ws + timedelta(days=6)).isoformat())
    act = meeting_activity()
    for e in rows:
        st, et = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"] or e["start"])
        hours = round(max((et - st).total_seconds() / 3600, 0), 2)
        if hours <= 0:
            continue
        db().execute("INSERT INTO time_entries(entry_date, start_time, end_time, hours, activity, description, billable, "
                     "event_id, created_at) VALUES (?,?,?,?,?,?,1,?,?)",
                     (e["start"][:10], st.strftime("%H:%M"), et.strftime("%H:%M"), hours, act, e["title"], e["id"],
                      now().isoformat()))
    db().commit()
    flash(f"Added {len(rows)} meeting{'s' if len(rows) != 1 else ''} from your calendar." if rows else "No meetings to add.")
    return redirect(url_for("timesheet", week=week.isoformat()))


@app.route("/time/fill-day", methods=["POST"])
@login_required
def time_fill_day():
    d = parse_date(request.form.get("entry_date")) or abort(400)
    hours = round(fnum(request.form.get("hours")), 2)
    act = request.form.get("activity") or (activities()[0] if activities() else "")
    if hours > 0:
        db().execute("INSERT INTO time_entries(entry_date, start_time, end_time, hours, activity, description, billable, created_at) "
                     "VALUES (?, '', '', ?, ?, ?, 1, ?)", (d.isoformat(), hours, act, request.form.get("description", "").strip(),
                                                         now().isoformat()))
        db().commit()
        flash(f"Logged {hm(hours)} of {act} on {au_date(d.isoformat())}. Edit it to add detail.")
    return redirect(url_for("timesheet", week=d.isoformat()) + f"#day-{d.isoformat()}")


@app.route("/time/new", methods=["POST"])
@login_required
def time_new():
    e = entry_from_form(request.form)
    if e["hours"] <= 0:
        flash("Add hours, or a start and end time.", "error")
    else:
        db().execute("INSERT INTO time_entries(entry_date, start_time, end_time, hours, activity, description, billable, created_at) "
                     "VALUES (:entry_date,:start_time,:end_time,:hours,:activity,:description,:billable,:c)",
                     {**e, "c": now().isoformat()})
        db().commit()
        flash(f"Logged {hm(e['hours'])} on {au_date(e['entry_date'])}.")
    return redirect(url_for("timesheet", week=e["entry_date"]))


@app.route("/time/<int:eid>/edit", methods=["GET", "POST"])
@login_required
def time_edit(eid):
    row = db().execute("SELECT * FROM time_entries WHERE id=?", (eid,)).fetchone() or abort(404)
    if request.method == "POST":
        e = entry_from_form(request.form)
        db().execute("UPDATE time_entries SET entry_date=:entry_date, start_time=:start_time, end_time=:end_time, "
                     "hours=:hours, activity=:activity, description=:description, billable=:billable WHERE id=:id",
                     {**e, "id": eid})
        db().commit()
        flash("Entry updated.")
        return redirect(url_for("timesheet", week=e["entry_date"]))
    return render_template("time_edit.html", e=row)


@app.route("/time/<int:eid>/delete", methods=["POST"])
@login_required
def time_delete(eid):
    row = db().execute("SELECT entry_date FROM time_entries WHERE id=?", (eid,)).fetchone() or abort(404)
    db().execute("DELETE FROM time_entries WHERE id=?", (eid,))
    db().commit()
    flash("Entry deleted.")
    return redirect(url_for("timesheet", week=row["entry_date"]))


@app.route("/time/export.csv")
@login_required
def time_export():
    t = today()
    start = parse_date(request.args.get("from"), t.replace(day=1))
    end = parse_date(request.args.get("to"), t)
    rows = db().execute("SELECT * FROM time_entries WHERE entry_date BETWEEN ? AND ? "
                        "ORDER BY entry_date, start_time", (start.isoformat(), end.isoformat())).fetchall()
    s = settings()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Day", "Start", "End", "Hours", "Activity", "Description", "Paid time",
                "Agency", "Client"])
    for r in rows:
        d = parse_date(r["entry_date"])
        w.writerow([d.strftime("%d/%m/%Y"), d.strftime("%a"), r["start_time"] or "", r["end_time"] or "",
                    f"{r['hours']:.2f}", r["activity"] or "", r["description"] or "",
                    "Yes" if r["billable"] else "No", s["agency_name"], s["client_name"]])
    w.writerow([])
    w.writerow(["Total", "", "", "", f"{sum(r['hours'] for r in rows):.2f}"])
    w.writerow(["Paid time", "", "", "", f"{sum(r['hours'] for r in rows if r['billable']):.2f}"])
    fname = f"timesheet_{start.strftime('%Y%m%d')}-{end.strftime('%Y%m%d')}.csv"
    return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.route("/time/report")
@login_required
def time_report():
    t = today()
    start = parse_date(request.args.get("from"), t.replace(day=1))
    end = parse_date(request.args.get("to"), t)
    rows = db().execute("SELECT * FROM time_entries WHERE entry_date BETWEEN ? AND ? ORDER BY entry_date, start_time",
                        (start.isoformat(), end.isoformat())).fetchall()
    return render_template("time_report.html", rows=rows, start=start, end=end,
                           total=sum(r["hours"] for r in rows),
                           paid=sum(r["hours"] for r in rows if r["billable"]))


# ---------------------------------------------------------------- pay (PAYG)

@app.route("/pay")
@login_required
def pay():
    t = today()
    rate = fnum(settings().get("hourly_rate"))
    super_rate = fnum(settings().get("super_rate"), 12) / 100
    q = db().execute
    submitted = {r["period_from"]: r for r in q("SELECT * FROM submissions")}
    slips_by_period = {}
    for r in q("SELECT * FROM payslips"):
        slips_by_period.setdefault(r["period_from"], []).append(r)
    periods = []
    for off in range(0, -7, -1):
        ps, pe = pay_period(t, off)
        if off < 0 and settings().get("contract_start") and pe < parse_date(settings()["contract_start"], date.min):
            break
        hours = hours_between(ps, pe)
        slips = slips_by_period.get(ps.isoformat(), [])
        actual = sum(fnum(x["gross"]) for x in slips) if slips else None
        expected, exp_super = pay_split(hours)
        weeks, wk = [], week_start(ps)
        while wk <= pe:
            weeks.append(wk)
            wk += timedelta(days=7)
        done = sum(1 for w in weeks if w.isoformat() in submitted)
        periods.append({"start": ps, "end": pe, "hours": hours, "expected": expected, "exp_super": exp_super,
                        "actual": actual, "diff": None if actual is None else round(actual - expected, 2),
                        "weeks": weeks, "weeks_done": done, "current": off == 0,
                        "finished": pe < t})
    fys = fy_start(t)
    ytd = q("SELECT COALESCE(SUM(gross),0) g, COALESCE(SUM(tax),0) t, COALESCE(SUM(net),0) n, "
            "COALESCE(SUM(super),0) s, COALESCE(SUM(hours_paid),0) h FROM payslips WHERE pay_date >= ?",
            (fys.isoformat(),)).fetchone()
    slips = q("SELECT * FROM payslips ORDER BY pay_date DESC, id DESC").fetchall()
    edit_id = request.args.get("edit", type=int)
    edit = q("SELECT * FROM payslips WHERE id=?", (edit_id,)).fetchone() if edit_id else None
    last_finished = next((p for p in periods if p["finished"]), periods[-1] if periods else None)
    return render_template("pay.html", periods=periods, ytd=ytd, fys=fys, slips=slips, edit=edit,
                           rate=rate, super_rate=super_rate, default_period=last_finished,
                           inclusive=settings().get("rate_includes_super") == "1",
                           submitted_keys=set(submitted), today_date=t)


@app.route("/pay/submit", methods=["POST"])
@login_required
def pay_submit():
    ps = parse_date(request.form.get("from"))
    pe = parse_date(request.form.get("to"))
    if not ps or not pe:
        abort(400)
    if request.form.get("undo"):
        db().execute("DELETE FROM submissions WHERE period_from=?", (ps.isoformat(),))
        flash("Marked as not submitted.")
    else:
        db().execute("INSERT INTO submissions(period_from, period_to, hours, submitted_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(period_from) DO UPDATE SET hours=excluded.hours, submitted_at=excluded.submitted_at",
                     (ps.isoformat(), pe.isoformat(), hours_between(ps, pe), now().isoformat()))
        flash(f"Timesheet for {au_date(ps)} to {au_date(pe)} marked as submitted.")
    db().commit()
    nxt = request.form.get("next", "")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("pay"))


@app.route("/pay/payslips/save", methods=["POST"])
@login_required
def payslip_save():
    f = request.form
    pay_date = parse_date(f.get("pay_date"), today())
    data = {"pay_date": pay_date.isoformat(),
            "period_from": (parse_date(f.get("period_from")) or pay_date).isoformat(),
            "period_to": (parse_date(f.get("period_to")) or pay_date).isoformat(),
            "hours_paid": fnum(f.get("hours_paid"), None), "gross": fnum(f.get("gross"), 0),
            "tax": fnum(f.get("tax"), 0), "net": fnum(f.get("net"), None), "super": fnum(f.get("super"), 0),
            "notes": f.get("notes", "").strip()}
    if data["net"] is None:
        data["net"] = round(data["gross"] - data["tax"], 2)
    pid = f.get("id", type=int)
    if pid:
        db().execute("UPDATE payslips SET pay_date=:pay_date, period_from=:period_from, period_to=:period_to, "
                     "hours_paid=:hours_paid, gross=:gross, tax=:tax, net=:net, super=:super, notes=:notes WHERE id=:id",
                     {**data, "id": pid})
    else:
        db().execute("INSERT INTO payslips(pay_date, period_from, period_to, hours_paid, gross, tax, net, super, notes, created_at) "
                     "VALUES (:pay_date,:period_from,:period_to,:hours_paid,:gross,:tax,:net,:super,:notes,:t)",
                     {**data, "t": now().isoformat()})
    db().commit()
    flash("Payslip saved.")
    return redirect(url_for("pay"))


@app.route("/pay/payslips/<int:pid>/delete", methods=["POST"])
@login_required
def payslip_delete(pid):
    db().execute("DELETE FROM payslips WHERE id=?", (pid,))
    db().commit()
    flash("Payslip deleted.")
    return redirect(url_for("pay"))


@app.route("/pay/payslips.csv")
@login_required
def payslips_csv():
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Pay date", "Period from", "Period to", "Hours paid", "Gross", "Tax withheld", "Net", "Super", "Notes"])
    for r in db().execute("SELECT * FROM payslips ORDER BY pay_date"):
        w.writerow([au_date(r["pay_date"]), au_date(r["period_from"]), au_date(r["period_to"]),
                    "" if r["hours_paid"] is None else f"{r['hours_paid']:.2f}",
                    f"{r['gross']:.2f}", f"{r['tax']:.2f}", f"{r['net']:.2f}", f"{r['super']:.2f}", r["notes"] or ""])
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="payslips.csv"'})


# ---------------------------------------------------------------- notes

NOTE_KINDS = {"note": "Notes", "meeting": "Meeting notes", "doc": "Docs", "daily": "Daily notes"}


@app.route("/notes")
@login_required
def notes():
    kind = request.args.get("kind", "")
    qtext = request.args.get("q", "").strip()
    sql, params = "SELECT * FROM notes WHERE 1=1", []
    if kind in NOTE_KINDS:
        sql += " AND kind=?"
        params.append(kind)
    if qtext:
        sql += " AND (title LIKE ? OR body LIKE ? OR tags LIKE ? OR attendees LIKE ?)"
        params += [f"%{qtext}%"] * 4
    sql += " ORDER BY pinned DESC, COALESCE(NULLIF(note_date,''), substr(created_at,1,10)) DESC, id DESC"
    rows = db().execute(sql, params).fetchall()
    return render_template("notes.html", rows=rows, kind=kind, q=qtext, kinds=NOTE_KINDS)


@app.route("/notes/new", methods=["GET", "POST"])
@app.route("/notes/<int:nid>/edit", methods=["GET", "POST"])
@login_required
def note_edit(nid=None):
    row = None
    if nid:
        row = db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone() or abort(404)
    if request.method == "POST":
        f = request.form
        data = {"kind": f.get("kind", "note") if f.get("kind") in NOTE_KINDS else "note",
                "title": f.get("title", "").strip() or "Untitled",
                "note_date": (parse_date(f.get("note_date")) or today()).isoformat(),
                "attendees": f.get("attendees", "").strip(), "tags": f.get("tags", "").strip(),
                "body": f.get("body", ""), "pinned": 1 if f.get("pinned") else 0, "t": now().isoformat(),
                "tldr": "\n".join(ln.strip() for ln in f.get("tldr", "").splitlines() if ln.strip())}
        if nid:
            rename_links(row["title"], data["title"])
            db().execute("UPDATE notes SET kind=:kind, title=:title, note_date=:note_date, attendees=:attendees, "
                         "tags=:tags, body=:body, pinned=:pinned, tldr=:tldr, updated_at=:t WHERE id=:id", {**data, "id": nid})
        else:
            nid = db().execute("INSERT INTO notes(kind, title, note_date, attendees, tags, body, pinned, tldr, created_at, updated_at) "
                               "VALUES (:kind,:title,:note_date,:attendees,:tags,:body,:pinned,:tldr,:t,:t)", data).lastrowid
        db().commit()
        flash("Saved.")
        return redirect(url_for("note_view", nid=nid))
    kind = request.args.get("kind", "note")
    template_body = ""
    if not row and kind == "meeting":
        template_body = "## Agenda\n\n- \n\n## Notes\n\n- \n\n## Decisions\n\n- \n\n## Actions\n\n- [ ] \n"
    return render_template("note_edit.html", n=row, kind=kind, template_body=template_body, kinds=NOTE_KINDS,
                           new_title=request.args.get("title", "").strip())


@app.route("/notes/<int:nid>")
@login_required
def note_view(nid):
    row = db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone() or abort(404)
    attendees = []
    for name in (row["attendees"] or "").split(","):
        if name.strip():
            hit = link_targets().get(name.strip().lower())
            attendees.append((name.strip(), target_url(hit[0], hit[1]) if hit and hit[0] == "contact" else None))
    event = db().execute("SELECT * FROM events WHERE note_id=? ORDER BY start LIMIT 1", (nid,)).fetchone()
    event_options = []
    if not event and row["note_date"]:
        event_options = db().execute("SELECT * FROM events WHERE cancelled=0 AND note_id IS NULL AND substr(start,1,10)=? "
                                     "ORDER BY start", (row["note_date"],)).fetchall()
    sections = note_sections(row["body"])
    tldr, tldr_auto = note_tldr(row)
    words = len(re.findall(r"\w+", row["body"] or ""))
    return render_template("note_view.html", tldr=tldr, tldr_auto=tldr_auto, words=words, n=row, kinds=NOTE_KINDS, attendees=attendees, event=event,
                           event_options=event_options, sections=sections, colours=STICKY_COLOURS,
                           board_count=sum(len(c["items"]) for c in sections),
                           boards_from=db().execute("SELECT id, title FROM boards WHERE note_id=? ORDER BY id", (nid,)).fetchall(),
                           mentions=backlinks(row["title"], exclude=("note", nid)))


@app.route("/notes/<int:nid>/pin", methods=["POST"])
@login_required
def note_pin(nid):
    row = db().execute("SELECT pinned FROM notes WHERE id=?", (nid,)).fetchone() or abort(404)
    db().execute("UPDATE notes SET pinned=?, updated_at=? WHERE id=?", (0 if row["pinned"] else 1, now().isoformat(), nid))
    db().commit()
    nxt = request.form.get("next", "")
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = url_for("note_view", nid=nid)
    return redirect(nxt)


@app.route("/notes/<int:nid>/delete", methods=["POST"])
@login_required
def note_delete(nid):
    db().execute("DELETE FROM notes WHERE id=?", (nid,))
    db().commit()
    flash("Note deleted.")
    return redirect(url_for("notes"))


@app.route("/notes/<int:nid>/actions-to-tasks", methods=["POST"])
@login_required
def note_actions(nid):
    row = db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone() or abort(404)
    count = 0
    for line in (row["body"] or "").splitlines():
        line = line.strip()
        if line.startswith("- [ ] ") and line[6:].strip():
            db().execute("INSERT INTO tasks(title, status, priority, notes, created_at) VALUES (?,?,?,?,?)",
                         (line[6:].strip(), "todo", "normal", f"From: {row['title']}", now().isoformat()))
            count += 1
    db().commit()
    flash(f"Added {count} task{'s' if count != 1 else ''} from unchecked actions." if count else "No unchecked actions (- [ ] ...) found.")
    return redirect(url_for("note_view", nid=nid))


# ---------------------------------------------------------------- simple lists: contacts, links

LIST_TYPES = {
    "contacts": {"table": "contacts", "label": "Contacts", "single": "contact",
                 "fields": [("name", "Name", "text", True), ("role", "Role", "text", False),
                            ("company", "Company", "text", False), ("email", "Email", "email", False),
                            ("phone", "Phone", "tel", False), ("notes", "Notes", "textarea", False)],
                 "order": "company, name"},
    "links": {"table": "links", "label": "Links", "single": "link",
              "fields": [("title", "Title", "text", True), ("url", "URL", "url", True),
                         ("category", "Category", "text", False), ("notes", "Notes", "textarea", False)],
              "order": "COALESCE(category, ''), title"},
}


@app.route("/<any(contacts, links):kind>")
@login_required
def simple_list(kind):
    cfg = LIST_TYPES[kind]
    qtext = request.args.get("q", "").strip()
    sql = f"SELECT * FROM {cfg['table']}"
    params = []
    if qtext:
        cols = [f[0] for f in cfg["fields"]]
        sql += " WHERE " + " OR ".join(f"{c} LIKE ?" for c in cols)
        params = [f"%{qtext}%"] * len(cols)
    rows = db().execute(sql + f" ORDER BY {cfg['order']}", params).fetchall()
    edit_id = request.args.get("edit", type=int)
    edit_row = None
    if edit_id:
        edit_row = db().execute(f"SELECT * FROM {cfg['table']} WHERE id=?", (edit_id,)).fetchone()
    cats = sorted({r["category"] for r in rows if "category" in r.keys() and r["category"]}) if kind == "links" else []
    return render_template(f"{kind}.html", rows=rows, cfg=cfg, kind=kind, q=qtext, edit=edit_row, cats=cats)


@app.route("/<any(contacts, links):kind>/save", methods=["POST"])
@login_required
def simple_save(kind):
    cfg = LIST_TYPES[kind]
    cols = [f[0] for f in cfg["fields"]]
    vals = {c: request.form.get(c, "").strip() for c in cols}
    if kind == "links" and vals["url"] and not re.match(r"https?://", vals["url"], re.I):
        vals["url"] = "https://" + vals["url"].split("://", 1)[-1]
    if not all(vals[f[0]] for f in cfg["fields"] if f[3]):
        flash("Fill in the required fields.", "error")
        return redirect(url_for("simple_list", kind=kind))
    rid = request.form.get("id", type=int)
    if rid and kind == "contacts":
        prev = db().execute("SELECT name FROM contacts WHERE id=?", (rid,)).fetchone()
        if prev:
            rename_links(prev["name"], vals["name"])
    if rid:
        db().execute(f"UPDATE {cfg['table']} SET " + ", ".join(f"{c}=:{c}" for c in cols) + " WHERE id=:id",
                     {**vals, "id": rid})
    else:
        db().execute(f"INSERT INTO {cfg['table']}({', '.join(cols)}, created_at) VALUES ("
                     + ", ".join(f":{c}" for c in cols) + ", :t)", {**vals, "t": now().isoformat()})
    db().commit()
    flash("Saved.")
    return redirect(url_for("simple_list", kind=kind))


@app.route("/<any(contacts, links):kind>/<int:rid>/delete", methods=["POST"])
@login_required
def simple_delete(kind, rid):
    db().execute(f"DELETE FROM {LIST_TYPES[kind]['table']} WHERE id=?", (rid,))
    db().commit()
    flash("Deleted.")
    return redirect(url_for("simple_list", kind=kind))


@app.route("/contacts/<int:cid>")
@login_required
def contact_view(cid):
    c = db().execute("SELECT * FROM contacts WHERE id=?", (cid,)).fetchone() or abort(404)
    meetings = [r for r in db().execute("SELECT id, title, note_date, attendees FROM notes WHERE attendees LIKE ? "
                                        "ORDER BY note_date DESC", (f"%{c['name']}%",))
                if c["name"].lower() in [a.strip().lower() for a in (r["attendees"] or "").split(",")]]
    return render_template("contact_view.html", c=c, mentions=backlinks(c["name"], exclude=("contact", cid)),
                           meetings=meetings)


@app.route("/contacts.vcf")
@login_required
def contacts_vcf():
    out = []
    for r in db().execute("SELECT * FROM contacts ORDER BY name"):
        out += ["BEGIN:VCARD", "VERSION:3.0", f"FN:{r['name']}"]
        if r["company"]:
            out.append(f"ORG:{r['company']}")
        if r["role"]:
            out.append(f"TITLE:{r['role']}")
        if r["email"]:
            out.append(f"EMAIL;TYPE=WORK:{r['email']}")
        if r["phone"]:
            out.append(f"TEL;TYPE=WORK:{r['phone']}")
        if r["notes"]:
            out.append("NOTE:" + r["notes"].replace("\n", "\\n"))
        out.append("END:VCARD")
    return Response("\r\n".join(out) + "\r\n", mimetype="text/vcard",
                    headers={"Content-Disposition": 'attachment; filename="contacts.vcf"'})


# ---------------------------------------------------------------- files

@app.route("/files", methods=["GET", "POST"])
@login_required
def files():
    if request.method == "POST":
        uploaded = request.files.getlist("files")
        count = 0
        for f in uploaded:
            if not f or not f.filename:
                continue
            stored = f"{uuid.uuid4().hex[:12]}_{secure_filename(f.filename) or 'file'}"
            path = os.path.join(UPLOAD_DIR, stored)
            f.save(path)
            db().execute("INSERT INTO files(stored_name, original_name, size, category, notes, uploaded_at) VALUES (?,?,?,?,?,?)",
                         (stored, f.filename, os.path.getsize(path), request.form.get("category", "").strip(),
                          request.form.get("notes", "").strip(), now().isoformat()))
            count += 1
        db().commit()
        flash(f"Uploaded {count} file{'s' if count != 1 else ''}." if count else "Choose at least one file.",
              None if count else "error")
        return redirect(url_for("files"))
    qtext = request.args.get("q", "").strip()
    sql, params = "SELECT * FROM files", []
    if qtext:
        sql += " WHERE original_name LIKE ? OR category LIKE ? OR notes LIKE ?"
        params = [f"%{qtext}%"] * 3
    rows = db().execute(sql + " ORDER BY uploaded_at DESC", params).fetchall()
    cats = sorted({r["category"] for r in db().execute("SELECT DISTINCT category FROM files") if r["category"]})
    return render_template("files.html", rows=rows, q=qtext, cats=cats)


@app.route("/files/<int:fid>")
@login_required
def file_download(fid):
    r = db().execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone() or abort(404)
    inline = request.args.get("view") == "1"
    return send_from_directory(UPLOAD_DIR, r["stored_name"], download_name=r["original_name"],
                               as_attachment=not inline)


@app.route("/files/<int:fid>/delete", methods=["POST"])
@login_required
def file_delete(fid):
    r = db().execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone() or abort(404)
    try:
        os.remove(os.path.join(UPLOAD_DIR, r["stored_name"]))
    except FileNotFoundError:
        pass
    db().execute("DELETE FROM files WHERE id=?", (fid,))
    db().commit()
    flash("File deleted.")
    return redirect(url_for("files"))


# ---------------------------------------------------------------- tasks

@app.route("/tasks")
@login_required
def tasks():
    show_done = request.args.get("done") == "1"
    rows = db().execute("SELECT * FROM tasks ORDER BY "
                        "CASE WHEN due_date IS NULL OR due_date='' THEN 1 ELSE 0 END, due_date, "
                        "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id").fetchall()
    cols = {"backlog": [], "todo": [], "doing": [], "done": [], "recurring": []}
    for r in rows:
        # Repeating tasks that are live (to do or in progress) sit in their own Recurring column.
        # A paused one stays in the Backlog; one past its end date lands in Done.
        key = "recurring" if r["repeat"] and r["status"] in ("todo", "doing") else r["status"]
        cols.setdefault(key, []).append(r)
    cols["done"] = sorted(cols["done"], key=lambda r: r["completed_at"] or "", reverse=True)
    if not show_done:
        cols["done"] = cols["done"][:10]
    edit_id = request.args.get("edit", type=int)
    edit = db().execute("SELECT * FROM tasks WHERE id=?", (edit_id,)).fetchone() if edit_id else None
    mentions = backlinks(edit["title"], exclude=("task", edit["id"])) if edit else []
    show_form = bool(edit) or request.args.get("new") == "1"
    return render_template("tasks.html", cols=cols, edit=edit, show_done=show_done, show_form=show_form, today=today().isoformat(), repeats=REPEATS,
                           mentions=mentions, step_counts=step_counts(), steps=task_steps(edit["id"]) if edit else [],
                           focus_id=settings().get("focus_task_id", ""), lanes=TASK_LANES, board_lanes=BOARD_LANES)


TASK_STATUSES = ("backlog", "todo", "doing", "done")
TASK_LANES = [("backlog", "Backlog"), ("todo", "To do"), ("doing", "In progress"), ("done", "Done")]
# The Tasks board also shows a Recurring column. It's a view of repeating tasks, not a status.
BOARD_LANES = [("backlog", "Backlog"), ("todo", "To do"), ("doing", "In progress"), ("recurring", "Recurring"), ("done", "Done")]
REPEATS = {"": "Doesn't repeat", "daily": "Every weekday", "weekly": "Every week", "fortnightly": "Every 2 weeks",
           "monthly": "Every month"}


def next_due(due, repeat, holidays=()):
    """Next occurrence after `due` (a date). Weekdays skip weekends and public holidays."""
    if repeat == "daily":
        d = due + timedelta(days=1)
        while d.weekday() >= 5 or d in holidays:
            d += timedelta(days=1)
        return d
    if repeat == "weekly":
        return due + timedelta(days=7)
    if repeat == "fortnightly":
        return due + timedelta(days=14)
    if repeat == "monthly":
        y, m = (due.year + 1, 1) if due.month == 12 else (due.year, due.month + 1)
        for day in (due.day, 30, 29, 28):
            try:
                return date(y, m, day)
            except ValueError:
                continue
    return None


@app.template_filter("repeat_label")
def repeat_label(t):
    if not t["repeat"]:
        return ""
    label = REPEATS.get(t["repeat"], "Repeats")
    if t["repeat"] in ("weekly", "fortnightly") and t["due_date"]:
        d = parse_date(t["due_date"])
        label = f"{label} on {d.strftime('%A')}" if d else label
    if t["repeat_until"]:
        label += f" until {au_date(t['repeat_until'])}"
    return label


@app.route("/tasks/save", methods=["POST"])
@login_required
def task_save():
    f = request.form
    title = f.get("title", "").strip()
    if not title:
        flash("Give the task a title.", "error")
        return redirect(url_for("tasks"))
    due = parse_date(f.get("due_date"))
    repeat = f.get("repeat", "") if f.get("repeat", "") in REPEATS else ""
    until = parse_date(f.get("repeat_until")) if repeat else None
    if repeat and not due:
        due = today()
    data = {"title": title, "priority": f.get("priority", "normal"), "due": due.isoformat() if due else "",
            "notes": f.get("notes", "").strip(), "repeat": repeat, "until": until.isoformat() if until else ""}
    tid = f.get("id", type=int)
    status = f.get("status") if f.get("status") in TASK_STATUSES else None
    if tid:
        prev = db().execute("SELECT title, status FROM tasks WHERE id=?", (tid,)).fetchone()
        if prev and status and status != prev["status"]:
            db().execute("UPDATE tasks SET status=?, completed_at=? WHERE id=?",
                         (status, now().isoformat() if status == "done" else None, tid))
        if prev:
            rename_links(prev["title"], title)
        db().execute("UPDATE tasks SET title=:title, priority=:priority, due_date=:due, notes=:notes, repeat=:repeat, "
                     "repeat_until=:until WHERE id=:id", {**data, "id": tid})
    else:
        db().execute("INSERT INTO tasks(title, status, priority, due_date, notes, repeat, repeat_until, created_at) "
                     "VALUES (:title,:status,:priority,:due,:notes,:repeat,:until,:t)",
                     {**data, "status": status if status in ("backlog", "todo", "doing") else "todo", "t": now().isoformat()})
    db().commit()
    lane = "backlog" if status == "backlog" else "recurring" if repeat and status in (None, "todo", "doing") else ""
    return redirect(url_for("tasks") + (f"#lane-{lane}" if lane else ""))


@app.route("/tasks/<int:tid>/status", methods=["POST"])
@login_required
def task_status(tid):
    status = request.form.get("status")
    t = db().execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if t and status == "done" and t["repeat"]:
        due = parse_date(t["due_date"]) or today()
        nxt = next_due(due, t["repeat"], public_holidays())
        until = parse_date(t["repeat_until"])
        stamp = now().isoformat()
        if nxt and (not until or nxt <= until):
            db().execute("UPDATE tasks SET status='todo', due_date=?, last_done=? WHERE id=?", (nxt.isoformat(), stamp, tid))
            db().commit()
            flash(f"Done for {au_date(due.isoformat())}. Next one is due {au_date(nxt.isoformat())}.")
            if request.headers.get("X-Requested-With") == "fetch":
                return {"ok": True, "status": "todo", "rolled": True, "due_date": nxt.isoformat()}
            return redirect(request.referrer or url_for("tasks"))
        db().execute("UPDATE tasks SET last_done=? WHERE id=?", (stamp, tid))
    if status in TASK_STATUSES:
        db().execute("UPDATE tasks SET status=?, completed_at=? WHERE id=?",
                     (status, now().isoformat() if status == "done" else None, tid))
        db().commit()
    if request.headers.get("X-Requested-With") == "fetch":
        if not t or status not in TASK_STATUSES:
            return {"ok": False}, 400
        return {"ok": True, "status": status, "rolled": False}
    return redirect(request.referrer or url_for("tasks"))


@app.route("/tasks/<int:tid>/delete", methods=["POST"])
@login_required
def task_delete(tid):
    db().execute("DELETE FROM tasks WHERE id=?", (tid,))
    db().commit()
    flash("Task deleted.")
    return redirect(url_for("tasks"))


# ---------------------------------------------------------------- search

@app.route("/search")
@login_required
def search():
    qtext = request.args.get("q", "").strip()
    if re.fullmatch(r"#[A-Za-z][\w/-]*", qtext):
        return redirect(url_for("tag_view", tag=qtext[1:].lower()))
    results = {}
    if qtext:
        like = f"%{qtext}%"
        q = db().execute
        results = {
            "Notes": [(target_url("note", r["id"]), r["title"], NOTE_KINDS.get(r["kind"], ""))
                      for r in q("SELECT * FROM notes WHERE title LIKE ? OR body LIKE ? OR tags LIKE ? OR attendees LIKE ? "
                                 "ORDER BY note_date DESC LIMIT 25", [like] * 4)],
            "Meetings": [(url_for("meeting_view", eid=r["id"]), r["title"], f"{day_label(r['start'])}"
                          + ("" if r["all_day"] else f", {clock(r['start'])}"))
                         for r in q("SELECT * FROM events WHERE title LIKE ? OR location LIKE ? ORDER BY start DESC LIMIT 25", [like] * 2)],
            "Boards": [(url_for("board_view", bid=r["id"]), r["title"], "Board")
                       for r in q("SELECT DISTINCT b.id, b.title FROM boards b LEFT JOIN stickies s ON s.board_id=b.id "
                                  "WHERE b.title LIKE ? OR s.body LIKE ? LIMIT 25", [like] * 2)],
            "Admin": [(target_url("account", r["id"]), r["system"], ACCOUNT_STATUSES.get(r["status"], ""))
                      for r in q("SELECT * FROM accounts WHERE system LIKE ? OR sign_in LIKE ? OR notes LIKE ? OR url LIKE ? "
                                 "LIMIT 25", [like] * 4)],
            "Tags": [(url_for("tag_view", tag=t), "#" + t, f"{len(v)} item{'s' if len(v) != 1 else ''}")
                     for t, v in sorted(tag_index().items()) if qtext.lower().lstrip("#") in t][:25],
            "Tasks": [(target_url("task", r["id"]), r["title"], r["status"])
                      for r in q("SELECT * FROM tasks WHERE title LIKE ? OR notes LIKE ? LIMIT 25", [like] * 2)],
            "Contacts": [(url_for("contact_view", cid=r["id"]), r["name"],
                          " · ".join(p for p in (r["role"], r["company"]) if p))
                         for r in q("SELECT * FROM contacts WHERE name LIKE ? OR role LIKE ? OR company LIKE ? "
                                    "OR email LIKE ? OR notes LIKE ? LIMIT 25", [like] * 5)],
            "Links": [(r["url"], r["title"], r["category"] or "")
                      for r in q("SELECT * FROM links WHERE title LIKE ? OR url LIKE ? OR notes LIKE ? OR category LIKE ? LIMIT 25", [like] * 4)],
            "Files": [(url_for("file_download", fid=r["id"]), r["original_name"], r["category"] or "")
                      for r in q("SELECT * FROM files WHERE original_name LIKE ? OR notes LIKE ? OR category LIKE ? LIMIT 25", [like] * 3)],
            "Time entries": [(url_for("time_edit", eid=r["id"]), r["description"] or r["activity"] or "Entry",
                              f"{au_date(r['entry_date'])} · {hm(r['hours'])}")
                             for r in q("SELECT * FROM time_entries WHERE description LIKE ? OR activity LIKE ? "
                                        "ORDER BY entry_date DESC LIMIT 25", [like] * 2)],
        }
    return render_template("search.html", q=qtext, results=results)


# ---------------------------------------------------------------- settings & backup

SETTINGS_GROUPS = [
    ("contract", "Contract and pay", "Agency, client, dates, rate and super", [
        ("Contract", [("agency_name", "Agency (who pays you)"), ("client_name", "End client"),
                      ("project_name", "Project or role"), ("contract_start", "Contract start"),
                      ("contract_end", "Contract end")]),
        ("Pay", [("hourly_rate", "Hourly rate (AUD)"), ("rate_includes_super", "Rate includes super?"),
                 ("super_rate", "Super rate (%)"), ("pay_frequency", "Pay frequency"),
                 ("pay_period_start", "First day of a pay period")])]),
    ("timesheets", "Timesheets and time", "Approver, due day, timer and activities", [
        ("Timesheets", [("your_name", "Your name"), ("employee_id", "Employee or contractor ID"),
                        ("approver_name", "Timesheet approver"), ("timesheet_due_day", "Timesheet due day"),
                        ("timesheet_due", "Due details (shown on reminders)")]),
        ("Time", [("rounding_minutes", "Timer rounding (minutes)"), ("week_target_hours", "Weekly target hours"),
                  ("activities", "Activities (one per line)")])]),
    ("reminders", "Reminders", "Tracker reminder and gentle nudges before meetings", [
        ("Deliverable tracker", [("tracker_day", "Tracker update day"), ("tracker_time", "Due by"),
              ("tracker_url", "Link to the tracker (optional)")]),
        ("Gentle nudges", [("nudges_on", "Nudges"), ("nudge_meeting_minutes", "Minutes before a meeting"),
                           ("nudge_tracker_times", "Tracker nudges on the day (times, comma separated)")])]),
    ("tax", "Tax and holidays", "Tax-free threshold and public holidays", [
        ("", [("claims_tax_free_threshold", "Claiming the tax-free threshold from this job?"),
              ("public_holidays", "Public holidays (one per line)")])]),
    ("listen", "Listen", "Address your phone uses for the private podcast feed", [
        ("", [("podcast_base_url", "Hub address for the podcast feed")])]),
]
TEXTAREAS = {"activities", "public_holidays"}
SELECTS = {"nudges_on": [("1", "On"), ("0", "Off")],
           "tracker_day": [("thu", "Thursday"), ("mon", "Monday"), ("tue", "Tuesday"), ("wed", "Wednesday"),
                           ("fri", "Friday"), ("off", "Off")],
           "pay_frequency": [("weekly", "Weekly"), ("fortnightly", "Fortnightly"), ("monthly", "Monthly")],
           "timesheet_due_day": [("fri", "Friday of the same week"), ("mon", "Monday after the week")],
           "claims_tax_free_threshold": [("1", "Yes (most people with one job)"), ("0", "No (e.g. you have another main job)")],
           "rate_includes_super": [("0", "No, super is paid on top"), ("1", "Yes, super comes out of the rate")]}


# ---------------------------------------------------------------- starter content

# Personal starter content is never baked into the image. It's read from the data
# folder (drop starter.json into appdata) or uploaded on the Settings page.
STARTER_PATH = os.path.join(DATA_DIR, "starter.json")


def tldr_text(v):
    if isinstance(v, list):
        v = "\n".join(str(x) for x in v)
    return "\n".join(ln.strip().lstrip("-*• ").strip() for ln in (v or "").splitlines() if ln.strip())


def import_starter(conn, overwrite_settings, data=None, update_notes=False):
    """Load starter content: settings, notes, contacts, links, tasks. Skips items that already exist."""
    if data is None:
        if not os.path.exists(STARTER_PATH):
            return None
        with open(STARTER_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("Starter file must be a JSON object")
    update_notes = update_notes or bool(data.get("update_existing"))
    stamp = now().isoformat()
    counts = {"notes": 0, "contacts": 0, "links": 0, "tasks": 0, "updated": 0, "matched": 0}
    for k, v in data.get("settings", {}).items():
        cur = conn.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
        if overwrite_settings or cur is None or cur[0] in ("", DEFAULT_SETTINGS.get(k)):
            conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
    for n in data.get("notes", []):
        if conn.execute("SELECT 1 FROM notes WHERE title=?", (n["title"],)).fetchone():
            if update_notes:
                conn.execute("UPDATE notes SET body=?, updated_at=? WHERE title=?", (n.get("body", ""), stamp, n["title"]))
                counts["updated"] += 1
            if "tldr" in n:
                conn.execute("UPDATE notes SET tldr=? WHERE title=?", (tldr_text(n["tldr"]), n["title"]))
            continue
        conn.execute("INSERT INTO notes(kind, title, note_date, attendees, tags, body, pinned, tldr, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (n.get("kind", "doc"), n["title"], n.get("note_date", today().isoformat()), n.get("attendees", ""),
                      n.get("tags", ""), n.get("body", ""), 1 if n.get("pinned") else 0, tldr_text(n.get("tldr")), stamp, stamp))
        counts["notes"] += 1
    for n in data.get("notes", []):
        m = n.get("calendar_match")
        if not isinstance(m, dict) or not m.get("date"):
            continue
        row = conn.execute("SELECT id FROM notes WHERE title=?", (n["title"],)).fetchone()
        if row and not conn.execute("SELECT 1 FROM events WHERE note_id=?", (row[0],)).fetchone():
            if match_note_to_event(conn, row[0], m["date"], m.get("time")):
                counts["matched"] += 1
    for c in data.get("contacts", []):
        if conn.execute("SELECT 1 FROM contacts WHERE name=?", (c["name"],)).fetchone():
            if update_notes and c.get("notes"):
                conn.execute("UPDATE contacts SET notes=? WHERE name=?", (c["notes"], c["name"]))
                counts["updated"] += 1
            continue
        conn.execute("INSERT INTO contacts(name, role, company, email, phone, notes, created_at) VALUES (?,?,?,?,?,?,?)",
                     (c["name"], c.get("role", ""), c.get("company", ""), c.get("email", ""), c.get("phone", ""),
                      c.get("notes", ""), stamp))
        counts["contacts"] += 1
    for a in data.get("accounts", []):
        if not a.get("system") or looks_secret(a.get("sign_in"), a.get("notes"), a.get("contact")):
            continue
        status = a.get("status") if a.get("status") in ACCOUNT_STATUSES else "pending"
        if conn.execute("SELECT 1 FROM accounts WHERE system=?", (a["system"],)).fetchone():
            if update_notes:
                conn.execute("UPDATE accounts SET status=?, sign_in=?, url=?, valid_until=?, contact=?, notes=?, updated_at=? "
                             "WHERE system=?", (status, a.get("sign_in", ""), a.get("url", ""), a.get("valid_until", ""),
                                                a.get("contact", ""), a.get("notes", ""), stamp, a["system"]))
                counts["updated"] += 1
            continue
        conn.execute("INSERT INTO accounts(system, status, sign_in, url, valid_until, contact, notes, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (a["system"], status, a.get("sign_in", ""), a.get("url", ""),
                                                   a.get("valid_until", ""), a.get("contact", ""), a.get("notes", ""), stamp, stamp))
        counts["accounts"] = counts.get("accounts", 0) + 1
    for m in data.get("messages", []):
        body = (m.get("body") or "").strip()
        if not body or looks_secret(body):
            continue
        if conn.execute("SELECT 1 FROM messages WHERE body=?", (body,)).fetchone():
            continue
        conn.execute("INSERT INTO messages(body, sender, received, url, pinned, created_at) VALUES (?,?,?,?,?,?)",
                     (body, m.get("sender", ""), m.get("date", "") or m.get("received", ""), safe_url(m.get("url", "")),
                      0 if m.get("pinned") is False else 1, stamp))
        counts["messages"] = counts.get("messages", 0) + 1
    for b in data.get("boards", []):
        title = (b.get("title") or "").strip()
        if not title or conn.execute("SELECT 1 FROM boards WHERE lower(title)=lower(?)", (title,)).fetchone():
            continue
        items = list(b.get("stickies", [])) + layout_columns([
            {"title": c.get("title", ""), "color": c.get("color"), "items": [str(i) for i in c.get("items", [])]}
            for c in b.get("columns", [])])
        note = conn.execute("SELECT id FROM notes WHERE lower(title)=lower(?)", (b.get("note") or "",)).fetchone()
        insert_board(conn, title, items, note_id=note[0] if note else None)
        counts["boards"] = counts.get("boards", 0) + 1
    for l in data.get("links", []):
        if conn.execute("SELECT 1 FROM links WHERE url=?", (l["url"],)).fetchone():
            continue
        conn.execute("INSERT INTO links(title, url, category, notes, created_at) VALUES (?,?,?,?,?)",
                     (l["title"], l["url"], l.get("category", ""), l.get("notes", ""), stamp))
        counts["links"] += 1
    for t in data.get("tasks", []):
        row = conn.execute("SELECT id FROM tasks WHERE title=?", (t["title"],)).fetchone()
        if row:
            if update_notes and t.get("notes"):
                conn.execute("UPDATE tasks SET notes=? WHERE title=?", (t["notes"], t["title"]))
                counts["updated"] += 1
            if t.get("steps") and not conn.execute("SELECT 1 FROM task_steps WHERE task_id=?", (row[0],)).fetchone():
                add_steps(conn, row[0], [str(x) for x in t["steps"]])
            continue
        conn.execute("INSERT INTO tasks(title, status, priority, due_date, notes, repeat, repeat_until, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?)",
                     (t["title"], t.get("status", "todo"), t.get("priority", "normal"), t.get("due_date", ""),
                      t.get("notes", ""), t.get("repeat", "") if t.get("repeat", "") in REPEATS else "",
                      t.get("repeat_until", ""), stamp))
        if t.get("steps"):
            add_steps(conn, conn.execute("SELECT last_insert_rowid()").fetchone()[0], [str(x) for x in t["steps"]])
        counts["tasks"] += 1
    # Audio briefings: {"briefings": [{"file": "01-x.mp3", "title": ..., "description": ..., "published": "YYYY-MM-DD",
    #   "duration": seconds, "series": ..., "sort": 1, "note": "Note title with the script"}]}
    for b in data.get("briefings", []):
        name = safe_audio_name(b.get("file", ""))
        if not name or not b.get("title"):
            continue
        vals = (b["title"], b.get("description", ""), b.get("published", today().isoformat()), int(b.get("duration") or 0),
                b.get("series", ""), int(b.get("sort") or 0), b.get("note", ""))
        if conn.execute("SELECT 1 FROM briefings WHERE file=?", (name,)).fetchone():
            if update_notes:
                conn.execute("UPDATE briefings SET title=?, description=?, published=?, duration=?, series=?, sort=?, note_title=? "
                             "WHERE file=?", vals + (name,))
                counts["updated"] += 1
            continue
        conn.execute("INSERT INTO briefings(title, description, published, duration, series, sort, note_title, file, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", vals + (name, stamp))
        counts["briefings"] = counts.get("briefings", 0) + 1
    # Mark existing tasks done: {"complete_tasks": ["Title", ...]}
    for title in data.get("complete_tasks", []):
        if conn.execute("UPDATE tasks SET status='done', completed_at=? WHERE title=? AND status != 'done'", (stamp, title)).rowcount:
            counts["updated"] += 1
    # Move existing tasks between lanes: {"move_tasks": [{"title": "Title", "status": "backlog"}]}.
    # Done tasks are left alone, so a ticked task never comes back.
    for mv in data.get("move_tasks", []):
        status = mv.get("status") if isinstance(mv, dict) else None
        if status in ("backlog", "todo", "doing") and mv.get("title"):
            if conn.execute("UPDATE tasks SET status=? WHERE title=? AND status NOT IN ('done', ?)",
                            (status, mv["title"], status)).rowcount:
                counts["moved"] = counts.get("moved", 0) + 1
    # Swap old tasks for a new one: {"replace_tasks": [{"old": ["Title A", ...], "new": "Title B"}]}.
    # Old tasks that aren't done are deleted, and [[links]] to them now point to the new task.
    for rep in data.get("replace_tasks", []):
        new = (rep.get("new") or "").strip()
        for old in rep.get("old", []):
            row = conn.execute("SELECT id, status FROM tasks WHERE title=?", (old,)).fetchone()
            if not row:
                continue
            if new:
                pat = re.compile(r"\[\[" + re.escape(old) + r"(?=(?:#[^\]|]*)?(?:\|[^\]]*)?\]\])", re.I)
                for table, col in (("notes", "body"), ("tasks", "notes"), ("contacts", "notes")):
                    for r in conn.execute(f"SELECT id, {col} FROM {table} WHERE {col} LIKE ?", (f"%[[{old}%",)).fetchall():
                        conn.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (pat.sub("[[" + new, r[1]), r[0]))
            if row[1] != "done":
                conn.execute("DELETE FROM tasks WHERE id=?", (row[0],))
                counts["removed"] = counts.get("removed", 0) + 1
    # Small text fixes in existing notes: {"replace_text": [{"note": "Title", "find": "old", "replace": "new"}]}
    for fix in data.get("replace_text", []):
        row = conn.execute("SELECT id, body FROM notes WHERE title=?", (fix.get("note", ""),)).fetchone()
        if row and fix.get("find") and fix["find"] in (row[1] or ""):
            conn.execute("UPDATE notes SET body=?, updated_at=? WHERE id=?",
                         (row[1].replace(fix["find"], fix.get("replace", "")), stamp, row[0]))
            counts["updated"] += 1
    conn.execute("INSERT INTO settings(key, value) VALUES('starter_imported', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (stamp,))
    conn.commit()
    return counts


@app.route("/settings/import-starter", methods=["POST"])
@login_required
def starter_import_route():
    upload = request.files.get("starter")
    data = None
    if upload and upload.filename:
        try:
            data = json.load(upload.stream)
        except (ValueError, UnicodeDecodeError):
            flash("That file isn't valid starter JSON.", "error")
            return redirect(url_for("settings_page") + "#starter")
    try:
        counts = import_starter(db(), overwrite_settings=False, data=data,
                                update_notes=bool(request.form.get("update_notes")))
    except (ValueError, KeyError, TypeError):
        flash("That file isn't in the starter format.", "error")
        return redirect(url_for("settings_page") + "#starter")
    g.pop("settings", None)
    if counts is None:
        flash("Choose a starter file to import.", "error")
    else:
        msg = "Imported {notes} notes, {contacts} contacts, {links} links and {tasks} tasks.".format(**counts)
        if counts["matched"]:
            msg += f" Linked {counts['matched']} note{'s' if counts['matched'] != 1 else ''} to calendar meetings."
        if counts["updated"]:
            msg += f" Updated {counts['updated']} existing item{'s' if counts['updated'] != 1 else ''}."
        if counts.get("accounts"):
            msg += f" Added {counts['accounts']} to Admin."
        if counts.get("removed"):
            msg += f" Replaced {counts['removed']} old task{'s' if counts['removed'] != 1 else ''}."
        if counts.get("moved"):
            msg += f" Moved {counts['moved']} task{'s' if counts['moved'] != 1 else ''}."
        flash(msg)
    return redirect(url_for("settings_page") + "#starter")


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings_page():
    if request.method == "POST":
        for *_head, subgroups in SETTINGS_GROUPS:
            for _sub, fields in subgroups:
                for key, _label in fields:
                    if key not in request.form:
                        continue
                    set_setting(key, request.form.get(key, "").strip())
        db().commit()
        flash("Settings saved.")
        return redirect(url_for("settings_page"))
    s_ = settings()
    return render_template("settings.html", groups=SETTINGS_GROUPS, textareas=TEXTAREAS, selects=SELECTS,
                           ics_masked=mask_url(s_.get("ics_url", "")), ics_last_sync=s_.get("ics_last_sync", ""),
                           ics_last_status=s_.get("ics_last_status", ""), ics_last_ok=s_.get("ics_last_ok") == "1",
                           starter_in_data=os.path.exists(STARTER_PATH), api_enabled=bool(API_TOKEN),
                           inbox_on=inbox.enabled(), inbox_repo=inbox.REPO, inbox_path=inbox.PATH, inbox_branch=inbox.BRANCH,
                           inbox_token=bool(inbox.TOKEN), inbox_files=inbox_recent() if inbox.enabled() else [],
                           mobile_on=bool(s_.get("mobile_token")), mobile_qr=mobile_qr_svg() if s_.get("mobile_token") else "",
                           mobile_link=mobile_pair_link() if s_.get("mobile_token") else "", mobile_url=mobile_base())


@app.route("/backup.zip")
@login_required
def backup():
    buf = io.BytesIO()
    snap = os.path.join(DATA_DIR, ".backup.db")
    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(snap)
    src.backup(dst)
    src.close()
    dst.close()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(snap, "hub.db")
        for name in os.listdir(UPLOAD_DIR):
            z.write(os.path.join(UPLOAD_DIR, name), f"uploads/{name}")
        for name in os.listdir(AUDIO_DIR):
            if not name.startswith("."):
                z.write(os.path.join(AUDIO_DIR, name), f"audio/{name}")
    os.remove(snap)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name=f"contract-hub-backup-{today().strftime('%Y%m%d')}.zip")


# ---------------------------------------------------------------- calendar

@app.template_filter("clock")
def clock(value):
    """'2026-12-09T09:30' -> '9:30am'"""
    try:
        d = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return ""
    return d.strftime("%-I:%M%p").lower().replace(":00", "")


@app.template_filter("minutes")
def minutes_filter(value):
    """'2026-12-09T09:30' -> minutes since the epoch-ish (for durations)."""
    try:
        d = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return 0
    return int(d.timestamp() // 60) if d.tzinfo else int((d - datetime(2000, 1, 1)).total_seconds() // 60)


@app.template_filter("day_label")
def day_label(value):
    d = parse_date((value or "")[:10])
    if not d:
        return ""
    t = today()
    if d == t:
        return "Today"
    if d == t + timedelta(days=1):
        return "Tomorrow"
    return d.strftime("%a %-d %b")


@app.template_filter("chip_day")
def chip_day(value):
    """Short day for date chips: Today, Tmrw, or 'Thu 10'."""
    d = parse_date((value or "")[:10])
    if not d:
        return ""
    t = today()
    if d == t:
        return "Today"
    if d == t + timedelta(days=1):
        return "Tmrw"
    return d.strftime("%a %-d")


def mask_url(url):
    if not url:
        return ""
    host = re.sub(r"^[a-z]+://", "", url, flags=re.I).split("/", 1)[0]
    return f"{host}/…{url[-6:]}"


@app.route("/calendar")
@login_required
def calendar_page():
    t = today()
    show_past = request.args.get("past") == "1"
    lo = (t - timedelta(days=14 if show_past else 0)).isoformat()
    hi = (t + timedelta(days=calsync.WINDOW_AHEAD_DAYS + 1)).isoformat()
    rows = db().execute("SELECT e.*, n.title AS note_title FROM events e LEFT JOIN notes n ON n.id = e.note_id "
                        "WHERE e.start >= ? AND e.start < ? ORDER BY e.start", (lo, hi)).fetchall()
    days = []
    for r in rows:
        key = r["start"][:10]
        if not days or days[-1][0] != key:
            days.append((key, []))
        days[-1][1].append(r)
    s_ = settings()
    return render_template("calendar.html", days=days, show_past=show_past, url_set=bool(s_.get("ics_url")),
                           last_sync=s_.get("ics_last_sync", ""), last_status=s_.get("ics_last_status", ""),
                           last_ok=s_.get("ics_last_ok") == "1", today_key=t.isoformat())


@app.route("/calendar/<int:eid>")
@login_required
def meeting_view(eid):
    e = db().execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone() or abort(404)
    note = db().execute("SELECT * FROM notes WHERE id=?", (e["note_id"],)).fetchone() if e["note_id"] else None
    series = []
    if e["uid"]:
        series = db().execute("SELECT * FROM events WHERE uid=? AND id != ? AND cancelled=0 ORDER BY start",
                              (e["uid"], eid)).fetchall()
    candidates = db().execute(
        "SELECT id, title, note_date, kind FROM notes WHERE id NOT IN (SELECT note_id FROM events WHERE note_id IS NOT NULL) "
        "ORDER BY CASE WHEN note_date=? THEN 0 ELSE 1 END, CASE kind WHEN 'meeting' THEN 0 ELSE 1 END, note_date DESC LIMIT 60",
        (e["start"][:10],)).fetchall()
    return render_template("meeting_view.html", e=e, note=note, series=series, candidates=candidates,
                           mentions=backlinks(e["label"] or e["title"], exclude=None))


@app.route("/calendar/<int:eid>/notes", methods=["POST"])
@login_required
def meeting_notes(eid):
    e = db().execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone() or abort(404)
    if e["note_id"] and db().execute("SELECT 1 FROM notes WHERE id=?", (e["note_id"],)).fetchone():
        return redirect(url_for("note_view", nid=e["note_id"]))
    title = e["label"] or e["title"]
    existing = db().execute("SELECT id FROM notes WHERE title=?", (title,)).fetchone()
    if existing:
        nid = existing["id"]
    else:
        when = "" if e["all_day"] else f"{clock(e['start'])} to {clock(e['end'])}"
        body = (f"{e['title']}, {day_label(e['start'])}{', ' + when if when else ''}.\n\n"
                "## Agenda\n\n- \n\n## Notes\n\n- \n\n## Decisions\n\n- \n\n## Actions\n\n- [ ] \n")
        stamp = now().isoformat()
        nid = db().execute("INSERT INTO notes(kind, title, note_date, attendees, tags, body, pinned, created_at, updated_at) "
                           "VALUES ('meeting', ?, ?, '', '', ?, 0, ?, ?)",
                           (title, e["start"][:10], body, stamp, stamp)).lastrowid
    db().execute("UPDATE events SET note_id=? WHERE id=?", (nid, eid))
    db().commit()
    return redirect(url_for("note_edit", nid=nid))


def match_note_to_event(conn, note_id, when_date, when_time=None, window_minutes=90):
    """Link a note to the calendar meeting nearest a date and time. Returns the event id or None."""
    rows = conn.execute("SELECT id, start, note_id FROM events WHERE cancelled=0 AND all_day=0 AND substr(start,1,10)=? "
                        "AND (note_id IS NULL OR note_id=?)", (when_date, note_id)).fetchall()
    if not rows:
        return None
    if when_time:
        target = datetime.fromisoformat(f"{when_date}T{when_time}")
        best = min(rows, key=lambda r: abs((datetime.fromisoformat(r[1]) - target).total_seconds()))
        if abs((datetime.fromisoformat(best[1]) - target).total_seconds()) > window_minutes * 60:
            return None
    elif len(rows) == 1:
        best = rows[0]
    else:
        return None
    conn.execute("UPDATE events SET note_id=NULL WHERE note_id=?", (note_id,))
    conn.execute("UPDATE events SET note_id=? WHERE id=?", (note_id, best[0]))
    return best[0]


@app.route("/calendar/<int:eid>/link", methods=["POST"])
@login_required
def meeting_link(eid):
    db().execute("SELECT 1 FROM events WHERE id=?", (eid,)).fetchone() or abort(404)
    nid = request.form.get("note_id", type=int)
    if request.form.get("action") == "unlink":
        db().execute("UPDATE events SET note_id=NULL WHERE id=?", (eid,))
        db().commit()
        flash("Notes unlinked from this meeting.")
        return redirect(request.referrer or url_for("meeting_view", eid=eid))
    if not nid or not db().execute("SELECT 1 FROM notes WHERE id=?", (nid,)).fetchone():
        flash("Choose a note to link.", "error")
        return redirect(request.referrer or url_for("meeting_view", eid=eid))
    db().execute("UPDATE events SET note_id=NULL WHERE note_id=?", (nid,))
    db().execute("UPDATE events SET note_id=? WHERE id=?", (nid, eid))
    db().commit()
    flash("Linked.")
    return redirect(request.referrer or url_for("meeting_view", eid=eid))


@app.route("/calendar/sync", methods=["POST"])
@login_required
def calendar_sync_now():
    url = settings().get("ics_url", "")
    if not url:
        flash("Add your calendar link in Settings first.", "error")
    else:
        try:
            _count, msg = calsync.sync(DB_PATH, TZ, url, today())
            flash(msg + ".")
        except Exception as e:  # show the reason, keep going
            calsync.record_error(DB_PATH, TZ, str(e) or e.__class__.__name__)
            flash(f"Sync failed: {str(e) or e.__class__.__name__}. Check the calendar link in Settings.", "error")
    g.pop("settings", None)
    return redirect(request.referrer or url_for("calendar_page"))


@app.route("/settings/calendar", methods=["POST"])
@login_required
def settings_calendar():
    if request.form.get("action") == "clear":
        set_setting("ics_url", "")
        set_setting("ics_last_status", "")
        db().commit()
        flash("Calendar link removed. Synced meetings stay until you delete them.")
        return redirect(url_for("settings_page") + "#calendar")
    url = request.form.get("ics_url", "").strip()
    if not re.match(r"^(https?|webcal)://", url, re.I):
        flash("Paste the full calendar link, starting with https:// or webcal://", "error")
        return redirect(url_for("settings_page") + "#calendar")
    set_setting("ics_url", url)
    db().commit()
    try:
        _count, msg = calsync.sync(DB_PATH, TZ, url, today())
        flash(f"Calendar connected. {msg}.")
    except Exception as e:
        calsync.record_error(DB_PATH, TZ, str(e) or e.__class__.__name__)
        flash(f"Saved, but the first sync failed: {str(e) or e.__class__.__name__}", "error")
    return redirect(url_for("settings_page") + "#calendar")


# ---------------------------------------------------------------- income API (read-only)

# ATO Schedule 1, statement of formulas, published June 2026 for payments from 1 July 2026.
# Weekly coefficients (x less than, a, b). Withholding = a * x - b, rounded to the nearest dollar.
PAYG_SCALE_2 = [(362, 0, 0), (538, .15, 54.3462), (673, .25, 108.2135), (721, .17, 54.3473),
                (865, .179, 60.8377), (1282, .3227, 185.1935), (2596, .32, 181.7319),
                (3653, .39, 363.4627), (None, .47, 655.7704)]   # tax-free threshold claimed
PAYG_SCALE_1 = [(188, .15, .15), (371, .2084, 11.0185), (515, .179, .1066), (932, .3227, 74.1674),
                (2246, .32, 71.6508), (3303, .39, 228.8816), (None, .47, 493.1893)]  # not claimed


def payg_withholding(gross, frequency, tax_free_threshold=True):
    """Estimated PAYG withheld from one pay, using the ATO weekly formula and its conversions."""
    if gross <= 0:
        return 0.0
    weekly = {"weekly": gross, "fortnightly": gross / 2, "monthly": gross * 3 / 13}.get(frequency, gross / 2)
    x = int(weekly) + 0.99  # ignore cents, add 99 cents
    scale = PAYG_SCALE_2 if tax_free_threshold else PAYG_SCALE_1
    for limit, a, b in scale:
        if limit is None or x < limit:
            w = max(0, round(a * x - b))
            break
    if frequency == "fortnightly":
        return float(w * 2)
    if frequency == "monthly":
        return float(round(w * 13 / 3))
    return float(w)


def public_holidays():
    out = {}
    for line in settings().get("public_holidays", "").splitlines():
        parts = line.strip().split(None, 1)
        d = parse_date(parts[0]) if parts else None
        if d:
            out[d] = parts[1] if len(parts) > 1 else "Public holiday"
    return out


def period_income(start, end, holidays, t):
    """Logged, projected and expected pay for one pay period."""
    s_ = settings()
    c_start = parse_date(s_.get("contract_start"))
    c_end = parse_date(s_.get("contract_end"))
    per_day = fnum(s_.get("week_target_hours")) / 5
    logged = round(hours_between(start, end), 2)
    logged_today = hours_between(t, t) if start <= t <= end else 0
    working, remaining, hols = 0, 0, []
    d = start
    while d <= end:
        in_contract = (not c_start or d >= c_start) and (not c_end or d <= c_end)
        if d.weekday() < 5 and in_contract:
            if d in holidays:
                hols.append({"date": d.isoformat(), "name": holidays[d]})
            else:
                working += 1
                if d > t or (d == t and not logged_today):
                    remaining += 1
        d += timedelta(days=1)
    projected = round(logged + remaining * per_day, 2)
    gross, sup = pay_split(projected)
    freq = s_.get("pay_frequency", "fortnightly")
    tax = payg_withholding(gross, freq, s_.get("claims_tax_free_threshold", "1") == "1")
    slip = db().execute("SELECT * FROM payslips WHERE period_from=? ORDER BY pay_date DESC LIMIT 1",
                        (start.isoformat(),)).fetchone()
    status = "paid" if slip else ("upcoming" if start > t else "past" if end < t else "current")
    out = {
        "from": start.isoformat(), "to": end.isoformat(), "status": status,
        "working_days": working, "public_holidays": hols,
        "hours_logged": logged, "hours_projected": projected,
        "expected_gross": gross, "expected_super": sup,
        "estimated_tax": tax, "estimated_net": round(gross - tax, 2),
        "payslip": None,
    }
    if slip:
        out["payslip"] = {k: slip[k] for k in ("pay_date", "hours_paid", "gross", "tax", "net", "super")}
    best = out["payslip"] or {}
    out["final"] = {
        "source": "payslip" if slip else "estimate",
        "gross": best.get("gross", gross), "tax": best.get("tax", tax),
        "net": best.get("net", round(gross - tax, 2)), "super": best.get("super", sup),
    }
    return out


@app.route("/api/income")
def api_income():
    """Read-only income summary for other apps (e.g. a finance app). Needs API_TOKEN."""
    if not API_TOKEN:
        return {"error": "API disabled. Set API_TOKEN in the stack's ENV file."}, 404
    auth = request.headers.get("Authorization", "")
    given = auth[7:].strip() if auth.lower().startswith("bearer ") else request.args.get("token", "")
    if not hmac.compare_digest(given.encode(), API_TOKEN.encode()):
        return {"error": "Unauthorised"}, 401
    s_ = settings()
    t = today()
    past = max(0, min(request.args.get("past", 1, type=int), 26))
    ahead = max(1, min(request.args.get("periods", 6, type=int), 26))
    c_start = parse_date(s_.get("contract_start"))
    c_end = parse_date(s_.get("contract_end"))
    holidays = public_holidays()
    periods = []
    for offset in range(-past, ahead):
        start, end = pay_period(t, offset)
        if (c_end and start > c_end) or (c_start and end < c_start):
            continue
        periods.append(period_income(start, end, holidays, t))
    remaining = [p for p in periods if p["status"] in ("current", "upcoming")]
    return {
        "generated_at": now().isoformat(timespec="seconds"),
        "currency": "AUD",
        "rate": {"hourly": fnum(s_.get("hourly_rate")), "includes_super": s_.get("rate_includes_super") == "1",
                 "super_rate": fnum(s_.get("super_rate"), 12) / 100},
        "pay_frequency": s_.get("pay_frequency", "fortnightly"),
        "contract": {"start": c_start.isoformat() if c_start else None, "end": c_end.isoformat() if c_end else None},
        "week_target_hours": fnum(s_.get("week_target_hours")),
        "estimates_note": ("Expected pay comes from hours and your rate. Tax is an estimate from the ATO Schedule 1 "
                           "withholding formula (from 1 July 2026), not your actual tax. A payslip, when entered, overrides "
                           "the estimate in 'final'."),
        "claims_tax_free_threshold": s_.get("claims_tax_free_threshold", "1") == "1",
        "periods": periods,
        "totals_remaining": {k: round(sum(p["final"][k] for p in remaining), 2) for k in ("gross", "tax", "net", "super")},
    }


# ---------------------------------------------------------------- tags

CODE_RE = re.compile(r"```.*?```|`[^`\n]*`", re.S)


def find_tags(text):
    text = CODE_RE.sub(" ", WIKILINK_RE.sub(" ", text or ""))
    return {m.group(1).lower() for m in TAG_RE.finditer(text) if is_tag(m.group(1))}


def tag_index():
    """{tag: [item, ...]} from #tags in text plus the Tags field on notes."""
    if "tag_index" in g:
        return g.tag_index
    idx = {}

    def add(tags, item):
        for t in tags:
            idx.setdefault(t, []).append(item)

    for r in db().execute("SELECT id, title, kind, tags, body, note_date FROM notes ORDER BY note_date DESC, id DESC"):
        field = {t.strip().lstrip("#").lower().replace(" ", "-") for t in (r["tags"] or "").split(",") if t.strip()}
        add(field | find_tags(r["body"]), {"kind": "note", "label": NOTE_KINDS.get(r["kind"], "Note"), "title": r["title"],
                                           "url": target_url("note", r["id"]), "meta": au_date(r["note_date"])})
    for r in db().execute("SELECT id, title, notes, status FROM tasks ORDER BY id DESC"):
        add(find_tags(r["title"]) | find_tags(r["notes"]), {"kind": "task", "label": "Task", "title": r["title"],
                                                           "url": target_url("task", r["id"]), "meta": r["status"]})
    for r in db().execute("SELECT id, name, notes, role FROM contacts"):
        add(find_tags(r["notes"]), {"kind": "contact", "label": "Contact", "title": r["name"],
                                    "url": target_url("contact", r["id"]), "meta": r["role"] or ""})
    for r in db().execute("SELECT id, description, entry_date, hours FROM time_entries ORDER BY entry_date DESC"):
        add(find_tags(r["description"]), {"kind": "time", "label": "Time entry", "title": r["description"],
                                          "url": url_for("time_edit", eid=r["id"]),
                                          "meta": f"{au_date(r['entry_date'])} · {hm(r['hours'])} h"})
    g.tag_index = idx
    return idx


@app.template_filter("tag_slug")
def tag_slug(t):
    return t.strip().lstrip("#").lower().replace(" ", "-")


@app.route("/tags")
@login_required
def tags_page():
    idx = tag_index()
    tags = sorted(idx.items(), key=lambda kv: kv[0])
    return render_template("tags.html", tags=tags)


@app.route("/tags/<path:tag>")
@login_required
def tag_view(tag):
    tag = tag.lower().lstrip("#")
    items = tag_index().get(tag, [])
    # nested tags: #design also lists #design/forms
    children = sorted(t for t in tag_index() if t.startswith(tag + "/"))
    for c in children:
        items = items + [i for i in tag_index()[c] if i not in items]
    groups = {}
    for i in items:
        groups.setdefault(i["label"], []).append(i)
    return render_template("tag_view.html", tag=tag, groups=groups, children=children, count=len(items))


@app.route("/api/tags")
@login_required
def api_tags():
    return {"items": sorted(tag_index())}


# ---------------------------------------------------------------- daily page

def daily_note(d):
    return db().execute("SELECT * FROM notes WHERE kind='daily' AND note_date=? ORDER BY id LIMIT 1",
                        (d.isoformat(),)).fetchone()


@app.route("/day")
@app.route("/day/<day>")
@login_required
def day_view(day=None):
    d = parse_date(day) if day else today()
    if not d:
        abort(404)
    iso = d.isoformat()
    q = db().execute
    meetings = q("SELECT e.*, n.title AS note_title FROM events e LEFT JOIN notes n ON n.id=e.note_id "
                 "WHERE substr(e.start,1,10)=? ORDER BY e.all_day DESC, e.start", (iso,)).fetchall()
    notes_ = q("SELECT * FROM notes WHERE note_date=? AND kind != 'daily' ORDER BY CASE kind WHEN 'meeting' THEN 0 ELSE 1 END, id",
               (iso,)).fetchall()
    due = q("SELECT * FROM tasks WHERE status NOT IN ('done', 'backlog') AND due_date=? ORDER BY priority='high' DESC, id", (iso,)).fetchall()
    overdue = q("SELECT * FROM tasks WHERE status NOT IN ('done', 'backlog') AND due_date != '' AND due_date < ? ORDER BY due_date",
                (iso,)).fetchall() if d == today() else []
    doing = q("SELECT * FROM tasks WHERE status='doing' AND (due_date IS NULL OR due_date='' OR due_date > ?) ORDER BY id",
              (iso,)).fetchall() if d == today() else []
    completed = q("SELECT * FROM tasks WHERE status='done' AND substr(completed_at,1,10)=? ORDER BY completed_at", (iso,)).fetchall()
    entries = q("SELECT * FROM time_entries WHERE entry_date=? ORDER BY start_time, id", (iso,)).fetchall()
    daily = daily_note(d)
    pinned_msgs = q("SELECT * FROM messages WHERE pinned=1 ORDER BY COALESCE(NULLIF(received,''), substr(created_at,1,10)) DESC, id DESC").fetchall()
    captures = q("SELECT * FROM captures WHERE done_at IS NULL ORDER BY id DESC").fetchall()
    open_tasks = q("SELECT id, title FROM tasks WHERE status NOT IN ('done', 'backlog') ORDER BY title").fetchall() if d == today() else []
    return render_template("day.html", pinned_msgs=pinned_msgs, captures=captures, thing=next_thing() if d == today() else None,
                           skipped=len(skipped_today()), open_tasks=open_tasks, d=d, iso=iso, meetings=meetings, day_notes=notes_, due=due, overdue=overdue,
                           doing=doing, completed=completed, entries=entries, daily=daily,
                           total=sum(e["hours"] for e in entries), is_today=d == today(), kinds=NOTE_KINDS,
                           prev=(d - timedelta(days=1)).isoformat(), next=(d + timedelta(days=1)).isoformat(),
                           mentions=backlinks(iso) if daily is None else backlinks(iso, exclude=("note", daily["id"])))


@app.route("/messages")
@login_required
def messages_page():
    rows = db().execute("SELECT * FROM messages ORDER BY pinned DESC, COALESCE(NULLIF(received,''), substr(created_at,1,10)) DESC, id DESC").fetchall()
    return render_template("messages.html", rows=rows, today_iso=today().isoformat())


def safe_url(url):
    url = (url or "").strip()
    return url if re.match(r"^https?://", url, re.I) else ""


def back_to(default):
    nxt = request.form.get("next", "")
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else default


@app.route("/messages/save", methods=["POST"])
@login_required
def message_save():
    f = request.form
    body = f.get("body", "").strip()
    if not body:
        flash("Paste the message first.", "error")
    elif looks_secret(body):
        flash("That looks like a password or code, so it wasn't saved.", "error")
    else:
        db().execute("INSERT INTO messages(body, sender, received, url, pinned, created_at) VALUES (?,?,?,?,1,?)",
                     (body, f.get("sender", "").strip(), (parse_date(f.get("received")) or today()).isoformat(),
                      safe_url(f.get("url")), now().isoformat()))
        db().commit()
        flash("Message pinned.")
    return redirect(back_to(url_for("messages_page")))


@app.route("/messages/<int:mid>/pin", methods=["POST"])
@login_required
def message_pin(mid):
    row = db().execute("SELECT pinned FROM messages WHERE id=?", (mid,)).fetchone() or abort(404)
    db().execute("UPDATE messages SET pinned=? WHERE id=?", (0 if row["pinned"] else 1, mid))
    db().commit()
    return redirect(back_to(url_for("messages_page")))


@app.route("/messages/<int:mid>/delete", methods=["POST"])
@login_required
def message_delete(mid):
    db().execute("DELETE FROM messages WHERE id=?", (mid,))
    db().commit()
    flash("Message deleted.")
    return redirect(back_to(url_for("messages_page")))


# ---------------------------------------------------------------- focus tools (one thing now, focus timer,
# task steps, capture box, nudges, TL;DR)

def wants_json():
    return request.headers.get("X-Requested-With") == "fetch" or request.is_json


def task_steps(tid):
    return db().execute("SELECT * FROM task_steps WHERE task_id=? ORDER BY sort, id", (tid,)).fetchall()


def step_counts():
    """{task_id: (done, total)} for every task that has steps."""
    return {r["task_id"]: (r["done"], r["total"]) for r in db().execute(
        "SELECT task_id, SUM(done) AS done, COUNT(*) AS total FROM task_steps GROUP BY task_id")}


def skipped_today():
    raw = settings().get("focus_skip", "")
    day, _, ids = raw.partition(":")
    return {int(x) for x in ids.split(",") if x.isdigit()} if day == today().isoformat() else set()


def next_thing():
    """The one task to do next: the one you picked, else the most pressing open task."""
    s_ = settings()
    q = db().execute
    t = None
    if s_.get("focus_task_id", "").isdigit():
        t = q("SELECT * FROM tasks WHERE id=? AND status NOT IN ('done', 'backlog')", (int(s_["focus_task_id"]),)).fetchone()
    picked = t is not None
    if not t:
        skip = skipped_today()
        iso = today().isoformat()
        for r in q("SELECT * FROM tasks WHERE status NOT IN ('done', 'backlog') ORDER BY "
                   "CASE WHEN due_date != '' AND due_date <= ? THEN 0 WHEN status='doing' THEN 1 "
                   "WHEN priority='high' THEN 2 ELSE 3 END, "
                   "CASE WHEN title LIKE 'Q: %' THEN 1 ELSE 0 END, "
                   "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, "
                   "CASE WHEN due_date IS NULL OR due_date='' THEN 1 ELSE 0 END, due_date, id", (iso,)):
            if r["id"] not in skip:
                t = r
                break
    if not t:
        return None
    steps = task_steps(t["id"])
    nxt = next((st for st in steps if not st["done"]), None)
    return {"task": t, "picked": picked, "steps": steps, "step": nxt,
            "done_steps": sum(1 for st in steps if st["done"]), "overdue": bool(t["due_date"] and t["due_date"] < today().isoformat())}


def focus_state():
    s_ = settings()
    if not s_.get("focus_end"):
        return None
    try:
        end = datetime.fromisoformat(s_["focus_end"])
    except ValueError:
        return None
    t = db().execute("SELECT id, title FROM tasks WHERE id=?", (int(s_.get("focus_task_id") or 0),)).fetchone() \
        if (s_.get("focus_task_id") or "").isdigit() else None
    return {"end": s_["focus_end"], "left": int((end - now()).total_seconds()), "minutes": int(fnum(s_.get("focus_minutes"), 25)),
            "task": t, "logging": s_.get("focus_logs") == "1"}


@app.route("/focus/pick", methods=["POST"])
@login_required
def focus_pick():
    tid = request.form.get("task_id", "")
    set_setting("focus_task_id", tid if tid.isdigit() else "")
    db().commit()
    if tid:
        flash("That's your one thing now. It's at the top of Today.")
    return redirect(back_to(url_for("day_view")))


@app.route("/focus/skip", methods=["POST"])
@login_required
def focus_skip():
    tid = request.form.get("task_id", "")
    if tid.isdigit():
        ids = skipped_today() | {int(tid)}
        set_setting("focus_skip", today().isoformat() + ":" + ",".join(str(i) for i in sorted(ids)))
        if settings().get("focus_task_id") == tid:
            set_setting("focus_task_id", "")
        db().commit()
    return redirect(back_to(url_for("day_view")) + "#one-thing")


@app.route("/focus/unskip", methods=["POST"])
@login_required
def focus_unskip():
    set_setting("focus_skip", "")
    db().commit()
    return redirect(back_to(url_for("day_view")) + "#one-thing")


def start_timer(activity, description):
    if settings().get("timer_start"):
        return False
    set_setting("timer_start", now().isoformat(timespec="seconds"))
    set_setting("timer_activity", activity)
    set_setting("timer_description", description)
    return True


def stop_timer(description=None):
    """Log the running timer. Returns hours logged (rounded), or None."""
    s = settings()
    if not s.get("timer_start"):
        return None
    started = datetime.fromisoformat(s["timer_start"])
    ended = now()
    minutes = (ended - started).total_seconds() / 60
    step = max(1, int(fnum(s.get("rounding_minutes"), 15)))
    rounded = max(step, round(minutes / step) * step)
    desc = (description if description is not None else s.get("timer_description", "")).strip()
    db().execute(
        "INSERT INTO time_entries(entry_date, start_time, end_time, hours, activity, description, billable, created_at) "
        "VALUES (?,?,?,?,?,?,1,?)",
        (started.date().isoformat(), started.strftime("%H:%M"), ended.strftime("%H:%M"),
         round(rounded / 60, 2), s.get("timer_activity", ""), desc, now().isoformat()))
    for k in ("timer_start", "timer_activity", "timer_description"):
        set_setting(k, "")
    return rounded / 60


@app.route("/focus/start", methods=["POST"])
@login_required
def focus_start():
    f = request.form
    minutes = max(5, min(120, int(fnum(f.get("minutes"), 25))))
    tid = f.get("task_id", "")
    t = db().execute("SELECT * FROM tasks WHERE id=?", (int(tid),)).fetchone() if tid.isdigit() else None
    set_setting("focus_task_id", str(t["id"]) if t else "")
    set_setting("focus_minutes", str(minutes))
    set_setting("focus_end", (now() + timedelta(minutes=minutes)).isoformat(timespec="seconds"))
    logs = False
    if f.get("log") == "1":
        acts = activities()
        logs = start_timer(acts[0] if acts else "", plain_links(t["title"]) if t else "Focus block")
    set_setting("focus_logs", "1" if logs else "")
    if t and t["status"] == "todo":
        db().execute("UPDATE tasks SET status='doing' WHERE id=?", (t["id"],))
    db().commit()
    if wants_json():
        return jsonify(focus_state())
    return redirect(back_to(url_for("day_view")))


@app.route("/focus/extend", methods=["POST"])
@login_required
def focus_extend():
    st = focus_state()
    if st:
        base = max(now(), datetime.fromisoformat(st["end"]))
        set_setting("focus_end", (base + timedelta(minutes=5)).isoformat(timespec="seconds"))
        db().commit()
    if wants_json():
        return jsonify(focus_state())
    return redirect(back_to(url_for("day_view")))


@app.route("/focus/stop", methods=["POST"])
@login_required
def focus_stop():
    s_ = settings()
    logged = None
    if s_.get("focus_logs") == "1" and request.form.get("log", "1") == "1":
        logged = stop_timer()
    for k in ("focus_end", "focus_logs"):
        set_setting(k, "")
    if request.form.get("done") == "1" and (s_.get("focus_task_id") or "").isdigit():
        db().execute("UPDATE tasks SET status='done', completed_at=? WHERE id=? AND (repeat IS NULL OR repeat='')",
                     (now().isoformat(), int(s_["focus_task_id"])))
        set_setting("focus_task_id", "")
    db().commit()
    msg = "Focus block finished." + (f" Logged {hm(logged)}." if logged else "")
    if wants_json():
        return jsonify(ok=True, message=msg)
    flash(msg)
    return redirect(back_to(url_for("day_view")))


# Task steps (break a task into small pieces)

STEP_LINE_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?(.+)$")


def add_steps(conn, tid, lines):
    sort = (conn.execute("SELECT MAX(sort) FROM task_steps WHERE task_id=?", (tid,)).fetchone()[0] or 0)
    n = 0
    for line in lines:
        m = STEP_LINE_RE.match(line)
        text = (m.group(1) if m else line).strip()
        if not text or looks_secret(text):
            continue
        sort += 1
        conn.execute("INSERT INTO task_steps(task_id, title, done, sort, created_at) VALUES (?,?,0,?,?)",
                     (tid, text[:300], sort, now().isoformat()))
        n += 1
    return n


@app.route("/tasks/<int:tid>/steps", methods=["POST"])
@login_required
def steps_add(tid):
    t = db().execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone() or abort(404)
    if request.form.get("from_notes"):
        lines = [ln for ln in (t["notes"] or "").splitlines() if STEP_LINE_RE.match(ln)]
        n = add_steps(db(), tid, lines)
        flash(f"Added {n} step{'s' if n != 1 else ''} from the notes." if n else "No bullet points in the notes to turn into steps.")
    else:
        add_steps(db(), tid, request.form.get("title", "").splitlines())
    db().commit()
    return redirect(back_to(url_for("tasks", edit=tid)) + "#steps")


@app.route("/steps/<int:sid>/toggle", methods=["POST"])
@login_required
def step_toggle(sid):
    st = db().execute("SELECT * FROM task_steps WHERE id=?", (sid,)).fetchone() or abort(404)
    db().execute("UPDATE task_steps SET done=? WHERE id=?", (0 if st["done"] else 1, sid))
    db().commit()
    if wants_json():
        steps = task_steps(st["task_id"])
        return jsonify(done=not st["done"], done_steps=sum(1 for x in steps if x["done"]), total=len(steps))
    return redirect(back_to(url_for("tasks", edit=st["task_id"])))


@app.route("/steps/<int:sid>/delete", methods=["POST"])
@login_required
def step_delete(sid):
    st = db().execute("SELECT * FROM task_steps WHERE id=?", (sid,)).fetchone() or abort(404)
    db().execute("DELETE FROM task_steps WHERE id=?", (sid,))
    db().commit()
    return redirect(back_to(url_for("tasks", edit=st["task_id"])) + "#steps")


# Capture box

@app.route("/capture", methods=["POST"])
@login_required
def capture_save():
    body = (request.form.get("body") or (request.get_json(silent=True) or {}).get("body") or "").strip()
    err = None
    if not body:
        err = "Type something first."
    elif looks_secret(body):
        err = "That looks like a password or code, so it wasn't saved."
    else:
        db().execute("INSERT INTO captures(body, created_at) VALUES (?,?)", (body[:4000], now().isoformat()))
        db().commit()
    if wants_json():
        return (jsonify(error=err), 400) if err else jsonify(ok=True, open=open_captures_count())
    flash(err or "Captured. It's waiting on the Today page.", "error" if err else None)
    return redirect(back_to(url_for("day_view")))


def open_captures_count():
    return db().execute("SELECT COUNT(*) FROM captures WHERE done_at IS NULL").fetchone()[0]


def capture_row(cid):
    return db().execute("SELECT * FROM captures WHERE id=?", (cid,)).fetchone() or abort(404)


def split_capture(body):
    lines = (body or "").strip().splitlines() or [""]
    title = lines[0].strip()
    rest = "\n".join(lines[1:]).strip()
    if len(title) > 120:
        title, rest = title[:117].rsplit(" ", 1)[0] + "…", body
    return title or "Captured", rest


@app.route("/capture/<int:cid>/task", methods=["POST"])
@login_required
def capture_to_task(cid):
    c = capture_row(cid)
    title, rest = split_capture(c["body"])
    db().execute("INSERT INTO tasks(title, status, priority, due_date, notes, repeat, repeat_until, created_at) "
                 "VALUES (?,'todo','normal','',?,'','',?)", (title, rest, now().isoformat()))
    db().execute("UPDATE captures SET done_at=? WHERE id=?", (now().isoformat(), cid))
    db().commit()
    flash("Made it a task.")
    return redirect(back_to(url_for("day_view")) + "#captured")


@app.route("/capture/<int:cid>/note", methods=["POST"])
@login_required
def capture_to_note(cid):
    c = capture_row(cid)
    title, rest = split_capture(c["body"])
    stamp = now().isoformat()
    nid = db().execute("INSERT INTO notes(kind, title, note_date, attendees, tags, body, pinned, created_at, updated_at) "
                       "VALUES ('note',?,?,'','',?,0,?,?)", (title, today().isoformat(), rest or c["body"], stamp, stamp)).lastrowid
    db().execute("UPDATE captures SET done_at=? WHERE id=?", (stamp, cid))
    db().commit()
    return redirect(url_for("note_edit", nid=nid))


@app.route("/capture/<int:cid>/done", methods=["POST"])
@login_required
def capture_done(cid):
    capture_row(cid)
    db().execute("UPDATE captures SET done_at=? WHERE id=?", (now().isoformat(), cid))
    db().commit()
    return redirect(back_to(url_for("day_view")) + "#captured")


@app.route("/capture/<int:cid>/delete", methods=["POST"])
@login_required
def capture_delete(cid):
    db().execute("DELETE FROM captures WHERE id=?", (cid,))
    db().commit()
    return redirect(back_to(url_for("day_view")) + "#captured")


# Gentle nudges: the browser asks what's coming up and shows a quiet reminder at the right time.

@app.route("/api/nudges")
@login_required
def api_nudges():
    s_ = settings()
    items = []
    if s_.get("nudges_on", "1") == "1":
        before = max(0, int(fnum(s_.get("nudge_meeting_minutes"), 5)))
        iso = today().isoformat()
        for e in db().execute("SELECT * FROM events WHERE substr(start,1,10)=? AND all_day=0 AND cancelled=0 ORDER BY start", (iso,)):
            try:
                start = datetime.fromisoformat(e["start"]).replace(tzinfo=TZ)
            except ValueError:
                continue
            items.append({"id": f"meeting-{e['id']}-{e['start']}", "at": (start - timedelta(minutes=before)).isoformat(),
                          "until": start.isoformat(), "kind": "meeting",
                          "title": f"Coming up: {e['title']}",
                          "body": f"Starts {clock(e['start'])}, ends {clock(e['end'])}" + (" · online" if e["online"] else ""),
                          "url": url_for("meeting_view", eid=e["id"])})
        tr = tracker_reminder()
        if tr:
            due = datetime.fromisoformat(tr["due"]).replace(tzinfo=TZ)
            for t in (s_.get("nudge_tracker_times") or "").split(","):
                t = t.strip()
                if not re.fullmatch(r"\d{1,2}:\d{2}", t):
                    continue
                hh, mm = (int(x) for x in t.split(":"))
                at = due.replace(hour=hh, minute=mm)
                if at < due:
                    left = int((due - at).total_seconds() // 60)
                    items.append({"id": f"tracker-{tr['due']}-{t}", "at": at.isoformat(), "until": due.isoformat(), "kind": "tracker",
                                  "title": "Deliverable tracker due " + ("in " + hm(left / 60) if left < 120 else "by " + clock(tr["due"])),
                                  "body": "Update your rows, then mark it updated on the Overview.",
                                  "url": tr["url"] or url_for("dashboard")})
    return jsonify(now=now().isoformat(), items=items, focus=focus_state())


# TL;DR: up to 3 short points at the top of a note.

TLDR_SECTIONS = re.compile(r"^(tl;?dr|summary|key (points|takeaways|decisions)|decisions?|outcomes?|for me|what it means for me)\b", re.I)


def trim_point(text, limit=170):
    text = re.sub(r"\s+", " ", (text or "").strip())
    text = re.sub(r"^(?:\[[ xX]\]\s+)", "", text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    # don't cut inside a [[link]]
    if cut.count("[[") > cut.count("]]"):
        cut = cut[:cut.rfind("[[")].rstrip()
    return cut.rstrip(",;:") + "…"


def note_tldr(row):
    """(points, is_auto). Your own TL;DR wins; otherwise pick likely key lines."""
    own = [ln.strip().lstrip("-*• ").strip() for ln in (row["tldr"] or "").splitlines() if ln.strip()] if "tldr" in row.keys() else []
    if own:
        return own[:3], False
    secs = note_sections(row["body"])
    if not secs:
        return [], True
    if len(secs) > 1 and not secs[0]["title"]:
        secs = secs[1:]  # skip the untitled intro (often just who was there)
    pts = []
    for s in secs:
        if TLDR_SECTIONS.match(s["title"] or ""):
            pts += [trim_point(i["text"].splitlines()[0]) for i in s["items"]]
    if len(pts) < 3:
        for s in secs:
            if s["items"] and not TLDR_SECTIONS.match(s["title"] or ""):
                first = trim_point(s["items"][0]["text"].splitlines()[0])
                if first not in pts:
                    pts.append(first)
            if len(pts) >= 3:
                break
    return [p for p in pts if p][:3], True


# ---------------------------------------------------------------- boards (sticky notes)

STICKY_COLOURS = ["yellow", "orange", "pink", "green", "blue", "purple"]
STICKY_W = 220
LIST_ITEM_RE = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(?:\[([ xX])\]\s+)?(.*)$")
HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")


def note_sections(body):
    """Split a note into columns for board view: each heading starts a column, each top-level
    list item or paragraph becomes a sticky. Returns [{"title", "level", "items": [{"text", "done"}]}]."""
    sections, cur, block, in_fence = [], None, [], False

    def column(title="", level=0):
        col = {"title": title, "level": level, "items": []}
        sections.append(col)
        return col

    def flush():
        nonlocal block
        text = "\n".join(block).strip("\n")
        block = []
        if not text.strip():
            return
        col = cur if cur is not None else (sections[0] if sections and not sections[0]["title"] else column())
        m = LIST_ITEM_RE.match(text.splitlines()[0])
        done = bool(m and m.group(2) and m.group(2).lower() == "x")
        if m:
            first = m.group(3)
            rest = [ln[len(m.group(1)) + 2:] if ln.startswith(" ") else ln for ln in text.splitlines()[1:]]
            text = "\n".join([first] + [r for r in rest])
        col["items"].append({"text": text.strip(), "done": done, "task": bool(m and m.group(2) is not None)})

    for line in (body or "").splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            block.append(line)
            continue
        if in_fence:
            block.append(line)
            continue
        h = HEADING_RE.match(line)
        if h:
            flush()
            cur = column(h.group(2).strip(), len(h.group(1)))
            continue
        if not line.strip():
            if block and not LIST_ITEM_RE.match(block[0]):
                flush()
            continue
        li = LIST_ITEM_RE.match(line)
        if li and not li.group(1):
            flush()
        elif block and LIST_ITEM_RE.match(block[0]) is None and li is None and line.startswith(" "):
            pass
        block.append(line)
    flush()
    # A heading that only introduces sub-headings has no stickies: drop it so columns stay useful
    return [s for s in sections if s["items"]]


def sticky_height(text):
    lines = sum(max(1, -(-len(ln) // 26)) for ln in (text or " ").splitlines())
    return 44 + 20 * min(lines, 14)


def layout_columns(columns):
    """columns: [{"title", "color", "items": [text]}] -> list of sticky dicts with x/y."""
    out, x = [], 40
    for i, col in enumerate(columns):
        colour = col.get("color") if col.get("color") in STICKY_COLOURS else STICKY_COLOURS[i % len(STICKY_COLOURS)]
        y = 40
        if col.get("title"):
            out.append({"kind": "label", "body": col["title"], "color": colour, "x": x, "y": y})
            y += 56
        for text in col.get("items", []):
            out.append({"kind": "sticky", "body": text, "color": colour, "x": x, "y": y})
            y += sticky_height(text) + 16
        x += STICKY_W + 40
    return out


app.add_template_filter(lambda t: Markup(sticky_html(t)), "sticky_html")


def board_row(bid):
    return db().execute("SELECT * FROM boards WHERE id=?", (bid,)).fetchone() or abort(404)


def sticky_json(r):
    return {"id": r["id"], "kind": r["kind"], "body": r["body"] or "", "color": r["color"], "x": r["x"], "y": r["y"],
            "html": sticky_html(r["body"]) if r["kind"] != "label" else str(wikilinks_inline(r["body"] or ""))}


def sticky_html(text):
    m = re.match(r"^\[([ xX])\]\s+", text or "")
    if not m:
        return str(render_markdown(text or ""))
    box = '<span class="sticky-check" aria-label="%s">%s</span> ' % (("Done", "\u2713") if m.group(1).lower() == "x" else ("To do", ""))
    html = str(render_markdown(text[m.end():]))
    return html.replace("<p>", "<p>" + box, 1) if html.startswith("<p>") else box + html


def insert_board(conn, title, stickies, note_id=None):
    stamp = now().isoformat()
    cur = conn.execute("INSERT INTO boards(title, note_id, created_at, updated_at) VALUES (?,?,?,?)",
                       (title, note_id, stamp, stamp))
    bid = cur.lastrowid
    for z, s in enumerate(stickies):
        body = (s.get("body") or "").strip()
        if not body or looks_secret(body):
            continue
        conn.execute("INSERT INTO stickies(board_id, kind, body, color, x, y, z, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (bid, "label" if s.get("kind") == "label" else "sticky", body,
                      s.get("color") if s.get("color") in STICKY_COLOURS else "yellow",
                      int(fnum(s.get("x")) or 0), int(fnum(s.get("y")) or 0), z, stamp, stamp))
    return bid


def unique_board_title(title):
    base, i, t = title, 2, title
    while db().execute("SELECT 1 FROM boards WHERE lower(title)=lower(?)", (t,)).fetchone():
        t, i = f"{base} ({i})", i + 1
    return t


@app.route("/boards")
@login_required
def boards():
    rows = db().execute("SELECT b.*, (SELECT COUNT(*) FROM stickies s WHERE s.board_id=b.id AND s.kind='sticky') AS n, "
                        "n.title AS note_title FROM boards b LEFT JOIN notes n ON n.id=b.note_id "
                        "ORDER BY b.updated_at DESC").fetchall()
    previews = {}
    for r in rows:
        previews[r["id"]] = db().execute("SELECT color, body FROM stickies WHERE board_id=? AND kind='sticky' "
                                         "ORDER BY y, x LIMIT 6", (r["id"],)).fetchall()
    return render_template("boards.html", rows=rows, previews=previews)


@app.route("/boards/new", methods=["POST"])
@login_required
def board_new():
    title = request.form.get("title", "").strip() or "Untitled board"
    bid = insert_board(db(), unique_board_title(title), [])
    db().commit()
    return redirect(url_for("board_view", bid=bid))


@app.route("/boards/<int:bid>")
@login_required
def board_view(bid):
    b = board_row(bid)
    rows = db().execute("SELECT * FROM stickies WHERE board_id=? ORDER BY z, id", (bid,)).fetchall()
    note = db().execute("SELECT id, title FROM notes WHERE id=?", (b["note_id"],)).fetchone() if b["note_id"] else None
    return render_template("board_view.html", b=b, stickies=[sticky_json(r) for r in rows], colours=STICKY_COLOURS,
                           note=note, mentions=backlinks(b["title"], exclude=("board", bid)))


@app.route("/boards/<int:bid>/rename", methods=["POST"])
@login_required
def board_rename(bid):
    b = board_row(bid)
    title = request.form.get("title", "").strip()
    if title and title != b["title"]:
        if db().execute("SELECT 1 FROM boards WHERE lower(title)=lower(?) AND id<>?", (title, bid)).fetchone():
            flash("Another board already has that name.", "error")
        else:
            db().execute("UPDATE boards SET title=?, updated_at=? WHERE id=?", (title, now().isoformat(), bid))
            rename_links(b["title"], title)
            db().commit()
    return redirect(url_for("board_view", bid=bid))


@app.route("/boards/<int:bid>/delete", methods=["POST"])
@login_required
def board_delete(bid):
    board_row(bid)
    db().execute("DELETE FROM stickies WHERE board_id=?", (bid,))
    db().execute("DELETE FROM boards WHERE id=?", (bid,))
    db().commit()
    flash("Board deleted.")
    return redirect(url_for("boards"))


@app.route("/boards/<int:bid>/stickies", methods=["POST"])
@login_required
def sticky_add(bid):
    board_row(bid)
    d = request.get_json(silent=True) or {}
    body = (d.get("body") or "").strip()
    if looks_secret(body):
        return jsonify(error="That looks like a password or code, so it wasn't saved."), 400
    stamp = now().isoformat()
    z = (db().execute("SELECT MAX(z) FROM stickies WHERE board_id=?", (bid,)).fetchone()[0] or 0) + 1
    cur = db().execute("INSERT INTO stickies(board_id, kind, body, color, x, y, z, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                       (bid, "label" if d.get("kind") == "label" else "sticky", body,
                        d.get("color") if d.get("color") in STICKY_COLOURS else "yellow",
                        max(0, int(fnum(d.get("x")))), max(0, int(fnum(d.get("y")))), z, stamp, stamp))
    db().execute("UPDATE boards SET updated_at=? WHERE id=?", (stamp, bid))
    db().commit()
    return jsonify(sticky_json(db().execute("SELECT * FROM stickies WHERE id=?", (cur.lastrowid,)).fetchone()))


@app.route("/stickies/<int:sid>", methods=["POST"])
@login_required
def sticky_update(sid):
    r = db().execute("SELECT * FROM stickies WHERE id=?", (sid,)).fetchone() or abort(404)
    d = request.get_json(silent=True) or {}
    fields = {}
    if "body" in d:
        body = (d.get("body") or "").strip()
        if looks_secret(body):
            return jsonify(error="That looks like a password or code, so it wasn't saved."), 400
        fields["body"] = body
    if d.get("color") in STICKY_COLOURS:
        fields["color"] = d["color"]
    for k in ("x", "y"):
        if k in d:
            fields[k] = max(0, min(20000, int(fnum(d.get(k)))))
    if d.get("front"):
        fields["z"] = (db().execute("SELECT MAX(z) FROM stickies WHERE board_id=?", (r["board_id"],)).fetchone()[0] or 0) + 1
    if fields:
        stamp = now().isoformat()
        fields["updated_at"] = stamp
        db().execute(f"UPDATE stickies SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), sid))
        db().execute("UPDATE boards SET updated_at=? WHERE id=?", (stamp, r["board_id"]))
        db().commit()
    return jsonify(sticky_json(db().execute("SELECT * FROM stickies WHERE id=?", (sid,)).fetchone()))


@app.route("/stickies/<int:sid>/delete", methods=["POST"])
@login_required
def sticky_delete(sid):
    db().execute("DELETE FROM stickies WHERE id=?", (sid,))
    db().commit()
    return jsonify(ok=True)


@app.route("/notes/<int:nid>/to-board", methods=["POST"])
@login_required
def note_to_board(nid):
    n = db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone() or abort(404)
    cols = [{"title": s["title"], "items": [("[x] " if i["done"] else "[ ] " if i["task"] else "") + i["text"] for i in s["items"]]}
            for s in note_sections(n["body"])]
    bid = insert_board(db(), unique_board_title(f"{n['title']} board"), layout_columns(cols), note_id=nid)
    db().commit()
    flash("Board made from this note. The note itself hasn't changed.")
    return redirect(url_for("board_view", bid=bid))


@app.route("/day/<day>/note", methods=["POST"])
@login_required
def day_note_save(day):
    d = parse_date(day) or abort(404)
    body = request.form.get("body", "")
    row = daily_note(d)
    stamp = now().isoformat()
    if row:
        db().execute("UPDATE notes SET body=?, updated_at=? WHERE id=?", (body, stamp, row["id"]))
    elif body.strip():
        db().execute("INSERT INTO notes(kind, title, note_date, attendees, tags, body, pinned, created_at, updated_at) "
                     "VALUES ('daily', ?, ?, '', '', ?, 0, ?, ?)", (d.isoformat(), d.isoformat(), body, stamp, stamp))
    db().commit()
    flash("Daily note saved.")
    return redirect(url_for("day_view", day=d.isoformat()))


# ---------------------------------------------------------------- deliverable tracker reminder

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def tracker_reminder():
    s_ = settings()
    day = s_.get("tracker_day", "thu")
    if day not in WEEKDAYS:
        return None
    n = now()
    t = n.date()
    if WEEKDAYS[t.weekday()] != day:
        return None
    ws = week_start(t).isoformat()
    if s_.get("tracker_done_week") == ws:
        return None
    try:
        hh, mm = (int(x) for x in (s_.get("tracker_time") or "12:00").split(":")[:2])
    except ValueError:
        hh, mm = 12, 0
    due = n.replace(hour=hh, minute=mm, second=0, microsecond=0)
    mins = int((due - n).total_seconds() // 60)
    return {"due": due.strftime("%Y-%m-%dT%H:%M"), "overdue": mins < 0, "mins_left": mins, "url": s_.get("tracker_url", "")}


@app.route("/tracker/done", methods=["POST"])
@login_required
def tracker_done():
    set_setting("tracker_done_week", week_start(today()).isoformat())
    db().commit()
    flash("Tracker marked as updated for this week.")
    return redirect(url_for("dashboard"))


# ---------------------------------------------------------------- transcript import

def transcript_context():
    eid = request.values.get("event", type=int)
    nid = request.values.get("note", type=int)
    event = db().execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone() if eid else None
    note = db().execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone() if nid else None
    if event and not note and event["note_id"]:
        note = db().execute("SELECT * FROM notes WHERE id=?", (event["note_id"],)).fetchone()
    if note and not event:
        event = db().execute("SELECT * FROM events WHERE note_id=? ORDER BY start LIMIT 1", (note["id"],)).fetchone()
    return event, note


@app.route("/transcript", methods=["GET", "POST"])
@login_required
def transcript_import():
    event, note = transcript_context()
    if request.method == "GET":
        return render_template("transcript.html", step="input", event=event, note=note)
    upload = request.files.get("file")
    text, name = request.form.get("text", ""), ""
    if upload and upload.filename:
        name = upload.filename
        raw = upload.read()
        text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        flash("Paste a transcript or choose a file.", "error")
        return render_template("transcript.html", step="input", event=event, note=note)
    contacts = [r["name"] for r in db().execute("SELECT name FROM contacts")]
    titles = [r["title"] for r in db().execute("SELECT title FROM notes WHERE kind != 'daily' UNION SELECT title FROM tasks")]
    result = transcript_mod.draft(text, name, contacts=contacts, titles=titles, me=settings().get("your_name", ""),
                                  keep_full=bool(request.form.get("keep_full")))
    if not result:
        flash("Couldn't read any text from that transcript.", "error")
        return render_template("transcript.html", step="input", event=event, note=note)
    title = note["title"] if note else (event["label"] or event["title"]) if event else "Meeting notes"
    when = note["note_date"] if note else event["start"][:10] if event else today().isoformat()
    return render_template("transcript.html", step="review", event=event, note=note, result=result,
                           title=title, when=when, attendees=", ".join(result["attendees"]))


@app.route("/transcript/save", methods=["POST"])
@login_required
def transcript_save():
    event, note = transcript_context()
    f = request.form
    body = f.get("body", "")
    stamp = now().isoformat()
    attendees = [a.strip() for a in f.get("attendees", "").split(",") if a.strip()]
    if note:
        old = [a.strip() for a in (note["attendees"] or "").split(",") if a.strip()]
        merged = old + [a for a in attendees if a.lower() not in {o.lower() for o in old}]
        new_body = (note["body"] or "").rstrip()
        new_body = (new_body + "\n\n---\n\n" if new_body else "") + body
        db().execute("UPDATE notes SET body=?, attendees=?, updated_at=? WHERE id=?",
                     (new_body, ", ".join(merged), stamp, note["id"]))
        nid = note["id"]
    else:
        title = f.get("title", "").strip() or "Meeting notes"
        if db().execute("SELECT 1 FROM notes WHERE title=?", (title,)).fetchone():
            title = f"{title} ({au_date(f.get('note_date') or today().isoformat())})"
        nid = db().execute("INSERT INTO notes(kind, title, note_date, attendees, tags, body, pinned, created_at, updated_at) "
                           "VALUES ('meeting', ?, ?, ?, '', ?, 0, ?, ?)",
                           (title, (parse_date(f.get("note_date")) or today()).isoformat(), ", ".join(attendees), body,
                            stamp, stamp)).lastrowid
        if event and not event["note_id"]:
            db().execute("UPDATE events SET note_id=? WHERE id=?", (nid, event["id"]))
    db().commit()
    flash("Transcript notes saved. Check the possible actions, then send them to Tasks.")
    return redirect(url_for("note_view", nid=nid))


# ---------------------------------------------------------------- end of contract

def end_of_contract_status():
    s_ = settings()
    end = parse_date(s_.get("contract_end"))
    if not end or s_.get("nri_data_deleted"):
        return None
    days = (end - today()).days
    if days > 7:
        return None
    return {"end": end, "days": days, "ended": days < 0}


def safe_name(text, limit=80):
    text = re.sub(r"\s+", " ", re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", text or "")).strip()
    return (text[:limit].rstrip() or "untitled")


def csv_bytes(rows, cols):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(cols)
    for r in rows:
        w.writerow([r[c] if r[c] is not None else "" for c in cols])
    return out.getvalue().encode("utf-8-sig")


@app.route("/export/handover.zip")
@login_required
def export_handover():
    q = db().execute
    buf = io.BytesIO()
    used = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for r in q("SELECT * FROM notes ORDER BY note_date, id"):
            folder = {"meeting": "Meeting notes", "doc": "Docs", "daily": "Daily notes"}.get(r["kind"], "Notes")
            base = f"Work records/{folder}/{r['note_date'] or ''} {safe_name(r['title'])}".replace("/ ", "/")
            name, i = base + ".md", 2
            while name in used:
                name, i = f"{base} ({i}).md", i + 1
            used.add(name)
            head = [f"# {r['title']}", "", f"Date: {au_date(r['note_date'])}"]
            if r["attendees"]:
                head.append(f"People: {r['attendees']}")
            if r["tags"]:
                head.append(f"Tags: {r['tags']}")
            z.writestr(name, "\n".join(head) + "\n\n" + (r["body"] or "") + "\n")
        z.writestr("Work records/contacts.csv", csv_bytes(q("SELECT * FROM contacts ORDER BY name").fetchall(),
                                                         ["name", "role", "company", "email", "phone", "notes"]))
        z.writestr("Work records/tasks.csv", csv_bytes(q("SELECT * FROM tasks ORDER BY id").fetchall(),
                                                      ["title", "status", "priority", "due_date", "completed_at", "notes"]))
        z.writestr("Work records/access.csv", csv_bytes(q("SELECT * FROM accounts ORDER BY system").fetchall(),
                                                       ["system", "status", "sign_in", "url", "valid_until", "contact", "notes"]))
        for b in q("SELECT * FROM boards ORDER BY title").fetchall():
            lines = [f"# {b['title']}", ""]
            for st in q("SELECT * FROM stickies WHERE board_id=? ORDER BY x, y", (b["id"],)):
                if st["kind"] == "label":
                    lines += ["", f"## {st['body']}", ""]
                else:
                    lines.append("- " + (st["body"] or "").replace("\n", "\n  "))
            z.writestr(f"Boards/{safe_name(b['title'], 120)}.md", "\n".join(lines) + "\n")
        z.writestr("Work records/messages.csv", csv_bytes(q("SELECT received, sender, body, url FROM messages ORDER BY received, id").fetchall(),
                                                          ["received", "sender", "body", "url"]))
        z.writestr("Work records/links.csv", csv_bytes(q("SELECT * FROM links ORDER BY title").fetchall(),
                                                      ["title", "url", "category", "notes"]))
        z.writestr("Work records/meetings.csv", csv_bytes(
            q("SELECT e.title, e.start, e.end, e.location, n.title AS notes FROM events e LEFT JOIN notes n ON n.id=e.note_id "
              "ORDER BY e.start").fetchall(), ["title", "start", "end", "location", "notes"]))
        for r in q("SELECT * FROM files"):
            path = os.path.join(UPLOAD_DIR, r["stored_name"])
            if os.path.exists(path):
                z.write(path, f"Work records/Files/{r['id']} {safe_name(r['original_name'], 120)}")
        z.writestr("Your records/time-entries.csv", csv_bytes(
            q("SELECT * FROM time_entries ORDER BY entry_date, start_time").fetchall(),
            ["entry_date", "start_time", "end_time", "hours", "activity", "description", "billable"]))
        z.writestr("Your records/payslips.csv", csv_bytes(
            q("SELECT * FROM payslips ORDER BY pay_date").fetchall(),
            ["pay_date", "period_from", "period_to", "hours_paid", "gross", "tax", "net", "super", "notes"]))
        z.writestr("README.txt", (
            "Contract Hub export\n\n"
            "Work records: notes, contacts, tasks, links, meetings and files from the contract. Under the contract "
            "these belong to the agency. Save them where the agency asks (for example NRI OneDrive or SharePoint), "
            "not on personal storage, then delete this zip.\n\n"
            "Your records: hours and payslips, for your own tax records.\n").encode())
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name=f"contract-handover-{today().strftime('%Y%m%d')}.zip")


@app.route("/end-of-contract/delete", methods=["POST"])
@login_required
def end_of_contract_delete():
    f = request.form
    if f.get("confirm", "").strip().upper() != "DELETE":
        flash("Type DELETE to confirm. Nothing was deleted.", "error")
        return redirect(url_for("settings_page") + "#end")
    q = db().execute
    counts = {t: q(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("notes", "contacts", "tasks", "links", "files", "events", "accounts")}
    for r in q("SELECT stored_name FROM files").fetchall():
        try:
            os.remove(os.path.join(UPLOAD_DIR, r["stored_name"]))
        except OSError:
            pass
    for name in os.listdir(AUDIO_DIR):
        try:
            os.remove(os.path.join(AUDIO_DIR, name))
        except OSError:
            pass
    q("DELETE FROM briefings")
    q("DELETE FROM audio_files")
    set_setting("podcast_token", new_podcast_token())
    q("UPDATE events SET note_id=NULL")
    for t in ("task_steps", "captures", "stickies", "boards", "events", "notes", "contacts", "tasks", "links", "files", "accounts", "messages"):
        q(f"DELETE FROM {t}")
    for k in ("ics_url", "ics_last_sync", "ics_last_status", "ics_last_ok", "tracker_url"):
        set_setting(k, "")
    if f.get("clear_descriptions"):
        q("UPDATE time_entries SET description='', event_id=NULL")
    if f.get("delete_pay"):
        for t in ("time_entries", "submissions", "payslips"):
            q(f"DELETE FROM {t}")
    set_setting("nri_data_deleted", today().isoformat())
    db().commit()
    if os.path.exists(STARTER_PATH):
        try:
            os.remove(STARTER_PATH)
        except OSError:
            pass
    conn = sqlite3.connect(DB_PATH)
    conn.execute("VACUUM")
    conn.close()
    flash(f"Deleted {counts['notes']} notes, {counts['contacts']} contacts, {counts['tasks']} tasks, {counts['links']} links, "
          f"{counts['files']} files, {counts['accounts']} access records and {counts['events']} meetings. The inbox is paused. Also delete any backup zips, "
          "Unraid appdata backups made before today, and the inbox repo on GitHub.")
    return redirect(url_for("settings_page") + "#end")


# ---------------------------------------------------------------- admin: accounts and access

ACCOUNT_STATUSES = {"active": "Active", "setup": "Setting up", "pending": "Requested", "expired": "Ended"}
# Refuse anything that looks like a stored secret. Sign-in names are fine; passwords and codes are not.
SECRET_RE = re.compile(r"\b(pass(?:word|wd|code|phrase)?|pwd|pin|mfa code|one[- ]time code|otp|secret|recovery code)\b\s*[:=]\s*\S+", re.I)


def looks_secret(*texts):
    return any(SECRET_RE.search(t or "") for t in texts)


@app.route("/admin")
@login_required
def admin_page():
    rows = db().execute("SELECT * FROM accounts ORDER BY CASE status WHEN 'setup' THEN 0 WHEN 'active' THEN 1 "
                        "WHEN 'pending' THEN 2 ELSE 3 END, system").fetchall()
    edit_id = request.args.get("edit", type=int)
    edit = db().execute("SELECT * FROM accounts WHERE id=?", (edit_id,)).fetchone() if edit_id else None
    t = today()
    info = {}
    for r in rows:
        d = parse_date(r["valid_until"])
        info[r["id"]] = {"days": (d - t).days if d else None,
                         "tasks": db().execute("SELECT * FROM tasks WHERE notes LIKE ? ORDER BY status='done', due_date, id",
                                               (f"%[[{r['system']}%",)).fetchall(),
                         "mentions": backlinks(r["system"], exclude=("account", r["id"]))}
    return render_template("admin.html", rows=rows, edit=edit, statuses=ACCOUNT_STATUSES, info=info,
                           new=request.args.get("new") == "1")


@app.route("/admin/save", methods=["POST"])
@login_required
def admin_save():
    f = request.form
    data = {k: f.get(k, "").strip() for k in ("system", "status", "sign_in", "url", "valid_until", "contact", "notes")}
    aid = f.get("id", type=int)
    if not data["system"]:
        flash("Give it a name, e.g. QBCC Jira.", "error")
        return redirect(url_for("admin_page", new=1) + "#form")
    if looks_secret(data["sign_in"], data["notes"], data["contact"]):
        flash("That looks like a password or code. Keep those in a password manager, not here. Nothing was saved.", "error")
        return redirect(url_for("admin_page", edit=aid) + "#form" if aid else url_for("admin_page", new=1) + "#form")
    data["status"] = data["status"] if data["status"] in ACCOUNT_STATUSES else "pending"
    d = parse_date(data["valid_until"])
    data["valid_until"] = d.isoformat() if d else ""
    data["t"] = now().isoformat()
    if aid:
        prev = db().execute("SELECT system FROM accounts WHERE id=?", (aid,)).fetchone()
        if prev:
            rename_links(prev["system"], data["system"])
        db().execute("UPDATE accounts SET system=:system, status=:status, sign_in=:sign_in, url=:url, valid_until=:valid_until, "
                     "contact=:contact, notes=:notes, updated_at=:t WHERE id=:id", {**data, "id": aid})
    else:
        aid = db().execute("INSERT INTO accounts(system, status, sign_in, url, valid_until, contact, notes, created_at, updated_at) "
                           "VALUES (:system,:status,:sign_in,:url,:valid_until,:contact,:notes,:t,:t)", data).lastrowid
    db().commit()
    flash("Saved.")
    return redirect(url_for("admin_page") + f"#account-{aid}")


@app.route("/admin/<int:aid>/delete", methods=["POST"])
@login_required
def admin_delete(aid):
    db().execute("DELETE FROM accounts WHERE id=?", (aid,))
    db().commit()
    flash("Removed.")
    return redirect(url_for("admin_page"))


# ---------------------------------------------------------------- GitHub inbox

def summarise_counts(c):
    parts = [f"{c[k]} {k[:-1] if c[k] == 1 else k}" for k in ("notes", "contacts", "tasks", "links", "accounts", "briefings", "messages", "boards") if c.get(k)]
    if c.get("updated"):
        parts.append(f"{c['updated']} updated")
    if c.get("matched"):
        parts.append(f"{c['matched']} linked to meetings")
    if c.get("removed"):
        parts.append(f"{c['removed']} old task{'s' if c['removed'] != 1 else ''} replaced")
    if c.get("moved"):
        parts.append(f"{c['moved']} task{'s' if c['moved'] != 1 else ''} moved")
    return ", ".join(parts) or "nothing new"


def inbox_check(db_path=DB_PATH):
    """Import new or changed JSON files from the inbox. Safe to run any time."""
    if not inbox.enabled():
        return "Inbox is off"
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    stamp = now().isoformat(timespec="seconds")

    def status(text, ok):
        for k, v in (("inbox_last_check", stamp), ("inbox_status", text), ("inbox_ok", "1" if ok else "")):
            conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
        conn.commit()

    try:
        if (conn.execute("SELECT value FROM settings WHERE key='nri_data_deleted'").fetchone() or [""])[0]:
            status("Paused: work records were deleted at the end of the contract", False)
            return "paused"
        try:
            files = inbox.list_files()
        except RuntimeError as e:
            status(str(e), False)
            return str(e)
        new = 0
        for f in sorted(files, key=lambda x: x["name"]):
            if conn.execute("SELECT 1 FROM inbox_files WHERE path=? AND sha=?", (f["path"], f["sha"])).fetchone():
                continue
            summary, error = None, None
            try:
                data = inbox.download(f["path"])
                if not isinstance(data, dict):
                    raise ValueError("not a JSON object")
                data.pop("settings", None)  # the inbox never changes pay or contract settings
                prev = (conn.execute("SELECT value FROM settings WHERE key='starter_imported'").fetchone() or [""])[0]
                with app.app_context():
                    counts = import_starter(conn, overwrite_settings=False, data=data,
                                            update_notes=bool(data.get("update_existing")))
                conn.execute("UPDATE settings SET value=? WHERE key='starter_imported'", (prev,))
                summary = json.dumps(counts)
            except (RuntimeError, ValueError, KeyError, TypeError) as e:
                error = str(e) or e.__class__.__name__
            conn.execute("INSERT INTO inbox_files(path, sha, imported_at, summary, error) VALUES (?,?,?,?,?)",
                         (f["path"], f["sha"], stamp, summary, error))
            conn.commit()
            new += 1
        audio_note = ""
        try:
            got = sync_audio(conn)
            if got:
                audio_note = f", {got} new audio file{'s' if got != 1 else ''}"
        except RuntimeError as e:
            audio_note = f". Audio failed: {e}"
        status(f"Checked {len(files)} file{'s' if len(files) != 1 else ''}, imported {new} new{audio_note}", True)
        return "ok"
    finally:
        conn.close()


def safe_audio_name(name):
    name = secure_filename(str(name or "").rsplit("/", 1)[-1])
    return name if name.lower().endswith(inbox.AUDIO_EXTS) else ""


def sync_audio(conn):
    """Download new or changed audio files from the inbox's audio folder into DATA_DIR/audio."""
    got = 0
    for f in inbox.list_audio():
        name = safe_audio_name(f["name"])
        if not name:
            continue
        row = conn.execute("SELECT sha FROM audio_files WHERE name=?", (name,)).fetchone()
        if row and row[0] == f["sha"] and os.path.exists(os.path.join(AUDIO_DIR, name)):
            continue
        data = inbox.download_bytes(f["path"])
        tmp = os.path.join(AUDIO_DIR, f".{name}.part")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, os.path.join(AUDIO_DIR, name))
        conn.execute("INSERT INTO audio_files(name, sha, size, synced_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(name) DO UPDATE SET sha=excluded.sha, size=excluded.size, synced_at=excluded.synced_at",
                     (name, f["sha"], len(data), now().isoformat(timespec="seconds")))
        conn.commit()
        got += 1
    return got


def start_inbox_background():
    import threading
    import time as _time

    def loop():
        _time.sleep(30)
        while True:
            try:
                inbox_check()
            except Exception as e:  # keep the loop alive
                app.logger.warning("Inbox check failed: %s", e)
            _time.sleep(inbox.POLL_SECONDS)

    threading.Thread(target=loop, name="inbox", daemon=True).start()


def inbox_recent(limit=10):
    rows = db().execute("SELECT * FROM inbox_files ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        counts = json.loads(r["summary"]) if r["summary"] else None
        out.append({"id": r["id"], "name": r["path"].rsplit("/", 1)[-1], "when": r["imported_at"], "error": r["error"],
                    "summary": summarise_counts(counts) if counts else "", "dismissed": r["dismissed"]})
    return out


def inbox_notice():
    if not inbox.enabled():
        return None
    rows = db().execute("SELECT * FROM inbox_files WHERE dismissed=0 ORDER BY id").fetchall()
    if not rows:
        return None
    total = {"notes": 0, "contacts": 0, "tasks": 0, "links": 0, "accounts": 0, "briefings": 0, "messages": 0, "boards": 0, "updated": 0, "matched": 0, "removed": 0, "moved": 0}
    names, errors = [], []
    for r in rows:
        name = r["path"].rsplit("/", 1)[-1]
        if r["error"]:
            errors.append(name)
            continue
        names.append(name)
        for k, v in json.loads(r["summary"] or "{}").items():
            if k in total:
                total[k] += v
    return {"summary": summarise_counts(total), "files": names, "errors": errors, "notes": total["notes"]}


@app.route("/inbox/check", methods=["POST"])
@login_required
def inbox_check_now():
    result = inbox_check()
    msg = f"Inbox: {settings_fresh('inbox_status') or result}"
    if settings_fresh("inbox_ok") == "1":
        flash(msg)
    else:
        flash(msg, "error")
    return redirect(request.form.get("next") or (url_for("settings_page") + "#inbox"))


@app.route("/inbox/dismiss", methods=["POST"])
@login_required
def inbox_dismiss():
    db().execute("UPDATE inbox_files SET dismissed=1 WHERE dismissed=0")
    db().commit()
    return redirect(url_for("dashboard"))


def settings_fresh(key):
    row = db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else ""


# ---------------------------------------------------------------- listen: audio briefings and private podcast feed

def briefing_rows():
    rows = db().execute("SELECT * FROM briefings ORDER BY series, sort, published, id").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        path = os.path.join(AUDIO_DIR, r["file"])
        d["ready"] = os.path.exists(path)
        d["size"] = os.path.getsize(path) if d["ready"] else 0
        note = db().execute("SELECT id FROM notes WHERE title=?", (r["note_title"],)).fetchone() if r["note_title"] else None
        d["note_id"] = note["id"] if note else None
        out.append(d)
    return out


def podcast_base():
    base = (settings().get("podcast_base_url") or "").strip().rstrip("/")
    return base or request.url_root.rstrip("/")


def podcast_feed_url():
    return f"{podcast_base()}/podcast/{settings().get('podcast_token', '')}/feed.xml"


def check_podcast_token(token):
    real = settings().get("podcast_token", "")
    if not real or settings().get("nri_data_deleted") or not hmac.compare_digest(token.encode(), real.encode()):
        abort(404)


@app.template_filter("mins")
def mins_filter(seconds):
    seconds = int(seconds or 0)
    return f"{seconds // 60}:{seconds % 60:02d}" if seconds else ""


@app.route("/listen")
@login_required
def listen():
    rows = briefing_rows()
    series = []
    for r in rows:
        name = r["series"] or "Briefings"
        if not series or series[-1][0] != name:
            series.append((name, []))
        series[-1][1].append(r)
    return render_template("listen.html", series=series, feed_url=podcast_feed_url(), total=len(rows),
                           listened=sum(1 for r in rows if r["listened_at"]), inbox_on=inbox.enabled())


@app.route("/listen/<int:bid>/played", methods=["POST"])
@login_required
def listen_played(bid):
    r = db().execute("SELECT listened_at FROM briefings WHERE id=?", (bid,)).fetchone() or abort(404)
    db().execute("UPDATE briefings SET listened_at=? WHERE id=?",
                 ("" if r["listened_at"] else now().isoformat(timespec="seconds"), bid))
    db().commit()
    if request.form.get("quiet"):
        return ("", 204)
    return redirect(url_for("listen") + f"#b{bid}")


@app.route("/listen/<int:bid>/delete", methods=["POST"])
@login_required
def listen_delete(bid):
    r = db().execute("SELECT file FROM briefings WHERE id=?", (bid,)).fetchone() or abort(404)
    db().execute("DELETE FROM briefings WHERE id=?", (bid,))
    db().execute("DELETE FROM audio_files WHERE name=?", (r["file"],))
    db().commit()
    try:
        os.remove(os.path.join(AUDIO_DIR, r["file"]))
    except OSError:
        pass
    flash("Removed the briefing and its audio.")
    return redirect(url_for("listen"))


@app.route("/audio/<path:name>")
@login_required
def audio_file(name):
    name = safe_audio_name(name) or abort(404)
    return send_from_directory(AUDIO_DIR, name, conditional=True, max_age=0)


@app.route("/podcast/reset", methods=["POST"])
@login_required
def podcast_reset():
    set_setting("podcast_token", new_podcast_token())
    db().commit()
    flash("Made a new feed address. The old one no longer works, so subscribe again with the new one.")
    return redirect(request.form.get("next") or url_for("listen"))


@app.route("/podcast/<token>/feed.xml")
def podcast_feed(token):
    check_podcast_token(token)
    from email.utils import format_datetime
    from xml.sax.saxutils import escape
    s_ = settings()
    base = f"{podcast_base()}/podcast/{token}"
    title = f"{s_.get('client_name') or 'Contract'} briefings"
    items = []
    for r in reversed(briefing_rows()):
        if not r["ready"]:
            continue
        pub = parse_date(r["published"]) or today()
        # Keep episodes of one day in their listening order.
        stamp = datetime(pub.year, pub.month, pub.day, 7, 0, tzinfo=TZ) + timedelta(minutes=int(r["sort"] or 0))
        mime = "audio/mp4" if r["file"].lower().endswith(".m4a") else "audio/mpeg"
        items.append(
            "<item>"
            f"<title>{escape(r['title'])}</title>"
            f"<description>{escape(r['description'] or '')}</description>"
            f"<guid isPermaLink=\"false\">contract-hub-{escape(r['file'])}</guid>"
            f"<pubDate>{format_datetime(stamp)}</pubDate>"
            f"<enclosure url=\"{escape(base)}/audio/{escape(r['file'])}\" length=\"{r['size']}\" type=\"{mime}\"/>"
            + (f"<itunes:duration>{int(r['duration'])}</itunes:duration>" if r["duration"] else "")
            + (f"<itunes:episode>{int(r['sort'])}</itunes:episode>" if r["sort"] else "")
            + "<itunes:explicit>false</itunes:explicit>"
            "</item>")
    xml = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
           "<rss version=\"2.0\" xmlns:itunes=\"http://www.itunes.com/dtds/podcast-1.0.dtd\">"
           "<channel>"
           f"<title>{escape(title)}</title>"
           f"<link>{escape(podcast_base())}/listen</link>"
           "<description>Private audio briefings from Contract Hub. Don't share this feed.</description>"
           "<language>en-au</language>"
           "<itunes:block>Yes</itunes:block>"
           "<itunes:explicit>false</itunes:explicit>"
           f"<itunes:image href=\"{escape(base)}/cover.png\"/>"
           + "".join(items) +
           "</channel></rss>")
    resp = Response(xml, mimetype="application/rss+xml")
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


@app.route("/podcast/<token>/audio/<path:name>")
def podcast_audio(token, name):
    check_podcast_token(token)
    name = safe_audio_name(name) or abort(404)
    resp = send_from_directory(AUDIO_DIR, name, conditional=True, max_age=0)
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


@app.route("/podcast/<token>/cover.png")
def podcast_cover(token):
    check_podcast_token(token)
    return send_from_directory(os.path.join(app.root_path, "static"), "podcast-cover.png", max_age=86400)


# ---------------------------------------------------------------- graph

@app.route("/graph")
@login_required
def graph_page():
    return render_template("graph.html")


@app.route("/api/graph")
@login_required
def api_graph():
    targets = link_targets()
    nodes, edges = {}, set()

    def node(kind, nid, title, sub=""):
        key = f"{kind}:{nid}"
        if key not in nodes:
            nodes[key] = {"id": key, "kind": kind, "title": title, "sub": sub, "url": target_url(kind, nid) if kind != "tag"
                          else url_for("tag_view", tag=nid)}
        return key

    def link_text(src, text):
        for m in WIKILINK_RE.finditer(text or ""):
            hit = targets.get(split_wikilink(m.group(1))[0].lower())
            if hit:
                dst = node(hit[0], hit[1], hit[2])
                if dst != src:
                    edges.add(tuple(sorted((src, dst))) + ("link",))

    for r in db().execute("SELECT id, title, kind, body FROM notes"):
        src = node("note", r["id"], r["title"], NOTE_KINDS.get(r["kind"], ""))
        if r["kind"] == "daily":
            nodes[src]["kind_label"] = "daily"
        link_text(src, r["body"])
    for r in db().execute("SELECT id, title, notes, status FROM tasks"):
        src = node("task", r["id"], r["title"], r["status"])
        link_text(src, r["notes"])
    for r in db().execute("SELECT id, name, notes, role FROM contacts"):
        src = node("contact", r["id"], r["name"], r["role"] or "")
        link_text(src, r["notes"])
    for r in db().execute("SELECT id, system, notes, status FROM accounts"):
        src = node("account", r["id"], r["system"], "Access")
        link_text(src, r["notes"])
    for r in db().execute("SELECT id, label, title, note_id FROM events WHERE cancelled=0 AND note_id IS NOT NULL"):
        src = node("meeting", r["id"], r["label"] or r["title"], "Meeting")
        dst = f"note:{r['note_id']}"
        if dst in nodes:
            edges.add(tuple(sorted((src, dst))) + ("meeting",))
    for tag, items in tag_index().items():
        t = node("tag", tag, "#" + tag, "Tag")
        for i in items:
            m = re.search(r"/(notes|contacts)/(\d+)|edit=(\d+)|/day/([\d-]+)", i["url"])
            src = None
            if i["kind"] == "note":
                src = next((k for k, v in nodes.items() if v["url"] == i["url"] and v["kind"] == "note"), None)
            elif i["kind"] in ("task", "contact") and m:
                src = f"{i['kind']}:{m.group(2) or m.group(3)}"
            if src and src in nodes:
                edges.add(tuple(sorted((src, t))) + ("tag",))
    degree = {}
    for a, b, _k in edges:
        degree[a] = degree.get(a, 0) + 1
        degree[b] = degree.get(b, 0) + 1
    for k, v in nodes.items():
        v["degree"] = degree.get(k, 0)
    return {"nodes": list(nodes.values()), "edges": [{"source": a, "target": b, "kind": k} for a, b, k in edges]}


# ---------------------------------------------------------------- iPhone app

def mobile_base():
    s_ = settings()
    base = (s_.get("mobile_base_url") or s_.get("podcast_base_url") or "").strip().rstrip("/")
    return base or request.url_root.rstrip("/")


def mobile_pair_link():
    from urllib.parse import urlencode
    return "contracthub://pair?" + urlencode({"url": mobile_base(), "token": settings().get("mobile_token", "")})


def mobile_qr_svg():
    import segno
    qr = segno.make(mobile_pair_link(), error="m")
    return Markup(qr.svg_inline(scale=5, border=2, dark="#111", light="#fff", omitsize=True))


@app.route("/settings/mobile", methods=["POST"])
@login_required
def settings_mobile():
    action = request.form.get("action")
    if action in ("on", "reset"):
        set_setting("mobile_token", new_podcast_token())
        flash("iPhone app turned on. Scan the code with your iPhone camera." if action == "on"
              else "New pairing code made. The old one no longer works, so pair the app again.")
    elif action == "off":
        set_setting("mobile_token", "")
        flash("iPhone app turned off. It can no longer read the hub.")
    elif action == "address":
        set_setting("mobile_base_url", request.form.get("mobile_base_url", "").strip().rstrip("/"))
        flash("Address saved. Scan the new code on your iPhone.")
    db().commit()
    return redirect(url_for("settings_page") + "#iphone")


import mobile_api  # noqa: E402
app.register_blueprint(mobile_api.create(sys.modules[__name__]))


@app.route("/healthz")
def healthz():
    return "ok"


init_db()
if os.environ.get("CALENDAR_SYNC", "1") != "0":
    calsync.start_background(DB_PATH, TZ)
if inbox.enabled() and os.environ.get("INBOX_SYNC", "1") != "0":
    start_inbox_background()
if not os.environ.get("SKIP_STARTER"):
    _c = sqlite3.connect(DB_PATH)
    _empty = not _c.execute("SELECT 1 FROM notes UNION SELECT 1 FROM time_entries UNION SELECT 1 FROM tasks LIMIT 1").fetchone()
    _done = (_c.execute("SELECT value FROM settings WHERE key='starter_imported'").fetchone() or [""])[0]
    if _empty and not _done:
        with app.app_context():
            import_starter(_c, overwrite_settings=True)
    _c.close()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)
