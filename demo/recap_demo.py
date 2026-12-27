"""Offline, synthetic reference model and delivery simulator; never connects to a mailbox."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import json
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = timezone.utc

def stamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Timestamps must have an explicit offset")
    return dt.astimezone(UTC)

def iso(dt):
    return dt.astimezone(UTC).isoformat(timespec="microseconds")

def window(day, zone):
    return tuple(datetime.combine(d, time.min, ZoneInfo(zone)).astimezone(UTC)
                 for d in (day, day + timedelta(days=1)))

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def validate_source(data, required_start, end, now, ttl_hours):
    # Coverage is a source completeness assertion, not the time of its latest event.
    coverage, checked = stamp(data["coverage_through"]), stamp(data["checked_at"])
    if stamp(data["coverage_from"]) > required_start or coverage < end or checked < coverage or checked > now:
        raise ValueError("Incomplete or inconsistent source coverage")
    if now - checked > timedelta(hours=ttl_hours):
        raise ValueError("Source freshness check is stale")

SCHEMA = """
CREATE TABLE assignment(serial TEXT, site TEXT, zone TEXT, starts TEXT, ends TEXT,
  PRIMARY KEY(serial, starts));
CREATE TABLE collection(event_id TEXT PRIMARY KEY, serial TEXT, at TEXT, reason TEXT, guest_uses INTEGER);
CREATE TABLE work_order(order_id TEXT PRIMARY KEY, serial TEXT, opened TEXT, closed TEXT);
CREATE VIEW event_fact AS SELECT c.*, a.site, a.zone
  FROM collection c JOIN assignment a ON a.serial=c.serial
    AND a.starts<=c.at AND (a.ends IS NULL OR c.at<a.ends);
CREATE TABLE delivery(report_key TEXT PRIMARY KEY, status TEXT NOT NULL);
"""

def build_model(data):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    intervals = {}
    for a in data["assignments"]:
        start = stamp(a["starts"])
        end = stamp(a["ends"]) if a.get("ends") else None
        if end is not None and end <= start:
            raise ValueError("Invalid asset assignment interval")
        if not all(a.get(k) for k in ("serial", "site", "zone")):
            raise ValueError("Incomplete asset assignment")
        intervals.setdefault(a["serial"], []).append((start, end))
        db.execute("INSERT INTO assignment VALUES(?,?,?,?,?)",
                   (a["serial"], a["site"], a["zone"], iso(start), iso(end) if end else None))
    for serial, periods in intervals.items():
        periods.sort(key=lambda p:p[0])
        for previous, following in zip(periods, periods[1:]):
            if previous[1] is None or previous[1] > following[0]:
                raise ValueError("Overlapping asset assignments: " + serial)
    events = {}
    for e in data["collections"]:
        if e["reason"] not in {"Fullness","Age","Not Ready","Alert"}:
            raise ValueError("Unexpected reason")
        if type(e["guest_uses"]) is not int or e["guest_uses"] < 0:
            raise ValueError("Invalid guest uses")
        row = (e["event_id"], e["serial"], iso(stamp(e["at"])), e["reason"], e["guest_uses"])
        if row[0] in events and events[row[0]] != row:
            raise ValueError("Conflicting event identity")
        events[row[0]] = row
    db.executemany("INSERT INTO collection VALUES(?,?,?,?,?)", events.values())
    if db.execute("SELECT COUNT(*) FROM event_fact").fetchone()[0] != len(events):
        raise ValueError("Collection without exactly one effective asset assignment")
    for w in data["work_orders"]:
        opened = stamp(w["opened"])
        closed = stamp(w["closed"]) if w.get("closed") else None
        if closed and closed < opened:
            raise ValueError("Invalid work-order interval")
        if w["serial"] not in intervals:
            raise ValueError("Work order has unknown serial")
        db.execute("INSERT INTO work_order VALUES(?,?,?,?)",
                   (w["order_id"], w["serial"], iso(opened), iso(closed) if closed else None))
    return db

def summarize(data, config, now):
    zone, site = config["timezone"], config["site"]
    day = now.astimezone(ZoneInfo(zone)).date() - timedelta(days=1)
    start, end = window(day, zone)
    week_start = day - timedelta(days=(day.weekday()+1)%7)
    required_start = window(min(week_start,day-timedelta(days=1)),zone)[0]
    validate_source(data, required_start, end, now, config["max_check_age_hours"])
    with build_model(data) as db:
        if not db.execute("SELECT 1 FROM assignment WHERE site=?", (site,)).fetchone():
            raise ValueError("Unknown site")
        def events(d):
            a,b = window(d, zone)
            return db.execute("SELECT * FROM event_fact WHERE site=? AND at>=? AND at<? ORDER BY at,event_id",
                              (site,iso(a),iso(b))).fetchall()
        current, prior = events(day), events(day-timedelta(days=1))
        def fullness(rows):
            return sum(r["reason"] == "Fullness" for r in rows)
        count, previous = fullness(current), fullness(prior)
        snapshot = db.execute("SELECT serial,zone FROM assignment WHERE site=? AND starts<? AND (ends IS NULL OR ends>=?) ORDER BY serial",
                              (site,iso(end),iso(end))).fetchall()
        zones = {r["zone"]:0 for r in snapshot}
        units = {r["serial"]:0 for r in snapshot}
        hours = {str(h):{"Fullness":0,"Age":0} for h in range(24)}
        for row in current:
            zones.setdefault(row["zone"],0)
            units.setdefault(row["serial"],0)
            if row["reason"]=="Fullness":
                zones[row["zone"]]+=1
                units[row["serial"]]+=1
            if row["reason"] in {"Fullness","Age"}:
                hour=str(stamp(row["at"]).astimezone(ZoneInfo(zone)).hour)
                hours[hour][row["reason"]]+=1
        # Report open orders at the end-of-day snapshot, not at delivery time.
        orders = db.execute("""SELECT w.order_id,w.serial,w.opened FROM work_order w
          JOIN assignment a ON a.serial=w.serial
          AND a.starts<? AND (a.ends IS NULL OR a.ends>=?)
          WHERE a.site=? AND w.opened<? AND (w.closed IS NULL OR w.closed>=?)
          ORDER BY w.order_id""",(iso(end),iso(end),site,iso(end),iso(end))).fetchall()
        week = [(week_start+timedelta(days=i)) for i in range((day-week_start).days+1)]
        totals = {str(d):sum(r["reason"] in {"Fullness","Age"} for r in events(d)) for d in week}
        top = lambda items: sorted(items.items(),key=lambda item:(-item[1],item[0]))[:5]
        return {"site":site,"report_date":str(day),"timezone":zone,"window_utc":[iso(start),iso(end)],
                "fullness":count,"prior_fullness":previous,
                "fullness_change":count-previous if previous else None,
                "fullness_change_pct":round(100*(count-previous)/previous,2) if previous else None,
                "age":sum(r["reason"]=="Age" for r in current),
                "guest_uses":sum(r["guest_uses"] for r in current),
                "active_cans":len(snapshot),"highest_this_week":max(totals.values()),
                "week_totals":totals,"top_units":top(units),"top_zones":top(zones),
                "lowest_zones":sorted(zones.items(),key=lambda item:(item[1],item[0]))[:5],
                "hourly":hours,
                "open_work_orders":[dict(r) for r in orders]}

def simulate_delivery(db, key, primary, fallback):
    """Persist a claim before touching the mock provider. Unknown outcome is never retried automatically."""
    db.execute("CREATE TABLE IF NOT EXISTS delivery(report_key TEXT PRIMARY KEY,status TEXT NOT NULL)")
    try:
        db.execute("INSERT INTO delivery VALUES(?,?)",(key,"claimed"))
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        return "suppressed:"+db.execute("SELECT status FROM delivery WHERE report_key=?",(key,)).fetchone()[0]
    def attempt(provider):
        try:
            result = provider()
        except Exception:
            return "unknown"
        return result if result in {"accepted","rejected","unknown"} else "unknown"
    result = attempt(primary)
    if result == "accepted":
        status = "primary_accepted"
    elif result == "unknown":
        status = "review_required"
    else:
        backup = attempt(fallback)
        status = {"accepted":"fallback_accepted","unknown":"review_required","rejected":"failed"}[backup]
    db.execute("UPDATE delivery SET status=? WHERE report_key=?",(status,key))
    db.commit()
    return status

def main():
    here = Path(__file__).parent
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture",type=Path,default=here/"fixture.json")
    parser.add_argument("--config",type=Path,default=here/"config.json")
    parser.add_argument("--now",default="2026-12-22T10:30:00+00:00")
    parser.add_argument("--ledger",default=":memory:",help="Optional SQLite ledger to persist local mock delivery claims")
    parser.add_argument("--primary",choices=("accepted","rejected","unknown"),default="accepted")
    parser.add_argument("--fallback",choices=("accepted","rejected","unknown"),default="accepted")
    args=parser.parse_args()
    config=load(args.config)
    brief=summarize(load(args.fixture),config,stamp(args.now))
    key=brief["site"]+"|"+brief["report_date"]+"|daily-ops-recap"
    with sqlite3.connect(args.ledger) as db:
        delivery=simulate_delivery(db,key,lambda:args.primary,lambda:args.fallback)
    print(json.dumps({"brief":brief,"mock_delivery":delivery},indent=2))
if __name__=="__main__":
    main()
