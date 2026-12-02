"""Palmquay outreach (fictional company, sample records): how hot each owner lead is after every logged call, email, and
walk-through; the next step each lead needs and when; the 4-email campaign, filled in for each lead; and the funnel from dials
to deals. A plain script with no AI model in it. It reads crm/outreach/ (rules, the log, lead research, the campaign), the CRM's
output (crm/out/), the Calls tab's fills, and the original lead list, and writes crm/outreach/out/outreach.json. It sends,
calls, and logs nothing in the CRM: the rep reads each draft and sends it.

    python -I -X utf8 crm/outreach/outreach.py            write outreach.json and add one row to audit/outreach-log.csv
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

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "crm", "outreach", "out")
NO_LOG = "--no-log" in sys.argv
LOG, CHAIN = os.path.join(ROOT, "audit", "outreach-log.csv"), os.path.join(ROOT, "audit", "outreach-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"
ORDER = ["New lead", "Contacted", "Walk-through booked", "Proposal sent", "Agreement out", "Won"]


def read(rel):
    return open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8").read()


def rows_of(rel):
    t = read(rel)
    rows = list(csv.DictReader(io.StringIO(t)))
    if len(rows) != len([l for l in t.splitlines()[1:] if l.strip()]):
        raise SystemExit(f"stop: rows read from {rel} differ from its non-blank lines")
    return rows


def day(s):
    return dt.date.fromisoformat(s)


def next_business_day(d, n):
    while n > 0:
        d += dt.timedelta(days=1)
        n -= d.weekday() < 5
    return d


def share(part, whole):
    """Whole percent, half rounded up."""
    return 0 if whole == 0 else int(100 * part / whole + 0.5 + 1e-9)


def log(detail, result):
    lines = open(LOG, encoding="utf-8").read().rstrip("\n").split("\n") if os.path.exists(LOG) else [HEADER]
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    h = hashlib.sha256(HEADER.encode()).hexdigest()
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line).encode()).hexdigest()
        if i >= len(links) or links[i] != h:
            raise SystemExit("stop: the outreach log's chain doesn't verify")
    if not os.path.exists(LOG):
        open(LOG, "w", encoding="utf-8", newline="").write(HEADER + "\n")
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), "outreach-assistant", "owner-pipeline", "outreach_round", detail, result])
    line = buf.getvalue().rstrip("\n")
    prev = links[-1] if links else hashlib.sha256(HEADER.encode()).hexdigest()
    open(LOG, "a", encoding="utf-8", newline="").write(line + "\n")
    open(CHAIN, "a", encoding="utf-8", newline="").write(hashlib.sha256((prev + "\n" + line).encode()).hexdigest() + "\n")
    return len(lines)


def campaign_cards(md):
    cards = []
    for code, d, subject, body in re.findall(r"^\[(E\d)\. Day (\d+)\] Subject: (.+)\n(.+)$", md, re.M):
        cards.append({"id": code, "day": int(d), "subject": subject.strip(), "body": body.strip()})
    sig = re.search(r"^\[Sig\.[^\]]*\]\n(.+)$", md, re.M)
    return cards, (sig.group(1).strip() if sig else "")


def fill(text, fills):
    for k in sorted(fills, key=len, reverse=True):
        text = text.replace(k, fills[k])
    return text


def main():
    rules = json.loads(read("crm/outreach/rules.json"))
    log_rows = rows_of("crm/outreach/inputs/attempts.csv")
    research = {r["lead"]: r for r in rows_of("crm/outreach/inputs/lead-research.csv")}
    crm = json.loads(read("crm/out/crm.json"))
    current = {r["id"]: r for r in rows_of("crm/out/pipeline-current.csv")}
    signals = {r["id"]: r["signal"] for r in rows_of("crm/inputs/prospects.csv")}
    fills = {x["id"]: x["fills"] for x in json.loads(read("crm/calls/out/calls.json"))["leads"]}
    loss = {d["id"]: d.get("loss_reason", "") for d in crm["deals"]}
    skip = {d["id"] for d in crm["deals"] if set(d.get("flags", [])) & set(rules["skip_flags"])}
    today = day(rules["status_date"])
    pts, two_way = rules["touch_points"], set(rules["two_way"])
    lo, hi = rules["clamp"]
    grace, per_day = rules["silence"]["grace_days"], rules["silence"]["points_per_day"]
    stop_on = dict(rules["campaign"]["stop"])
    cards, signature = campaign_cards(read("crm/outreach/campaign.md"))

    for r in log_rows:
        if r["lead"] not in current:
            raise SystemExit(f"stop: {r['id']} names a lead the CRM doesn't have ({r['lead']})")
        if r["outcome"] not in pts.get(r["channel"], {}):
            raise SystemExit(f"stop: {r['id']} has an outcome the rules don't list ({r['channel']}: {r['outcome']})")

    def signal_of(lid):
        s = signals[lid]
        for row in rules["signal_points"]:
            if not re.search(row[0], s):
                continue
            if len(row) > 3:
                m = re.search(r"(\d+) days", s)
                if not (m and int(m.group(1)) >= row[3]):
                    continue
            return row[1], row[2]
        return "Other", 0

    def band_of(score):
        for name, floor in rules["bands"]:
            if score >= floor:
                return name

    log_by = {}
    for r in log_rows:
        log_by.setdefault(r["lead"], []).append(r)

    heat, nxt, enrolled, not_enrolled, after = {}, {}, {}, {}, {}
    for lid in sorted(current):
        mine = log_by.get(lid, [])
        label, base = signal_of(lid)
        if lid in skip:
            heat[lid] = {"final": None, "band": "Merge first", "history": [], "signal": label, "signal_points": base}
            nxt[lid] = {"rule": "R0", "due": None, "overdue_days": 0, "crm_date_later": False, "action": "A person merges it first",
                        "why": "Flagged on the Pipeline tab as " + ("a duplicate" if "DUPLICATE" in next(d["flags"] for d in crm["deals"] if d["id"] == lid) else "an existing client")}
            not_enrolled[lid] = "merge"
            continue
        running, first, answered, hist, closed = base, None, None, [], False
        for r in mine:
            when = day(r["date"])
            first = first or when
            if r["outcome"] in rules["closed_outcomes"]:
                closed = True
                hist.append([r["id"], None])
                after[r["id"]] = None
                continue
            running += pts[r["channel"]][r["outcome"]] + (rules["asked_for_points"] if r["asked_for"] else 0)
            if r["outcome"] in two_way:
                answered = when
            quiet = max(0, (when - (answered or first)).days - grace)
            score = min(hi, max(lo, running + per_day * quiet))
            hist.append([r["id"], score])
            after[r["id"]] = score
        if closed or current[lid]["stage"] == "Lost":
            heat[lid] = {"final": None, "band": "Closed", "history": hist, "signal": label, "signal_points": base}
            nxt[lid] = {"rule": "R1", "due": None, "overdue_days": 0, "crm_date_later": False, "action": "No outreach",
                        "why": "Lost: " + (loss.get(lid) or "they said no").rstrip(".").lower()}
            not_enrolled[lid] = "closed"
            continue
        ref = answered or first
        quiet = max(0, (today - ref).days - grace) if ref else 0
        final = min(hi, max(lo, running + per_day * quiet))
        heat[lid] = {"final": final, "band": band_of(final), "history": hist, "signal": label, "signal_points": base}

        # the campaign: an email on file and no answer yet, or already started
        sent = [r for r in mine if r["channel"] == "Email" and r["outcome"] == "Sent" and r["step"]]
        talked = any(r["outcome"] in two_way for r in mine)
        email = research.get(lid, {}).get("email", "")
        if sent or (email and not talked):
            start = day(sent[0]["date"]) if sent else day(current[lid]["next_step_date"])
            schedule = [str(start + dt.timedelta(days=n - 1)) for n in rules["campaign"]["days"]]
            stop = next((r for r in mine if r["outcome"] in stop_on), None)
            enrolled[lid] = {"status": "Stopped" if stop else "Scheduled", "sent": len(sent), "schedule": schedule,
                             "stopped": [stop["date"], stop["outcome"]] if stop else None, "email": email,
                             "why_stopped": stop_on[stop["outcome"]] if stop else None}
        else:
            not_enrolled[lid] = "talking" if talked else "no email"

        # the next step, first rule that fits
        crm_date = current[lid]["next_step_date"]
        rep_sent = [r for r in mine if r["channel"] == "Email" and r["outcome"] == "Sent" and not r["step"]]
        asks = [r for r in mine if r["asked_for"]]
        open_ask = None
        if asks:
            last_ask = asks[-1]
            if not any(s["id"] > last_ask["id"] for s in rep_sent):
                open_ask = last_ask
        booked = [r for r in mine if r["outcome"] == "Booked"]
        held = bool(booked) and any(r["outcome"] == "Walk-through held" and r["id"] > booked[-1]["id"] for r in mine)
        calls = [r for r in mine if r["channel"] == "Call"]
        if open_ask:
            rule = "R2"
            if open_ask["promised"]:
                due = day(open_ask["promised"])
                why = f"Asked on {open_ask['date']}; promised to them by {open_ask['promised']}"
            else:
                due = next_business_day(day(open_ask["date"]), rules["ask_due_business_days"])
                why = f"Asked on {open_ask['date']}; due 1 business day later"
            action = "Send what they asked for: " + open_ask["asked_for"]
        elif booked and not held:
            rule = "R3"
            if crm_date:
                due, action = day(crm_date) - dt.timedelta(days=1), f"Confirm the walk-through on {crm_date}"
                why = f"Booked on {booked[-1]['date']}; confirm the day before"
            else:
                due, action = today, "Set the walk-through date"
                why = f"Booked on {booked[-1]['date']} with no date in the CRM"
        elif current[lid]["stage"] == "Proposal sent" and rep_sent and not any(r["outcome"] in two_way and r["date"] > rep_sent[-1]["date"] for r in mine):
            rule, due = "R4", day(rep_sent[-1]["date"]) + dt.timedelta(days=rules["proposal_quiet_days"])
            action, why = "Call about the proposal", f"Proposal sent {rep_sent[-1]['date']}; nothing back since"
        elif current[lid]["stage"] == "Agreement out":
            rule, due = "R5", day(crm_date)
            action, why = "Review the agreement together", f"Set with the owner for {crm_date}"
        elif mine and not talked:
            rule = "R6"
            if len(calls) < 3:
                plan_day = rules["touch_plan_days"][len(calls)]
                due = first + dt.timedelta(days=plan_day - 1)
                off = enrolled.get(lid, {}).get("stopped")
                action = f"Call, try {len(calls) + 1}" + (" (email is off: it bounced)" if off and off[1] == "Bounced" else "")
                why = f"Never reached; try {len(calls) + 1} is due on day {plan_day} of the touch plan"
            else:
                due, action, why = today, "Stop calling", "Three tries with no answer"
        else:
            rule, due = "R7", day(crm_date)
            action = "First call" + (", and campaign email 1 the same day" if lid in enrolled else ", calls only: no email on file")
            why = "No tries yet; the CRM's date"
        late = rule in ("R2", "R4", "R6") and bool(crm_date) and day(crm_date) > due
        nxt[lid] = {"rule": rule, "due": str(due), "overdue_days": max(0, (today - due).days), "crm_date_later": late, "action": action, "why": why}

    for lid, v in nxt.items():
        v["crm_step"], v["crm_date"] = current[lid]["next_step"], current[lid]["next_step_date"]

    bands = {b: sum(1 for h in heat.values() if h["band"] == b) for b in ("Hot", "Warm", "Cold", "Closed", "Merge first")}
    ahead = [lid for lid in sorted(current) if lid not in skip and current[lid]["stage"] in ORDER
             and ORDER.index(current[lid]["stage"]) >= ORDER.index("Proposal sent")
             and not any(r["channel"] == "Email" and r["outcome"] == "Sent" and not r["step"] for r in log_by.get(lid, []))]
    flags = {"overdue": sorted(l for l, v in nxt.items() if v["overdue_days"] > 0), "due_today": sorted(l for l, v in nxt.items() if v["due"] == str(today)),
             "crm_date_later": sorted(l for l, v in nxt.items() if v["crm_date_later"]), "stage_ahead_of_log": ahead}

    # drafts for every scheduled send
    drafts = []
    for lid in sorted(enrolled):
        e = enrolled[lid]
        if e["status"] != "Scheduled":
            continue
        for card, when in zip(cards, e["schedule"]):
            f = fills[lid]
            drafts.append({"lead": lid, "step": card["id"], "date": when, "to": e["email"], "subject": fill(card["subject"], f),
                           "body": fill(card["body"], f) + "\n\n" + signature})

    # the funnel
    calls = [r for r in log_rows if r["channel"] == "Call"]
    outcomes = {k: sum(1 for r in calls if r["outcome"] == k) for k in pts["Call"]}
    reached = outcomes["Call back"] + outcomes["Booked"] + outcomes["Not interested"]
    camp_sent = sum(1 for r in log_rows if r["channel"] == "Email" and r["outcome"] == "Sent" and r["step"])
    replied = sum(1 for r in log_rows if r["outcome"] == "Replied")
    bounced = sum(1 for r in log_rows if r["outcome"] == "Bounced")
    counted = [l for l in sorted(current) if l not in skip]

    def reached_stage(st):
        return [l for l in counted if current[l]["stage"] in ORDER and ORDER.index(current[l]["stage"]) >= ORDER.index(st)]
    steps = [("Counted leads", len(counted)), ("Tried at least once", sum(1 for l in counted if log_by.get(l))),
             ("Walk-through booked or later", len(reached_stage("Walk-through booked"))), ("Proposal sent or later", len(reached_stage("Proposal sent"))),
             ("Agreement out or later", len(reached_stage("Agreement out"))), ("Won", len(reached_stage("Won")))]
    stages = [[steps[0][0], steps[0][1], None]] + [[steps[i][0], steps[i][1], share(steps[i][1], steps[i - 1][1])] for i in range(1, len(steps))]
    booked_set = set(reached_stage("Walk-through booked"))
    by_signal = []
    for row in rules["signal_points"]:
        ls = [l for l in counted if heat[l]["signal"] == row[1]]
        by_signal.append([row[1], len(ls), sum(1 for l in ls if any(r["outcome"] in two_way for r in log_by.get(l, []))), sum(1 for l in ls if l in booked_set)])
    funnel = {"dials": len(calls), "outcomes": outcomes, "owner_reached": reached, "reach_pct": share(reached, len(calls)),
              "voicemail_pct": share(outcomes["Voicemail left"], len(calls)), "booked_per_reached_pct": share(outcomes["Booked"], reached),
              "campaign_sent": camp_sent, "reply_pct": share(replied, camp_sent), "bounce_pct": share(bounced, camp_sent),
              "rep_emails": sum(1 for r in log_rows if r["channel"] == "Email" and r["outcome"] == "Sent" and not r["step"]),
              "walkthroughs_held": sum(1 for r in log_rows if r["outcome"] == "Walk-through held"), "stages": stages, "by_signal": by_signal}

    leads = [{"id": l, "owner": current[l]["owner_name"], "stage": current[l]["stage"], "signal": signals[l], "email_on_file": bool(research.get(l, {}).get("email"))}
             for l in sorted(current)]
    attempts = [dict(r, heat_after=after.get(r["id"])) for r in log_rows]
    out = {"status_date": rules["status_date"], "rep": rules["rep"], "leads": leads, "attempts": attempts, "heat": heat, "bands": bands,
           "next": nxt, "flags": flags,
           "campaign": {"enrolled": {k: {x: v[x] for x in ("status", "sent", "schedule", "stopped", "why_stopped")} for k, v in enrolled.items()},
                        "not_enrolled": not_enrolled, "emails_sent": camp_sent, "replied": replied, "bounced": bounced,
                        "cards": cards, "signature": signature, "drafts": drafts},
           "funnel": funnel}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "outreach.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    msg = (f"{len(log_rows)} logged tries; Hot {bands['Hot']}, Warm {bands['Warm']}, Cold {bands['Cold']}; {len(flags['overdue'])} follow-ups overdue; "
           f"{len(drafts)} campaign drafts for the rep; {funnel['dials']} dials, {reached} owners reached")
    print(msg)
    if not NO_LOG:
        print(f"log row {log('crm/outreach/out/outreach.json; ' + msg, 'DRAFTED for the rep; nothing sent, called, or logged in the CRM')}")


if __name__ == "__main__":
    main()
