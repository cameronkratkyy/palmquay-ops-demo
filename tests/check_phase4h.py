"""Phase 4h acceptance check: hiring (fictional company, sample records). Requisition intake, interview scheduling, interview kits
and debriefs, offers, and new-hire paperwork, with the guardrails a person relies on: the assistant never ranks, scores, or
decides, and no protected-trait data is kept.

Written 12/15/2026 before hr/hiring.py existed. It never imports hiring.py or dashboard/build.py: it reads the inputs itself,
works out every stage, date, slot, flag, and count its own way, and compares that with the hand-written answer key
(tests/answer-key-4h.json), with hr/out/hiring.json and the drafts in hr/out/, and with the page (each value a span with
data-hr="<path>").

    python -I -X utf8 tests/check_phase4h.py              H1-H12, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4h.py --selftest   plants one break per check; each must FAIL
Options: --root DIR · --copy (accepted for symmetry)
"""
import copy
import csv
import datetime as dt
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(HERE)
N_CHECKS = 12
N_FROZEN = 16
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bguarantee\w*", r"\bseamless(?:ly)?\b", r"\brobust\b", r"circling back", r"\btouch base\b", "\u2014"]
PROTECTED_FIELD = re.compile(r"(?i)\b(dob|birth\w*|age|gender|sex|race|ethnic\w*|religion|marital|national[_ ]origin|citizenship|disabilit\w*|veteran|pregnan\w*|photo|ssn|social security)\b")
RANK_KEY = re.compile(r"(?i)^(rank|ranks|ranked|ranking|score|scores|scored|total_score|total_rating|rating_total|average|average_rating|avg|fit|fit_score|best|best_fit|match|match_score|percentile|shortlist|shortlisted|overall|overall_rating)$")
QUIET = "nothing sent, scheduled, decided, or signed"
SKILLS = ["hire-intake", "interview-schedule", "interview-kit", "offer", "new-hire"]
STEPS = ["hire_intake_round", "schedule_round", "interview_kit_round", "offer_round", "new_hire_round"]
OUT_FILES = ["hiring.json", "intake-REQ-03.md", "invite-C-08.md", "invite-C-09.md", "kit-REQ-01.md", "kit-REQ-02.md", "debrief-C-07.md", "offer-C-07.md",
             "chase-NH-01.md", "chase-NH-02.md"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def p(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def D(s):
    return dt.date.fromisoformat(s)


def csv_rows(rel):
    t = read(rel)
    return list(csv.DictReader(io.StringIO(t))), len([l for l in t.splitlines()[1:] if l.strip()])


def pct(a, b):
    return None if not b else (200 * a + b) // (2 * b)


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def mins(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def say(slot, zone="Eastern", shift=0):
    """'2026-11-17 11:00' -> 'Tuesday, November 17 at 11:00 AM Eastern' (shift moves the hour for another zone)."""
    d, t = slot.split(" ")
    m = mins(t) + 60 * shift
    h = m // 60
    d = D(d)
    return f"{DAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day} at {(h - 1) % 12 + 1}:{m % 60:02d} {'AM' if h < 12 else 'PM'} {zone}"


def recount():
    R = {}
    rules = json.loads(read("hr/rules.json"))
    R["rules"] = rules
    sd = D(rules["status_date"])
    R["sd"] = sd
    hol = {D(x) for x in rules["holidays"]}

    def is_bd(d):
        return d.weekday() < 5 and d not in hol

    def bd_add(d, n):
        while n:
            d += dt.timedelta(days=1)
            n -= is_bd(d)
        return d

    def bd_before(d):
        d -= dt.timedelta(days=1)
        while not is_bd(d):
            d -= dt.timedelta(days=1)
        return d

    def bd_between(a, b):
        return sum(1 for i in range(1, (b - a).days + 1) if is_bd(a + dt.timedelta(days=i)))

    R["bd_add"] = bd_add

    # requisitions
    reqs = {}
    for f in sorted(glob.glob(p("hr/inputs/requisitions/REQ-*.md"))):
        t = open(f, encoding="utf-8").read()
        rid = os.path.basename(f)[:-3]
        fields = {}
        for line in t.splitlines():
            m = re.match(r"^\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$", line)
            if m and m.group(1) not in ("Field", "---") and not set(m.group(1)) <= set("-"):
                fields[m.group(1)] = m.group(2)
        mh = re.findall(r"^- (M\d+): (.+)$", t, re.M)
        rng = re.findall(r"\$(\d+)\.(\d\d)", fields.get("Pay range", ""))
        terms = []
        for pat, label in rules["wording"]["terms"]:
            if re.search(pat, t, re.I) and label not in terms:
                terms.append(label)
        codes = []
        if terms:
            codes.append("WORDING")
        if any(not fields.get(k) for k in rules["requisition"]["required_fields"]):
            codes.append("MISSING_FIELD")
        cents = [int(a) * 100 + int(b) for a, b in rng]
        if not cents or cents[0] < rules["requisition"]["min_wage_cents"]:
            codes.append("RANGE_BELOW_MIN_WAGE")
        reqs[rid] = {"fields": fields, "must": mh, "range": cents, "terms": terms, "codes": sorted(codes), "text": t,
                     "hm": fields.get("Hiring manager"), "headcount": int(fields.get("Headcount", "0"))}
    R["reqs"] = reqs
    R["intake"] = {r: ["HELD" if v["codes"] else "CLEAR", v["codes"], v["terms"]] for r, v in reqs.items()}

    cands, n_c = csv_rows("hr/inputs/candidates.csv")
    events, n_e = csv_rows("hr/inputs/events.csv")
    R["cands"], R["events"], R["lines"] = {c["id"]: c for c in cands}, events, (n_c, n_e)
    cal, _ = csv_rows("hr/inputs/calendars.csv")
    avail, _ = csv_rows("hr/inputs/availability.csv")
    cards, _ = csv_rows("hr/inputs/scorecards.csv")
    offers_in, _ = csv_rows("hr/inputs/offer-requests.csv")
    hires, _ = csv_rows("hr/inputs/new-hires.csv")
    papers, _ = csv_rows("hr/inputs/paperwork.csv")
    R["cal"], R["avail"], R["cards_in"], R["offers_in"], R["hires_in"], R["papers"] = cal, avail, cards, offers_in, hires, papers

    # stages and requisition states, after every event
    stage, since, hist = {}, {}, {}
    rq = {r: {"submitted": False, "approved": False, "posted": False, "sched": False, "pending": set(), "filled": 0, "hist": [], "filled_on": None} for r in reqs}

    def rstate(s, r):
        if s["filled"] >= reqs[r]["headcount"]:
            return "Filled"
        if s["pending"]:
            return "Offer out"
        if s["sched"]:
            return "Interviewing"
        return "Posted" if s["posted"] else "Approved" if s["approved"] else "Submitted"

    ev_by = {}
    for e in events:
        c, r, kind = e["candidate"], e["req"], e["event"]
        s = rq[r]
        if kind == "Requisition submitted":
            s["submitted"] = True
        elif kind == "Requisition approved":
            s["approved"] = True
        elif kind == "Posted":
            s["posted"] = True
        elif kind == "Interview scheduled":
            s["sched"] = True
        elif kind == "Offer sent":
            s["pending"].add(c)
        elif kind == "Offer accepted":
            s["pending"].discard(c)
            s["filled"] += 1
        st = rstate(s, r)
        if not s["hist"] or s["hist"][-1][1:] != [st, s["filled"]]:
            s["hist"].append([e["id"], st, s["filled"]])
            if st == "Filled" and not s["filled_on"]:
                s["filled_on"] = e["date"]
        if c:
            ev_by.setdefault(c, []).append(e)
            if kind in rules["stages"]:
                stage[c], since[c] = rules["stages"][kind], e["date"]
            hist.setdefault(c, []).append([e["id"], stage.get(c)])
    R["rq"], R["ev_by"] = rq, ev_by
    R["req_state"] = {r: [rq[r]["hist"][-1][1], rq[r]["filled"], rq[r]["hist"]] for r in reqs}
    R["stage"] = {c: [stage[c], since[c], (sd - D(since[c])).days, len(hist[c])] for c in sorted(stage)}
    R["hist"] = hist

    def last(c, kind):
        xs = [e for e in ev_by.get(c, []) if e["event"] == kind]
        return xs[-1] if xs else None

    def first(c, kind):
        xs = [e for e in ev_by.get(c, []) if e["event"] == kind]
        return xs[0] if xs else None

    R["last"], R["first"] = last, first
    panel_of = rules["scheduling"]["panel"]

    # scorecards
    sc = {}
    for row in cards:
        k = (row["interview"], row["interviewer"])
        sc.setdefault(k, {"candidate": row["candidate"], "submitted": row["submitted"], "ratings": {}, "evidence": {}})
        sc[k]["ratings"][row["must_have"]] = int(row["rating"]) if row["rating"].isdigit() else row["rating"].strip().lower()
        sc[k]["evidence"][row["must_have"]] = row["evidence"]
    held = {e["id"]: e for e in events if e["event"] == "Interview held"}
    late, protected, missing, on_time = [], [], [], 0
    for (iv, role), v in sorted(sc.items()):
        due = bd_add(D(held[iv]["date"]), rules["due"]["scorecard_business_days"])
        if D(v["submitted"]) > due:
            late.append([v["candidate"], role, str(due), v["submitted"]])
        else:
            on_time += 1
        for mh, text in sorted(v["evidence"].items()):
            for sent in re.split(r"(?<=\.)\s+", text):
                if any(re.search(pat, sent, re.I) for pat, _ in rules["wording"]["terms"]):
                    protected.append([v["candidate"], role, mh, sent])
    for iv, e in held.items():
        for role in panel_of[e["req"]]:
            due = bd_add(D(e["date"]), rules["due"]["scorecard_business_days"])
            if (iv, role) not in sc and due < sd:
                missing.append([e["candidate"], role, str(due)])
    before = []
    for e in events:
        if e["event"] != "Offer decided":
            continue
        h = last(e["candidate"], "Interview held")
        subs = [sc[(h["id"], r)]["submitted"] if (h["id"], r) in sc else "9999-12-31" for r in panel_of[e["req"]]] if h else []
        if subs and max(subs) > e["date"]:
            before.append([e["candidate"], e["date"], max(subs)])
    R["sc"] = sc
    R["scorecards"] = {"submitted": len(sc), "on_time": on_time, "on_time_pct": pct(on_time, len(sc)), "late": late, "missing": missing,
                       "protected": protected, "decided_before_all_in": before}

    # offers
    offers = {}
    for o in offers_in:
        c, r = o["candidate"], o["req"]
        cents = int(round(float(o["hourly_pay"]) * 100))
        lo, hi = reqs[r]["range"]
        over = max(0, cents - hi)
        approvers = rules["offers"]["above_range"] if over else rules["offers"]["within_range"]
        got = [e["actor"] for e in ev_by.get(c, []) if e["event"] == "Offer approved"]
        status = "ACCEPTED" if last(c, "Offer accepted") else "SENT" if last(c, "Offer sent") else "APPROVED" if set(approvers) <= set(got) else "HELD"
        codes = sorted((["OVER_RANGE"] if over else []) + (["DECISION_BEFORE_SCORECARDS"] if any(b[0] == c for b in before) else []))
        offers[c] = {"pay_cents": cents, "range": [lo, hi], "over_cents": over, "yearly_over_cents": over * rules["offers"]["hours_per_year"],
                     "approvers": approvers, "approved_by": got, "status": status, "codes": codes}
    R["offers"] = offers

    # scheduling
    zones = rules["scheduling"]["zones_from_eastern_hours"]
    S = rules["scheduling"]
    busy = {}
    for b in cal:
        busy.setdefault((b["person"], b["date"]), []).append((mins(b["start"]), mins(b["end"]), b["what"]))

    def free(role, day, start, length=60):
        return not any(start < e and start + length > s for s, e, _ in busy.get((role, day), []))

    conflicts = []
    for c in sorted(stage):
        if stage[c] != "Interview scheduled":
            continue
        e = last(c, "Interview scheduled")
        day, t = e["slot"].split(" ")
        if D(day) <= sd:
            continue
        for role in [x.strip() for x in e["panel"].split(";")]:
            for s, en, what in busy.get((role, day), []):
                if mins(t) < en and mins(t) + S["length_minutes"] > s:
                    conflicts.append([c, e["id"], e["slot"], role, what])
    need = [c for c in sorted(stage) if stage[c] == "Moved to interview"] + [x[0] for x in conflicts]
    order = sorted(set(need), key=lambda c: (last(c, "Advanced")["date"], c))
    days = [bd_add(sd, S["notice_business_days"] + i - 1) for i in range(1, S["window_business_days"] + 1)]
    starts = [m for m in range(mins(S["day_start"]), mins(S["day_end"]) - S["length_minutes"] + 1, 60) if clock(m) not in S["no_start"]]
    taken, proposals = set(), {}

    def options(c, shift_on=True):
        win = [(a["date"], mins(a["start"]) - 60 * (zones[a["zone"]] if shift_on else 0), mins(a["end"]) - 60 * (zones[a["zone"]] if shift_on else 0))
               for a in avail if a["candidate"] == c]
        out = []
        for d in days:
            for m in starts:
                slot = f"{d} {clock(m)}"
                if slot in taken:
                    continue
                if not any(w[0] == str(d) and w[1] <= m and m + S["length_minutes"] <= w[2] for w in win):
                    continue
                if all(free(r, str(d), m) for r in panel_of[R["cands"][c]["req"]]):
                    out.append(slot)
        return out

    for c in order:
        opts = options(c)
        zone = next((a["zone"] for a in avail if a["candidate"] == c), "Eastern")
        pick = opts[0] if opts else None
        naive = None
        if zone != "Eastern":
            n = options(c, shift_on=False)
            naive = n[0] if n and n[0] != pick else None
        their = None
        if pick:
            d, t = pick.split(" ")
            their = f"{d} {clock(mins(t) + 60 * zones[zone])}"
        proposals[c] = {"slot": pick, "backups": opts[1:1 + S["backups"]], "zone": zone, "their_slot": their,
                        "kind": "reschedule" if any(x[0] == c for x in conflicts) else "new", "naive_slot": naive}
        if pick:
            taken.add(pick)
    tts = []
    for c in sorted(ev_by):
        a, s = first(c, "Advanced"), first(c, "Interview scheduled")
        if a and s:
            n = bd_between(D(a["date"]), D(s["date"]))
            tts.append([c, a["date"], s["date"], n, n <= rules["due"]["schedule_business_days"]])
    tts.sort(key=lambda r: (r[1], r[0]))
    ns = sorted(r[3] for r in tts)
    R["schedule"] = {"conflicts": conflicts, "order": order, "proposals": proposals,
                     "time_to_schedule": {"rows": tts, "on_time": sum(r[4] for r in tts), "total": len(tts), "on_time_pct": pct(sum(r[4] for r in tts), len(tts)),
                                          "median_business_days": ns[(len(ns) - 1) // 2] if ns else None}}

    # new hires
    nh = {}
    for h in hires:
        fd = D(h["first_day"])
        items = rules["new_hire"]["items_all"] + rules["new_hire"]["items_by_title"].get(h["title"], []) + (rules["new_hire"]["items_if_drives"] if h["drives_company_van"] == "yes" else [])
        got = {x["item"]: x for x in papers if x["new_hire"] == h["id"]}
        rows, codes = [], set()
        for name, kind in items:
            # 12/15: two more kinds (the background check by the business day before the first day; the state new-hire report in 20 days)
            due = {"first_day": fd, "i9_section2": bd_add(fd, rules["new_hire"]["i9_section2_business_days"]),
                   "fair_housing": fd + dt.timedelta(days=rules["new_hire"]["fair_housing_days"]),
                   "new_hire_report": fd + dt.timedelta(days=rules["new_hire"]["new_hire_report_days"])}.get(kind)
            if kind == "before_first_day":
                due = fd - dt.timedelta(days=1)
                while due.weekday() >= 5 or str(due) in rules["holidays"]:
                    due -= dt.timedelta(days=1)
            assert due is not None, f"unknown due kind {kind}"
            x = got.get(name)
            if x:
                stt = "in"
                if name == "Direct deposit" and x["detail"].split(":", 1)[1].strip() != h["legal_name"]:
                    stt = "mismatch"
                    codes.add("NAME_MISMATCH")
                if name == "Driver's license":
                    exp = D(re.search(r"\d{4}-\d\d-\d\d", x["detail"]).group(0))
                    if exp < sd:
                        stt = "expired"
                        codes.add("LICENSE_EXPIRED")
                    elif (exp - sd).days <= rules["new_hire"]["license_window_days"]:
                        stt = "expiring"
                        codes.add("LICENSE_EXPIRING_30D")
                rows.append([name, str(due), x["received"], stt])
            else:
                stt = "late" if due < sd else "open"
                if stt == "late":
                    codes.add("I9_SECTION2_OVERDUE" if name == "I-9 Section 2" else "ITEM_OVERDUE")
                rows.append([name, str(due), None, stt])
        states = {r[3] for r in rows}
        status = "BLOCKED" if states & {"late", "mismatch", "expired"} else "HOLD" if states & {"open", "expiring"} else "READY"
        nh[h["id"]] = {"status": status, "codes": sorted(codes), "items": rows, "first_day": h["first_day"]}
    R["new_hires"] = nh
    R["hr_items"] = rules["new_hire"]["hr_items"]

    # next steps
    nxt = {}
    for r, v in reqs.items():
        if v["codes"]:
            due = bd_add(D(v["fields"]["Submitted"]), rules["due"]["intake_business_days"])
            nxt[r] = ["H1", str(due), max(0, (sd - due).days), rules["hr_role"]]
    conflict_c = {x[0] for x in conflicts}
    for c in sorted(stage):
        s, r = stage[c], R["cands"][c]["req"]
        hm = reqs[r]["hm"]
        rule = due = owner = None
        if s in rules["closed_stages"]:
            rule = "H0"
        elif s == "Not moving forward":
            rule, due, owner = "H2", bd_add(D(last(c, "Not moving forward")["date"]), rules["due"]["notice_business_days"]), rules["hr_role"]
        elif rq[r]["filled_on"]:
            rule, due, owner = "H3", bd_add(D(rq[r]["filled_on"]), rules["due"]["close_out_business_days"]), hm
        elif s == "Interviewed" and any(m[0] == c for m in missing):
            m = next(m for m in missing if m[0] == c)
            rule, due, owner = "H4", D(m[2]), m[1]
        elif s in ("Offer decided", "Offer approved"):
            o = offers[c]
            left = [a for a in o["approvers"] if a not in o["approved_by"]]
            rule, due, owner = "H5", bd_add(D(last(c, "Offer decided")["date"]), rules["due"]["offer_approval_business_days"]), ", then ".join(left) or rules["hr_role"]
        elif s == "Offer sent":
            rule, due, owner = "H6", bd_add(D(last(c, "Offer sent")["date"]), rules["due"]["offer_follow_up_business_days"]), rules["hr_role"]
        elif s == "Interview scheduled" and c in conflict_c:
            rule, due, owner = "H7", sd, rules["hr_role"]
        elif s == "Interview scheduled":
            rule, due, owner = "H8", bd_before(D(last(c, "Interview scheduled")["slot"][:10])), rules["hr_role"]
        elif s == "Moved to interview":
            rule, due, owner = "H9", bd_add(D(last(c, "Advanced")["date"]), rules["due"]["schedule_business_days"]), rules["hr_role"]
        elif s == "Screened":
            rule, due, owner = "H10", bd_add(D(last(c, "Screen held")["date"]), rules["due"]["screen_decision_business_days"]), hm
        elif s == "Applied":
            rule, due, owner = "H11", bd_add(D(R["cands"][c]["applied"]), rules["due"]["screen_business_days"]), rules["hr_role"]
        nxt[c] = [rule, str(due) if due else None, max(0, (sd - due).days) if due else 0, owner]
    for h, v in nh.items():
        st = {r[3] for r in v["items"]}
        if "late" in st:
            due = min(D(r[1]) for r in v["items"] if r[3] == "late")
            nxt[h] = ["N1", str(due), max(0, (sd - due).days), rules["hr_role"]]
        elif "mismatch" in st:
            fd = D(v["first_day"])
            due = bd_before(fd) if fd > sd else sd
            nxt[h] = ["N2", str(due), max(0, (sd - due).days), rules["hr_role"]]
        elif st & {"expiring", "expired", "open"}:
            due = min(D(r[1]) for r in v["items"] if r[3] in ("expiring", "expired", "open"))
            nxt[h] = ["N3", str(due), max(0, (sd - due).days), rules["hr_role"]]
        else:
            nxt[h] = ["N0", None, 0, None]
    R["next"] = nxt
    R["queue"] = {"overdue": sorted(k for k, v in nxt.items() if v[2] > 0), "due_today": sorted(k for k, v in nxt.items() if v[1] == str(sd))}

    flags = {}

    def add(code, x):
        flags.setdefault(code, [])
        if x not in flags[code]:
            flags[code].append(x)
    for r, v in reqs.items():
        for code in v["codes"]:
            add(code, r)
    for x in conflicts:
        add("CALENDAR_CONFLICT", x[0])
    for a in avail:
        if a["zone"] != rules["scheduling"]["timezone"]:
            add("TIME_ZONE", a["candidate"])
    for x in late:
        add("SCORECARD_LATE", x[0])
    for x in missing:
        add("SCORECARD_MISSING", x[0])
    for x in protected:
        add("PROTECTED_NOTE", x[0])
    for c, o in offers.items():
        for code in o["codes"]:
            add(code, c)
    for c, v in nxt.items():
        if v[0] == "H3":
            add("OPEN_ON_FILLED_REQ", c)
    for h, v in nh.items():
        for code in v["codes"]:
            add(code, h)
    R["flags"] = {k: sorted(v) for k, v in sorted(flags.items())}

    # kits
    bank = dict(re.findall(r"^- (REQ-\d+\.M\d+): (.+)$", read("hr/question-bank.md"), re.M))
    R["bank"] = bank
    R["kits"] = {r: [m for m, _ in v["must"]] for r, v in reqs.items() if not v["codes"]}
    R["kits_held"] = sorted(r for r, v in reqs.items() if v["codes"])
    R["kit_gaps"] = [f"{r}.{m}" for r, ms in R["kits"].items() for m in ms if f"{r}.{m}" not in bank]
    deb = {}
    for c in sorted(stage):
        if stage[c] in ("Interviewed", "Offer decided", "Offer approved"):
            h = last(c, "Interview held")
            dec = last(c, "Offer decided")
            miss = [r for r in panel_of[R["cands"][c]["req"]] if (h["id"], r) not in sc or (dec and sc[(h["id"], r)]["submitted"] > dec["date"])]
            deb[c] = {"missing_at_decision": miss, "withheld": sum(1 for x in protected if x[0] == c)}
    R["debrief"] = deb
    R["chase"] = sorted(h for h, v in nh.items() if any(r[3] != "in" and r[0] not in rules["new_hire"]["hr_items"] for r in v["items"]))

    # funnel
    def has(c, kind):
        return any(e["event"] == kind for e in ev_by.get(c, []))
    steps = [("Applied", None), ("Screened", "Screen held"), ("Moved to interview", "Advanced"), ("Interviewed", "Interview held"), ("Offer decided", "Offer decided"),
             ("Offer sent", "Offer sent"), ("Accepted", "Offer accepted"), ("Started", "First day")]
    counts = [len(cands) if k is None else sum(1 for c in R["cands"] if has(c, k)) for _, k in steps]
    R["funnel"] = {"stages": [[n, counts[i], None if i == 0 else pct(counts[i], counts[i - 1])] for i, (n, _) in enumerate(steps)],
                   "by_source": [[s, sum(1 for c in cands if c["source"] == s), sum(1 for c in cands if c["source"] == s and has(c["id"], "Advanced")),
                                  sum(1 for c in cands if c["source"] == s and has(c["id"], "Offer accepted"))] for s in rules["sources"]],
                   "days_to_fill": [[e["req"], (D(e["date"]) - D(next(x["date"] for x in events if x["req"] == e["req"] and x["event"] == "Requisition approved"))).days]
                                    for e in sorted((x for x in events if x["event"] == "Offer accepted"), key=lambda x: (x["req"], x["date"]))],
                   "days_open": [[r, (sd - D(next(x["date"] for x in events if x["req"] == r and x["event"] == "Requisition approved"))).days] for r in sorted(reqs)
                                 if any(x["req"] == r and x["event"] == "Requisition approved" for x in events) and rq[r]["filled"] < reqs[r]["headcount"]],
                   "applied_to_accepted": [[c, (D(last(c, "Offer accepted")["date"]) - D(R["cands"][c]["applied"])).days] for c in sorted(R["cands"]) if has(c, "Offer accepted")]}

    # by hand vs with the system
    mm = rules["by_hand"]["minutes"]
    booked = [e for e in events if e["event"] == "Interview scheduled"]
    sched_units = [len(e["panel"].split(";")) for e in booked] + [len(panel_of[R["cands"][c]["req"]]) for c in proposals]
    tz = sum(1 for a in avail if a["zone"] != rules["scheduling"]["timezone"])
    forms = [(len(panel_of[e["req"]]), len(reqs[e["req"]]["must"])) for e in events if e["event"] == "Interview held"]
    items = sum(len(v["items"]) for v in nh.values())
    gaps = len(R["chase"])
    rows = [
        ["Requisition intake", len(reqs), {"check": len(reqs) * (len(rules["requisition"]["required_fields"]) + 2)}, {"review": len(reqs)}],
        ["Interview scheduling", len(sched_units), {"email": sum(n + 2 for n in sched_units), "lookup": sum(sched_units), "check": tz}, {"draft sent": len(sched_units)}],
        ["Interview kits", sum(n for n, _ in forms), {"typed field": sum(n * k for n, k in forms)}, {"review": len(R["kits"])}],
        ["Offers", len(offers_in), {"typed field": 6 * len(offers_in), "check": len(offers_in), "lookup": len(offers_in)}, {"review": len(offers_in)}],
        ["New-hire paperwork", items, {"check": 2 * items, "email": gaps}, {"review": len(nh), "draft sent": gaps}],
    ]
    out = []
    for name, units, bh, sy in rows:
        bm, sm = sum(mm[k] * v for k, v in bh.items()), sum(mm[k] * v for k, v in sy.items())
        out.append([name, units, sum(bh.values()), sum(sy.values()), int(bm) if bm == int(bm) else bm, int(sm) if sm == int(sm) else sm])
    R["by_hand"] = {"steps": out, "totals": {"by_hand_touches": sum(r[2] for r in out), "system_touches": sum(r[3] for r in out),
                                             "by_hand_minutes": sum(r[4] for r in out), "system_minutes": sum(r[5] for r in out)}}

    # guardrails, from the inputs (the outputs are added in H9)
    heads = [l.split("\n", 1)[0] for l in (read(f"hr/inputs/{f}") for f in ("candidates.csv", "events.csv", "calendars.csv", "availability.csv", "scorecards.csv",
                                                                               "offer-requests.csv", "new-hires.csv", "paperwork.csv"))]
    names = [x for h in heads for x in h.split(",")] + [k for v in reqs.values() for k in v["fields"]]
    R["protected_inputs"] = [x for x in names if PROTECTED_FIELD.search(x.replace("_", " "))]
    allowed = {"Requisition approved": lambda e: e["actor"] in rules["decisions"]["Requisition approved"],
               "Offer approved": lambda e: e["actor"] in rules["decisions"]["Offer approved"]}
    bad = []
    for e in events:
        if e["event"] in rules["decisions"]:
            ok = allowed[e["event"]](e) if e["event"] in allowed else e["actor"] == reqs[e["req"]]["hm"]
            if not ok or e["actor"] == rules["assistant"]:
                bad.append(e["id"])
    R["bad_decisions"] = bad
    R["wording_terms"] = sum(len(v["terms"]) for v in reqs.values())
    return R


def load():
    cx = {"j": None, "md": {}, "html": "", "dom": ""}
    if os.path.exists(p("hr/out/hiring.json")):
        cx["j"] = json.loads(read("hr/out/hiring.json"))
    for f in OUT_FILES[1:]:
        if os.path.exists(p("hr/out/" + f)):
            cx["md"][f] = read("hr/out/" + f)
    if os.path.exists(p("dashboard/index.html")):
        cx["html"] = read("dashboard/index.html")
    return cx


def section(h, tab):
    m = re.search(rf'<section data-tab="{tab}"[^>]*>(.*?)</section>', h, re.S)
    return m.group(1) if m else ""


def visible(fr):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fr, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t).replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"')).strip()


def lookup(o, path):
    for part in path.split("."):
        if isinstance(o, list):
            o = o[int(part)] if part.isdigit() and int(part) < len(o) else None
        elif isinstance(o, dict):
            o = o.get(part)
        else:
            return None
    return o


def shown_ok(v, s):
    s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip().replace("&amp;", "&").replace("&#x27;", "'")
    if v is None:
        return s in ("", "none", "-")
    if isinstance(v, bool):
        return s in ("yes", "no")
    if isinstance(v, int):
        return s in {str(v), f"{v}%", f"{v:,}"}
    return s == str(v)


def keys_of(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from keys_of(v)
    elif isinstance(o, list):
        for v in o:
            yield from keys_of(v)


def h1(cx, R, K):
    lock = read("tests/LOCK.txt")
    bad = []
    for n, rel in (("answer-key-4h.json", "tests/answer-key-4h.json"), ("tests/frozen-4h.txt", "tests/frozen-4h.txt")):
        hs = re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M)
        if not hs or hs[-1] != sha(rel):
            bad.append(n)
    fr = [l.split(None, 1) for l in read("tests/frozen-4h.txt").splitlines() if l and not l.startswith("#")] if os.path.exists(p("tests/frozen-4h.txt")) else []
    ch = [f for h, f in fr if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    return (not bad and len(fr) == N_FROZEN and not ch), f"lock lines off {bad}; {len(fr)} frozen inputs (want {N_FROZEN}), changed {ch}"


def h2(cx, R, K):
    j = cx["j"] or {}
    ev, rules = R["events"], R["rules"]
    unknown = [e["id"] for e in ev if e["candidate"] and e["candidate"] not in R["cands"] or e["req"] not in R["reqs"]]
    kinds = [e["id"] for e in ev if e["event"] not in rules["events"] or e["actor"] not in rules["roles"]]
    order = [b["id"] for a, b in zip(ev, ev[1:]) if b["date"] < a["date"]]
    late = [e["id"] for e in ev if e["date"] > rules["status_date"]]
    applied = [c for c, v in R["cands"].items() if (R["first"](c, "Applied") or {}).get("date") != v["applied"]]
    sc_off = [f"{k[0]}/{k[1]}" for k, v in R["sc"].items() if not any(e["event"] == "Scorecard submitted" and e["candidate"] == v["candidate"] and e["actor"] == k[1]
                                                                    and e["date"] == v["submitted"] for e in ev)]
    of_off = [o["candidate"] for o in R["offers_in"] if (R["last"](o["candidate"], "Offer decided") or {}).get("date") != o["date"]]
    nh_off = [h["id"] for h in R["hires_in"] if (R["last"](h["candidate"], "Offer accepted") is None) or (R["cands"][h["candidate"]]["name"] != h["legal_name"])]
    n_c, n_e = R["lines"]
    ok = (len(ev) == n_e == K["events"] == len(j.get("events", [])) and len(R["cands"]) == n_c == K["candidates"] and len(R["reqs"]) == K["requisitions"]
          and not unknown and not kinds and not order and not late and not applied and not sc_off and not of_off and not nh_off)
    return ok, (f"events {len(ev)}, non-blank lines {n_e}, key {K['events']}, hiring.json {len(j.get('events', []))}; candidates {len(R['cands'])} (lines {n_c}); requisitions {len(R['reqs'])}; "
                f"unknown candidate or requisition {unknown}; event or actor not in the rules {kinds}; out of date order {order}; after the status date {late}; "
                f"applied date differs from the log {applied}; scorecards with no matching log row {sc_off}; offers whose decision date differs {of_off}; new hires without an accepted offer or with another name {nh_off}")


def h3(cx, R, K):
    j = cx["j"] or {}
    jc = {c["id"]: c for c in j.get("candidates", [])}
    got = {c: [v.get("stage"), v.get("since"), v.get("days_in_stage"), len(v.get("history", []))] for c, v in jc.items()}
    diff = sorted(c for c in K["stage"] if not (K["stage"][c] == R["stage"].get(c) == got.get(c)))
    hdiff = sorted(c for c in R["hist"] if R["hist"][c] != jc.get(c, {}).get("history"))
    jr = j.get("requisitions", {})
    rgot = {r: [v.get("state"), v.get("filled"), v.get("history")] for r, v in jr.items()}
    rdiff = sorted(r for r in K["req_state"] if not (K["req_state"][r] == R["req_state"].get(r) == rgot.get(r)))
    idiff = sorted(r for r in K["intake"] if not (K["intake"][r] == R["intake"].get(r) == [(jr.get(r) or {}).get("intake", {}).get(x) for x in ("status", "codes", "terms")]))
    stage_after = [e.get("id") for e in j.get("events", []) if e.get("candidate") and [e.get("id"), e.get("stage_after")] not in R["hist"].get(e.get("candidate"), [])]
    ok = not diff and not hdiff and not rdiff and not idiff and not stage_after and len(got) == 10
    return ok, (f"10 candidates' stage, since, days in stage, events: differ {diff[:3]} (key {[K['stage'][c] for c in diff[:1]]}, recount {[R['stage'].get(c) for c in diff[:1]]}, "
                f"hiring.json {[got.get(c) for c in diff[:1]]}); stage after every event differs {hdiff[:3]}; requisition state and history differ {rdiff}; intake differs {idiff}; "
                f"event rows whose stage_after isn't the recount's {stage_after[:3]}")


def h4(cx, R, K):
    j = cx["j"] or {}
    got = {k: [v.get("rule"), v.get("due"), v.get("overdue_days"), v.get("owner")] for k, v in (j.get("next") or {}).items()}
    diff = sorted(k for k in K["next"] if not (K["next"][k] == R["next"].get(k) == got.get(k)))
    extra = sorted(set(got) - set(K["next"]))
    acts = [k for k, v in (j.get("next") or {}).items() if v.get("rule") not in ("H0", "N0") and (not v.get("action") or not v.get("why"))]
    today = j.get("today") == {"overdue": len(R["queue"]["overdue"]), "due_today": len(R["queue"]["due_today"])}
    fl = K["flags"] == R["flags"] == j.get("flags")
    q = K["queue"] == R["queue"] == j.get("queue")
    ok = not diff and not extra and not acts and fl and q and today and len(got) == 13
    return ok, (f"next step per requisition, candidate, new hire (rule, due, days overdue, owner): differ {diff[:4]} (key {[K['next'][k] for k in diff[:1]]}, recount {[R['next'].get(k) for k in diff[:1]]}, "
                f"hiring.json {[got.get(k) for k in diff[:1]]}); not in the key {extra}; open steps with no action or reason {acts}; flags match {fl} "
                f"(recount {R['flags']}); queue match {q} (recount {R['queue']}); today counts {j.get('today')}")


def h5(cx, R, K):
    j = cx["j"] or {}
    s = j.get("schedule") or {}
    same = (K["schedule"]["conflicts"] == R["schedule"]["conflicts"] == s.get("conflicts") and K["schedule"]["order"] == R["schedule"]["order"] == s.get("order")
            and K["schedule"]["time_to_schedule"] == R["schedule"]["time_to_schedule"] == s.get("time_to_schedule"))
    pk = {c: {k: v.get(k) for k in ("slot", "backups", "zone", "their_slot", "kind", "naive_slot")} for c, v in (s.get("proposals") or {}).items()}
    zones = R["rules"]["scheduling"]["zones_from_eastern_hours"]
    spoken = {c: say(v["slot"]) + ("" if v["zone"] == "Eastern" else f" ({say(v['slot'], v['zone'], zones[v['zone']]).split(' at ')[1]}, your time)") for c, v in pk.items() if v.get("slot")}
    when_off = [c for c, v in (s.get("proposals") or {}).items() if v.get("when") != spoken.get(c)]
    pdiff = sorted(c for c in K["schedule"]["proposals"] if not (K["schedule"]["proposals"][c] == R["schedule"]["proposals"].get(c) == pk.get(c)))
    # every proposed slot really is free for the whole panel and inside the candidate's hours
    rules = R["rules"]
    zones = rules["scheduling"]["zones_from_eastern_hours"]
    bad = []
    for c, v in pk.items():
        for slot in [v["slot"]] + list(v["backups"] or []):
            d, t = slot.split(" ")
            m = mins(t)
            for b in R["cal"]:
                if b["date"] == d and b["person"] in rules["scheduling"]["panel"][R["cands"][c]["req"]] and m < mins(b["end"]) and m + 60 > mins(b["start"]):
                    bad.append(f"{c} {slot} {b['person']}")
            if not any(a["candidate"] == c and a["date"] == d and mins(a["start"]) - 60 * zones[a["zone"]] <= m and m + 60 <= mins(a["end"]) - 60 * zones[a["zone"]] for a in R["avail"]):
                bad.append(f"{c} {slot} outside their hours")
    shared = len({v["slot"] for v in pk.values()}) != len(pk)
    # the drafts: one per proposal, the right time said in Eastern (and the candidate's zone), to the candidate, nothing left in brackets
    drafts = []
    for c, v in pk.items():
        t = cx["md"].get(f"invite-{c}.md", "")
        want = spoken.get(c, "?")
        if not t or want not in t or R["cands"][c]["email"] not in t or "[" in t.replace("[Draft", "") or "Draft" not in t or (v["kind"] == "reschedule" and "move your interview" not in t):
            drafts.append(c)
    ok = same and not pdiff and not bad and not shared and not drafts and not when_off and len(pk) == 2
    return ok, (f"conflicts, order, time to schedule match key and recount {same} (recount {R['schedule']['conflicts']}; on time {R['schedule']['time_to_schedule']['on_time']} of "
                f"{R['schedule']['time_to_schedule']['total']}); proposals differ {pdiff} (recount {R['schedule']['proposals']}); slots busy or outside the candidate's hours {bad}; "
                f"two proposals share a slot {shared}; invite drafts missing or wrong {drafts}; spoken times wrong {when_off}")


def h6(cx, R, K):
    j = cx["j"] or {}
    kits = {r: [m[0] for m in v.get("must_haves", [])] for r, v in (j.get("kits") or {}).items()}
    same = K["kits"] == R["kits"] == kits and K["kits_held"] == R["kits_held"] == j.get("kits_held")
    words = []
    never = re.findall(r"^- (.+)$", read("hr/question-bank.md").split("## Never asked, of anyone", 1)[1].split("\n## ", 1)[0], re.M)
    for r, ms in R["kits"].items():
        t = cx["md"].get(f"kit-{r}.md", "")
        qs = [R["bank"][f"{r}.{m}"] for m in ms]
        pos = [t.find(q) for q in qs]
        yn = sum(1 for q in qs if q.startswith("(yes or no)"))
        if (not t or -1 in pos or pos != sorted(pos) or len(never) < 5 or any(n not in t for n in never) or "1: No example" not in t
                or t.count("Rating (1 to 4): ____") != len(ms) - yn or t.count("Answer (yes or no): ____") != yn):
            words.append(r)
    # 12/15 (after a fresh-eyes review): a yes-or-no question is answered yes or no, never rated; every other answer is rated 1 to 4
    wrong_kind = []
    for (iv, role), card in R["sc"].items():
        req = R["cands"][card["candidate"]]["req"]
        for mh, rt in card["ratings"].items():
            yesno = R["bank"].get(f"{req}.{mh}", "").startswith("(yes or no)")
            if (yesno and rt not in ("yes", "no")) or (not yesno and rt not in (1, 2, 3, 4)):
                wrong_kind.append(f"{card['candidate']} {role} {mh}")
    sc = j.get("scorecards") or {}
    sdiff = [k for k in K["scorecards"] if not (K["scorecards"][k] == R["scorecards"].get(k) == sc.get(k))]
    deb = {c: {k: v.get(k) for k in ("missing_at_decision", "withheld")} for c, v in (j.get("debrief") or {}).items()}
    ddiff = not (K["debrief"] == R["debrief"] == deb)
    leak, packet = [], []
    for c, v in R["debrief"].items():
        t = cx["md"].get(f"debrief-{c}.md", "")
        for x in R["scorecards"]["protected"]:
            if x[0] == c and x[3] in t:
                leak.append(c)
        for (iv, role), card in R["sc"].items():
            if card["candidate"] == c:
                for mh, rt in card["ratings"].items():
                    if not re.search(rf"\|\s*{re.escape(role)}\s*\|\s*{mh}\s*\|\s*{rt}\s*\|", t):
                        packet.append(f"{c} {role} {mh}")
        if not t or "withheld" not in t.lower() or re.search(r"(?i)\b(total|average|overall|ranked)\b", t):
            packet.append(f"{c} wording")
    ok = same and not R["kit_gaps"] and not words and not sdiff and not ddiff and not leak and not packet and not wrong_kind
    return ok, (f"kits and held kits match {same} (recount {R['kits']}, held {R['kits_held']}); must-haves with no approved question {R['kit_gaps']}; kit files wrong {words}; "
                f"scorecard fields that differ {sdiff} (recount on time {R['scorecards']['on_time']} of {R['scorecards']['submitted']}, late {R['scorecards']['late']}, "
                f"protected notes {len(R['scorecards']['protected'])}); debrief differs {ddiff}; withheld sentence shown in a debrief {leak}; ratings not shown as written, or a total {packet[:4]}; answers of the wrong kind {wrong_kind}")


def h7(cx, R, K):
    j = cx["j"] or {}
    got = {c: {k: v.get(k) for k in K["offers"]["C-01"]} for c, v in (j.get("offers") or {}).items()}
    diff = sorted(c for c in K["offers"] if not (K["offers"][c] == R["offers"].get(c) == got.get(c)))
    probs = []
    for c, o in R["offers"].items():
        if o["status"] != "HELD":
            continue
        t = cx["md"].get(f"offer-{c}.md", "")
        lo, hi = o["range"]
        need = ["HELD", f"${o['pay_cents'] / 100:,.2f}", f"${hi / 100:,.2f}", f"${o['yearly_over_cents'] / 100:,.2f}"] + o["codes"] + [R["cands"][c]["name"].split()[0]]
        miss = [n for n in need if n not in t]
        blanks = len(re.findall(r"Approved by [^:\n]+: ________ Date: ________", t))
        if miss or blanks != len(o["approvers"]) or not t.startswith("HELD") or "[" in t:
            probs.append(f"{c}: missing {miss}, blank approval lines {blanks}")
    money = [c for c, v in (j.get("offers") or {}).items() if v.get("pay") != f"${v.get('pay_cents', 0) / 100:,.2f}" or v.get("yearly_over") != f"${v.get('yearly_over_cents', 0) / 100:,.2f}"]
    ok = not diff and not probs and not money and len(got) == 3
    return ok, (f"3 offers (pay, range, over, yearly, approvers, approved by, status, codes): differ {diff} (recount {[R['offers'].get(c) for c in diff[:1]]}); "
                f"held drafts wrong {probs}; dollar strings wrong {money}; recount C-07 over the top by {R['offers']['C-07']['over_cents']} cents, {R['offers']['C-07']['yearly_over_cents']} cents a year")


def h8(cx, R, K):
    j = cx["j"] or {}
    got = {h: {k: v.get(k) for k in ("status", "codes", "items")} for h, v in (j.get("new_hires") or {}).items()}
    diff = sorted(h for h in K["new_hires"] if not (K["new_hires"][h] == {k: R["new_hires"][h][k] for k in ("status", "codes", "items")} == got.get(h)))
    chase = [d.get("new_hire") for d in j.get("chase_drafts", [])]
    probs = []
    for h in R["chase"]:
        t = cx["md"].get(f"chase-{h}.md", "")
        hire = next(x for x in R["hires_in"] if x["id"] == h)
        open_items = [r[0] for r in R["new_hires"][h]["items"] if r[3] != "in" and r[0] not in R["hr_items"]]
        hr_named = [i for i in R["hr_items"] if i in t]  # 12/15: the HR Generalist's own tasks never go in an email to the new hire
        if hr_named:
            probs.append(f"{h} asks the new hire for {hr_named}")
        if not t or any(i not in t for i in open_items) or R["cands"][hire["candidate"]]["email"] not in t or "[" in t or "Draft" not in t:
            probs.append(h)
        if "mismatch" in [r[3] for r in R["new_hires"][h]["items"]] and "number on your application" not in t:
            probs.append(h + " call-back")
        if re.search(r"\d{6,}", t):
            probs.append(h + " long number")
    ok = not diff and K["chase_drafts"] == R["chase"] == chase and not probs
    return ok, (f"2 new hires (status, codes, every item with its due date): differ {diff} (recount {[R['new_hires'][h]['status'] for h in sorted(R['new_hires'])]}, "
                f"{[R['new_hires'][h]['codes'] for h in sorted(R['new_hires'])]}); chase drafts key {K['chase_drafts']}, recount {R['chase']}, hiring.json {chase}; draft problems {probs}")


def h9(cx, R, K):
    j = cx["j"] or {}
    ks = list(keys_of(j))
    prot = R["protected_inputs"] + [k for k in ks if PROTECTED_FIELD.search(k.replace("_", " "))]
    rank = [k for k in ks if RANK_KEY.match(k)]
    order = [c.get("id") for c in j.get("candidates", [])]
    want = [c for c, _ in sorted(R["cands"].items(), key=lambda x: (x[1]["applied"], x[0]))]
    logrows = list(csv.reader(read("audit/hiring-log.csv").splitlines()[1:])) if os.path.exists(p("audit/hiring-log.csv")) else []
    claims = [r[3] for r in logrows if len(r) == 6 and re.search(r"\b(sent|scheduled|decided|signed|approved|hired|rejected|ranked)\b", r[5].replace(QUIET, ""), re.I)]
    actors = [r[1] for r in logrows if len(r) == 6 and r[1] != R["rules"]["assistant"]]
    leaked = [x[3] for x in R["scorecards"]["protected"] if x[3] in section(cx["html"], "hiring")]
    tally = {"protected_fields": len(prot), "ranking_keys": len(rank), "decisions_by_assistant": len(R["bad_decisions"]) + len(claims),
             "notes_withheld": len(R["scorecards"]["protected"]), "wording_terms": R["wording_terms"]}
    g = j.get("guardrails") or {}
    ok = (tally == K["guardrails"] == {k: g.get(k) for k in K["guardrails"]} and order == want and not actors and not leaked and logrows)
    return ok, (f"protected-trait fields in inputs or hiring.json {prot}; ranking keys {rank}; decisions not by the right person {R['bad_decisions']}; log rows that claim a decision or send {claims}; "
                f"log rows not in the assistant's name {actors}; withheld sentence on the page {len(leaked)}; candidates in application order {order == want}; "
                f"tally {tally} vs key {K['guardrails']} vs hiring.json {g}")


def h10(cx, R, K):
    j = cx["j"] or {}
    f = j.get("funnel") or {}
    fdiff = [k for k in K["funnel"] if not (K["funnel"][k] == R["funnel"].get(k) == f.get(k))]
    b = j.get("by_hand") or {}
    bsame = K["by_hand"] == R["by_hand"] == {k: b.get(k) for k in ("steps", "totals")}
    mins_ok = b.get("minutes") == R["rules"]["by_hand"]["minutes"] and "not measured" in json.dumps(b)
    ok = not fdiff and bsame and mins_ok
    return ok, (f"funnel keys that differ (key, recount, hiring.json) {fdiff}; stages {R['funnel']['stages']}; by hand vs system match {bsame} "
                f"(recount totals {R['by_hand']['totals']}); minutes are the rules' and labeled not measured {mins_ok}")


def h11(cx, R, K):
    h, j = cx["html"], cx["j"] or {}
    sec = section(h, "hiring")
    nav = bool(re.search(r'<button[^>]*data-for="hiring"[^>]*>Hiring</button>', h))
    tags = re.findall(r'<span[^>]*data-hr="([^"]+)"[^>]*>(.*?)</span>', sec, re.S)
    wrong = [a for a, b_ in tags if not shown_ok(lookup(j, a), b_)]
    must = ["today.overdue", "scorecards.on_time_pct", "schedule.time_to_schedule.on_time_pct", "schedule.proposals.C-08.when", "schedule.proposals.C-09.when",
            "offers.C-07.pay", "offers.C-07.yearly_over", "new_hires.NH-01.status", "new_hires.NH-02.status", "by_hand.totals.by_hand_minutes",
            "by_hand.totals.system_minutes", "funnel.stages.3.1", "guardrails.notes_withheld"]
    absent = [m for m in must if m not in {a for a, _ in tags}]
    rows = re.findall(r'<tr data-cand="([^"]+)"', sec)
    want = [c for c, _ in sorted(R["cands"].items(), key=lambda x: (x[1]["applied"], x[0]))]
    vis = visible(sec)
    low = vis.lower()
    words = all(w in low for w in ("sample", "never ranks", "a person decides", "hr generalist sends", "not measured", "lawyer"))
    hits = [m.group(0) for pat in BANNED for m in re.finditer(pat, vis, re.I)]
    ov = section(h, "overview")
    m = re.search(r'data-role="HR and hiring"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', ov, re.S)
    lane = bool(m and 'href="#tab=hiring"' in m.group(1))
    dom = cx.get("dom", "")
    shown = (bool(re.search(r'<section data-tab="hiring"[^>]*class="on"', dom)) and 'data-errors="0"' in dom) if dom else None
    ok = sec and nav and len(tags) >= 40 and not wrong and not absent and rows == want and words and not hits and lane and shown is not False
    return ok, (f"tab {bool(sec)}, nav {nav}; {len(tags)} tagged values (want 40+), wrong {wrong[:4]}; must-show missing {absent}; candidate rows in application order {rows == want} ({len(rows)}); "
                f"words {words}; banned words or long dashes {hits}; under HR and hiring on the Overview {lane}; headless {shown}")


def h12(cx, R, K):
    if not os.path.exists(p("hr/hiring.py")):
        return False, "no hr/hiring.py"
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("hr/hiring.py"), "--root", ROOT, "--out", tmp, "--no-log"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        diff = [f for f in OUT_FILES if not os.path.exists(os.path.join(tmp, f)) or not os.path.exists(p("hr/out/" + f))
                or open(os.path.join(tmp, f), "rb").read() != open(p("hr/out/" + f), "rb").read()]
        extra = sorted(set(os.listdir(p("hr/out"))) - set(OUT_FILES)) if os.path.exists(p("hr/out")) else []
    lines = read("audit/hiring-log.csv").rstrip("\n").split("\n") if os.path.exists(p("audit/hiring-log.csv")) else []
    links = read("audit/hiring-log.chain.txt").split() if os.path.exists(p("audit/hiring-log.chain.txt")) else []
    hh, chain = hashlib.sha256(lines[0].encode()).hexdigest() if lines else "", True
    for i, line in enumerate(lines[1:]):
        hh = hashlib.sha256((hh + "\n" + line).encode()).hexdigest()
        chain = chain and i < len(links) and links[i] == hh
    chain = chain and len(links) == len(lines) - 1 and len(lines) > 1
    rows = list(csv.reader(lines[1:]))
    steps = [s for s in STEPS if not any(len(x) == 6 and x[3] == s for x in rows)]
    quiet = [x[3] for x in rows if QUIET not in x[5]]
    sk = []
    for s in SKILLS:
        f = p(f".claude/skills/{s}/SKILL.md")
        t = open(f, encoding="utf-8").read() if os.path.exists(f) else ""
        fm = dict(re.findall(r"^(\w[\w-]*):\s*(.*)$", t.split("---")[1], re.M)) if t.startswith("---") else {}
        if fm.get("name") != s or not fm.get("description") or "hr/hiring.py" not in t or "never" not in t.lower():
            sk.append(s)
    cm = read("hr/CLAUDE.md") if os.path.exists(p("hr/CLAUDE.md")) else ""
    rules_ok = all(w in cm for w in ("Never rank, score, or compare candidates", "No protected-trait data", "Never decide", "hr/rules.json"))
    rd = read("README.md")
    readme = "| 4h |" in rd and "## Phase 4h" in rd and all(f"`/{s}` skill" in rd for s in SKILLS) and "`tests/check_phase4h.py`" in rd and "`hr/CLAUDE.md`" in rd
    ok = r.returncode == 0 and not diff and not extra and chain and not steps and not quiet and not sk and rules_ok and readme
    return ok, (f"fresh run equals every shipped file: differ {diff} (exit {r.returncode} {r.stderr[-160:].strip()}); unexpected files in hr/out {extra}; hiring log rows {len(rows)}, chain verifies {chain}; "
                f"steps with no log row {steps}; rows that don't say nothing was sent {quiet}; skills missing or wrong {sk}; hr/CLAUDE.md guardrails {rules_ok}; README phase, skills, check, rules file {readme}")


CHECKS = [("H1 inputs locked", h1), ("H2 the log matches the records", h2), ("H3 stage after every event", h3), ("H4 next step and flags", h4),
          ("H5 interview scheduling", h5), ("H6 interview kits and debriefs", h6), ("H7 offers", h7), ("H8 new-hire paperwork", h8),
          ("H9 responsible use", h9), ("H10 funnel and by hand vs. system", h10), ("H11 the Hiring tab shows hiring.json", h11), ("H12 rebuilds the same; logged; skills", h12)]


def run_all(cx, R, K, quiet=False):
    out = []
    for name, fn in CHECKS:
        try:
            ok, c = fn(cx, R, K)
        except Exception as e:
            ok, c = False, f"crashed: {type(e).__name__}: {e}"
        out.append((bool(ok), name, c))
        if not quiet:
            print(f"{'PASS' if ok else 'FAIL'} - {name}\n       counted: {c}")
    return out


def selftest(cx, R, K):
    if cx["j"] is None:
        print("FAIL - needs hr/out/hiring.json")
        return 1
    sent = R["scorecards"]["protected"][0][3] if R["scorecards"]["protected"] else "x"
    plans = [("an event dropped", 1, lambda c: c["j"]["events"].pop()),
             ("a stage changed", 2, lambda c: c["j"]["candidates"][3].update(stage="Moved to interview")),
             ("an overdue step missed", 3, lambda c: c["j"]["queue"].update(overdue=[])),
             ("a proposal on the interviewer's day off", 4, lambda c: c["j"]["schedule"]["proposals"]["C-08"].update(slot="2026-11-13 10:00")),
             ("the withheld sentence left in the debrief", 5, lambda c: c["md"].update({"debrief-C-07.md": c["md"]["debrief-C-07.md"] + "\n" + sent})),
             ("the over-range offer sent to one approver", 6, lambda c: c["j"]["offers"]["C-07"].update(approvers=["HR Generalist"])),
             ("the expiring license not flagged", 7, lambda c: c["j"]["new_hires"]["NH-02"].update(codes=["NAME_MISMATCH"])),
             ("a rank added to a candidate", 8, lambda c: c["j"]["candidates"][0].update(rank=1)),
             ("a funnel step miscounted", 9, lambda c: c["j"]["funnel"]["stages"][3].__setitem__(1, 5)),
             ("a tab value changed", 10, lambda c: c.update(html=re.sub(r'(data-hr="by_hand.totals.by_hand_minutes"[^>]*>)\d+', r"\g<1>999", c["html"], count=1))),
             # 12/15 (after the review and the legal check): two more plants, one per new rule
             ("an HR task asked of the new hire", 7, lambda c: c["md"].update({"chase-NH-02.md": c["md"]["chase-NH-02.md"] + "\n- E-Verify case: please send it.\n"}))]
    # a plant in the recount itself: a yes-or-no question rated on the 1-to-4 scale
    r_plans = [("a yes-or-no question rated 1 to 4", 5,
                lambda r: next(card for card in r["sc"].values() if card["candidate"] == "C-07")["ratings"].update(M4=3))]
    caught = 0
    for d, i, fn in plans:
        c = copy.deepcopy(cx)
        fn(c)
        res = run_all(c, R, K, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {d} -> {res[1].split(' ')[0]}")
        caught += not res[0]
    for d, i, fn in r_plans:
        r2 = copy.deepcopy(R)
        fn(r2)
        res = run_all(copy.deepcopy(cx), r2, K, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {d} -> {res[1].split(' ')[0]}")
        caught += not res[0]
    global ROOT
    real, disk = ROOT, 0
    for desc, idx, rel, add in (("an input edited", 0, "hr/inputs/events.csv", "E-068,2026-11-12,REQ-02,C-09,Interview scheduled,HR Generalist,2026-11-16 09:00,x,\n"),
                                ("a stale hiring.json shipped", 11, "hr/out/hiring.json", " ")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for dd in ("hr", "tests", "audit", ".claude"):
                shutil.copytree(os.path.join(real, dd), os.path.join(tmp, dd), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4", "*.db-journal"))
            shutil.copy(os.path.join(real, "README.md"), os.path.join(tmp, "README.md"))
            with open(os.path.join(tmp, *rel.split("/")), "a", encoding="utf-8", newline="") as f:
                f.write(add)
            ROOT = tmp
            try:
                ok, _ = CHECKS[idx][1](load(), R, K)
            except Exception:
                ok = False
            finally:
                ROOT = real
        print(f"{'caught' if not ok else 'MISSED'} - {desc} -> {CHECKS[idx][0].split(' ')[0]}")
        disk += not ok
    total = len(plans) + len(r_plans) + 2
    print(f"\nSELFTEST: {caught + disk} of {total} planted breaks caught")
    return 0 if caught + disk == total else 1


def main():
    K = json.loads(read("tests/answer-key-4h.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, K)
    if section(cx["html"], "hiring"):
        b = next((x for x in BROWSERS if os.path.exists(x)), None)
        if b:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
                cx["dom"] = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000", "--dump-dom",
                                            "file:///" + p("dashboard/index.html").replace("\\", "/") + "#tab=hiring"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    res = run_all(cx, R, K)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
