"""Calendar sync: reads a published Outlook/Teams ICS link and stores meeting titles and times.

Only title, start, end, location and an "online" flag are kept. Descriptions, attendees and
organiser details are never stored.
"""
import re
import sqlite3
import threading
import time
import urllib.request
from datetime import date, datetime, timedelta

import icalendar
import recurring_ical_events

WINDOW_PAST_DAYS = 14
WINDOW_AHEAD_DAYS = 56          # 8 weeks
POLL_SECONDS = 15 * 60
MAX_BYTES = 20 * 1024 * 1024
ONLINE_RE = re.compile(r"teams\.microsoft\.com|microsoft teams|zoom\.us|meet\.google\.com|webex", re.I)

_lock = threading.Lock()


def _to_local(value, tz):
    """Return (iso string, all_day) in the app's time zone."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=tz)
        return value.astimezone(tz).strftime("%Y-%m-%dT%H:%M"), False
    if isinstance(value, date):
        return value.isoformat(), True
    return None, False


def _key(component, tz, recurring_uids):
    uid = str(component.get("UID", "")) or str(component.get("SUMMARY", ""))
    if uid not in recurring_uids:
        return uid  # one-off meeting: same row even if it moves
    rid = component.get("RECURRENCE-ID")
    ref = rid.dt if rid is not None else component.get("DTSTART").dt
    if isinstance(ref, datetime):
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=tz)
        ref = ref.astimezone(tz).strftime("%Y%m%dT%H%M")
    else:
        ref = ref.isoformat()
    return f"{uid}|{ref}"


def _label_base(title, start):
    d = datetime.fromisoformat(start) if "T" in start else datetime.combine(date.fromisoformat(start), datetime.min.time())
    return f"{title} ({d.day} {d.strftime('%b')})"


def relabel(conn):
    """Give every event a unique, readable [[link]] label such as 'Design huddle (9 Dec)'."""
    rows = conn.execute("SELECT id, title, start, label FROM events ORDER BY start, id").fetchall()
    seen = {}
    for rid, title, start, old in rows:
        base = _label_base(title or "Meeting", start)
        if base.lower() in seen:
            t = datetime.fromisoformat(start) if "T" in start else None
            base = base[:-1] + (f", {t.strftime('%-I:%M%p').lower()})" if t else f", {rid})")
            if base.lower() in seen:
                base = base[:-1] + f" #{rid})"
        seen[base.lower()] = rid
        if old == base:
            continue
        conn.execute("UPDATE events SET label=? WHERE id=?", (base, rid))
        if old:  # keep [[links]] working when a meeting moves
            for table, col in (("notes", "body"), ("tasks", "notes"), ("contacts", "notes")):
                for oid, text in conn.execute(f"SELECT id, {col} FROM {table} WHERE {col} LIKE ?", (f"%[[{old}%",)).fetchall():
                    new = text.replace(f"[[{old}]]", f"[[{base}]]").replace(f"[[{old}|", f"[[{base}|")
                    if new != text:
                        conn.execute(f"UPDATE {table} SET {col}=? WHERE id=?", (new, oid))


def fetch(url):
    url = url.strip()
    if url.lower().startswith("webcal://"):
        url = "https://" + url[9:]
    req = urllib.request.Request(url, headers={"User-Agent": "contract-hub/1.0 (calendar sync)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Calendar file is too large")
    return data


def sync(db_path, tz, url, today):
    """Fetch, expand and store events. Returns (count, message)."""
    if not url:
        return 0, "No calendar link set"
    with _lock:
        cal = icalendar.Calendar.from_ical(fetch(url))
        start = today - timedelta(days=WINDOW_PAST_DAYS)
        end = today + timedelta(days=WINDOW_AHEAD_DAYS)
        recurring_uids = {str(c.get("UID", "")) for c in cal.walk("VEVENT")
                          if c.get("RRULE") or c.get("RDATE") or c.get("RECURRENCE-ID")}
        occurrences = recurring_ical_events.of(cal).between(start, end)
        conn = sqlite3.connect(db_path, timeout=15)
        try:
            stamp = datetime.now(tz).isoformat(timespec="seconds")
            seen = set()
            for comp in occurrences:
                if comp.name != "VEVENT":
                    continue
                if str(comp.get("STATUS", "")).upper() == "CANCELLED":
                    continue
                title = str(comp.get("SUMMARY", "")).strip() or "Busy"
                if title.lower().startswith("canceled:") or title.lower().startswith("cancelled:"):
                    continue
                s_iso, all_day = _to_local(comp.get("DTSTART").dt, tz)
                e_raw = comp.get("DTEND")
                e_iso = _to_local(e_raw.dt, tz)[0] if e_raw is not None else s_iso
                location = str(comp.get("LOCATION", "")).strip()
                desc = str(comp.get("DESCRIPTION", ""))
                online = 1 if (ONLINE_RE.search(location) or ONLINE_RE.search(desc)
                               or comp.get("X-MICROSOFT-SKYPETEAMSMEETINGURL")) else 0
                if ONLINE_RE.search(location):
                    location = ""   # a Teams link isn't a place
                recurring = 1 if str(comp.get("UID", "")) in recurring_uids else 0
                key = _key(comp, tz, recurring_uids)
                seen.add(key)
                conn.execute(
                    "INSERT INTO events(ev_key, uid, title, start, end, all_day, location, online, recurring, cancelled, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,0,?) ON CONFLICT(ev_key) DO UPDATE SET title=excluded.title, "
                    "start=excluded.start, end=excluded.end, all_day=excluded.all_day, location=excluded.location, "
                    "online=excluded.online, recurring=excluded.recurring, cancelled=0, updated_at=excluded.updated_at",
                    (key, str(comp.get("UID", "")), title, s_iso, e_iso, int(all_day), location, online, recurring, stamp))
            # Anything in the window that's no longer in the feed was deleted or moved out
            lo, hi = start.isoformat(), (end + timedelta(days=1)).isoformat()
            for rid, key, note_id in conn.execute(
                    "SELECT id, ev_key, note_id FROM events WHERE start >= ? AND start < ?", (lo, hi)).fetchall():
                if key in seen:
                    continue
                if note_id:
                    conn.execute("UPDATE events SET cancelled=1, updated_at=? WHERE id=?", (stamp, rid))
                else:
                    conn.execute("DELETE FROM events WHERE id=?", (rid,))
            relabel(conn)
            msg = f"Synced {len(seen)} meeting{'s' if len(seen) != 1 else ''}"
            for k, v in (("ics_last_sync", stamp), ("ics_last_status", msg), ("ics_last_ok", "1")):
                conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
            conn.commit()
            return len(seen), msg
        finally:
            conn.close()


def record_error(db_path, tz, err):
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        stamp = datetime.now(tz).isoformat(timespec="seconds")
        msg = f"Sync failed: {err}"[:300]
        for k, v in (("ics_last_sync", stamp), ("ics_last_status", msg), ("ics_last_ok", "0")):
            conn.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
        conn.commit()
    finally:
        conn.close()


def run_safely(db_path, tz):
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        row = conn.execute("SELECT value FROM settings WHERE key='ics_url'").fetchone()
    finally:
        conn.close()
    url = row[0] if row else ""
    if not url:
        return None
    try:
        return sync(db_path, tz, url, datetime.now(tz).date())
    except Exception as e:  # network, parse, anything: log it in Settings and carry on
        record_error(db_path, tz, e.__class__.__name__ if not str(e) else str(e))
        return None


_started = False


def start_background(db_path, tz):
    global _started
    if _started:
        return
    _started = True

    def loop():
        time.sleep(20)
        while True:
            run_safely(db_path, tz)
            time.sleep(POLL_SECONDS)

    threading.Thread(target=loop, name="calendar-sync", daemon=True).start()
