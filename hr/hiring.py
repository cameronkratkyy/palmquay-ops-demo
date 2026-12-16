"""Palmquay hiring (fictional company, sample records): requisition intake, interview scheduling, interview kits and debriefs, offers,
and new-hire paperwork. A plain script with no AI model in it. It reads hr/rules.json, hr/team.md, hr/question-bank.md, hr/templates.md,
and hr/inputs/, and nothing else; it writes hr/out/ and adds one row per step to audit/hiring-log.csv (each row linked to the one before, so an edited row shows).

It drafts, checks, and proposes. It never ranks, scores, or compares candidates, never decides, and never sends, schedules, or signs:
the people in hr/team.md do. The rules a person relies on are in hr/CLAUDE.md.

    python -I -X utf8 hr/hiring.py                       every step, one log row each
    python -I -X utf8 hr/hiring.py --step schedule       one step (hire-intake, schedule, interview-kit, offer, new-hire)
Options: --root DIR · --out DIR · --no-log
"""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys

ARGS = sys.argv[1:]


def shown_dir(path):
    """The folder as a path from the repo when it is on the same drive; the full path when it isn't (Windows can't relate two drives)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def opt(name, default=None):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


ROOT = opt("--root", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = opt("--out", os.path.join(ROOT, "hr", "out"))
LOG = os.path.join(ROOT, "audit", "hiring-log.csv")
CHAIN = os.path.join(ROOT, "audit", "hiring-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"
QUIET = "DRAFTED for a person; nothing sent, scheduled, decided, or signed"
STEPS = {"hire-intake": "hire_intake_round", "schedule": "schedule_round", "interview-kit": "interview_kit_round", "offer": "offer_round", "new-hire": "new_hire_round"}
WEEKDAY = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTH = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
# Field names that would hold protected-trait data. None may appear in an input header or a requisition field; the run stops if one does.
NO_FIELDS = ("dob", "birth", "birthday", "birthdate", "age", "gender", "sex", "race", "ethnicity", "religion", "marital", "national origin", "citizenship",
             "disability", "veteran", "pregnancy", "photo", "ssn", "social security")
# Output key names that would rank or score people. The run stops before writing if one appears.
NO_KEYS = ("rank", "ranks", "ranked", "ranking", "score", "scores", "scored", "total_score", "total_rating", "rating_total", "average", "average_rating", "avg",
           "fit", "fit_score", "best", "best_fit", "match", "match_score", "percentile", "shortlist", "shortlisted", "overall", "overall_rating")


def src(*parts):
    return os.path.join(ROOT, "hr", *parts)


def text(*parts):
    return open(src(*parts), encoding="utf-8").read()


def table(name):
    """A CSV from hr/inputs; stops if the rows read don't equal the non-blank lines (a dropped or merged line)."""
    raw = text("inputs", name)
    rows = list(csv.DictReader(io.StringIO(raw)))
    lines = sum(1 for line in raw.splitlines()[1:] if line.strip())
    if len(rows) != lines:
        raise SystemExit(f"stop: {name} read {len(rows)} rows from {lines} lines")
    return rows


def day(s):
    return dt.date.fromisoformat(s)


def half_up(a, b):
    return None if b == 0 else int(a * 100 / b + 0.5)


# ------------------------------------------------------------------ load ------------------------------------------------------------------
RULES = json.loads(text("rules.json"))
CODE_TEXT = {}
for _sec in RULES.values():
    if isinstance(_sec, dict) and isinstance(_sec.get("codes"), dict):
        CODE_TEXT.update(_sec["codes"])


def plain_codes(codes):
    # Each code's plain meaning from hr/rules.json (its first clause), with the code after it for the record.
    return "; ".join(f"{CODE_TEXT.get(c, c).split(';')[0]} ({c})" for c in codes)
STATUS = day(RULES["status_date"])
HOLIDAYS = set(RULES["holidays"])
HR = RULES["hr_role"]
SCHED = RULES["scheduling"]
ZONES = SCHED["zones_from_eastern_hours"]
PANELS = SCHED["panel"]

TEAM = {}
for line in text("team.md").splitlines():
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cells) == 4 and cells[0] in RULES["roles"]:
        TEAM[cells[0]] = {"name": cells[1], "email": cells[3]}


def person(role):
    return f'{TEAM[role]["name"]} ({role})'


def workday(d):
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def add_workdays(d, n):
    while n > 0:
        d = d + dt.timedelta(days=1)
        if workday(d):
            n -= 1
    return d


def workday_before(d):
    d = d - dt.timedelta(days=1)
    while not workday(d):
        d = d - dt.timedelta(days=1)
    return d


def workdays_from(a, b):
    """Business days after a, up to and including b."""
    n, d = 0, a
    while d < b:
        d = d + dt.timedelta(days=1)
        n += workday(d)
    return n


def hm(s):
    return int(s[:2]) * 60 + int(s[3:])


def hhmm(m):
    return "%02d:%02d" % divmod(m, 60)


def long_date(d):
    d = day(d) if isinstance(d, str) else d
    return f"{WEEKDAY[d.weekday()]}, {MONTH[d.month - 1]} {d.day}"


def clock12(m):
    h, mm = divmod(m, 60)
    return f"{12 if h % 12 == 0 else h % 12}:{mm:02d} {'AM' if h < 12 else 'PM'}"


def spoken(slot, zone="Eastern"):
    """'2026-11-18 10:00' -> 'Wednesday, November 18 at 10:00 AM Eastern (9:00 AM Central, your time)' for a candidate in Central."""
    d, t = slot.split(" ")
    out = f"{long_date(d)} at {clock12(hm(t))} Eastern"
    if zone != "Eastern":
        out += f" ({clock12(hm(t) + 60 * ZONES[zone])} {zone}, your time)"
    return out


def money(cents):
    return f"${cents / 100:,.2f}"


def requisition(fname):
    t = text("inputs", "requisitions", fname)
    fields = dict(re.findall(r"^\| (?!Field \|)(?!-)([^|]+?) \| ([^|]*?) \|$", t, re.M))
    musts = re.findall(r"^- (M\d+): (.+)$", t, re.M)
    words = t.split("## In the manager's words", 1)[1].strip() if "## In the manager's words" in t else ""
    cents = [int(a) * 100 + int(b) for a, b in re.findall(r"\$(\d+)\.(\d{2})", fields.get("Pay range", ""))]
    return {"id": fname[:-3], "fields": fields, "musts": musts, "words": words, "cents": cents, "text": t}


REQS = {r["id"]: r for r in (requisition(f) for f in sorted(os.listdir(src("inputs", "requisitions"))) if f.endswith(".md"))}
CANDS = {c["id"]: c for c in table("candidates.csv")}
EVENTS = table("events.csv")
BUSY = table("calendars.csv")
AVAIL = table("availability.csv")
CARDS = table("scorecards.csv")
ASKS = table("offer-requests.csv")
HIRES = table("new-hires.csv")
PAPERS = table("paperwork.csv")
BANK = dict(re.findall(r"^- (REQ-\d+\.M\d+): (.+)$", text("question-bank.md"), re.M))
SCALE = re.findall(r"^- ([1-4]: .+)$", text("question-bank.md"), re.M)
NEVER = re.findall(r"^- (.+)$", text("question-bank.md").split("## Never asked, of anyone", 1)[1].split("\n## ", 1)[0], re.M)
if not NEVER or not SCALE:
    raise SystemExit("stop: the question bank's rating scale or never-asked list didn't read")
TEMPLATES = {}
for code, subject, body in re.findall(r"^\[(T-[A-Z]+)\] Subject: (.+)\n((?:.+\n?)+?)(?=\n\[|\Z)", text("templates.md"), re.M):
    TEMPLATES[code] = (subject.strip(), body.strip())
SIGNATURE = re.search(r"^\[Sig\] (.+)$", text("templates.md"), re.M).group(1)

PROTECTED_FOUND = []
for header in [line.split("\n", 1)[0] for line in (text("inputs", f) for f in ("candidates.csv", "events.csv", "calendars.csv", "availability.csv", "scorecards.csv",
                                                                               "offer-requests.csv", "new-hires.csv", "paperwork.csv"))]:
    for field in header.split(","):
        if field.replace("_", " ").lower() in NO_FIELDS:
            PROTECTED_FOUND.append(field)
if PROTECTED_FOUND:
    raise SystemExit(f"stop: the fields {PROTECTED_FOUND} would hold protected-trait data; take them out of the input")


def fill(template, values):
    subject, body = TEMPLATES[template]
    for key, value in values.items():
        subject, body = subject.replace(f"[{key}]", value), body.replace(f"[{key}]", value)
    left = re.findall(r"\[[a-z ]+\]", subject + body)
    if left:
        raise SystemExit(f"stop: {template} left blank: {left}")
    return subject, body


def first_name(c):
    return CANDS[c]["name"].split()[0]


# --------------------------------------------------------------- the event log ---------------------------------------------------------------
by_cand = {}
for e in EVENTS:
    if e["candidate"]:
        by_cand.setdefault(e["candidate"], []).append(e)


def find(c, kind, last=True):
    hits = [e for e in by_cand.get(c, []) if e["event"] == kind]
    return (hits[-1] if last else hits[0]) if hits else None


# stage after every event, each requisition's state after every event
stage_now, stage_since, cand_history = {}, {}, {c: [] for c in CANDS}
req_track = {r: {"flags": set(), "offers_out": set(), "filled": 0, "history": [], "filled_on": None} for r in REQS}
events_out = []
for e in EVENTS:
    c, r, kind = e["candidate"], e["req"], e["event"]
    t = req_track[r]
    t["flags"].add({"Requisition submitted": "submitted", "Requisition approved": "approved", "Posted": "posted", "Interview scheduled": "interviewing"}.get(kind, ""))
    if kind == "Offer sent":
        t["offers_out"].add(c)
    if kind == "Offer accepted":
        t["offers_out"].discard(c)
        t["filled"] += 1
    headcount = int(REQS[r]["fields"]["Headcount"])
    for state, test in (("Filled", t["filled"] >= headcount), ("Offer out", bool(t["offers_out"])), ("Interviewing", "interviewing" in t["flags"]),
                        ("Posted", "posted" in t["flags"]), ("Approved", "approved" in t["flags"]), ("Submitted", True)):
        if test:
            break
    if not t["history"] or (t["history"][-1][1], t["history"][-1][2]) != (state, t["filled"]):
        t["history"].append([e["id"], state, t["filled"]])
        if state == "Filled" and t["filled_on"] is None:
            t["filled_on"] = e["date"]
    after = None
    if c:
        if kind in RULES["stages"]:
            stage_now[c], stage_since[c] = RULES["stages"][kind], e["date"]
        after = stage_now.get(c)
        cand_history[c].append([e["id"], after])
    events_out.append({"id": e["id"], "date": e["date"], "req": r, "candidate": c or None, "event": kind, "actor": e["actor"], "stage_after": after,
                       "slot": e["slot"] or None, "note": e["note"] or None})


# ------------------------------------------------------------- requisition intake -------------------------------------------------------------
TERMS = RULES["wording"]["terms"]


def wording_hits(t):
    found = []
    for pattern, label in TERMS:
        if re.search(pattern, t, re.I) and label not in found:
            found.append(label)
    return found


intake = {}
for r, q in REQS.items():
    terms = wording_hits(q["text"])
    missing = [f for f in RULES["requisition"]["required_fields"] if not q["fields"].get(f)]
    low = q["cents"][0] if q["cents"] else 0
    codes = sorted((["WORDING"] if terms else []) + (["MISSING_FIELD"] if missing else []) + (["RANGE_BELOW_MIN_WAGE"] if low < RULES["requisition"]["min_wage_cents"] else []))
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", q["words"]) if s]
    flagged = [[s, wording_hits(s)] for s in sentences if wording_hits(s)]
    intake[r] = {"status": "HELD" if codes else "CLEAR", "codes": codes, "terms": terms, "missing_fields": missing, "flagged_sentences": flagged,
                 "kept_words": " ".join(s for s in sentences if not wording_hits(s))}


# ------------------------------------------------------------------ scorecards ------------------------------------------------------------------
held = {e["id"]: e for e in EVENTS if e["event"] == "Interview held"}
cards = {}
for row in CARDS:
    key = (row["interview"], row["interviewer"])
    cards.setdefault(key, {"candidate": row["candidate"], "submitted": row["submitted"], "rows": []})["rows"].append(row)
card_rows, late, missing_cards, protected = [], [], [], []
for (iv, role), v in sorted(cards.items()):
    due = add_workdays(day(held[iv]["date"]), RULES["due"]["scorecard_business_days"])
    on_time = day(v["submitted"]) <= due
    card_rows.append([iv, v["candidate"], role, held[iv]["date"], due.isoformat(), v["submitted"], on_time])
    if not on_time:
        late.append([v["candidate"], role, due.isoformat(), v["submitted"]])
    for row in sorted(v["rows"], key=lambda x: x["must_have"]):
        for sentence in re.split(r"(?<=\.)\s+", row["evidence"]):
            if wording_hits(sentence):
                protected.append([v["candidate"], role, row["must_have"], sentence])
for iv, e in sorted(held.items()):
    due = add_workdays(day(e["date"]), RULES["due"]["scorecard_business_days"])
    for role in PANELS[e["req"]]:
        if (iv, role) not in cards and due < STATUS:
            missing_cards.append([e["candidate"], role, due.isoformat()])
decided_early = []
for e in EVENTS:
    if e["event"] == "Offer decided":
        h = find(e["candidate"], "Interview held")
        if h:
            dates = [cards[(h["id"], role)]["submitted"] if (h["id"], role) in cards else "9999-12-31" for role in PANELS[e["req"]]]
            if max(dates) > e["date"]:
                decided_early.append([e["candidate"], e["date"], max(dates)])
n_on_time = sum(1 for x in card_rows if x[6])

# -------------------------------------------------------------------- offers --------------------------------------------------------------------
offers = {}
for a in ASKS:
    c, r = a["candidate"], a["req"]
    pay = int(round(float(a["hourly_pay"]) * 100))
    low, top = REQS[r]["cents"]
    over = pay - top if pay > top else 0
    tier = RULES["offers"]["above_range"] if over else RULES["offers"]["within_range"]
    signed = [e["actor"] for e in by_cand.get(c, []) if e["event"] == "Offer approved"]
    if find(c, "Offer accepted"):
        status = "ACCEPTED"
    elif find(c, "Offer sent"):
        status = "SENT"
    elif all(x in signed for x in tier):
        status = "APPROVED"
    else:
        status = "HELD"
    codes = []
    if any(x[0] == c for x in decided_early):
        codes.append("DECISION_BEFORE_SCORECARDS")
    if over:
        codes.append("OVER_RANGE")
    offers[c] = {"name": CANDS[c]["name"], "req": r, "decided": a["date"], "start": a["start_date"], "pay_cents": pay, "range": [low, top], "over_cents": over,
                 "yearly_over_cents": over * RULES["offers"]["hours_per_year"], "approvers": tier, "approved_by": signed, "status": status, "codes": sorted(codes),
                 "pay": money(pay), "yearly_over": money(over * RULES["offers"]["hours_per_year"]), "note": a["note"] or None}

# ------------------------------------------------------------------ scheduling ------------------------------------------------------------------
busy = {}
for b in BUSY:
    busy.setdefault((b["person"], b["date"]), []).append((hm(b["start"]), hm(b["end"]), b["what"]))


def clash(role, date, start):
    for s, e, what in busy.get((role, date), []):
        if start < e and start + SCHED["length_minutes"] > s:
            return what
    return None


conflicts = []
for c in sorted(stage_now):
    if stage_now[c] != "Interview scheduled":
        continue
    e = find(c, "Interview scheduled")
    date, at = e["slot"].split(" ")
    if day(date) > STATUS:
        for role in [x.strip() for x in e["panel"].split(";")]:
            what = clash(role, date, hm(at))
            if what:
                conflicts.append([c, e["id"], e["slot"], role, what])
to_book = sorted({c for c in stage_now if stage_now[c] == "Moved to interview"} | {x[0] for x in conflicts}, key=lambda c: (find(c, "Advanced")["date"], c))
window, d = [], STATUS
while len(window) < SCHED["window_business_days"]:
    d = add_workdays(d, 1)
    if workdays_from(STATUS, d) >= SCHED["notice_business_days"]:
        window.append(d.isoformat())
starts = [m for m in range(hm(SCHED["day_start"]), hm(SCHED["day_end"]) - SCHED["length_minutes"] + 1, SCHED["length_minutes"]) if hhmm(m) not in SCHED["no_start"]]
held_slots, proposals = [], {}


def open_slots(c, convert):
    hours = [(a["date"], hm(a["start"]) - (60 * ZONES[a["zone"]] if convert else 0), hm(a["end"]) - (60 * ZONES[a["zone"]] if convert else 0)) for a in AVAIL if a["candidate"] == c]
    found = []
    for date in window:
        for m in starts:
            slot = f"{date} {hhmm(m)}"
            fits = any(hd == date and s <= m and m + SCHED["length_minutes"] <= e for hd, s, e in hours)
            if fits and slot not in held_slots and not any(clash(role, date, m) for role in PANELS[CANDS[c]["req"]]):
                found.append(slot)
    return found


for c in to_book:
    zone = next((a["zone"] for a in AVAIL if a["candidate"] == c), "Eastern")
    slots = open_slots(c, True)
    pick = slots[0] if slots else None
    naive = None
    if zone != "Eastern":
        misread = open_slots(c, False)
        naive = misread[0] if misread and misread[0] != pick else None
    their = None
    if pick:
        held_slots.append(pick)
        their = f"{pick[:10]} {hhmm(hm(pick[11:]) + 60 * ZONES[zone])}"
    kind = "reschedule" if any(x[0] == c for x in conflicts) else "new"
    proposals[c] = {"slot": pick, "backups": slots[1:1 + SCHED["backups"]], "zone": zone, "their_slot": their, "kind": kind, "naive_slot": naive,
                    "when": spoken(pick, zone) if pick else None, "panel": PANELS[CANDS[c]["req"]], "file": f"invite-{c}.md"}
tts = []
for c in CANDS:
    a, s = find(c, "Advanced", last=False), find(c, "Interview scheduled", last=False)
    if a and s:
        n = workdays_from(day(a["date"]), day(s["date"]))
        tts.append([c, a["date"], s["date"], n, n <= RULES["due"]["schedule_business_days"]])
tts.sort(key=lambda x: (x[1], x[0]))
spans = sorted(x[3] for x in tts)

# ------------------------------------------------------------------ new hires ------------------------------------------------------------------
NH = RULES["new_hire"]
hires = {}
for h in HIRES:
    first = day(h["first_day"])
    due_by = {"first_day": first, "i9_section2": add_workdays(first, NH["i9_section2_business_days"]), "fair_housing": first + dt.timedelta(days=NH["fair_housing_days"]),
              "before_first_day": workday_before(first), "new_hire_report": first + dt.timedelta(days=NH["new_hire_report_days"])}
    needed = NH["items_all"] + NH["items_by_title"].get(h["title"], []) + (NH["items_if_drives"] if h["drives_company_van"] == "yes" else [])
    got = {p["item"]: p for p in PAPERS if p["new_hire"] == h["id"]}
    items, codes = [], []
    for name, when in needed:
        due = due_by[when]
        p = got.get(name)
        if p is None:
            state = "late" if due < STATUS else "open"
            if state == "late":
                codes.append("I9_SECTION2_OVERDUE" if name == "I-9 Section 2" else "ITEM_OVERDUE")
            items.append([name, due.isoformat(), None, state])
            continue
        state = "in"
        if name == "Direct deposit":
            holder = p["detail"].split("Account holder:", 1)[-1].strip()
            if holder != h["legal_name"]:
                state = "mismatch"
                codes.append("NAME_MISMATCH")
        if name == "Driver's license":
            expires = day(re.search(r"\d{4}-\d{2}-\d{2}", p["detail"]).group(0))
            if expires < STATUS:
                state = "expired"
                codes.append("LICENSE_EXPIRED")
            elif (expires - STATUS).days <= NH["license_window_days"]:
                state = "expiring"
                codes.append("LICENSE_EXPIRING_30D")
        items.append([name, due.isoformat(), p["received"], state])
    states = {i[3] for i in items}
    status = "BLOCKED" if states & {"late", "mismatch", "expired"} else ("HOLD" if states & {"open", "expiring"} else "READY")
    lic = next((p["detail"] for p in PAPERS if p["new_hire"] == h["id"] and p["item"] == "Driver's license"), None)
    hires[h["id"]] = {"candidate": h["candidate"], "name": h["legal_name"], "title": h["title"], "req": h["req"], "first_day": h["first_day"],
                      "status": status, "codes": sorted(set(codes)), "items": items, "license_expires": re.search(r"\d{4}-\d{2}-\d{2}", lic).group(0) if lic else None}

# ------------------------------------------------------------------ next steps ------------------------------------------------------------------
RULE_TEXT = {code: (why, step) for code, why, step in RULES["next_step_rules"]}
NH_RULES = {"N0": ("Every item is in and valid", "Nothing to chase"),
            "N1": ("A required item or HR task is past its due date", "The HR Generalist finishes the late HR tasks and chases the new hire's late items today (the chase draft is ready)"),
            "N2": ("The direct-deposit account holder isn't the new hire's legal name", "The HR Generalist calls the new hire at the number on their application, the business day before the first day"),
            "N3": ("Items still open, or a license expiring within 30 days", "The HR Generalist sends the chase draft before the earliest due date")}
nxt = {}


def step(rule, due, owner, table_=RULE_TEXT):
    why, action = table_[rule]
    late_by = max(0, (STATUS - due).days) if due else 0
    return {"rule": rule, "due": due.isoformat() if due else None, "overdue_days": late_by, "owner": owner, "action": action, "why": why}


for r, v in intake.items():
    if v["status"] == "HELD":
        nxt[r] = step("H1", add_workdays(day(REQS[r]["fields"]["Submitted"]), RULES["due"]["intake_business_days"]), HR)
conflicted = {x[0] for x in conflicts}
for c in sorted(stage_now):
    s, r = stage_now[c], CANDS[c]["req"]
    manager = REQS[r]["fields"]["Hiring manager"]
    o = offers.get(c)
    if s in RULES["closed_stages"]:
        nxt[c] = step("H0", None, None)
    elif s == "Not moving forward":
        nxt[c] = step("H2", add_workdays(day(find(c, "Not moving forward")["date"]), RULES["due"]["notice_business_days"]), HR)
    elif req_track[r]["filled_on"]:
        nxt[c] = step("H3", add_workdays(day(req_track[r]["filled_on"]), RULES["due"]["close_out_business_days"]), manager)
    elif s == "Interviewed" and any(m[0] == c for m in missing_cards):
        m = [m for m in missing_cards if m[0] == c][0]
        nxt[c] = step("H4", day(m[2]), m[1])
    elif s in ("Offer decided", "Offer approved"):
        waiting = [x for x in o["approvers"] if x not in o["approved_by"]]
        nxt[c] = step("H5", add_workdays(day(find(c, "Offer decided")["date"]), RULES["due"]["offer_approval_business_days"]), ", then ".join(waiting) or HR)
    elif s == "Offer sent":
        nxt[c] = step("H6", add_workdays(day(find(c, "Offer sent")["date"]), RULES["due"]["offer_follow_up_business_days"]), HR)
    elif s == "Interview scheduled":
        nxt[c] = step("H7", STATUS, HR) if c in conflicted else step("H8", workday_before(day(find(c, "Interview scheduled")["slot"][:10])), HR)
    elif s == "Moved to interview":
        nxt[c] = step("H9", add_workdays(day(find(c, "Advanced")["date"]), RULES["due"]["schedule_business_days"]), HR)
    elif s == "Screened":
        nxt[c] = step("H10", add_workdays(day(find(c, "Screen held")["date"]), RULES["due"]["screen_decision_business_days"]), manager)
    elif s == "Applied":
        nxt[c] = step("H11", add_workdays(day(CANDS[c]["applied"]), RULES["due"]["screen_business_days"]), HR)
for h, v in hires.items():
    states = [i[3] for i in v["items"]]
    if "late" in states:
        nxt[h] = step("N1", min(day(i[1]) for i in v["items"] if i[3] == "late"), HR, NH_RULES)
    elif "mismatch" in states:
        first = day(v["first_day"])
        nxt[h] = step("N2", workday_before(first) if first > STATUS else STATUS, HR, NH_RULES)
    elif any(x in ("open", "expiring", "expired") for x in states):
        nxt[h] = step("N3", min(day(i[1]) for i in v["items"] if i[3] in ("open", "expiring", "expired")), HR, NH_RULES)
    else:
        nxt[h] = step("N0", None, None, NH_RULES)
queue = {"overdue": sorted(k for k, v in nxt.items() if v["overdue_days"]), "due_today": sorted(k for k, v in nxt.items() if v["due"] == STATUS.isoformat())}

flags = {}


def flag(code, who):
    if who not in flags.setdefault(code, []):
        flags[code].append(who)


for r, v in intake.items():
    for code in v["codes"]:
        flag(code, r)
for x in conflicts:
    flag("CALENDAR_CONFLICT", x[0])
for a in AVAIL:
    if a["zone"] != SCHED["timezone"]:
        flag("TIME_ZONE", a["candidate"])
for x in late:
    flag("SCORECARD_LATE", x[0])
for x in missing_cards:
    flag("SCORECARD_MISSING", x[0])
for x in protected:
    flag("PROTECTED_NOTE", x[0])
for c, o in offers.items():
    for code in o["codes"]:
        flag(code, c)
for k, v in nxt.items():
    if v["rule"] == "H3":
        flag("OPEN_ON_FILLED_REQ", k)
for h, v in hires.items():
    for code in v["codes"]:
        flag(code, h)
flags = {code: sorted(who) for code, who in sorted(flags.items())}

# --------------------------------------------------------------------- kits ---------------------------------------------------------------------
kits = {}
for r, q in REQS.items():
    if intake[r]["status"] == "CLEAR":
        gaps = [m for m, _ in q["musts"] if f"{r}.{m}" not in BANK]
        if gaps:
            raise SystemExit(f"stop: {r} must-haves with no approved question: {gaps}")
        kits[r] = {"title": q["fields"]["Title"], "panel": PANELS[r], "must_haves": [[m, t, BANK[f"{r}.{m}"]] for m, t in q["musts"]], "file": f"kit-{r}.md"}
debrief = {}
for c in sorted(stage_now):
    if stage_now[c] in ("Interviewed", "Offer decided", "Offer approved"):
        h, dec = find(c, "Interview held"), find(c, "Offer decided")
        late_at = [role for role in PANELS[CANDS[c]["req"]] if (h["id"], role) not in cards or (dec and cards[(h["id"], role)]["submitted"] > dec["date"])]
        debrief[c] = {"interview": h["id"], "missing_at_decision": late_at, "withheld": len([x for x in protected if x[0] == c]), "file": f"debrief-{c}.md"}

# -------------------------------------------------------------------- funnel --------------------------------------------------------------------
def reached(c, kind):
    return find(c, kind) is not None


steps_ = [("Applied", None), ("Screened", "Screen held"), ("Moved to interview", "Advanced"), ("Interviewed", "Interview held"), ("Offer decided", "Offer decided"),
          ("Offer sent", "Offer sent"), ("Accepted", "Offer accepted"), ("Started", "First day")]
fstages, prev = [], None
for name, kind in steps_:
    n = len(CANDS) if kind is None else sum(reached(c, kind) for c in CANDS)
    fstages.append([name, n, None if prev is None else half_up(n, prev)])
    prev = n
approved_on = {e["req"]: e["date"] for e in EVENTS if e["event"] == "Requisition approved"}
funnel = {"stages": fstages,
          "by_source": [[s, sum(c["source"] == s for c in CANDS.values()), sum(c["source"] == s and reached(c["id"], "Advanced") for c in CANDS.values()),
                         sum(c["source"] == s and reached(c["id"], "Offer accepted") for c in CANDS.values())] for s in RULES["sources"]],
          "days_to_fill": [[e["req"], (day(e["date"]) - day(approved_on[e["req"]])).days] for e in sorted((e for e in EVENTS if e["event"] == "Offer accepted"), key=lambda e: (e["req"], e["date"]))],
          "days_open": [[r, (STATUS - day(approved_on[r])).days] for r in sorted(REQS) if r in approved_on and req_track[r]["filled"] < int(REQS[r]["fields"]["Headcount"])],
          "applied_to_accepted": [[c, (day(find(c, "Offer accepted")["date"]) - day(CANDS[c]["applied"])).days] for c in sorted(CANDS) if reached(c, "Offer accepted")]}

# ------------------------------------------------------------ by hand vs. with the system ------------------------------------------------------------
MIN = RULES["by_hand"]["minutes"]
chase = sorted(h for h, v in hires.items() if any(i[3] != "in" and i[0] not in NH["hr_items"] for i in v["items"]))
panels_set = [len(e["panel"].split(";")) for e in EVENTS if e["event"] == "Interview scheduled"] + [len(p["panel"]) for p in proposals.values()]
forms = [len(PANELS[e["req"]]) * len(REQS[e["req"]]["musts"]) for e in EVENTS if e["event"] == "Interview held"]
n_items = sum(len(v["items"]) for v in hires.values())
work = [  # [step, units, {touch: count by hand}, {touch: count with the system}]
    ["Requisition intake", len(REQS), {"check": (len(RULES["requisition"]["required_fields"]) + 2) * len(REQS)}, {"review": len(REQS)}],
    ["Interview scheduling", len(panels_set), {"email": sum(n + 2 for n in panels_set), "lookup": sum(panels_set), "check": sum(a["zone"] != SCHED["timezone"] for a in AVAIL)},
     {"draft sent": len(panels_set)}],
    ["Interview kits", sum(len(PANELS[e["req"]]) for e in EVENTS if e["event"] == "Interview held"), {"typed field": sum(forms)}, {"review": len(kits)}],
    ["Offers", len(ASKS), {"typed field": 6 * len(ASKS), "check": len(ASKS), "lookup": len(ASKS)}, {"review": len(ASKS)}],
    ["New-hire paperwork", n_items, {"check": 2 * n_items, "email": len(chase)}, {"review": len(hires), "draft sent": len(chase)}],
]


def minutes(touches):
    m = sum(MIN[k] * n for k, n in touches.items())
    return int(m) if m == int(m) else m


by_hand_steps = [[name, units, sum(bh.values()), sum(sy.values()), minutes(bh), minutes(sy)] for name, units, bh, sy in work]
by_hand = {"steps": by_hand_steps,
           "totals": {"by_hand_touches": sum(x[2] for x in by_hand_steps), "system_touches": sum(x[3] for x in by_hand_steps),
                      "by_hand_minutes": sum(x[4] for x in by_hand_steps), "system_minutes": sum(x[5] for x in by_hand_steps)},
           "minutes": MIN, "how": RULES["by_hand"]["steps"], "note": RULES["by_hand"]["_note"]}

# ------------------------------------------------------------------ the drafts ------------------------------------------------------------------
DRAFT_LINE = "Draft for the HR Generalist to review and send. Nothing has been sent, scheduled, or decided."
files = {}

for r, v in intake.items():
    if v["status"] != "HELD":
        continue
    q = REQS[r]
    lines = [f"# Intake held: {r} {q['fields']['Title']}", "", f"Draft for the HR Generalist. Nothing has been sent or posted; nothing is posted until a person approves the requisition.", "",
             f"- Requested by: {person(q['fields']['Hiring manager'])}, submitted {long_date(q['fields']['Submitted'])}",
             f"- Held for: {', '.join(v['codes'])}",
             f"- Due: {long_date(nxt[r]['due'])} (rule H1: {nxt[r]['action']})", ""]
    if v["flagged_sentences"]:
        lines += ["## Words that limit who applies", "", RULES["wording"]["source"], ""]
        lines += [f"- \"{s}\" (flagged: {', '.join(t)})" for s, t in v["flagged_sentences"]]
        lines += ["", "## The manager's words with the flagged sentences taken out", "", v["kept_words"] or "(nothing left; the manager rewrites the description)", "",
                  f"The HR Generalist rewrites the flagged sentences with the {q['fields']['Hiring manager']} in plain job terms (what the person will do and learn), then approves the requisition.", ""]
    if v["missing_fields"]:
        lines += [f"Blank required fields: {', '.join(v['missing_fields'])}", ""]
    low, top = q["cents"]
    lines += [f"Pay range {money(low)} to {money(top)} an hour: the bottom is at or above Florida's {money(RULES['requisition']['min_wage_cents'])} minimum wage.", "",
              f"The interview kit for {r} waits until the requisition is approved."]
    files[f"intake-{r}.md"] = "\n".join(lines) + "\n"

for c, p in proposals.items():
    title = REQS[CANDS[c]["req"]]["fields"]["Title"]
    names = " and ".join(f"{TEAM[x]['name']}, our {x}," for x in p["panel"])
    day_, time_ = p["when"].split(" at ", 1)
    if p["kind"] == "reschedule":
        old = find(c, "Interview scheduled")
        backups = " or ".join(spoken(b, p["zone"]) for b in p["backups"])
        subject, body = fill("T-RESCHEDULE", {"title": title, "first name": first_name(c), "old day": long_date(old["slot"][:10]), "day": day_, "time": time_,
                                             "backups": backups})
        why = [x for x in conflicts if x[0] == c][0]
        reason = f"Why: the interview booked for {spoken(old['slot'])} ({old['id']}) overlaps {TEAM[why[3]]['name']}'s calendar that day: {why[4]} (CALENDAR_CONFLICT)."
    else:
        subject, body = fill("T-INVITE", {"title": title, "first name": first_name(c), "panel names": names, "day": day_, "time": time_})
        reason = f"Why: moved to interview on {long_date(find(c, 'Advanced')['date'])}; no interview booked yet (rule H9)."
    lines = [f"# Interview time for {c} {CANDS[c]['name']} ({title})", "", DRAFT_LINE, "", reason]
    if p["zone"] != "Eastern":
        av = [a for a in AVAIL if a["candidate"] == c]
        lines.append(f"Time zone: the candidate wrote their hours in {p['zone']} time (\"{av[0]['as_written']}\"); converted to Eastern before matching the panel's calendars (TIME_ZONE). "
                     f"Read as Eastern, the first open time would have been {spoken(p['naive_slot'])}, which is {clock12(hm(p['naive_slot'][11:]) + 60 * ZONES[p['zone']])} for them, before their hours start.")
    lines += [f"Held for the panel: {', '.join(person(x) for x in p['panel'])}; both calendars are open for the hour. Backups: {', '.join(spoken(b, p['zone']) for b in p['backups']) or 'none'}.",
              "", f"To: {CANDS[c]['email']}", f"Subject: {subject}", "", body, "", SIGNATURE]
    files[f"invite-{c}.md"] = "\n".join(lines) + "\n"

for r, kit in kits.items():
    lines = [f"# Interview kit: {r} {kit['title']}", "", "Draft for the HR Generalist to review; nothing has been sent. Every candidate for this requisition gets this same kit: the same questions, in the same order, from the same panel.",
             "", f"Panel: {', '.join(person(x) for x in kit['panel'])}", "Candidate: ____________  Interviewer: ____________  Date: ____________", "",
             "## Rating scale (for every question that asks for an example)", ""] + [f"- {s}" for s in SCALE] + [
             "", "A question marked (yes or no) checks a requirement of the job: write yes or no and a short note; it isn't rated.", ""]
    for m, must, question in kit["must_haves"]:
        lines += [f"## {m}: {must}", "", f"Question: {question}", "", "A short note:" if question.startswith("(yes or no)") else "What they said (their example, in their words):", "",
                  "Answer (yes or no): ____" if question.startswith("(yes or no)") else "Rating (1 to 4): ____", ""]
    lines += ["## Never asked, of anyone", ""] + [f"- {x}" for x in NEVER] + ["", "Nobody adds the ratings up. The hiring manager reads every scorecard in the debrief and decides."]
    files[f"kit-{r}.md"] = "\n".join(lines) + "\n"

for c, dbf in debrief.items():
    r = CANDS[c]["req"]
    manager = REQS[r]["fields"]["Hiring manager"]
    iv = held[dbf["interview"]]
    rows = []
    for role in PANELS[r]:
        card = cards.get((iv["id"], role))
        if not card:
            rows.append(f"| {role} | (not in) | | |")
            continue
        for row in sorted(card["rows"], key=lambda x: x["must_have"]):
            kept = [s for s in re.split(r"(?<=\.)\s+", row["evidence"]) if not wording_hits(s)]
            note = " ".join(kept).replace("|", "/")
            if len(kept) < len(re.split(r"(?<=\.)\s+", row["evidence"])):
                note += " (1 sentence held back for the HR Generalist)"
            rows.append(f"| {role} | {row['must_have']} | {row['rating']} | {note} |")
    lines = [f"# Debrief packet: {c} {CANDS[c]['name']}, {r} {REQS[r]['fields']['Title']}", "",
             f"Draft for {person(manager)}, the hiring manager, who decides; nothing has been sent. The assistant adds nothing up and recommends no one.", "",
             f"Interview held {long_date(iv['date'])} ({iv['id']}). Scorecards, as each interviewer wrote them:", "",
             "| Interviewer | Must-have | Rating | Their notes |", "|---|---|---|---|"] + rows + [""]
    for role, mh in [(x[1], x[2]) for x in protected if x[0] == c]:
        lines.append(f"Withheld: one sentence in the {role}'s note on {mh} mentions family status, so it is left out of this packet. It is held for the HR Generalist, who reviews it with the interviewer; it plays no part in the decision.")
    dec = find(c, "Offer decided")
    if dbf["missing_at_decision"] and dec:
        came = [x[2] for x in decided_early if x[0] == c][0]
        lines.append(f"Timing: the offer was decided {long_date(dec['date'])}, before the {', '.join(dbf['missing_at_decision'])}'s scorecard came in on {long_date(came)}. "
                     "The hiring manager may want to read that late scorecard before the offer moves on.")
    files[f"debrief-{c}.md"] = "\n".join(lines) + "\n"

for c, o in offers.items():
    if o["status"] != "HELD":
        continue
    r = o["req"]
    q = REQS[r]
    manager = q["fields"]["Hiring manager"]
    subject, body = fill("T-OFFER", {"first name": first_name(c), "title": q["fields"]["Title"], "team": q["fields"]["Team"].split(",")[0],
                                     "manager": f"{TEAM[manager]['name']}, {manager}", "pay": f"{o['pay_cents'] / 100:.2f}",
                                     "schedule": q["fields"]["Schedule"][0].lower() + q["fields"]["Schedule"][1:], "start": long_date(o["start"]),
                                     "accept days": str(RULES["offers"]["accept_business_days"])})
    lines = [f"HELD: draft offer for {c} {o['name']}, {r} {q['fields']['Title']}. Not to be sent until every approval below is signed.", "",
             f"- Flags: {plain_codes(o['codes'])}"]
    if o["over_cents"]:
        lines.append(f"- Pay asked for: {o['pay']} an hour. Approved range for {r}: {money(o['range'][0])} to {money(o['range'][1])}. "
                     f"{money(o['over_cents'])} over the top, {o['yearly_over']} a year at {RULES['offers']['hours_per_year']:,} hours.")
    lines.append(f"- Approvals for this tier, in order: {', then '.join(o['approvers'])}. Signed so far: {', '.join(o['approved_by']) or 'none'}.")
    if "DECISION_BEFORE_SCORECARDS" in o["codes"]:
        came = [x[2] for x in decided_early if x[0] == c][0]
        lines.append(f"- Decided {long_date(o['decided'])}, before every scorecard was in (the last came in {long_date(came)}). See debrief-{c}.md.")
    if o["note"]:
        lines.append(f"- From the request: \"{o['note']}\"")
    lines += [""] + [f"Approved by {a}: ________ Date: ________" for a in o["approvers"]]
    lines += ["", "The letter, for the HR Generalist to send only after the approvals:", "", f"To: {CANDS[c]['email']}", f"Subject: {subject}", "", body, "", SIGNATURE]
    files[f"offer-{c}.md"] = "\n".join(lines) + "\n"

for h in chase:
    v = hires[h]
    c = v["candidate"]
    first = day(v["first_day"])
    when = f"your first day, {long_date(first)}" if first > STATUS else long_date(add_workdays(STATUS, RULES["new_hire"]["chase_by_business_days"]))
    bullets = []
    for name, due, _, state in v["items"]:
        if name in NH["hr_items"]:
            continue  # the HR Generalist's own task, never asked of the new hire
        if state == "late" and name == "I-9 Section 2":
            bullets.append(f"- {name}: please bring your documents to the office by {long_date(add_workdays(STATUS, RULES["new_hire"]["chase_by_business_days"]))} so we can finish it together (it was due {long_date(due)}).")
        elif state == "late":
            bullets.append(f"- {name}: this was due {long_date(due)}; please send it by {long_date(add_workdays(STATUS, RULES["new_hire"]["chase_by_business_days"]))}.")
        elif name == "I-9 Section 2":
            bullets.append(f"- {name}: bring your documents on your first day; we finish it together by {long_date(due)}.")
        elif state == "mismatch":
            bullets.append(f"- {name}: the account holder's name on the form doesn't match your legal name. I'll call you at the number on your application to sort it out before payroll is set up.")
        elif state == "expiring":
            bullets.append(f"- {name}: yours expires {long_date(v['license_expires'])}. The company van waits for the renewed license, so please bring it in once you have it.")
        elif state == "expired":
            bullets.append(f"- {name}: the one on file has expired. Please bring in the renewed license.")
        elif state == "open":
            bullets.append(f"- {name}: due {long_date(due)}.")
    subject, body = fill("T-CHASE", {"first name": first_name(c), "when": when, "items": "\n".join(bullets)})
    lines = [f"# New-hire paperwork: {h} {v['name']}, {v['title']}", "", DRAFT_LINE, "",
             f"Status: {v['status']}. Flags: {plain_codes(v['codes']) or 'none'}. Due next: {long_date(nxt[h]['due'])} (rule {nxt[h]['rule']}).",
             "The file holds only whether each item is in and when; no document, account, or ID number is stored here.", "",
             f"To: {CANDS[c]['email']}", f"Subject: {subject}", "", body, "", SIGNATURE]
    files[f"chase-{h}.md"] = "\n".join(lines) + "\n"

# --------------------------------------------------------------- hiring.json ---------------------------------------------------------------
cand_rows = []
for c, v in sorted(CANDS.items(), key=lambda x: (x[1]["applied"], x[0])):
    cand_rows.append({"id": c, "req": v["req"], "name": v["name"], "source": v["source"], "applied": v["applied"], "stage": stage_now[c], "since": stage_since[c],
                      "days_in_stage": (STATUS - day(stage_since[c])).days, "history": cand_history[c]})
reqs_out = {}
for r, q in REQS.items():
    t = req_track[r]
    reqs_out[r] = {"title": q["fields"]["Title"], "team": q["fields"]["Team"], "hiring_manager": q["fields"]["Hiring manager"], "headcount": int(q["fields"]["Headcount"]),
                   "pay_range": q["fields"]["Pay range"], "submitted": q["fields"]["Submitted"], "must_haves": [[m, x] for m, x in q["musts"]],
                   "intake": intake[r], "state": t["history"][-1][1], "filled": t["filled"], "history": t["history"], "filled_on": t["filled_on"]}

decision_kinds = RULES["decisions"]
by_assistant = sum(1 for e in EVENTS if e["event"] in decision_kinds and e["actor"] == RULES["assistant"])
J = {
    "about": "Sample records for a fictional company. A plain script drafts, checks, and proposes; the people named in hr/team.md decide and send.",
    "status_date": RULES["status_date"],
    "events": events_out,
    "requisitions": reqs_out,
    "candidates": cand_rows,
    "next": nxt,
    "flags": flags,
    "queue": queue,
    "today": {"overdue": len(queue["overdue"]), "due_today": len(queue["due_today"])},
    "schedule": {"conflicts": conflicts, "order": to_book, "proposals": proposals,
                 "time_to_schedule": {"rows": tts, "on_time": sum(1 for x in tts if x[4]), "total": len(tts), "on_time_pct": half_up(sum(1 for x in tts if x[4]), len(tts)),
                                      "median_business_days": spans[(len(spans) - 1) // 2] if spans else None}},
    "kits": kits,
    "kits_held": sorted(r for r, v in intake.items() if v["status"] == "HELD"),
    "scorecards": {"submitted": len(cards), "on_time": n_on_time, "on_time_pct": half_up(n_on_time, len(cards)), "late": late, "missing": missing_cards,
                   "protected": protected, "decided_before_all_in": decided_early, "cards": card_rows},
    "debrief": debrief,
    "offers": offers,
    "new_hires": hires,
    "chase_drafts": [{"new_hire": h, "file": f"chase-{h}.md"} for h in chase],
    "funnel": funnel,
    "by_hand": by_hand,
    "drafts": sorted(files),
}


def all_keys(o):
    if isinstance(o, dict):
        for k_, v_ in o.items():
            yield k_
            yield from all_keys(v_)
    elif isinstance(o, list):
        for v_ in o:
            yield from all_keys(v_)


rank_keys = [k_ for k_ in all_keys(J) if str(k_).lower() in NO_KEYS]
if rank_keys:
    raise SystemExit(f"stop: output keys that would rank people: {rank_keys}")
J["guardrails"] = {"protected_fields": len(PROTECTED_FOUND), "ranking_keys": len(rank_keys), "decisions_by_assistant": by_assistant, "notes_withheld": len(protected),
                   "wording_terms": sum(len(v["terms"]) for v in intake.values())}


def write_all():
    os.makedirs(OUT, exist_ok=True)
    for name, body in files.items():
        open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n").write(body)
    open(os.path.join(OUT, "hiring.json"), "w", encoding="utf-8", newline="\n").write(json.dumps(J, ensure_ascii=False, indent=1) + "\n")


def log(action, detail):
    lines = open(LOG, encoding="utf-8").read().rstrip("\n").split("\n") if os.path.exists(LOG) else [HEADER]
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    h = hashlib.sha256(HEADER.encode()).hexdigest()
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line).encode()).hexdigest()
        if i >= len(links) or links[i] != h:
            raise SystemExit("stop: the hiring log's chain doesn't verify")
    if not os.path.exists(LOG):
        open(LOG, "w", encoding="utf-8", newline="").write(HEADER + "\n")
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), RULES["assistant"], "hiring", action, detail, QUIET])
    line = buf.getvalue().rstrip("\n")
    prev = links[-1] if links else hashlib.sha256(HEADER.encode()).hexdigest()
    open(LOG, "a", encoding="utf-8", newline="").write(line + "\n")
    open(CHAIN, "a", encoding="utf-8", newline="").write(hashlib.sha256((prev + "\n" + line).encode()).hexdigest() + "\n")


DETAIL = {
    "hire-intake": f"{len(REQS)} requisitions: {sum(v['status'] == 'CLEAR' for v in intake.values())} clear, {len(J['kits_held'])} held "
                   + "; ".join(f"{r} {', '.join(v['codes'])} ({', '.join(v['terms'])})" for r, v in intake.items() if v["status"] == "HELD") + f"; drafts {', '.join(f for f in files if f.startswith('intake-'))}",
    "schedule": f"{len(conflicts)} calendar conflict, {len(flags.get('TIME_ZONE', []))} time zone converted, {len(proposals)} times proposed and held for the panel; "
                f"drafts {', '.join(p['file'] for p in proposals.values())}",
    "interview-kit": f"{len(kits)} kits, {len(J['kits_held'])} held; {len(cards)} scorecards, {n_on_time} on time; {len(protected)} sentence withheld for HR review; "
                     f"drafts {', '.join(sorted(f for f in files if f.startswith(('kit-', 'debrief-'))))}",
    "offer": f"{len(offers)} offers: " + ", ".join(f"{c} {o['status']}" for c, o in offers.items()) + f"; drafts {', '.join(f for f in files if f.startswith('offer-'))}",
    "new-hire": f"{len(hires)} new hires: " + ", ".join(f"{h} {v['status']}" for h, v in hires.items()) + f"; {n_items} items checked; drafts {', '.join(f for f in files if f.startswith('chase-'))}",
}

if __name__ == "__main__":
    which = opt("--step")
    if which and which not in STEPS:
        raise SystemExit(f"--step must be one of {', '.join(STEPS)}")
    write_all()
    if "--no-log" not in ARGS:
        for s in ([which] if which else list(STEPS)):
            log(STEPS[s], DETAIL[s])
    print(f"hiring: {len(EVENTS)} events, {len(CANDS)} candidates, {len(REQS)} requisitions; overdue {len(queue['overdue'])}, due today {len(queue['due_today'])}; "
          f"{len(files)} drafts in {shown_dir(OUT)}; nothing sent, scheduled, decided, or signed")
