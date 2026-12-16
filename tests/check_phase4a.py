"""Phase 4a acceptance check: Unit 4B run as a project (charter, schedule, RAID log, five phase gates), the dashboard's
Project tab, and the "Start here by role" row on the Overview (fictional company, sample records).

Written 12/1/2026 before tools/pm.py existed, so its first run fails. It never imports tools/pm.py or dashboard/build.py:
it reads the raw records itself, works out every date, state, and number its own way, and compares three things that must
agree: its own recount, the hand-written answer key (tests/answer-key-4a.json, hash-locked), and what the project files and
the page show.

    python -I -X utf8 tests/check_phase4a.py              Q1-Q10, prints what it counted, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4a.py --selftest   plants one break per check in a copy (in memory); each must FAIL
Options: --root DIR (check a copy) · --copy (accepted for symmetry with the other checks; nothing here needs the author's machine)

The contract the outputs must meet:
- projects/unit-4b/pm/pm.json holds "status_date", "charter", "schedule", "raid", "gates", "open_decisions", "received_lines",
  "order_lines", and (v2, 12/1, after an outside review) "rag", "change_log", "raci", "stakeholders", "lessons"; charter.md,
  schedule.md, raid.md, gates.md, status.md, raci.md, lessons.md show them, each starting with "*Sample records for a demo."
- each RAID row also has "raised" (a date found in the project's records, on or before the status date) and "related" (other ids).
- each RAID row has id, type, text, owner, status, source (a file) and quote (words found exactly in that file).
- each gate has id, focus_area, plain, exit, signs, evidence, state, date, note.
- section[data-tab="project"]: each number or date it shows is a span with data-pm="<path into pm.json>" (dots, list index by id),
  e.g. data-pm="charter.budget", data-pm="schedule.S10.slip". Quotes use data-src="<file>" (Phase 3b B1 checks those too).
- the Overview holds one [data-roles] block, closed by "</div><!-- /roles -->", with one [data-role] per lane and links href="#tab=<tab>".
- audit/pm-log.csv + audit/pm-log.chain.txt: one row per tools/pm.py run, chained like the other logs.
"""
import copy
import csv
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(HERE)
PROJ = "projects/unit-4b"
PM = PROJ + "/pm"
N_CHECKS = 10
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
ROLES = ["Project management", "Procurement", "Customer success", "Sales", "HR and hiring"]  # 12/15: "HR and hiring" (Phase 4h)
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bseamless(?:ly)?\b", r"\brobust\b", r"\bleverag\w*", r"\bdelve\b",
          r"\bgame[- ]changer\b", r"\bcutting[- ]edge\b", r"\bin production\b", r"\bI (?:coded|programmed)\b", "\u2014"]
LABEL = "*Sample records for a demo."
results = []


def p(*a):
    return os.path.join(ROOT, *[x for part in a for x in part.split("/")])


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def norm(t):
    return re.sub(r"\s+", " ", t.replace("\u2019", "'")).strip()


def day(s):
    return dt.date.fromisoformat(s) if s else None


def money(s):
    return int(re.sub(r"[^0-9]", "", s))


def field(t, name):
    m = re.search(rf"^{re.escape(name)}:\s*(.*)$", t, re.M)
    return m.group(1).strip() if m else None


def table(t, first):
    rows, head = [], None
    for line in t.splitlines():
        if not line.startswith("|"):
            head = None if rows else head
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if c and c[0] == first:
            head = c
            continue
        if head and not set("".join(c)) <= set("-: "):
            rows.append(dict(zip(head, c)))
    return rows


# ------------------------------------------------------------- recount from the records -------------------------------------------------------------
def recount():
    req, fund, po = read(PROJ + "/request.md"), read(PROJ + "/funding.md"), read(PROJ + "/approved/po-PQ-1042.md")
    plan = table(read(PROJ + "/partner-plan.md"), "Line")
    lines = table(po, "SKU")
    track = {r["SKU"]: r for r in table(read(PROJ + "/deliveries/tracking-2026-11-12.md"), "SKU")}
    rcv = {r["SKU"]: int(r["Qty received"]) for r in table(read(PROJ + "/received/receipt-2026-11-12.md"), "SKU")}
    tasks = table(read(PROJ + "/out/tasks.md"), "Task")
    people = table(read("company/people.md"), "Role")
    rules = json.load(open(p("company/rules.json"), encoding="utf-8"))
    pmr = json.load(open(p("company/pm-rules.json"), encoding="utf-8"))
    status_dates = [field(read(PROJ + "/deliveries/tracking-2026-11-12.md"), "As of"), field(read(PROJ + "/received/receipt-2026-11-12.md"), "As of"),
                    field(read(PROJ + "/closeout/2026-11-12-gulfweave-completion.md"), "Date")]
    status_dates += [field(read(PROJ + "/invoices/" + f), "Invoice date") for f in sorted(os.listdir(p(PROJ + "/invoices")))]
    status = max(status_dates)
    budget = money(field(req, "Budget"))
    total = money(re.search(r"^Total:\s*(.*)$", po, re.M).group(1))
    signers = None
    for t_ in rules["approval_tiers"]:  # ordered smallest first; max_amount null = no cap
        if t_["max_amount"] is None or total <= t_["max_amount"]:
            signers = t_["approvers"]
            break
    fm = next(r["Name"] for r in people if r["Role"] == "Facilities Manager")
    charter = {"budget": budget, "budget_line": field(fund, "Budget line"), "order_total": total, "left": money(field(fund, "Available")) - total,
               "request_date": field(req, "Request date"), "order_approved": field(po, "Approved on"), "install_by": field(req, "Install by"),
               "plan_lines": len(plan), "suppliers": len({r["Supplier"] for r in lines}),
               "sponsor": re.match(r"([^,]+),", field(req, "Requested by")).group(1).strip(), "project_manager": fm,
               "budget_owner": field(fund, "Budget owner"), "approval_tier_signers": signers}
    # schedule
    notice = read(PROJ + "/events/2026-11-07-backorder.md")
    sched = [{"id": "S01", "sku": None, "baseline": None, "date": field(req, "Request date"), "state": "DONE", "slip": None},
             {"id": "S02", "sku": None, "baseline": None, "date": field(po, "Approved on"), "state": "DONE", "slip": None},
             {"id": "S03", "sku": None, "baseline": None, "date": field(notice, "Date"),
              "state": "WAITING" if "awaiting approval" in read(PROJ + "/out/change-request-CR-001.md") else "DONE", "slip": None}]
    task_skus = {t["SKU"] for t in tasks}
    dl = []
    for r in sorted(lines, key=lambda r: (r["Promised delivery"], r["SKU"])):
        s, tr = r["SKU"], track.get(r["SKU"], {})
        st, eta = tr.get("Status", ""), tr.get("ETA") or None
        if st == "delivered":
            state = "DONE"
        elif "on hold" in st:
            state, eta = "ON_HOLD", None
        elif eta and eta > r["Promised delivery"]:
            state = "LATE"
        elif s in task_skus:
            state = "AT_RISK"
        else:
            state = "ON_TRACK"
        slip = (day(eta) - day(r["Promised delivery"])).days if eta else None
        dl.append({"sku": s, "baseline": r["Promised delivery"], "date": eta, "state": state, "slip": slip})
    for i, d in enumerate(dl):
        sched.append({"id": f"S{4 + i:02d}", **d})
    open_dates = [d["date"] for d in dl if d["state"] != "DONE" and d["date"]]
    undated = any(d["date"] is None and d["state"] != "DONE" for d in dl)
    inst = field(req, "Install by")
    fc = max(open_dates) if open_dates else None
    i_state = "AT_RISK" if (status < inst and ((fc and fc > inst) or undated)) else ("LATE" if fc and fc > inst else "ON_TRACK")
    sched.append({"id": f"S{4 + len(dl):02d}", "sku": None, "baseline": inst, "date": fc, "state": i_state,
                  "slip": (day(fc) - day(inst)).days if fc else None})
    match = json.load(open(p(PROJ + "/out/match.json"), encoding="utf-8"))
    held = [k for k, v in match["invoices"].items() if v["result"] != "MATCH"]
    sched.append({"id": f"S{5 + len(dl):02d}", "sku": None, "baseline": None, "date": None, "state": "WAITING" if held else "DONE", "slip": None})
    cs = read(PROJ + "/controls/contract-summary.md")
    sched.append({"id": f"S{6 + len(dl):02d}", "sku": None, "baseline": None, "date": None,
                  "state": "NOT_READY" if "NOT_READY" in cs else "READY", "slip": None})
    received = sum(1 for r in lines if rcv.get(r["SKU"], 0) >= int(r["Qty"]))
    # open decisions (G4)
    ar = read(PROJ + "/controls/approval-request.md")
    just = re.search(r"Still needs a person's written justification:\s*([^.\n]+)", ar)
    opened = []
    if "awaiting approval" in read(PROJ + "/out/change-request-CR-001.md"):
        opened.append("CR-001")
    opened += held
    opened += [t["Task"] for t in tasks]
    if just:
        opened.append(just.group(1).strip() + " justifications")
    # gates, by the rules' meaning
    cert = read(PROJ + "/controls/completion-certificate.md")
    recs = [os.path.join(dp, f) for dp, _, fs in os.walk(p(PROJ)) for f in fs if os.sep + "pm" not in dp and f.endswith(".md")]
    charter_signed = any(re.search(r"charter", open(f, encoding="utf-8").read(), re.I) for f in recs)  # no record names a charter at all
    g1_ok = field(req, "Request date") and money(field(fund, "Available")) >= total
    g = [{"id": "G1", "state": ("PASSED" if charter_signed else "PASSED_WITH_EXCEPTION") if g1_ok else "HELD", "date": field(req, "Request date")},
         {"id": "G2", "state": "PASSED" if field(po, "Approved by") and total <= budget else "HELD", "date": field(po, "Approved on")},
         {"id": "G3", "state": "PASSED" if received == len(lines) else "IN_PROGRESS", "date": None},
         {"id": "G4", "state": "HELD" if opened else "PASSED", "date": None},
         {"id": "G5", "state": "NOT_READY" if "NOT READY" in cert or opened else "HELD", "date": None}]
    # RAG by the written rules (company/pm-rules.json "rag")
    cr = json.load(open(p(PROJ + "/out/change-request-CR-001.json"), encoding="utf-8"))
    brief = read(PROJ + "/out/brief.md")
    inst_row = sched[3 + len(dl)]
    rag = {"schedule": "RED" if inst_row["date"] and inst_row["date"] > inst else ("AMBER" if any(d["state"] != "DONE" and d["state"] != "ON_TRACK" for d in dl) else "GREEN"),
           "budget": "RED" if total > budget else ("AMBER" if "awaiting approval" in read(PROJ + "/out/change-request-CR-001.md") and cr["new_total"] > budget else "GREEN"),
           "scope": "RED" if len(lines) < len(plan) else ("AMBER" if re.search(r"MISSING|SCOPE_CONFLICT", brief) else "GREEN")}
    order = ["GREEN", "AMBER", "RED"]
    rag["overall"] = max(rag.values(), key=order.index)
    change = [{"id": "CR-001", "raised": field(notice, "Date"), "old_sku": cr["old_sku"], "new_sku": cr["new_sku"], "cost_change": cr["delta"],
               "new_total": cr["new_total"], "over_budget_by": cr["over_by"], "old_date": cr["old_date"], "new_date": cr["new_date"],
               "decides": cr["approvers"][0], "status": "AWAITING_APPROVAL" if "awaiting approval" in read(PROJ + "/out/change-request-CR-001.md") else "DECIDED"}]
    return {"status_date": status, "charter": charter, "schedule": sched, "received_lines": received, "order_lines": len(lines),
            "open_decisions": opened, "gates": g, "rules": pmr, "rag": rag, "change_log": change}


# ------------------------------------------------------------- load what was built -------------------------------------------------------------
def load():
    cx = {"pm": None, "md": {}, "html": "", "dom": "", "log_ok": None, "log_rows": 0, "rebuild": None}
    if os.path.exists(p(PM + "/pm.json")):
        cx["pm"] = json.load(open(p(PM + "/pm.json"), encoding="utf-8"))
    for n in ("charter", "schedule", "raid", "gates", "status", "raci", "lessons"):
        f = p(f"{PM}/{n}.md")
        cx["md"][n] = open(f, encoding="utf-8").read() if os.path.exists(f) else ""
    page = p("dashboard/index.html")
    cx["html"] = open(page, encoding="utf-8").read() if os.path.exists(page) else ""
    return cx


def section(html_text, tab):
    m = re.search(rf'<section data-tab="{tab}"[^>]*>(.*?)</section>', html_text, re.S)
    return m.group(1) if m else ""


def visible(fragment):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return norm(t.replace("&amp;", "&").replace("&#x27;", "'").replace("&#39;", "'").replace("&quot;", '"'))


def lookup(pm, path):
    cur = pm
    for part in path.split("."):
        if isinstance(cur, list):
            cur = next((x for x in cur if isinstance(x, dict) and x.get("id") == part), None)
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
        if cur is None:
            return None
    return cur


def shown_value(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return {f"{v:,}", f"${v:,}", f"{v:+d}", str(v), f"{v:+d} days", f"{v} days", f"{abs(v)} days early", f"{v} days late"}
    if isinstance(v, str):
        return {v}
    return None


# ------------------------------------------------------------- the checks -------------------------------------------------------------
def q1(_cx):
    lock = read("tests/LOCK.txt")
    want = {"answer-key-4a.json": "tests/answer-key-4a.json", "company/pm-rules.json": "company/pm-rules.json", "tests/frozen-4a.txt": "tests/frozen-4a.txt"}
    bad_lock = []
    for name, rel in want.items():
        hs = re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(name)}\s", lock, re.M)
        if not hs or not os.path.exists(p(rel)) or hs[-1] != sha(rel):
            bad_lock.append(name)
    frozen = [l.split(None, 1) for l in read("tests/frozen-4a.txt").splitlines() if l and not l.startswith("#")]
    changed = [f for h, f in frozen if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    ok = not bad_lock and len(frozen) >= 40 and not changed
    return ok, f"lock lines that don't match {bad_lock}; {len(frozen)} frozen records (want 40+), changed or missing {len(changed)} {changed[:3]}"


def q2(cx, R, KEY):
    pm, md = cx["pm"] or {}, cx["md"]["charter"]
    probs = []
    got = pm.get("charter", {})
    for k_, v in KEY["charter"].items():
        if R["charter"].get(k_) != v:
            probs.append(f"recount {k_}={R['charter'].get(k_)} vs key {v}")
        if got.get(k_) != v:
            probs.append(f"pm.json {k_}={got.get(k_)} vs key {v}")
    shown = [k_ for k_, v in KEY["charter"].items() if isinstance(v, (int, str)) and not any(s in md for s in (shown_value(v) or {str(v)}))]
    sig = [l for l in md.splitlines() if re.search(r"sign", l, re.I) and "____" in l]
    ai_signed = [l for l in md.splitlines() if re.search(r"(signed|approved) by:\s*[^_\s]", l, re.I) and re.search(r"\b(AI|assistant)\b", l)]
    terms = all(t in md for t in ("Purpose", "Objectives", "Scope", "Budget", "Stakeholders", "Approval"))
    ok = got and not probs and not shown and sig and not ai_signed and terms and md.startswith(LABEL)
    return ok, (f"{len(KEY['charter'])} charter facts: recount = key = pm.json, off {probs[:4]}; facts missing from charter.md {shown}; "
                f"blank sign-off lines {len(sig)} (want 1+); signed by the AI {len(ai_signed)}; sections present {terms}; label {md.startswith(LABEL)}")


def q3(cx, R, KEY):
    pm, md = cx["pm"] or {}, cx["md"]["schedule"]
    cols = ("id", "sku", "baseline", "date", "state", "slip")
    off_r = [k["id"] for k, r in zip(KEY["schedule"], R["schedule"]) if any(k[c] != r.get(c) for c in cols)] + \
        (["count"] if len(KEY["schedule"]) != len(R["schedule"]) else [])
    rows = pm.get("schedule", [])
    off_o = [k["id"] for k, r in zip(KEY["schedule"], rows) if any(k[c] != r.get(c) for c in cols)] + (["count"] if len(rows) != len(KEY["schedule"]) else [])
    no_what = [r.get("id") for r in rows if not r.get("what") or not r.get("source") or not os.path.exists(p(r.get("source", "x")))]
    slips = [r["id"] for r in rows if r.get("baseline") and r.get("date") and r.get("slip") != (day(r["date"]) - day(r["baseline"])).days]
    based = sum(1 for r in rows if r.get("baseline"))
    on_md = [r["id"] for r in KEY["schedule"] if r["id"] not in md]
    counts = (pm.get("received_lines"), pm.get("order_lines")) == (KEY["received_lines"], KEY["order_lines"]) == (R["received_lines"], R["order_lines"])
    sd = pm.get("status_date") == KEY["status_date"] == R["status_date"]
    ok = rows and not off_r and not off_o and not no_what and not slips and based >= 8 and not on_md and counts and sd and md.startswith(LABEL)
    return ok, (f"{len(rows)} rows, {based} with a baseline (want 8+); recount vs key off {off_r}; pm.json vs key off {off_o}; rows without a "
                f"name or a real source {no_what}; slip math wrong {slips}; ids missing from schedule.md {on_md}; received {pm.get('received_lines')} of "
                f"{pm.get('order_lines')} (key {KEY['received_lines']} of {KEY['order_lines']}, recount {R['received_lines']}); status date "
                f"{pm.get('status_date')} (key {KEY['status_date']}, recount {R['status_date']}); label {md.startswith(LABEL)}")


def q4(cx, R, KEY):
    pm, md = cx["pm"] or {}, cx["md"]["raid"]
    rows = pm.get("raid", [])
    by = {r.get("id"): r for r in rows}
    off = [k["id"] for k in KEY["raid"] if not by.get(k["id"]) or any(by[k["id"]].get(c) != k[c] for c in ("type", "owner", "source"))]
    extra = sorted(set(by) - {k["id"] for k in KEY["raid"]})
    owners = R["rules"]["raid_owners"]
    bad_owner = [r.get("id") for r in rows if r.get("owner") not in owners]
    no_src = [r.get("id") for r in rows if not r.get("source") or not os.path.exists(p(r.get("source", "x")))]
    bad_q = [r.get("id") for r in rows if r.get("source") and os.path.exists(p(r["source"]))
             and (not r.get("quote") or norm(r["quote"]) not in norm(read(r["source"])))]
    empty = [r.get("id") for r in rows if not r.get("text") or not r.get("status")]
    types = {t: sum(1 for r in rows if r.get("type") == t) for t in ("Risk", "Assumption", "Issue", "Dependency")}
    on_md = [k["id"] for k in KEY["raid"] if k["id"] not in md]
    alltext = " ".join(open(os.path.join(dp, f), encoding="utf-8").read() for dp, _, fs in os.walk(p(PROJ)) for f in fs
                       if os.sep + "pm" not in dp and f.endswith((".md", ".json")))
    bad_raised = [r.get("id") for r in rows if not r.get("raised") or r["raised"] > (pm.get("status_date") or "") or r["raised"] not in alltext]
    gate_ids = {g.get("id") for g in pm.get("gates", [])}
    bad_rel = [r.get("id") for r in rows if any(x not in by and x not in gate_ids for x in r.get("related", []))]
    ok = rows and not off and not extra and not bad_owner and not no_src and not bad_q and not empty and min(types.values()) >= 1 \
        and not on_md and md.startswith(LABEL) and not bad_raised and not bad_rel
    return ok, (f"{len(rows)} rows (key {len(KEY['raid'])}); by type {types}; differ from the key {off}; not in the key {extra}; owner not a "
                f"listed role {bad_owner}; no real source file {no_src}; quote not found word for word in its source {bad_q}; missing text or status "
                f"{empty}; ids missing from raid.md {on_md}; label {md.startswith(LABEL)}; raised date missing, after the status date, or in no record {bad_raised}; "
                f"related ids that don't exist {bad_rel}")


def q5(cx, R, KEY):
    pm, md = cx["pm"] or {}, cx["md"]["gates"]
    rows = pm.get("gates", [])
    rules = R["rules"]["gates"]
    off_r = [k["id"] for k, r in zip(KEY["gates"], R["gates"]) if (k["state"], k["date"]) != (r["state"], r["date"])]
    off_o = [k["id"] for k, r in zip(KEY["gates"], rows) if (k["state"], k["date"]) != (r.get("state"), r.get("date"))] + \
        (["count"] if len(rows) != 5 else [])
    names = [r.get("focus_area") for r in rows] == [g["focus_area"] for g in rules] == \
        ["Initiating", "Planning", "Executing", "Monitoring and Controlling", "Closing"]
    ev = [r.get("id") for r, g in zip(rows, rules) if r.get("evidence") != g["evidence"] or not all(os.path.exists(p(e)) for e in r.get("evidence", []))]
    parts = [r.get("id") for r in rows if not r.get("exit") or not r.get("signs") or not r.get("plain")]
    passed = ("PASSED", "PASSED_WITH_EXCEPTION")
    order = [r.get("id") for i, r in enumerate(rows) if r.get("state") in passed and any(x.get("state") not in passed for x in rows[:i])]
    exc = [r.get("id") for r in rows if r.get("state") == "PASSED_WITH_EXCEPTION" and not any(x.get("type") == "Issue" and r.get("id") in x.get("related", []) for x in pm.get("raid", []))]
    dec = pm.get("open_decisions") == KEY["open_decisions"] == R["open_decisions"]
    on_md = [k["id"] for k in KEY["gates"] if k["id"] not in md or k["state"] not in md]
    ok = rows and not off_r and not off_o and names and not ev and not parts and not order and dec and not on_md and md.startswith(LABEL) and not exc
    return ok, (f"exceptions with no RAID issue pointing at them {exc}; {len(rows)} gates; recount vs key off {off_r}; pm.json vs key off {off_o}; focus-area names in order {names}; evidence not as the "
                f"rules or missing {ev}; missing exit items, signer, or plain question {parts}; passed after an unpassed gate {order}; open decisions "
                f"{len(pm.get('open_decisions') or [])} = key {len(KEY['open_decisions'])} = recount {len(R['open_decisions'])}: {dec}; "
                f"missing from gates.md {on_md}; label {md.startswith(LABEL)}")


def q6(cx, R, KEY):
    pm, h = cx["pm"] or {}, cx["html"]
    sec = section(h, "project")
    nav = bool(re.search(r'<button[^>]*data-for="project"[^>]*>Project</button>', h))
    tags = re.findall(r'<span[^>]*data-pm="([^"]+)"[^>]*>(.*?)</span>', sec, re.S)
    wrong = []
    for path, shown in tags:
        v = lookup(pm, path)
        sv = shown_value(v)
        if sv is None or norm(re.sub(r"<[^>]+>", "", shown)) not in sv:
            wrong.append((path, norm(re.sub(r"<[^>]+>", "", shown))[:20], v))
    srcs = re.findall(r'data-src="([^"]+)"[^>]*>(.*?)</span>', sec, re.S)
    bad_src = [f for f, t in srcs if not os.path.exists(p(f)) or norm(visible(t)) not in norm(read(f))]
    vis = visible(sec)
    terms = R["rules"]["terms"]
    undefined = [t for t, d in terms.items() if norm(d) not in vis]
    must = [("charter.budget", 1), ("charter.order_total", 1), ("charter.install_by", 1)] + [(f"schedule.{s['id']}.state", 1) for s in KEY["schedule"]] \
        + [(f"raid.{r['id']}.id", 1) for r in KEY["raid"]] + [(f"gates.{g['id']}.state", 1) for g in KEY["gates"]] \
        + [(f"rag.{a}.state", 1) for a in ("schedule", "budget", "scope", "overall")] + [("change_log.CR-001.status", 1)] \
        + [(f"raci.X{i + 1}.A", 1) for i in range(len(KEY["raci_accountable"]))] + [(f"stakeholders.K{i + 1}.name", 1) for i in range(len(KEY["stakeholders"]))]
    paths = {t for t, _ in tags}
    absent = [m for m, _ in must if m not in paths]
    sample = "sample records" in vis.lower()
    dom = cx.get("dom", "")
    shown_tab = bool(re.search(r'<section data-tab="project"[^>]*class="on"', dom)) and 'data-errors="0"' in dom if dom else None
    ok = sec and nav and len(tags) >= 40 and not wrong and not bad_src and not undefined and not absent and sample and shown_tab is not False
    return ok, (f"tab {bool(sec)}, nav button {nav}; {len(tags)} tagged values (want 40+), wrong {wrong[:4]}; must-show values missing {absent[:5]}; "
                f"{len(srcs)} quotes, not found word for word {bad_src[:3]}; terms not defined on the tab {undefined}; says 'sample records' {sample}; "
                f"headless {'not run' if shown_tab is None else ('shows the tab, 0 script errors' if shown_tab else 'did NOT show the tab cleanly')}")


def q7(cx, R, KEY):
    h = cx["html"]
    ov = section(h, "overview")
    m = re.search(r"<div[^>]*data-roles[^>]*>(.*?)</div>\s*<!-- /roles -->", ov, re.S)  # the build adds a line break after each </div>
    block = m.group(1) if m else ""
    roles = re.findall(r'data-role="([^"]+)"', block)
    tabs = set(re.findall(r'<section data-tab="([^"]+)"', h))
    per = {}
    for r in roles:
        mm = re.search(rf'data-role="{re.escape(r)}"(.*?)(?=data-role="|$)', block, re.S)
        per[r] = re.findall(r'href="#tab=(\w+)"', mm.group(1) if mm else "")
    dead = sorted({t for v in per.values() for t in v if t not in tabs})
    empty = [r for r, v in per.items() if not v]
    pm_has = "project" in per.get("Project management", [])
    covered = sorted(tabs - {"overview"} - {t for v in per.values() for t in v})
    ok = roles == ROLES and not dead and not empty and pm_has and not covered
    return ok, (f"roles {roles} (want {ROLES}); links per role { {r: len(v) for r, v in per.items()} }; links to tabs that don't exist {dead}; "
                f"roles with no link {empty}; Project tab under Project management {pm_has}; tabs under no role {covered}")


def q8(cx, R, KEY):
    texts = dict(cx["md"])
    texts["project tab"] = visible(section(cx["html"], "project"))
    texts["role row"] = visible(re.search(r"<div[^>]*data-roles.*?<!-- /roles -->", section(cx["html"], "overview"), re.S).group(0)) \
        if re.search(r"data-roles", section(cx["html"], "overview")) else ""
    hits = {n: [m.group(0) for pat in BANNED for m in re.finditer(pat, t, re.I)] for n, t in texts.items()}
    hits = {n: v for n, v in hits.items() if v}
    empty = [n for n, t in texts.items() if not t.strip()]
    ok = not hits and not empty
    return ok, f"{len(texts)} texts read; banned words or dashes {hits}; empty {empty}"


def chain_ok(log, chain):
    if not os.path.exists(p(log)):
        return False, 0
    lines = open(p(log), encoding="utf-8", newline="").read().rstrip("\n").split("\n")
    links = open(p(chain), encoding="utf-8").read().split() if os.path.exists(p(chain)) else []
    h, good = hashlib.sha256(lines[0].rstrip("\r").encode()).hexdigest(), 0
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line.rstrip("\r")).encode("utf-8")).hexdigest()
        good += i < len(links) and links[i] == h
    return good == len(lines) - 1 == len(links) and len(links) > 0, len(links)


def q9(cx, R, KEY):
    probs = []
    ok_chain, n = chain_ok("audit/pm-log.csv", "audit/pm-log.chain.txt")
    rows = list(csv.reader(open(p("audit/pm-log.csv"), encoding="utf-8").read().splitlines()[1:])) if os.path.exists(p("audit/pm-log.csv")) else []
    signed = [r for r in rows if len(r) == 6 and re.search(r"\b(signed|approved|sent|paid)\b", r[5], re.I) and not re.search(r"\bnot\b|\bblank\b", r[5], re.I)]
    same = None
    if os.path.exists(p("tools/pm.py")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("tools/pm.py"), "--root", ROOT, "--out", tmp, "--no-log"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            if r.returncode != 0:
                probs.append("tools/pm.py --out failed: " + (r.stdout + r.stderr)[-160:])
            else:
                names = sorted(os.listdir(tmp))
                shipped = sorted(os.listdir(p(PM))) if os.path.isdir(p(PM)) else []
                diff = [f for f in names if f not in shipped or open(os.path.join(tmp, f), "rb").read() != open(p(f"{PM}/{f}"), "rb").read()]
                same = not diff and names == shipped and len(names) == 8
                if not same:
                    probs.append(f"a fresh run differs from the shipped files: {diff or (names, shipped)}")
    else:
        probs.append("no tools/pm.py")
    ok = ok_chain and n >= 1 and not signed and same and not probs
    return ok, (f"pm log: {n} rows, chain verifies {ok_chain}; rows that say the AI signed, approved, sent, or paid {len(signed)}; fresh run into a temp "
                f"folder equals the shipped 8 files {same}; {probs}")


def q10(cx, R, KEY):
    pm, md = cx["pm"] or {}, cx["md"]
    probs = []
    rag = {a: (pm.get("rag", {}).get(a) or {}).get("state") for a in ("schedule", "budget", "scope", "overall")}
    if not (rag == KEY["rag"] == R["rag"]):
        probs.append(f"RAG pm.json {rag} / key {KEY['rag']} / recount {R['rag']}")
    no_reason = [a for a in rag if not (pm.get("rag", {}).get(a) or {}).get("why")]
    cols = list(KEY["change_log"][0].keys())
    got_cl = [{c: r.get(c) for c in cols} for r in pm.get("change_log", [])]
    if not (got_cl == KEY["change_log"] == R["change_log"]):
        probs.append(f"change log pm.json {got_cl} / key {KEY['change_log']} / recount {R['change_log']}")
    raci = pm.get("raci", [])
    one_a = [r.get("id") for r in raci if not isinstance(r.get("A"), str) or not r.get("A")]
    acc = [r.get("A") for r in raci]
    roles = set(R["rules"]["raci_roles"])
    bad_roles = [r.get("id") for r in raci if {r.get("R"), r.get("A")} - roles or set(r.get("C", [])) - roles or set(r.get("I", [])) - roles]
    if acc != KEY["raci_accountable"] or [{k_: v_ for k_, v_ in r.items() if k_ != "id"} for r in raci] != R["rules"]["raci"]:
        probs.append(f"RACI accountable {acc} vs key {KEY['raci_accountable']}, or rows differ from the rules")
    sh = pm.get("stakeholders", [])
    names = [s.get("name") for s in sh]
    recs = " ".join(read(f) for f in ("company/people.md", PROJ + "/request.md", PROJ + "/approved/po-PQ-1042.md"))
    unknown = [n for n in names if not n or n not in recs]
    bad_drafts = [d for s in sh for d in s.get("drafts", []) if not os.path.exists(p(d))]
    if names != KEY["stakeholders"]:
        probs.append(f"stakeholders {names} vs key {KEY['stakeholders']}")
    ids = {r.get("id") for r in pm.get("raid", [])}
    les = pm.get("lessons", [])
    bad_les = [l.get("id") for l in les if not l.get("cites") or any(x not in ids for x in l["cites"]) or not l.get("next_time")]
    files = {n: md.get(n, "") for n in ("status", "raci", "lessons")}
    bad_md = [n for n, t in files.items() if not t.startswith(LABEL)]
    shown = [x for x in ("RED", "AMBER", "CR-001", "Accountable") + tuple(KEY["stakeholders"]) if x not in files["status"] + files["raci"]]
    ok = not probs and not no_reason and not one_a and not bad_roles and not unknown and not bad_drafts and len(les) == KEY["lessons"] \
        and not bad_les and not bad_md and not shown and len(raci) == len(KEY["raci_accountable"])
    return ok, (f"RAG {rag} (each with its rule: missing {no_reason}); change log {len(got_cl)} row(s); RACI {len(raci)} rows, rows without one "
                f"Accountable {one_a}, roles not in the list {bad_roles}; stakeholders {len(names)}, not found in the records {unknown}, drafts "
                f"that don't exist {bad_drafts}; lessons {len(les)} (key {KEY['lessons']}), uncited or no next-time line {bad_les}; md files "
                f"without the label {bad_md}; key values missing from status.md / raci.md {shown}; {probs}")


# ------------------------------------------------------------- run -------------------------------------------------------------
CHECKS = [("Q1 inputs locked; no earlier record changed", q1), ("Q2 charter: recount = key = pm.json, shown, unsigned", q2),
          ("Q3 schedule: dates and slips from the records", q3), ("Q4 RAID log: every row sourced and quoted", q4),
          ("Q5 five gates named by focus area, states from the records", q5), ("Q6 the Project tab shows pm.json exactly", q6),
          ("Q7 Start here by role: 4 lanes, live links", q7), ("Q8 wording: no banned words, no long dashes", q8),
          ("Q9 pm log chained; a fresh run equals the shipped files", q9),
          ("Q10 status report, change log, RACI, stakeholders, lessons", q10)]


def browser():
    for b in BROWSERS:
        if os.path.exists(b):
            return b
    return None


def dump(page, frag):
    b = browser()
    if not b or not os.path.exists(page):
        return ""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
        r = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000",
                            "--dump-dom", "file:///" + page.replace("\\", "/") + frag], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    return r.stdout


def run_all(cx, R, KEY, quiet=False):
    out = []
    for name, fn in CHECKS:
        try:
            ok, counted = fn(cx) if fn is q1 else fn(cx, R, KEY)
        except Exception as e:  # a crash is a FAIL, never a pass
            ok, counted = False, f"crashed: {type(e).__name__}: {e}"
        out.append((bool(ok), name, counted))
        if not quiet:
            print(f"{'PASS' if ok else 'FAIL'} - {name}\n       counted: {counted}")
    return out


def selftest(cx, R, KEY):
    def plant(desc, check_i, fn):
        c = copy.deepcopy(cx)
        fn(c)
        res = run_all(c, R, KEY, quiet=True)[check_i]
        caught = not res[0]
        print(f"{'caught' if caught else 'MISSED'} - {desc} -> {res[1].split(' ')[0]}")
        return caught

    def wrong_date(c):
        next(r for r in c["pm"]["schedule"] if r["id"] == "S10")["date"] = "2026-11-24"

    def bad_quote(c):
        c["pm"]["raid"][0]["quote"] = "this sentence is in no record"

    def gate_passed(c):
        c["pm"]["gates"][4]["state"] = "PASSED"

    def page_num(c):
        c["html"] = re.sub(r'(data-pm="charter\.budget"[^>]*>)\$5,200', r"\g<1>$5,300", c["html"], count=1)

    def dead_link(c):
        c["html"] = c["html"].replace('href="#tab=project"', 'href="#tab=projekt"', 1)

    def banned(c):
        c["md"]["charter"] += "\nThis is fake.\n"

    def budget(c):
        c["pm"]["charter"]["budget"] = 5300

    def rag_green(c):
        c["pm"]["rag"]["schedule"]["state"] = "GREEN"

    plans = [("a wrong delivery date in the schedule", 2, wrong_date), ("a RAID quote that isn't in its source", 3, bad_quote),
             ("the Closing gate marked PASSED", 4, gate_passed), ("the charter budget changed on the page", 5, page_num),
             ("a role link to a tab that doesn't exist", 6, dead_link), ("the word 'fake' in the charter", 7, banned),
             ("the charter budget changed in pm.json", 1, budget), ("the schedule's RAG turned GREEN", 9, rag_green)]
    if cx["pm"] is None:
        print("FAIL - self-test needs the built files (projects/unit-4b/pm/pm.json)")
        return 1
    caught = sum(plant(d, i, f) for d, i, f in plans)
    # Q1 and Q9 read files on disk, so their breaks go into a throwaway copy of the folders they read
    global ROOT
    real, disk = ROOT, 0
    for desc, idx, rel, add in (("one earlier record edited (the request)", 0, PROJ + "/request.md", "\nBedroom wall B: 11 ft\n"),
                                ("a row slipped into the pm log without its chain link", 8, "audit/pm-log.csv",
                                 "2026-12-01T00:00:00,someone,unit-4b,edit,x,y\n")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for d in ("projects", "company", "tests", "audit", "tools", "vendors", "dashboard"):
                shutil.copytree(os.path.join(real, d), os.path.join(tmp, d), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4"))
            with open(os.path.join(tmp, *rel.split("/")), "a", encoding="utf-8", newline="") as f:
                f.write(add)
            ROOT = tmp
            try:
                c2 = load()
                ok, _ = CHECKS[idx][1](c2) if idx == 0 else CHECKS[idx][1](c2, R, KEY)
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
    if not os.path.isdir(p("vendors")):
        print(f"FAIL - root {ROOT} has no vendors/ folder")
        return 1
    KEY = json.load(open(p("tests/answer-key-4a.json"), encoding="utf-8"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, KEY)
    cx["dom"] = dump(p("dashboard/index.html"), "#tab=project") if section(cx["html"], "project") else ""
    res = run_all(cx, R, KEY)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
