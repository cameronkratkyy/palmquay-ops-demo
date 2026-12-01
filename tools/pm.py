"""Unit 4B run as a project (Phase 4a): drafts the charter, the schedule against its baseline, the RAID log, and the five
phase gates from the project's records and company/pm-rules.json (fictional company, sample records).

    python -I -X utf8 tools/pm.py                     write projects/unit-4b/pm/ (5 files) and add one row to audit/pm-log.csv
    python -I -X utf8 tools/pm.py --out DIR --no-log  write the 5 files to DIR only (tests/check_phase4a.py Q9 uses this)
Options: --root DIR (run on a copy)

It reads records and never changes one. It drafts for people: every sign-off it writes is blank, and it sends, signs, orders,
and pays nothing. Its outputs carry no timestamp, so the same records always give the same files byte for byte.
"""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = "projects/unit-4b"
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, *PROJ.split("/"), "pm")
NO_LOG = "--no-log" in sys.argv
LOG = os.path.join(ROOT, "audit", "pm-log.csv")
CHAIN = os.path.join(ROOT, "audit", "pm-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"
LABEL = ("*Sample records for a demo. The AI drafted this from the records named below; a named person checks it and signs. "
         "Nothing here was signed, sent, ordered, or paid by the AI.*")


def path(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(path(rel), encoding="utf-8").read()


def norm(t):
    return re.sub(r"\s+", " ", t.replace("’", "'")).strip()


def field(t, name):
    m = re.search(rf"^{re.escape(name)}:\s*(.*)$", t, re.M)
    if not m:
        raise SystemExit(f"stop: '{name}' not found")
    return m.group(1).strip()


def dollars(s):
    return int(re.sub(r"[^0-9]", "", s))


def usd(n):
    return f"${n:,}"


def days(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def rows(t, first):
    out, head = [], None
    for line in t.splitlines():
        if not line.startswith("|"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if c[0] == first:
            head = c
        elif head and not set("".join(c)) <= set("-: "):
            out.append(dict(zip(head, c)))
    return out


def quote(rel, s):
    """Words copied from a record; stop if they aren't in it word for word."""
    if norm(s) not in norm(read(rel)):
        raise SystemExit(f"stop: quote not found in {rel}: {s[:60]}")
    return s


# ------------------------------------------------------------- read the records -------------------------------------------------------------
rules = json.loads(read("company/pm-rules.json"))
co = json.loads(read("company/rules.json"))
req, fund, po = read(f"{PROJ}/request.md"), read(f"{PROJ}/funding.md"), read(f"{PROJ}/approved/po-PQ-1042.md")
plan = rows(read(f"{PROJ}/partner-plan.md"), "Line")
order = rows(po, "SKU")
track_t = read(f"{PROJ}/deliveries/tracking-2026-11-12.md")
track = {r["SKU"]: r for r in rows(track_t, "SKU")}
rcpt_t = read(f"{PROJ}/received/receipt-2026-11-12.md")
rcpt = {r["SKU"]: int(r["Qty received"]) for r in rows(rcpt_t, "SKU")}
tasks = rows(read(f"{PROJ}/out/tasks.md"), "Task")
cr_t = read(f"{PROJ}/out/change-request-CR-001.md")
cr = json.loads(read(f"{PROJ}/out/change-request-CR-001.json"))
notice = read(f"{PROJ}/events/2026-11-07-backorder.md")
match = json.loads(read(f"{PROJ}/out/match.json"))
summary = read(f"{PROJ}/controls/contract-summary.md")
cert = read(f"{PROJ}/controls/completion-certificate.md")
areq = read(f"{PROJ}/controls/approval-request.md")
credit = json.loads(read(f"{PROJ}/exceptions/freight-credit.json"))
people = {r["Role"]: r["Name"] for r in rows(read("company/people.md"), "Role")}
inv_dates = [field(read(f"{PROJ}/invoices/{f}"), "Invoice date") for f in sorted(os.listdir(path(f"{PROJ}/invoices")))]

STATUS = max([field(track_t, "As of"), field(rcpt_t, "As of"), field(read(f"{PROJ}/closeout/2026-11-12-gulfweave-completion.md"), "Date")] + inv_dates)
budget, total = dollars(field(req, "Budget")), dollars(field(po, "Total"))
available = dollars(field(fund, "Available"))
install = field(req, "Install by")
requester = field(req, "Requested by")
sponsor = requester.split(",")[0].strip()
pm_name = people[rules["roles"]["project_manager"]]
suppliers = sorted({r["Supplier"] for r in order})
tier = next(t for t in co["approval_tiers"] if t["max_amount"] is None or total <= t["max_amount"])
item_of = {r["SKU"]: r["Item"] for r in order}

# ------------------------------------------------------------- charter -------------------------------------------------------------
charter = {"budget": budget, "budget_line": field(fund, "Budget line"), "order_total": total, "left": available - total,
           "request_date": field(req, "Request date"), "order_approved": field(po, "Approved on"), "install_by": install,
           "plan_lines": len(plan), "suppliers": len(suppliers), "sponsor": sponsor, "project_manager": pm_name,
           "budget_owner": field(fund, "Budget owner"), "approval_tier_signers": tier["approvers"], "tier_max": tier["max_amount"]}

# ------------------------------------------------------------- schedule -------------------------------------------------------------
task_by = {t["SKU"]: t for t in tasks}
cr_waiting = "awaiting approval" in cr_t
sched = [{"id": "S01", "what": "Request received", "sku": None, "baseline": None, "date": charter["request_date"], "state": "DONE", "slip": None,
          "source": f"{PROJ}/request.md", "note": f"From {requester}"},
         {"id": "S02", "what": "Order PQ-1042 approved", "sku": None, "baseline": None, "date": charter["order_approved"], "state": "DONE", "slip": None,
          "source": f"{PROJ}/approved/po-PQ-1042.md", "note": f"Approved by {field(po, 'Approved by')} at {usd(total)}"},
         {"id": "S03", "what": "Sofa backorder notice; change request CR-001 raised", "sku": None, "baseline": None, "date": field(notice, "Date"),
          "state": "WAITING" if cr_waiting else "DONE", "slip": None, "source": f"{PROJ}/events/2026-11-07-backorder.md",
          "note": "CR-001 waits for the Facilities Manager" if cr_waiting else "CR-001 decided"}]
deliv = []
for r in sorted(order, key=lambda r: (r["Promised delivery"], r["SKU"])):
    sku, promised = r["SKU"], r["Promised delivery"]
    t = track[sku]
    eta = t["ETA"] or None
    if t["Status"] == "delivered":
        state, note = "DONE", f"Delivered; {rcpt.get(sku, 0)} of {r['Qty']} on the receipt"
    elif "on hold" in t["Status"]:
        state, eta, note = "ON_HOLD", None, "On hold for change request CR-001, so no date"
    elif eta and eta > promised:
        state, note = "LATE", f"{days(promised, eta)} days past the promised date; task {task_by[sku]['Task']}" if sku in task_by else "Late"
    elif sku in task_by:
        state, note = "AT_RISK", f"On time, but task {task_by[sku]['Task']} is open: {task_by[sku]['Exception']}"
    else:
        state, note = "ON_TRACK", f"Tracking says {t['Status']}"
    deliv.append({"what": f"Delivered: {r['Item'].lower()}", "sku": sku, "baseline": promised, "date": eta, "state": state,
                  "slip": days(promised, eta) if eta else None, "source": f"{PROJ}/deliveries/tracking-2026-11-12.md", "note": note})
for i, d in enumerate(deliv):
    sched.append({"id": f"S{4 + i:02d}", **d})
open_dates = [d["date"] for d in deliv if d["state"] != "DONE" and d["date"]]
undated = [d for d in deliv if d["state"] != "DONE" and not d["date"]]
forecast = max(open_dates) if open_dates else None
inst_state = "AT_RISK" if STATUS < install and ((forecast and forecast > install) or undated) else ("LATE" if forecast and forecast > install else "ON_TRACK")
n = len(sched) + 1
sched.append({"id": f"S{n:02d}", "what": "Both rooms installed", "sku": None, "baseline": install, "date": forecast, "state": inst_state,
              "slip": days(install, forecast) if forecast else None, "source": f"{PROJ}/request.md",
              "note": f"Forecast = the latest tracking date of any item not yet delivered ({forecast})" + (f"; the {undated[0]['what'].split(': ')[1]} has no date" if undated else "")})
held = [k for k, v in match["invoices"].items() if v["result"] != "MATCH"]
sched.append({"id": f"S{n + 1:02d}", "what": "Invoices matched and approved for payment", "sku": None, "baseline": None, "date": None,
              "state": "WAITING" if held else "DONE", "slip": None, "source": f"{PROJ}/out/match.md",
              "note": f"{len(match['invoices']) - len(held)} of {len(match['invoices'])} match; held: {', '.join(held)}"})
sched.append({"id": f"S{n + 2:02d}", "what": "Close-out signed", "sku": None, "baseline": None, "date": None,
              "state": "NOT_READY" if "NOT_READY" in summary else "READY", "slip": None, "source": f"{PROJ}/controls/contract-summary.md",
              "note": "Completion certificate not ready to sign; both signatures blank"})
received = sum(1 for r in order if rcpt.get(r["SKU"], 0) >= int(r["Qty"]))

# ------------------------------------------------------------- RAID log -------------------------------------------------------------
bed = next(d for d in deliv if d["sku"] == "GW-BED-Q")
sofa_ship = re.search(r"new ship date (\d{4}-\d\d-\d\d)", notice).group(1)
kc = match["invoices"]["INV-KC-3307"]
just = re.search(r"Still needs a person's written justification:\s*([^.\n]+)", areq).group(1).strip()
gw_credit = credit["suppliers"]["Gulfweave Furnishings"]["credit"]
TR, CRF, AR, BR, MT, CS = (f"{PROJ}/deliveries/tracking-2026-11-12.md", f"{PROJ}/out/change-request-CR-001.md", f"{PROJ}/controls/approval-request.md",
                           f"{PROJ}/out/brief.md", f"{PROJ}/out/match.md", f"{PROJ}/controls/contract-summary.md")
raid = [
    {"id": "R1", "type": "Risk", "owner": "Facilities Manager", "source": TR, "quote": quote(TR, "Gulfweave Furnishings | delayed | 2026-11-25"),
     "text": f"The rooms won't be ready by {install} unless the bed comes early: tracking says {bed['date']}, and the sofa has no date.",
     "response": f"Tell {sponsor} now: the drafted update covers the bed and the dresser, so add the sofa; a {gw_credit} freight credit request to Gulfweave is drafted.", "status": "Open"},
    {"id": "R2", "type": "Risk", "owner": "Facilities Manager", "source": CRF, "quote": quote(CRF, f"the change puts the project ${cr['over_by']} over budget"),
     "text": f"If CR-001 is approved as written, the project goes {usd(cr['over_by'])} over its {usd(budget)} budget.",
     "response": "The Facilities Manager decides CR-001; Finance owns the budget line, so it should be asked before going over it.", "status": "Open"},
    {"id": "R3", "type": "Risk", "owner": "Facilities Manager", "source": AR, "quote": quote(AR, "Only Gulfweave Furnishings offers an in-spec bed frame, queen."),
     "text": "The bed and the dresser each come from one supplier, so there is no fallback if either slips again.",
     "response": "The Facilities Manager writes the single-source reason on the approval request.", "status": "Open"},
    {"id": "A1", "type": "Assumption", "owner": "Property Manager", "source": BR, "quote": quote(BR, "a king needs 124 in (76 in + 24 in each side)"),
     "text": "The bed is a queen, not the king that was asked for: a king needs 124 in and the shortest known bedroom wall is 120 in.",
     "response": f"{sponsor} confirms the queen (the brief's question).", "status": "Open until confirmed"},
    {"id": "A2", "type": "Assumption", "owner": "Property Manager", "source": BR, "quote": quote(BR, "MISSING: ask once"),
     "text": "Bedroom wall B was never measured; the plan treats wall A (10 ft) as the shortest wall.",
     "response": f"{sponsor} sends the wall B length (the brief's question).", "status": "Open until measured"},
    {"id": "A3", "type": "Assumption", "owner": "Facilities Manager", "source": f"{PROJ}/approved/po-PQ-1042.md",
     "quote": quote(f"{PROJ}/approved/po-PQ-1042.md", "The accent chair's fabric was confirmed as performance fabric by Dana Reyes on 2026-11-06."),
     "text": "The accent chair's listing didn't name its fabric, so it was treated as unknown until a person checked it.",
     "response": "Confirmed by the Facilities Manager before the order.", "status": "Confirmed"},
    {"id": "I1", "type": "Issue", "owner": "Facilities Manager", "source": f"{PROJ}/events/2026-11-07-backorder.md",
     "quote": quote(f"{PROJ}/events/2026-11-07-backorder.md", f"backordered; new ship date {sofa_ship}"),
     "text": f"The sofa is backordered to {sofa_ship}, {days(install, sofa_ship)} days after the install date.",
     "response": "Change request CR-001 offers a substitute; it waits for the Facilities Manager.", "status": "Open"},
    {"id": "I2", "type": "Issue", "owner": "Facilities Manager", "source": CRF, "quote": quote(CRF, "Status: awaiting approval by Facilities Manager (Dana Reyes)."),
     "text": f"CR-001 dates the substitute sofa {cr['new_date']}, a date that passed while it waited (status date {STATUS}).",
     "response": "Get a new delivery date from Gulfweave before anyone signs CR-001.", "status": "Open"},
    {"id": "I3", "type": "Issue", "owner": "Facilities Manager", "source": f"{PROJ}/out/tasks.md",
     "quote": quote(f"{PROJ}/out/tasks.md", f"ETA {bed['date']}, 5 days after the install date {install}"),
     "text": f"The bed is {bed['slip']} days past its promised date ({bed['baseline']} to {bed['date']}).",
     "response": f"Task {task_by['GW-BED-Q']['Task']}; the freight credit request is drafted.", "status": "Open"},
    {"id": "I4", "type": "Issue", "owner": "Facilities Manager", "source": f"{PROJ}/out/tasks.md",
     "quote": quote(f"{PROJ}/out/tasks.md", "shipping to 'Bayfront Commons, Unit 4D"),
     "text": "The dresser is shipping to Unit 4D instead of 4B.", "response": f"Task {task_by['MH-DR-60']['Task']}.", "status": "Open"},
    {"id": "I5", "type": "Issue", "owner": "Finance", "source": MT, "quote": quote(MT, "INV-KC-3307 | KC-LMP-14N | 3 x $139 | 2 x $129"),
     "text": f"Keystone billed 3 lamps at $139; the order was 2 at $129. Billed {usd(kc['billed'])}, owed {usd(kc['expected'])}: {usd(kc['difference'])} held.",
     "response": "Finance holds the invoice until the difference is settled.", "status": "Held"},
    {"id": "I6", "type": "Issue", "owner": "Facilities Manager", "source": CS, "quote": quote(CS, "CLAIM_CONTRADICTED; not delivered: GW-BED-Q, GW-CT-48"),
     "text": "Gulfweave says everything is delivered; the bed and the coffee table weren't, so its completion notice is refused.",
     "response": "A reply is drafted for the Facilities Manager (not sent).", "status": "Open"},
    {"id": "I7", "type": "Issue", "owner": "Facilities Manager", "source": AR, "quote": quote(AR, f"Still needs a person's written justification: {just}."),
     "text": "The approval request still needs a written reason for the two single-source lines (bed, dresser).",
     "response": "The Facilities Manager writes both reasons; the AI never writes them.", "status": "Open"},
    {"id": "D1", "type": "Dependency", "owner": "Facilities Manager", "source": TR, "quote": quote(TR, "on hold (change request)"),
     "text": f"Installing the rooms needs the bed (due {bed['date']}) and a decision on the sofa (CR-001).", "response": "Watch S10 and CR-001.", "status": "Open"},
    {"id": "D2", "type": "Dependency", "owner": "Finance", "source": MT, "quote": quote(MT, "Payment is approved by Finance"),
     "text": f"Paying Keystone needs the {usd(kc['difference'])} difference settled first.", "response": "Finance approves payment after that.", "status": "Open"},
    {"id": "D3", "type": "Dependency", "owner": "Facilities Manager", "source": CS, "quote": quote(CS, "Close-out status: NOT_READY."),
     "text": f"Closing needs all {len(order)} lines received, the held invoice cleared, CR-001 decided, and tasks {' and '.join(t['Task'] for t in tasks)} closed.",
     "response": "Gate G5 opens only after these.", "status": "Open"},
    {"id": "D4", "type": "Dependency", "owner": "Finance", "source": f"{PROJ}/funding.md", "quote": quote(f"{PROJ}/funding.md", f"Available: {usd(available)}"),
     "text": f"CR-001 as written spends more than the budget line holds: {charter['budget_line']} has {usd(available)}, and the change makes the total {usd(cr['new_total'])}.",
     "response": "Finance owns that budget line, so it should be asked; or the change is reworked.", "status": "Open"},
    {"id": "I8", "type": "Issue", "owner": "Property Manager", "source": f"{PROJ}/approved/po-PQ-1042.md",
     "quote": quote(f"{PROJ}/approved/po-PQ-1042.md", f"Approved on: {charter['order_approved']}"),
     "text": "The order went ahead with no signed charter: no record names one, so nobody signed what the project is for before money was committed.",
     "response": f"{sponsor} signs the charter written for the file, or says what to change in it.", "status": "Open: sponsor signature outstanding"},
]
# when each item was raised (a date in its record) and what it's linked to; added 12/1 after the outside review
notice_date, inv_date, done_date = field(notice, "Date"), max(inv_dates), field(read(f"{PROJ}/closeout/2026-11-12-gulfweave-completion.md"), "Date")
RAISED = {"R1": field(track_t, "As of"), "R2": notice_date, "R3": charter["order_approved"], "A1": charter["request_date"], "A2": charter["request_date"],
          "A3": charter["order_approved"], "I1": notice_date, "I2": STATUS, "I3": field(track_t, "As of"), "I4": field(track_t, "As of"), "I5": inv_date,
          "I6": done_date, "I7": charter["order_approved"], "I8": charter["order_approved"], "D1": field(track_t, "As of"), "D2": inv_date,
          "D3": done_date, "D4": notice_date}
RELATED = {"R1": ["I3", "D1"], "R2": ["D4", "I1"], "R3": ["I7", "I3"], "A1": ["A2"], "A2": ["A1"], "A3": [], "I1": ["I2", "D1", "R2"], "I2": ["I1"],
           "I3": ["R1", "D1", "R3"], "I4": [], "I5": ["D2"], "I6": ["D3"], "I7": ["R3"], "I8": ["G1"], "D1": ["R1", "I1", "I3"], "D2": ["I5"],
           "D3": ["I6"], "D4": ["R2"]}
for r in raid:
    r["raised"], r["related"] = RAISED[r["id"]], RELATED[r["id"]]

# ------------------------------------------------------------- gates -------------------------------------------------------------
decisions = (["CR-001"] if cr_waiting else []) + held + [t["Task"] for t in tasks] + [f"{just} justifications"]
records_md = [os.path.join(dp, f) for dp, _, fs in os.walk(path(PROJ)) for f in fs if os.sep + "pm" not in dp and f.endswith(".md")]
charter_on_record = any(re.search(r"charter", open(f, encoding="utf-8").read(), re.I) for f in records_md)
PASS_LIKE = ("PASSED", "PASSED_WITH_EXCEPTION")
g_state = {}
g_state["G1"] = (("PASSED" if charter_on_record else "PASSED_WITH_EXCEPTION"), charter["request_date"]) if charter["request_date"] and available >= total else ("HELD", None)
g_state["G2"] = ("PASSED", charter["order_approved"]) if field(po, "Approved by") and total <= budget and g_state["G1"][0] in PASS_LIKE else ("HELD", None)
g_state["G3"] = ("PASSED", None) if received == len(order) else (("IN_PROGRESS", None) if g_state["G2"][0] in PASS_LIKE else ("NOT_READY", None))
g_state["G4"] = ("HELD", None) if decisions else ("PASSED", None)
g_state["G5"] = ("NOT_READY", None) if any(g_state[g][0] not in PASS_LIKE for g in ("G1", "G2", "G3", "G4")) or "NOT READY" in cert else ("HELD", None)
notes = {"G1": f"Request on record {charter['request_date']}; {usd(available)} available on {charter['budget_line']}. Exception: no signed charter (RAID I8); the one written afterward for the file waits for the sponsor.",
         "G2": f"Order PQ-1042 approved by {field(po, 'Approved by').split(',')[0]} on {charter['order_approved']} at {usd(total)}, {usd(budget - total)} under budget; that approval set the baseline. Carried forward: assumptions A1 and A2, and the approval request's two missing single-source reasons (held at G4).",
         "G3": f"{received} of {len(order)} order lines received by {STATUS}.",
         "G4": f"{len(decisions)} open items wait on people (the two single-source reasons sit on one approval request, so they count as one): CR-001 and tasks {' and '.join(t['Task'] for t in tasks)} (Facilities Manager), {', '.join(held)} (Finance), and the single-source reasons for {just} (Facilities Manager). Monitoring and Controlling runs alongside Executing, so G4 is held while G3 is still in progress.",
         "G5": "The completion certificate says not ready to sign; both signatures are blank; Gulfweave's completion claim was refused."}
gates = []
for g in rules["gates"]:
    st, d = g_state[g["id"]]
    gates.append({"id": g["id"], "focus_area": g["focus_area"], "plain": g["plain"], "exit": g["exit"], "signs": g["signs"], "evidence": g["evidence"],
                  "state": st, "date": d, "note": notes[g["id"]]})

# ------------------------------------------------------------- status report (RAG), change log, RACI, stakeholders, lessons -------------------------------------------------------------
inst_row = next(r for r in sched if r["what"] == "Both rooms installed")
open_items = [d for d in deliv if d["state"] not in ("DONE", "ON_TRACK")]
brief_t = read(f"{PROJ}/out/brief.md")
rag = {"schedule": ("RED", f"the install forecast {inst_row['date']} is after the install date {install}") if inst_row["date"] and inst_row["date"] > install
       else (("AMBER", f"{len(open_items)} items on hold, late, or at risk") if open_items else ("GREEN", "every item on track")),
       "budget": ("RED", f"the order ({usd(total)}) is over the budget ({usd(budget)})") if total > budget
       else (("AMBER", f"inside the budget now ({usd(total)} of {usd(budget)}), but CR-001 would make it {usd(cr['new_total'])}") if cr_waiting and cr["new_total"] > budget
             else ("GREEN", f"{usd(total)} of {usd(budget)}, nothing pending")),
       "scope": ("RED", "a plan line has no product") if len(order) < len(plan)
       else (("AMBER", "the bed size (A1) and bedroom wall B (A2) are still open") if re.search(r"MISSING|SCOPE_CONFLICT", brief_t) else ("GREEN", "every line set"))}
ORDER = ["GREEN", "AMBER", "RED"]
worst = max((v[0] for v in rag.values()), key=ORDER.index)
rag = {a: {"state": s, "why": w} for a, (s, w) in rag.items()}
rag["overall"] = {"state": worst, "why": rules["rag"]["overall"]}
change_log = [{"id": "CR-001", "raised": notice_date, "old_sku": cr["old_sku"], "new_sku": cr["new_sku"], "cost_change": cr["delta"], "new_total": cr["new_total"],
               "over_budget_by": cr["over_by"], "old_date": cr["old_date"], "new_date": cr["new_date"], "decides": cr["approvers"][0],
               "status": "AWAITING_APPROVAL" if cr_waiting else "DECIDED", "why": f"Mangrove's notice: the sofa is backordered to {sofa_ship}",
               "note": f"The baseline (order PQ-1042) stays as approved until a person decides; the substitute's date, {cr['new_date']}, passed while it waited (I2)."}]
raci = [{"id": f"X{i + 1}", **row} for i, row in enumerate(rules["raci"])]
fin_name = next(v for k_, v in people.items() if k_.startswith("Finance"))
def drafts(*rels):
    return [r for r in rels if os.path.exists(path(r))]
stakeholders = [
    {"id": "K1", "name": sponsor, "role": f"{rules['roles']['sponsor']}, sponsor", "needs": rules["comms"]["Property Manager"][0], "how": rules["comms"]["Property Manager"][1],
     "drafts": drafts(f"{PROJ}/out/drafts/update-2026-11-12.md"), "next": "the drafted date update goes out (the Facilities Manager sends it)"},
    {"id": "K2", "name": pm_name, "role": f"{rules['roles']['project_manager']}, project manager", "needs": rules["comms"]["Facilities Manager"][0],
     "how": rules["comms"]["Facilities Manager"][1], "drafts": [], "next": f"decide CR-001; close tasks {' and '.join(t['Task'] for t in tasks)}; write the single-source reasons"},
    {"id": "K3", "name": fin_name, "role": "Finance (Controller), budget owner", "needs": rules["comms"]["Finance"][0], "how": rules["comms"]["Finance"][1],
     "drafts": [], "next": f"to be asked about CR-001 ({usd(cr['over_by'])} over the budget line); holds {', '.join(held)}"},
    {"id": "K4", "name": "Gulfweave Furnishings", "role": "Supplier", "needs": rules["comms"]["Supplier"][0], "how": rules["comms"]["Supplier"][1],
     "drafts": drafts(f"{PROJ}/exceptions/credit-request-gulfweave-2026-11-12.md", f"{PROJ}/controls/drafts/reply-gulfweave-2026-11-12.md"),
     "next": "a new date for the bed, the freight credit request, and the reply refusing the completion claim"},
    {"id": "K5", "name": "Keystone Coast Furniture", "role": "Supplier", "needs": rules["comms"]["Supplier"][0], "how": rules["comms"]["Supplier"][1],
     "drafts": [], "next": f"a corrected invoice: billed {usd(kc['billed'])}, owed {usd(kc['expected'])} (no draft on record yet)"},
    {"id": "K6", "name": "Mangrove Home Supply", "role": "Supplier", "needs": rules["comms"]["Supplier"][0], "how": rules["comms"]["Supplier"][1],
     "drafts": [], "next": "the sofa decision (CR-001) and the dresser's ship-to fixed to Unit 4B (task T2; no draft on record yet)"},
]
lessons = [
    {"id": "L1", "cites": ["I8"], "what": "The order was approved before any charter existed, so nobody signed what the project was for.",
     "next_time": "The sponsor signs a one-page charter before the first order."},
    {"id": "L2", "cites": ["A2", "A1"], "what": "Bedroom wall B was never measured, so the queen-bed decision rests on one wall.",
     "next_time": "The brief's measurement question is answered before ordering."},
    {"id": "L3", "cites": ["R3", "I3"], "what": "Two lines had only one supplier, and one of them (the bed) slipped 7 days.",
     "next_time": "Before ordering, ask the approved suppliers for a second in-spec option on single-source lines, or set the install date around the one source's lead time."},
    {"id": "L4", "cites": ["I2"], "what": "CR-001 waited past its own proposed delivery date.",
     "next_time": "Every change request carries a decide-by date."},
]

pm = {"project": rules["project"], "status_date": STATUS, "charter": charter, "schedule": sched, "received_lines": received, "order_lines": len(order),
      "raid": raid, "gates": gates, "open_decisions": decisions, "rag": rag, "change_log": change_log, "raci": raci, "stakeholders": stakeholders,
      "lessons": lessons,
      "purpose": f"Furnish the living room and bedroom by {install}, as requested by {requester} on {charter['request_date']}.",
      "must_have": field(req, "Must have"), "plan_items": [r["Item"] for r in plan], "supplier_names": suppliers}


# ------------------------------------------------------------- write -------------------------------------------------------------
def md_charter():
    items = "; ".join(i.lower() for i in pm["plan_items"])
    return f"""{LABEL}

# Project charter: furnish Unit 4B, Bayfront Commons (fictional)

The work started before this charter was written: order PQ-1042 was approved {charter['order_approved']}. It records what the project was set up to do, for the file, and the sponsor signs to confirm it.

## Purpose
{pm['purpose']} Must have: {pm['must_have']}.

## Objectives (how we'll know it worked)
| Objective | Measure | Record |
|---|---|---|
| On time | Both rooms installed by {install} | `{PROJ}/request.md` |
| On budget | Spend within {usd(budget)} on budget line {charter['budget_line']} (the order is {usd(total)}, which leaves {usd(charter['left'])}) | `{PROJ}/funding.md`, `{PROJ}/approved/po-PQ-1042.md` |
| To plan | Every product meets the design plan's {charter['plan_lines']} lines | `{PROJ}/partner-plan.md` |
| Closed properly | The completion certificate signed by the supplier and the Facilities Manager | `{PROJ}/controls/completion-certificate.md` |

## Scope
In: the {charter['plan_lines']} lines of the design plan ({items}), bought from {charter['suppliers']} approved suppliers ({', '.join(suppliers)}).
Out: anything not on the design plan.

## Budget and dates
Budget {usd(budget)} on {charter['budget_line']}, owned by {charter['budget_owner']}. Requested {charter['request_date']}; order approved {charter['order_approved']}; install by {install}.

## Stakeholders
| Role | Who | Part |
|---|---|---|
| Sponsor | {sponsor}, {rules['roles']['sponsor']} | Asked for the work and answers for the result; signs this charter |
| Project manager | {pm_name}, {rules['roles']['project_manager']} | Approves the order, owns the follow-up tasks, signs gates G2 to G5 |
| Budget owner | {charter['budget_owner']} | Owns the budget line and approves payment |
| Suppliers | {', '.join(suppliers)} | Deliver, invoice, and sign the completion certificate |

## Approval
The order total, {usd(total)}, is in the tier up to {usd(tier['max_amount'])}, so the {', '.join(tier['approvers'])} approves it (`company/rules.json`).

## Sign-off
Signed by the sponsor ({sponsor}): ____________________   Date: __________
"""


def md_schedule():
    lines = [LABEL, "", "# Schedule against the baseline: Unit 4B", "",
             f"Status date {STATUS}: the latest date in the tracking, receipt, invoice, and completion records. The baseline is the promised date on order PQ-1042 and the install date on the request. Slip = days later (+) or earlier (-) than the baseline.", "",
             "| ID | Milestone | Baseline | Actual or forecast | State | Slip (days) | Note | Record |", "|---|---|---|---|---|---|---|---|"]
    for r in sched:
        slip = "" if r["slip"] is None else f"{r['slip']:+d}"
        lines.append(f"| {r['id']} | {r['what']}{' (' + r['sku'] + ')' if r['sku'] else ''} | {r['baseline'] or ''} | {r['date'] or ''} | {r['state']} | {slip} | {r['note']} | `{r['source']}` |")
    lines += ["", f"Received in full: {received} of {len(order)} order lines.", ""]
    return "\n".join(lines)


def md_raid():
    lines = [LABEL, "", "# RAID log: Unit 4B", "", "Risks (what might go wrong), Assumptions (what we're treating as true), Issues (what is going wrong now), "
             f"and Dependencies (what has to happen first), as of {STATUS}. Each row quotes the record it comes from; a pipe inside a quote is written \\| so it doesn't split this table.", "",
             "| ID | Type | Raised | What | Owner | Response | Status | Related | From the record |", "|---|---|---|---|---|---|---|---|---|"]
    for r in raid:
        lines.append(f"| {r['id']} | {r['type']} | {r['raised']} | {r['text']} | {r['owner']} | {r['response']} | {r['status']} | {', '.join(r['related'])} | \"{r['quote'].replace('|', '\\|')}\" (`{r['source']}`) |")
    lines += ["", "No likelihood or impact scores: the records give nothing to score them on, so the log doesn't guess.", ""]
    return "\n".join(lines) + "\n"


def md_gates():
    lines = [LABEL, "", "# Phase gates: Unit 4B", "", "Five checkpoints, one per PMI focus area. Focus areas aren't phases; this small project runs them in order, so each checkpoint takes one focus area's name. "
             "Monitoring and Controlling runs alongside Executing, so G4 can be held while G3 is still in progress. "
             "G1 passes with an exception: the request and its money are on record, but no charter was signed (RAID I8). G2 counts as passed on the order a person approved; no separate gate sign-off exists for it. "
             f"States as of {STATUS}.", "", "| Gate | Focus area | The question | Exit items | Who signs | State | On record |", "|---|---|---|---|---|---|---|"]
    for g in gates:
        lines.append(f"| {g['id']} | {g['focus_area']} | {g['plain']} | {'; '.join(g['exit'])} | {g['signs']} | {g['state']}{' ' + g['date'] if g['date'] else ''} | {g['note']} |")
    lines += ["", "Open items at gate G4: " + "; ".join(decisions) + ". The dashboard's Waiting on people list is longer: it also counts each draft a person sends and each sign-off a person owes on the project's records.", ""]
    return "\n".join(lines)


def md_status():
    lines = [LABEL, "", f"# Weekly status report: Unit 4B, status date {STATUS}", "",
             "The first report on record, so there is no earlier week to compare with. Colors follow the written rules in `company/pm-rules.json`.", "",
             "| Area | RAG | Why |", "|---|---|---|"]
    for a in ("schedule", "budget", "scope", "overall"):
        lines.append(f"| {a.capitalize()} | {rag[a]['state']} | {rag[a]['why']} |")
    lines += ["", "## Decisions needed", "| Item | Who decides |", "|---|---|"]
    owner = {"CR-001": rules["roles"]["project_manager"], **{h: rules["roles"]["budget_owner"] for h in held}, **{t_["Task"]: rules["roles"]["project_manager"] for t_ in tasks}}
    for d in decisions:
        lines.append(f"| {d} | {owner.get(d, rules['roles']['project_manager'])} |")
    lines.append(f"| The charter's sponsor signature (I8, gate G1's exception) | {rules['roles']['sponsor']} |")
    lines += ["", "## Next steps (open issues)", "| ID | Owner | Next step |", "|---|---|---|"]
    for r in raid:
        if r["type"] == "Issue" and r["status"].startswith("Open"):
            lines.append(f"| {r['id']} | {r['owner']} | {r['response']} |")
    lines += ["", "## Change log", "| ID | Raised | Change | Why | Cost | Schedule | Decides | Status | Note |", "|---|---|---|---|---|---|---|---|---|"]
    for c in change_log:
        lines.append(f"| {c['id']} | {c['raised']} | {c['old_sku']} to {c['new_sku']} | {c['why']} | +{usd(c['cost_change'])}: total {usd(c['new_total'])}, {usd(c['over_budget_by'])} over | "
                     f"{c['old_date']} to {c['new_date']} | {c['decides']} | {c['status']} | {c['note']} |")
    return "\n".join(lines) + "\n"


def md_raci():
    roles = rules["raci_roles"]
    lines = [LABEL, "", "# RACI and stakeholders: Unit 4B", "",
             "R = Responsible (does the work), A = Accountable (the one person who answers for it), C = Consulted, I = Informed. Sample policy from `company/pm-rules.json`.", "",
             "| Deliverable | " + " | ".join(roles) + " |", "|---|" + "---|" * len(roles)]
    for r in raci:
        cell = lambda role: ", ".join(x for x, ok in (("R", r["R"] == role), ("A", r["A"] == role), ("C", role in r["C"]), ("I", role in r["I"])) if ok)
        lines.append(f"| {r['deliverable']} | " + " | ".join(cell(role) for role in roles) + " |")
    lines += ["", "## Stakeholder register and communications", "| Who | Role | Needs | How and how often | Drafted and waiting | Next |", "|---|---|---|---|---|---|"]
    for s in stakeholders:
        lines.append(f"| {s['name']} | {s['role']} | {s['needs']} | {s['how']} | {', '.join('`' + d + '`' for d in s['drafts']) or 'none on record'} | {s['next']} |")
    return "\n".join(lines) + "\n"


def md_lessons():
    lines = [LABEL, "", "# Lessons learned so far: Unit 4B", "", "Drafted from the records for the project team to review at close-out; each one cites the RAID rows behind it.", "",
             "| ID | What happened | Next time | RAID |", "|---|---|---|---|"]
    for l in lessons:
        lines.append(f"| {l['id']} | {l['what']} | {l['next_time']} | {', '.join(l['cites'])} |")
    return "\n".join(lines) + "\n"


def write(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def chain_ok():
    if not os.path.exists(LOG):
        return True, 0
    lines = open(LOG, encoding="utf-8", newline="").read().rstrip("\n").split("\n")
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    h, ok = hashlib.sha256(HEADER.encode()).hexdigest(), 0
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line.rstrip("\r")).encode("utf-8")).hexdigest()
        ok += i < len(links) and links[i] == h
    return lines[0] == HEADER and ok == len(lines) - 1 == len(links), len(lines) - 1


def log(detail, result):
    good, n = chain_ok()
    if not good:
        raise SystemExit("stop: the pm log's hash chain doesn't verify; not appending")
    if not os.path.exists(LOG):
        with open(LOG, "w", encoding="utf-8", newline="") as f:
            f.write(HEADER + "\n")
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), "project-assistant", rules["project"],
                                                   "project_layer", detail, result])
    line = buf.getvalue().rstrip("\n")
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    prev = links[-1] if links else hashlib.sha256(HEADER.encode()).hexdigest()
    with open(LOG, "a", encoding="utf-8", newline="") as f:
        f.write(line + "\n")
    with open(CHAIN, "a", encoding="utf-8", newline="") as f:
        f.write(hashlib.sha256((prev + "\n" + line).encode("utf-8")).hexdigest() + "\n")
    return n + 1


def main():
    os.makedirs(OUT, exist_ok=True)
    write("pm.json", json.dumps(pm, indent=1, ensure_ascii=False) + "\n")
    write("charter.md", md_charter())
    write("schedule.md", md_schedule())
    write("raid.md", md_raid())
    write("gates.md", md_gates())
    write("status.md", md_status())
    write("raci.md", md_raci())
    write("lessons.md", md_lessons())
    msg = (f"{len(sched)} schedule rows ({sum(1 for r in sched if r['baseline'])} with a baseline), {len(raid)} RAID rows, {len(gates)} gates, "
           f"{len(decisions)} open items at G4, RAG {rag['overall']['state']}, {len(change_log)} change, {len(raci)} RACI rows, {len(stakeholders)} stakeholders, {len(lessons)} lessons")
    if not NO_LOG:
        row = log(f"{PROJ}/pm/pm.json; charter.md; schedule.md; raid.md; gates.md; status.md; raci.md; lessons.md; {msg}", f"DRAFTED for people; every sign-off blank")
        print(f"log row {row}")
    print(f"wrote 8 files to {OUT}: {msg}; status date {STATUS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
