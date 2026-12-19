"""Palmquay: one owner email through every gate (fictional company, sample records; added 12/18/2026).

Reads crm/outreach/gates/rules.json, crm/outreach/gates/inputs/*.csv, crm/outreach/gates/system-parts.json,
crm/outreach/out/outreach.json (the drafts, next steps and the try log), crm/outreach/campaign.md (the template),
crm/inputs/prospects.csv (the CRM), crm/outreach/rules.json and CLAUDE.md. Writes crm/outreach/gates/out/gates.json.
No AI model runs in it and nothing is sent: it works out, for every campaign draft, what each gate finds, the state after
each gate, the next step and its due date by rule, the flags where two records disagree, the rate at each gate, how
the inbox sorts, which repeat mistakes have a check, and three planted what-ifs. tests/check_gates.py recounts it.

  python -I -X utf8 crm/outreach/gates/gates.py
"""
import hashlib, copy, csv, datetime as dt, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def p(*a):
    return os.path.join(ROOT, *a)


def rows(*a):
    with open(p(*a), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def day(s):
    return dt.date.fromisoformat(s)


def norm_name(s):
    return set(re.findall(r"[a-z]+", s.lower())) - {"and", "a", "b", "c", "d", "e", "j", "k", "m", "r", "llc"}


def street_of(address):
    """'2809 Pelican Shoal Dr' -> 'Pelican Shoal Dr'; 'Unit 5, 77 Sandpiper Row' -> 'Sandpiper Row'."""
    last = address.split(",")[-1].strip()
    return re.sub(r"^\d+\s+", "", last)


def templates():
    """{E1: (subject, body)} from campaign.md, plus the signature line."""
    t = open(p("crm", "outreach", "campaign.md"), encoding="utf-8").read()
    out = {}
    for m in re.finditer(r"^\[(E\d)\. Day \d+\] Subject: (.+)\n(.+)$", t, re.M):
        out[m.group(1)] = (m.group(2).strip(), m.group(3).strip())
    sig = re.search(r"^\[Sig\.[^\]]*\]\n(.+)$", t, re.M).group(1).strip()
    return out, sig


def locked_match(template, text):
    """W5: the text equals the template word for word outside the [brackets]; returns {bracket: value} or None."""
    names, parts, pos = [], [], 0
    for m in re.finditer(r"\[([^\]]+)\]", template):
        parts.append(re.escape(template[pos:m.start()]))
        parts.append("(.+?)")
        names.append(m.group(1))
        pos = m.end()
    parts.append(re.escape(template[pos:]))
    m = re.fullmatch("".join(parts), text, re.S)
    if not m:
        return None
    vals = {}
    for n, v in zip(names, m.groups()):
        if n in vals and vals[n] != v:
            return None
        vals[n] = v
    return vals


def writing(R, draft, tpl, sig, crm, county):
    """W1-W7 on one draft: [(id, ok, detail)]."""
    body = draft["body"]
    low = body.lower()
    main = body.split("\n\n")[0]
    res = []
    W = {w["id"]: w for w in R["writing"]}
    hits = [ph for ph in W["W1"]["phrases"] if ph in low]
    res.append(("W1", not hits, f"stock phrases found: {', '.join(hits) or 'none'}"))
    res.append(("W2", W["W2"]["needs"].lower() in low, "the opt-out line is there" if W["W2"]["needs"].lower() in low else "no opt-out line"))
    res.append(("W3", W["W3"]["needs"] in body, "signed by Rafael Ibarra, Owner Growth Lead" if W["W3"]["needs"] in body else "not signed by the rep"))
    links = [b for b in W["W4"]["bans"] if b in low]
    res.append(("W4", not links, f"links: {', '.join(links) or 'none'}"))
    subj_t, body_t = tpl[draft["step"]]
    vb = locked_match(body_t, main)
    vs = locked_match(subj_t, draft["subject"])
    sig_ok = body.endswith(sig)
    res.append(("W5", vb is not None and vs is not None and sig_ok,
                "every line matches its template outside the [brackets]" if vb is not None and vs is not None and sig_ok
                else "a line differs from its template"))
    vals = {**(vb or {}), **(vs or {})}
    facts, bad = [], []
    first = crm["owner_name"].split()[0]
    for k, v in vals.items():
        if k == "name":
            (facts if v == first else bad).append(f"name '{v}' = the CRM's first name")
        elif k == "street":
            st = street_of(county["address"]) if county else None
            (facts if v == st else bad).append(f"street '{v}' = the county record ({county['address'] if county else 'none on file'})")
        elif k == "area":
            (facts if v == crm["city"] else bad).append(f"area '{v}' = the CRM's city")
        elif k == "their signal":
            named = [mo for mo in MONTHS if mo in v]
            if named:
                sale = county and county["last_sale"] and MONTHS[day(county["last_sale"]).month - 1]
                (facts if named == [sale] else bad).append(f"month '{named[0]}' = the county record's sale date ({county['last_sale'] if county else 'none'})")
            else:
                ok = "listing" in v and "Listed for rent" in crm["signal"]
                (facts if ok else bad).append(f"'{v}' = the CRM's signal ({crm['signal']})")
    if vb is None or vs is None:
        bad.append("the fill-ins can't be read because a locked line changed")
    res.append(("W6", not bad and bool(facts), "; ".join(facts + [f"NOT ON RECORD: {b}" for b in bad])))
    words = len(re.findall(r"\b[\w'$%]+\b", main))
    res.append(("W7", words < W["W7"]["max_words"], f"{words} words"))
    return res, words


def run_one(R, draft, ctx):
    """Every gate for one draft. Returns the run with the state after each gate."""
    crm, county, bounced, out, tpl, sig = ctx["crm"][draft["lead"]], ctx["county"].get(draft["lead"]), ctx["bounced"], ctx["out"], ctx["tpl"], ctx["sig"]
    send = day(draft["date"])
    gates, flags, state, stopped = [], [], "DRAFTED", None

    def add(gid, result, detail, rule, new_state=None):
        nonlocal state
        if new_state:
            state = new_state
        gates.append({"gate": gid, "result": result, "detail": detail, "rule": rule, "state_after": state})

    nxt = out["next"][draft["lead"]]
    if not ctx.get("agree", True):
        add("start", "STOP", "the rule file and the outreach rules disagree about who sends", "gate 1", "STOPPED")
        return finish(draft, gates, flags, state, "start")
    add("start", "PASS", f"rules read; {draft['lead']}'s next step on file: {nxt['action']} ({nxt['rule']})", "gate 1")
    enrolled = out["campaign"]["enrolled"].get(draft["lead"])
    sched_ok = bool(enrolled) and draft["date"] in enrolled["schedule"]
    add("pick", "PASS" if sched_ok else "STOP", f"{crm['owner_name']}: {crm['signal']}; address from {ctx['research'][draft['lead']]['email_source']}, found {ctx['research'][draft['lead']]['found_on']}",
        "gate 2", None if sched_ok else "STOPPED")
    if not sched_ok:
        return finish(draft, gates, flags, state, "pick")
    # gate 3: still the owner?
    why = []
    if county is None:
        why.append("no county record on file")
    else:
        crm_names, rec_names = norm_name(crm["owner_name"]), norm_name(county["owner_of_record"])
        if not crm_names <= rec_names:
            why.append(f"the owner of record is {county['owner_of_record']}, not {crm['owner_name']}")
        found = day(ctx["research"][draft["lead"]]["found_on"])
        if county["last_sale"] and day(county["last_sale"]) > found:
            why.append(f"sold {county['last_sale']}, after the lead was found {found}")
        if county["listing_status"] in R["stop_listings"]:
            why.append(f"listed: {county['listing_status']}")
    if why:
        add("record", "STOP", "; ".join(why), "gate 3", "STOPPED")
        return finish(draft, gates, flags, state, "record")
    extra = rec_names - crm_names
    detail = f"{county['owner_of_record']} on {county['as_of']}; bought {county['last_sale']}; listing: {county['listing_status']}"
    if extra:
        flags.append({"kind": "CO_OWNER_NOT_IN_CRM", "lead": draft["lead"], "what": f"the county record names a second owner ({county['owner_of_record']}); the CRM has only {crm['owner_name']}",
                      "records": ["crm/inputs/prospects.csv", "crm/outreach/gates/inputs/county-records.csv"], "who": ctx["rep"],
                      "next": "add the co-owner to the CRM, or note why the email goes to one owner", "due": None})
        add("record", "FLAG", detail + "; a second owner isn't in the CRM", "gate 3", "RECORD_OK")
    elif (send - day(county["as_of"])).days > R["record_max_age_days"]:
        reread = (send - dt.timedelta(days=1)).isoformat()
        add("record", "RECHECK", detail + f"; read more than {R['record_max_age_days']} days before the send, so the rep reads it again by {reread}", "gate 3", "RECORD_OK")
        gates[-1]["reread_by"] = reread
    else:
        add("record", "PASS", detail, "gate 3", "RECORD_OK")
    # gate 4: ever bounced?
    hit = [b for b in bounced if b["address"].lower() == draft["to"].lower()]
    if hit:
        add("bounce", "STOP", f"{draft['to']} bounced on {hit[0]['date']} ({hit[0]['source']})", "gate 4", "STOPPED")
        return finish(draft, gates, flags, state, "bounce")
    add("bounce", "PASS", f"{draft['to']} isn't among the {len(bounced)} addresses that ever bounced", "gate 4", "BOUNCE_CLEAR")
    add("draft", "PASS", f"{draft['step']}, subject \"{draft['subject']}\", filled in for {crm['owner_name'].split()[0]}", "gate 5", "DRAFT_FILLED")
    w, words = writing(R, draft, tpl, sig, crm, county)
    miss = [x for x in w if not x[1]]
    gates[-1]["words"] = words
    if miss:
        add("writing", "STOP", "; ".join(f"{i}: {d}" for i, _, d in miss), "gate 6", "STOPPED")
        gates[-1]["rules"] = [{"id": i, "ok": ok, "detail": d} for i, ok, d in w]
        return finish(draft, gates, flags, state, "writing")
    add("writing", "PASS", f"{len(w)} of {len(w)} rules pass", "gate 6", "WRITING_OK")
    gates[-1]["rules"] = [{"id": i, "ok": ok, "detail": d} for i, ok, d in w]
    rv = ctx["review"]
    add("checker", "PASS" if rv["result"] == "PASS" else "STOP", f"{rv['file']}: {rv['line']}", "gate 7", "REVIEWED" if rv["result"] == "PASS" else "STOPPED")
    if rv["result"] != "PASS":
        return finish(draft, gates, flags, state, "checker")
    add("person", "HELD", f"waiting on {ctx['rep']}: he reads it and sends it himself on {draft['date']}", "gate 8", "HELD_FOR_PERSON")
    add("backup", "WAITING", f"after the send on {draft['date']}: a bounce goes on the list the same day (B1); then a tested backup (B2) or calls only (B3)", "gate 9")
    add("replies", "WAITING", "after the send: any answer is sorted by S1 to S6", "gate 10")
    add("learn", "WAITING", "any mistake found on the way goes in the lessons log with its date", "gate 11")
    return finish(draft, gates, flags, state, None)


def finish(draft, gates, flags, state, stopped_at):
    return {"lead": draft["lead"], "step": draft["step"], "date": draft["date"], "to": draft["to"], "subject": draft["subject"], "body": draft["body"],
            "gates": gates, "flags": flags, "state": state, "stopped_at": stopped_at}


def business_day_after(d):
    d += dt.timedelta(days=1)
    while d.weekday() >= 5:
        d += dt.timedelta(days=1)
    return d


def main():
    R = json.load(open(p("crm", "outreach", "gates", "rules.json"), encoding="utf-8"))
    OR = json.load(open(p("crm", "outreach", "rules.json"), encoding="utf-8"))
    out = json.load(open(p("crm", "outreach", "out", "outreach.json"), encoding="utf-8"))
    parts = json.load(open(p("crm", "outreach", "gates", "system-parts.json"), encoding="utf-8"))
    tpl, sig = templates()
    status = day(R["status_date"])
    ctx = {"crm": {r["id"]: r for r in rows("crm", "inputs", "prospects.csv")},
           "county": {r["lead"]: r for r in rows("crm", "outreach", "gates", "inputs", "county-records.csv")},
           "bounced": rows("crm", "outreach", "gates", "inputs", "bounced-ever.csv"),
           "research": {r["lead"]: r for r in rows("crm", "outreach", "inputs", "lead-research.csv")},
           "out": out, "tpl": tpl, "sig": sig, "rep": out["rep"]}
    rv_file = "reviews/phase3b/2026-12-02-32-outreach-tab.md"
    rv_text = open(p(*rv_file.split("/")), encoding="utf-8").read()
    rv_line = next((ln.strip(" #*-|").replace(" | ", ": ") for ln in rv_text.splitlines() if re.search(r"\b(PASS|FAIL)\b", ln)), "")
    ctx["review"] = {"file": rv_file, "line": rv_line[:200], "result": "FAIL" if re.search(r"\bFAIL\b", rv_line) and not re.search(r"\bPASS\b", rv_line) else "PASS"}

    # gate 1: the rule file and the outreach rules agree that a person sends
    cm = open(p("CLAUDE.md"), encoding="utf-8").read()
    rule_quote = re.search(r"Drafts only\. A named person reviews and sends every email\.", cm)
    send_note = OR["campaign"]["send_note"]
    agree = bool(rule_quote) and "the rep reads it and sends it" in send_note and "No email tool is connected" in send_note
    ctx["agree"] = agree
    due = []
    for lid, n in out["next"].items():
        if n["due"] and (day(n["due"]) - status).days <= 14:
            due.append({"lead": lid, "owner": ctx["crm"][lid]["owner_name"], "action": n["action"], "due": n["due"], "late_days": n["overdue_days"], "rule": n["rule"]})
    due.sort(key=lambda x: (-x["late_days"], x["due"]))
    start = {"rule_file": "CLAUDE.md", "rule_quote": rule_quote.group(0) if rule_quote else None, "send_note": send_note, "agree": agree,
             "due": due, "late": sum(1 for d in due if d["late_days"]), "due_14": len(due)}

    runs = [run_one(R, d, ctx) for d in out["campaign"]["drafts"]]
    flags = []
    for r in runs:
        for f in r["flags"]:
            if not any(x["kind"] == f["kind"] and x["lead"] == f["lead"] for x in flags):
                first = min(x["date"] for x in runs if x["lead"] == f["lead"])
                f["due"] = (day(first) - dt.timedelta(days=1)).isoformat()
                f["due_rule"] = "the day before the first email to that owner"
                flags.append(f)
        for nf in r["flags"]:
            nf["due"] = next(x["due"] for x in flags if x["kind"] == nf["kind"] and x["lead"] == nf["lead"])
            nf["due_rule"] = "the day before the first email to that owner"
    for r in runs:
        n = out["next"][r["lead"]]
        r["next"] = ({"who": ctx["rep"], "what": f"read {r['step']} and send it from his own mailbox", "due": r["date"],
                      "why": f"campaign {r['step']} is scheduled for {r['date']}" + (f"; {n['rule']}: {n['action']}, {n['why']}" if r["step"] == "E1" else "")}
                     if r["state"] == "HELD_FOR_PERSON" else {"who": ctx["rep"], "what": f"fix what gate '{r['stopped_at']}' found before anything goes out", "due": r["date"], "why": "a stopped draft never sends"})
    order = [g["id"] for g in R["gates"]]
    rates = []
    for gid in order[1:8]:
        reached = [r for r in runs if any(g["gate"] == gid for g in r["gates"])]
        res = [next(g for g in r["gates"] if g["gate"] == gid)["result"] for r in reached]
        rates.append({"gate": gid, "reached": len(reached), "passed": sum(x in ("PASS", "HELD", "RECHECK") for x in res), "flagged": res.count("FLAG"),
                      "stopped": res.count("STOP"), "pct": round(100 * sum(x in ("PASS", "FLAG", "HELD", "RECHECK") for x in res) / len(reached)) if reached else None})

    # gate 9: bounces in the try log, and what B1-B3 did with each
    tests = rows("crm", "outreach", "gates", "inputs", "address-tests.csv")
    bl = {b["address"].lower(): b for b in ctx["bounced"]}
    bounce_rows = []
    for a in out["attempts"]:
        if a["channel"] == "Email" and a["outcome"] == "Bounced":
            addr = ctx["research"][a["lead"]]["email"]
            listed = bl.get(addr.lower())
            b1 = bool(listed) and listed["date"] == a["date"]
            backups = [t for t in tests if t["lead"] == a["lead"]]
            good = [t for t in backups if t["result"] == "accepts mail"]
            rule = "B2" if good else "B3"
            camp = out["campaign"]["enrolled"].get(a["lead"], {})
            bounce_rows.append({"lead": a["lead"], "owner": ctx["crm"][a["lead"]]["owner_name"], "date": a["date"], "address": addr, "b1_listed_same_day": b1,
                                "backups": backups, "rule": rule,
                                "result": (f"next email goes to {good[0]['address']}, which the rep approves" if good else
                                           "no backup that accepts mail, so the emails stop and the calls go on"),
                                "campaign_says": camp.get("why_stopped"), "agrees": (rule == "B3") == bool(camp.get("stopped"))})

    # gate 10: the inbox, sorted
    two_way = set(OR["two_way"])
    inbox = []
    for m in rows("crm", "outreach", "gates", "inputs", "inbox.csv"):
        txt = f"{m['subject']}\n{m['first_line']}"
        sort = None
        for sid, name, plain, pat, effect in R["reply_sort"]:
            target = m["from"] + "\n" + m["subject"] if sid in ("S1", "S2") else m["first_line"]
            if re.search(pat, target, re.I | re.M):
                sort = (sid, name, effect)
                break
        logged = [a for a in out["attempts"] if a["lead"] == m["lead"] and a["date"] == m["date"] and a["channel"] == "Email"
                  and ((sort[0] == "S1" and a["outcome"] == "Bounced") or (sort[0] in ("S3", "S4", "S5", "S6") and a["outcome"] in two_way))]
        needs_log = sort[0] in ("S1", "S3", "S4", "S5", "S6")
        row = {"id": m["id"], "date": m["date"], "lead": m["lead"], "owner": ctx["crm"][m["lead"]]["owner_name"], "subject": m["subject"],
               "line": m["first_line"], "sort": sort[0], "sort_name": sort[1], "effect": sort[2],
               "in_log": bool(logged) if needs_log else None, "log_id": logged[0]["id"] if logged else None}
        if needs_log and not logged:
            row["flag"] = {"kind": "REPLY_NOT_IN_LOG", "lead": m["lead"], "what": f"{m['id']} from {row['owner']} on {m['date']} isn't in the try log",
                           "records": ["crm/outreach/gates/inputs/inbox.csv", "crm/outreach/inputs/attempts.csv"], "who": ctx["rep"],
                           "next": "log it (a reply adds 20 to the lead's heat) and answer it", "due": business_day_after(day(m["date"])).isoformat(),
                           "due_rule": "1 business day after it came in"}
            flags.append(row["flag"])
        inbox.append(row)
    replies = {"rows": inbox, "sorted": sum(1 for r in inbox if r["sort"]), "unread_after": sum(1 for r in inbox if not r["sort"]),
               "by_sort": {s[1]: sum(1 for r in inbox if r["sort"] == s[0]) for s in R["reply_sort"]}}

    # gate 11: lessons
    les = rows("crm", "outreach", "gates", "inputs", "lessons.csv")
    kinds = []
    for k in sorted({x["kind"] for x in les}, key=lambda k: min(x["date"] for x in les if x["kind"] == k)):
        xs = sorted((x for x in les if x["kind"] == k), key=lambda x: x["date"])
        lc = R["lesson_checks"].get(k)
        repeat = len(xs) >= R["repeat_at"]
        on_time = bool(lc) and repeat and lc["built"] <= xs[R["repeat_at"] - 1]["date"]
        kinds.append({"kind": k, "count": len(xs), "dates": [x["date"] for x in xs], "check": lc["check"] if lc else None, "built": lc["built"] if lc else None,
                      "status": ("CHECK BUILT THE DAY IT REPEATED" if on_time else "REPEAT WITH NO CHECK ON TIME") if repeat else ("WATCHED; CHECK ALREADY BUILT" if lc else "WATCHED")})
    lessons = {"rows": les, "kinds": kinds, "repeats": sum(1 for k in kinds if k["count"] >= R["repeat_at"]),
               "repeats_without_check": sum(1 for k in kinds if k["status"] == "REPEAT WITH NO CHECK ON TIME")}

    # planted what-ifs, on copies in memory; nothing on disk changes
    feat = next(d for d in out["campaign"]["drafts"] if d["lead"] == R["featured"]["lead"] and d["step"] == R["featured"]["step"])
    wi_rows = []
    for w in R["what_if"]:
        d2, c2 = copy.deepcopy(feat), copy.deepcopy(ctx)
        ch = w["change"]
        if "record" in ch:
            c2["county"][d2["lead"]].update(ch["record"])
        if "to" in ch:
            d2["to"] = ch["to"]
        if "body_replace" in ch:
            d2["body"] = d2["body"].replace(*ch["body_replace"])
        if "body_add" in ch:
            first, rest = d2["body"].split("\n\n", 1)
            d2["body"] = first + ch["body_add"] + "\n\n" + rest
        r = run_one(R, d2, c2)
        g = next((x for x in r["gates"] if x["result"] == "STOP"), None)
        wi_rows.append({"id": w["id"], "what": w["what"], "expect": w["expect"], "stopped_at": r["stopped_at"], "detail": g["detail"] if g else None,
                        "caught": r["stopped_at"] == w["expect"], "gates": r["gates"]})
    what_if = {"planted": len(wi_rows), "caught": sum(x["caught"] for x in wi_rows), "rows": wi_rows}

    # the start report: what a session opens on before the batch, each section by its written rule (rules.json start_report)
    inbox_rows = rows("crm", "outreach", "gates", "inputs", "inbox.csv")
    nm, nb, nl = max(inbox_rows, key=lambda x: x["date"]), max(ctx["bounced"], key=lambda x: x["date"]), max(les, key=lambda x: x["date"])
    current = {"status_date": R["status_date"], "owners": len({d["lead"] for d in out["campaign"]["drafts"]}), "drafts": len(runs),
               "newest_message": {"id": nm["id"], "date": nm["date"]}, "newest_bounce": nb["date"], "newest_lesson": nl["date"]}
    lo_i, lo = min(enumerate(rates), key=lambda x: (x[1]["passed"] / x[1]["reached"] if x[1]["reached"] else 1, x[0]))
    held_leads = sorted({r["lead"] for r in runs for x in r["gates"] if x["gate"] == lo["gate"] and x["result"] in ("FLAG", "STOP", "RECHECK")})
    moves = sorted((f for f in flags if f["lead"] in held_leads), key=lambda f: f["due"])
    narrowest = {"gate": lo["gate"], "name": next(x["name"] for x in R["gates"] if x["id"] == lo["gate"]), "passed": lo["passed"], "reached": lo["reached"],
                 "leads": held_leads, "move": {"what": moves[0]["next"], "who": moves[0]["who"], "due": moves[0]["due"], "lead": moves[0]["lead"]} if moves else None}
    waiting = {"held": sum(r["state"] == "HELD_FOR_PERSON" for r in runs), "who": ctx["rep"],
               "flags": [{"kind": f["kind"], "lead": f["lead"], "who": f["who"], "due": f["due"]} for f in sorted(flags, key=lambda f: f["due"])]}
    lock = {}
    for ln in open(p("tests", "LOCK.txt"), encoding="utf-8"):
        bits = ln.split()
        if len(bits) >= 2:
            lock[bits[1]] = bits[0]
    fc = []
    for rel in ["crm/outreach/gates/rules.json"] + ["crm/outreach/gates/inputs/" + n for n in ("county-records.csv", "bounced-ever.csv", "address-tests.csv", "inbox.csv", "lessons.csv")]:
        fp = p(*rel.split("/"))
        problem = None
        if not os.path.exists(fp):
            problem = "missing"
        else:
            try:
                json.load(open(fp, encoding="utf-8")) if rel.endswith(".json") else rows(*rel.split("/"))
            except Exception as e:
                problem = f"won't open: {e}"
            if not problem and hashlib.sha256(open(fp, "rb").read()).hexdigest() != lock.get(rel):
                problem = "changed since it was locked"
        fc.append({"file": rel, "problem": problem})
    start["report"] = {"current": current, "narrowest": narrowest, "waiting": waiting,
                       "lookahead": {"due_14": start["due_14"], "late": start["late"], "first": start["due"][0] if start["due"] else None},
                       "learning": {"kinds": len(kinds), "repeats": lessons["repeats"], "without_check": lessons["repeats_without_check"]},
                       "files": {"checked": len(fc), "ok": sum(1 for x in fc if not x["problem"]), "problems": [x for x in fc if x["problem"]]}}

    featured = next(r for r in runs if r["lead"] == R["featured"]["lead"] and r["step"] == R["featured"]["step"])
    res = {"status_date": R["status_date"], "rep": ctx["rep"], "start": start, "featured": {"lead": featured["lead"], "step": featured["step"]},
           "runs": runs, "rates": rates, "flags": flags, "bounces": {"list": ctx["bounced"], "rows": bounce_rows}, "replies": replies,
           "lessons": lessons, "what_if": what_if,
           "totals": {"drafts": len(runs), "held_for_person": sum(r["state"] == "HELD_FOR_PERSON" for r in runs),
                      "stopped": sum(r["state"] == "STOPPED" for r in runs), "flags": len(flags), "sent_by_this_system": 0},
           "parts": parts,
           "parts_counts": {s: sum(1 for x in parts["parts"] if x[4] == s) for s in ("here", "mine", "notused")}}
    res["bounces"]["list_count"] = len(ctx["bounced"])
    os.makedirs(p("crm", "outreach", "gates", "out"), exist_ok=True)
    text = json.dumps(res, indent=1, ensure_ascii=False) + "\n"
    target = p("crm", "outreach", "gates", "out", "gates.json")
    if not os.path.exists(target) or open(target, encoding="utf-8").read() != text:
        open(target, "w", encoding="utf-8", newline="\n").write(text)
    t = res["totals"]
    print(f"gates: {t['drafts']} drafts, {t['held_for_person']} held for {ctx['rep']}, {t['stopped']} stopped, {t['flags']} flags; "
          f"inbox {replies['sorted']} sorted, {replies['unread_after']} unsorted; repeats {lessons['repeats']}, without a check {lessons['repeats_without_check']}; "
          f"what-if {what_if['caught']} of {what_if['planted']} caught; sent by this system: 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
