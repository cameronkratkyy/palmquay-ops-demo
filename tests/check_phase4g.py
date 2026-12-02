"""Phase 4g acceptance check: the Outreach tab (fictional company, sample records). How hot each owner lead is after every logged
call, email, and walk-through; the next step each lead needs and when; the 4-email campaign; and the funnel from dials to deals.

Written 12/2/2026 before crm/outreach/outreach.py existed. It never imports outreach.py or dashboard/build.py: it reads the inputs
itself, works out every score, date, and count its own way, and compares that with the hand-written answer key
(tests/answer-key-4g.json), with crm/outreach/out/outreach.json, and with the page (each value a span with data-out="<path>").

    python -I -X utf8 tests/check_phase4g.py              G1-G9, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4g.py --selftest   plants one break per check; each must FAIL
Options: --root DIR · --copy (accepted for symmetry)
"""
import copy
import csv
import datetime as dt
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
N_CHECKS = 9
N_FROZEN = 8
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bguarantee\w*", r"\bseamless(?:ly)?\b", r"\brobust\b", r"circling back", r"\btouch base\b", "\u2014"]
STAGES = ["New lead", "Contacted", "Walk-through booked", "Proposal sent", "Agreement out", "Won"]


def p(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def D(s):
    return dt.date.fromisoformat(s)


def add_business_days(d, n):
    while n:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def pct(a, b):
    return 0 if not b else (200 * a + b) // (2 * b)


def recount():
    R = {}
    rules = json.loads(read("crm/outreach/rules.json"))
    t = read("crm/outreach/inputs/attempts.csv")
    rows = list(csv.DictReader(io.StringIO(t)))
    R["rows"], R["lines"] = rows, len([l for l in t.splitlines()[1:] if l.strip()])
    research = {r["lead"]: r for r in csv.DictReader(io.StringIO(read("crm/outreach/inputs/lead-research.csv")))}
    crm = json.loads(read("crm/out/crm.json"))
    cur = {r["id"]: r for r in csv.DictReader(io.StringIO(read("crm/out/pipeline-current.csv")))}
    prospects = {r["id"]: r for r in csv.DictReader(io.StringIO(read("crm/inputs/prospects.csv")))}
    flagged = {d["id"] for d in crm["deals"] if set(d.get("flags", [])) & set(rules["skip_flags"])}
    sd = D(rules["status_date"])
    R["status_date"], R["rules"], R["cur"], R["research"], R["flagged"] = rules["status_date"], rules, cur, research, flagged
    two_way = set(rules["two_way"])
    lo, hi = rules["clamp"]

    def signal(lid):
        s = prospects[lid]["signal"]
        for row in rules["signal_points"]:
            if re.search(row[0], s):
                if len(row) > 3:
                    m = re.search(r"(\d+) days", s)
                    if not m or int(m.group(1)) < row[3]:
                        continue
                return row[1], row[2]
        return "Other", 0

    def band(score):
        return next(b for b, floor in rules["bands"] if score >= floor)

    heat, nxt, camp, notenr = {}, {}, {}, {}
    by_lead = {}
    for r in rows:
        by_lead.setdefault(r["lead"], []).append(r)
    for lid in sorted(cur):
        mine = by_lead.get(lid, [])
        lab, base = signal(lid)
        if lid in flagged:
            heat[lid] = {"final": None, "band": "Merge first", "history": [], "signal": lab}
            continue
        hist, total, closed, first, last2 = [], base, False, None, None
        for r in mine:
            pts = rules["touch_points"][r["channel"]][r["outcome"]]
            first = first or D(r["date"])
            if r["outcome"] in rules["closed_outcomes"]:
                closed = True
                hist.append([r["id"], None])
                continue
            total += pts + (rules["asked_for_points"] if r["asked_for"] else 0)
            if r["outcome"] in two_way:
                last2 = D(r["date"])
            ref = last2 or first
            quiet = max(0, (D(r["date"]) - ref).days - rules["silence"]["grace_days"])
            hist.append([r["id"], max(lo, min(hi, total + quiet * rules["silence"]["points_per_day"]))])
        if closed or cur[lid]["stage"] == "Lost":
            heat[lid] = {"final": None, "band": "Closed", "history": hist, "signal": lab}
            continue
        ref = last2 or first
        quiet = max(0, (sd - ref).days - rules["silence"]["grace_days"]) if ref else 0
        final = max(lo, min(hi, total + quiet * rules["silence"]["points_per_day"]))
        heat[lid] = {"final": final, "band": band(final), "history": hist, "signal": lab}

        # campaign
        sends = [r for r in mine if r["channel"] == "Email" and r["outcome"] == "Sent" and r["step"]]
        two_before = any(r["outcome"] in two_way for r in mine if not sends or r["date"] < sends[0]["date"])
        email = research.get(lid, {}).get("email", "")
        if sends or (email and not any(r["outcome"] in two_way for r in mine)):
            start = D(sends[0]["date"]) if sends else D(cur[lid]["next_step_date"])
            sched = [str(start + dt.timedelta(days=d - 1)) for d in rules["campaign"]["days"]]
            stops = [s for s, _ in rules["campaign"]["stop"]]
            stop = next((r for r in mine if r["outcome"] in stops), None)
            camp[lid] = {"status": "Stopped" if stop else "Scheduled", "sent": len(sends), "schedule": sched, "stopped": [stop["date"], stop["outcome"]] if stop else None}
        else:
            notenr[lid] = "talking" if any(r["outcome"] in two_way for r in mine) else "no email"

        # next step
        crm_date = cur[lid]["next_step_date"]
        rep_sends = [r for r in mine if r["channel"] == "Email" and r["outcome"] == "Sent" and not r["step"]]
        asks = [r for r in mine if r["asked_for"]]
        ask = asks[-1] if asks and not any(s["date"] >= asks[-1]["date"] and s["id"] > asks[-1]["id"] for s in rep_sends) else None
        booked = [r for r in mine if r["outcome"] == "Booked"]
        held_after = booked and any(r["outcome"] == "Walk-through held" and r["id"] > booked[-1]["id"] for r in mine)
        if ask:
            rule, due = "R2", (D(ask["promised"]) if ask["promised"] else add_business_days(D(ask["date"]), rules["ask_due_business_days"]))
        elif booked and not held_after:
            rule, due = "R3", (D(crm_date) - dt.timedelta(days=1) if crm_date else sd)
        elif cur[lid]["stage"] == "Proposal sent" and rep_sends and not any(r["outcome"] in two_way and r["date"] > rep_sends[-1]["date"] for r in mine):
            rule, due = "R4", D(rep_sends[-1]["date"]) + dt.timedelta(days=rules["proposal_quiet_days"])
        elif cur[lid]["stage"] == "Agreement out":
            rule, due = "R5", D(crm_date)
        elif mine and not any(r["outcome"] in two_way for r in mine):
            calls = [r for r in mine if r["channel"] == "Call"]
            rule, due = "R6", (first + dt.timedelta(days=rules["touch_plan_days"][len(calls)] - 1)) if len(calls) < 3 else sd
        else:
            rule, due = "R7", D(crm_date)
        over = max(0, (sd - due).days)
        later = rule in ("R2", "R4", "R6") and bool(crm_date) and D(crm_date) > due
        nxt[lid] = [rule, str(due), over, later]
    for lid in flagged:
        nxt[lid], notenr[lid] = ["R0", None, 0, False], "merge"
    for lid, h in heat.items():
        if h["band"] == "Closed":
            nxt[lid], notenr[lid] = ["R1", None, 0, False], "closed"
    R["heat"], R["next"], R["camp"], R["notenr"] = heat, nxt, camp, notenr
    R["bands"] = {b: sum(1 for h in heat.values() if h["band"] == b) for b in ("Hot", "Warm", "Cold", "Closed", "Merge first")}
    ahead = []
    for lid in sorted(cur):
        if lid in flagged or cur[lid]["stage"] not in STAGES:
            continue
        if STAGES.index(cur[lid]["stage"]) >= STAGES.index("Proposal sent") and not any(
                r["channel"] == "Email" and r["outcome"] == "Sent" and not r["step"] for r in by_lead.get(lid, [])):
            ahead.append(lid)
    R["flags"] = {"overdue": sorted(l for l, v in nxt.items() if v[2] > 0), "due_today": sorted(l for l, v in nxt.items() if v[1] == str(sd)),
                  "crm_date_later": sorted(l for l, v in nxt.items() if v[3]), "stage_ahead_of_log": ahead}

    # funnel
    calls = [r for r in rows if r["channel"] == "Call"]
    oc = {k: sum(1 for r in calls if r["outcome"] == k) for k in rules["touch_points"]["Call"]}
    reached = sum(oc[k] for k in ("Call back", "Booked", "Not interested"))
    csent = sum(1 for r in rows if r["channel"] == "Email" and r["outcome"] == "Sent" and r["step"])
    rep = sum(1 for r in rows if r["channel"] == "Email" and r["outcome"] == "Sent" and not r["step"])
    rep_n, bnc = sum(1 for r in rows if r["outcome"] == "Replied"), sum(1 for r in rows if r["outcome"] == "Bounced")
    counted = [l for l in cur if l not in flagged]
    tried = [l for l in counted if by_lead.get(l)]

    def at_least(st):
        return [l for l in counted if cur[l]["stage"] in STAGES and STAGES.index(cur[l]["stage"]) >= STAGES.index(st)]
    seq = [("Counted leads", len(counted)), ("Tried at least once", len(tried)), ("Walk-through booked or later", len(at_least("Walk-through booked"))),
           ("Proposal sent or later", len(at_least("Proposal sent"))), ("Agreement out or later", len(at_least("Agreement out"))), ("Won", len(at_least("Won")))]
    stages = [[seq[0][0], seq[0][1], None]] + [[n, c, pct(c, seq[i][1])] for i, (n, c) in enumerate(seq[1:])]
    sig_order = [row[1] for row in rules["signal_points"]]
    by_sig = []
    for lab in sig_order:
        ls = [l for l in counted if heat[l]["signal"] == lab]
        by_sig.append([lab, len(ls), sum(1 for l in ls if any(r["outcome"] in two_way for r in by_lead.get(l, []))),
                       sum(1 for l in ls if l in at_least("Walk-through booked"))])
    R["funnel"] = {"dials": len(calls), "outcomes": oc, "owner_reached": reached, "reach_pct": pct(reached, len(calls)),
                   "voicemail_pct": pct(oc["Voicemail left"], len(calls)), "booked_per_reached_pct": pct(oc["Booked"], reached),
                   "campaign_sent": csent, "reply_pct": pct(rep_n, csent), "bounce_pct": pct(bnc, csent), "rep_emails": rep,
                   "walkthroughs_held": sum(1 for r in rows if r["outcome"] == "Walk-through held"), "stages": stages, "by_signal": by_sig}
    R["campaign_totals"] = (csent, rep_n, bnc)
    R["by_lead"] = by_lead
    return R


def load():
    cx = {"j": None, "html": "", "dom": ""}
    if os.path.exists(p("crm/outreach/out/outreach.json")):
        cx["j"] = json.loads(read("crm/outreach/out/outreach.json"))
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
    s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip().replace("&amp;", "&")
    if v is None:
        return s in ("", "none", "-")
    if isinstance(v, bool):
        return s in ("yes", "no")
    return s in {str(v), f"{v}%"} if isinstance(v, int) else s == str(v)


def g1(cx, R, K):
    lock = read("tests/LOCK.txt")
    bad = [n for n, rel in (("answer-key-4g.json", "tests/answer-key-4g.json"), ("tests/frozen-4g.txt", "tests/frozen-4g.txt"))
           if not re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M) or re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M)[-1] != sha(rel)]
    fr = [l.split(None, 1) for l in read("tests/frozen-4g.txt").splitlines() if l and not l.startswith("#")]
    ch = [f for h, f in fr if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    return (not bad and len(fr) == N_FROZEN and not ch), f"lock lines off {bad}; {len(fr)} frozen inputs (want {N_FROZEN}), changed {ch}"


def g2(cx, R, K):
    j = cx["j"] or {}
    rules, cur, rows = R["rules"], R["cur"], R["rows"]
    bad_lead = [r["id"] for r in rows if r["lead"] not in cur]
    bad_out = [r["id"] for r in rows if r["outcome"] not in rules["touch_points"].get(r["channel"], {})]
    late = [r["id"] for r in rows if r["date"] > R["status_date"]]
    order = [r["id"] for a, r in zip(rows, rows[1:]) if r["date"] < a["date"]]
    people = {r["person_id"]: r["name"] for r in csv.DictReader(io.StringIO(read("crm/contacts/people.csv"))) if r["kind"] == "Lead"}
    names = {v["owner_name"]: k for k, v in {r["id"]: r for r in csv.DictReader(io.StringIO(read("crm/inputs/prospects.csv")))}.items() if k not in R["flagged"]}
    chan = {"Phone": "Call", "Meeting": "Meeting", "Email": "Email"}
    ct = [t for t in csv.DictReader(io.StringIO(read("crm/contacts/touches.csv"))) if people.get(t["person_id"]) in names]
    missing = [t["touch_id"] for t in ct if not any(r["lead"] == names[people[t["person_id"]]] and r["date"] == t["date"] and r["channel"] == chan.get(t["channel"]) for r in rows)]
    last_off = [l for l, rs in R["by_lead"].items() if rs[-1]["date"] != cur[l]["last_touch"]]
    ok = (len(rows) == R["lines"] == K["attempts"] == len(j.get("attempts", [])) and len(cur) == K["leads"] and not bad_lead and not bad_out
          and not late and not order and len(ct) == 13 and not missing and not last_off)
    return ok, (f"rows {len(rows)}, non-blank lines {R['lines']}, key {K['attempts']}, outreach.json {len(j.get('attempts', []))}; leads {len(cur)}; unknown lead {bad_lead}; "
                f"outcome not allowed {bad_out}; after the status date {late}; out of date order {order}; Contacts touches with a lead {len(ct)} (want 13), missing from the log {missing}; "
                f"last log date differs from the CRM's last touch {last_off}")


def g3(cx, R, K):
    j = cx["j"] or {}
    rec = {l: {k: h[k] for k in ("final", "band", "history")} for l, h in R["heat"].items()}
    got = {l: {k: h.get(k) for k in ("final", "band", "history")} for l, h in (j.get("heat") or {}).items()}
    diff = sorted(l for l in K["heat"] if not (K["heat"][l] == rec.get(l) == got.get(l)))
    ok = not diff and len(rec) == 16 and K["bands"] == R["bands"] == j.get("bands")
    return ok, (f"16 leads' heat after every touch and today: differ {diff[:4]} (key {[K['heat'][l] for l in diff[:1]]}, recount {[rec.get(l) for l in diff[:1]]}, "
                f"outreach.json {[got.get(l) for l in diff[:1]]}); bands key {K['bands']}, recount {R['bands']}, outreach.json {j.get('bands')}")


def g4(cx, R, K):
    j = cx["j"] or {}
    got = {l: [v.get("rule"), v.get("due"), v.get("overdue_days"), v.get("crm_date_later")] for l, v in (j.get("next") or {}).items()}
    diff = sorted(l for l in K["next"] if not (K["next"][l] == R["next"].get(l) == got.get(l)))
    acts = [l for l, v in (j.get("next") or {}).items() if not v.get("action") or not v.get("why")]
    ok = not diff and not acts and K["flags"] == R["flags"] == j.get("flags") and len(got) == 16
    return ok, (f"next step per lead (rule, due, days overdue, CRM date later): differ {diff[:4]}; no action or reason {acts}; flags key {K['flags']}, recount {R['flags']}, "
                f"outreach.json {j.get('flags')}")


def g5(cx, R, K):
    j = cx["j"] or {}
    c = j.get("campaign") or {}
    got = {l: {k: v.get(k) for k in ("status", "sent", "schedule", "stopped")} for l, v in (c.get("enrolled") or {}).items()}
    tot = (c.get("emails_sent"), c.get("replied"), c.get("bounced"))
    want = (K["campaign"]["emails_sent"], K["campaign"]["replied"], K["campaign"]["bounced"])
    same = K["campaign"]["enrolled"] == R["camp"] == got and K["campaign"]["not_enrolled"] == R["notenr"] == c.get("not_enrolled") and want == R["campaign_totals"] == tot
    md = read("crm/outreach/campaign.md")
    cards = re.findall(r"^\[(E\d)\. Day (\d+)\] Subject: (.+)\n(.+)$", md, re.M)
    days_ok = [int(d) for _, d, _, _ in cards] == R["rules"]["campaign"]["days"]
    drafts = c.get("drafts") or []
    fills = {x["id"]: x["fills"] for x in json.loads(read("crm/calls/out/calls.json"))["leads"]}
    left = [d["lead"] for d in drafts if "[" in d.get("subject", "") + d.get("body", "")]
    wrong = [d["lead"] for d in drafts if fills.get(d["lead"], {}).get("[name]", "#") not in d.get("body", "") or fills[d["lead"]]["[street]"] not in d.get("subject", "") + d.get("body", "")]
    stop_line = all("stop" in d.get("body", "") for d in drafts)
    sched = sorted((l, s) for l, v in R["camp"].items() if v["status"] == "Scheduled" for s in v["schedule"])
    have = sorted((d["lead"], d["date"]) for d in drafts)
    ok = same and len(cards) == 4 and days_ok and drafts and not left and not wrong and stop_line and have == sched
    return ok, (f"enrolled and statuses match key and recount {same} (outreach.json {sorted(got)}); sent, replied, bounced {tot} (key {want}); emails in campaign.md {len(cards)}, days {days_ok}; "
                f"{len(drafts)} filled drafts for the scheduled sends (want {len(sched)}, dates match {have == sched}); brackets left {left}; wrong name or street {wrong}; stop line in every draft {stop_line}")


def g6(cx, R, K):
    j = cx["j"] or {}
    got = j.get("funnel")
    diff = [k for k in K["funnel"] if not (K["funnel"][k] == R["funnel"].get(k) == (got or {}).get(k))]
    return not diff, f"funnel keys that differ (key, recount, outreach.json) {diff}; dials {R['funnel']['dials']}, owner reached {R['funnel']['owner_reached']}, stages {R['funnel']['stages']}"


def g7(cx, R, K):
    h, j = cx["html"], cx["j"] or {}
    sec = section(h, "outreach")
    nav = bool(re.search(r'<button[^>]*data-for="outreach"[^>]*>Outreach</button>', h))
    tags = re.findall(r'<span[^>]*data-out="([^"]+)"[^>]*>(.*?)</span>', sec, re.S)
    wrong = [a for a, b in tags if not shown_ok(lookup(j, a), b)]
    must = ["funnel.dials", "funnel.owner_reached", "funnel.reach_pct", "funnel.booked_per_reached_pct", "funnel.reply_pct", "bands.Hot", "bands.Warm", "bands.Cold",
            "campaign.emails_sent", "heat.P08.final", "heat.P11.final", "next.P11.overdue_days", "next.P05.due"]
    absent = [m for m in must if m not in {a for a, _ in tags}]
    hist = len(re.findall(r'<tr data-hist="', sec))
    vis = visible(sec).lower()
    words = all(w in vis for w in ("sample", "guess", "the rep sends", "no email tool", "lawyer"))
    ov = section(h, "overview")
    m = re.search(r'data-role="Sales"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', ov, re.S)
    lane = bool(m and 'href="#tab=outreach"' in m.group(1))
    pipe = "Outreach tab" in visible(section(h, "pipeline")) and "There is no outreach here" not in h
    dom = cx.get("dom", "")
    shown = (bool(re.search(r'<section data-tab="outreach"[^>]*class="on"', dom)) and 'data-errors="0"' in dom) if dom else None
    ok = sec and nav and len(tags) >= 40 and not wrong and not absent and hist == K["attempts"] and words and lane and pipe and shown is not False
    return ok, (f"tab {bool(sec)}, nav {nav}; {len(tags)} tagged values (want 40+), wrong {wrong[:4]}; must-show missing {absent}; history rows {hist} (want {K['attempts']}); "
                f"words {words}; under Sales on the Overview {lane}; Pipeline points here {pipe}; headless {shown}")


def g8(cx, R, K):
    t = visible(section(cx["html"], "outreach")) + " " + read("crm/outreach/campaign.md") + " " + read("crm/outreach/inputs/attempts.csv")
    hits = [m.group(0) for pat in BANNED for m in re.finditer(pat, t, re.I)]
    mails = re.findall(r"[\w.+-]+@[\w.-]+", read("crm/outreach/inputs/lead-research.csv") + json.dumps(cx["j"] or {}))
    real = [m for m in mails if not m.endswith(".example")]
    return (not hits and not real and len(t) > 500), f"banned words or long dashes {hits}; email addresses not on a .example domain {real}"


def g9(cx, R, K):
    if not os.path.exists(p("crm/outreach/outreach.py")):
        return False, "no crm/outreach/outreach.py"
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("crm/outreach/outreach.py"), "--root", ROOT, "--out", tmp, "--no-log"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        same = r.returncode == 0 and open(os.path.join(tmp, "outreach.json"), "rb").read() == open(p("crm/outreach/out/outreach.json"), "rb").read()
    logrows = [l for l in (read("audit/outreach-log.csv").splitlines()[1:] if os.path.exists(p("audit/outreach-log.csv")) else []) if ",outreach_round," in l]
    sends = [l for l in logrows if "nothing sent" not in l]
    return (same and len(logrows) >= 1 and not sends), f"fresh run equals the shipped outreach.json {same}; outreach log rows {len(logrows)}; rows that don't say nothing was sent {len(sends)}"


CHECKS = [("G1 inputs locked", g1), ("G2 the log matches the records", g2), ("G3 heat after every touch", g3), ("G4 next step and flags", g4),
          ("G5 the email campaign", g5), ("G6 the funnel", g6), ("G7 the Outreach tab shows outreach.json", g7), ("G8 wording and addresses", g8),
          ("G9 rebuilds the same; logged", g9)]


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
        print("FAIL - needs crm/outreach/out/outreach.json")
        return 1
    plans = [("an attempt dropped", 1, lambda c: c["j"]["attempts"].pop()),
             ("a heat score off by one", 2, lambda c: c["j"]["heat"]["P08"].update(final=c["j"]["heat"]["P08"]["final"] + 1)),
             ("an overdue follow-up missed", 3, lambda c: c["j"]["flags"].update(overdue=[])),
             ("a bounced lead still scheduled", 4, lambda c: c["j"]["campaign"]["enrolled"]["P06"].update(status="Scheduled", stopped=None)),
             ("the connect rate wrong", 5, lambda c: c["j"]["funnel"].update(reach_pct=12)),
             ("a tab value changed", 6, lambda c: c.update(html=re.sub(r'(data-out="funnel.dials"[^>]*>)\d+', r"\g<1>99", c["html"], count=1))),
             ("'guaranteed' on the tab", 7, lambda c: c.update(html=c["html"].replace('<section data-tab="outreach"', '<section data-tab="outreach"><p>guaranteed</p><x', 1)))]
    caught = 0
    for d, i, fn in plans:
        c = copy.deepcopy(cx)
        fn(c)
        res = run_all(c, R, K, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {d} -> {res[1].split(' ')[0]}")
        caught += not res[0]
    global ROOT
    real, disk = ROOT, 0
    for desc, idx, rel, add in (("an input edited", 0, "crm/outreach/inputs/attempts.csv", "A-033,2026-11-12,P01,Call,No answer,,,,x\n"),
                                ("a stale outreach.json shipped", 8, "crm/outreach/out/outreach.json", " ")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for dd in ("crm", "tests", "audit", "dashboard"):
                shutil.copytree(os.path.join(real, dd), os.path.join(tmp, dd), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4", "*.db-journal"))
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
    total = len(plans) + 2
    print(f"\nSELFTEST: {caught + disk} of {total} planted breaks caught")
    return 0 if caught + disk == total else 1


def main():
    K = json.loads(read("tests/answer-key-4g.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, K)
    if section(cx["html"], "outreach"):
        b = next((x for x in BROWSERS if os.path.exists(x)), None)
        if b:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
                cx["dom"] = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000", "--dump-dom",
                                            "file:///" + p("dashboard/index.html").replace("\\", "/") + "#tab=outreach"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    res = run_all(cx, R, K)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
