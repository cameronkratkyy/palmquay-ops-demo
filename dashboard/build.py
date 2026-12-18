"""Palmquay operations dashboard: one offline page built from the records in this folder (fictional company, sample records).

    python -I -X utf8 dashboard/build.py              write dashboard/index.html + dashboard/data.json (runs the 3 older checks live, ~4 s)
    python -I -X utf8 dashboard/build.py --out DIR    write to DIR instead (the Phase 3b check uses this to prove the build is read-only)
    python -I -X utf8 dashboard/build.py --copy       tell the older checks they run on a copy

Read-only: it reads the records, runs the read-only checks and hash-chain verifiers, and writes only its own two files.
No server, no network: open dashboard/index.html by double-clicking it. Every number in a tile or table is tagged with
the fact it shows (data-k), every quote names its file (data-src), and tests/check_phase3b.py recounts each one its own way.
Rules for "Waiting on people" and the expiry list: dashboard/README.md.
"""
import csv
import datetime as dt
import glob
import hashlib
import html
import io
import json
import math
import os
import re
import subprocess
import sys
import time

T0 = time.time()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "dashboard")
COPY = "--copy" in sys.argv
EXPIRY_WINDOW = 60
PROJECT = "unit-4b"
ACTS = [("scope_brief", "/scope", "Requirements and scope", "scope"), ("source_check", "/source", "Supplier lead times", "source"),
        ("quote_compare", "/quote", "Quotes and purchase request", "quote"), ("product_approval", "/approve", "Product approval", "approve"),
        ("change_request", "/change", "Budget and change control", "change"), ("delivery_exceptions", "/deliver", "Deliveries and exceptions", "deliver"),
        ("invoice_match", "/match", "Invoice three-way match", "match")]
MEANING = {
    "COI_EXPIRED": "Insurance certificate has expired", "GL_BELOW_MIN": "Liability coverage below the company minimum",
    "MISSING_W9": "Tax form missing", "NO_ADDITIONAL_INSURED": "Palmquay not named on the insurance",
    "LICENSE_EXPIRING_30D": "License about to expire: on hold until renewed", "NAME_MISMATCH": "Company name differs between documents",
    "MISSING_MEASUREMENT": "A wall length was left blank", "SCOPE_CONFLICT": "The requested bed doesn't fit the room",
    "LATE_ITEM": "Would arrive after the install date", "HIDDEN_FREIGHT": "Delivery charge only in a footnote",
    "QUOTE_EXPIRED": "Quote past its valid-until date", "TOO_WIDE": "Wider than the plan allows",
    "FINISH_MISMATCH": "Wrong finish for the plan", "NEEDS_PERSON": "Unclear, so sent to a person instead of guessed",
    "OVER_BUDGET": "The change puts the project over budget", "DELIVERY_LATE": "Delivery after the install date",
    "ADDRESS_MISMATCH": "Shipping to the wrong unit", "PRICE_MISMATCH": "Billed a higher price than ordered",
    "QTY_MISMATCH": "Billed more than was ordered and received",
    "CONFLICT_DISCLOSED": "A relative of an approver owns part of the vendor", "EXCLUDED": "A company on the exclusion list",
    "LOWEST_NOT_SELECTED": "The lowest in-spec price wasn't picked", "SINGLE_SOURCE": "Only one supplier offers it",
    "CLAIM_CONTRADICTED": "A supplier said all delivered; the receipt disagrees",
    "MISSING_DISCLOSURE": "No conflict-of-interest disclosure", "PAID_SOLICITATION": "Someone was paid to help win the work",
    "FORMAL_BID_REQUIRED": "Too large for quotes: needs a formal bid", "FUNDS_SHORT": "The budget line doesn't cover it"}
TABS = [("overview", "Overview"), ("approve", "Approve and watch it land"), ("byhand", "By hand vs. system"), ("onboarding", "Onboarding"), ("owners", "New owners"), ("hiring", "Hiring"), ("buying", "Buying"), ("project", "Project"), ("pipeline", "Pipeline"), ("outreach", "Outreach"), ("gates", "One email, every gate"), ("calls", "Calls"), ("contacts", "Contacts"), ("finances", "Finances"), ("success", "Customer success"), ("signoffs", "Sign-offs"), ("authority", "Who acts"), ("documents", "Documents"), ("marketing", "Marketing"), ("checks", "Checks"),
        ("audit", "Audit log"), ("map", "Map")]

K = {}  # every tagged fact on the page: key -> value


# ------------------------------------------------------------- reading -------------------------------------------------------------
def path(*a):
    return os.path.join(ROOT, *a)


def read(*a):
    return open(path(*a), encoding="utf-8").read().replace("\r", "")


def jread(*a):
    return json.loads(read(*a))


def table_fields(t):
    out = {}
    for line in t.splitlines():
        m = re.match(r"^\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$", line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def line_fields(t):
    out = {}
    for line in t.splitlines():
        m = re.match(r"^([A-Z][A-Za-z ,()/'-]*?):[ \t]*(.*)$", line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip()
    return out


def table_rows(t, first_header):
    lines = t.splitlines()
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells and cells[0] == first_header:
            rows = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                rows.append(dict(zip(cells, [c.strip() for c in row.strip().strip("|").split("|")])))
            return rows
    return []


def dollars(s):
    return int(re.sub(r"[^\d]", "", s))


def day(s):
    return dt.date.fromisoformat(s.strip()[:10])


def norm(t):
    return re.sub(r"\s+", " ", t.replace("**", "")).strip()


def log_rows(name):
    return list(csv.DictReader(io.StringIO(read("audit", name))))


# ------------------------------------------------------------- markup helpers -------------------------------------------------------------
E = html.escape


def k(key, value, money=False, year=False):
    """A tagged number. The same key may appear more than once, always with the same value. A year is shown without a comma."""
    if key in K and K[key] != value:
        raise SystemExit(f"build error: {key} shown as {K[key]} and {value}")
    K[key] = value
    shown = f"${value:,}" if money else (str(value) if year else f"{value:,}")
    return f'<span class="n" data-k="{key}">{shown}</span>'


def q(rel, s, cls="src"):
    """A word-for-word quote from a record; the build stops if the text isn't in that file."""
    if norm(s) not in norm(read(*rel.split("/"))):
        raise SystemExit(f"build error: quote not found in {rel}: {s[:60]}")
    return f'<span class="{cls}" data-src="{rel}" title="Quoted from {rel}">{E(s)}</span>'


def code(c):
    return q("company/rules.json", c, "code")


def ident(s, plain=False):
    return f'<span class="id{" plain" if plain else ""}">{E(s)}</span>'


# 11/10 (backlog #91): each record file keeps its hash-locked label line ("*Fake data for a demo..."); the page shows that one
# line in sample wording (the owner's rule: "sample records," never "fake"). tests/check_phase3b.py B1 maps the same two label
# starts, and only those, before comparing a preview with its file, so every other character must still match.
SAMPLE_LABEL = (("*Fake data for a demo.", "*Sample records for a demo."), ("*Fake document made for a demo.", "*Sample document made for a demo."))


def pre(rel):
    body = read(*rel.split("/")).strip()
    for a, b in SAMPLE_LABEL:
        body = body.replace(a, b)
    return f'<pre data-file="{rel}">{E(body)}</pre>'


def chip(status, label=None):
    icon = {"READY": "&#10003;", "HOLD": "&#10074;&#10074;", "BLOCKED": "&#10005;", "SUBMITTED": "&#8226;", "PERSON": "?",
            "DONE": "&#10003;", "WAITING": "&#8230;", "LATE": "!", "OK": "&#10003;", "PASS": "&#10003;", "FAIL": "&#10005;"}.get(status, "&#8226;")
    return f'<span class="chip st-{status}"><i aria-hidden="true">{icon}</i>{E(label or status)}</span>'


def details(summary, body):
    return f"<details><summary>{summary}</summary>{body}</details>"


# ------------------------------------------------------------- load -------------------------------------------------------------
rules = jread("company", "rules.json")
DEMO = day(rules["demo_date"])
people = {}
for r in table_rows(read("company", "people.md"), "Role"):
    people[re.sub(r"\s*\(.*?\)", "", r["Role"]).strip()] = r["Name"]


def plain_item(s):
    """'Bed frame, queen' -> 'queen bed frame'."""
    return " ".join(reversed([x.strip() for x in s.lower().split(",", 1)])) if "," in s else s.lower()


def who(role):
    return f"{people[role]}, {role}" if role in people else role


slugs = sorted(d for d in os.listdir(path("vendors")) if os.path.isdir(path("vendors", d)))
V = {}
for s in slugs:
    v = {"slug": s, "intake": jread("vendors", s, "intake.json"), "rec": table_fields(read("vendors", s, "vendor.md")),
         "req": table_fields(read("vendors", s, "documents", "request.md")), "docs": {}}
    for doc in ("coi", "license"):
        if os.path.exists(path("vendors", s, "documents", doc + ".md")):
            v["docs"][doc] = table_fields(read("vendors", s, "documents", doc + ".md"))
    v["drafts"] = sorted(os.path.relpath(f, ROOT).replace("\\", "/") for f in glob.glob(path("vendors", s, "drafts", "*.md")))
    v["packet"] = f"vendors/{s}/packet.md" if os.path.exists(path("vendors", s, "packet.md")) else None
    V[s] = v

P = lambda *a: path("projects", PROJECT, *a)
pr_rules = rules["projects"]
req = line_fields(read("projects", PROJECT, "request.md"))
po_text = read("projects", PROJECT, "approved", "po-PQ-1042.md")
po = line_fields(po_text)
out = {f: jread("projects", PROJECT, "out", f) for f in ("brief.json", "source.json", "quotes.json", "approval.json",
                                                         "change-request-CR-001.json", "deliveries.json", "match.json")}
brief, src, quotes, appr = out["brief.json"], out["source.json"], out["quotes.json"], out["approval.json"]
cr, dlv, mt = out["change-request-CR-001.json"], out["deliveries.json"], out["match.json"]
notice_rel = "projects/unit-4b/events/2026-11-07-backorder.md"
notice = line_fields(read(*notice_rel.split("/")))
tracking = table_rows(read("projects", PROJECT, "deliveries", "tracking-2026-11-12.md"), "SKU")
tracking_asof = line_fields(read("projects", PROJECT, "deliveries", "tracking-2026-11-12.md"))["As of"]
invoices = {os.path.basename(f)[:-3]: line_fields(open(f, encoding="utf-8").read()) for f in glob.glob(P("invoices", "*.md"))}
tasks = [r for r in table_rows(read("projects", PROJECT, "out", "tasks.md"), "Task") if re.match(r"T\d+", r.get("Task", ""))]
onb_rows, proc_rows = log_rows("audit-log.csv"), log_rows("procurement-log.csv")
requester_name, requester_role = [x.strip() for x in re.sub(r"\s*\(.*?\)", "", req["Requested by"]).split(",", 1)]
unit = f"Unit {req['Unit']}"
ctl_rules = rules.get("controls", {})
screens = {s: jread("vendors", s, "screen.json") for s in slugs if os.path.exists(path("vendors", s, "screen.json"))}
sup_screen = jread("controls", "supplier-screen.json") if os.path.exists(path("controls", "supplier-screen.json")) else {"suppliers": {}}
areq = jread("projects", PROJECT, "controls", "approval-request.json") if os.path.exists(P("controls", "approval-request.json")) else None
csum = jread("projects", PROJECT, "controls", "contract-summary.json") if os.path.exists(P("controls", "contract-summary.json")) else None
ctl_rows = log_rows("controls-log.csv") if os.path.exists(path("audit", "controls-log.csv")) else []
reply_drafts = sorted(os.path.relpath(f, ROOT).replace("\\", "/") for f in glob.glob(P("controls", "drafts", "reply-*.md")))
ctl_day = {r["action"]: r["timestamp"][:10] for r in ctl_rows}
exclusion = {r["Excluded party"]: r for r in table_rows(read("company", "exclusion-list.md"), "Excluded party")} if os.path.exists(path("company", "exclusion-list.md")) else {}
exc_rules = rules.get("exceptions", {})
exc_rows = log_rows("exceptions-log.csv") if os.path.exists(path("audit", "exceptions-log.csv")) else []
revisions = {s: jread("vendors", s, "revision.json") for s in slugs if os.path.exists(path("vendors", s, "revision.json"))}
credit = jread("projects", PROJECT, "exceptions", "freight-credit.json") if os.path.exists(P("exceptions", "freight-credit.json")) else None
credit_drafts = sorted(os.path.relpath(f, ROOT).replace("\\", "/") for f in glob.glob(P("exceptions", "credit-request-*.md")))
catalog = {r["SKU"]: dict(r, supplier=line_fields(open(f, encoding="utf-8").read())["Supplier"]) for f in glob.glob(P("catalogs", "*.md")) for r in table_rows(open(f, encoding="utf-8").read(), "SKU")}
# 12/18: decisions made on this page, once downloaded and imported by tools/decisions.py (tests/check_decisions.py)
dec_rows = log_rows("decisions-log.csv") if os.path.exists(path("audit", "decisions-log.csv")) else []


def newest_written():
    """(time, file): the newest moment any audit log row was written, on this machine's clock: every other log's timestamp
    column, plus each import time the decisions log records in its detail. The decisions log's own timestamp column is left out:
    it is the click, on the clock of whatever computer clicked, which may sit in another time zone."""
    best = ("", "")
    for f in sorted(glob.glob(path("audit", "*.csv"))):
        name = "audit/" + os.path.basename(f)
        dec = name.endswith("decisions-log.csv")
        for r in csv.DictReader(io.StringIO(open(f, encoding="utf-8").read())):
            extra = re.findall(r"imported (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", r.get("detail", "")) if dec else []
            for t in ([] if dec else [r.get("timestamp", "")]) + extra:
                if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$", t or "") and t > best[0]:
                    best = (t, name)
    return best


last_run, last_run_src = newest_written()


# ------------------------------------------------------------- live checks -------------------------------------------------------------
def run(args):
    r = subprocess.run([sys.executable, "-I", "-X", "utf8"] + args, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=ROOT, timeout=900)
    return r.returncode, r.stdout


def defang(s):
    """Check output may quote a web-address-like string it found; show it as text, never as an address (example: name[.]ai).
    It may also print this PC's folder path, which names the Windows user: masked, so the page can be shared."""
    s = s.replace(ROOT, "<demo folder>").replace(ROOT.replace("\\", "/"), "<demo folder>")
    s = re.sub(r"(?i)\b[a-z]:[\\/]+users[\\/]+[^\\/\s;,]+", "<user folder>", s)
    s = re.sub(r"(?i)(https?):/{2}", r"\1:[//]", s)
    s = re.sub(r"(?i)\bwww\.", "www[.]", s)
    return re.sub(r"(?i)([a-z0-9-])\.(com|net|org|io|gov|edu|us|ai|app|info|biz)\b", r"\1[.]\2", s)


CHECKS = {}
for tag, f, label in (("p1", "check_phase1.py", "Phase 1"), ("p2", "check_phase2.py", "Phase 2"), ("p3a", "check_phase3a.py", "Phase 3a"),
                      ("p3c", "check_phase3c.py", "Phase 3c"), ("p3d", "check_phase3d.py", "Phase 3d")):
    if not os.path.exists(path("tests", f)):
        continue
    t1 = time.time()
    rc, so = run([path("tests", f)] + (["--root", ROOT] if f in ("check_phase3a.py", "check_phase3c.py", "check_phase3d.py") else [])
                 + (["--copy"] if COPY else []) + (["--skip-old-phases"] if f in ("check_phase3c.py", "check_phase3d.py") else []))
    m = re.findall(r"^RESULT: (\d+) of (\d+) checks PASS", so, re.M)
    lines = [defang(l) for l in so.splitlines() if l.startswith(("PASS - ", "FAIL - "))]
    CHECKS[tag] = {"label": label, "file": f"tests/{f}", "rc": rc, "pass": int(m[-1][0]) if m else None,
                   "total": int(m[-1][1]) if m else None, "lines": lines, "secs": round(time.time() - t1, 1)}


SUITE = jread("tests", "suite.json")["checks"]  # every check script and its count; tests/check_phase3f.py (F5) proves each number
SUITE_OFF = [v["file"] for v in CHECKS.values() if v["total"] != SUITE.get(os.path.basename(v["file"]))]  # a re-run total that disagrees
SUITE_AFTER = [(f, n) for f, n in SUITE.items() if f"tests/{f}" not in [v["file"] for v in CHECKS.values()]]  # not re-run at build


def chain(tool, cmd):
    rc, so = run([path("tools", tool), cmd])
    m = re.search(r"(\d+) rows, (\d+) of (\d+) chain links verify -> OK", so)
    return (int(m.group(2)), so.strip()) if m and rc == 0 else (None, so.strip())


onb_links, onb_verify = chain("onboard.py", "verify-audit")
proc_links, proc_verify = chain("project.py", "verify-log")
ctl_links, ctl_verify = chain("controls.py", "verify-log") if ctl_rows else (0, "")
exc_links, exc_verify = chain("exceptions.py", "verify-log") if exc_rows else (0, "")
dec_links, dec_verify = chain("decisions.py", "verify-log") if os.path.exists(path("tools", "decisions.py")) else (None, "")


# ------------------------------------------------------------- facts -------------------------------------------------------------
def tier_of(amount):
    return next(t for t in rules["approval_tiers"] if t["max_amount"] is None or amount <= t["max_amount"])


onb_codes = [(c, s) for s in slugs for c in V[s]["intake"]["issues"]]
per_act = {"scope": [(c, "Bedroom") for c in brief["codes"]],
           "source": [("LATE_ITEM", sku) for sku in src["late"]],
           "quote": [(c, qid) for qid, qv in quotes["quotes"].items() for c in qv["codes"]],
           "approve": [(c, f"line {ln}") for ln, c in appr["FAIL"].items()] + [("NEEDS_PERSON", f"line {ln}") for ln in appr["NEEDS_PERSON"]],
           "change": [(c, "CR-001") for c in cr["codes"]],
           "deliver": [(c, sku) for sku, c in dlv["exceptions"].items()],
           "match": [(c, inv) for inv, iv in mt["invoices"].items() for c in iv["codes"]]}
buy_codes = [x for v in per_act.values() for x in v]
ctl_codes = [(c, s) for s, sc in screens.items() for c in sc.get("codes", [])]
ctl_codes += [(f, sku) for sku, f in (areq or {}).get("flags", {}).items()]
if csum and csum.get("claim", {}).get("result") == "CLAIM_CONTRADICTED":
    ctl_codes.append(("CLAIM_CONTRADICTED", csum["claim"]["supplier"]))
CTL_SKILL = {"CONFLICT_DISCLOSED": "/screen", "EXCLUDED": "/screen", "MISSING_DISCLOSURE": "/screen", "PAID_SOLICITATION": "/screen",
             "LOWEST_NOT_SELECTED": "/request", "SINGLE_SOURCE": "/request", "FORMAL_BID_REQUIRED": "/request", "FUNDS_SHORT": "/request",
             "CLAIM_CONTRADICTED": "/closeout"}
held = {i: v for i, v in mt["invoices"].items() if v["result"] == "HOLD"}
matched = {i: v for i, v in mt["invoices"].items() if v["result"] == "MATCH"}
hid, hv = next(iter(held.items()))
sofa_sku, sofa = next(iter(src["late"].items()))
bed_sku, bed_days = next(iter(dlv["days_late"].items()))
new_ship = re.search(r"new ship date (\S+)", notice["Notice"]).group(1)
queen_needs = pr_rules["bed_widths_in"]["queen"] + 2 * pr_rules["bed_side_clearance_in"]
bed_eta = next(r["ETA"] for r in tracking if r["SKU"] == bed_sku)
people_only = re.compile(r"^(?:send|sign|approve|pay|order|place)", re.I)
did = re.compile(r"(?<!not )\b(?:sent|signed|approved|paid|ordered)\b", re.I)
ai_people = sum(1 for r in onb_rows + proc_rows + ctl_rows + exc_rows if r["actor"].endswith("-assistant") and (people_only.search(r["action"]) or did.search(r["result"])))
unsent = [d for s in slugs for d in V[s]["drafts"] if "| Status | DRAFT, not sent |" in read(*d.split("/"))]
upd_drafts = sorted(os.path.relpath(f, ROOT).replace("\\", "/") for f in glob.glob(P("out", "drafts", "update-*.md")))
unsent += [d for d in upd_drafts + reply_drafts + credit_drafts if "not sent" in read(*d.split("/")).splitlines()[0]]
blank_signoffs = 0
for s in slugs:
    if V[s]["packet"]:
        for r in table_rows(read(*V[s]["packet"].split("/")), "#"):
            if r.get("#", "").isdigit() and not r.get("Decision") and not r.get("Signature"):
                blank_signoffs += 1
for s, rv in revisions.items():  # a newer packet version after a change during sign-off (Phase 3d): its own sign-off lines
    for r in table_rows(read(*rv["packet"].split("/")).split("## Sign-offs", 1)[1], "#"):
        if r.get("#", "").isdigit() and not r.get("Decision") and not r.get("Signature"):
            blank_signoffs += 1
blank_lines = [f for f in sorted(glob.glob(P("out", "*.md"))) if re.search(r"Approved by: _{3,}", open(f, encoding="utf-8").read())]
reviews = ([("onb", r) for r in onb_rows if r["action"] == "checker_review"] + [("proc", r) for r in proc_rows if r["action"] == "checker_review"]
           + [("ctl", r) for r in ctl_rows if r["action"] == "checker_review"] + [("exc", r) for r in exc_rows if r["action"] == "checker_review"])

# ------------------------------------------------------------- waiting on people -------------------------------------------------------------
W = []  # (since, key, owner_role, who, decision_html, options, suggestion_html, record)
for s in slugs:
    v, it = V[s], V[s]["intake"]
    name = it["legal_name"]
    for d in v["drafts"]:
        f = table_fields(read(*d.split("/")))
        if it["status"] in ("BLOCKED", "HOLD") and not screens.get(s, {}).get("hold_followup"):
            role = f["Reviewer and sender"].split(",", 1)[1].strip()
            asks = "; ".join(MEANING[c][0].lower() + MEANING[c][1:] for c in it["issues"])
            W.append((f["Drafted"][:10], f"send_followup:{s}", role, who(role),
                      f"Send the follow-up to {E(name)}? It asks them to fix: {E(asks)}. Reply due {f['Deadline']}.",
                      "Send as written · Edit, then send · Hold",
                      "Send as written: the checker's review of the drafts found " + q("audit/audit-log.csv", "no findings on real files") + ".", d))
    if v["packet"] and s in revisions:
        rv = revisions[s]
        role = rv["next"]
        v2 = rv["packet"]
        W.append((rv["requested_on"], f"sign_packet:{s}", role, who(role),
                  f"Sign {q(v2, 'version 2')} of the approval packet for {E(name)} ({k(f'v.{s}.amount', dollars(v['req']['Contract amount']), True)}, "
                  f"{k(f'v.{s}.approvers', len(rv['route']))} sign-offs in order, you first again)? {E(who(rv['requested_by']))} asked for a change after "
                  f"{k('ex.v1_signed', len(rv['signed_before']))} people signed {q(v2, 'version 1')}: " + q(v2, rv["change"]),
                  "Void the old version, send the new one, and sign it first · Ask Legal a question first",
                  "Send the new version: a change to the contract terms means the earlier signatures don't carry over.", v2))
    elif v["packet"]:
        pf = table_fields(read(*v["packet"].split("/")))
        sc = screens.get(s, {})
        role = sc["approvers"][0] if sc.get("recused") else it["approvers"][0]
        n = len(sc["approvers"]) if sc.get("recused") else len(it["approvers"])
        W.append((pf["Built"][:10], f"sign_packet:{s}", role, who(role),
                  f"Sign the approval packet for {E(name)} ({k(f'v.{s}.amount', dollars(v['req']['Contract amount']), True)}, "
                  f"{k(f'v.{s}.approvers', n)} sign-off{'s' if n > 1 else ''} in order, you first)?"
                  + (f" {E(who(sc['recused'][0]))} is recused: a disclosed relative owns part of the firm. Sign after Legal clears the disclosure." if sc.get("recused") else ""),
                  "Approve · Reject · Ask a question",
                  "Approve after Legal clears the disclosure." if sc.get("recused") else "Approve: intake found no issues against the rules.", v["packet"]))
    sc = screens.get(s, {})
    if sc.get("result") == "REVIEW":
        rel_ = sc["disclosure"]["relationships"][0]
        W.append((sc["disclosure"].get("date", ""), f"review_disclosure:{s}", sc["reviewers"][0], who(sc["reviewers"][0]),
                  f"Review {E(name)}'s conflict-of-interest disclosure: " + q(f"vendors/{s}/screen.json", rel_["Person"]) + ", "
                  + q(f"vendors/{s}/screen.json", rel_["Relationship"]) + ", " + q(f"vendors/{s}/screen.json", rel_["Interest"]) + ".",
                  "Clear it with the recusal · Require changes · End the onboarding",
                  "Clear it only with the recusal in place." if sc.get("recused") else "Decide before anyone signs.", f"vendors/{s}/screen.json"))
    if sc.get("result") == "EXCLUDED":
        hit = sc["matched"][0]
        W.append((sc.get("exclusion_list_as_of", ""), f"review_exclusion:{s}", sc["reviewers"][0], who(sc["reviewers"][0]),
                  f"{E(name)}'s paperwork names " + q("company/exclusion-list.md", hit) + f", excluded until {exclusion[hit]['Excluded until']}. "
                  + ("Its follow-up draft is on hold." if sc.get("hold_followup") else ""),
                  "End the onboarding · Ask the vendor to explain", "Don't send the follow-up as written; decide first whether to end the onboarding.",
                  f"vendors/{s}/screen.json"))
if brief["status"] == "NEEDS_INFO":
    W.append((req["Request date"], f"answer_scope:{PROJECT}", requester_role, f"{requester_name}, {requester_role}",
              f"What is bedroom wall B? It was left blank. The approved order has a queen bed, which needs {k('p.queen_needs', queen_needs)} in "
              f"on the shortest wall; wall A is {k('p.wall', brief['wall_in'])} in.",
              "Measure and reply", f"Measure before the bed frame arrives (now due {bed_eta}).", "projects/unit-4b/out/brief.md"))
for f in sorted(glob.glob(P("out", "change-request-*.json"))):
    crj = json.load(open(f, encoding="utf-8"))
    crid = os.path.basename(f)[len("change-request-"):-5]
    if re.search(r"Approved by: _{3,}", open(f[:-5] + ".md", encoding="utf-8").read()):
        role = crj["approvers"][0]
        late = (day(new_ship) - day(req["Install by"])).days
        W.append((notice["Date"], f"approve_change:{crid}", role, who(role),
                  f"Approve change request {ident(crid)}? The approved sofa is backordered to {new_ship}. The substitute arrives "
                  f"{crj['new_date']} for +{k('p.cr_delta', crj['delta'], True)}, a total of {k('p.cr_total', crj['new_total'], True)}.",
                  "Approve the substitute · Reject and wait · Ask for another option",
                  f"Approve: waiting misses the install date by {k('p.backorder_late', late)} days; the cost is "
                  f"{k('p.cr_over', crj['over_by'], True)} over budget.", f"projects/unit-4b/out/change-request-{crid}.md"))
for d in upd_drafts:
    W.append((tracking_asof, "send_update:" + os.path.basename(d)[:-3], pr_rules["update_reviewer"], who(pr_rules["update_reviewer"]),
              f"Send the delivery update to {requester_name}? The bed frame is {k('p.bed_late', bed_days)} days late and the dresser "
              f"is addressed to the wrong unit.", "Send as written · Edit, then send", "Send as written.", d))
for t in tasks:
    role = re.sub(r"\s*\(.*?\)", "", t["Owner"]).strip()
    what = {"DELIVERY_LATE": f"get a firm new date for the bed frame {ident(t['SKU'])} from {E(t['Supplier'])}",
            "ADDRESS_MISMATCH": f"correct the dresser's ship-to address with {E(t['Supplier'])} ({ident('Unit 4D')} to {ident(unit)})"}[t["Exception"]]
    W.append((tracking_asof, "task:" + t["Task"], role, who(role), f"Task {ident(t['Task'])}: {what}. Due {t['Due']}.",
              "Done · Escalate", "Call the supplier today.", "projects/unit-4b/out/tasks.md"))
for inv, iv in mt["invoices"].items():
    role = mt["payment_approver"]
    since = invoices[inv]["Invoice date"]
    if iv["result"] == "HOLD":
        W.append((since, f"decide_invoice:{inv}", role, who(role),
                  f"Invoice {ident(inv)} bills {k('p.inv_billed', iv['billed'], True)}; the order and the receipt support "
                  f"{k('p.inv_expected', iv['expected'], True)}. Pay as billed, or ask for a corrected invoice?",
                  "Pay as billed · Ask for a corrected invoice", f"Ask for a corrected invoice: it bills {k('p.inv_diff', iv['difference'], True)} too much.",
                  "projects/unit-4b/out/match.md"))
    else:
        W.append((since, f"approve_payment:{inv}", role, who(role),
                  f"Approve payment of invoice {ident(inv)} ({k('p.inv_match_total', dollars(invoices[inv]['Total due']), True)})? "
                  f"It matches the order and the receipt.", "Approve payment · Hold", "Approve payment.", "projects/unit-4b/out/match.md"))
if areq:
    jw = ctl_rules["justification_writer"]
    for sku in areq["needs_person"]:
        it_ = next(l for l in table_rows(po_text, "SKU") if l["SKU"] == sku)
        lt = int(it_["Qty"]) * dollars(it_["Unit price"])
        W.append((po["Approved on"], f"justify_line:{sku}", jw, who(jw),
                  f"Write the single-source justification for {ident(sku)} ({E(it_['Item'].lower())}, {k(f'rq.{sku}.line', lt, True)}): only "
                  f"{E(it_['Supplier'])} offers one that meets the plan.", "Write it · Find a second source",
                  "Write it: the catalogs show no second in-spec source.", "projects/unit-4b/controls/approval-request.md"))
    ap = areq["approvers"][0]
    W.append((po["Approved on"], "certify_request:PQ-1042", ap, who(ap),
              f"Sign the certification on the approval request for order {ident('PQ-1042')} ({E(areq['type'].lower())}, "
              f"{k('p.committed', areq['total'], True)}, budget line " + q("projects/unit-4b/controls/approval-request.md", areq["budget_line"]) + ")?",
              "Sign after the justifications · Hold", "Sign once both justifications are written.", "projects/unit-4b/controls/approval-request.md"))
if credit:
    fc_role = credit["reviewer_and_sender"]
    for d in credit_drafts:
        sup, sv = next((n_, s_) for n_, s_ in credit["suppliers"].items() if s_["draft"] == d)
        it_ = credit["items"][sv["skus"][0]]
        W.append((credit["as_of"], "send_credit:" + os.path.basename(d)[:-3], fc_role, who(fc_role),
                  f"Send the shipping-credit request to {E(sup)}? Its {E(plain_item(it_['item']))} {ident(sv['skus'][0])} is now "
                  f"{k('ex.credit_days', it_['days_past'])} days past its promised date; the draft asks for " + q(d, sv["credit"])
                  + f", half of its {k('ex.credit_freight', sv['freight'], True)} freight.",
                  "Send as written · Change the amount, then send · Don't ask", "Send it: it's a polite ask, and the supplier can say no.", d))
for d in reply_drafts:
    cv = ctl_rules["closeout_verifier"]
    nd = csum["claim"]["not_delivered"]
    W.append((os.path.basename(d)[-13:-3], "send_reply:" + os.path.basename(d)[:-3], cv, who(cv),
              f"Send the reply refusing {E(csum['claim']['supplier'])}'s completion notice? "
              + " and ".join(ident(x) for x in nd) + " aren't on the receipt.", "Send as written · Edit, then send", "Send as written.", d))
W.sort(key=lambda w: (w[0], w[1]))
w_onb = sum(1 for w in W if w[1].split(":")[0] in ("send_followup", "sign_packet", "review_disclosure", "review_exclusion"))


# ------------------------------------------------------------- page parts -------------------------------------------------------------
def tiles():
    t = []
    t.append(("Vendors", k("v.total", len(slugs)),
              f"{k('v.READY', sum(V[s]['intake']['status'] == 'READY' for s in slugs))} ready · "
              f"{k('v.HOLD', sum(V[s]['intake']['status'] == 'HOLD' for s in slugs))} on hold · "
              f"{k('v.BLOCKED', sum(V[s]['intake']['status'] == 'BLOCKED' for s in slugs))} blocked"))
    t.append(("Waiting on people", k("w.total", len(W)), f"{k('w.onb', w_onb)} onboarding · {k('w.buy', len(W) - w_onb)} buying"))
    t.append((f"{ident(unit, True)} spend vs budget", f"{k('p.committed', dollars(po['Total']), True)}",
              f"of {k('p.budget', dollars(req['Budget']), True)} · a pending change makes it {k('p.cr_total', cr['new_total'], True)}"))
    t.append(("Problems caught", k("i.total", len(onb_codes) + len(buy_codes) + len(ctl_codes)),
              f"{k('i.onb', len(onb_codes))} onboarding · {k('i.buy', len(buy_codes))} buying · {k('i.ctl', len(ctl_codes))} controls"))
    ok = all(CHECKS[c]["pass"] is not None for c in CHECKS)
    if ok:  # 11/9: the tile shows the whole suite (tests/suite.json), so it says the same number as the README; the build re-runs part of it
        passed, total = sum(CHECKS[c]["pass"] for c in CHECKS), sum(CHECKS[c]["total"] for c in CHECKS)
        good = passed == total and not SUITE_OFF
        t.append(("Checks in the suite", k("c.suite", sum(SUITE.values())),
                  f"{k('c.pass', passed)} of {k('c.total', total)} re-run at build " + chip("PASS" if good else "FAIL", "PASS" if good else "FAIL")
                  + " · all run on each push"))
    else:
        t.append(("Checks in the suite", "not run", "a check printed no result"))
    t.append(("Audit log rows", k("a.rows", len(onb_rows) + len(proc_rows) + len(ctl_rows) + len(exc_rows)),
              f"{k('a.onb', len(onb_rows))} onboarding + {k('a.proc', len(proc_rows))} buying + {k('a.ctl', len(ctl_rows))} controls"
              + (f" + {k('a.exc', len(exc_rows))} exceptions" if exc_rows else "") + ", hash-chained"))
    t.append(("Sent, signed, or paid by the AI", k("g.ai_people", ai_people),
              f"{k('g.drafts', len(unsent))} drafts unsent · {k('g.blank', blank_signoffs)} sign-offs blank"))
    return '<div class="tiles" data-audit>' + "".join(
        f'<div class="tile"><div class="lab">{a}</div><div class="big">{b}</div><div class="small">{c}</div></div>' for a, b, c in t) + "</div>"


# Org chart (added 11/8 at the author's ask): who works at Palmquay. Names and what each person approves come from company/people.md and the
# furnishing request; job titles, departments, and colors are display choices. Blank profile icons only, never faces.
ORG_ORDER = ["Property Manager", "Facilities Manager", "Procurement Lead", "Legal", "Finance"]
ORG_TITLE = {"Property Manager": "Property Manager", "Facilities Manager": "Facilities Manager", "Procurement Lead": "Procurement Lead",
             "Legal": "Legal Counsel", "Finance": "Controller"}
ORG_DEPT = {"Property Manager": "Property management", "Facilities Manager": "Facilities", "Procurement Lead": "Procurement",
            "Legal": "Legal", "Finance": "Finance"}
ORG_COLORS = ["#1d6fa5", "#d9822b", "#2e8b57", "#7b4fb3", "#b83b5e"]
approves = {re.sub(r"\s*\(.*?\)", "", r["Role"]).strip(): r["Approves"] for r in table_rows(read("company", "people.md"), "Role")}
org_people = {**people, requester_role: requester_name}
ORG = [(role, org_people[role], ORG_COLORS[i]) for i, role in enumerate(ORG_ORDER) if role in org_people]
COLOR_OF = {name: color for _, name, color in ORG}
company_line = re.search(r"manages (\d+) ([a-z ]+?) in ([A-Za-z ]+? counties)", read("CLAUDE.md"))
ICON = ('<svg class="avatar" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="20" fill="var(--pc)"/>'
        '<circle cx="20" cy="15" r="7" fill="#fff" fill-opacity=".92"/><path d="M7 35c2.5-7.5 7.5-10.5 13-10.5S30.5 27.5 33 35" fill="#fff" fill-opacity=".92"/></svg>')


def dot(name):
    return f'<span class="dot" style="background:{COLOR_OF[name]}"></span> ' if name in COLOR_OF else ""


# The department hub (11/9, at the author's ask after an "AI Agent One" reel: a company drawn as a hub, each department with its owner and its
# AI helpers). Each waiting decision maps to the skill whose output created it (from each skill's SKILL.md "It writes ..." line).
SKILL_OF = {"send_followup": "/chase", "sign_packet": "/route", "review_disclosure": "/screen", "review_exclusion": "/screen",
            "answer_scope": "/scope", "approve_change": "/change", "send_update": "/deliver", "task": "/deliver",
            "decide_invoice": "/match", "approve_payment": "/match", "justify_line": "/request", "certify_request": "/request",
            "send_reply": "/closeout", "send_credit": "/credit"}
role_slug = lambda r: re.sub(r"[^a-z0-9]+", "-", r.lower()).strip("-")


def hub_load():
    """per owner role: how many decisions wait on them, and which skills put them there (a changed packet counts as /revise)"""
    n, sk = {}, {}
    for since, key, role, person, decision, options, suggest, rec_ in W:
        n[role] = n.get(role, 0) + 1
        kind, what = key.split(":", 1)
        s = SKILL_OF[kind]
        if kind == "sign_packet" and os.path.exists(os.path.join(ROOT, "vendors", what, "packet-v2.md")):
            s = "/revise"
        sk.setdefault(role, set()).add(s)
    return n, sk


def org_chart():
    n_by, sk_by = hub_load()
    cards = []
    for role, name, color in ORG:
        does = (f"Asked for {E(unit)} to be furnished ({E(req['Budget'])} budget)" if role == requester_role
                else "Approves: " + E(approves.get(role, "")))
        uses = " ".join(f"<code>{s}</code>" for s in sorted(sk_by.get(role, ())))
        cards.append(f'<div class="person" data-person="{E(name)}" style="--pc:{color}">{ICON}<div class="pname">{E(name)}</div>'
                     f'<div class="title">{E(ORG_TITLE[role])}</div><div class="dept">{E(ORG_DEPT[role])}</div>'
                     f'<div class="does">{does}</div>'
                     f'<div class="uses">AI helpers: {uses or "none"}</div>'
                     f'<div class="wait">Waiting on {E(name.split()[0])}: {k("w.role." + role_slug(role), n_by.get(role, 0))}</div></div><!-- /person -->')
    where = (f"Manages {company_line.group(1)} {E(company_line.group(2))} in {E(company_line.group(3))}" if company_line else "")
    spokes = "".join(f'<line x1="50" y1="50" x2="{x}" y2="{y}"/>' for x, y in ((16.7, 14), (50, 14), (83.3, 14), (16.7, 86), (83.3, 86)))
    return ('<h2>Who works at Palmquay</h2><p class="lead">Palmquay Properties, a fictional property management company based in Sarasota, '
            f'Florida. {where}. Each department has one owner and the AI helpers whose work lands on them: '
            'the AI drafts and checks, and the person decides.</p>'
            '<div class="org" data-org data-hub><div class="people">' + "".join(cards)
            + '<div class="core"><b>Palmquay Properties</b><span>Contractor approvals and furniture buying</span>'
            f'<span>{k("w.total", len(W))} decisions waiting on people</span></div>'
            '<div class="helper ai">AI assistant: reads the papers and drafts the next step; never sends, signs, orders, or pays</div>'
            '<div class="helper chk">Checker AI: a second AI, told to only read, reviews the work</div>'
            f'<svg class="spokes" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">{spokes}</svg>'
            '</div></div><!-- ORG END -->')


def overview():
    rows = []
    for since, key, role, person, decision, options, suggest, rec_ in W:
        rows.append(f'<tr data-w="{key}" data-owner="{E(role)}"><td class="nowrap">{since}</td><td>{dot(person.split(",")[0])}{E(person)}</td><td>{decision}</td>'
                    f'<td class="muted">{E(options)}</td><td>{suggest}</td><td><code data-file="{rec_}">{E(rec_)}</code></td></tr>')
    waiting = ('<h2>Waiting on people</h2><p class="lead">Every decision the AI stopped for, oldest first. The AI suggests; the named person '
               'decides. Rules for what counts: <code>dashboard/README.md</code>. Onboarding runs as of the demo date '
               f'{rules["demo_date"]}; the furnishing project\'s scripted events run to {tracking_asof}.</p>'
               '<table data-audit><thead><tr><th>Since</th><th>Who decides</th><th>Decision</th><th>Options</th><th>AI suggests</th>'
               '<th>Record</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")
    by = Counter_codes()
    prow, grouped = [], {}
    for half, items, skill_of in (("Onboarding", onb_codes, lambda c, w: "/intake"), ("Buying", buy_codes, None),
                                  ("Controls", ctl_codes, lambda c, w: CTL_SKILL[c])):
        for c, where in items:
            sk = skill_of(c, where) if skill_of else next(a[1] for a in ACTS if any(c == x[0] and where == x[1] for x in per_act[a[3]]))
            place = E(V[where]["intake"]["legal_name"]) if where in V else E(where) if where in sup_screen["suppliers"] else (ident(where) if re.search(r"\d", where) and not where.startswith("line") else E(where))
            if where.startswith("line"):
                ln = where.split()[1]
                item = table_rows(read("projects", PROJECT, "out", "approval.md"), "Line")[int(ln) - 1]
                place = f"{E(item['Item'])} {ident(item['SKU'])}"
            g = grouped.setdefault((half, c), {"sk": sk, "places": []})
            g["places"].append(place)
    for (half, c), g in grouped.items():
        prow.append(f"<tr><td>{half}</td><td>{code(c)}</td><td>{E(MEANING[c])}</td><td><code>{g['sk']}</code></td><td>{', '.join(g['places'])}</td>"
                    f'<td class="num">{k("ic." + c, by[c])}</td></tr>')
    problems = ('<h2>Problems caught, by cause</h2><p class="lead">Each one was planted in the sample data on purpose, written into a locked answer '
                'key first, and caught by the step named here.</p><table data-audit><thead><tr><th>Half</th><th>Code</th><th>What it means</th>'
                '<th>Caught by</th><th>Where</th><th class="num">Count</th></tr></thead><tbody>' + "".join(prow) + "</tbody></table>")
    lastrun = (f'<p class="lastrun" data-lastrun="{last_run}" data-lastrun-src="{last_run_src}">Last system run: <b>{last_run[:16].replace("T", " ")}</b>, '
               f'the newest row written in the audit logs (<code>{last_run_src}</code>).</p>' if last_run else "")
    return lastrun + org_chart() + roles_row() + waiting + problems


def Counter_codes():
    c = {}
    for x, _ in onb_codes + buy_codes + ctl_codes:
        c[x] = c.get(x, 0) + 1
    return c


def onboarding():
    rows = []
    for s in slugs:
        v, it = V[s], V[s]["intake"]
        sub = day(v["rec"]["Submitted"])
        st = it["status"]
        sc = screens.get(s, {})
        if sc.get("result") == "EXCLUDED":
            nxt = "Excluded company in its paperwork: Legal reviews; follow-up on hold"
        elif v["packet"] and sc.get("recused"):
            nxt = f"Packet on hold: Legal reviews a disclosure; {E(who(sc['approvers'][0]))} signs ({E(sc['recused'][0])} recused)"
        elif v["packet"] and s in revisions:
            nxt = (f"Change asked during sign-off: {q(revisions[s]['packet'], 'version 2')} built; signing restarts with "
                   f"{E(who(revisions[s]['next']))}")
        elif v["packet"]:
            nxt = f"Packet built; waiting on {E(who(it['approvers'][0]))}"
        elif v["drafts"]:
            nxt = f"Follow-up drafted; {E(who('Facilities Manager'))} reviews and sends"
        else:
            nxt = "Intake done"
        blockers = " ".join(code(c) for c in it["issues"]) or '<span class="muted">none</span>'
        rows.append(f'<tr data-v="{s}" data-status="{st}"><td><b>{E(it["legal_name"])}</b><div class="muted">{E({"elevator_fire": "elevator and fire", "hvac": "HVAC"}.get(it["trade"], it["trade"].replace("_", " ")))}</div></td>'
                    f'<td class="num">{k(f"v.{s}.amount", dollars(v["req"]["Contract amount"]), True)}</td><td>{chip(st)}</td><td>{blockers}</td>'
                    f'<td class="num">{k(f"v.{s}.issues", len(it["issues"]))}</td><td>{nxt}</td>'
                    f'<td>{scchip(sc.get("result")) if sc else "<span class=muted>not run</span>"}</td>'
                    f'<td class="num">{k(f"v.{s}.approvers", len(tier_of(dollars(v["req"]["Contract amount"]))["approvers"]))}</td>'
                    f'<td class="num">{k(f"v.{s}.days", (DEMO - sub).days)}</td></tr>')
    vt = ('<h2>Vendors</h2><p class="lead">Status as of the demo date ' + rules["demo_date"] + ', from each vendor\'s intake record. Days waiting '
          'count from the day the vendor submitted. A person approves every vendor; the AI builds the packet.</p>'
          '<table data-audit><thead><tr><th>Vendor</th><th class="num">Contract</th><th>Status</th><th>Blocker</th><th class="num">Issues</th>'
          '<th>Next step</th><th>Screen</th><th class="num">Approvers</th><th class="num">Days waiting</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")
    xr = []
    for s in slugs:
        for doc, fld, tag, label in (("coi", "Policy end", "coi", "insurance certificate"), ("license", "Expires", "lic", "state license")):
            if doc not in V[s]["docs"]:
                continue
            end = V[s]["docs"][doc][fld]
            d = (day(end) - DEMO).days
            if d < 0:
                when = f"ended {k(f'x.{s}.{tag}.ago', -d)} days before the demo date"
            elif d <= EXPIRY_WINDOW:
                when = f"ends {k(f'x.{s}.{tag}.left', d)} days after the demo date"
            else:
                continue
            xr.append(f'<tr data-x="{s}:{tag}"><td>{E(V[s]["intake"]["legal_name"])}</td><td>{label}</td><td>{end}</td><td>{when}</td>'
                      f'<td>{chip(V[s]["intake"]["status"])}</td></tr>')
    xt = ('<h2>Insurance and licenses: ended or ending soon</h2><p class="lead">Read from the documents themselves; anything ending within '
          'the window in <code>dashboard/README.md</code> is listed.</p><table data-audit><thead><tr><th>Vendor</th><th>Document</th>'
          '<th>End date</th><th>When</th><th>Vendor status</th></tr></thead><tbody>' + "".join(xr) + "</tbody></table>")
    ev = []
    for s in slugs:
        v, it = V[s], V[s]["intake"]
        rel = f"vendors/{s}/intake.json"
        er = "".join(f"<tr><td>{q(rel, e['check'])}</td><td>{q(rel, e['found'])}</td><td>{q(rel, e['rule'])}</td>"
                     f"<td>{chip('OK', 'ok') if e['result'] == 'ok' else (q(rel, e['result']) if e['result'] != 'n/a' else 'n/a')}</td></tr>"
                     for e in it["evidence"])
        body = (f'<p class="muted">What <code>/intake</code> checked, quoted from <code>{rel}</code>.</p><table><thead><tr><th>Check</th>'
                f'<th>Found</th><th>Rule</th><th>Result</th></tr></thead><tbody>{er}</tbody></table>')
        for d in v["drafts"]:
            body += f'<h4>Follow-up draft (not sent): <code>{d}</code></h4>{pre(d)}'
        if v["packet"]:
            note = ''
            if screens.get(s, {}).get('recused'):
                sc_ = screens[s]
                note = (f'<p class="lead">This packet was built before the screening step. The screen recused {E(who(sc_["recused"][0]))} '
                        f'(a disclosed relative owns part of the firm), so {E(who(sc_["approvers"][0]))} signs instead, after Legal reviews. '
                        f'The packet record itself is left as it was.</p>')
            body += f'<h4>Approval packet (sign-offs blank on purpose): <code>{v["packet"]}</code></h4>{note}{pre(v["packet"])}'
        if s in revisions:
            rv = revisions[s]
            body += (f'<h4>E-signature export (a person exported it): <code>{rv["sources"][1]}</code></h4>{pre(rv["sources"][1])}'
                     f'<h4>Approval packet, newest version (sign-offs blank on purpose): <code>{rv["packet"]}</code></h4>{pre(rv["packet"])}')
        parts = ["what intake checked"] + (["the follow-up draft"] if v["drafts"] else []) + (["the approval packet"] if v["packet"] else []) \
            + (["the change during sign-off"] if s in revisions else [])
        ev.append(details(f'{chip(it["status"])} <b>{E(it["legal_name"])}</b> <span class="muted">{", ".join(parts)}</span>', body))
    return vt + xt + screening() + revisions_section() + certificates_section() + "<h2>The record behind each vendor</h2>" + "".join(ev)


def certificates_section():
    """Phase 3e (11/9): each certificate PDF read by /certs and checked against the typed copy. No digits in the table (nothing to recount)."""
    checks = sorted(glob.glob(os.path.join(ROOT, "vendors", "*", "documents", "coi-check.json")))
    if not checks:
        return ""
    rows_ = []
    for f in checks:
        c = json.load(open(f, encoding="utf-8"))
        s = c["vendor"]
        if c["result"] == "match":
            res = chip("OK", "matches the typed record")
        else:
            res = chip("FAIL", "differs") + " " + "; ".join(
                f"{E(d['field'].lower())} on the certificate doesn't match the typed record" for d in c["differences"]) + "; the Facilities Manager fixes the record"
        rows_.append(f'<tr data-cert="{s}" data-result="{c["result"]}"><td>{E(V[s]["intake"]["legal_name"])}</td>'
                     f'<td><code data-file="{c["pdf"]}">{E(c["pdf"])}</code></td><td>{res}</td></tr>')
    return ('<h2>Insurance certificates, read from the PDF</h2><p class="lead">Until now intake read a typed copy of each certificate. '
            'Here the AI opens the certificate PDF itself, reads every field, and checks the typed copy against it. The certificate is the '
            'source: where they differ, a person fixes the record. The AI changes nothing and sends nothing. Summary: '
            '<code>docs/certificates.md</code>.</p><table data-audit><thead><tr><th>Vendor</th><th>Certificate PDF</th><th>Result</th></tr></thead>'
            '<tbody>' + "".join(rows_) + "</tbody></table>")


def revisions_section():
    if not revisions:
        return ""
    rows_ = []
    for s, rv in revisions.items():
        v2 = rv["packet"]
        before = ", ".join(f"{E(people.get(r, r))} ({rv['signed_before_on'][r]})" for r in rv["signed_before"])
        rows_.append(f'<tr><td>{E(V[s]["intake"]["legal_name"])}</td><td>{q(v2, rv["change"])}</td>'
                     f'<td>{E(who(rv["requested_by"]))}, {rv["requested_on"]}</td><td>{before}</td>'
                     f'<td>{q(v2, "version 2")}: {k(f"v.{s}.approvers", len(rv["route"]))} sign-offs, blank, in order</td>'
                     f'<td>{E(who(rv["sender"]))} voids {q(v2, "version 1")} and sends the new one; {E(who(rv["next"]))} signs first again</td></tr>')
    mcl = exc_rules["revision"]["material_changes"]
    mc = ", ".join(mcl[:-1]) + ", or " + mcl[-1]
    return ('<h2>A change during sign-off</h2><p class="lead">A signer can catch something after others have signed. A change to the '
            f'{E(mc)} means a new version: the old signatures don\'t carry over, and signing starts again from the first approver. '
            'The AI builds the new version and marks what changed; a person voids the old one and sends the new one. '
            f'The e-signature export runs to {max(rv["requested_on"] for rv in revisions.values())}.</p>'
            '<table data-audit><thead><tr><th>Vendor</th><th>Change asked</th><th>Asked by</th><th>Had signed the old version</th>'
            '<th>New version</th><th>Next</th></tr></thead><tbody>' + "".join(rows_) + "</tbody></table>")


def scchip(r):
    return {"CLEAR": chip("OK", "clear"), "REVIEW": chip("PERSON", "Legal reviews"), "EXCLUDED": chip("FAIL", "excluded")}.get(r, "")


def screening():
    if not screens:
        return ""
    rows_ = []
    for s in slugs:
        sc = screens.get(s)
        if not sc:
            continue
        rel_ = f"vendors/{s}/screen.json"
        d = sc.get("disclosure", {})
        rels = "; ".join(q(rel_, r["Person"]) + ": " + q(rel_, r["Relationship"]) for r in d.get("relationships", [])) or '<span class="muted">none</span>'
        hits = ", ".join(q(rel_, m) for m in sc.get("matched", [])) or '<span class="muted">none</span>'
        rows_.append(f'<tr><td>{E(V[s]["intake"]["legal_name"])}</td><td>{q(rel_, d.get("signed_by", ""))}, '
                     f'{d.get("date", "")}</td><td>{rels}</td><td>{hits}</td><td>{scchip(sc["result"])} {" ".join(code(c) for c in sc["codes"])}</td>'
                     f'<td>{E(", ".join(sc.get("reviewers", [])) or "nobody")}</td></tr>')
    sup = sup_screen.get("suppliers", {})
    n_ex = sum(1 for v in sup.values() if v == "EXCLUDED")
    counts = {r: sum(1 for sc in screens.values() if sc["result"] == r) for r in ("CLEAR", "REVIEW", "EXCLUDED")}
    return ('<h2>Screening: conflict-of-interest disclosures and the exclusion list</h2><p class="lead">Copied from a real public-agency '
            'procurement packet (structure only; every record here is a fictional sample). Every contractor signs a disclosure, and every name in its paperwork is '
            'checked against a fictional exclusion list. Legal decides; the AI only flags.</p><table data-audit><thead><tr><th>Vendor</th>'
            '<th>Disclosure signed</th><th>Disclosed relationships</th><th>Exclusion matches</th><th>Screen</th><th>Who reviews</th></tr></thead><tbody>'
            + "".join(rows_) + '</tbody></table><table data-audit><tbody>'
            f'<tr><td>Contractors clear / for review / excluded</td><td class="num">{k("sc.CLEAR", counts["CLEAR"])} / {k("sc.REVIEW", counts["REVIEW"])} / '
            f'{k("sc.EXCLUDED", counts["EXCLUDED"])}</td></tr><tr><td>Approved furniture suppliers checked against the list / excluded</td>'
            f'<td class="num">{k("sc.suppliers", len(sup))} / {k("sc.sup_excluded", n_ex)}</td></tr></tbody></table>')


# 11/10 (D175, the owner's ask: "companies have basic tools they use for spending... it should be incorporated into the buying part"):
# the five stages a property management company buys in, the record each stage makes, and where that record usually lives.
# Tool names are examples only; the demo reads exported sample records and connects to none of them.
BUY_STAGE = {"answer_scope": "request", "approve_change": "approve", "justify_line": "approve", "certify_request": "approve",
             "send_update": "receive", "task": "receive", "send_credit": "receive", "send_reply": "receive",
             "decide_invoice": "pay", "approve_payment": "pay"}
STAGE_CARDS = [  # (key, name, the record, where it usually lives (example tools), the AI's part, who decides)
    ("request", "Request", "The request and its scope: what the unit needs, the measurements, and the install date.",
     "A work order or project in the property management software (AppFolio, for example), or an email from the property manager.",
     "Reads the plan and flags missing measurements and conflicts.", "The property manager who asked"),
    ("approve", "Approve", "Supplier quotes, the product check, and the approval packet.",
     "Quotes from supplier business accounts (Wayfair Professional for furniture, Home Depot Pro for supplies); the approval in the software or by email.",
     "Compares delivered cost and lead times, checks each product against the plan, and drafts the packet.", "Facilities Manager"),
    ("order", "Order", "The purchase order.",
     "A purchase order in the property management software, or an order placed in the supplier's business account.",
     "Nothing. A person places the order.", "Facilities Manager"),
    ("receive", "Receive", "The delivery check: what arrived, what is late, and what went to the wrong unit.",
     "Supplier tracking pages and the delivery receipt.",
     "Matches tracking to the order, opens tasks, and drafts the update and any shipping-credit request.", "Facilities Manager"),
    ("pay", "Bill & pay", "The vendor bill, checked against the order and what arrived, then the payment.",
     "Bills and bill pay in the property management software or a bill-pay service; small buys on a company card. "
     "When the property belongs to a client owner, the cost shows up on that owner's monthly statement.",
     "Matches each invoice to the order and the receipt and holds any difference. It never marks anything paid.", "Finance"),
]
STEP_STAGE = {"scope": "Request", "source": "Approve", "quote": "Approve", "approve": "Approve", "change": "Any stage: change control",
              "deliver": "Receive", "match": "Bill & pay"}


def buying():
    budget, committed = dollars(req["Budget"]), dollars(po["Total"])
    scale = max(budget, cr["new_total"]) * 1.04
    pct = lambda x: f"{x / scale * 100:.2f}%"
    meter = (f'<div class="meter" role="img" aria-label="Committed {committed} of {budget}; pending change to {cr["new_total"]}">'
             f'<div class="seg committed" style="width:{pct(committed)}" title="Committed on the approved order"></div>'
             f'<div class="seg pending" style="left:{pct(committed)};width:{pct(cr["new_total"] - committed)}" title="Pending change request"></div>'
             f'<div class="budgetline" style="left:{pct(budget)}" title="Budget"></div></div>'
             '<div class="legend"><span><i class="sw committed"></i>Committed on the approved order</span>'
             '<span><i class="sw pending"></i>Pending change request</span><span><i class="sw line"></i>Budget</span></div>')
    head = (f'<h2>{E(req["Building"].replace(" (fictional)", ""))}, {ident(unit, True)}: furnishing project</h2>'
            f'<p class="lead">Requested by {E(requester_name)}, {E(requester_role)}, on {req["Request date"]}; install by {req["Install by"]}. '
            f'A design partner wrote the furnishing plan; Palmquay buys. Scripted events in this sample project run to {tracking_asof}.</p>'
            f'<div class="budget" data-audit><div class="bnums"><div><span class="lab">Committed</span> {k("p.committed", committed, True)}</div>'
            f'<div><span class="lab">Budget</span> {k("p.budget", budget, True)}</div><div><span class="lab">Left</span> {k("p.headroom", budget - committed, True)}</div>'
            f'<div><span class="lab">If change {ident("CR-001")} is approved</span> {k("p.cr_total", cr["new_total"], True)}, '
            f'{k("p.cr_over", cr["over_by"], True)} over</div></div>{meter}</div>')
    cr_md = "projects/unit-4b/out/change-request-CR-001.md"
    detail = {
        "scope": f"A king needs {k('p.king_needs', brief['bed_needs_in'])} in; the wall is {k('p.wall', brief['wall_in'])} in. "
                 + q("projects/unit-4b/out/brief.md", "Before we order, please send: Bedroom wall B; and confirm a queen bed instead of a king."),
        "source": f"Sofa {ident(sofa_sku)} would arrive {k('p.sofa_late', sofa['days_late'])} days late, so the step named the cheapest "
                  f"sofa that meets the plan and arrives in time: {ident(src['alternative'][sofa_sku])}.",
        "quote": f"A {k('p.freight_hidden', sum(qv['freight'] for qv in quotes['quotes'].values() if 'HIDDEN_FREIGHT' in qv['codes']), True)} "
                 f"delivery charge found only in a footnote. " + q("projects/unit-4b/out/purchase-request-draft.md",
                                                                   "Before ordering, fix the flags: Q-GW-1 HIDDEN_FREIGHT; Q-MH-1 QUOTE_EXPIRED"),
        "approve": q("projects/unit-4b/out/approval.md", "98 in wide vs 96 in max") + " · "
                   + q("projects/unit-4b/out/approval.md", "chrome vs brushed nickel") + " · "
                   + q("projects/unit-4b/out/approval.md", "the listing doesn't state the fabric; the plan needs pet-friendly performance"),
        "change": f"+{k('p.cr_delta', cr['delta'], True)} for the substitute; total {k('p.cr_total', cr['new_total'], True)}, "
                  f"{k('p.cr_over', cr['over_by'], True)} over. " + q(cr_md, f"{cr['old_sku']} backordered; new ship date {new_ship}"),
        "deliver": f"Bed frame {k('p.bed_late', bed_days)} days late; the dresser is shipping to "
                   + q("projects/unit-4b/out/tasks.md", "Unit 4D") + f", not {ident(unit, True)}. "
                   + f"{k('p.exc', len(dlv['exceptions']))} exceptions, {k('p.tasks', dlv['tasks'])} tasks opened.",
        "match": f"Billed {k('p.inv_billed', hv['billed'], True)}, should be {k('p.inv_expected', hv['expected'], True)}: "
                 f"{k('p.inv_diff', hv['difference'], True)} held for Finance. Lamps billed "
                 + q("projects/unit-4b/out/match.md", "3 x $139") + ", ordered " + q("projects/unit-4b/out/match.md", "2 x $129") + "."}
    decides = {"scope": f"{E(requester_name)} answers (wall B still not recorded)", "source": "A person picks late-but-preferred or on time",
               "quote": f"{E(who('Facilities Manager'))} approves the purchase request", "approve": "A person decides the unclear chair",
               "change": f"{E(who('Facilities Manager'))} approves or rejects (waiting)", "deliver": f"{E(who('Facilities Manager'))} sends the update (waiting)",
               "match": f"{E(who('Finance'))} approves payment (waiting)"}
    done = {r["action"]: r for r in proc_rows}
    ar, last = [], None
    stage_row = lambda s_: f'<tr class="stagerow"><th colspan="6">{E(s_)}</th></tr>'
    for i, (act, skill, name, short) in enumerate(ACTS, 1):
        if short == "change":  # the order itself is a person's step, so it gets a row of its own before change control
            ar.append(stage_row("Order") + f'<tr><td colspan="6">Purchase order {ident("PQ-1042")} was approved by '
                      f'{E(po["Approved by"].replace(" (fictional)", ""))}; no AI step runs here. The substitute sofa waits on change request '
                      f'{ident("CR-001")}.</td></tr>')
        if STEP_STAGE[short] != last:
            ar.append(stage_row(STEP_STAGE[short]))
            last = STEP_STAGE[short]
        codes = " ".join(code(c) for c, _ in per_act[short])
        state = chip("DONE", "ran") if act in done else chip("WAITING", "not run")
        ar.append(f'<tr><td><code>{skill}</code><div class="muted">{name}</div></td><td>{state}</td><td>{codes}</td>'
                  f'<td class="num">{k("pa." + short, len(per_act[short]))}</td><td>{detail[short]}</td><td>{decides[short]}</td></tr>')
    acts = ('<h2>The seven buying steps, by stage</h2><p class="lead">The same seven steps, grouped under the stage they belong to. Each ran once, '
            'in order, and caught the problem planted for it. Change control sits on its own because a change can come up at any stage. Quotes are word for '
            'word from the step\'s output file.</p><table data-audit><thead><tr><th>Step</th><th>Ran</th><th>Caught</th><th class="num">Flags</th>'
            '<th>Detail</th><th>Who decides</th></tr></thead><tbody>' + "".join(ar) + "</tbody></table>")

    # ---- D175: the stages, the counts bar, the queue, the money line, and the approval limits
    wb = [w for w in W if w[1].split(":")[0] in BUY_STAGE]
    st_n = {s_[0]: sum(1 for w in wb if BUY_STAGE[w[1].split(":")[0]] == s_[0]) for s_ in STAGE_CARDS}
    cards = "".join(
        f'<div class="stage"><div class="sname"><span class="snum">{i}</span> {E(nm)}</div>'
        f'<div class="wait">{k("bq." + key, st_n[key])} waiting on a person</div>'
        f'<div class="slab">Record</div><div>{E(rec)}</div><div class="slab">Where it usually lives (examples)</div><div>{E(tools)}</div>'
        f'<div class="slab">The AI</div><div>{E(ai)}</div><div class="slab">Decides</div><div>{E(who(dec)) if dec != "The property manager who asked" else E(requester_name + ", " + requester_role)}</div></div>'
        for i, (key, nm, rec, tools, ai, dec) in enumerate(STAGE_CARDS, 1))
    strip = ('<h2>How Palmquay buys</h2><p class="lead">Five stages, the record each one makes, and where that record usually lives at a property '
             'management company. The tool names are examples, and the suppliers in this sample project are fictional. This demo reads exported '
             'sample records and does not connect to any of them, and people place orders, confirm deliveries, and release money.</p>'
             f'<div class="stages">{cards}</div>')
    ready_pay = sum(1 for w in wb if w[1].startswith("approve_payment:"))
    bar = ('<div class="qbar" data-audit>'
           f'<div><span class="lab">Answers needed</span> {k("bq.request", st_n["request"])}</div>'
           f'<div><span class="lab">Waiting at the approval stage</span> {k("bq.approve", st_n["approve"])}</div>'
           f'<div><span class="lab">Late or wrong deliveries</span> {k("p.exc", len(dlv["exceptions"]))}</div>'
           f'<div><span class="lab">Invoices on hold</span> {k("p.inv_hold", len(held))}</div>'
           f'<div><span class="lab">Ready to pay</span> {k("bq.ready_pay", ready_pay)}</div></div>')
    order_ = {s_[0]: i_ for i_, s_ in enumerate(STAGE_CARDS)}
    names_ = {s_[0]: s_[1] for s_ in STAGE_CARDS}
    qr = []
    for w in sorted(wb, key=lambda w: (order_[BUY_STAGE[w[1].split(":")[0]]], w[0], w[1])):
        since, key_, role_, who_, dec_html, opts, sugg, rec_ = w
        qr.append(f'<tr><td>{E(names_[BUY_STAGE[key_.split(":")[0]]])}</td><td>{dec_html}</td><td>{E(who_)}</td><td class="nw">{since}</td>'
                  f'<td><code data-file="{rec_}">{E(rec_)}</code></td></tr>')
    queue = ('<h2>Open items, by stage</h2><p class="lead">Everything in this project that is waiting on a person, in stage order: the same items '
             'as the decisions list on the Overview tab.</p><table data-audit><thead><tr><th>Stage</th><th>What is waiting</th><th>Who decides</th>'
             '<th>Since</th><th>Record</th></tr></thead><tbody>' + "".join(qr) + "</tbody></table>")
    fund_rel = "projects/unit-4b/funding.md"
    fund = line_fields(read(*fund_rel.split("/")))
    billed_all = sum(dollars(invoices[i_]["Total due"]) for i_ in mt["invoices"])
    unpaid_n = sum(1 for i_ in mt["invoices"] if invoices[i_]["Payment status"].strip().lower() == "unpaid")
    arr = '<span class="arr" aria-hidden="true">&#8594;</span>'
    money_line = ('<h2>Where the money is</h2><p class="lead">From the approved budget to the bill. Finance releases every payment; '
                  'the AI never does.</p><div class="money" data-audit>'
                  f'<div><span class="lab">Approved budget</span>{k("p.budget", budget, True)}</div>{arr}'
                  f'<div><span class="lab">Committed on order {ident("PQ-1042")}</span>{k("p.committed", committed, True)}</div>{arr}'
                  f'<div><span class="lab">Billed so far</span>{k("bq.billed", billed_all, True)}</div>{arr}'
                  f'<div><span class="lab">Held for Finance</span>{k("p.inv_diff", hv["difference"], True)}</div>{arr}'
                  f'<div><span class="lab">Paid</span>{"none yet" if unpaid_n == len(mt["invoices"]) else "partly"}; '
                  f'{k("bq.unpaid", unpaid_n)} of {k("bq.invoices", len(mt["invoices"]))} invoices unpaid</div>'
                  f'{arr}<div><span class="lab">Charged to</span>budget line {ident(fund["Budget line"])}</div></div>')
    tiers, ptypes = rules["approval_tiers"], ctl_rules["procurement_types"]
    small, std = ptypes[0], ptypes[1]
    this_type = next(t_ for t_ in ptypes if t_["max_amount"] is None or committed <= t_["max_amount"])
    this_tier = next(t_ for t_ in tiers if t_["max_amount"] is None or committed <= t_["max_amount"])
    limits = ('<h2>Approval limits</h2><p class="lead">Palmquay\'s purchasing policy (fictional), read from '
              '<code data-file="company/rules.json">company/rules.json</code>. Every number below comes from that file.</p>'
              '<table data-audit><tbody>'
              f'<tr><th>Who approves an order</th><td>Up to {k("pol.tier1", tiers[0]["max_amount"], True)}: the Facilities Manager. '
              f'Up to {k("pol.tier2", tiers[1]["max_amount"], True)}: the Procurement Lead too. Above that: Legal and Finance too.</td></tr>'
              f'<tr><th>How many prices</th><td>Up to {k("pol.small", small["max_amount"], True)}: one written quote or catalog price. '
              f'Up to {k("pol.standard", std["max_amount"], True)}: prices from at least {k("pol.min_suppliers", std["min_suppliers"])} '
              f'approved suppliers for every line over {k("pol.line_min", std["line_min"], True)}. Above that: a formal bid.</td></tr>'
              f'<tr><th>This order</th><td>Order {ident("PQ-1042")}, {k("p.committed", committed, True)}: a {E(this_type["name"].lower())}, '
              f'approved by {E(who(this_tier["approvers"][0]))}.</td></tr>'
              f'<tr><th>Money set aside</th><td>{k("p.budget", budget, True)} approved on budget line {ident(fund["Budget line"])}; '
              f'{E(fund["Budget owner"])} owns the budget line.</td></tr>'
              '<tr><th>Not in these sample records</th><td>A client owner\'s repair limit, which each management agreement sets, and a company '
              'card\'s limit, which the card program sets. A real setup would add both here.</td></tr>'
              '</tbody></table>')
    dr = []
    for r in tracking:
        exc = dlv["exceptions"].get(r["SKU"])
        flag = code(exc) if exc else (f"on hold for change request {ident('CR-001')}" if r["SKU"] in dlv["covered_by_change"] else '<span class="muted">none</span>')
        shipto = "matches the order" if r["Ship to"] == po["Ship to"] else "different unit from the order"
        dr.append(f'<tr><td>{ident(r["SKU"])}</td><td>{E(r["Supplier"])}</td><td>{E(r["Status"])}</td><td>{r["ETA"] or "none"}</td>'
                  f'<td>{shipto}</td><td>{flag}</td></tr>')
    deliveries = (f'<h2>Deliveries as of {tracking_asof}</h2><table data-audit><thead><tr><th>Item</th><th>Supplier</th><th>Status</th><th>ETA</th>'
                  '<th>Ship to</th><th>Exception</th></tr></thead><tbody>' + "".join(dr) + "</tbody></table>")
    if credit:
        fc = exc_rules["freight_credit"]
        cr_rows = []
        for sup, sv in credit["suppliers"].items():
            for sku in sv["skus"]:
                it_ = credit["items"][sku]
                cr_rows.append(f'<tr><td>{ident(sku)} {E(plain_item(it_["item"]))}</td><td>{E(sup)}</td><td>{it_["promised"]}</td><td>{it_["eta"]}</td>'
                               f'<td class="num">{k("ex.credit_days", it_["days_past"])}</td><td class="num">{k("ex.credit_freight", sv["freight"], True)}</td>'
                               f'<td class="num">{q(sv["draft"], sv["credit"])}</td><td>{chip("WAITING", "drafted, not sent")} '
                               f'{E(who(credit["reviewer_and_sender"]))} reviews and sends</td></tr>')
        deliveries += ('<h2>Shipping credit for a late delivery</h2><p class="lead">When tracking shows an item '
                       f'{fc["days_past_promised"]} days or more past the date the order promised, the AI drafts a polite request asking that supplier to '
                       f'credit {fc["share_of_freight_percent"]}% of its freight on the order. It\'s an opening ask, and the supplier can say no; '
                       f'{E(who(credit["reviewer_and_sender"]))}, may change the amount before sending it.</p>'
                       '<table data-audit><thead><tr><th>Item</th><th>Supplier</th><th>Promised</th><th>ETA</th><th class="num">Days past promised</th>'
                       '<th class="num">Supplier\'s freight</th><th class="num">Credit asked</th><th>Status</th></tr></thead><tbody>'
                       + "".join(cr_rows) + "</tbody></table>")
    ir = []
    for inv, iv in mt["invoices"].items():
        if iv["result"] == "HOLD":
            money_ = f'{k("p.inv_billed", iv["billed"], True)}</td><td class="num">{k("p.inv_expected", iv["expected"], True)}</td><td class="num">{k("p.inv_diff", iv["difference"], True)}'
            res = chip("HOLD", "HOLD") + " " + " ".join(code(c) for c in iv["codes"])
        else:
            money_ = f'{k("p.inv_match_total", dollars(invoices[inv]["Total due"]), True)}</td><td class="num"><span class="muted">same</span></td><td class="num"><span class="muted">none</span>'
            res = chip("OK", "MATCH")
        ir.append(f'<tr><td>{ident(inv)}</td><td>{E(invoices[inv]["Supplier"])}</td><td>{res}</td><td class="num">{money_}</td>'
                  f'<td>{E(invoices[inv]["Payment status"])}; {E(who(mt["payment_approver"]))} decides</td></tr>')
    inv_t = ('<h2>Invoices: three-way match</h2><p class="lead">Invoice vs. the approved order vs. what arrived. The AI flags differences '
             f'and never marks anything paid. On hold for Finance: {k("p.inv_hold", len(held))}.</p><table data-audit><thead><tr><th>Invoice</th><th>Supplier</th><th>Result</th>'
             '<th class="num">Billed</th><th class="num">Should be</th><th class="num">Difference</th><th>Payment</th></tr></thead><tbody>'
             + "".join(ir) + "</tbody></table>")
    po_rel = "projects/unit-4b/approved/po-PQ-1042.md"
    decided = ('<h2>Already decided by people (recorded)</h2><ul class="plain">'
               f'<li>{q(po_rel, "Approved by: " + po["Approved by"])}, {q(po_rel, "Approved on: " + po["Approved on"])}: '
               f'purchase order {ident("PQ-1042")}, the approved baseline.</li>'
               f'<li>{q(po_rel, po["Notes"])}</li></ul>')
    files = ["projects/unit-4b/request.md", "projects/unit-4b/out/brief.md", "projects/unit-4b/out/source.md", "projects/unit-4b/out/quotes.md",
             "projects/unit-4b/out/purchase-request-draft.md", "projects/unit-4b/out/approval.md", po_rel, notice_rel, cr_md,
             "projects/unit-4b/out/tasks.md"] + upd_drafts + credit_drafts + ["projects/unit-4b/out/match.md"]
    ev = "".join(details(f"<code>{f}</code>", pre(f)) for f in files)
    return (head + strip + bar + queue + money_line + acts + limits + deliveries + inv_t + decided + controls_section()
            + "<h2>The records</h2>" + ev)


def controls_section():
    if not areq or not csum:
        return ""
    md_rel = "projects/unit-4b/controls/approval-request.md"
    md_t = read(*md_rel.split("/"))
    rows_ = []
    for line in table_rows(md_t, "SKU"):
        sku = line["SKU"]
        po_l = next(l for l in table_rows(po_text, "SKU") if l["SKU"] == sku)
        lt = int(po_l["Qty"]) * dollars(po_l["Unit price"])
        sups = [x.strip() for x in line["Suppliers with an in-spec price"].split(",")]
        low_sku = line["Lowest in-spec"].split()[0]
        flag = areq["flags"].get(sku)
        rows_.append(f'<tr><td>{ident(sku)}</td><td>{E(po_l["Item"])}</td><td class="num">{k(f"rq.{sku}.line", lt, True)}</td>'
                     f'<td class="num">{k(f"rq.{sku}.sources", len(sups))}</td><td>{ident(low_sku)} {k(f"rq.{sku}.lowest", dollars(catalog[low_sku]["Unit price"]), True)}</td>'
                     f'<td class="num">{k(f"rq.{sku}.selected", dollars(po_l["Unit price"]), True)}</td><td>{code(flag) if flag else chip("OK", "ok")}</td>'
                     f'<td>{q(md_rel, line["Justification"])}</td></tr>')
    req_t = ('<h2>Controls from a real procurement packet</h2><p class="lead">The approval request, running totals, and close-out copy the '
             'structure of a real public-agency packet; every record here is a fictional sample. Order PQ-1042 was approved before this checklist was added, so the '
             'request records what the checklist finds, for the file.</p>'
             f'<table data-audit><tbody><tr><td>Procurement type</td><td>{q(md_rel, areq["type"])}</td></tr>'
             f'<tr><td>Order total</td><td>{k("p.committed", areq["total"], True)}</td></tr>'
             f'<tr><td>Budget line, available, left</td><td>{q(md_rel, areq["budget_line"])}: {k("rq.available", areq["available"], True)} available, '
             f'{k("p.headroom", areq["left_after_order"], True)} left</td></tr>'
             f'<tr><td>Status</td><td>{chip("PERSON", areq["status"].replace("_", " ").lower())}; certification blank for '
             f'{E(who(areq["approvers"][0]))}</td></tr></tbody></table>'
             '<table data-audit><thead><tr><th>Line</th><th>Item</th><th class="num">Line total</th><th class="num">Suppliers in spec</th>'
             '<th>Lowest in-spec</th><th class="num">Selected price</th><th>Flag</th><th>Justification</th></tr></thead><tbody>'
             + "".join(rows_) + "</tbody></table>")
    c = csum
    tot = ('<h3>Running totals for order PQ-1042</h3><table data-audit><thead><tr><th class="num">Original</th><th class="num">Approved changes</th>'
           '<th class="num">Current</th><th class="num">Invoiced</th><th class="num">Approved to pay</th><th class="num">Paid</th>'
           '<th class="num">Held</th><th class="num">Remaining</th></tr></thead><tbody><tr>'
           + "".join(f'<td class="num">{k("co." + key, c[key], True)}</td>' for key in ("original", "approved_changes", "current", "invoiced",
                                                                                  "approved_for_payment", "paid", "held", "remaining"))
           + "</tr></tbody></table>")
    claim = c.get("claim", {})
    close = ('<table data-audit><tbody>'
             f'<tr><td>Lines received in full</td><td>{k("co.received", c["lines_received"])} of {k("co.lines", c["lines_total"])}</td></tr>'
             f'<tr><td>Open lines</td><td>{" ".join(ident(x) for x in c["open_lines"])}</td></tr>'
             f'<tr><td>Held invoices, pending changes, open tasks</td><td>{" ".join(ident(x) for x in c["held_invoices"] + c["pending_changes"] + c["open_tasks"])}</td></tr>'
             f'<tr><td>{E(claim.get("supplier", "Supplier"))} says all delivered</td><td>{code(claim.get("result", "")) if claim.get("result") == "CLAIM_CONTRADICTED" else chip("OK", "confirmed")} '
             f'not on the receipt: {" ".join(ident(x) for x in claim.get("not_delivered", []))}</td></tr>'
             f'<tr><td>Close-out</td><td>{code(c["status"])}; completion certificate: both signatures blank</td></tr></tbody></table>')
    files = ["controls/screen.md", md_rel, "projects/unit-4b/controls/contract-summary.md", "projects/unit-4b/controls/completion-certificate.md"] + reply_drafts
    return req_t + tot + close + "".join(details(f"<code>{f}</code>", pre(f)) for f in files)


# ------------------------------------------------------------- Phase 3g: New owners -------------------------------------------------------------
# 11/10 (the author's ask: owner onboarding, "comprehensive," checked with Perplexity before and after). Reads the owner packets and what
# tools/owners.py wrote; every number is tagged (o.*) and tests/check_phase3g.py recounts each one from the raw packets with its own code.
O_RULES = jread("company", "owner-rules.json") if os.path.exists(path("company", "owner-rules.json")) else None
O_SLUGS = sorted(d for d in os.listdir(path("owners")) if os.path.isdir(path("owners", d))) if os.path.isdir(path("owners")) else []
O_GATES = ["accepted", "money", "leasing"]


def o_load():
    out = {}
    for s in O_SLUGS:
        b = f"owners/{s}"
        o = {"slug": s, "intake": jread("owners", s, "intake.json"), "owner": table_fields(read("owners", s, "owner.md")),
             "takeover": jread("owners", s, "takeover.json") if os.path.exists(path("owners", s, "takeover.json")) else None,
             "drafts": sorted(os.path.relpath(f, ROOT).replace("\\", "/") for f in glob.glob(path("owners", s, "drafts", "*.md"))),
             "records": sorted(os.path.relpath(f, ROOT).replace("\\", "/") for f in glob.glob(path("owners", s, "**", "*.md"), recursive=True)
                               if "/drafts/" not in f.replace("\\", "/") and not f.endswith("setup-sheet.md")),
             "sheet": f"{b}/setup-sheet.md"}
        out[s] = o
    return out


OW = o_load() if O_RULES and O_SLUGS and all(os.path.exists(path("owners", s, "intake.json")) for s in O_SLUGS) else {}
o_team = {}
if O_RULES:
    for r_ in table_rows(read("company", "owner-team.md"), "Role"):
        o_team[r_["Role"]] = r_["Name"]
o_gate = {g["id"]: g for g in O_RULES["gates"]} if O_RULES else {}
o_slug = lambda r: re.sub(r"[^a-z0-9]+", "-", r.lower()).strip("-")


def o_who(role):
    return f"{o_team.get(role, role)}, {role}"


def o_by(role):
    """'Talia Brooks (Owner Onboarding Coordinator)': a name with its role, for use inside a sentence."""
    return f"{o_team.get(role, role)} ({role})"


def o_home(o):
    parts = [x.strip() for x in o["owner"]["Property address"].replace(" (fictional)", "").split(",")]
    street_ = re.sub(r"^\d+\s+", "", parts[-3])
    return f'{o["owner"]["Property type"]}, {street_}, {parts[-2]} ({o["owner"]["County"]} County)'


def o_name(o):
    return o["intake"]["name"].replace("; ", " and ")


def o_code(c):
    return q("company/owner-rules.json", c, "code")


def o_meaning(c):
    """A code's meaning from the rules file; its digits become tagged facts or quotes (every digit in a table is recounted)."""
    m = E(O_RULES["issue_codes"][c]["meaning"])
    m = m.replace("1978", k("o.rule.lead_year", O_RULES["lead_year"], year=True))
    m = m.replace("$300,000", k("o.rule.min_liability", O_RULES["insurance"]["min_liability"], True))
    return m.replace("W-9", q("company/owner-rules.json", "W-9"))


def o_chip(state, label):
    return chip({"ready": "OK", "hold": "HOLD", "blocked": "BLOCKED", "READY": "READY", "HOLD": "HOLD", "BLOCKED": "BLOCKED"}[state], label)


def o_waiting():
    """Who on the new-owner team has something waiting: each unsent draft (its sender), each gate ready or on hold (its person),
    each problem that needs a professional's decision (its decider). Rules in dashboard/README.md."""
    w = {}
    add = lambda role, what: w.setdefault(role, []).append(what)
    for o in OW.values():
        for d in o["drafts"]:
            t = read(*d.split("/"))
            if "| Status | DRAFT, not sent |" not in t:
                continue
            role = ("Owner Onboarding Coordinator" if d.endswith("-follow-up.md") else "Trust Accountant" if d.endswith("-outgoing-manager.md")
                    else "Property Manager")
            add(role, ("draft", o["slug"], d))
        for g in O_GATES:
            if o["intake"]["gates"][g] in ("ready", "hold"):
                add(o_gate[g]["role"], ("gate", o["slug"], g))
        for i in o["intake"]["issues"]:
            if i["condition"] == "professional":
                add(i["fix"], ("decide", o["slug"], i["code"]))
    return w


# ------------------------------------------------------------- Phase 3h: the business side -------------------------------------------------------------
# 11/10 (the author: "they care about how much money they are making and how their employees get paid ... how does this benefit the money we
# make"). Reads money/inputs/ and money/out/; every number is a data-b span that tests/check_phase3h.py recounts in cents from the inputs.
def m_usd(cents):
    return f"${cents // 100:,}.{cents % 100:02d}"


def mb(key, value, is_money=True):
    return f'<span class="n" data-b="{key}">{m_usd(value) if is_money else value}</span>'


def money_sections():
    base = path("money", "out")
    if not os.path.exists(os.path.join(base, "economics.json")):
        return ""
    fs = jread("money", "inputs", "fee-schedule.json")
    asm = jread("money", "inputs", "assumptions.json")
    acc = jread("money", "out", "acceptance.json")
    st = jread("money", "out", "statements.json")
    pb = jread("money", "out", "payment-batch-2026-12.json")
    rc = jread("money", "out", "reconciliation-2026-12.json")
    eco = jread("money", "out", "economics.json")
    gm, ta, pm = o_team.get("Broker of Record", ""), o_team.get("Trust Accountant", ""), o_team.get("Property Manager", "")
    name = lambda o: OW[o]["intake"]["name"].replace("; ", " and ") if o in OW else o
    pct = mb("b.rule.fee_pct", fs["management_fee_pct"], False)

    rows = []
    for o, a in acc.items():
        now = (f'owner asked {mb(f"b.acc.{o}.asked", a["asked"])}' if a["asked"] is not None else f'tenant pays {mb(f"b.acc.{o}.lease", a["lease"])}')
        flags = " ".join(q("money/out/acceptance.json", f_, "code") for f_ in a["flags"]) or "none"
        rows.append(f'<tr><td>{E(name(o))}</td><td>{now}</td><td>{mb(f"b.acc.{o}.lo", a["range"][0])} to {mb(f"b.acc.{o}.hi", a["range"][1])}</td>'
                    f'<td>{mb(f"b.acc.{o}.plan", a["proposed"])}</td><td>{mb(f"b.acc.{o}.ready", a["ready"])} vs {mb(f"b.acc.{o}.fund", a["fund"])}</td>'
                    f'<td>{flags}</td><td>{chip("OK" if a["suggest"] == "ACCEPT" else "HOLD", a["suggest"].title())}</td><td class="muted">blank: {E(gm)} decides</td></tr>')
    n_acc = sum(a["suggest"] == "ACCEPT" for a in acc.values())
    s1 = ('<div data-money><h2>Before signing: is the door worth taking?</h2><p class="lead">A management company earns nothing from a home it can\'t '
          'rent at a price the owner accepts, or one that needs repairs nobody has paid for. So before the agreement, staff gather leased rents for '
          'similar homes nearby and walk the home; the AI compares the owner\'s ask with that evidence and the repair estimate with the money set aside, '
          f'and drafts a suggestion. {E(gm)} (Broker of Record) decides: accept, accept with conditions, or decline. Suggested here: '
          f'{mb("b.acc.accept", n_acc, False)} accept, {mb("b.acc.conditional", len(acc) - n_acc, False)} with conditions (agree a listing rent the '
          'evidence supports; the owner funds the repair gap first). A declined owner never reaches the list above. Three comparables, the middle one, '
          'the reserve, and the repair limit are Palmquay\'s own policy and agreement terms, not Florida law; the broker also weighs condition, lease '
          'dates, and concessions before adopting a rent.</p>'
          '<div class="scroll"><table><thead><tr><th>Owner</th><th>Rent now</th><th>Leased comparables</th><th>Rent to plan on</th>'
          '<th>Repairs vs money set aside</th><th>AI flags</th><th>AI suggests</th><th>Decision</th></tr></thead><tbody>'
          + "".join(rows) + '</tbody></table></div><!-- /money --></div>')

    lines = [("Owner funds at the start of the month (the reserve)", "opening", ""), ("Rent collected", "rent", ""),
             ("Management fee", "fee", "-"), ("Repairs paid", "repairs_paid", "-"), ("Held for the owner's approval", "held", "-"),
             ("Reserve kept for repairs", "reserve_kept", "-"), ("Proposed payout to the owner", "payout", "")]
    owners_ = list(st)
    srows = "".join(f'<tr{" class=bh-total" if k_ == "payout" else ""}><td>{E(lab)}</td>'
                    + "".join(f'<td class="num">{sign}{mb(f"b.st.{o}.{k_}", st[o][k_])}</td>' for o in owners_) + "</tr>" for lab, k_, sign in lines)
    held = pb["held"]
    def bline(l):
        o = re.search(r"\((\w+)\)\s*$", l["what"] if not l["payee"].startswith("owner payout") else l["payee"]).group(1)
        if l["payee"].startswith("owner payout"):
            who_, what_ = f"Owner payout to {name(o)}", "ACH to the confirmed account"
        elif l.get("invoice"):
            who_, what_ = l["payee"].replace(" (fictional)", ""), re.sub(r"\s*\(\w+\)$", "", l["what"]) + f" at {name(o)}'s home"
        else:
            who_, what_ = "Palmquay Properties (its operating account)", f"management fee on {name(o)}'s rent"
        amt = mb("b.batch." + l["invoice"], l["amount"]) if l.get("invoice") else m_usd_tag(l)
        return f'<tr><td>{E(who_)}</td><td>{E(what_)}</td><td class="num">{amt}</td><td class="muted">{E(l["status"])}</td></tr>'
    brows = "".join(bline(l) for l in pb["lines"])
    s2 = ('<div data-money><h2>December: where each dollar goes</h2><p class="lead">This is how the owner, the vendors, and Palmquay itself get paid. '
          f'Rent lands in the owner-funds trust account. Once earned under the agreement, Palmquay\'s fee ({pct}% of rent actually collected) moves from '
          'there to its own operating account, and that\'s where its people get paid. Client funds and tenant deposits never pay Palmquay\'s payroll. Repairs up to '
          f'{mb("b.rule.limit", fs["repair_approval_limit"] * 100)} are paid from the owner\'s funds; above that the owner approves first. A '
          f'{mb("b.rule.reserve", fs["owner_reserve"] * 100)} reserve stays for repairs, and the rest goes to the owner. Below: the first full month for '
          f'the two homes with tenants (scripted after the demo date, like the furnishing project). The AI drafts the statements and the payment batch; '
          f'{E(ta)} (Trust Accountant) reviews them, and a person releases the payments in the bank\'s system.</p>'
          '<div class="scroll"><table><thead><tr><th>Owner statement, December</th>' + "".join(f"<th class=\"num\">{E(name(o))}</th>" for o in owners_)
          + '</tr></thead><tbody>' + srows + '</tbody></table></div>'
          '<div class="scroll"><table><thead><tr><th>Payment batch (draft)</th><th>What</th><th class="num">Amount</th><th>Status</th></tr></thead><tbody>'
          + brows + f'<tr class="bh-total"><td>Total</td><td></td><td class="num">{mb("b.batch.total", pb["total"])}</td><td></td></tr>'
          + "".join(f'<tr><td>{E(h["payee"].replace(" (fictional)", ""))}</td><td>held: {q("money/out/payment-batch-2026-12.json", h["code"], "code")} '
                    f'(a quote over the limit for work not yet done; nothing scheduled or paid; held on that owner\'s ledger as the agreement allows; {E(pm)} has a draft asking the owner)</td><td class="num">{mb("b.batch." + h["invoice"], h["amount"])}</td>'
                    '<td class="muted">not in the batch</td></tr>' for h in held)
          + '</tbody></table></div><!-- /money --></div>')

    rr = "".join(f'<tr><td>{lab}</td><td class="num">{mb(f"b.rec.{k_}.bank", rc[a_]["bank"])}</td><td class="num">{mb(f"b.rec.{k_}.book", rc[a_]["book"])}</td>'
                 f'<td class="num">{mb(f"b.rec.{k_}.liabilities", rc[a_]["liabilities"])}</td><td class="num">{mb(f"b.rec.{k_}.difference", rc[a_]["difference"])}</td></tr>'
                 for lab, a_, k_ in (("Owner funds trust account", "owner_funds", "own"), ("Tenant deposit trust account", "deposits", "dep")))
    s3 = ('<div data-money><h2>Month-end trust check</h2><p class="lead">A summary of the written monthly reconciliation Florida\'s broker rule '
          '(61J2-14.012) requires for each trust account: the bank balance, the brokerage\'s books, and what it owes clients should agree, and any '
          f'difference is explained with the corrective action. {E(ta)} prepares it; {E(gm)} signs and dates it (blank here). "Bank" is the statement '
          'balance at month end; every December payment had cleared. The deposit account shows an unresolved funding shortfall: the part of one '
          'tenant\'s deposit the outgoing manager hasn\'t transferred. The tenant\'s credit stays at the full amount, no other client\'s money covers '
          'it. As of month end, the written demand drafted in November has no answer on file, so the report names the next step for people to '
          'decide: a second demand, and whether to bring in counsel.</p>'
          '<div class="scroll"><table><thead><tr><th>Account, end of December</th><th class="num">Bank</th><th class="num">Books</th>'
          '<th class="num">Owed to clients</th><th class="num">Difference</th></tr></thead><tbody>' + rr + '</tbody></table></div><!-- /money --></div>')

    e = eco
    bench = q("money/inputs/assumptions.json", "NARPM's 2022 Financial Performance Guide, 2021 data")
    s4 = ('<div data-money><h2>What Palmquay earns, and what the workflow is worth</h2><p class="lead">The question an owner of a management company '
          'asks first. Facts below come from the sample records; the numbers marked "assumption" are starting points to replace with your own.</p>'
          '<ul class="plain">'
          f'<li><b>Earned in December</b> (management fees from the two homes with tenants): {mb("b.eco.december_fees", e["december_fees"])}.</li>'
          f'<li><b>A full-occupancy scenario:</b> if all {mb("b.eco.doors", len(acc), False)} doors are rented at the rent to plan on and every rent is collected, '
          f'{mb("b.eco.monthly_fees_all_rented", e["monthly_fees_all_rented"])} a month in management fees alone, about {mb("b.eco.revenue_per_door_month", e["revenue_per_door_month"])} '
          f'per door. For context only, not a like-for-like comparison: an industry survey ({bench}) reported about {mb("b.bench.rpu", asm["benchmark"]["revenue_per_unit_month"] * 100)} '
          f'of revenue per occupied home a month from all fees among its participants, and an adjusted average profit margin of about '
          f'{mb("b.bench.margin", asm["benchmark"]["profit_margin_pct"], False)}% after normalizing owner pay. It is historical, and not a Sarasota figure.</li>'
          f'<li><b>Possible leasing fees:</b> placing tenants in the {mb("b.eco.vacant", sum(1 for a in acc.values() if a["lease"] is None), False)} vacant homes earns '
          f'{mb("b.eco.leasing_fees_vacant", e["leasing_fees_vacant"])} once, when each lease is signed ({mb("b.rule.leasing_pct", fs["leasing_fee_pct_of_first_month"], False)}% of each first month\'s rent).</li>'
          f'<li><b>A slow day costs both sides:</b> every day those homes sit unrented, owners miss {mb("b.eco.vacant_rent_per_day", e["vacant_rent_per_day"])} in rent and '
          f'Palmquay {mb("b.eco.vacant_fee_per_day", e["vacant_fee_per_day"])} in fees (a {mb("b.rule.days_month", fs["days_in_month_convention"], False)}-day month). '
          f'If problems surface on day one and each home\'s rent starts {mb("b.as.days", asm["days_sooner"], False)} days earlier (assumption), and the rent is collected, '
          f'owners get {mb("b.eco.rent_sooner", e["rent_sooner"])} of additional gross rent and Palmquay {mb("b.eco.fees_sooner", e["fees_sooner"])} of additional fees.</li>'
          f'<li><b>Staff time:</b> {mb("b.as.min_hand", asm["minutes_per_owner_by_hand"], False)} minutes per new owner by hand vs. '
          f'{mb("b.as.min_sys", asm["minutes_per_owner_with_system"], False)} reviewing the AI\'s drafts (assumptions), at {mb("b.as.cost_hour", asm["coordinator_cost_per_hour"] * 100)} '
          f'an hour for a coordinator, pay plus taxes and benefits (assumption): {mb("b.eco.staff_saved_per_owner", e["staff_saved_per_owner"])} per owner, '
          f'{mb("b.eco.staff_saved_all", e["staff_saved_all"])} for these owners. That is time freed for more doors or other work; it becomes cash saved only if paid hours actually go down.</li>'
          '</ul><!-- /money --></div>')
    return ('<h2>The business side</h2><p class="lead">Paperwork is the means; the money is the point. Four views: whether to take a home, '
            'where a month\'s money goes and who gets paid, the trust check at month end, and what it all means for the firm.</p>'
            + s1 + s2 + s3 + s4)


def m_usd_tag(l):
    """A batch line without an invoice: a fee or a payout, tagged by its statement key."""
    o = l["payee"].split("(")[-1].rstrip(")") if l["payee"].startswith("owner payout") else l["what"].split("(")[-1].rstrip(")")
    k_ = "payout" if l["payee"].startswith("owner payout") else "fee"
    return mb(f"b.st.{o}.{k_}", l["amount"])


def owners_tab():
    if not OW:
        return '<h2>New owners</h2><p class="lead">Not run yet.</p>'
    R_ = O_RULES
    st = {s: OW[s]["intake"]["status"] for s in OW}
    issues = [(i, s) for s in OW for i in OW[s]["intake"]["issues"]]
    deadline = str(dt.date.fromisoformat(R_["demo_date"]) + dt.timedelta(days=R_["chase_deadline_days"]))
    drafts_fu = [d for o in OW.values() for d in o["drafts"] if d.endswith("-follow-up.md")]
    drafts_og = [d for o in OW.values() for d in o["drafts"] if d.endswith("-outgoing-manager.md")]
    drafts_tl = [d for o in OW.values() for d in o["drafts"] if d.endswith("-tenant-letter.md")]
    occ = {s: o["takeover"] for s, o in OW.items() if o["takeover"]}
    blank = 0
    for o in OW.values():
        for r_ in table_rows(read(*o["sheet"].split("/")), "Gate"):
            blank += not r_.get("Signed by", "").strip() and not r_.get("Date", "").strip()
    wait = o_waiting()
    gn = {g: {x: sum(OW[s]["intake"]["gates"][g] == x for s in OW) for x in ("ready", "hold", "blocked")} for g in O_GATES}

    lead = ('<h2>New owners: bringing on a homeowner\'s rental</h2><p class="lead">Palmquay\'s residential team also manages single-family homes, '
            'condos, and townhomes for individual owners. When an owner signs on, Palmquay can\'t collect rent or pay the owner until it knows who '
            'owns the home, who signed, where the owner\'s money goes, how the home is insured, and what any tenant already paid. Florida adds rules '
            f'for tenants\' deposits, and federal rules add a lead-paint form for older homes. Here {k("o.total", len(OW))} sample owners in Sarasota '
            f'and Manatee counties come in as of the demo date {R_["demo_date"]}. The AI reads each packet and the county record a coordinator saved, '
            'says what\'s missing or doesn\'t match, and drafts the emails and a setup sheet. People sign every gate and send every email. '
            'Research behind this tab: Florida\'s deposit statute (read directly), federal tax and lead-paint guidance, and property management '
            'software vendors\' published onboarding steps (methods only; no survey numbers are used).</p>')
    bar = ('<div class="qbar six" data-audit>'
           f'<div><span class="lab">New owners</span> {k("o.total", len(OW))}</div>'
           f'<div><span class="lab">Nothing blocking: ready for sign-off</span> {k("o.READY", sum(v == "READY" for v in st.values()))}</div>'
           f'<div><span class="lab">On hold for an outside approval</span> {k("o.HOLD", sum(v == "HOLD" for v in st.values()))}</div>'
           f'<div><span class="lab">Blocked</span> {k("o.BLOCKED", sum(v == "BLOCKED" for v in st.values()))}</div>'
           f'<div><span class="lab">Problems found</span> {k("o.problems", len(issues))}</div>'
           f'<div><span class="lab">Drafts waiting to be sent</span> {k("o.drafts", len(drafts_fu) + len(drafts_og) + len(drafts_tl))}</div></div>')

    G_TEXT = {
        "accepted": ("The signed agreement, who owns the home and who may sign for it, every owner's signature, and the insurance: a landlord policy "
                     f"with at least {k('o.rule.min_liability', R_['insurance']['min_liability'], True)} liability naming Palmquay as additional insured.",
                     "Palmquay acts for the owner, so it first confirms who owns the home and that everyone who owns it signed (or authorized someone in "
                     "writing). A county record is a cross-check, not proof of title: after a recent sale the broker reviews the deed or closing papers. "
                     "A homeowner policy may not cover a rented home, and only the agent can confirm coverage.",
                     "Compares names across the agreement, the county record, and the signature page; reads the insurance page; quotes each mismatch."),
        "money": ("The owner's tax documents, the bank account for owner payouts, and any tenant's deposit. The owner reserve "
                  f"({k('o.rule.reserve', R_['owner_reserve'], True)} in these sample agreements) is owner money for repairs, kept apart from tenant deposits.",
                  "Rent Palmquay collects is the owner's money, held in a trust account that Florida's real estate rules make the broker answer for. "
                  "A payment to the wrong account, or the wrong tax treatment, is hard to undo.",
                  "Checks the bank account is in the owner's name and a W-9 is in the packet; sends a foreign owner's tax question to the Controller; "
                  "records a transferred deposit as owed, received, and the difference. Never picks a tax form."),
        "leasing": (f"The association's leasing rules, the lead-paint form for a home built before {k('o.rule.lead_year', R_['lead_year'], year=True)}, keys, "
                    "and the tenant already living there.",
                    "A condo association may approve each tenant first; federal rules require the lead-paint disclosure package (the owner's part, "
                    "any records, the EPA pamphlet, the lease's warning) before a tenant signs; a tenant who's already there keeps the lease and the "
                    "deposit. For a home with a tenant, ready means the packet review is done; the Property Manager signs only after the "
                    "outside takeover review (ledger, paid-through date, arrears, notices, repairs). The walk-through, repairs, utilities, rent "
                    "pricing, and marketing are tracked elsewhere.",
                    "Reads the association's rules and the county record's year built; compares the lease deposit with what came over."),
        "entered": ("The setup sheet: every field with the record it came from, the bank shown as the last 4 digits only.",
                    "Someone types the owner and the home into the management software (for example AppFolio or Buildium; the demo doesn't connect to "
                    "any). A restricted draft record can be made earlier, with each function turned on as its gate clears, so a wrong account or "
                    "owner name isn't copied into live use.",
                    "Drafts the sheet and writes what it found for each gate. It never signs and never enters anything."),
    }
    cards = []
    for i_, g in enumerate(["accepted", "money", "leasing", "entered"], 1):
        chk, why, ai = G_TEXT[g]
        cnt = (f'{k(f"o.gate.{g}.ready", gn[g]["ready"])} ready for sign-off · {k(f"o.gate.{g}.hold", gn[g]["hold"])} on hold · '
               f'{k(f"o.gate.{g}.blocked", gn[g]["blocked"])} blocked') if g in gn else "Drafted for every owner; none entered yet"
        cards.append(f'<div class="stage"><div class="sname"><span class="snum">{i_}</span> {E(o_gate[g]["name"])}</div><div class="wait">{cnt}</div>'
                     f'<div class="slab">What\'s checked</div><div>{chk}</div><div class="slab">Why a real office does it</div><div>{E(why)}</div>'
                     f'<div class="slab">The AI</div><div>{E(ai)}</div><div class="slab">Signs</div><div>{E(o_who(o_gate[g]["role"]))}</div>'
                     f'<div class="slab">The sign-off allows</div><div>{E(o_gate[g]["allows"])}</div></div>')
    strip = ('<h2>How Palmquay brings on an owner: four gates</h2><p class="lead">Not one "onboarded" checkbox: each gate has its own person, '
             'and a problem blocks only the gate it belongs to (a missing W-9 holds owner payouts, not the walk-through). The AI says what it found '
             'for each gate; the person named signs.</p><div class="stages four">' + "".join(cards) + "</div>")

    rows = []
    for s, o in OW.items():
        it = o["intake"]
        found = "<br>".join(f'{o_code(i["code"])} {o_meaning(i["code"])} <span class="muted">({E(R_["conditions"][i["condition"]].lower())})</span>'
                            for i in it["issues"]) or "Nothing found"
        if it["status"] == "READY":
            nxt = "Each gate's person reviews and signs; then the coordinator enters the setup sheet"
        else:
            nxt = f"{E(o_by('Owner Onboarding Coordinator'))} reviews and sends the follow-up; reply due {deadline}"
            if any(i["condition"] == "professional" for i in it["issues"]):
                nxt += f"; {E(o_by('Controller'))} decides the tax treatment with the owner's own tax adviser"
            if it["status"] == "HOLD":
                nxt = (f"Nothing missing. {E(o_by('Property Manager'))} sends each applicant to the association before move-in; "
                       f"the follow-up asks for the association manager's contact (draft, reply due {deadline})")
        rows.append(f'<tr data-owner-row="{s}" data-status="{it["status"]}"><td>{E(o_name(o))}</td><td>{E(o_home(o))}</td>'
                    f'<td>{chip(it["status"])}</td><td>{found}</td><td>{nxt}</td></tr>')
    owners_t = ('<h2>The owners</h2><p class="lead">Status as of the demo date, from each owner\'s intake record. READY means the AI found nothing '
                'blocking; a person still signs every gate.</p><div class="scroll"><table data-audit><thead><tr><th>Owner</th><th>Home</th><th>Status</th>'
                '<th>What the AI found</th><th>Next</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")

    mrows = []
    for s, o in OW.items():
        cells = []
        for g in O_GATES:
            state = o["intake"]["gates"][g]
            hit = [i["code"] for i in o["intake"]["issues"] if g in i["gates"]]
            first = o_team.get(o_gate[g]["role"], "").split()[0]
            note = (' <span class="muted">packet review done; the outside takeover review comes first</span>'
                    if g == "leasing" and o["takeover"] and state == "ready" else "")
            cells.append("<td>" + (o_chip("ready", f"Ready for {first}") + note if state == "ready" else
                                   o_chip(state, "On hold" if state == "hold" else "Blocked") + " " + " ".join(o_code(c) for c in hit)) + "</td>")
        mrows.append(f"<tr><td>{E(o_name(o))}</td>{''.join(cells)}<td class=\"muted\">After the three sign-offs</td></tr>")
    foot = "".join(f'<td>{k(f"o.gate.{g}.ready", gn[g]["ready"])} ready · {k(f"o.gate.{g}.hold", gn[g]["hold"])} on hold · '
                   f'{k(f"o.gate.{g}.blocked", gn[g]["blocked"])} blocked</td>' for g in O_GATES)
    matrix = ('<h2>Sign-offs by gate</h2><p class="lead">Every sign-off on every setup sheet is blank '
              f'({k("o.blank", blank)} in all): the AI only says what it found. The names are who signs that gate.</p>'
              '<div class="scroll"><table data-audit><thead><tr><th>Owner</th>' + "".join(f"<th>{E(o_gate[g]['name'])}<div class=\"muted\">"
              f"{E(o_who(o_gate[g]['role']))}</div></th>" for g in O_GATES + ["entered"]) + "</tr></thead><tbody>" + "".join(mrows)
              + f'<tr class="bh-total"><td>Totals</td>{foot}<td></td></tr></tbody></table></div>')

    by_code = {}
    for i, s in issues:
        by_code.setdefault(i["code"], []).append(s)
    crow = "".join(f'<tr><td>{o_code(c)}</td><td>{o_meaning(c)}</td><td>{E(R_["conditions"][R_["issue_codes"][c]["condition"]])}</td>'
                   f'<td>{E(", ".join(o_gate[g]["name"] for g in R_["issue_codes"][c]["gates"]))}</td>'
                   f'<td>{E(", ".join(o_name(OW[s]) for s in ss))}</td><td>{E(o_by(R_["issue_codes"][c]["fix"]))}</td>'
                   f'<td class="num">{k("o.ic." + c, len(ss))}</td></tr>'
                   for c, ss in sorted(by_code.items()))
    kinds = "".join(f'<div><span class="lab">{E(lab)}</span> {k("o.cond." + c, sum(i["condition"] == c for i, _ in issues))}</div>'
                    for c, lab in R_["conditions"].items())
    problems = ('<h2>Problems found, by cause</h2><p class="lead">Each was planted in the sample packets on purpose and written into a locked answer key '
                'before the AI ran. The AI says which kind each one is, because each kind has a different fix: chase the owner, ask a professional, '
                'or wait on an outside approval. Approval isn\'t a kind of problem: it\'s an outcome only a person records, either resolved (the '
                'problem is gone) or an exception approved (work goes ahead while the problem stays open). None are recorded in this sample run.</p>'
                f'<div class="qbar" data-audit>{kinds}</div>'
                '<div class="scroll"><table data-audit><thead><tr><th>Code</th><th>What it means</th><th>Kind</th><th>Blocks</th><th>Owner</th>'
                '<th>Who resolves it</th><th class="num">Count</th></tr></thead><tbody>' + crow + "</tbody></table></div>")

    trows = []
    for s, tk in occ.items():
        if tk["result"] == "MATCH":
            send_by = table_fields(read(*tk["tenant_letter"].split("/"))).get("Send by", "")
            what = (f'Matches. A management-change letter is drafted for {E(o_by("Property Manager"))}, with two clocks: who receives notices '
                    f'for the landlord, how to pay rent, and how to ask for repairs, by {send_by} when management starts; and where the deposit is '
                    f'held, due {tk["letter_due"]}, {k("o.rule.letter_days", R_["tenant_letter_days"])} days after the deposit moved '
                    f'({q("company/owner-rules.json", "Fla. Stat. 83.49(2)")} where it applies; counsel decides, and Palmquay sends it either way). '
                    f'Not ready to send until counsel\'s {q("company/owner-rules.json", "Fla. Stat. 83.49(2)(d)")} wording is in.')
        else:
            what = (f'{o_code(tk["result"])} Both amounts are recorded now: {k(f"o.dep.{s}.got", tk["transferred"], True)} received and '
                    f'{k(f"o.dep.{s}.diff", tk["difference"], True)} open. An email is drafted for {E(o_by("Trust Accountant"))} to the outgoing manager: '
                    f'a written receipt for the amount received only, and a request for the full tenant accounting, any adjustments the tenant '
                    f'authorized, and the rest if it\'s owed '
                    f'({q("company/owner-rules.json", "Fla. Stat. 83.49(7)")}). The deposit isn\'t marked reconciled, and the tenant letter waits.')
        trows.append(f'<tr><td>{E(o_name(OW[s]))}</td><td>{E(tk["tenant"])}</td><td class="num">{k(f"o.dep.{s}.lease", tk["lease_deposit"], True)}</td>'
                     f'<td class="num">{k(f"o.dep.{s}.got", tk["transferred"], True)}</td>'
                     f'<td class="num">{k(f"o.dep.{s}.diff", tk["difference"], True)}</td><td>{what}</td></tr>')
    tenants = ('<h2>Tenants already living there</h2><p class="lead">'
               f'{k("o.occupied", len(occ))} of the homes come with a tenant. Florida law says that when the rental agent changes, the tenant\'s '
               'deposit moves to the new agent "with an accurate accounting showing the amounts to be credited to each tenant account" '
               f'({q("company/owner-rules.json", "Fla. Stat. 83.49(7)")}). So the AI compares the lease with what came over, and the Trust Accountant '
               'confirms what the bank received. A real takeover also has a person review the lease\'s amendments, the tenant ledger, the paid-through '
               'date, arrears, notices, and open repairs; these sample packets carry only the lease and the transfer statement.</p><div class="scroll"><table data-audit><thead><tr><th>Owner</th><th>Tenant</th><th class="num">Deposit '
               'per the lease</th><th class="num">Came over</th><th class="num">Difference</th><th>What happens</th></tr></thead><tbody>'
               + "".join(trows) + "</tbody></table></div>")

    WHAT = {"Owner Onboarding Coordinator": (f"Review and send {k('o.followups', len(drafts_fu))} follow-up emails to owners; then enter each "
                                             "setup sheet after its three sign-offs"),
            "Broker of Record": "Sign Management accepted for each owner where nothing blocks it",
            "Trust Accountant": (f"Send {k('o.outgoing', len(drafts_og))} email to an outgoing manager about a short deposit; confirm each owner's "
                                 "bank account by calling a number Palmquay already had, before releasing payouts; sign Accounting approved where nothing blocks it"),
            "Property Manager": (f"Send {k('o.letters', len(drafts_tl))} letter to a tenant; sign Leasing-ready where nothing blocks it; "
                                 "send each applicant for the condo on hold to its association"),
            "Controller": "Decide a foreign owner's tax treatment with the owner's own tax adviser"}
    wrows = "".join(f'<tr><td>{E(o_team[r])}</td><td>{E(r)}</td><td class="num">{k("o.wait." + o_slug(r), len(wait.get(r, [])))}</td>'
                    f'<td>{WHAT[r]}</td></tr>' for r in o_team)
    waiting_t = ('<h2>Waiting on the new-owner team</h2><p class="lead">Everything the AI stopped for: each unsent draft (its sender), each gate '
                 'that is ready or on hold (its person), and each question that needs a professional. The count for each gate is in the table above.</p>'
                 '<div class="scroll"><table data-audit><thead><tr><th>Person</th><th>Role</th><th class="num">Waiting</th><th>What</th></tr></thead><tbody>'
                 + wrows + f'<tr class="bh-total"><td>Total</td><td></td><td class="num">{k("o.wait.total", sum(len(v) for v in wait.values()))}</td><td></td></tr>'
                 "</tbody></table></div>")

    open_ = ('<h2>Where it stands today</h2><ul class="plain">'
             f'<li>Owner payouts are held for every owner until {E(o_by("Trust Accountant"))} confirms each account by calling the owner at a '
             'number Palmquay already had or confirmed separately (not only the one in the packet, which could be changed along with the bank details).</li>'
             f'<li>Nothing is entered in the software yet: the {k("o.blank", blank)} sign-offs are blank.</li>'
             '<li>One tenant\'s deposit is recorded as received and open; it isn\'t marked reconciled until the outgoing manager answers.</li>'
             f'<li>Every email is a draft for a named person; each follow-up asks for a reply within {k("o.rule.deadline_days", R_["chase_deadline_days"])} '
             'days, which is Palmquay\'s policy (legal deadlines keep their own clock).</li>'
             f'<li>Not on this tab: {E(R_["not_on_this_tab"])}</li>'
             '</ul><h2>What the AI does, and doesn\'t</h2><ul class="plain">'
             '<li><b>Does:</b> reads each packet and the county record a coordinator saved; lists what\'s there and what isn\'t; compares names, '
             'dollars, and dates across documents and quotes each one; drafts the follow-ups, the tenant letter, and the setup sheet.</li>'
             '<li><b>Doesn\'t:</b> sign, send, move money, enter anything in any software, look anything up on its own, choose a tax form, or call a '
             'title, a bank account, coverage, or a deposit "verified." A missing document is "not found in the packet," never "doesn\'t exist." Rules that rest on law quote it; the rest is Palmquay\'s sample policy in '
             '<code>company/owner-rules.json</code>. A real office has its broker, counsel, and CPA confirm them.</li></ul>')

    ev_ = []
    for s, o in OW.items():
        files_ = o["records"] + [f"owners/{s}/intake.json"] + ([f"owners/{s}/takeover.json"] if o["takeover"] else []) + o["drafts"] + [o["sheet"]]
        ev_.append(details(f"{E(o_name(o))}: {E(o_home(o))} ({chip(o['intake']['status'])})",
                           "".join(f"<h4><code>{E(f)}</code></h4>{pre(f)}" for f in files_)))
    lines_ = read("audit", "owners-log.csv").rstrip("\n").split("\n") if os.path.exists(path("audit", "owners-log.csv")) else []
    links_ = read("audit", "owners-log.chain.txt").split() if os.path.exists(path("audit", "owners-log.chain.txt")) else []
    h_, good = hashlib.sha256("timestamp,actor,owner,action,detail,result".encode()).hexdigest(), 0
    for i_, line in enumerate(lines_[1:]):
        h_ = hashlib.sha256((h_ + "\n" + line).encode("utf-8")).hexdigest()
        good += i_ < len(links_) and links_[i_] == h_
    lrows = "".join(f'<tr><td class="nowrap">{E(r_["timestamp"])}</td><td>{E(r_["actor"])}</td><td>{E(r_["owner"])}</td><td>{E(r_["action"])}</td>'
                    f'<td>{E(r_["result"])}</td></tr>' for r_ in csv.DictReader(io.StringIO("\n".join(lines_))))
    nrows = len(lines_) - 1
    log_ = ('<h2>The new-owner log</h2><p class="lead">Its own append-only log, <code>audit/owners-log.csv</code>: '
            f'{k("o.rows", nrows)} rows, one per action; the hash chain {"verifies" if good == nrows == len(links_) else "DOES NOT verify"}. '
            'Kept apart from the four logs the Audit log tab replays.</p>'
            '<div class="scroll"><table class="log"><thead><tr><th>Time</th><th>Actor</th><th>Owner</th><th>Action</th><th>Result</th></tr></thead>'
            f"<tbody>{lrows}</tbody></table></div>")
    return (lead + bar + strip + owners_t + matrix + waiting_t + tenants + problems + open_
            + money_sections() + "<h2>The records behind each owner</h2>" + "".join(ev_) + log_)


def checks():
    rows = []
    what = {"p1": "The fictional company, its rules, the vendors' planted problems, and the locked answer key",
            "p2": "Onboarding: intake, follow-up drafts, approval packets, the checker, the audit log",
            "p3a": "Buying: all seven steps against their locked answer key, the procurement log, the checker",
            "p3c": "Controls from the real packet against their locked answer key (its check of the older phases runs separately)",
            "p3d": "Real-world exceptions (a change during sign-off, a shipping credit) against their locked answer key (its check of the older phases runs separately)"}
    for c, v in CHECKS.items():
        res = (f'{k(f"c.{c}.pass", v["pass"])} of {k(f"c.{c}.total", v["total"])} ' + chip("PASS" if v["pass"] == v["total"] and v["rc"] == 0 else "FAIL",
               "PASS" if v["pass"] == v["total"] and v["rc"] == 0 else "FAIL")) if v["pass"] is not None else chip("FAIL", "no result")
        rows.append(f'<tr><td>{ident(v["label"], True)}</td><td>{E(what[c])}</td><td>{res}</td></tr>')
    after = {"phase3b": ("Phase 3b", "This page, the diagram, the video script, and the explainer. It rebuilds this page to test it, so it runs after the build"),
             "phase3e": ("Phase 3e", "The AI's reading of the certificate PDFs, checked against a standard PDF tool"),
             "orgchart": ("Org chart", "The department hub on the Overview and the sample-records wording on this page"),
             "phase3f": ("Phase 3f", "The By hand vs. system tab: every count recounted from the raw records, every minute labeled as an assumption, "
                                     "and one check count everywhere"),
             "phase3g": ("Phase 3g", "The New owners tab: every owner recounted from the raw packets against a locked answer key, the drafts, "
                                     "the setup sheets, the owners log, and every number on that tab"),
             "phase3h": ("Phase 3h", "The business side of the New owners tab: the acceptance review, the month's statements and payment batch, "
                                     "the trust reconciliation, and the firm's numbers, recounted to the cent from the inputs"),
             "phase4a": ("Phase 4a", "The Project tab: the charter, the schedule against its baseline, the RAID log, and the five gates, each recounted "
                                     "from the raw records against a locked answer key, plus the Start here by role links"),
             "phase4b": ("Phase 4b", "The Pipeline tab: the owner CRM's database, the two-way spreadsheet sync, the data-quality flags, the funnel, and the "
                                     "HubSpot-ready export, each recounted from the inputs against a locked answer key"),
             "phase4c": ("Phase 4c", "The Calls tab: every call card word for word as OK'd, each lead's lines filled by written rules, the practice call "
                                     "rendered from the cards, and the live fill pressed in a headless browser"),
             "phase4d": ("Phase 4d", "The Finances tab: the owner team's bills, income, runway, break-even doors, and the project budget line, recounted "
                                     "from the inputs and the records against a locked answer key"),
             "phase4e": ("Phase 4e", "The Customer success, Sign-offs, Documents, and Marketing tabs: health colors, every sign-off line, each arriving document's type and changes, and the public one-pager screened for private fields, recounted from the records against a locked answer key"),
             "phase4f": ("Phase 4f", "The Contacts tab: every person, company, and touch recounted from the three files against a locked answer key, the "
                                     "filters, touches, own field, and CSV download pressed in a headless browser, and a rebuild from a two-person set"),
             "phase4g": ("Phase 4g", "The Outreach tab: every lead's heat after each try, the next step and its due date by written rule, the email "
                                     "campaign's sends and stops, and the funnel, recounted from the try log and the CRM against a locked answer key"),
             "phase4h": ("Phase 4h", "The Hiring tab: requisition intake, interview times from the calendars, kits and debriefs, offers and their approvals, and "
                                     "new-hire paperwork, recounted from the hiring log against a locked answer key, with nothing ranked, scored, or decided by the assistant"),
             "gates": ("Gates tab", "The One email, every gate tab: every campaign draft through the gates, recounted from the raw records against a locked answer key, the flags, the inbox sort, the lessons, three planted problems in a throwaway copy, the parts index, and the buttons pressed in a headless browser"),
             "phase3i": ("Phase 3i", "The Approve and watch it land tab: every value recounted from the raw records, each problem's fingerprint "
                                     "worked out its own way, and the buttons pressed in a headless browser")}
    for f, n in SUITE_AFTER:
        name = f[len("check_"):-3]
        label, what_ = after.get(name, (name, "A check script listed in tests/suite.json"))
        rows.append(f'<tr><td>{ident(label, True) if re.search(r"\d", label) else E(label)}</td><td>{E(what_)}</td><td>{k("c.suite." + name, n)} checks, run after the build and on every push</td></tr>')
    t = ('<h2>Acceptance checks</h2><p class="lead">Each check was written before the work it tests, recomputes '
         'every result its own way, and prints what it counted. A check that can\'t fail proves nothing, so each check script also has a self-test that plants '
         f'breaks in a throwaway copy. The suite has {k("c.suite", sum(SUITE.values()))} checks, and every one runs on each push. The first rows were re-run '
         'when this page was built; the rest test this page itself or the PDFs, so they run after it.</p>'
         '<table data-audit><thead><tr><th>Phase</th><th>What it checks</th><th>Result</th></tr></thead><tbody>'
         + "".join(rows) + "</tbody></table>")
    t += "".join(details(f'{E(v["label"])}: every line it printed ({v["secs"]} s)', "<pre>" + E("\n".join(v["lines"])) + "</pre>") for v in CHECKS.values())
    cmds = "\n".join(f"python -I -X utf8 {x}" + (f"\npython -I -X utf8 {x} --selftest" if "--selftest" in read(*x.split("/")) else "")
                     for x in [v["file"] for v in CHECKS.values()] + [f"tests/{f}" for f, _ in SUITE_AFTER])
    t += details("Run them yourself (self-tests take longer)", f"<pre>{E(cmds)}</pre>")
    rr = []
    for lg, r in reviews:
        rel = {"onb": "audit/audit-log.csv", "proc": "audit/procurement-log.csv", "ctl": "audit/controls-log.csv", "exc": "audit/exceptions-log.csv"}[lg]
        rr.append(f'<tr><td>{E(r["timestamp"].replace("T", " "))}</td><td>{" ".join(ident(x) if re.search(r"\d", x) else E(x) for x in r["vendor"].split(" "))}</td><td>{q(rel, r["detail"])}</td><td>{q(rel, r["result"])}</td></tr>')
    t += ('<h2>The checker: a second AI, set up to only read</h2><p class="lead">It reviews the first AI\'s work blind, against the rules. Its definition gives it read and search tools only. In the Phase 1-3a reviews that limit was an instruction, not enforced; the Phase 3c review ran as a separate agent with no write tools. Each review records how it ran. The first buying review also found one real gap: a rule\'s wording didn\'t cover a substitute\'s order date (the answers were right); the rule was clarified and the second review ran on the same files. Each review '
          'mixed in a copy with a planted mistake to prove it was really reading. '
          f'Reviews logged: {k("a.reviews", len(reviews))}.</p>'
          '<table data-audit><thead><tr><th>When</th><th>Subject</th><th>What it reviewed</th><th>Result</th></tr></thead><tbody>' + "".join(rr) + "</tbody></table>")
    t += ('<h2>Guardrails, counted</h2><table data-audit><tbody>'
          f'<tr><td>Log rows where the AI sent, signed, approved, ordered, or paid</td><td class="num">{k("g.ai_people", ai_people)}</td></tr>'
          f'<tr><td>Drafts written and marked not sent (a person sends)</td><td class="num">{k("g.drafts", len(unsent))}</td></tr>'
          f'<tr><td>Packet sign-off lines left blank for a person</td><td class="num">{k("g.blank", blank_signoffs)}</td></tr>'
          f'<tr><td>Approval lines left blank on the purchase request and change request</td><td class="num">{k("g.blank_lines", len(blank_lines))}</td></tr>'
          '</tbody></table>')
    return t


# ------------------------------------------------------------- by hand vs. with the system (Phase 3f, 11/9) -------------------------------------------------------------
# The same work counted two ways (asked for 11/9: "how many more emails, touchpoints, time... if they didn't have it"). The counts come from
# the records by the rule written in each step; tests/check_phase3f.py recounts each one from the raw records. The minutes are assumptions
# from dashboard/by-hand.json (one value per kind of touch, the same on both sides), never a measurement; a viewer can change them.
BH = jread("dashboard", "by-hand.json")
BH_TYPES = [t["id"] for t in BH["types"]]
BH_MIN = {t["id"]: t["minutes"] for t in BH["types"]}
BH_WORDS = {"write": ("email written", "emails written"), "review": ("draft reviewed and sent", "drafts reviewed and sent"),
            "check": ("check by eye", "checks by eye"), "lookup": ("lookup", "lookups"), "typed": ("field typed again", "fields typed again"),
            "form": ("packet or form", "packets or forms"), "flag": ("flag read", "flags read"), "task": ("supplier task", "supplier tasks"),
            "sign": ("sign-off", "sign-offs")}
# (id, half, skill, step, industry term, what the work is). Plain sentences only: every number on this tab is a tagged count.
BH_STEPS = [
    ("intake", "Onboarding", "/intake", "Check each contractor's paperwork against the policy", "Vendor compliance review",
     "Required documents, insurance amounts and end dates, license dates, and the legal name on every page."),
    ("certs", "Onboarding", "/certs", "Check each typed insurance record against its PDF", "Document verification",
     "Every field on each certificate, compared with what someone keyed into the record. A person fixes what differs, either way."),
    ("screen", "Onboarding", "/screen", "Screen for conflicts of interest and exclusions", "Vendor due diligence, debarment screening",
     "Read each conflict-of-interest disclosure, then search the exclusion list (companies and people that can't be hired or paid) once for each name in the papers and each approved supplier."),
    ("chase", "Onboarding", "/chase", "Follow up with blocked or held contractors", "Exception follow-up",
     "One email each: what's missing, why it's required, and the deadline."),
    ("route", "Onboarding", "/route", "Build approval packets and route them", "Approval routing",
     "Copy the job and the approvers into a packet; each approver signs in order."),
    ("revise", "Onboarding", "/revise", "Restart sign-off after a requested change", "Contract revision, re-approval",
     "See who already signed, build a new version with the change marked, and route it from the first approver again."),
    ("scope", "Buying", "/scope", "Check the request's measurements", "Requirements gathering",
     "Every wall length present, and whether the requested bed fits the room."),
    ("ask", "Buying", "", "Ask suppliers for quotes", "Request for quote",
     "One request per quote on file. The system doesn't draft these yet, so a person writes them either way."),
    ("source", "Buying", "/source", "Check lead times against the install date", "Lead-time check",
     "Look up each item's lead time and work out when it would arrive."),
    ("quote", "Buying", "/quote", "Compare quotes and draft the purchase request", "Quote comparison, purchase requisition",
     "Recompute every line and subtotal, read the notes for extra charges, and check each quote's valid-until date; then draft the purchase request, which the Facilities Manager approves."),
    ("approve", "Buying", "/approve", "Check each product against the design plan", "Specification review",
     "Width and depth on every line, plus finish and fabric where the plan names one."),
    ("request", "Controls", "/request", "Fill in the approval request", "Purchase requisition with funding",
     "In-spec prices from every approved catalog for each line big enough to need competing prices, the procurement type, the funds, and the certification."),
    ("change", "Buying", "/change", "Price the backorder substitute", "Change order",
     "The new total, the gap to the budget, and the new delivery date; then a change request and its approval."),
    ("deliver", "Buying", "/deliver", "Check deliveries against the order", "Expediting, exception management",
     "Each item's tracking: its arrival against the install date and its address against the order. A task per problem, and an update to the requester."),
    ("credit", "Buying", "/credit", "Ask for a shipping credit on a late item", "Vendor concession",
     "Each item's arrival against the date the order promised, the credit math, and a polite request."),
    ("match", "Buying", "/match", "Match invoices to the order and the receipt", "Three-way match",
     "Price and quantity against the order, quantity against what arrived, and the freight. Finance decides each invoice."),
    ("closeout", "Controls", "/closeout", "Close out the order", "Contract close-out",
     "The running totals, and a supplier's notice that everything was delivered, checked against the receipt line by line; a reply when it's wrong; the completion certificate's signatures."),
]


def bh_counts():
    """The builder's count of each step's touches, from the system's own records (the check recounts from the raw records its own way)."""
    H = {s[0]: {} for s in BH_STEPS}
    S = {s[0]: {} for s in BH_STEPS}

    def add(side, st, t, n):
        if n:
            side[st][t] = side[st].get(t, 0) + n

    def both(st, t, n):
        add(H, st, t, n)
        add(S, st, t, n)

    def typed_on(rel, s, export_text=""):
        """Fields on a packet whose value already exists in the vendor's work request or vendor record, the change copied from the
        e-signature export, and role, name, email for each signer. Returns (typed fields, signers)."""
        src = {r.get("Value") for f in (("vendors", s, "documents", "request.md"), ("vendors", s, "vendor.md")) for r in table_rows(read(*f), "Field")}
        t = read(*rel.split("/"))
        head = sum(1 for r in table_rows(t, "Field") if r.get("Value") and r["Value"] in src)
        changed = sum(1 for r in table_rows(t, "What") if r.get("Version 2") and r["Version 2"] in export_text)
        signers = [r for r in table_rows(t.split("## Sign-offs", 1)[1], "#") if r.get("#", "").isdigit()] if "## Sign-offs" in t else []
        return head + changed + 3 * len(signers), len(signers)

    add(H, "intake", "check", sum(len(V[s]["intake"]["evidence"]) for s in slugs))
    add(S, "intake", "flag", len(onb_codes))
    cks = [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob(path("vendors", "*", "documents", "coi-check.json")))]
    add(H, "certs", "check", sum(len(c["fields_read"]) for c in cks))
    both("certs", "typed", sum(len(c["differences"]) for c in cks))
    add(S, "certs", "flag", sum(len(c["differences"]) for c in cks))
    add(H, "screen", "check", sum(1 for sc in screens.values() for e in sc["evidence"] if not e["check"].startswith("exclusion list")))
    add(H, "screen", "lookup", len({n for sc in screens.values() for n in sc["names_checked"]}) + len(sup_screen["suppliers"]))
    add(S, "screen", "flag", sum(len(sc["codes"]) for sc in screens.values()))
    n_follow = sum(len(V[s]["drafts"]) for s in slugs)
    add(H, "chase", "write", n_follow)
    add(S, "chase", "review", n_follow)
    for s in slugs:
        if V[s]["packet"]:
            ty, sg = typed_on(V[s]["packet"], s)
            add(H, "route", "form", 1)
            add(H, "route", "typed", ty)
            both("route", "sign", sg)
    for s, rv in revisions.items():
        ty, sg = typed_on(rv["packet"], s, read(*rv["sources"][1].split("/")))
        add(H, "revise", "check", len(rv["route"]))
        add(H, "revise", "form", 1)
        add(H, "revise", "typed", ty)
        both("revise", "sign", sg)
    both("ask", "write", len(quotes["quotes"]))
    add(H, "scope", "check", len(brief["_measurements"]) + 1)
    add(S, "scope", "flag", len(per_act["scope"]))
    add(H, "source", "lookup", src["items_checked"])
    add(H, "source", "check", src["items_checked"])
    add(S, "source", "flag", len(per_act["source"]))
    qfiles = sorted(glob.glob(P("quotes", "*.md")))
    add(H, "quote", "check", sum(len(table_rows(open(f, encoding="utf-8").read(), "SKU")) for f in qfiles) + 3 * len(quotes["quotes"]))
    if os.path.exists(P("out", "purchase-request-draft.md")):
        add(H, "quote", "form", 1)
        both("quote", "sign", 1)
    add(S, "quote", "flag", len(per_act["quote"]))
    add(H, "approve", "check", sum(1 for r in table_rows(read("projects", PROJECT, "partner-plan.md"), "Line")
                                   for c in ("Max width (in)", "Max depth (in)", "Finish", "Fabric") if r.get(c, "any").lower() != "any"))
    add(S, "approve", "flag", len(per_act["approve"]))
    crs = glob.glob(P("out", "change-request-*.json"))
    add(H, "change", "check", 3 * len(crs))
    add(H, "change", "form", len(crs))
    both("change", "sign", len(crs))
    add(S, "change", "flag", len(per_act["change"]))
    add(H, "deliver", "lookup", len(tracking))
    add(H, "deliver", "check", 2 * len(tracking))
    both("deliver", "task", len(tasks))
    add(H, "deliver", "write", len(upd_drafts))
    add(S, "deliver", "review", len(upd_drafts))
    add(S, "deliver", "flag", len(per_act["deliver"]))
    add(H, "credit", "check", len(tracking) + len((credit or {}).get("suppliers", {})))
    add(H, "credit", "write", len(credit_drafts))
    add(S, "credit", "review", len(credit_drafts))
    add(H, "match", "lookup", 2 * len(mt["invoices"]))
    add(H, "match", "check", 3 * sum(len(table_rows(read("projects", PROJECT, "invoices", i + ".md"), "SKU")) for i in mt["invoices"]) + len(mt["invoices"]))
    both("match", "sign", len(mt["invoices"]))
    add(S, "match", "flag", len(per_act["match"]))
    if areq:
        add(H, "request", "lookup", len(areq["lines_checked"]) * len({v["supplier"] for v in catalog.values()}))
        add(H, "request", "check", 2)
        add(H, "request", "form", 1)
        both("request", "sign", 1)
        add(S, "request", "flag", len(areq["flags"]))
    if csum:
        claim = csum.get("claim", {})
        totals_ = [x for x in ("original", "approved_changes", "current", "invoiced", "approved_for_payment", "paid", "held", "remaining") if x in csum]
        add(H, "closeout", "check", len(totals_) + sum(1 for r in table_rows(po_text, "SKU") if r["Supplier"] == claim.get("supplier")))
        add(H, "closeout", "form", sum(1 for f in ("contract-summary.md", "completion-certificate.md") if os.path.exists(P("controls", f))))
        add(H, "closeout", "write", len(reply_drafts))
        add(S, "closeout", "review", len(reply_drafts))
        both("closeout", "sign", len(re.findall(r"^Signature: _{3,}", read("projects", PROJECT, "controls", "completion-certificate.md"), re.M)))
        add(S, "closeout", "flag", 1 if claim.get("result") == "CLAIM_CONTRADICTED" else 0)
    return H, S


def rnd(x):
    return int(x + 0.5)  # whole minutes, rounded half up (the page's script does the same)


def byhand():
    H, S = bh_counts()
    tot = {side: {t: sum(d[st].get(t, 0) for st in d) for t in BH_TYPES} for side, d in (("h", H), ("s", S))}
    th, ts = sum(tot["h"].values()), sum(tot["s"].values())
    same = sum(min(H[st].get(t, 0), S[st].get(t, 0)) for st in H for t in BH_TYPES)
    mins = {side: {t: rnd(tot[side][t] * BH_MIN[t]) for t in BH_TYPES} for side in ("h", "s")}
    mh, ms = sum(mins["h"].values()), sum(mins["s"].values())
    scale = max(th, ts)
    w = lambda n: f"{n / scale * 100:.2f}%"
    seg = lambda cls, n, title: f'<span class="bh-seg {cls}" style="width:{w(n)}" title="{E(title)}"></span>'
    bars = ('<div class="bh-head" data-audit>'
            f'<div class="bh-row"><div class="bh-lab">By hand</div><div class="bh-bar" role="img" aria-label="By hand: {th} touches">'
            + seg("same", same, "Same both ways") + seg("gone", th - same, "By hand only")
            + f'</div><div class="bh-num">{k("bh.total.h", th)} touches</div></div>'
            f'<div class="bh-row"><div class="bh-lab">With the system</div><div class="bh-bar" role="img" aria-label="With the system: {ts} touches">'
            + seg("same", same, "Same both ways") + seg("new", ts - same, "With the system only")
            + f'</div><div class="bh-num">{k("bh.total.s", ts)} touches</div></div>'
            '<div class="legend bh-legend">'
            f'<span><i class="sw same"></i>Same both ways: sign-offs, supplier tasks, quote requests, and fixing the mistyped certificate field ({k("bh.same", same)})</span>'
            f'<span><i class="sw gone"></i>By hand only: checking, looking up, retyping, assembling, writing ({k("bh.gone", th - same)})</span>'
            f'<span><i class="sw new"></i>With the system only: reading the AI\'s drafts and flags ({k("bh.new", ts - same)})</span></div>'
            f'<p class="bh-est">Illustrative estimate at the minutes in the table below: about {k("bh.hours.h", rnd(mh / 60))} hours of hands-on '
            f'work by hand ({k("bh.min.h", mh)} minutes) and about {k("bh.hours.s", rnd(ms / 60))} with the system ({k("bh.min.s", ms)} minutes). '
            'Those minutes are starting assumptions, not measurements. Waiting time isn\'t counted on either side.</p></div>')
    trs = []
    for t in BH["types"]:
        i = t["id"]
        trs.append(f'<tr data-bh-type="{i}"><td>{E(t["label"])}</td><td class="num">{k(f"bh.t.{i}.h", tot["h"][i])}</td>'
                   f'<td class="num">{k(f"bh.t.{i}.s", tot["s"][i])}</td>'
                   f'<td class="num"><input type="number" min="0" step="0.25" data-min="{i}" value="{t["minutes"]}" aria-label="Minutes for each: {E(t["label"].lower())}"></td>'
                   f'<td class="num">{k(f"bh.m.{i}.h", mins["h"][i])}</td><td class="num">{k(f"bh.m.{i}.s", mins["s"][i])}</td>'
                   f'<td class="basis" data-basis="{i}">{E(t["basis"])}</td></tr>')
    trs.append(f'<tr class="bh-total"><td><b>All touches</b></td><td class="num"><b>{k("bh.total.h", th)}</b></td><td class="num"><b>{k("bh.total.s", ts)}</b></td>'
               f'<td></td><td class="num"><b>{k("bh.min.h", mh)}</b></td><td class="num"><b>{k("bh.min.s", ms)}</b></td><td></td></tr>')
    kinds = ('<h2>Every touch, by kind</h2><p class="lead">The counts come from the records and don\'t change. The minutes are one starting '
             'assumption per kind of touch, the same on both sides, so the gap comes only from the counts. Type your own team\'s minutes '
             'and the totals update.</p><table data-audit><thead><tr><th>Kind of touch</th><th class="num">By hand</th><th class="num">With the system</th>'
             '<th class="num">Minutes each</th><th class="num">Minutes by hand</th><th class="num">Minutes with the system</th>'
             '<th>Where the minutes come from</th></tr></thead><tbody>' + "".join(trs) + "</tbody></table>")
    lst = lambda side, st: "<br>".join(f'{k(f"bh.s.{st}.{t}.{side}", n)} {BH_WORDS[t][0] if n == 1 else BH_WORDS[t][1]}'
                                       for t in BH_TYPES for n in [(H if side == "h" else S)[st].get(t, 0)] if n) or '<span class="muted">nothing</span>'
    srows = []
    for st, half, skill, name, term, what in BH_STEPS:
        sk = f" · <code>{skill}</code>" if skill else " · a person"
        srows.append(f'<tr data-bh-step="{st}"><td><b>{E(name)}</b><div class="muted small">{half} · {E(term)}{sk}</div></td>'
                     f'<td class="small">{E(what)}</td><td class="small">{lst("h", st)}</td><td class="small">{lst("s", st)}</td>'
                     f'<td class="num">{k(f"bh.s.{st}.h", sum(H[st].values()))}</td><td class="num">{k(f"bh.s.{st}.s", sum(S[st].values()))}</td></tr>')
    steps_t = ('<h2>Step by step</h2><p class="lead">Each step of the work on this dashboard, in the order a real office does it, with what the step involves. '
               'The exact counting rule for each step is written in <code>tests/check_phase3f.py</code>. '
               '"With the system" lists what a person still does: the AI drafts and checks; people send, sign, and decide.</p>'
               '<table data-audit><thead><tr><th>Step</th><th>What the work is</th><th>By hand, a person makes</th><th>With the system, a person makes</th>'
               '<th class="num">Touches by hand</th><th class="num">With the system</th></tr></thead><tbody>' + "".join(srows) + "</tbody></table>")
    notes = ('<h2>What isn\'t counted, on either side</h2><ul class="plain">'
             '<li>Waiting: days spent waiting on a contractor, a supplier, or a signer.</li>'
             '<li>Getting the records into the folder: scans, exports, and attachments.</li>'
             '<li>Second and third reminders when someone doesn\'t reply.</li>'
             '<li>Rework when a problem slips past a check.</li>'
             '<li>Starting each AI step, which only the system side needs.</li>'
             '<li>Status questions and meetings about where things stand.</li></ul>'
             '<p class="muted">How the counts are checked: <code>tests/check_phase3f.py</code> recounts every one from the raw records its own way '
             '(the locked answer keys, the documents, the plan, the quotes, the tracking, the invoices), checks that each minute is labeled as an '
             'assumption, and checks that this page\'s own math matches. Its file states the counting rule for each step. The minutes live in '
             '<code>dashboard/by-hand.json</code>.</p>')
    lead = ('<h2>By hand vs. with the system</h2><p class="lead">This view is illustrative: it takes the same work as the rest of this dashboard '
            f'({k("v.total", len(slugs))} contractors and furnishing order {ident("PQ-1042")}), and counts it two ways, done by hand and done with the '
            'system. Each count comes from the sample records by a written rule for each step. The system takes over the checking, looking up, '
            'retyping, and assembling; people still send every email, sign every approval, and decide every flagged problem.</p>')
    return lead + bars + kinds + steps_t + notes


def audit():
    ok = onb_links == len(onb_rows) and proc_links == len(proc_rows) and ctl_links == len(ctl_rows) and exc_links == len(exc_rows)
    head = ('<h2>Replay the run</h2><p class="lead">The page rebuilds the board from the audit log, one row at a time. Press play, or drag. '
            'The log is append-only by rule and hash-chained: editing any past row breaks every link after it.</p>'
            '<div class="replay"><div class="controls"><button id="play" type="button">&#9654; Play</button>'
            '<input id="step" type="range" min="0" value="0" aria-label="Replay step"><span id="steplabel" class="muted"></span>'
            '<button id="tomap" type="button">See this run on the Map tab</button></div>'
            '<div id="nowevent" class="nowevent"></div><div class="board"><div><h4>Vendors</h4><div id="rvendors" class="rgrid"></div></div>'
            '<div><h4>Buying steps, controls, and exceptions</h4><div id="racts" class="rgrid"></div></div></div><div id="rcount" class="muted"></div></div>')
    chain_t = ('<h2>Hash chains</h2><table data-audit><tbody>'
               f'<tr><td>Onboarding log</td><td class="num">{k("a.onb", len(onb_rows))} rows</td><td>{k("a.onb_links", onb_links) if onb_links is not None else "FAILED"} links verify</td></tr>'
               f'<tr><td>Procurement log</td><td class="num">{k("a.proc", len(proc_rows))} rows</td><td>{k("a.proc_links", proc_links) if proc_links is not None else "FAILED"} links verify</td></tr>'
               f'<tr><td>Controls log</td><td class="num">{k("a.ctl", len(ctl_rows))} rows</td><td>{k("a.ctl_links", ctl_links) if ctl_links is not None else "FAILED"} links verify</td></tr>'
               + (f'<tr><td>Exceptions log</td><td class="num">{k("a.exc", len(exc_rows))} rows</td><td>{k("a.exc_links", exc_links) if exc_links is not None else "FAILED"} links verify</td></tr>' if exc_rows else "")
               + f'</tbody></table><p>{chip("OK", ("All four" if exc_rows else "All three" if ctl_rows else "Both") + " chains verify") if ok else chip("FAIL", "A chain does not verify")}</p>')
    rows = []
    for lg, name, rs in (("onb", "audit/audit-log.csv", onb_rows), ("proc", "audit/procurement-log.csv", proc_rows),
                         ("ctl", "audit/controls-log.csv", ctl_rows), ("exc", "audit/exceptions-log.csv", exc_rows)):
        for i, r in enumerate(rs, 1):
            rows.append(f'<tr data-log="{lg}" data-i="{i}"><td class="nowrap">{E(r["timestamp"])}</td><td>{E(r["actor"])}</td><td>{E(r["vendor"])}</td>'
                        f'<td>{E(r["action"])}</td><td>{E(r["result"])}</td><td class="muted small">{E(r["detail"])}</td></tr>')
    table = ('<h2>Every row</h2><table class="log"><thead><tr><th>Time</th><th>Actor</th><th>Subject</th><th>Action</th><th>Result</th>'
             '<th>Detail</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")
    return ap_log() + head + chain_t + table


def diagram():
    f = path("docs", "diagram.html")
    if not os.path.exists(f):
        return "<p>The diagram isn't built yet (docs/diagram.html).</p>"
    m = re.search(r"<!-- DIAGRAM START -->.*?<!-- DIAGRAM END -->", open(f, encoding="utf-8").read(), re.S)
    if not m:
        return "<p>docs/diagram.html has no diagram markers.</p>"
    # 12/18: the same audit log replay as the Audit log tab, played on the diagram. The diagram itself stays byte for byte
    # (check B4); the script lights its boxes at run time: the AI step that wrote each row, the person's box it hands to,
    # the checker, and the audit log. Rows from the exceptions lane, which the diagram doesn't draw, are counted as such.
    strip = ('<div class="mapplay" id="mapplay" data-mp-row="0" data-mp-off="0"><div class="controls">'
             '<button id="mplay" type="button">&#9654; Play the run on the map</button>'
             '<input id="mstep" type="range" min="0" value="0" aria-label="Map replay step"><span id="mlabel" class="muted"></span></div>'
             '<div id="mnow" class="nowevent"></div><div id="mcount" class="muted"></div>'
             '<p class="muted small mkey">Blue outline: the AI step that wrote the row (the badge counts its rows so far). '
             'Orange: a person\'s box now holding work the AI prepared and left for that person to decide. Faded: not reached yet.</p></div>')
    return strip + m.group(0)


events = sorted([{"log": "onb", "i": i, "t": r["timestamp"], "actor": r["actor"], "subject": r["vendor"], "action": r["action"],
                  "detail": r["detail"], "result": r["result"]} for i, r in enumerate(onb_rows, 1)] +
                [{"log": "proc", "i": i, "t": r["timestamp"], "actor": r["actor"], "subject": r["vendor"], "action": r["action"],
                  "detail": r["detail"], "result": r["result"]} for i, r in enumerate(proc_rows, 1)] +
                [{"log": "ctl", "i": i, "t": r["timestamp"], "actor": r["actor"], "subject": r["vendor"], "action": r["action"],
                  "detail": r["detail"], "result": r["result"]} for i, r in enumerate(ctl_rows, 1)] +
                [{"log": "exc", "i": i, "t": r["timestamp"], "actor": r["actor"], "subject": r["vendor"], "action": r["action"],
                  "detail": r["detail"], "result": r["result"]} for i, r in enumerate(exc_rows, 1)], key=lambda e: e["t"])
rvendors = [{"slug": s, "name": V[s]["intake"]["legal_name"]} for s in slugs]
racts = [{"action": a, "skill": sk, "name": nm} for a, sk, nm, _ in ACTS]
if ctl_rows:
    racts += [{"action": "screen", "skill": "/screen", "name": "Disclosures + exclusion list"},
              {"action": "approval_request", "skill": "/request", "name": "Approval request"},
              {"action": "closeout", "skill": "/closeout", "name": "Running totals + close-out"}]
if exc_rows:
    racts += [{"action": "packet_revision", "skill": "/revise", "name": "A change during sign-off"},
              {"action": "freight_credit", "skill": "/credit", "name": "Shipping credit for a late delivery"}]

# ------------------------------------------------------------- Approve and watch it land (Phase 3i, 11/20) -------------------------------------------------------------
# Five problems the system already caught, one card each, for the person named on the card to decide. The record panel is a sample
# screen standing in for the office's own software: Approve makes the drafted change land there and adds a row to the page's own
# decision table on the Audit log tab (kept in this browser only); Reject leaves the record and logs the reason. "Run the check again"
# compares each problem's fingerprint with what this browser already decided. Rules: dashboard/README.md ("Rule: Approve and watch
# it land"); tests/check_phase3i.py recounts every value from the records and presses the buttons in a headless browser.
AP_ORDER = ["owner-petrakis", "owner-haddad", "owner-coralwick", "vendor-fernhollow", "buy-keystone"]


def ap_fp(card, evidence):
    """The first 16 hex characters of SHA-256 over the card id and each evidence line 'file|field|value'."""
    return hashlib.sha256("\n".join([card] + [f"{f}|{fld}|{v}" for f, fld, v in evidence]).encode("utf-8")).hexdigest()[:16]


def ap_side(label, refs, rows, second=False):
    return (f'<div class="ap-side{" ap-side-b" if second else ""}"><div class="ap-lab">{label}</div>'
            + "".join(f'<div class="ap-kv"><span class="ap-k">{E(l)}</span><span class="ap-v">{v}</span></div>' for l, v in rows)
            + '<details class="ap-files"><summary>Source file' + ("s" if len(refs) > 1 else "") + "</summary>"
            + "".join(f'<code class="ap-file" data-file="{r}">{E(r)}</code>' for r in refs) + "</details></div>")


def ap_cards():
    tf = lambda rel: table_fields(read(*rel.split("/")))
    C = []

    # 1. A new owner whose county record still shows the seller (Phase 3g)
    A, CR, OWF = "owners/petrakis/documents/agreement.md", "owners/petrakis/documents/county-record.md", "owners/petrakis/owner.md"
    ag, cr, ow = tf(A), tf(CR), tf(OWF)
    owner, seller, sold, bought = ag["Owner(s) named"], cr["Owner(s) of record"], cr["Last sale recorded"], ow["Bought the home"].split(" (")[0]
    coord = o_team["Owner Onboarding Coordinator"]
    C.append({"id": "owner-petrakis", "area": "New owner", "code": "OWNER_NOT_ON_COUNTY_RECORD", "title": "The county record still shows the seller",
              "subject": f"Owner: {owner}", "role": "Broker of Record", "who": o_team["Broker of Record"], "since": jread("owners", "petrakis", "intake.json")["date"],
              "found": (f'The management agreement says {q(A, owner)} owns {q(OWF, ow["Property address"])}. The county record the coordinator saved '
                        f'still lists {q(CR, seller)}, with the last sale recorded {q(CR, sold)}. The owner wrote that the home was bought on {q(OWF, bought)}.'),
              "sides": [("What the owner gave us", [A, OWF], [("Owner(s) named", q(A, owner)), ("Bought the home (owner's words)", q(OWF, bought))]),
                        ("County property record", [CR], [("Owner(s) of record", q(CR, seller)), ("Last sale recorded", q(CR, sold))])],
              "fix": (f"Put the setup on hold, and have {E(coord)} send the owner the follow-up that's already drafted, asking for the recorded deed "
                      "or the closing statement. The county may not have caught up with a sale this recent."),
              "change": "Setup status: Ready for setup → On hold until the recorded deed or closing statement arrives",
              "rec": {"type": "Owner", "name": owner, "sub": q(OWF, ow["Property address"]), "fields": [
                  ("same", "Owner name", E(owner)),
                  ("chg", "Ownership check", "Not checked", f"County record shows {q(CR, seller)}"),
                  ("chg", "Setup status", "Ready for setup", "On hold until the recorded deed or closing statement arrives"),
                  ("chg", "Next step", "Enter the property and start managing it", f"{E(coord)} sends the drafted follow-up to the owner")]},
              "evidence": [(A, "Owner(s) named", owner), (CR, "Owner(s) of record", seller), (CR, "Last sale recorded", sold)]})

    # 2. A tenant's deposit that came over short from the outgoing manager (Phase 3g)
    L, T_, OW2 = "owners/haddad/tenant/lease.md", "owners/haddad/tenant/deposit-transfer.md", "owners/haddad/owner.md"
    lease, mv = tf(L), tf(T_)
    d1, d2 = dollars(lease["Security deposit"]), dollars(mv["Security deposit transferred"])
    tenant, outgoing, ta = lease["Tenant"], mv["From"].split(" (")[0], o_team["Trust Accountant"]
    C.append({"id": "owner-haddad", "area": "New owner", "code": "DEPOSIT_SHORT", "title": "Part of the tenant's deposit didn't come over",
              "subject": f"Tenant: {tenant}", "role": "Trust Accountant", "who": ta, "since": jread("owners", "haddad", "intake.json")["date"],
              "found": (f'The signed lease says {E(tenant)} paid a {k("ap.haddad.lease", d1, True)} security deposit. The outgoing manager, '
                        f'{q(T_, outgoing)}, sent {k("ap.haddad.moved", d2, True)}.'),
              "sides": [("Signed lease", [L], [("Tenant", q(L, tenant)), ("Security deposit", q(L, lease["Security deposit"]))]),
                        ("Deposit sent by the outgoing manager", [T_], [("From", q(T_, outgoing)), ("Security deposit transferred", q(T_, mv["Security deposit transferred"])),
                                                                       ("Transferred on", q(T_, mv["Transferred on"]))])],
              "fix": (f'Record the {k("ap.haddad.moved", d2, True)} that came over, mark {k("ap.haddad.short", d1 - d2, True)} as still owed by the outgoing '
                      f"manager, and have {E(ta)} send them the drafted request for the difference."),
              "change": f"Security deposit held: ${d1:,} → ${d2:,}; still owed by {outgoing}: ${d1 - d2:,}",
              "rec": {"type": "Tenant ledger", "name": tenant, "sub": q(OW2, tf(OW2)["Property address"]), "fields": [
                  ("chg", "Security deposit held", k("ap.haddad.lease", d1, True), k("ap.haddad.moved", d2, True)),
                  ("chg", "Still owed by the outgoing manager", "Nothing", k("ap.haddad.short", d1 - d2, True)),
                  ("chg", "Deposit status", "Not reconciled", f"Short; {E(ta)} sends the drafted request to {E(outgoing)}")]},
              "evidence": [(L, "Security deposit", lease["Security deposit"]), (T_, "Security deposit transferred", mv["Security deposit transferred"])]})

    # 3. Owner payouts set up to an account in someone else's name (Phase 3g)
    A3, ACH, OW3 = "owners/coralwick/documents/agreement.md", "owners/coralwick/documents/ach.md", "owners/coralwick/owner.md"
    ag3, ach = tf(A3), tf(ACH)
    llc, holder = ag3["Owner(s) named"], ach["Account holder name(s)"]
    C.append({"id": "owner-coralwick", "area": "New owner", "code": "ACH_NAME_MISMATCH", "title": "The payout bank account isn't in the owner's name",
              "subject": f"Owner: {llc}", "role": "Trust Accountant", "who": ta, "since": jread("owners", "coralwick", "intake.json")["date"],
              "found": (f"The management agreement names {q(A3, llc)} as the owner. The direct-deposit form is for an account in the name {q(ACH, holder)}. "
                        "Rent belongs to the owner, so it goes into the owner's account unless the owner says otherwise in writing."),
              "sides": [("Management agreement", [A3], [("Owner(s) named", q(A3, llc))]),
                        ("Direct-deposit form", [ACH], [("Account holder name(s)", q(ACH, holder)), ("Supporting proof", q(ACH, ach["Supporting proof"]))])],
              "fix": (f"Pause owner payouts until bank details in the name {E(llc)} arrive, or the owner's written OK for this account. {E(coord)} sends the "
                      f"drafted follow-up, and {E(ta)} confirms by phone at the number Palmquay already had."),
              "change": "Owner payouts: On → Paused until the bank account is in the owner's name",
              "rec": {"type": "Owner", "name": llc, "sub": q(OW3, tf(OW3)["Property address"]), "fields": [
                  ("same", "Payout account holder", E(holder)),
                  ("chg", "Owner payouts", "On", "Paused until the account is in the owner's name"),
                  ("chg", "Next step", "Pay the owner each month", f"{E(coord)} sends the drafted follow-up; {E(ta)} confirms by phone")]},
              "evidence": [(A3, "Owner(s) named", llc), (ACH, "Account holder name(s)", holder)]})

    # 4. A contractor's insurance policy number typed wrong (Phase 3e)
    TY, CK, PDF, VR = ("vendors/fernhollow-grounds/documents/coi.md", "vendors/fernhollow-grounds/documents/coi-check.json",
                       "vendors/fernhollow-grounds/documents/coi.pdf", "vendors/fernhollow-grounds/vendor.md")
    chk, typ, vr = jread(*CK.split("/")), tf(TY), tf(VR)
    diff = next(d for d in chk["differences"] if d["field"] == "Policy number")
    cert, typed, insurer = diff["certificate"], typ["Policy number"], chk["fields_read"]["Insurer"]
    C.append({"id": "vendor-fernhollow", "area": "Contractor", "code": "DIFFERENCES_FOR_A_PERSON", "title": "The typed policy number doesn't match the certificate",
              "subject": f"Vendor: {vr['Legal name']}", "role": "Facilities Manager", "who": people["Facilities Manager"], "since": chk["run"]["at"][:10],
              "found": (f'Someone typed the insurance policy number as {q(TY, typed, "src id")}. The certificate PDF itself says {q(CK, cert, "src id")}: '
                        "two digits swapped. Every other field on the certificate matches."),
              "sides": [("Insurance certificate (the PDF, read by the system)", [PDF, CK], [("Policy number", q(CK, cert, "src id")), ("Insurer", q(CK, insurer))]),
                        ("Typed vendor record", [TY], [("Policy number", q(TY, typed, "src id")), ("Insurer", q(TY, insurer))])],
              "fix": f"Change the policy number in the vendor record to {ident(cert)}, the number on the certificate. The certificate is the source; nothing else changes.",
              "change": f"Insurance policy number: {typed} → {cert}",
              "rec": {"type": "Vendor", "name": vr["Legal name"], "sub": E(vr["Trade"].capitalize()), "fields": [
                  ("chg", "Insurance policy number", ident(typed), ident(cert)),
                  ("same", "Insurer", E(insurer)),
                  ("chg", "Certificate check", "Not compared with the PDF", "Matches the certificate")]},
              "evidence": [(PDF, "Policy number", cert), (TY, "Policy number", typed)]})

    # 5. An invoice for more lamps, at a higher price, than were ordered (Phase 3a)
    INV, PO, RC = "projects/unit-4b/invoices/INV-KC-3307.md", "projects/unit-4b/approved/po-PQ-1042.md", "projects/unit-4b/received/receipt-2026-11-12.md"
    it = read(*INV.split("/"))
    lf, rows = line_fields(it), table_rows(it, "SKU")
    po = {r["SKU"]: r for r in table_rows(read(*PO.split("/")), "SKU")}
    rc = {r["SKU"]: r for r in table_rows(read(*RC.split("/")), "SKU")}
    lamp = next(r for r in rows if r["SKU"] == "KC-LMP-14N")
    qb, pb, qo, pr, qr = int(lamp["Qty"]), dollars(lamp["Unit price"]), int(po["KC-LMP-14N"]["Qty"]), dollars(po["KC-LMP-14N"]["Unit price"]), int(rc["KC-LMP-14N"]["Qty received"])
    billed = dollars(lf["Total due"])
    should = sum(int(po[r["SKU"]]["Qty"]) * dollars(po[r["SKU"]]["Unit price"]) for r in rows) + dollars(lf["Freight"])
    sup, fin = lf["Supplier"], people["Finance"]
    C.append({"id": "buy-keystone", "area": "Buying", "code": "PRICE_MISMATCH, QTY_MISMATCH", "title": "Billed for more lamps, at a higher price, than were ordered",
              "subject": f"Bill {lf['Invoice number']}", "role": "Finance (Controller)", "who": fin, "since": lf["Invoice date"],
              "found": (f'{q(INV, sup)} billed {k("ap.kc.billed_qty", qb)} floor lamps at {k("ap.kc.billed_price", pb, True)} each. The approved order was '
                        f'{k("ap.kc.order_qty", qo)} at {k("ap.kc.order_price", pr, True)}, and {k("ap.kc.received", qr)} arrived.'),
              "sides": [(f"Invoice {ident(lf['Invoice number'])}", [INV], [("Floor lamps billed", f'{k("ap.kc.billed_qty", qb)} at {k("ap.kc.billed_price", pb, True)}'),
                                                                        ("Total due", k("ap.kc.billed", billed, True))]),
                        (f"Approved order {ident(lf['Purchase order'])} and what arrived", [PO, RC],
                         [("Floor lamps ordered", f'{k("ap.kc.order_qty", qo)} at {k("ap.kc.order_price", pr, True)}'), ("Floor lamps received", k("ap.kc.received", qr)),
                          ("The invoice should total", k("ap.kc.expected", should, True))])],
              "fix": (f'Hold the bill. Approve paying {k("ap.kc.expected", should, True)} (the order\'s prices for what arrived, plus the rug and delivery) once '
                      f'{E(sup)} sends a corrected invoice; the other {k("ap.kc.diff", billed - should, True)} isn\'t owed. Nothing is paid here: a person releases payments.'),
              "change": f"Amount to pay: ${billed:,} → ${should:,}; held back ${billed - should:,}; on hold until a corrected invoice arrives",
              "rec": {"type": "Bill", "name": sup, "sub": f"{ident(lf['Invoice number'])} &middot; order {ident(lf['Purchase order'])}", "fields": [
                  ("chg", "Amount to pay", k("ap.kc.billed", billed, True), f'{k("ap.kc.expected", should, True)}, after a corrected invoice'),
                  ("chg", "Held back", "Nothing", k("ap.kc.diff", billed - should, True)),
                  ("chg", "Status", "Ready to pay", "On hold until the corrected invoice arrives")]},
              "evidence": [(INV, "KC-LMP-14N", f"{qb} x ${pb:,}"), (PO, "KC-LMP-14N", f"{qo} x ${pr:,}"), (RC, "KC-LMP-14N", str(qr))]})

    for c in C:
        c["fp"] = ap_fp(c["id"], c["evidence"])
    if [c["id"] for c in C] != AP_ORDER:
        raise SystemExit("build error: approve cards out of order")
    return C


def ap_card(c):
    sides = "".join(ap_side(lab, refs, rows, i == 1) for i, (lab, refs, rows) in enumerate(c["sides"]))
    return (f'<article class="ap-card" tabindex="0" data-ap-card="{c["id"]}" data-fp="{c["fp"]}" data-decider="{E(c["who"])}" data-role="{E(c["role"])}" '
            f'data-since="{c["since"]}" data-title="{E(c["title"])}" data-subject="{E(c["subject"])}" data-change="{E(c["change"])}" data-code="{E(c["code"])}" '
            'data-state="pending">'
            f'<div class="ap-head"><span class="ap-area">{E(c["area"])}</span><b class="ap-title">{E(c["title"])}</b></div>'
            f'<div class="ap-who">Decides: <b>{E(c["who"])}</b>, {E(c["role"])} &middot; waiting since {c["since"]}</div>'
            f'<p class="ap-found"><b>What the system found:</b> {c["found"]}</p>'
            f'<div class="ap-proof">{sides}</div>'
            f'<p class="ap-fix"><b>Drafted fix:</b> {c["fix"]}</p>'
            f'<div class="ap-actions"><button type="button" class="ap-btn ok" data-ap-approve>&#10003; Approve as {E(c["who"])}</button>'
            '<button type="button" class="ap-btn no" data-ap-reject>Reject</button></div>'
            '<div class="ap-rejectbox" hidden><label class="ap-why">Why reject? Required: it goes in the audit log.'
            '<textarea data-ap-reason placeholder="For example: the owner already mailed the deed"></textarea></label>'
            '<button type="button" class="ap-btn no" data-ap-confirm>Confirm reject</button>'
            '<button type="button" class="ap-btn ghost" data-ap-cancel>Cancel</button><div class="ap-err" role="alert"></div></div>'
            '<div class="ap-outcome" data-ap-outcome></div></article>')


def ap_record(c, first):
    r = c["rec"]
    rows = ""
    for f in r["fields"]:
        if f[0] == "same":
            rows += f'<tr data-ap-field="same"><td>{E(f[1])}</td><td>{f[2]}</td></tr>'
        else:
            rows += f'<tr data-ap-field><td>{E(f[1])}</td><td><span class="ap-before">{f[2]}</span><span class="ap-after">{f[3]}</span></td></tr>'
    return (f'<div class="ap-rec" data-ap-rec="{c["id"]}" data-state="typed"{"" if first else " hidden"}>'
            f'<div class="sw-head"><span class="sw-type">{E(r["type"])}</span><b>{E(r["name"])}</b><span class="sw-sub">{r["sub"]}</span></div>'
            '<div class="ap-banner" data-ap-banner></div>'
            f'<table class="sw-fields"><tbody>{rows}</tbody></table></div>')


def approve_tab():
    C = ap_cards()
    lead = ('<h2>Approve and watch it land</h2>'
            '<p class="lead">A working demo with sample records. Each card is a problem the system caught in Palmquay\'s paperwork: what it found, '
            'the proof side by side, and the fix it drafted. Nothing changes until the person named on the card decides. <b>Approve</b>, and the fix '
            'lands in the record on the right (a sample screen standing in for the office\'s own software) and a row goes in the audit log. '
            '<b>Reject</b>, and the record stays as it was; the reason goes in the log. Then run the check again: anything already decided is skipped, '
            'so it never comes back.</p>')
    bar = ('<div class="ap-bar"><button type="button" class="ap-btn" data-ap-run>&#8635; Run the check again</button>'
           '<button type="button" class="ap-btn ghost" data-ap-reset>Reset demo</button>'
           '<div class="ap-runout" data-ap-runout aria-live="polite"></div><div class="ap-msg" data-ap-msg role="alert"></div></div>')
    left = ('<div class="ap-col"><h3>Waiting on a person <span class="ap-pill" data-ap-count></span></h3>'
            f'<p class="ap-sub" data-audit>The check found {k("ap.cards", len(C))} problems in the sample records. Click a card to see its record.</p>'
            '<div class="ap-queue" data-ap-queue data-audit>' + "".join(ap_card(c) for c in C)
            + '<p class="ap-none" data-ap-none hidden>Nothing is waiting on a person. Run the check again, or reset the demo to start over.</p></div>'
            '<h3>Decided <span class="ap-pill" data-ap-dcount></span></h3><div class="ap-decided" data-ap-decided></div></div>')
    panel = ('<aside class="ap-aside"><h3>The record in the office\'s software</h3><div class="ap-panel" data-ap-panel data-audit>'
             '<div class="sw-bar"><b>Sample property software</b><span class="sw-pill">Sample screen</span>'
             '<span class="sw-note">A sample screen for this working demo, not a real product. It stands in for the office\'s own software.</span></div>'
             + "".join(ap_record(c, i == 0) for i, c in enumerate(C))
             + '<p class="sw-foot">Approve changes only this sample screen and the audit log, in this browser. People still send every email, sign every '
               'approval, and release every payment.</p></div>'
             '<div class="ap-box"><h4>Stuck: still waiting on a person</h4><ul class="ap-stuck" data-ap-stuck></ul>'
             '<p class="ap-empty muted" data-ap-stuck-none hidden>Nothing is stuck.</p></div>'
             '<div class="ap-box"><h4>Latest in the audit log</h4><ul class="ap-mini" data-ap-mini></ul>'
             '<a href="#tab=audit">See the full audit log</a></div></aside>')
    return lead + bar + f'<div class="ap-grid">{left}{panel}</div>'


def ap_log():
    # 12/18: page decisions reach the system's own log: Download decisions saves them as a dated file, tools/decisions.py imports it
    # (one row per decision, chained like every other log), and the next build shows those rows below. tests/check_decisions.py.
    drows = "".join(
        f'<tr data-dec-row data-t="{E(r["timestamp"])}"><td class="nowrap">{E(r["timestamp"].replace("T", " "))}</td><td>{E(r["actor"])}</td><td>{E(r["subject"])}</td>'
        f'<td>{E(r["action"])}</td><td>{E(r["result"])}</td><td class="muted small">{E(r["detail"])}</td></tr>' for r in dec_rows)
    n, links = len(dec_rows), dec_links if dec_links is not None else 0
    summary = (f'<p data-dec-summary data-dec-rows="{n}" data-dec-links="{links}">'
               + (f'{n} decision{"" if n == 1 else "s"} imported from this page, oldest import first; {links} of {n} chain links verify.'
                  if n else 'No decisions from this page have been imported yet.')
               + (' ' + chip("FAIL", "The chain does not verify") if dec_links is None or links != n else '') + '</p>')
    return ('<h2>Decisions made on this page</h2><p class="lead">Each Approve or Reject on the "Approve and watch it land" tab adds a row here, '
            'with the time on this computer (a working demo with sample records). The rows stay in this browser until you press '
            '<b>Download decisions</b>, which saves them as a dated file. Then <code>python -I -X utf8 tools/decisions.py import &lt;file&gt;</code> adds each '
            'one to the system\'s own decisions log, locked to the row before it, so the next Claude Code run sees what was decided, on which card, and when. '
            'The name logged is the person the card names: this page has no sign-in, so it can\'t tell who clicked. '
            'Reset demo clears this table, so download first.</p>'
            '<div class="ap-dl"><button type="button" class="ap-btn" data-ap-download>Download decisions</button>'
            '<span class="ap-dlmsg" data-ap-dlmsg aria-live="polite"></span></div>'
            '<table class="log" data-ap-log><thead><tr><th>Time (this computer)</th><th>Who</th><th>Subject</th><th>Action</th><th>Result</th><th>Detail</th></tr></thead>'
            '<tbody data-ap-logbody></tbody></table>'
            '<h3 class="dec-h">In the system\'s decisions log (<code>audit/decisions-log.csv</code>)</h3>' + summary
            + ('<table class="log" data-dec-log><thead><tr><th>Clicked</th><th>Who</th><th>Subject</th><th>Action</th><th>Result</th><th>Detail</th></tr></thead>'
               f'<tbody>{drows}</tbody></table>' if n else '')
            + '<p class="muted small">The logs below are the system\'s own files, where each row is locked to the one before it.</p>')


CSS = """
:root{--bg:#f4f4f1;--surface:#fcfcfb;--card:#fff;--ink:#0b0b0b;--ink2:#52514e;--line:#e2e1dc;--accent:#1d5a85;--good:#0ca30c;--warn:#fab219;--serious:#ec835a;--crit:#d03b3b;--soft:#f1f0ec}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 "Segoe UI",system-ui,sans-serif;color:var(--ink);background:var(--bg)}
header{background:var(--surface);border-bottom:1px solid var(--line);padding:16px 24px 0;position:sticky;top:0;z-index:5}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:16px;flex-wrap:wrap}h1{font-size:19px;margin:0}
.stamp{font-size:12px;color:var(--ink2)}.org{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px;margin-bottom:6px}.people{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px}.person{text-align:center;padding:10px 6px;border-radius:8px;border-top:4px solid var(--pc);background:var(--surface)}.avatar{width:52px;height:52px;display:block;margin:0 auto 6px}.pname{font-weight:600}.title{font-size:12.5px}.dept{font-size:11.5px;color:var(--ink2)}.does{font-size:11.5px;color:var(--ink2);margin-top:4px}.helpers{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}.helper{font-size:12px;color:var(--ink2);border:1px dashed var(--line);border-radius:6px;padding:5px 9px}.org[data-hub] .people{position:relative;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-areas:"a b c" "ai core chk" "d . e";gap:10px 56px}.org[data-hub] .person{position:relative;z-index:1;padding:6px 6px 7px}.org[data-hub] .title,.org[data-hub] .dept{display:inline}.org[data-hub] .dept::before{content:" · "}.org[data-hub] .person:nth-child(1){grid-area:a}.org[data-hub] .person:nth-child(2){grid-area:b}.org[data-hub] .person:nth-child(3){grid-area:c}.org[data-hub] .person:nth-child(4){grid-area:d}.org[data-hub] .person:nth-child(5){grid-area:e}.org[data-hub] .avatar{width:34px;height:34px;margin-bottom:2px}.org[data-hub] .core{grid-area:core;z-index:1;justify-self:center;align-self:center;display:flex;flex-direction:column;justify-content:center;gap:3px;width:128px;height:128px;padding:10px;border-radius:50%;background:var(--accent);color:#fff;text-align:center;font-size:11.5px;line-height:1.3}.org[data-hub] .core b{font-size:13px}.org[data-hub] .helper{z-index:1;align-self:center;background:var(--card);font-size:11.5px;max-width:240px}.org[data-hub] .ai{grid-area:ai;justify-self:end}.org[data-hub] .chk{grid-area:chk;justify-self:start}.spokes{position:absolute;inset:0;width:100%;height:100%;z-index:0;pointer-events:none}.spokes line{stroke:#9fb4c6;stroke-width:2;stroke-dasharray:5 5;vector-effect:non-scaling-stroke}.uses{font-size:11px;color:var(--ink2);margin-top:4px}.uses code{font-size:10.5px;padding:0 3px}.wait{font-size:11.5px;font-weight:600;margin-top:3px}@media (max-width:760px){.org[data-hub] .people{display:flex;flex-direction:column}.spokes{display:none}.org[data-hub] .core{width:auto;height:auto;border-radius:8px}}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;vertical-align:middle}.tiles{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:10px;margin:12px 0 4px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 11px}.tile .lab{font-size:12px;color:var(--ink2)}
.tile .big{font-size:23px;font-weight:600;line-height:1.25;font-variant-numeric:tabular-nums}.tile .small{font-size:11.5px;color:var(--ink2)}
nav{display:flex;flex-wrap:wrap;gap:2px;margin-top:6px}nav button{border:0;background:none;padding:9px 14px;font:inherit;color:var(--ink2);border-bottom:2px solid transparent;cursor:pointer}
nav button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--accent);font-weight:600}main{padding:6px 24px 48px;max-width:1500px}
section[data-tab]{display:none}section.on{display:block}h2{font-size:16px;margin:22px 0 4px}h4{margin:12px 0 6px;font-size:13px}
.lead{color:var(--ink2);margin:0 0 10px;max-width:980px}table{border-collapse:separate;border-spacing:0;width:100%;background:var(--card);border:1px solid var(--line);border-radius:8px;font-size:13px;margin-bottom:6px}
th,td{padding:7px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}tr:last-child td{border-bottom:0}
th{font-size:12px;color:var(--ink2);font-weight:600;background:var(--soft)}.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.nowrap{white-space:nowrap}.muted{color:var(--ink2)}.small{font-size:11.5px}code,.code,.id{font:12px Consolas,"Cascadia Mono",monospace}
code,.code{background:var(--soft);padding:1px 4px;border-radius:4px}.id.plain{font:inherit}.code{display:inline-block;margin:1px 2px 1px 0}
.src{border-bottom:1px dotted #8a8983}.chip{display:inline-flex;align-items:center;gap:5px;font-size:12px;font-weight:600;white-space:nowrap}
.chip i{font-style:normal;display:inline-grid;place-items:center;min-width:16px;height:16px;border-radius:8px;color:#fff;font-size:9px;padding:0 3px}
.st-READY i,.st-OK i,.st-PASS i,.st-DONE i{background:var(--good)}.st-HOLD i,.st-WAITING i{background:var(--warn);color:#0b0b0b}
.st-BLOCKED i,.st-FAIL i,.st-LATE i{background:var(--crit)}.st-PERSON i{background:var(--serious)}.st-SUBMITTED i{background:#8f8e88}
details{background:var(--card);border:1px solid var(--line);border-radius:8px;margin:6px 0;padding:6px 10px}summary{cursor:pointer;padding:2px 0}
pre{white-space:pre-wrap;font:12px/1.45 Consolas,"Cascadia Mono",monospace;background:#fbfbf9;border:1px solid var(--line);padding:10px;border-radius:6px;max-height:460px;overflow:auto}
.stages{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:4px 0 10px}.stage{background:var(--card);border:1px solid var(--line);border-top:4px solid var(--accent);border-radius:8px;padding:10px 11px;font-size:12.5px}.sname{font-weight:600;font-size:14px}.snum{display:inline-block;width:20px;height:20px;line-height:20px;text-align:center;border-radius:50%;background:var(--accent);color:#fff;font-size:12px;margin-right:4px}.slab{font-size:11px;color:var(--ink2);margin-top:7px}.qbar{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin:0 0 10px}.qbar>div{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 11px;font-size:18px;font-weight:600}.qbar .lab{display:block;font-size:12px;font-weight:400;color:var(--ink2)}.money{display:flex;flex-wrap:wrap;align-items:center;gap:8px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin-bottom:8px;font-weight:600}.money .lab{display:block;font-size:12px;font-weight:400;color:var(--ink2)}.money .arr{color:var(--ink2)}td.nw{white-space:nowrap}tr.stagerow th{background:var(--soft);font-size:12px;letter-spacing:.02em}@media (max-width:760px){.stages,.qbar{grid-template-columns:1fr}}.stages.four{grid-template-columns:repeat(4,minmax(0,1fr))}.qbar.six{grid-template-columns:repeat(6,minmax(0,1fr))}.scroll{overflow-x:auto}@media (max-width:760px){.stages.four,.qbar.six{grid-template-columns:1fr}nav{flex-wrap:wrap}main{padding:6px 14px 48px}header{padding:14px 14px 0}}.budget{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:8px 0}.bnums{display:flex;gap:28px;flex-wrap:wrap;font-size:15px;font-weight:600}
.bnums .lab{display:block;font-size:12px;font-weight:400;color:var(--ink2)}.meter{position:relative;height:16px;background:var(--soft);border-radius:4px;margin:12px 0 6px}
.seg{position:absolute;top:0;bottom:0}.seg.committed{left:0;background:var(--accent);border-radius:4px 0 0 4px}
.seg.pending{background:repeating-linear-gradient(45deg,#d9a03a 0 4px,#f5d58f 4px 8px);border-radius:0 4px 4px 0;border-left:2px solid var(--surface)}
.budgetline{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--ink)}.legend{display:flex;gap:18px;font-size:12px;color:var(--ink2)}
.sw{display:inline-block;width:12px;height:10px;margin-right:5px;vertical-align:-1px;border-radius:2px}.sw.committed{background:var(--accent)}
.sw.pending{background:repeating-linear-gradient(45deg,#d9a03a 0 3px,#f5d58f 3px 6px)}.sw.line{width:2px;background:var(--ink)}
ul.plain{padding-left:18px}.replay{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px}
.controls{display:flex;gap:12px;align-items:center}.controls input{flex:1}.controls button{font:inherit;padding:5px 14px;border:1px solid var(--line);border-radius:6px;background:var(--soft);cursor:pointer}
.nowevent{margin:10px 0;padding:8px 10px;background:var(--soft);border-radius:6px;min-height:38px;font-size:13px}
.board{display:grid;grid-template-columns:1fr 1fr;gap:18px}.rgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.rc{border:1px solid var(--line);border-radius:6px;padding:6px 8px;font-size:12.5px;transition:background .3s}.rc.flash{background:#fff4d6}
.mapplay{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin:8px 0 12px;max-width:1600px;position:sticky;z-index:4}
.mapplay .nowevent{margin:8px 0 4px}.mapplay .mkey{margin:4px 0 0}
section[data-tab="map"] .dg-box,section[data-tab="map"] .dg-ctrl{position:relative;transition:box-shadow .25s,opacity .25s}
.dg[data-mp-on="1"] .dg-box:not([data-mp-state]),.dg[data-mp-on="1"] .dg-ctrl:not([data-mp-state]){opacity:.42}
.dg [data-mp-state="done"]{box-shadow:0 0 0 2px #1d5a85}
.dg [data-mp-state="now"]{box-shadow:0 0 0 4px #1d5a85,0 0 22px 4px rgba(29,90,133,.45)}
.dg .dg-pp[data-mp-state="wait"]{box-shadow:0 0 0 3px #c27c0e;background:#ffe9c2}
.mp-badge{position:absolute;top:-11px;right:8px;background:#1d5a85;color:#fff;font:600 12px "Segoe UI",system-ui,sans-serif;border-radius:10px;padding:1px 8px;white-space:nowrap}
.dg-pp .mp-badge{background:#a8650a}
.rc .badges{font-size:11px;color:var(--ink2)}table.log td{font-size:12px}
.bh-head{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:8px 0}
.bh-row{display:grid;grid-template-columns:130px 1fr 110px;gap:12px;align-items:center;margin:8px 0}.bh-lab{font-weight:600}
.bh-bar{display:flex;gap:2px;height:22px}.bh-seg{display:block;height:100%}.bh-seg:first-child{border-radius:4px 0 0 4px}
.bh-seg:last-child{border-radius:0 4px 4px 0}.bh-seg.same,.sw.same{background:#1baf7a}.bh-seg.gone,.sw.gone{background:#eb6834}
.bh-seg.new,.sw.new{background:#2a78d6}.bh-num{font-size:15px;font-weight:600;text-align:right;white-space:nowrap}
.bh-legend{flex-wrap:wrap;gap:6px 18px;margin-top:4px}.bh-est{margin:10px 0 0;color:var(--ink2);max-width:980px}
input[data-min]{width:64px;font:inherit;padding:2px 4px;border:1px solid var(--line);border-radius:4px;text-align:right;background:var(--surface)}
td.basis{font-size:12px;color:var(--ink2)}tr.bh-total td{background:var(--soft)}
@media (max-width:1180px){.tiles{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}header{position:static}.board{grid-template-columns:1fr}}
.ap-bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:6px 0 14px}
.ap-btn{font:inherit;font-weight:600;padding:7px 14px;border-radius:6px;border:1px solid var(--line);background:var(--soft);color:var(--ink);cursor:pointer}
.ap-btn:focus-visible,.ap-card:focus-visible{outline:2px solid var(--accent);outline-offset:2px}.ap-btn.ok{background:#1e7d46;border-color:#1e7d46;color:#fff}
.ap-btn.no{background:#fff;border-color:#c0392b;color:#a1271b}.ap-btn.ghost{background:transparent}
.ap-runout{flex:1;min-width:260px;font-size:13px;padding:4px 6px;border-radius:6px}.ap-runout.pulse{animation:apPulse 1.4s ease-out}
.ap-msg{flex:1 1 100%;color:#a1271b;font-weight:600;font-size:13px}.ap-msg:empty{display:none}
.ap-grid{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:20px;align-items:start}.ap-grid h3{font-size:14px;margin:4px 0 6px}
.ap-pill{display:inline-block;min-width:22px;padding:0 7px;border-radius:10px;background:var(--soft);border:1px solid var(--line);font-size:12px;text-align:center}
.ap-sub{font-size:12.5px;color:var(--ink2);margin:0 0 8px}
.ap-card{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--warn);border-radius:8px;padding:11px 13px;margin:0 0 10px;cursor:pointer}
.ap-card.on{box-shadow:0 0 0 2px var(--accent)}.ap-card[data-state=approved]{border-left-color:var(--good)}.ap-card[data-state=rejected]{border-left-color:#8f8e88}
.ap-card:not([data-state=pending]) .ap-who,.ap-card:not([data-state=pending]) .ap-found,.ap-card:not([data-state=pending]) .ap-proof,
.ap-card:not([data-state=pending]) .ap-fix,.ap-card:not([data-state=pending]) .ap-actions{display:none}
.ap-head{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.ap-title{font-size:14.5px}
.ap-area{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--ink2);background:var(--soft);border-radius:4px;padding:1px 6px}
.ap-who{font-size:12px;color:var(--ink2);margin:3px 0 6px}.ap-found,.ap-fix{margin:6px 0;font-size:13.5px}
.ap-proof{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:8px 0}
.ap-side{background:#fbfbf9;border:1px solid var(--line);border-radius:6px;padding:8px 10px;font-size:12.5px}.ap-lab{font-weight:600;margin-bottom:2px}
code.ap-file{display:block;font-size:10.5px;color:var(--ink2);background:none;padding:0;margin:0 0 3px;word-break:break-all}
details.ap-files{background:none;border:0;margin:4px 0 0;padding:0}details.ap-files summary{font-size:11px;color:var(--ink2);padding:0}
.ap-err{flex:1 1 100%;color:#a1271b;font-weight:600;font-size:12.5px}.ap-err:empty{display:none}
.ap-kv{display:flex;justify-content:space-between;gap:10px;border-top:1px dashed var(--line);padding:3px 0}.ap-k{color:var(--ink2)}.ap-v{font-weight:600;text-align:right}
.ap-actions{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}.ap-rejectbox{margin-top:8px;display:flex;flex-wrap:wrap;gap:8px}.ap-rejectbox[hidden]{display:none}
.ap-why{flex:1 1 100%;font-size:12.5px;font-weight:600}.ap-why textarea{display:block;width:100%;min-height:52px;margin-top:4px;font:inherit;font-weight:400;padding:6px 8px;border:1px solid var(--line);border-radius:6px}
.ap-why textarea.err{border-color:#c0392b;box-shadow:0 0 0 2px #f6d5d0}.ap-outcome{font-size:12.5px;margin-top:4px}.ap-outcome:empty{display:none}
.ap-ok{color:#1e7d46;font-weight:600}.ap-no{color:#8a2a1f;font-weight:600}
.ap-panel{border:1px solid #c9d2dc;border-radius:10px;overflow:hidden;background:#fff;box-shadow:0 2px 10px rgba(20,40,60,.08)}
.sw-bar{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;background:#2f3e4e;color:#fff;padding:9px 12px}
.sw-pill{font-size:11px;font-weight:600;color:#2f3e4e;background:#cfdbe6;border-radius:10px;padding:1px 8px}
.sw-note{flex:1 1 100%;font-size:11.5px;color:#cfdbe6}.sw-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 8px;padding:10px 12px;border-bottom:1px solid #e3e8ee;background:#f5f7f9}
.sw-type{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:#56697c}.sw-sub{font-size:12px;color:#56697c;flex:1 1 100%}
.ap-banner{font-size:12.5px;padding:7px 12px;background:#f5f7f9;color:#56697c;border-bottom:1px solid #e3e8ee}
.ap-banner.ok{background:#e6f5ea;color:#1e5e35;font-weight:600}.ap-banner.no{background:#f4f1ee;color:#5e4a3a}
table.sw-fields{border:0;border-radius:0;margin:0}.sw-fields td{font-size:13px;padding:8px 12px}.sw-fields td:first-child{color:#56697c;width:40%}
.ap-rec .ap-after{display:none}.ap-rec[data-state=landed] .ap-before{display:none}
.ap-rec[data-state=landed] .ap-after{display:inline;background:#e6f5ea;border-radius:3px;padding:1px 4px;font-weight:600}
.ap-rec.flash .ap-after{animation:apLand 1.8s ease-out}.ap-rec.flash .ap-banner{animation:apLand 1.8s ease-out}
@keyframes apLand{0%{background:#ffe08a}100%{background:#e6f5ea}}@keyframes apPulse{0%{background:#fff4d6}100%{background:transparent}}
.sw-foot{font-size:11.5px;color:#56697c;margin:0;padding:8px 12px;border-top:1px solid #e3e8ee}
.ap-box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin-top:12px}.ap-box h4{margin:2px 0 6px}
.ap-stuck,.ap-mini{margin:0 0 4px;padding-left:18px;font-size:12.5px}.ap-stuck li,.ap-mini li{margin:3px 0}.ap-empty{font-size:12.5px;margin:0}
@media (max-width:1000px){.ap-grid{grid-template-columns:1fr}.ap-proof{grid-template-columns:1fr}}
.ap-dl{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:4px 0 10px}.ap-dlmsg{font-size:13px;color:var(--ink2)}.ap-dlmsg:empty{display:none}
.dec-h{font-size:14px;margin:16px 0 4px}.lastrun{margin:10px 0 8px;font-size:13px;color:var(--ink2)}.lastrun b{color:var(--ink)}
.roles{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:4px 14px 10px;margin:10px 0 6px}.roles h2{margin-top:10px}
.role{padding:5px 0;border-top:1px solid var(--line)}.role b{display:inline-block;min-width:170px}.role a{color:var(--accent)}
.pm-now{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 12px;max-width:980px}.pm-terms{margin:6px 0;padding-left:18px}
.tlc{min-width:150px}.tl{position:relative;height:12px;margin-top:4px;background:var(--soft);border-radius:6px}
.tl i{position:absolute;top:0;height:12px}.tl-bar{border-radius:6px;opacity:.55}.tl-bar.late{background:var(--crit)}.tl-bar.early{background:var(--good)}
.tl-base{width:10px;margin-left:-5px;border:2px solid var(--ink2);border-radius:6px;background:var(--card);box-sizing:border-box}
.tl-dot{width:10px;margin-left:-5px;border-radius:6px;background:var(--accent)}
.pm-path{font-size:11px;color:var(--ink2)}.calls-pick label{margin-right:14px}.calls-filled{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:8px 0;max-height:520px;overflow:auto}.callcard,.callfill{padding:6px 0;border-top:1px solid var(--line)}.callsub{padding-left:14px;color:var(--ink2)}.calltitle{color:var(--ink2)}.callgroup{margin:14px 0 4px;font-size:14px}.turn-rep td:last-child{font-weight:500}mark{background:#fff2b3}.flagc .n{color:var(--crit);font-weight:600}.pm-grid{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:10px;align-items:start}
.heat{font-weight:700;white-space:nowrap}.heat-Hot{color:#b4441f}.heat-Warm{color:#9a6a00}.heat-Cold{color:#2f5f8a}.heat-Closed,.heat-Merge{color:#6b6a65}.out-two{display:flex;gap:18px;flex-wrap:wrap}.out-two table{flex:1 1 320px}
.pm-box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 12px}.pm-list{margin:6px 0 0;padding-left:18px}
@media (max-width:1000px){.pm-grid{grid-template-columns:1fr}}
@media (max-width:760px){html,body{max-width:100%;overflow-x:hidden}header{padding:12px 12px 0}main{padding:6px 12px 40px}nav{flex-wrap:wrap}nav button{padding:7px 9px}table{display:block;max-width:100%;overflow-x:auto}.calls-pick label{display:block;margin:4px 0}.calls-pick select,.calls-pick input{max-width:100%}.top{display:block}.stamp{margin-top:4px}section[data-tab="map"]{overflow-x:auto}}
"""

JS = """
(function(){
  var errs=0;window.addEventListener('error',function(){errs++;document.body.setAttribute('data-errors',String(errs));});
  var sections=[].slice.call(document.querySelectorAll('section[data-tab]')),buttons=[].slice.call(document.querySelectorAll('nav button'));
  function show(id){sections.forEach(function(s){s.classList.toggle('on',s.getAttribute('data-tab')===id);});
    buttons.forEach(function(b){b.setAttribute('aria-selected',b.getAttribute('data-for')===id?'true':'false');});}
  buttons.forEach(function(b){b.addEventListener('click',function(){show(b.getAttribute('data-for'));history.replaceState(null,'','#tab='+b.getAttribute('data-for'));});});
  var ev=JSON.parse(document.getElementById('replay-data').textContent),vs=JSON.parse(document.getElementById('replay-vendors').textContent),
      acts=JSON.parse(document.getElementById('replay-acts').textContent),slider=document.getElementById('step'),timer=null;
  slider.max=String(ev.length);
  // 12/18: the Map tab plays the same rows on the diagram (boxes found by their own labels; the diagram's markup never changes)
  var mapSec=document.querySelector('section[data-tab="map"]'),dg=mapSec?mapSec.querySelector('.dg'):null,
      mplay=document.getElementById('mplay'),mstep=document.getElementById('mstep'),hd=document.querySelector('header'),
      skillOf={intake:'/intake',chase_draft:'/chase',route_packet:'/route'};
  acts.forEach(function(a){skillOf[a.action]=a.skill;});
  if(dg&&mstep){
    [].forEach.call(dg.querySelectorAll('.dg-box .dg-skill'),function(s){var b=s.parentNode,k=s.textContent.trim();b.setAttribute('data-mp',k);
      var a=b.nextElementSibling,p=a&&a.nextElementSibling;if(p&&p.classList.contains('dg-pp'))p.setAttribute('data-mp','after:'+k);});
    [].forEach.call(dg.querySelectorAll('.dg-ctrl b'),function(b){var t=b.textContent.trim();
      if(t==='A second AI, the checker')b.parentNode.setAttribute('data-mp','checker');if(t==='Audit log')b.parentNode.setAttribute('data-mp','audit');});
    var pw=dg.querySelector('.dg-box.dg-in');if(pw)pw.setAttribute('data-mp','paperwork');
    mstep.max=String(ev.length);}
  function keyOf(e){if(e.action==='checker_review')return 'checker';var s=skillOf[e.action];return s&&dg&&dg.querySelector('[data-mp="'+s+'"]')?s:null;}
  function mapRender(n){if(!dg||!mstep)return;
    [].forEach.call(dg.querySelectorAll('[data-mp-state]'),function(x){x.removeAttribute('data-mp-state');x.removeAttribute('data-mp-runs');});
    [].forEach.call(dg.querySelectorAll('.mp-badge'),function(x){x.parentNode.removeChild(x);});
    var runs={},off=0,i,k,waits=0,last=n>0?ev[n-1]:null,lk=last?keyOf(last):null;
    for(i=0;i<n;i++){k=keyOf(ev[i]);if(k)runs[k]=(runs[k]||0)+1;else off++;}
    function mark(key,state,cnt,txt){var x=dg.querySelector('[data-mp="'+key+'"]');if(!x)return;x.setAttribute('data-mp-state',state);x.setAttribute('data-mp-runs',String(cnt));
      if(txt){var b=document.createElement('span');b.className='mp-badge';b.textContent=txt;x.appendChild(b);}}
    Object.keys(runs).forEach(function(k){mark(k,k===lk?'now':'done',runs[k],(k==='checker'?'reviews: ':'rows: ')+runs[k]);
      if(k!=='checker'&&dg.querySelector('[data-mp="after:'+k+'"]')){mark('after:'+k,'wait',runs[k],'waiting: '+runs[k]);waits+=runs[k];}});
    if(runs['/intake'])mark('paperwork','done',runs['/intake'],null);
    if(n>0)mark('audit','done',n,'rows: '+n);
    dg.setAttribute('data-mp-on',n>0?'1':'0');
    var st=document.getElementById('mapplay');st.setAttribute('data-mp-row',String(n));st.setAttribute('data-mp-off',String(off));
    st.style.top=(hd&&getComputedStyle(hd).position==='sticky'?hd.offsetHeight:0)+'px';
    mstep.value=String(n);document.getElementById('mlabel').textContent='Row '+n+' of '+ev.length;
    var who=lk&&lk!=='checker'?dg.querySelector('[data-mp="after:'+lk+'"] .dg-who'):null;
    document.getElementById('mnow').innerHTML=!last?'Before the first row: nothing has run yet. Press play to light up each step as it writes its row in the audit log.':
      ('<b>'+esc(last.t.replace('T',' '))+'</b> \\u00b7 '+esc(last.actor)+' \\u00b7 <code>'+esc(last.action)+'</code> \\u00b7 '+esc(last.subject)+' \\u2192 '+esc(last.result)+'<br>'
       +(lk==='checker'?'On the map: the checker, a second AI that can only read, reviewed the work.':
         lk?('On the map: <code>'+esc(lk)+'</code> wrote this row'+(who?', and what it built now waits on a person: <b>'+esc(who.textContent)+'</b>':'')+'.'):
         'Not drawn on the map: an exceptions step (<code>'+esc(skillOf[last.action]||last.action)+'</code>), shown on the Audit log tab.'));
    document.getElementById('mcount').textContent='AI steps run: '+(n-off-(runs.checker||0))+' \\u00b7 handed to a person: '+waits+' \\u00b7 checker reviews: '+(runs.checker||0)
      +' \\u00b7 exception rows (not drawn): '+off+' \\u00b7 sent, signed, ordered, or paid by the AI: 0';}
  function onMap(){return mapSec&&mapSec.classList.contains('on');}
  function syncPlay(){if(mplay)mplay.innerHTML=timer?'\\u275a\\u275a Pause':'\\u25b6 Play the run on the map';}
  function stateAt(n){var st={v:{},a:{},drafts:0,packets:0,reviews:0};
    vs.forEach(function(v){st.v[v.slug]={status:'SUBMITTED',draft:false,packet:false};});
    for(var i=0;i<n;i++){var e=ev[i];
      if(e.log==='onb'){var v=st.v[e.subject];
        if(e.action==='intake'){var m=/status (\\w+)/.exec(e.detail);if(v&&m)v.status=m[1];}
        else if(e.action==='chase_draft'){if(v)v.draft=true;st.drafts++;}
        else if(e.action==='route_packet'){if(v)v.packet=true;st.packets++;}
        else if(e.action==='checker_review'){st.reviews++;}}
      else{if(e.action==='checker_review')st.reviews++;else st.a[e.action]=e.result;}}
    return st;}
  var label={SUBMITTED:'SUBMITTED',READY:'READY',HOLD:'HOLD',BLOCKED:'BLOCKED'},icon={SUBMITTED:'\\u2022',READY:'\\u2713',HOLD:'\\u275a\\u275a',BLOCKED:'\\u2715'};
  function chip(s){return '<span class="chip st-'+s+'"><i aria-hidden="true">'+icon[s]+'</i>'+label[s]+'</span>';}
  function esc(t){return String(t).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function render(n){var st=stateAt(n),last=n>0?ev[n-1]:null;
    document.getElementById('rvendors').innerHTML=vs.map(function(v){var s=st.v[v.slug],b=[];if(s.draft)b.push('follow-up drafted, not sent');if(s.packet)b.push('packet built, unsigned');
      return '<div class="rc'+(last&&last.subject===v.slug?' flash':'')+'" data-rv="'+v.slug+'" data-status="'+s.status+'"><div>'+esc(v.name)+'</div>'+chip(s.status)+'<div class="badges">'+b.join(' \\u00b7 ')+'</div></div>';}).join('');
    document.getElementById('racts').innerHTML=acts.map(function(a){var r=st.a[a.action];
      return '<div class="rc'+(last&&last.action===a.action?' flash':'')+'" data-ra="'+a.action+'" data-done="'+(r!==undefined?'1':'0')+'"><div><code>'+a.skill+'</code> '+esc(a.name)+'</div><div class="badges">'+(r!==undefined?esc(r):'not run yet')+'</div></div>';}).join('');
    document.getElementById('steplabel').textContent='Row '+n+' of '+ev.length;
    document.getElementById('nowevent').innerHTML=last?('<b>'+esc(last.t.replace('T',' '))+'</b> \\u00b7 '+esc(last.actor)+' \\u00b7 <code>'+esc(last.action)+'</code> \\u00b7 '+esc(last.subject)+' \\u2192 '+esc(last.result)):('Before the first row: '+vs.length+' vendors have sent paperwork; nothing has been reviewed yet.');
    document.getElementById('rcount').textContent='Follow-ups drafted: '+st.drafts+' \\u00b7 approval packets built: '+st.packets+' \\u00b7 checker reviews: '+st.reviews+' \\u00b7 sent, signed, ordered, or paid by the AI: 0';
    slider.value=String(n);document.getElementById('replay').setAttribute('data-rstep',String(n));mapRender(n);}
  slider.addEventListener('input',function(){stop();render(parseInt(slider.value,10));});
  function stop(){if(timer){clearInterval(timer);timer=null;document.getElementById('play').innerHTML='\\u25b6 Play';}syncPlay();}
  document.getElementById('play').addEventListener('click',function(){if(timer){stop();return;}var n=parseInt(slider.value,10);if(n>=ev.length)n=0;render(n);
    this.innerHTML='\\u275a\\u275a Pause';timer=setInterval(function(){n++;render(n);if(n>=ev.length)stop();},onMap()?900:280);syncPlay();});
  if(mplay)mplay.addEventListener('click',function(){document.getElementById('play').click();});
  if(mstep)mstep.addEventListener('input',function(){stop();render(parseInt(mstep.value,10));});
  var tomap=document.getElementById('tomap');
  if(tomap)tomap.addEventListener('click',function(){show('map');history.replaceState(null,'','#tab=map&replay='+slider.value);mapRender(parseInt(slider.value,10));window.scrollTo(0,0);});
  function fromHash(){var h=location.hash.replace('#','');var m=/(?:^|&)tab=(\\w+)/.exec(h),r=/(?:^|&)replay=(\\d+)/.exec(h);
    if(r){show(m&&m[1]==='map'?'map':'audit');render(Math.min(parseInt(r[1],10),ev.length));}else{show(m?m[1]:'overview');render(0);}}
  window.addEventListener('hashchange',fromHash);fromHash();
  document.body.setAttribute('data-rendered',String(sections.length));
})();
(function(){
  var sec=document.querySelector('section[data-tab="byhand"]');if(!sec)return;
  function num(k){var e=sec.querySelector('[data-k="'+k+'"]');return e?parseInt(e.textContent.replace(/[^0-9]/g,''),10):0;}
  function set(k,v){[].forEach.call(sec.querySelectorAll('[data-k="'+k+'"]'),function(e){e.textContent=v.toLocaleString('en-US');});}
  function rnd(x){return Math.floor(x+0.5);}
  var inputs=[].slice.call(sec.querySelectorAll('input[data-min]')),counts={};
  inputs.forEach(function(i){var t=i.getAttribute('data-min');counts[t]={h:num('bh.t.'+t+'.h'),s:num('bh.t.'+t+'.s')};});
  function calc(){var tot={h:0,s:0};
    inputs.forEach(function(i){var t=i.getAttribute('data-min'),m=parseFloat(i.value);if(!(m>=0))m=0;
      ['h','s'].forEach(function(sd){var v=rnd(counts[t][sd]*m);set('bh.m.'+t+'.'+sd,v);tot[sd]+=v;});});
    ['h','s'].forEach(function(sd){set('bh.min.'+sd,tot[sd]);set('bh.hours.'+sd,rnd(tot[sd]/60));});
    sec.setAttribute('data-bh-js','1');}
  inputs.forEach(function(i){i.addEventListener('input',calc);});calc();
})();
"""


APPROVE_JS = r"""
(function(){
  var sec=document.querySelector('section[data-tab="approve"]');if(!sec)return;
  var KEY='palmquay-approve-demo-v1',mem=null;
  function fresh(){return {runs:0,seen:[],decided:{},log:[],last:null};}
  function load(){try{var t=window.localStorage.getItem(KEY);return t?JSON.parse(t):null;}catch(e){return mem;}}
  function save(){mem=JSON.parse(JSON.stringify(st));try{window.localStorage.setItem(KEY,JSON.stringify(st));}catch(e){}}
  function q(s,r){return (r||document).querySelector(s);}
  function qa(s,r){return [].slice.call((r||document).querySelectorAll(s));}
  function esc(t){return String(t).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function p2(n){return (n<10?'0':'')+n;}
  function stamp(d){d=d||new Date();
    return d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate())+' '+p2(d.getHours())+':'+p2(d.getMinutes())+':'+p2(d.getSeconds());}
  function offset(d){var o=-d.getTimezoneOffset(),s=o<0?'-':'+';o=Math.abs(o);return s+p2(Math.floor(o/60))+':'+p2(o%60);}
  var cards=qa('[data-ap-card]',sec),queue=q('[data-ap-queue]',sec),done=q('[data-ap-decided]',sec),runout=q('[data-ap-runout]',sec),
      msg=q('[data-ap-msg]',sec),stuck=q('[data-ap-stuck]',sec),mini=q('[data-ap-mini]',sec),logbody=q('[data-ap-logbody]'),info={},order=[];
  cards.forEach(function(c){var id=c.getAttribute('data-ap-card');order.push(id);
    info[id]={el:c,fp:c.getAttribute('data-fp'),who:c.getAttribute('data-decider'),role:c.getAttribute('data-role'),title:c.getAttribute('data-title'),
      subject:c.getAttribute('data-subject'),since:c.getAttribute('data-since'),change:c.getAttribute('data-change'),rec:q('[data-ap-rec="'+id+'"]',sec)};});
  var st=load(),sel=null,flash=null;
  if(!st||!st.decided||!st.seen||!st.log)st=fresh();
  function decision(id){return st.decided[info[id].fp]||null;}
  // The check runs again on the same records. Each problem carries a fingerprint made from its files, fields, and values;
  // one this browser already decided is skipped, so it never comes back. A changed record makes a new fingerprint, and shows as new.
  function scan(){var n={found:order.length,neu:0,decided:0,waiting:0};
    order.forEach(function(id){var fp=info[id].fp;if(st.decided[fp]){n.decided++;return;}
      if(st.seen.indexOf(fp)<0){st.seen.push(fp);n.neu++;}n.waiting++;});
    st.runs++;n.run=st.runs;st.last=n;save();}
  function showRun(){var n=st.last||{found:0,neu:0,decided:0,waiting:0,run:0};
    ['found','neu','decided','waiting','run'].forEach(function(x){runout.setAttribute('data-'+(x==='neu'?'new':x),String(n[x]));});
    runout.innerHTML=n.run<=1?('<b>Check run '+n.run+'</b> on the sample records: '+n.found+' problems found, '+n.neu+' new. Each one waits for the person named on its card.')
      :('<b>Check run '+n.run+'</b> on the same records: '+n.found+' found · <b>'+n.neu+' new</b> · <b>'+n.decided+' already decided</b>, skipped so nobody is asked again · '
        +n.waiting+' still waiting on a person');}
  function place(box,ids){var cur=[].slice.call(box.children).filter(function(x){return x.hasAttribute('data-ap-card');}).map(function(x){return x.getAttribute('data-ap-card');});
    if(cur.join()!==ids.join())ids.forEach(function(id){box.appendChild(info[id].el);});}
  function render(){
    var pend=order.filter(function(id){return !decision(id);}),dec=order.filter(function(id){return !!decision(id);});
    if(!sel||!info[sel])sel=pend[0]||order[0];
    dec.sort(function(a,b){return decision(a).at<decision(b).at?-1:decision(a).at>decision(b).at?1:0;});
    place(queue,pend);place(done,dec);
    var none=q('[data-ap-none]',sec);if(none){none.hidden=pend.length>0;queue.appendChild(none);}
    order.forEach(function(id){var c=info[id],d=decision(id),el=c.el;
      el.setAttribute('data-state',d?d.action:'pending');el.classList.toggle('on',id===sel);
      if(d)q('.ap-rejectbox',el).hidden=true;
      q('[data-ap-outcome]',el).innerHTML=d?((d.action==='approved'?'<span class="ap-ok">✓ Approved</span> by ':'<span class="ap-no">✕ Rejected</span> by ')+esc(d.by)+' · '+esc(d.at)
        +(d.why?' · reason: “'+esc(d.why)+'”':'')):'';
      q('[data-ap-outcome]',el).title=d?'Fingerprint '+c.fp+': if the same problem shows up again, it is skipped':'';
      var r=c.rec;if(!r)return;
      r.setAttribute('data-state',d&&d.action==='approved'?'landed':'typed');r.hidden=id!==sel;r.classList.toggle('flash',id===flash);
      var bn=q('[data-ap-banner]',r);
      bn.className='ap-banner'+(d?(d.action==='approved'?' ok':' no'):'');
      bn.innerHTML=d?(d.action==='approved'?'✓ Updated '+esc(d.at)+' by '+esc(d.by)+'. The change is in the audit log.'
        :'Rejected '+esc(d.at)+' by '+esc(d.by)+'. The record was left as typed. Reason: “'+esc(d.why)+'”')
        :'As typed from the paperwork. Nothing changes until '+esc(c.who)+' decides.';});
    q('[data-ap-count]',sec).textContent=String(pend.length);q('[data-ap-dcount]',sec).textContent=String(dec.length);
    stuck.innerHTML=pend.map(function(id){var c=info[id];return '<li><b>'+esc(c.who)+'</b>, '+esc(c.role)+': '+esc(c.title)+' <span class="muted">(waiting since '+esc(c.since)+')</span></li>';}).join('');
    q('[data-ap-stuck-none]',sec).hidden=pend.length>0;
    var rows=st.log;
    if(logbody)logbody.innerHTML=rows.length?rows.map(function(r){return '<tr data-ap-row><td class="nowrap">'+esc(r.at)+'</td><td>'+esc(r.who)+'</td><td>'+esc(r.subject)
      +'</td><td>'+esc(r.action)+'</td><td>'+esc(r.result)+'</td><td class="muted small">'+esc(r.detail)+'</td></tr>';}).join('')
      :'<tr class="ap-empty"><td colspan="6" class="muted">No decisions yet. Approve or reject a card on the Approve and watch it land tab, and its row appears here.</td></tr>';
    mini.innerHTML=rows.length?rows.slice(-3).reverse().map(function(r){return '<li><span class="muted">'+esc(r.at.slice(11))+'</span> '+esc(r.who)+' · <code>'+esc(r.action)+'</code> · '+esc(r.subject)+'</li>';}).join('')
      :'<li class="muted">No decisions yet.</li>';
    showRun();flash=null;}
  function decide(id,action,why){var c=info[id];if(decision(id))return;var now=new Date(),at=stamp(now);
    st.decided[c.fp]={id:id,action:action,why:why||'',at:at,by:c.who+', '+c.role};
    st.log.push({at:at,who:c.who+', '+c.role,subject:c.subject,action:action==='approved'?'approve_fix':'reject_fix',
      result:action==='approved'?'Record updated':'Record left as typed',detail:action==='approved'?c.change:'Reason: '+why,
      card:id,fp:c.fp,why:why||'',off:offset(now)});
    save();sel=id;flash=id;msg.textContent='';render();}
  cards.forEach(function(el){var id=el.getAttribute('data-ap-card'),box=q('.ap-rejectbox',el),reason=q('[data-ap-reason]',el);
    el.addEventListener('click',function(e){if(e.target.closest('button,textarea,a'))return;sel=id;render();});
    el.addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&e.target===el){e.preventDefault();sel=id;render();}});
    q('[data-ap-approve]',el).addEventListener('click',function(){decide(id,'approved','');});
    q('[data-ap-reject]',el).addEventListener('click',function(){sel=id;render();box.hidden=false;reason.focus();});
    q('[data-ap-cancel]',el).addEventListener('click',function(){box.hidden=true;reason.classList.remove('err');q('.ap-err',el).textContent='';msg.textContent='';});
    q('[data-ap-confirm]',el).addEventListener('click',function(){var why=reason.value.trim();
      if(!why){reason.classList.add('err');msg.textContent='A reject needs a reason. Write it in the box under the card, then confirm: it goes in the audit log.';
        q('.ap-err',el).textContent='Write a reason first: it goes in the audit log.';return;}
      reason.classList.remove('err');q('.ap-err',el).textContent='';decide(id,'rejected',why);});});
  q('[data-ap-run]',sec).addEventListener('click',function(){scan();msg.textContent='';render();
    runout.classList.remove('pulse');void runout.offsetWidth;runout.classList.add('pulse');});
  q('[data-ap-reset]',sec).addEventListener('click',function(){st=fresh();sel=null;msg.textContent='';
    qa('.ap-rejectbox',sec).forEach(function(b){b.hidden=true;});qa('.ap-err',sec).forEach(function(e){e.textContent='';});qa('[data-ap-reason]',sec).forEach(function(t){t.value='';t.classList.remove('err');});
    scan();render();});
  // 12/18: Download decisions (Audit log tab). The rows of the table above as a dated file, palmquay-decisions-YYYY-MM-DD-HHMMSS.json,
  // for python -I -X utf8 tools/decisions.py import <file>. Rows saved before 12/18 carry no card or fingerprint: found in st.decided.
  function exportRows(){return st.log.map(function(r){var id=r.card,fp=r.fp;
      if(!id)Object.keys(st.decided).forEach(function(k){var x=st.decided[k];if(x.at===r.at&&x.by===r.who){id=x.id;fp=k;}});
      var why=r.why!==undefined?r.why:String(r.detail||'').replace(/^Reason: /,'');
      return {time:String(r.at).replace(' ','T'),utc_offset:r.off||'',approver:r.who,card:id||'',card_title:id&&info[id]?info[id].title:'',
        subject:r.subject,fingerprint:fp||'',decision:r.action==='approve_fix'?'approved':'rejected',
        reason:(r.action==='reject_fix'?why:''),change:r.action==='approve_fix'?r.detail:''};});}
  var dl=q('[data-ap-download]'),dlmsg=q('[data-ap-dlmsg]');
  if(dl)dl.addEventListener('click',function(){
    if(!st.log.length){dlmsg.textContent='No decisions to download yet. Approve or reject a card on the Approve and watch it land tab first.';return;}
    var now=new Date(),name='palmquay-decisions-'+stamp(now).replace(' ','-').replace(/:/g,'')+'.json',rows=exportRows();
    var file={format:'palmquay-page-decisions',version:1,exported:stamp(now).replace(' ','T')+offset(now),
      page:location.protocol==='file:'?'a copy of the dashboard on this computer':'the hosted dashboard',
      note:'Decisions made on the Approve and watch it land tab (working demo, sample records). Next: python -I -X utf8 tools/decisions.py import <this file>',
      rows:rows};
    var blob=new Blob([JSON.stringify(file,null,1)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download=name;a.hidden=true;document.body.appendChild(a);a.click();document.body.removeChild(a);
    setTimeout(function(){URL.revokeObjectURL(url);},5000);
    dlmsg.textContent='Downloaded '+name+' with '+rows.length+' decision'+(rows.length===1?'':'s')+'. Next: run the import, so the system logs '
      +(rows.length===1?'it':'each one')+' with the time, the card, and the name on the card.';});
  if(!st.runs)scan();
  render();sec.setAttribute('data-ap-js','1');
})();
"""


# ------------------------------------------------------------- Phase 4a: the Project tab and Start here by role (12/1) -------------------------------------------------------------
# 12/1 (the author: build Palmquay out to cover every lane he applies to; project management first, D493). Reads only
# projects/unit-4b/pm/pm.json (written by tools/pm.py from the records) and company/pm-rules.json. Every value it shows is a
# data-pm span with its path into pm.json, and every quote a data-src span; tests/check_phase4a.py Q6 compares each one.
PM_STATE_CLS = {"DONE": "DONE", "ON_TRACK": "OK", "AT_RISK": "HOLD", "LATE": "FAIL", "ON_HOLD": "HOLD", "WAITING": "WAITING",
                "NOT_READY": "BLOCKED", "PASSED": "PASS", "IN_PROGRESS": "WAITING", "HELD": "HOLD", "READY": "READY",
                "PASSED_WITH_EXCEPTION": "HOLD", "RED": "FAIL", "AMBER": "HOLD", "GREEN": "PASS", "AWAITING_APPROVAL": "WAITING"}
PM_ICON = {"DONE": "&#10003;", "OK": "&#10003;", "PASS": "&#10003;", "READY": "&#10003;", "HOLD": "&#10074;&#10074;", "WAITING": "&#8230;",
           "FAIL": "!", "BLOCKED": "&#10005;"}


def pv(path_, value):
    """A value from pm.json, tagged with its path so the check can find it."""
    if isinstance(value, int) and not isinstance(value, bool):
        shown = f"{value:+d}" if path_.endswith(".slip") and value else (f"${value:,}" if path_.split(".")[-1] in ("budget", "order_total", "left", "tier_max", "cost_change", "new_total", "over_budget_by") else f"{value:,}")
    else:
        shown = str(value)
    return f'<span class="n" data-pm="{path_}">{E(shown)}</span>'


def pm_chip(path_, state):
    cls = PM_STATE_CLS.get(state, "SUBMITTED")
    return f'<span class="chip st-{cls}"><i aria-hidden="true">{PM_ICON.get(cls, "&#8226;")}</i>{pv(path_, state)}</span>'


def pm_file(rel):
    return f'<code class="pm-path" data-file="{rel}">{E(rel)}</code>'


def pm_bar(r, start, span):
    """A small timeline: a hollow mark at the baseline, a dot at the actual or forecast date, a bar between them."""
    if not r["baseline"] and not r["date"]:
        return ""
    pos = lambda d: max(0.0, min(100.0, (dt.date.fromisoformat(d) - start).days / span * 100))
    b, a = (pos(r["baseline"]) if r["baseline"] else None), (pos(r["date"]) if r["date"] else None)
    parts = []
    if b is not None and a is not None and a != b:
        lo, hi = min(a, b), max(a, b)
        parts.append(f'<i class="tl-bar {"late" if a > b else "early"}" style="left:{lo:.1f}%;width:{hi - lo:.1f}%"></i>')
    if b is not None:
        parts.append(f'<i class="tl-base" style="left:{b:.1f}%" title="baseline"></i>')
    if a is not None:
        parts.append(f'<i class="tl-dot" style="left:{a:.1f}%" title="actual or forecast"></i>')
    return '<div class="tl" aria-hidden="true">' + "".join(parts) + "</div>"


def project_tab():
    f = path("projects", PROJECT, "pm", "pm.json")
    if not os.path.exists(f):
        return "<h2>Project</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 tools/pm.py</code>.</p>"
    pm = jread("projects", PROJECT, "pm", "pm.json")
    pr = jread("company", "pm-rules.json")
    c = pm["charter"]
    inst = next(r for r in pm["schedule"] if r["what"] == "Both rooms installed")
    n_pass = sum(1 for g in pm["gates"] if g["state"] == "PASSED")
    n_exc = sum(1 for g in pm["gates"] if g["state"] == "PASSED_WITH_EXCEPTION")
    head = ('<h2>Unit 4B, run as a project</h2><p class="lead">The same furnishing work as the Buying tab, reported the way a project manager '
            'would: a weekly status report first, then the change log, the charter, the dates against the plan, what could go wrong, who does what, '
            'and five checkpoints where a named person signs off. The AI drafts all of it from the sample records and redraws it each time '
            '<code>tools/pm.py</code> runs; it signs nothing.</p>'
            f'<p class="pm-now"><b>A frozen scenario.</b> The story stops at the status date, {pv("status_date", pm["status_date"])}, the latest date in the records. '
            f'Nothing after it happens, so the install date ({pv("charter.install_by", c["install_by"])}) never arrives here. On that date: '
            f'{pv("received_lines", pm["received_lines"])} of {pv("order_lines", pm["order_lines"])} order lines received; install forecast '
            f'{pv("schedule." + inst["id"] + ".date", inst["date"])} ({pv("schedule." + inst["id"] + ".slip", inst["slip"])} days); '
            f'{n_pass} gate passed, {n_exc} passed with an exception; {len(pm["open_decisions"])} open items wait on people at gate G4.</p>')
    # status report
    rrows = "".join(f'<tr><th>{E(a.capitalize())}</th><td>{pm_chip("rag." + a + ".state", pm["rag"][a]["state"])}</td><td>{E(pm["rag"][a]["why"])}</td></tr>'
                    for a in ("schedule", "budget", "scope", "overall"))
    rules_rag = "; ".join(f"{E(a)}: " + ", ".join(f"{E(s)} when {E(w)}" for s, w in pr["rag"][a]) for a in ("schedule", "budget", "scope"))
    owner = {"CR-001": pr["roles"]["project_manager"], "T1": pr["roles"]["project_manager"], "T2": pr["roles"]["project_manager"]}
    held = [x for x in pm["open_decisions"] if x.startswith("INV-")]
    owner.update({h: pr["roles"]["budget_owner"] for h in held})
    drows = "".join(f'<li>{E(d)}: <b>{E(owner.get(d, pr["roles"]["project_manager"]))}</b></li>' for d in pm["open_decisions"])
    drows += "<li>The charter's sponsor signature (I8, gate G1's exception): <b>" + E(pr["roles"]["sponsor"]) + "</b></li>"
    nrows = "".join(f'<tr><td>{pv("raid." + r["id"] + ".id", r["id"])}</td><td>{E(r["owner"])}</td><td>{E(r["response"])}</td></tr>'
                    for r in pm["raid"] if r["type"] == "Issue" and r["status"].startswith("Open"))
    status = ('<h2>Weekly status report</h2><p class="lead">The first report on record, so there is no earlier week to compare with. '
              f'Each color follows a written rule ({rules_rag}; overall: {E(pr["rag"]["overall"])}).</p>'
              '<div class="pm-grid"><table><thead><tr><th>Area</th><th>RAG</th><th>Why</th></tr></thead><tbody>' + rrows + '</tbody></table>'
              f'<div class="pm-box"><b>Decisions needed</b><ul class="pm-list">{drows}</ul></div></div>'
              '<h4>Next steps on open issues</h4><table><thead><tr><th>ID</th><th>Owner</th><th>Next step</th></tr></thead><tbody>' + nrows + '</tbody></table>')
    ch = []
    for x in pm["change_log"]:
        p_ = "change_log." + x["id"]
        ch.append(f'<tr><td>{pv(p_ + ".id", x["id"])}</td><td class="nowrap">{pv(p_ + ".raised", x["raised"])}</td><td>{ident(x["old_sku"])} to {ident(x["new_sku"])}</td>'
                  f'<td>{E(x["why"])}</td><td>+{pv(p_ + ".cost_change", x["cost_change"])}: total {pv(p_ + ".new_total", x["new_total"])}, '
                  f'{pv(p_ + ".over_budget_by", x["over_budget_by"])} over</td><td class="nowrap">{pv(p_ + ".old_date", x["old_date"])} to {pv(p_ + ".new_date", x["new_date"])}</td>'
                  f'<td>{pv(p_ + ".decides", x["decides"])}</td><td>{pm_chip(p_ + ".status", x["status"])}</td><td class="muted">{E(x["note"])}</td></tr>')
    change = ('<h2>Change log</h2><p class="lead">Every change to the approved order, with what it does to cost and dates and who decides. '
              'The baseline is order PQ-1042 as Dana Reyes approved it on ' + pv("charter.order_approved", c["order_approved"]) + '; it changes only when a person approves a change.</p>'
              '<table><thead><tr><th>ID</th><th>Raised</th><th>Change</th><th>Why</th><th>Cost</th><th>Delivery</th><th>Decides</th><th>Status</th><th>Note</th></tr></thead><tbody>'
              + "".join(ch) + "</tbody></table>" + f'<p class="muted">File: {pm_file("projects/unit-4b/pm/status.md")}</p>')
    # charter
    crow = [("Purpose", E(pm["purpose"]) + " Must have: " + q("projects/unit-4b/request.md", pm["must_have"]) + "."),
            ("Sponsor (signs the charter)", f'{pv("charter.sponsor", c["sponsor"])}, {E(pr["roles"]["sponsor"])}. Signature: <span class="muted">blank (RAID I8)</span>'),
            ("Project manager", f'{pv("charter.project_manager", c["project_manager"])}, {E(pr["roles"]["project_manager"])}'),
            ("Budget", f'{pv("charter.budget", c["budget"])} on {pv("charter.budget_line", c["budget_line"])}, owned by {pv("charter.budget_owner", c["budget_owner"])}; '
                       f'the order is {pv("charter.order_total", c["order_total"])}, leaving {pv("charter.left", c["left"])}'),
            ("Dates", f'requested {pv("charter.request_date", c["request_date"])}; order approved {pv("charter.order_approved", c["order_approved"])}; '
                      f'install by {pv("charter.install_by", c["install_by"])}'),
            ("Scope", f'in: the {pv("charter.plan_lines", c["plan_lines"])} lines of the design plan from {pv("charter.suppliers", c["suppliers"])} approved suppliers; '
                      'out: anything not on the plan'),
            ("Approval", f'{E(", ".join(c["approval_tier_signers"]))} (the order is in the tier up to {pv("charter.tier_max", c["tier_max"])})'),
            ("File", pm_file("projects/unit-4b/pm/charter.md"))]
    charter = ('<h2>Charter</h2><p class="lead">A charter should authorize the work before it starts. This one was written for the file after the '
               'order was approved, so the missing signature is logged as an issue (I8) and gate G1 passes only with that exception.</p>'
               '<table><tbody>' + "".join(f"<tr><th>{E(a)}</th><td>{b}</td></tr>" for a, b in crow) + "</tbody></table>")
    # schedule
    dates = [r[x] for r in pm["schedule"] for x in ("baseline", "date") if r[x]]
    start = dt.date.fromisoformat(min(dates))
    span = max(1, (dt.date.fromisoformat(max(dates)) - start).days)
    srows = []
    for r in pm["schedule"]:
        p_ = "schedule." + r["id"]
        what = E(r["what"]) + (f" {ident(r['sku'])}" if r["sku"] else "")
        srows.append(f'<tr><td>{pv(p_ + ".id", r["id"])}</td><td>{what}</td><td class="nowrap">{pv(p_ + ".baseline", r["baseline"]) if r["baseline"] else ""}</td>'
                     f'<td class="nowrap">{pv(p_ + ".date", r["date"]) if r["date"] else ""}</td>'
                     f'<td class="num">{pv(p_ + ".slip", r["slip"]) if r["slip"] is not None else ""}</td><td>{pm_chip(p_ + ".state", r["state"])}</td>'
                     f'<td class="tlc">{pm_bar(r, start, span)}</td><td class="muted">{E(r["note"])}</td></tr>')
    legend = "; ".join(f"{E(a)}: {E(b)}" for a, b in pr["delivery_states"])
    schedule = ('<h2>Schedule against the baseline</h2><p class="lead">The baseline is the promised date on order PQ-1042 and the install date on '
                'the request; the actual or forecast date comes from tracking. Slip is days later (+) or earlier (-) than the baseline. '
                f'In the bar, the hollow mark is the baseline and the dot is the actual or forecast date. Delivery states: {legend}. '
                'No float or critical path is worked out: with one install date waiting on every item, the latest delivery is the path.</p>'
                '<table><thead><tr><th>ID</th><th>Milestone</th><th>Baseline</th><th>Actual or forecast</th><th class="num">Slip (days)</th><th>State</th>'
                '<th>Timeline</th><th>Note</th></tr></thead><tbody>' + "".join(srows) + "</tbody></table>"
                + f'<p class="muted">File: {pm_file("projects/unit-4b/pm/schedule.md")}</p>')
    # RAID
    rrows = []
    for r in pm["raid"]:
        p_ = "raid." + r["id"]
        rrows.append(f'<tr><td>{pv(p_ + ".id", r["id"])}</td><td>{pv(p_ + ".type", r["type"])}</td><td class="nowrap">{pv(p_ + ".raised", r["raised"])}</td><td>{E(r["text"])}</td>'
                     f'<td>{pv(p_ + ".owner", r["owner"])}</td><td>{E(r["response"])}</td><td>{pv(p_ + ".status", r["status"])}</td>'
                     f'<td class="muted">{E(", ".join(r["related"]))}</td>'
                     f'<td>{q(r["source"], r["quote"])}<br>{pm_file(r["source"])}</td></tr>')
    counts = {t: sum(1 for r in pm["raid"] if r["type"] == t) for t in ("Risk", "Assumption", "Issue", "Dependency")}
    raid = ('<h2>RAID log</h2><p class="lead">One list of Risks (what might go wrong), Assumptions (what we\'re treating as true), Issues (what is '
            f'going wrong now), and Dependencies (what has to happen first): {counts["Risk"]} risks, {counts["Assumption"]} assumptions, '
            f'{counts["Issue"]} issues, {counts["Dependency"]} dependencies. Each row quotes the record it comes from, word for word, and links the rows '
            'it overlaps with. No likelihood or impact scores: the records give nothing to score them on, so the log doesn\'t guess. '
            f'It has more rows than gate G4\'s {len(pm["open_decisions"])} open items because not every issue waits on a decision.</p>'
            '<table><thead><tr><th>ID</th><th>Type</th><th>Raised</th><th>What</th><th>Owner</th><th>Response</th><th>Status</th><th>Related</th><th>From the record</th></tr></thead><tbody>'
            + "".join(rrows) + "</tbody></table>" + f'<p class="muted">File: {pm_file("projects/unit-4b/pm/raid.md")}</p>')
    # RACI and stakeholders
    roles = pr["raci_roles"]
    xrows = []
    for r in pm["raci"]:
        cells = []
        for role in roles:
            tags = [x for x, ok in (("R", r["R"] == role), ("A", r["A"] == role), ("C", role in r["C"]), ("I", role in r["I"])) if ok]
            cells.append("<td>" + " ".join((f"<b>{t_}</b>" if t_ == "A" else t_) for t_ in tags) + "</td>")
        xrows.append(f'<tr><td>{E(r["deliverable"])}</td>{"".join(cells)}<td>{pv("raci." + r["id"] + ".A", r["A"])}</td></tr>')
    krows = "".join(f'<tr><td>{pv("stakeholders." + s["id"] + ".name", s["name"])}</td><td>{E(s["role"])}</td><td>{E(s["needs"])}</td><td>{E(s["how"])}</td>'
                    f'<td>{" ".join(pm_file(d) for d in s["drafts"]) or "<span class=muted>none on record</span>"}</td><td>{E(s["next"])}</td></tr>' for s in pm["stakeholders"])
    raci = ('<h2>Who does what (RACI) and who hears what</h2><p class="lead">R = Responsible (does the work), A = Accountable (the one person '
            'who answers for it), C = Consulted, I = Informed. Exactly one A per row. The AI is Responsible only for drafts; a person is always the A.</p>'
            '<table><thead><tr><th>Deliverable</th>' + "".join(f"<th>{E(r_)}</th>" for r_ in roles) + '<th>Accountable</th></tr></thead><tbody>' + "".join(xrows) + "</tbody></table>"
            '<h4>Stakeholder register and communications</h4><table><thead><tr><th>Who</th><th>Role</th><th>Needs</th><th>How and how often</th>'
            '<th>Drafted and waiting</th><th>Next</th></tr></thead><tbody>' + krows + "</tbody></table>"
            + f'<p class="muted">File: {pm_file("projects/unit-4b/pm/raci.md")}</p>')
    # gates
    grows = []
    for g in pm["gates"]:
        p_ = "gates." + g["id"]
        ev = " ".join(pm_file(e) for e in g["evidence"])
        grows.append(f'<tr><td>{pv(p_ + ".id", g["id"])}</td><td>{pv(p_ + ".focus_area", g["focus_area"])}</td><td>{E(g["plain"])}</td>'
                     f'<td>{E("; ".join(g["exit"]))}</td><td>{pv(p_ + ".signs", g["signs"])}</td>'
                     f'<td>{pm_chip(p_ + ".state", g["state"])}{(" " + pv(p_ + ".date", g["date"])) if g["date"] else ""}</td>'
                     f'<td>{E(g["note"])}<br>{ev}</td></tr>')
    gates = ('<h2>Phase gates: one checkpoint per focus area</h2><p class="lead">PMI\'s five focus areas (defined under What the project words mean) aren\'t phases, '
             'and Monitoring and Controlling runs alongside Executing; this small project still checks them in order, one checkpoint each. A gate passes when every '
             'exit item is on record, signed where a signature is needed. G1 passes with an exception (no signed charter, RAID I8); G2 counts as passed on the order a '
             'person approved, with no separate gate sign-off.</p>'
             '<table><thead><tr><th>Gate</th><th>Focus area</th><th>The question</th><th>Exit items</th><th>Who signs</th><th>State</th><th>On record</th></tr></thead><tbody>'
             + "".join(grows) + "</tbody></table>"
             + f'<p class="muted">Open items at gate G4: {E("; ".join(pm["open_decisions"]))}. The two single-source reasons sit on one approval request, so they count as one. '
             'The Overview\'s Waiting on people list is longer: it also counts each draft a person sends and each sign-off a person owes on this project\'s records. '
             f'File: {pm_file("projects/unit-4b/pm/gates.md")}</p>')
    lrows = "".join(f'<tr><td>{E(l["id"])}</td><td>{E(l["what"])}</td><td>{E(l["next_time"])}</td><td>{E(", ".join(l["cites"]))}</td></tr>' for l in pm["lessons"])
    lessons = ('<h2>Lessons learned so far</h2><p class="lead">Drafted from the records for the project team to review at close-out; each one cites the RAID rows behind it.</p>'
               '<table><thead><tr><th>ID</th><th>What happened</th><th>Next time</th><th>RAID</th></tr></thead><tbody>' + lrows + "</tbody></table>"
               + f'<p class="muted">File: {pm_file("projects/unit-4b/pm/lessons.md")}</p>')
    terms = "".join(f"<li><b>{E(t)}</b>: {E(d)}</li>" for t, d in pr["terms"].items())
    words = details("What the project words mean", f'<ul class="pm-terms">{terms}</ul>')
    limits = ('<p class="muted">Limits, plainly: the dates are the sample records\' own, and the story stops at the status date. '
              'Every document here is a draft written by <code>tools/pm.py</code>; no project-management software is connected, and every sign-off waits for a person. '
              'The checks prove each number matches the records; they don\'t prove the project calls are right. A person judges those.</p>')
    return head + words + status + change + charter + schedule + raid + raci + gates + lessons + limits


# ------------------------------------------------------------- Phase 4b: the Pipeline tab (12/1) -------------------------------------------------------------
# Reads only crm/out/crm.json (written by crm/crm.py). Every value is a data-crm span with its path into crm.json;
# tests/check_phase4b.py C9 compares each one.
def cv(path_, value, money=False):
    if money:
        shown = f"${value // 100:,}.{value % 100:02d}"
    elif isinstance(value, list):
        shown = ", ".join(map(str, value))
    elif isinstance(value, int):
        shown = f"{value:,}"
    else:
        shown = str(value)
    return f'<span class="n" data-crm="{E(path_)}">{E(shown)}</span>'


def pipeline_tab():
    f = path("crm", "out", "crm.json")
    if not os.path.exists(f):
        return "<h2>Pipeline</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 crm/crm.py</code>.</p>"
    j = jread("crm", "out", "crm.json")
    t, tm = j["totals"], j["team"]
    head = ('<h2>Owner pipeline (CRM)</h2><p class="lead">Palmquay\'s own sales: homeowners it would like to manage. The source of truth is a small '
            f'database ({pm_file("crm/crm.db")}) kept by a plain script, <code>crm/crm.py</code>, with no AI model in it. The {E(tm["sheet_editor_role"])} works in a '
            'spreadsheet exported from it, and edits come back through the same script. A row changed in both places is held for a person, never overwritten. Sample records, frozen at the same status date as '
            f'the Project tab ({cv("status_date", j["status_date"])}).</p>'
            f'<p class="pm-now"><b>Pipeline:</b> {cv("totals.rows", t["rows"])} open deals counted ({cv("totals.doors", t["doors"])} doors), '
            f'{cv("totals.fees", t["fees"], True)} a month in expected management fees, {cv("totals.weighted", t["weighted"], True)} a month weighted by stage. '
            f'Left out of the totals until a person merges them: {cv("totals.skipped", t["skipped"])} (a duplicate and an existing client). '
            f'In onboarding: {len(j["won"])} owners, {cv("won_monthly_total", j["won_monthly_total"], True)} a month once their homes are rented.</p>'
            f'<p class="muted">Why three counts: {len(j["deals"])} leads in all; {t["rows"]} counted (2 wait for a person, a duplicate to merge and an existing client, and 1 is lost); '
            f'{j["hubspot_rows"]} rows in the HubSpot file, which are the {len(j["deals"]) - 2} leads not flagged as a duplicate or an existing client, plus the {len(j["won"])} owners in onboarding.</p>')
    frows = "".join(f'<tr><td>{E(x["id"])}</td><td class="num">{cv("funnel." + x["id"] + ".count", x["count"])}</td>'
                    f'<td class="num">{cv("funnel." + x["id"] + ".fees", x["fees"], True)}</td><td class="num">{cv("funnel." + x["id"] + ".odds", x["odds"])}%</td>'
                    f'<td class="num">{cv("funnel." + x["id"] + ".weighted", x["weighted"], True)}</td></tr>' for x in j["funnel"])
    funnel = ('<h2>By stage</h2><p class="lead">Expected monthly fee = 9% of the expected rent times the doors. '
              f'{E(j["notes"]["qualified_note"])} {E(j["stage_odds_note"])} With a history of won and lost deals, each stage\'s odds would come from '
              'its real conversion rate; 16 sample leads are too few for that, so the odds stay assumptions.</p>'
              '<table><thead><tr><th>Stage</th><th class="num">Deals</th><th class="num">Expected monthly fees</th><th class="num">Odds (assumption)</th>'
              '<th class="num">Weighted</th></tr></thead><tbody>' + frows + '</tbody></table>'
              f'<p class="muted">Lost: {cv("lost.count", j["lost"]["count"])} deal, not counted.</p>'
              '<h4>Forecast categories</h4><p class="lead">' + E(j["notes"]["forecast_note"]) + '</p>'
              '<table><thead><tr><th>Category</th><th>Stages</th><th class="num">Deals</th><th class="num">Expected monthly fees</th></tr></thead><tbody>'
              + "".join(f'<tr><td>{E(x["id"])}</td><td>{E(", ".join(x["stages"]))}</td><td class="num">{cv("forecast." + x["id"] + ".count", x["count"])}</td>'
                        f'<td class="num">{cv("forecast." + x["id"] + ".fees", x["fees"], True)}</td></tr>' for x in j["forecast"]) + '</tbody></table>')
    drows = []
    for d in j["deals"]:
        p_ = "deals." + d["id"]
        fl = cv(p_ + ".flags", d["flags"]) if d["flags"] else ""
        drows.append(f'<tr><td>{cv(p_ + ".id", d["id"])}</td><td>{cv(p_ + ".owner_name", d["owner_name"])}</td><td>{E(d["property"])}, {E(d["city"])}</td>'
                     f'<td class="num">{cv(p_ + ".doors", d["doors"])}</td><td class="num">${cv(p_ + ".est_rent", d["est_rent"])}</td><td>{E(d["signal"])}</td>'
                     f'<td>{cv(p_ + ".stage", d["stage"])}</td><td class="nowrap">{cv(p_ + ".last_touch", d["last_touch"])}</td>'
                     f'<td>{E(d["next_step"])}{(" " + cv(p_ + ".next_step_date", d["next_step_date"])) if d["next_step_date"] else ""}'
                     f'{("Loss reason: " + cv(p_ + ".loss_reason", d["loss_reason"])) if d.get("loss_reason") else ""}</td>'
                     f'<td class="flagc">{fl}</td></tr>')
    rules_list = "".join(f"<li><b>{E(a)}</b>: {E(b)}{(' (' + E(j['notes']['stale_note']) + ')') if a == 'STALE' else ''}</li>" for a, b in j["hygiene"])
    deals = ('<h2>Every deal</h2><p class="lead">Each lead names the signal that made it one (a county record, a for-rent listing with no manager, '
             f'a manager leaving, a referral). The {E(tm["rep_role"])}, {E(tm["rep"])}, owns every row. Flags come from written data-quality rules:</p>'
             f'<ul class="pm-list">{rules_list}</ul>'
             '<table><thead><tr><th>ID</th><th>Owner</th><th>Home</th><th class="num">Doors</th><th class="num">Expected rent</th><th>Why it\'s a lead</th>'
             '<th>Stage</th><th>Last touch</th><th>Next step</th><th>Flags</th></tr></thead><tbody>' + "".join(drows) + "</tbody></table>")
    crows = "".join(f'<tr><td>{E(c["deal_id"])}</td><td>{E(c["field"])}</td><td>{E(c["sheet_value"] or "(blank)")}</td><td>{E(c["db_value"] or "(blank)")}</td>'
                    f'<td class="num">{c["sheet_version"]} vs {c["db_version"]}</td><td>{E(c["decides"])}</td></tr>' for c in j["conflicts"])
    s = j["sync"]
    sync = ('<h2>The spreadsheet, both ways</h2><p class="lead">The sheet went out with '
            f'{cv("sync.export_rows", s["export_rows"])} rows, each carrying its version. After the export, {E(tm["rep"])} logged a call in the database (P09 asked for a proposal). '
            f'The sheet came back from {E(tm["sheet_editor"])} with three rows edited. Applied: {cv("sync.applied", s["applied"])}, each one adding an activity row '
            f'({cv("sync.activities", s["activities"])} activities in all). Held for a person: {cv("sync.held", s["held"])}, because the database had changed that row '
            'since the export; the sheet says Lost and the database says Proposal sent, and nothing was overwritten.</p>'
            '<table><thead><tr><th>Deal</th><th>Field</th><th>In the sheet</th><th>In the database</th><th class="num">Versions (sheet vs database)</th><th>Decides</th></tr></thead><tbody>'
            + crows + "</tbody></table>"
            '<p class="muted">Files: <a href="../crm/out/pipeline-export.csv">the sheet as exported</a> &middot; <a href="../crm/out/pipeline-current.csv">the sheet now</a> &middot; '
            '<a href="../crm/out/sync-report.json">the sync report</a> &middot; <a href="../crm/out/hubspot-deals.csv">a HubSpot-ready import file</a> '
            f'({cv("hubspot_rows", j["hubspot_rows"])} deals; flagged rows left out until a person merges them). {E(j["notes"]["term_note"])}</p>'
            '<h4>Activity history</h4><table><thead><tr><th>#</th><th>When</th><th>Deal</th><th>Who</th><th>What</th><th>Where</th></tr></thead><tbody>'
            + "".join(f'<tr><td>{a["n"]}</td><td class="nowrap">{E(a["at"])}</td><td>{E(a["deal_id"])}</td><td>{E(a["who"])}</td><td>{E(a["what"])}</td><td>{E(a["source"])}</td></tr>'
                      for a in j["activities"]) + '</tbody></table>')
    wrows = "".join(f'<tr><td>{E(w["name"])}</td><td>{E(w["property"])}</td><td>{E(w["home_type"])}</td><td>{E(w["onboarding_status"])}</td><td>{E(w["acceptance"])}</td>'
                    f'<td class="num">{cv("won." + w["id"] + ".open_items", w["open_items"])}</td>'
                    f'<td class="num">{cv("won." + w["id"] + ".rent_cents", w["rent_cents"], True)}</td><td class="num">{cv("won." + w["id"] + ".monthly_fee_cents", w["monthly_fee_cents"], True)}</td></tr>'
                    for w in j["won"])
    won = ('<h2>In onboarding</h2><p class="lead">The eight owners on the New owners tab, now accounts in the CRM. Not all have signed: one '
           'co-owner has not signed the agreement, one condo waits on its association, and the acceptance decisions are still blank, so none is counted as closed. '
           'Shown: onboarding status from their packets (each open item is on the New owners tab), the rent to plan on from the acceptance review, and the 9% fee it brings in once rented.</p>'
           '<table><thead><tr><th>Owner</th><th>Home</th><th>Type</th><th>Onboarding</th><th>Acceptance</th><th class="num">Open items</th><th class="num">Rent to plan on</th>'
           '<th class="num">Monthly fee</th></tr></thead><tbody>' + wrows
           + f'<tr><th colspan="7">Total</th><td class="num">{cv("won_monthly_total", j["won_monthly_total"], True)}</td></tr></tbody></table>')
    limits = ('<p class="muted">What this is and isn\'t: no CRM product is connected; the HubSpot file is in its import format and goes nowhere on its own. The stage odds are '
              'assumptions. A plain script sorts, flags, and syncs; a person calls, emails, merges duplicates, and decides every held row. The calls and emails are on the '
              'Outreach tab (how hot each lead is, the next follow-up, the campaign, the funnel) and the Calls tab (what gets said).</p>')
    return head + funnel + deals + sync + won + limits


# ------------------------------------------------------------- Phase 4c: the Calls tab (12/1) -------------------------------------------------------------
# Reads only crm/calls/out/calls.json (written by crm/calls/calls.py). Every card's words are data-src spans quoted from
# crm/calls/call-script.md; tests/check_phase4c.py K6 checks the cards, the practice call, the touch plan, and the live fill.

def oo(path_, value):
    shown = f"{value}%" if path_.endswith("_pct") or (path_.startswith("funnel.stages.") and path_.endswith(".2")) else str(value)
    return f'<span class="n" data-out="{E(path_)}">{E(shown)}</span>'


def heat_chip(band, score_html=""):
    return f'<span class="heat heat-{E(band.split()[0])}">{score_html} {E(band)}</span>'


def outreach_tab():
    f = path("crm", "outreach", "out", "outreach.json")
    if not os.path.exists(f):
        return "<h2>Outreach</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 crm/outreach/outreach.py</code>.</p>"
    j = jread("crm", "outreach", "out", "outreach.json")
    R = jread("crm", "outreach", "rules.json")
    b, fl, fu, cp = j["bands"], j["flags"], j["funnel"], j["campaign"]
    lead = {x["id"]: x for x in j["leads"]}
    head = ('<h2>Outreach: how hot each lead is, and who to work today</h2><p class="lead">Prospecting for the Owner Growth Lead. Every call, email, and walk-through '
            'is logged, and each one updates how hot that lead is. Written rules then say what to do next and by when, and a 4-email campaign is filled in for each open lead '
            f'with an email on file who hasn\'t answered yet. A plain script, <code>crm/outreach/outreach.py</code>, with no AI model in it, reads the log ({pm_file("crm/outreach/inputs/attempts.csv")}) '
            f'and the CRM. Sample records, frozen at the same status date as the Pipeline tab ({E(j["status_date"])}). The rep sends every email and makes every call.</p>'
            f'<p class="pm-now"><b>Today:</b> {oo("bands.Hot", b["Hot"])} hot, {oo("bands.Warm", b["Warm"])} warm, {oo("bands.Cold", b["Cold"])} cold '
            f'({oo("bands.Closed", b["Closed"])} lost, {oo("bands.Merge first", b["Merge first"])} waiting on a merge). '
            f'{len(fl["overdue"])} follow-ups are overdue and {len(fl["due_today"])} is due today. For {len(fl["crm_date_later"])} leads the CRM\'s next date is later than the rule, '
            f'and for {len(fl["stage_ahead_of_log"])} the CRM stage is ahead of what the log shows.</p>')

    def sort_key(lid):
        n = j["next"][lid]
        return (0 if n["overdue_days"] else 1, -n["overdue_days"], n["due"] or "9999", -(j["heat"][lid]["final"] or -1))
    rows = []
    for lid in sorted(j["next"], key=sort_key):
        n, h = j["next"][lid], j["heat"][lid]
        trend = " &rarr; ".join(str(s) if s is not None else "closed" for _, s in h["history"]) or "no tries yet"
        score = oo(f"heat.{lid}.final", h["final"]) if h["final"] is not None else ""
        due = (oo(f"next.{lid}.due", n["due"]) if n["due"] else "") + (f' <span class="chip st-LATE"><i aria-hidden="true">!</i>{oo(f"next.{lid}.overdue_days", n["overdue_days"])} days late</span>' if n["overdue_days"] else "")
        due += ' <span class="chip st-HOLD"><i aria-hidden="true">&#8226;</i>today</span>' if lid in fl["due_today"] else ""
        crm = E(" ".join(x for x in (n.get("crm_step") or "", n.get("crm_date") or "") if x) or "nothing set")
        crm += ' <span class="chip st-HOLD"><i aria-hidden="true">!</i>later than the rule</span>' if n["crm_date_later"] else ""
        crm += ' <span class="chip st-HOLD"><i aria-hidden="true">!</i>stage ahead of the log</span>' if lid in fl["stage_ahead_of_log"] else ""
        rows.append(f'<tr data-lead="{E(lid)}"><td>{E(lid)} &middot; {E(lead[lid]["owner"])}<div class="muted">{E(lead[lid]["stage"])}; {E(h["signal"])}</div></td>'
                    f'<td>{heat_chip(h["band"], score)}</td><td class="muted">{trend}</td><td>{E(n["action"])}<div class="muted">{E(n["rule"])}: {E(n["why"])}</div></td>'
                    f'<td>{due}</td><td>{crm}</td></tr>')
    today = ('<h2>Who to work today</h2><p class="lead">Late follow-ups first, then by due date, then the hottest. The rep decides; a flag only says the CRM and the rules disagree. '
             'Heat over time is the score after each logged try, oldest first.</p><table class="out-today"><thead><tr><th>Lead</th><th>Heat</th><th>Heat over time</th>'
             '<th>Next step (rule)</th><th>Due</th><th>The CRM says</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table>')

    sig = "".join(f'<tr><td>{E(r[1])}</td><td class="num">+{r[2]}</td></tr>' for r in R["signal_points"])
    tp = "".join(f'<tr><td>{E(ch)}: {E(o)}</td><td class="num">{"closes the lead" if v is None else (f"+{v}" if v > 0 else str(v))}</td></tr>'
                 for ch, m in R["touch_points"].items() for o, v in m.items())
    bands = ", ".join(f"{E(n)} {fl_} or more" for n, fl_ in R["bands"][:-1]) + f", {E(R['bands'][-1][0])} below that"
    how = ('<h2>How the heat score works</h2><p class="lead">A score from 0 to 100, worked out again after every logged try. It starts from why the lead is worth calling, '
           f'adds or takes away points for what happened on each try, adds {R["asked_for_points"]} when the owner asks for something, and loses '
           f'{abs(R["silence"]["points_per_day"])} a day once {R["silence"]["grace_days"]} days pass without an answer. Bands: {bands}. Every number is Palmquay\'s own '
           'starting guess, to be tuned once there is real history; a score sorts the list, it doesn\'t predict who signs.</p>'
           '<div class="out-two"><table><thead><tr><th>Why the lead is worth calling</th><th class="num">Points</th></tr></thead><tbody>' + sig + '</tbody></table>'
           '<table><thead><tr><th>What happened on a try</th><th class="num">Points</th></tr></thead><tbody>' + tp + '</tbody></table></div>'
           '<h4>Next-step rules (the first that fits wins)</h4><table><thead><tr><th>Rule</th><th>Step</th><th>When</th></tr></thead><tbody>'
           + "".join(f'<tr><td>{E(a)}</td><td>{E(c)}</td><td>{E(d)}</td></tr>' for a, c, d in R["next_step_rules"]) + '</tbody></table>')

    hrows = "".join(f'<tr data-hist="{E(a["id"])}"><td>{E(a["date"])}</td><td>{E(a["lead"])} &middot; {E(lead[a["lead"]]["owner"])}</td><td>{E(a["channel"])}'
                    f'{" email " + E(a["step"]) if a["step"] else ""}</td><td>{E(a["outcome"])}</td><td>{E(a["note"])}</td>'
                    f'<td class="num">{"closed" if a["heat_after"] is None else a["heat_after"]}</td></tr>' for a in j["attempts"])
    log = details(f'Every logged call, email, and walk-through ({len(j["attempts"])}), with the score after it',
                  '<table><thead><tr><th>Date</th><th>Lead</th><th>How</th><th>What happened</th><th>Note</th><th class="num">Heat after</th></tr></thead><tbody>' + hrows + '</tbody></table>')

    cards = "".join(f'<div class="callcard"><b>{E(c["id"])}. Day {c["day"]}.</b> <span class="calltitle">Subject: {E(c["subject"])}</span><div>{E(c["body"])}</div></div>' for c in cp["cards"])
    enr = []
    for lid, e in cp["enrolled"].items():
        state = (f'Stopped {E(e["stopped"][0])}: {E(e["why_stopped"])}' if e["stopped"] else "Scheduled")
        enr.append(f'<tr><td>{E(lid)} &middot; {E(lead[lid]["owner"])}</td><td>{state}</td><td class="num">{oo(f"campaign.enrolled.{lid}.sent", e["sent"])} of 4</td>'
                   f'<td class="muted">{E(", ".join(e["schedule"]))}</td></tr>')
    why_not = {"talking": "already talking with the rep, so follow-ups go by hand", "no email": "no email on file, so calls only", "merge": "waiting on a merge", "closed": "lost"}
    groups = {}
    for lid, r in cp["not_enrolled"].items():
        groups.setdefault(r, []).append(lid)
    nots = "".join(f'<li>{E(why_not[r].capitalize())}: {E(", ".join(sorted(ls)))}</li>' for r, ls in groups.items())
    drafts = "".join(f'<div class="callcard"><b>{E(d["lead"])} &middot; {E(d["step"])} on {E(d["date"])}</b> <span class="muted">to {E(d["to"])}</span>'
                     f'<div class="calltitle">Subject: {E(d["subject"])}</div><div style="white-space:pre-line">{E(d["body"])}</div></div>' for d in cp["drafts"])
    stops = "; ".join(E(w) for _, w in R["campaign"]["stop"])
    camp = ('<h2>The email campaign</h2><p class="lead">Four emails over two weeks, on days ' + ", ".join(str(d) for d in R["campaign"]["days"])
            + f', between the calls on the touch plan (the call schedule: tries on days {", ".join(str(d) for d in R["touch_plan_days"])}). {E(R["campaign"]["enroll"])} It stops when {stops}. '
            f'{E(R["campaign"]["send_note"])} Every line comes from the call cards, so the email and the call say the same thing. File: {pm_file("crm/outreach/campaign.md")}</p>'
            f'<p class="pm-now"><b>So far:</b> {oo("campaign.emails_sent", cp["emails_sent"])} sent, {oo("campaign.replied", cp["replied"])} reply, '
            f'{oo("campaign.bounced", cp["bounced"])} bounce. {len(cp["drafts"])} drafts are filled in and waiting for their dates.</p>'
            '<table><thead><tr><th>In the campaign</th><th>Where it stands</th><th class="num">Sent</th><th>Dates (days 1, 3, 7, 14)</th></tr></thead><tbody>' + "".join(enr) + '</tbody></table>'
            '<h4>Not in the campaign</h4><ul class="pm-list">' + nots + '</ul>'
            '<h4>The four emails, as written</h4><div class="calllist">' + cards + f'<div class="callcard"><b>Every email ends with</b><div>{E(cp["signature"])}</div></div></div>'
            + details(f'The {len(cp["drafts"])} drafts, filled in for each owner', '<div class="calllist">' + drafts + '</div>'))

    oc = "".join(f'<tr><td>{E(k)}</td><td class="num">{oo("funnel.outcomes." + k, v)}</td></tr>' for k, v in fu["outcomes"].items())
    st = "".join(f'<tr><td>{E(n)}</td><td class="num">{oo(f"funnel.stages.{i}.1", c)}</td><td class="num">{oo(f"funnel.stages.{i}.2", p_) if p_ is not None else ""}</td></tr>'
                 for i, (n, c, p_) in enumerate(fu["stages"]))
    bs = "".join(f'<tr><td>{E(n)}</td><td class="num">{a}</td><td class="num">{c}</td><td class="num">{d}</td></tr>' for n, a, c, d in fu["by_signal"])
    funnel = ('<h2>The funnel</h2><p class="lead">Counted from the log and the CRM: every dial, what happened, and how far each lead got.</p>'
              f'<p class="pm-now"><b>Calls:</b> {oo("funnel.dials", fu["dials"])} dials (calls placed); the owner picked up {oo("funnel.owner_reached", fu["owner_reached"])} times '
              f'({oo("funnel.reach_pct", fu["reach_pct"])}); {oo("funnel.voicemail_pct", fu["voicemail_pct"])} went to voicemail; '
              f'{oo("funnel.booked_per_reached_pct", fu["booked_per_reached_pct"])} of the owners reached booked a walk-through. '
              f'<b>Emails:</b> {oo("funnel.campaign_sent", fu["campaign_sent"])} campaign emails, {oo("funnel.reply_pct", fu["reply_pct"])} replied, '
              f'{oo("funnel.bounce_pct", fu["bounce_pct"])} bounced; plus {oo("funnel.rep_emails", fu["rep_emails"])} proposals and agreements the rep sent. '
              f'<b>Walk-throughs held:</b> {oo("funnel.walkthroughs_held", fu["walkthroughs_held"])}.</p>'
              '<div class="out-two"><table><thead><tr><th>Call outcome</th><th class="num">Dials</th></tr></thead><tbody>' + oc + '</tbody></table>'
              '<table><thead><tr><th>How far the leads got</th><th class="num">Leads</th><th class="num">Of the step before</th></tr></thead><tbody>' + st + '</tbody></table></div>'
              '<h4>By why the lead was worth calling</h4><table><thead><tr><th>Signal (the reason to call)</th><th class="num">Leads</th><th class="num">Reached</th><th class="num">Walk-through booked or later</th></tr></thead><tbody>'
              + bs + '</tbody></table>'
              '<p class="muted">Most of these leads came warm (referrals, a manager leaving, an owner asking for help), so the rates run far above what a cold list would show, '
              'and 14 leads are too few to trust any rate. The point is the math: the same counts run on a real list of hundreds, step by step, so the step that leaks shows.</p>')
    limits = ('<p class="muted">What this is and isn\'t: sample records. The point values are Palmquay\'s own guesses. The rep sends every email and makes every call; '
              'no email tool or phone system is connected, and nothing here writes back to the CRM. A real campaign also needs the office\'s mailing address in every email '
              '(the federal CAN-SPAM rule), and a lawyer looks at the calling and email rules before any real outreach.</p>')
    return head + today + how + log + camp + funnel + limits


def hh(path_, value):
    """A value from hr/out/hiring.json, tagged with its path; tests/check_phase4h.py H11 reads it back."""
    shown = f"{value}%" if path_.endswith("_pct") or (path_.startswith("funnel.stages.") and path_.endswith(".2")) else (f"{value:,}" if isinstance(value, int) and value >= 1000 else str(value))
    return f'<span class="n" data-hr="{E(path_)}">{E(shown)}</span>'


def hire_day(iso):
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.strftime('%a')} {d.month}/{d.day}" + (f" {iso[11:]}" if len(iso) > 10 else "")


def hire_chip(status):
    return chip({"CLEAR": "READY", "ACCEPTED": "READY", "READY": "READY", "SENT": "WAITING", "APPROVED": "WAITING", "HELD": "HOLD", "HOLD": "HOLD", "BLOCKED": "BLOCKED"}.get(status, "PERSON"), status)


def hiring_tab():
    f = path("hr", "out", "hiring.json")
    if not os.path.exists(f):
        return "<h2>Hiring</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 hr/hiring.py</code>.</p>"
    j = jread("hr", "out", "hiring.json")
    R = jread("hr", "rules.json")
    team = {}
    for line in read("hr", "team.md").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] in R["roles"]:
            team[cells[0]] = cells[1]
    cand = {c["id"]: c for c in j["candidates"]}
    reqs, nxt, fl, g = j["requisitions"], j["next"], j["flags"], j["guardrails"]
    plain_codes = {}

    def gather(o):
        if isinstance(o, dict):
            for k_, v_ in o.items():
                if k_ == "codes" and isinstance(v_, dict):
                    plain_codes.update(v_)
                else:
                    gather(v_)
    gather(R)

    def plain(codes):
        # A code's plain meaning from hr/rules.json (its first clause); the code itself stays on hover.
        return "; ".join(f'<span title="{E(c)}">{E(plain_codes.get(c, c).split(";")[0])}</span>' for c in codes)

    def who(i):
        if i in reqs:
            return f'{E(i)} &middot; {E(reqs[i]["title"])}'
        if i in cand:
            return f'{E(i)} &middot; {E(cand[i]["name"])}'
        return f'{E(i)} &middot; {E(j["new_hires"][i]["name"])}'

    head = ('<h2>Hiring: from the request to the first day</h2><p class="lead">For the HR Generalist and the hiring managers. A manager asks for a hire, '
            'HR checks the request, the panel interviews, the manager decides, the approvers sign the offer, and the new hire\'s paperwork comes in. '
            f'A plain script, <code>hr/hiring.py</code>, with no AI model in it, reads the hiring log ({pm_file("hr/inputs/events.csv")}), the calendars, the scorecards, '
            f'and the paperwork list, and works out each candidate\'s stage after every event, the next step and its due date by written rule ({pm_file("hr/rules.json")}), '
            'and the drafts a person sends. Sample records, frozen at the same status date as the Pipeline tab '
            f'({E(j["status_date"])}).</p>'
            f'<p class="pm-now"><b>Today:</b> {hh("today.overdue", j["today"]["overdue"])} steps are overdue and {hh("today.due_today", j["today"]["due_today"])} are due today. '
            f'{len(j["kits_held"])} request is held at intake for its wording, {len(j["schedule"]["proposals"])} candidates need an interview time, '
            f'{sum(1 for o in j["offers"].values() if o["status"] == "HELD")} offer waits on its approvals, and '
            f'{sum(1 for v in j["new_hires"].values() if v["status"] == "BLOCKED")} new hires are blocked on paperwork.</p>')

    guard = ('<div class="callcard"><b>What the assistant never does</b><ul class="pm-list">'
             '<li>It never ranks, scores, or compares candidates. Interviewers rate each answer; there is no total, average, or shortlist anywhere, and the candidates below are '
             'listed in the order they applied.</li>'
             '<li>A person decides every step: the hiring manager advances, turns down, and picks the offer; the HR Generalist and, above the range, the Controller approve it. '
             'Every decision in the log is in a person\'s role.</li>'
             '<li>No protected-trait data: the records have no field for age, birth date, sex, race, religion, national origin, family status, disability, or photo, and the run stops if one is added. '
             'A note can still mention one (the sample plants one): that sentence is left out of the debrief and this page and held for the HR Generalist. The interviewer\'s note itself is kept as written: hiring records are kept at least 1 year (29 CFR 1602.14).</li>'
             '<li>No ID numbers: the paperwork list says only whether each item is in and when.</li>'
             '<li>The HR Generalist sends every email and books every interview; the assistant only drafts.</li></ul>'
             f'<p class="muted">Counted this run: {hh("guardrails.protected_fields", g["protected_fields"])} protected-trait fields in the records or the output, '
             f'{hh("guardrails.ranking_keys", g["ranking_keys"])} ranking or score fields, {hh("guardrails.decisions_by_assistant", g["decisions_by_assistant"])} decisions '
             f'logged in the assistant\'s name, {hh("guardrails.notes_withheld", g["notes_withheld"])} interviewer sentence withheld, '
             f'{hh("guardrails.wording_terms", g["wording_terms"])} flagged terms in a request. Rules: {pm_file("hr/CLAUDE.md")}</p></div>')

    def sort_key(i):
        n = nxt[i]
        return (0 if n["overdue_days"] else 1, -n["overdue_days"], n["due"] or "9999", i)
    rows = []
    for i in sorted((i for i, n in nxt.items() if n["rule"] not in ("H0", "N0")), key=sort_key):
        n = nxt[i]
        due = hh(f"next.{i}.due", n["due"]) + (f' {chip("LATE", str(n["overdue_days"]) + " days late")}' if n["overdue_days"] else "")
        due += f' {chip("HOLD", "today")}' if i in j["queue"]["due_today"] else ""
        codes = sorted(c for c, ids in fl.items() if i in ids)
        rows.append(f'<tr data-next="{E(i)}"><td>{who(i)}</td><td>{E(n["action"])}<div class="muted">Rule {E(n["rule"])}: {E(n["why"])}</div></td>'
                    f'<td>{E(n["owner"])}</td><td>{due}</td><td class="muted">{plain(codes) or "none"}</td></tr>')
    today = ('<h2>Who to work today</h2><p class="lead">Late steps first, then by due date. Each step comes from the first rule that fits, with the date the rule sets; '
             'the person it names decides. Flags are the problems the script found in the records. Days late are calendar days; due dates follow the business-day rules.</p>'
             '<table><thead><tr><th>Request, candidate, or new hire</th><th>Next step (rule)</th><th>Whose</th><th>Due</th><th>Flags</th></tr></thead><tbody>'
             + "".join(rows) + '</tbody></table>')

    rq = []
    for r, v in reqs.items():
        it = v["intake"]
        trend = " &rarr; ".join(E(s) for _, s, _ in v["history"])
        why = f'<div class="muted">{plain(it["codes"])}: {E(", ".join(it["terms"]))}</div>' if it["codes"] else ""
        rq.append(f'<tr><td>{E(r)} &middot; {E(v["title"])}<div class="muted">{E(v["team"])}</div></td><td>{E(team[v["hiring_manager"]])} ({E(v["hiring_manager"])})</td>'
                  f'<td>{E(v["pay_range"])}</td><td>{hire_chip(it["status"])}{why}</td><td>{E(v["state"])}<div class="muted">{trend}</div></td>'
                  f'<td class="num">{hh(f"requisitions.{r}.filled", v["filled"])} of {v["headcount"]}</td></tr>')
    held = [r for r in j["kits_held"]]
    reqs_t = ('<h2>Requisitions</h2><p class="lead">Every request is checked before it is posted: the 8 required fields, the pay range against Florida\'s '
              f'${R["requisition"]["min_wage_cents"] / 100:.2f} minimum wage, and the manager\'s words against a list of terms that limit who applies by age, sex, marital status, or family status '
              '(age words: 29 CFR 1625.4(a); a preference by sex: 42 U.S.C. 2000e-3(b); by sex or marital status in Florida: Fla. Stat. 760.10(6); words about children and caregiving are Palmquay\'s own wider rule). The list matches words, not meanings, so a harmless use (an accent wall, a children\'s playground) gets flagged too, and the HR Generalist clears it. '
              'A held request isn\'t posted until the HR Generalist rewrites it with the manager. State over time follows the log.</p>'
              '<table><thead><tr><th>Request</th><th>Hiring manager</th><th>Pay range</th><th>Intake</th><th>State (and how it got there)</th><th class="num">Filled</th></tr></thead><tbody>'
              + "".join(rq) + '</tbody></table>'
              + "".join(f'<p class="muted">{E(r)} draft for the HR Generalist: {pm_file("hr/out/intake-" + r + ".md")}</p>' for r in held))

    cr = []
    for c in j["candidates"]:
        steps_ = []
        for _, s in c["history"]:
            if not steps_ or steps_[-1] != s:
                steps_.append(s)
        n = nxt[c["id"]]
        nx = "closed" if n["rule"] == "H0" else f'{E(n["rule"])}, due {E(n["due"])}'
        cr.append(f'<tr data-cand="{E(c["id"])}"><td>{E(c["id"])} &middot; {E(c["name"])}</td><td>{E(c["req"])}</td><td>{E(c["source"])}</td><td>{E(c["applied"])}</td>'
                  f'<td>{E(c["stage"])}<div class="muted">since {E(c["since"])}, {hh("candidates." + str(j["candidates"].index(c)) + ".days_in_stage", c["days_in_stage"])} days</div></td>'
                  f'<td class="muted">{" &rarr; ".join(E(s) for s in steps_)}</td><td class="muted">{nx}</td></tr>')
    cands_t = ('<h2>Candidates</h2><p class="lead">In the order they applied, never in any order of merit. The stage is worked out again after every event that names the '
               'candidate; scorecards and availability notes stay in the history without moving the stage.</p>'
               '<table><thead><tr><th>Candidate</th><th>Request</th><th>Source</th><th>Applied</th><th>Stage</th><th>How they got there</th><th>Next</th></tr></thead><tbody>'
               + "".join(cr) + '</tbody></table>')

    s = j["schedule"]
    tt = s["time_to_schedule"]
    S_ = R["scheduling"]

    def ampm(hhmm_):
        h_ = int(hhmm_[:2])
        return f"{(h_ - 1) % 12 + 1} {'AM' if h_ < 12 else 'PM'}"
    sched_txt = (f'{S_["notice_business_days"]} to {S_["notice_business_days"] + S_["window_business_days"] - 1} business days out, {ampm(S_["day_start"])} to '
                 f'{ampm(S_["day_end"])} Eastern, never starting at noon, with up to {S_["backups"]} backups')
    conf = "".join(f'<li>{E(c)} {E(cand[c]["name"])}: booked for {E(hire_day(slot))} Eastern ({E(ev)}), but {E(team[role])} ({E(role)}) has {E(what)} that day.</li>'
                   for c, ev, slot, role, what in s["conflicts"])
    props = []
    for c in s["order"]:
        p = s["proposals"][c]
        extra = ""
        if p["naive_slot"]:
            extra = (f'<div class="muted">Hours written in {E(p["zone"])} time. Read as Eastern, the first open hour would have been {E(hire_day(p["naive_slot"]))} Eastern, '
                     'before the candidate\'s day starts.</div>')
        props.append(f'<tr><td>{E(c)} &middot; {E(cand[c]["name"])}</td><td>{"New time (calendar conflict)" if p["kind"] == "reschedule" else "First interview"}</td>'
                     f'<td>{hh(f"schedule.proposals.{c}.when", p["when"])}{extra}</td><td class="muted">{E(", ".join(hire_day(b) + " Eastern" for b in p["backups"]))}</td>'
                     f'<td class="muted">{E(", ".join(team[x] for x in p["panel"]))}</td><td>{pm_file("hr/out/" + p["file"])}</td></tr>')
    trs = "".join(f'<tr><td>{E(c)} &middot; {E(cand[c]["name"])}</td><td>{E(a)}</td><td>{E(b)}</td><td class="num">{n}</td><td>{chip("OK", "on time") if ok else chip("LATE", "late")}</td></tr>'
                  for c, a, b, n, ok in tt["rows"])
    sched = ('<h2>Interview scheduling</h2><p class="lead">Scheduling is back-and-forth work: the panel\'s calendars, the candidate\'s hours, and time zones. The script reads the panel\'s calendars and the hours each '
             f'candidate wrote, converts any other time zone to Eastern, and proposes the earliest hour that fits everyone, {sched_txt}. '
             'Each proposal is held so the next candidate can\'t get the same hour. The HR Generalist sends the invite and books the calendar.</p>'
             f'<ul class="pm-list">{conf}</ul>'
             '<table><thead><tr><th>Candidate</th><th>Why</th><th>Proposed time</th><th>Backups</th><th>Panel</th><th>Draft</th></tr></thead><tbody>' + "".join(props) + '</tbody></table>'
             f'<h4>Days from "move to interview" to a booked interview</h4><p class="muted">The rule is {R["due"]["schedule_business_days"]} business days. '
             f'{hh("schedule.time_to_schedule.on_time", tt["on_time"])} of {hh("schedule.time_to_schedule.total", tt["total"])} interviews were booked in time '
             f'({hh("schedule.time_to_schedule.on_time_pct", tt["on_time_pct"])}); the middle case took {hh("schedule.time_to_schedule.median_business_days", tt["median_business_days"])} business days.</p>'
             '<table><thead><tr><th>Candidate</th><th>Moved to interview</th><th>Booked</th><th class="num">Business days</th><th>Rule</th></tr></thead><tbody>' + trs + '</tbody></table>')

    sc = j["scorecards"]
    kits = "".join(f'<div class="callcard"><b>{E(r)} &middot; {E(v["title"])}</b> <span class="muted">panel: {E(", ".join(team[x] for x in v["panel"]))}</span>'
                   '<ol class="pm-list">' + "".join(f'<li><b>{E(m)}: {E(t)}</b><div>{E(q_)}</div></li>' for m, t, q_ in v["must_haves"]) + f'</ol>{pm_file("hr/out/" + v["file"])}</div>'
                   for r, v in j["kits"].items())
    cards = "".join(f'<tr><td>{E(iv)}</td><td>{E(c)} &middot; {E(cand[c]["name"])}</td><td>{E(team[role])} ({E(role)})</td><td>{E(hd)}</td><td>{E(due)}</td><td>{E(sub)}</td>'
                    f'<td>{chip("OK", "on time") if ok else chip("LATE", "late")}</td></tr>' for iv, c, role, hd, due, sub, ok in sc["cards"])
    deb = "".join(f'<li>{E(c)} {E(cand[c]["name"])}: the offer was decided {E(d)}, before the last scorecard came in on {E(last)}. '
                  f'Packet for the hiring manager: {pm_file("hr/out/" + j["debrief"][c]["file"])} ({j["debrief"][c]["withheld"]} sentence withheld).</li>'
                  for c, d, last in sc["decided_before_all_in"])
    kits_t = ('<h2>Interview kits and debriefs</h2><p class="lead">One kit per approved request: one approved question per must-have, the same 1-to-4 scale, and the list of '
              f'questions never asked of anyone ({pm_file("hr/question-bank.md")}). Every candidate for a request gets the same kit. Nobody adds the ratings up: the debrief '
              'packet shows each interviewer\'s ratings as written, and the hiring manager decides.</p>'
              f'<div class="calllist">{kits}</div>'
              + (f'<p class="muted">No kit yet for {E(", ".join(j["kits_held"]))}: its request is held at intake.</p>' if j["kits_held"] else "")
              + f'<h4>Scorecards</h4><p class="muted">Each is due {R["due"]["scorecard_business_days"]} business day after the interview. '
              f'{hh("scorecards.on_time", sc["on_time"])} of {hh("scorecards.submitted", sc["submitted"])} came in on time ({hh("scorecards.on_time_pct", sc["on_time_pct"])}). '
              f'{len(sc["protected"])} sentence in an interviewer\'s note mentions family status; it is left out of the debrief and held for the HR Generalist, and it isn\'t shown here.</p>'
              '<table><thead><tr><th>Interview</th><th>Candidate</th><th>Interviewer</th><th>Held</th><th>Due</th><th>In</th><th>On time</th></tr></thead><tbody>' + cards + '</tbody></table>'
              + (f'<ul class="pm-list">{deb}</ul>' if deb else ""))

    orows = []
    for c, o in j["offers"].items():
        lo, top = o["range"]
        over = (f'{hh(f"offers.{c}.yearly_over", o["yearly_over"])} a year over the top' if o["over_cents"] else "inside the range")
        orows.append(f'<tr><td>{E(c)} &middot; {E(o["name"])}</td><td>{E(o["req"])}</td><td class="num">{hh(f"offers.{c}.pay", o["pay"])}</td>'
                     f'<td>${lo / 100:.2f} to ${top / 100:.2f}</td><td>{over}</td><td>{E(", then ".join(o["approvers"]))}<div class="muted">signed: {E(", ".join(o["approved_by"]) or "none yet")}</div></td>'
                     f'<td>{hire_chip(o["status"])}<div class="muted">{plain(o["codes"])}</div></td></tr>')
    offers_t = ('<h2>Offers</h2><p class="lead">The pay a hiring manager asks for is checked against the request\'s approved range. Inside it, the HR Generalist approves; above it, '
                'the HR Generalist and then the Controller, because it changes the budget. An offer not yet fully approved gets a draft marked HELD, with a blank line for each '
                'approver; the HR Generalist sends the letter after the last signature.</p>'
                '<table><thead><tr><th>Candidate</th><th>Request</th><th class="num">Pay an hour</th><th>Approved range</th><th>Against the range</th><th>Approvals</th><th>Status</th></tr></thead><tbody>'
                + "".join(orows) + '</tbody></table>'
                + "".join(f'<p class="muted">Held draft: {pm_file("hr/out/offer-" + c + ".md")}</p>' for c, o in j["offers"].items() if o["status"] == "HELD"))

    nh = []
    for h, v in j["new_hires"].items():
        items = "".join(f'<tr><td>{E(n)}</td><td class="muted">{"HR Generalist" if n in R["new_hire"]["hr_items"] else "New hire"}</td><td>{E(d)}</td><td>{E(got or "not in")}</td><td>{chip({"in": "OK", "open": "WAITING", "late": "LATE", "mismatch": "BLOCKED", "expiring": "HOLD", "expired": "BLOCKED"}[st], st)}</td></tr>'
                        for n, d, got, st in v["items"])
        nh.append(f'<div class="callcard"><b>{E(h)} &middot; {E(v["name"])}, {E(v["title"])}</b> <span class="muted">first day {E(v["first_day"])}</span> '
                  f'<span class="chip st-{"BLOCKED" if v["status"] == "BLOCKED" else "HOLD" if v["status"] == "HOLD" else "READY"}"><i aria-hidden="true">{"&#10005;" if v["status"] == "BLOCKED" else "&#10074;&#10074;" if v["status"] == "HOLD" else "&#10003;"}</i>{hh(f"new_hires.{h}.status", v["status"])}</span> <span class="muted">{plain(v["codes"])}</span>'
                  '<table><thead><tr><th>Item</th><th>Whose</th><th>Due</th><th>Done or in</th><th>State</th></tr></thead><tbody>' + items + '</tbody></table>'
                  + (f'<div class="muted">Chase draft: {pm_file("hr/out/chase-" + h + ".md")}</div>' if any(d_["new_hire"] == h for d_ in j["chase_drafts"]) else "") + '</div>')
    nh_t = ('<h2>New-hire paperwork</h2><p class="lead">The same check-and-chase pattern as contractor onboarding, run on a new hire\'s packet. Form I-9 Section 2 is due '
            f'{R["new_hire"]["i9_section2_business_days"]} business days after the first day (8 CFR 274a.2), completed by the HR Generalist after seeing the documents in person (only an E-Verify employer in good standing may examine them over live video instead). '
            'Palmquay has 31 employees, so Florida also requires an E-Verify case in the same 3 business days (Fla. Stat. 448.095) and a report to the state\'s new-hire directory within 20 days (Fla. Stat. 409.2576). '
            'Florida requires a background check for the staff of licensed apartment properties (Fla. Stat. 83.515); whether that reaches a management company\'s own staff is a question for a lawyer, and Palmquay screens every hire either way. '
            'The new hire signs a stand-alone consent (15 U.S.C. 1681b(b)(2)) and the HR Generalist clears the check before the first day. '
            'The assistant never reads a report; if anything in one could change the offer, the HR Generalist sends the pre-adverse action notice with the report and the CFPB summary of rights, '
            'waits 5 business days (Palmquay policy; the law sets no number), and the hiring manager decides. Fair Housing training is Palmquay policy, not a law. So is the technician\'s signed key policy; the state requires the key log and written key rules behind it (Fla. Stat. 509.211(5)). '
            'A direct-deposit form in another name and a license about to expire both stop the line. The list holds only whether each item is in and when, and the chase email asks the new hire only for their own items.</p>'
            '<div class="calllist">' + "".join(nh) + '</div>')

    fu = j["funnel"]
    st = "".join(f'<tr><td>{E(n)}</td><td class="num">{hh(f"funnel.stages.{i}.1", c)}</td><td class="num">{hh(f"funnel.stages.{i}.2", p_) if p_ is not None else ""}</td></tr>'
                 for i, (n, c, p_) in enumerate(fu["stages"]))
    bs = "".join(f'<tr><td>{E(n)}</td><td class="num">{a}</td><td class="num">{b_}</td><td class="num">{c}</td></tr>' for n, a, b_, c in fu["by_source"])
    funnel_t = ('<h2>The funnel</h2><p class="lead">How far the applicants got, step by step, counted from the log. Ten applicants are far too few to read anything into a rate; '
                'the point is that the same math runs on a real year of hiring, so the step that leaks shows.</p>'
                '<div class="out-two"><table><thead><tr><th>Step</th><th class="num">Candidates</th><th class="num">Of the step before</th></tr></thead><tbody>' + st + '</tbody></table>'
                '<table><thead><tr><th>Source</th><th class="num">Applied</th><th class="num">Moved to interview</th><th class="num">Accepted</th></tr></thead><tbody>' + bs + '</tbody></table></div>'
                f'<p class="muted">Days from approval to an accepted offer: {E("; ".join(f"{r} {d}" for r, d in fu["days_to_fill"]))}. Still open: '
                f'{E("; ".join(f"{r}, {d} days since approval" for r, d in fu["days_open"]))}. Days from applying to accepting: {E("; ".join(f"{c} {d}" for c, d in fu["applied_to_accepted"]))}.</p>')

    bh = j["by_hand"]
    brs = "".join(f'<tr><td>{E(n)}<div class="muted">{E(how[2])} by hand; {E(how[3])} with the system</div></td><td class="num">{hh(f"by_hand.steps.{i}.1", u)} {E(how[1])}</td>'
                  f'<td class="num">{hh(f"by_hand.steps.{i}.2", a)}</td><td class="num">{hh(f"by_hand.steps.{i}.4", c)}</td><td class="num">{hh(f"by_hand.steps.{i}.3", b_)}</td>'
                  f'<td class="num">{hh(f"by_hand.steps.{i}.5", d)}</td></tr>' for i, ((n, u, a, b_, c, d), how) in enumerate(zip(bh["steps"], bh["how"])))
    t_ = bh["totals"]
    byhand_t = ('<h2>By hand vs. with the system</h2><p class="lead">The same sample work counted both ways from the records, by the rule on each step. '
                'A touch is one thing a person does by hand: an email written, a calendar checked, a form looked over, a reminder sent. '
                f'{E(bh["note"])}</p>'
                '<table><thead><tr><th>Step</th><th class="num">How much</th><th class="num">Touches by hand</th><th class="num">Minutes by hand</th><th class="num">Touches with the system</th>'
                '<th class="num">Minutes with the system</th></tr></thead><tbody>' + brs
                + f'<tr><td><b>All five steps</b></td><td></td><td class="num">{hh("by_hand.totals.by_hand_touches", t_["by_hand_touches"])}</td>'
                f'<td class="num">{hh("by_hand.totals.by_hand_minutes", t_["by_hand_minutes"])}</td><td class="num">{hh("by_hand.totals.system_touches", t_["system_touches"])}</td>'
                f'<td class="num">{hh("by_hand.totals.system_minutes", t_["system_minutes"])}</td></tr></tbody></table>'
                '<p class="muted">Minutes per touch: ' + E(", ".join(f"{k_} {v_}" for k_, v_ in bh["minutes"].items())) + '. These are starting guesses, not measured; '
                'a real pilot times each touch for two weeks before and after.</p>')

    lg = []
    if os.path.exists(path("audit", "hiring-log.csv")):
        lines = read("audit", "hiring-log.csv").rstrip("\n").split("\n")
        links = read("audit", "hiring-log.chain.txt").split() if os.path.exists(path("audit", "hiring-log.chain.txt")) else []
        h_ = hashlib.sha256(lines[0].encode()).hexdigest()
        ok = 0
        for i, line in enumerate(lines[1:]):
            h_ = hashlib.sha256((h_ + "\n" + line).encode()).hexdigest()
            ok += i < len(links) and links[i] == h_
        rows_ = list(csv.DictReader(io.StringIO("\n".join(lines))))
        lg = [details(f'The hiring log: {len(rows_)} rows; {ok} of {len(rows_)} still match the row before them (editing a past row would break that)', '<table class="log"><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Detail</th><th>Result</th></tr></thead><tbody>'
                      + "".join(f'<tr><td class="nowrap">{E(r["timestamp"])}</td><td>{E(r["actor"])}</td><td>{E(r["action"])}</td><td class="muted">{E(r["detail"])}</td><td>{E(r["result"])}</td></tr>' for r in rows_)
                      + '</tbody></table>')]
    limits = ('<p class="muted">What this is and isn\'t: sample records for a fictional company. No applicant tracking system, calendar, or payroll system is connected; '
              'the HR Generalist sends every email and books every interview, and a person decides every hire. I-9 documents are examined by a person and never stored. '
              'Checking who moves forward by group (the four-fifths rule, 29 CFR 1607.4(D)) needs demographic data this system never holds, so it stays with HR on their own '
              'records. Laws on automated hiring tools (New York City\'s Local Law 144, Illinois from 1/1/2026, Colorado from 1/1/2027) reach employers hiring in those places; Florida has none as of 12/2026, '
              'and this design keeps the AI out of every decision either way. Whether an hourly leasing agent fits Florida\'s on-site leasing exemption from a real estate license (Fla. Stat. 475.011(4)) '
              'is a question for a lawyer, as is whether Florida\'s apartment-staff background check (Fla. Stat. 83.515) reaches a management company\'s own staff. Day counts and minutes are Palmquay\'s own sample policy. An employment lawyer reviews the wording list and the paperwork rules before any real use.</p>')
    return head + guard + today + reqs_t + cands_t + sched + kits_t + offers_t + nh_t + funnel_t + byhand_t + "".join(lg) + limits


def calls_tab():
    f = path("crm", "calls", "out", "calls.json")
    if not os.path.exists(f):
        return "<h2>Calls</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 crm/calls/calls.py</code>.</p>"
    j = jread("crm", "calls", "out", "calls.json")
    rel = "crm/calls/call-script.md"
    head = ('<h2>Owner calls</h2><p class="lead">Every card the Owner Growth Lead reads from, for every kind of call: someone picks up, a front desk or '
            'spouse answers, an opener with or without an email first, "How did you get my number?", the questions owners ask, the objections, '
            'call-backs, and voicemails. Pick a lead and every line fills in for that owner; the [brackets] left are what the rep fills live from '
            'what they hear. Sample records: nothing here dials anyone. Before any real call, the number gets checked against the do-not-call lists.</p>')
    opts = "".join(f'<option value="{E(l["id"])}">{E(l["id"])} &middot; {E(l["owner"])} ({E(l["stage"])})</option>' for l in j["leads"])
    picker = ('<div class="pm-box calls-pick"><label>Lead <select id="calls-lead">' + opts + '</select></label> '
              '<label>Search <input id="calls-search" type="search" placeholder="a word, a code, an objection"></label>'
              f'<span class="muted"> {E(j["skip_note"])} Left out: {E(", ".join(j["skipped"]))}.</span></div>'
              '<div id="calls-filled" class="calls-filled"><p class="muted">Pick a lead to fill every line.</p></div><!-- /calls-filled -->')
    groups = []
    by = {c["id"]: c for c in j["cards"]}
    for g, codes in j["groups"]:
        items = []
        for c in codes:
            card = by[c]
            lines = "".join(f'<div class="callsub">{q(rel, l)}</div>' for l in card["lines"][1:])
            first = q(rel, card["lines"][0]) if card["lines"] else ""
            items.append(f'<div class="callcard" data-card="{E(c)}"><b>{E(c)}.</b> <span class="calltitle">{E(card["title"])}</span><div>{first}</div>{lines}</div>')
        groups.append(f'<h3 class="callgroup">{E(g)}</h3>' + "".join(items))
    cards = ('<h2>Every card, as written</h2><p class="lead">The same codes and moments as the author\'s own call notes, so every card has a twin. '
             f'File: {pm_file(rel)}</p><div class="calllist">' + "".join(groups) + '</div>')
    pr = j["practice"]
    rows = []
    for i, t in enumerate(pr["turns"]):
        who = "Rep" if t["who"] == "rep" else "Owner"
        code = t.get("card") or ("ad-lib" if t["who"] == "rep" else "")
        rows.append(f'<tr data-turn="{i}" class="turn-{t["who"]}"><td>{who}</td><td>{E(code)}</td><td>{E(t["text"])}</td></tr>')
    o = pr["outcome"]
    practice = ('<h2>A practice call</h2><p class="lead">' + E(pr["note"]) + ' Rules it keeps: ' + E("; ".join(pr["rules"])) + '.</p>'
                '<table class="calltbl"><thead><tr><th>Who</th><th>Card</th><th>Said</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table>'
                f'<p class="pm-now"><b>What the rep would log</b> (practice call, so it is not logged): outcome {E(pr["disposition"])}; {E(pr["lead"])} {E(pr["owner"])} moves from {E(o["stage_from"])} '
                f'to {E(o["stage_to"])}, next step {E(o["next_step"])} on {E(o["next_step_date"])}. {E(j["frozen_note"])}</p>'
                f'<p class="muted">Talk and questions, counted from the lines above: the rep says {pr["talk"]["rep_words"]} words and the owner {pr["talk"]["owner_words"]}, '
                f'so the rep talks about {round(100 * pr["talk"]["rep_words"] / (pr["talk"]["rep_words"] + pr["talk"]["owner_words"]))}% of the time and asks {pr["talk"]["questions"]} questions. '
                'That is too much talking for a cold call; the cards are long on purpose so the rep can find any answer, and a real call uses the first sentence or two.</p>')
    trows = "".join(f'<tr data-touch="{E(a)}"><td>{E(a)}</td><td>{E(b)}</td><td>{E(c)}</td></tr>' for a, b, c in j["touch_plan"])
    touch = ('<h2>Touch plan</h2><p class="lead">' + E(j["touch_note"]) + '</p><table><thead><tr><th>Attempt</th><th>When</th><th>What</th></tr></thead><tbody>'
             + trows + '</tbody></table>'
             '<h4>Calling rules</h4><p class="lead">' + E(j["rules_note"]) + '</p><ul class="pm-list">' + "".join(f"<li>{E(x)}</li>" for x in j["calling_rules"]) + '</ul>'
             '<h4>Call outcomes the rep picks after every call</h4><p>' + " &middot; ".join(E(x) for x in j["dispositions"]) + '</p>')
    payload = json.dumps({"groups": j["groups"], "cards": [{"id": c["id"], "title": c["title"], "lines": c["lines"]} for c in j["cards"]],
                          "leads": j["leads"]}, ensure_ascii=False).replace("</", "<\\/")
    limits = ('<p class="muted">What this is and isn\'t: the cards are the words the rep reads, and the practice call is one sample conversation with made-up owner '
              'lines. No phone system is connected and no call is logged in the CRM. A practice-call video is the next step.</p>')
    return head + picker + practice + cards + touch + limits + f'<script id="calls-data" type="application/json">{payload}</script>'


CALLS_JS = r"""
(function(){
  var sec=document.querySelector('section[data-tab="calls"]');if(!sec)return;
  var el=document.getElementById('calls-data');if(!el)return;
  var d=JSON.parse(el.textContent),sel=document.getElementById('calls-lead'),pane=document.getElementById('calls-filled'),srch=document.getElementById('calls-search');
  function esc(t){return String(t).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function put(t,f){var ks=Object.keys(f).sort(function(a,b){return b.length-a.length;});ks.forEach(function(k){t=t.split(k).join(f[k]);});return t;}
  var byId={};d.cards.forEach(function(c){byId[c.id]=c;});
  function render(id){var lead=null;d.leads.forEach(function(l){if(l.id===id)lead=l;});if(!lead)lead=d.leads[0];sel.value=lead.id;
    var q=(srch.value||'').toLowerCase(),h='<p class="muted">Every line for '+esc(lead.owner)+' ('+esc(lead.id)+'). Yellow brackets: fill live.</p>';
    d.groups.forEach(function(g){var part='';g[1].forEach(function(c){var card=byId[c];if(!card)return;
      var txt=card.lines.map(function(l){return put(l,lead.fills);});var all=(c+' '+card.title+' '+txt.join(' ')).toLowerCase();if(q&&all.indexOf(q)<0)return;
      part+='<div class="callfill"><b>'+esc(c)+'.</b> <span class="calltitle">'+esc(card.title)+'</span>'+txt.map(function(l){return '<div>'+esc(l).replace(/\[[^\]]+\]/g,function(m){return '<mark>'+m+'</mark>';})+'</div>';}).join('')+'</div>';});
      if(part)h+='<h4>'+esc(g[0])+'</h4>'+part;});
    pane.innerHTML=h;}
  function fromHash(){var m=/(?:^|&)lead=(\w+)/.exec(location.hash.replace('#',''));render(m?m[1]:sel.value);}
  sel.addEventListener('change',function(){render(sel.value);});srch.addEventListener('input',function(){render(sel.value);});
  window.addEventListener('hashchange',fromHash);fromHash();
})();
"""

# ------------------------------------------------------------- Phase 4d: the Finances tab (12/1) -------------------------------------------------------------
# Reads only finance/out/finance.json (written by finance/finance.py). Each value is a data-fin span with its path; tests/check_phase4d.py F7 compares each.
def fv(path_, value, money=False):
    if money:
        shown = ("-" if value < 0 else "") + f"${abs(value) // 100:,}.{abs(value) % 100:02d}"
    elif isinstance(value, int):
        shown = f"{value:,}"
    else:
        shown = str(value)
    return f'<span class="n" data-fin="{E(path_)}">{E(shown)}</span>'


def finances_tab():
    f = path("finance", "out", "finance.json")
    if not os.path.exists(f):
        return "<h2>Finances</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 finance/finance.py</code>.</p>"
    j = jread("finance", "out", "finance.json")
    head = ('<h2>Finances: the owner team\'s own money</h2><p class="lead">Bills and income, what is due '
            'through month end, alerts before yearly bills, cash runway, and a project budget line. Sample records: every amount is a sample or an estimate '
            'unless its note names the record it comes from. Owners\' rent and deposits sit in the trust account (the New owners tab) and are never counted '
            f'here. Frozen at the same status date as the other tabs ({fv("status_date", j["status_date"])}).</p>')
    u = j["unit_4b"]
    now = ('<p class="pm-now"><b>Where the money stands:</b> '
           f'{fv("operating_balance", j["operating_balance"], True)} in the operating account. Gross burn: bills run {fv("monthly_burn", j["monthly_burn"], True)} a month '
           f'(yearly bills spread by month, an average; the cash for a yearly bill leaves on its date); net burn after today\'s fees: {fv("net_burn_now", j["net_burn_now"], True)}. Fees bring in {fv("income_now", j["income_now"], True)} now and {fv("income_all_rented", j["income_all_rented"], True)} '
           f'once all {fv("doors_now", j["doors_now"])} homes are rented. Due by {E(j["month_end"])}: {fv("due_through_month_end.cents", j["due_through_month_end"]["cents"], True)}, '
           f'leaving {fv("left_at_month_end", j["left_at_month_end"], True)}. Runway: {fv("runway_months_now", j["runway_months_now"])} months at today\'s fees, '
           f'{fv("runway_months_all_rented", j["runway_months_all_rented"])} with every home rented, {fv("runway_months_now_bills_10pct_higher", j["runway_months_now_bills_10pct_higher"])} if bills run 10% higher. '
           'Most lines are estimates, so these are a range, not a forecast.</p>'
           f'<p class="lead">Covering the bills takes {fv("break_even_doors", j["break_even_doors"])} doors; the team has {j["doors_now"]}. That assumes the full-rent average of '
           f'{fv("revenue_per_door", j["revenue_per_door"], True)} a door a month (today\'s fees average less, since most homes aren\'t rented yet) and costs that don\'t grow with doors. '
           f'Every counted deal on the Pipeline tab (not flagged as a duplicate or an existing owner) would bring it to {fv("doors_with_pipeline", j["doors_with_pipeline"])}, still short, and that is the best case.</p>')
    due = "".join(f"<li>{E(x)}</li>" for x in j["due_through_month_end"]["items"])
    al = "".join(f"<li>{E(x)}</li>" for x in j["alerts"]) or "<li>none</li>"
    lists = (f'<div class="pm-grid"><div class="pm-box"><b>Due through {E(j["month_end"])}</b> ({fv("due_through_month_end.count", j["due_through_month_end"]["count"])} bills)'
             f'<ul class="pm-list">{due}</ul></div><div class="pm-box"><b>Yearly bills within {j["alert_days"]} days</b><ul class="pm-list">{al}</ul></div></div>')
    rows = "".join(f'<tr><td>{E(i["item"])}</td><td class="num">{fv("items." + i["id"] + ".amount", i["amount"], True)}</td><td>{E(i["recurrence"])}</td>'
                   f'<td class="nowrap">{fv("items." + i["id"] + ".bill_date", i["bill_date"])}</td><td>{E(i["category"])}</td><td>{E(i["type"])}</td>'
                   f'<td>{fv("items." + i["id"] + ".confirmed", i["confirmed"])}</td><td class="muted">{E(i["notes"])}</td></tr>' for i in j["items"])
    items = ('<h2>Every bill and income line</h2><table><thead><tr><th>Item</th><th class="num">Amount</th><th>How often</th><th>Next date</th><th>Category</th>'
             '<th>Type</th><th>Confirmed or estimate</th><th>Notes</th></tr></thead><tbody>' + rows + '</tbody></table>')
    proj = ('<h2>Project budget line: Unit 4B (FAC-TURN-2026)</h2><table><tbody>'
            f'<tr><th>Budget</th><td class="num">{fv("unit_4b.budget", u["budget"], True)}</td></tr><tr><th>Committed (order PQ-1042)</th><td class="num">{fv("unit_4b.committed", u["committed"], True)}</td></tr>'
            f'<tr><th>Invoiced so far</th><td class="num">{fv("unit_4b.invoiced", u["invoiced"], True)}</td></tr><tr><th>Held (part of the invoiced; a billing mismatch)</th><td class="num">{fv("unit_4b.held", u["held"], True)}</td></tr>'
            f'<tr><th>Paid</th><td class="num">{fv("unit_4b.paid", u["paid"], True)}</td></tr><tr><th>Left on the line</th><td class="num">{fv("unit_4b.left", u["left"], True)}</td></tr>'
            f'<tr><th>If change request CR-001 is approved as written</th><td class="num">{fv("unit_4b.with_cr001", u["with_cr001"], True)}, '
            f'{fv("unit_4b.over_with_cr001", u["over_with_cr001"], True)} over</td></tr></tbody></table>')
    limits = '<p class="muted">What this is and isn\'t: no bank or accounting software is connected, nothing is paid or moved, and every estimate is labeled as one.</p>'
    return head + now + lists + items + proj + limits


# ------------------------------------------------------------- Phase 4e: Customer success, Sign-offs, Documents, Marketing (12/1) -------------------------------------------------------------
# Reads only ops/out/ops.json (written by ops/ops.py). Each value is a data-ops span with its path; tests/check_phase4e.py E10 compares each.
OPS_CLS = {"Red": "FAIL", "Yellow": "HOLD", "Green": "PASS", "SIGNED": "PASS", "ROLE ONLY": "HOLD", "BLANK": "WAITING", "FULLY SIGNED": "PASS",
           "PARTLY SIGNED": "WAITING", "CHANGE HELD": "HOLD", "RECEIVED": "SUBMITTED", "OUT FOR SIGNATURE": "WAITING", "ACCEPT": "PASS", "CONDITIONAL": "HOLD",
           "DUPLICATE": "SUBMITTED", "CHANGE_HELD": "HOLD", "WRONG_SIGNER": "FAIL", "MISSING_INITIAL": "FAIL"}


def ov(path_, value, money=False):
    if money:
        shown = ("-" if value < 0 else "") + f"${abs(value) // 100:,}.{abs(value) % 100:02d}"
    elif isinstance(value, int):
        shown = f"{value:,}"
    else:
        shown = str(value)
    return f'<span class="n" data-ops="{E(path_)}">{E(shown)}</span>'


def ochip(path_, state):
    cls = OPS_CLS.get(state, "SUBMITTED")
    return f'<span class="chip st-{cls}"><i aria-hidden="true">{PM_ICON.get(cls, "&#8226;")}</i>{ov(path_, state)}</span>'


def ops_load():
    f = path("ops", "out", "ops.json")
    return jread("ops", "out", "ops.json") if os.path.exists(f) else None


def ops_missing(title):
    return f"<h2>{title}</h2><p class=\"lead\">Not built yet: run <code>python -I -X utf8 ops/ops.py</code>.</p>"


def success_tab():
    j = ops_load()
    if not j:
        return ops_missing("Customer success")
    s = j["success"]
    pp = s["people"]
    head = ('<h2>Customer success: owners in onboarding</h2><p class="lead">The owners are Palmquay\'s customers. This tab checks fit before signing '
            '(the acceptance review on the New owners tab), the days from the start of management to the first scheduled payout, a status color that says who gets a call this week, '
            f'and a 30-60-90 day plan with a one-page owner review for one owner. Sample records, frozen at {E(j["status_date"])}; every color cites the record that set it.</p>')
    c = s["counts"]
    now = (f'<p class="pm-now"><b>This week:</b> {ov("success.counts.Red", c["Red"])} owners red, {ov("success.counts.Yellow", c["Yellow"])} yellow, '
           f'{ov("success.counts.Green", c["Green"])} green. Red owners get a call from the {E("Owner Onboarding Coordinator")} ({E(pp["Owner Onboarding Coordinator"])}) first, '
           'because their money is stuck, which is what an owner notices.</p>')
    rules = "".join(f'<li><b>{E(r["color"])}:</b> {E(r["meaning"])}. Test: {E(r["test"])}.</li>' for r in s["health_rules"])
    rows = ""
    for o in s["owners"]:
        why = "; ".join(f'{E(r["text"])} <code class="pm-path">{E(r["code"])}</code>' for r in o["reasons"]) or "nothing open"
        src = ", ".join(sorted({r["file"] for r in o["reasons"]})) or "the owner's intake record"
        ttv = (f'{ov("success.owners." + o["id"] + ".ttv_days", o["ttv_days"])} days, payout set for {ov("success.owners." + o["id"] + ".first_payout", o["first_payout"])} (draft)'
               if o["ttv_days"] is not None else (('not yet: no rent yet; ' if not o["rented"] else 'not yet; ') + ov("success.owners." + o["id"] + ".days_since_start", o["days_since_start"]) + ' days since management started'))
        rows += (f'<tr><td>{E(o["name"])}<div class="muted">{E(o["home"])}</div></td><td>{ochip("success.owners." + o["id"] + ".fit", o["fit"])}</td>'
                 f'<td>{ochip("success.owners." + o["id"] + ".health", o["health"])}</td><td>{why}<div class="pm-path">{E(src)}</div></td><td>{ttv}</td></tr>')
    honest = ('<p class="muted">What this color is and isn\'t: a status read from onboarding and money records, not a validated health score. With 8 owners and no history '
              'of owners leaving, there is nothing to test a score against yet. A real score would add vacancy days, statements sent on time, approvals waiting, and how fast the owner replies. '
              'Palmquay\'s own countersignature is missing on every agreement (the Broker of Record line is blank); that is Palmquay\'s step, so it does not change an owner\'s color.</p>')
    table = ('<h2>Every owner, sorted</h2><ul class="pm-terms">' + rules + '</ul>' + honest + '<table><thead><tr><th>Owner</th><th>Fit (before signing)</th><th>Status</th>'
             '<th>Why, from the records</th><th>Start to first payout (scheduled)</th></tr></thead><tbody>' + rows + '</tbody></table>')
    r, pl, qt = s["review"], s["plan"], s["quote"]
    me = next(o for o in s["owners"] if o["id"] == pl["owner"])
    review = (f'<h2>Owner review: {E(me["name"])}</h2><p class="lead">A one-page review the {E("Owner Onboarding Coordinator")} would walk the owner through. '
              'Amounts from the December statement, the lease, and the deposit transfer; the bank account shows its last 4 digits only.</p>'
              '<table><tbody>'
              f'<tr><th>Owner funds at the start of the month (the reserve)</th><td class="num">{ov("success.review.opening", r["opening"], True)}</td></tr>'
              f'<tr><th>Rent received in December (paid 2026-12-01; the December month-end records show it cleared 2026-12-03)</th><td class="num">{ov("success.review.rent", r["rent"], True)}</td></tr>'
              f'<tr><th>Management fee (9% of rent collected)</th><td class="num">{ov("success.review.fee", r["fee"], True)}</td></tr>'
              f'<tr><th>Held for the owner\'s approval: {E(qt["vendor"])} quote {E(qt["ref"])}, over the repair limit of {ov("success.review.repair_limit", r["repair_limit"], True)}; held, not spent, until the owner answers</th><td class="num">{ov("success.review.held", r["held"], True)}</td></tr>'
              f'<tr><th>Reserve kept for repairs</th><td class="num">{ov("success.review.reserve", r["reserve"], True)}</td></tr>'
              f'<tr><th>Proposed payout on the 10th: start + rent &minus; fee &minus; held &minus; reserve kept (a draft until the Trust Accountant, {E(pp["Trust Accountant"])}, pays it)</th><td class="num">{ov("success.review.payout", r["payout"], True)}</td></tr>'
              f'<tr><th>Payout account</th><td>ending {ov("success.review.bank_last4", r["bank_last4"])}</td></tr>'
              f'<tr><th>Security deposit: lease says / came over from the last manager / short</th><td class="num">{ov("success.review.deposit_lease", r["deposit_lease"], True)} / '
              f'{ov("success.review.deposit_moved", r["deposit_moved"], True)} / {ov("success.review.deposit_gap", r["deposit_gap"], True)}</td></tr>'
              f'<tr><th>Lease ends</th><td>{ov("success.review.lease_end", r["lease_end"])} ({ov("success.review.days_to_lease_end", r["days_to_lease_end"])} days after the status date)</td></tr>'
              '</tbody></table>')
    plan = ('<h2>30-60-90 day plan</h2><p class="lead">Day 0 is the day management started, '
            f'{ov("success.plan.start", pl["start"])}. Each step names who does it and the record it rests on.</p><table><thead><tr><th>By</th><th>What gets done</th><th>Who</th></tr></thead><tbody>'
            f'<tr><td class="nowrap">Day 30, {ov("success.plan.day30", pl["day30"])}</td><td>Close the {ov("success.review.deposit_gap", r["deposit_gap"], True)} deposit gap with the last manager; '
            f'get the owner\'s yes or no on the {ov("success.review.quote", r["quote"], True)} water heater quote; ask for a landlord policy in place of the homeowner policy.</td>'
            f'<td>{E(pp["Owner Onboarding Coordinator"])}, {E(pp["Property Manager"])}</td></tr>'
            f'<tr><td class="nowrap">Day 60, {ov("success.plan.day60", pl["day60"])}</td><td>Second payout on {ov("success.review.next_payout", r["next_payout"])}; walk the owner through the review above.</td>'
            f'<td>{E(pp["Trust Accountant"])}, {E(pp["Owner Onboarding Coordinator"])}</td></tr>'
            f'<tr><td class="nowrap">Day 90, {ov("success.plan.day90", pl["day90"])}</td><td>Tenant lease renewal: the lease ends {ov("success.review.lease_end", r["lease_end"])}; renewal rent is checked against three leased homes nearby, the same rule as before signing. '
            f'The owner\'s own agreement is separate: {E(me["term"])}, from {E(me["effective"])}.</td>'
            f'<td>{E(pp["Property Manager"])}</td></tr></tbody></table>')
    limits = '<p class="muted">What this is and isn\'t: no customer-success software is connected; colors come from written rules and records, and a person makes every call.</p>'
    return head + now + table + review + plan + limits


# ------------------------------------------------------------- who acts (12/16) -------------------------------------------------------------
# The author's ask (12/16): for each step, does the AI act alone, does a person approve, or does the AI only flag, decided by three questions
# (can it be undone cheaply, does a named person have to sign, what does a wrong answer cost). tools/authority.py runs at every build and
# writes controls/out/authority.json; this tab reads only that file, and each value carries its path (data-au). tests/check_authority.py recounts.
AU_CHIP = {"RUNS_ALONE": ("READY", "AI runs alone"), "PERSON_APPROVES": ("PERSON", "A person approves"), "FLAG_ONLY": ("HOLD", "AI only flags")}


def av(path_, value):
    return f'<span class="n" data-au="{E(path_)}">{E(f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else str(value))}</span>'


def authority_tab():
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", path("tools", "authority.py")], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
    if r.returncode != 0 or not os.path.exists(path("controls", "out", "authority.json")):
        return f'<h2>Who acts</h2><p class="lead">Not built: <code>python -I -X utf8 tools/authority.py</code> stopped: {E((r.stderr or r.stdout)[-300:])}</p>'
    A = jread("controls", "out", "authority.json")
    t, ru, wi = A["totals"], A["rules"], A["what_if"]
    head = ('<h2>Who acts: the AI alone, a person approves, or the AI only flags</h2><p class="lead">Every step the assistants log, and who acts on it. '
            'Three questions set each step\'s level by a written rule: can it be undone cheaply, does a named person have to sign, and what does a wrong answer cost. '
            f'The answers and the rule are Palmquay\'s sample policy in {pm_file("company/authority-rules.json")}; a level is never typed by hand. '
            'Read with the Sign-offs and Project tabs, where a person\'s own approvals show. Sample records.</p>')
    now = (f'<p class="pm-now"><b>Where it stands:</b> {av("totals.events", t["events"])} logged runs across six logs: '
           f'{av("totals.straight", t["straight"])} ran with no person needed ({av("totals.straight_pct", t["straight_pct"])}%), '
           f'{av("totals.needs_person", t["needs_person"])} needed a person ({av("totals.by_level.PERSON_APPROVES", t["by_level"]["PERSON_APPROVES"])} a person approves, '
           f'{av("totals.by_level.FLAG_ONLY", t["by_level"]["FLAG_ONLY"])} the AI only flags). '
           f'Mismatches between a step\'s level and what happened: {av("totals.log_mismatches", t["log_mismatches"])} in the logs, '
           f'{av("totals.record_mismatches", t["record_mismatches"])} in the records. Steps: {av("totals.steps", t["steps"])} '
           f'({av("totals.steps_by_level.RUNS_ALONE", t["steps_by_level"]["RUNS_ALONE"])} alone, {av("totals.steps_by_level.PERSON_APPROVES", t["steps_by_level"]["PERSON_APPROVES"])} '
           f'a person approves, {av("totals.steps_by_level.FLAG_ONLY", t["steps_by_level"]["FLAG_ONLY"])} flag only).</p>')
    qs = "".join(f'<li><b>{E(q_["ask"])}</b> ({E(" / ".join(q_["answers"]))})</li>' for q_ in ru["questions"])
    rl = "".join(f'<li><b>Rule {x["n"]}:</b> if {E(x["if"])}: {chip(*AU_CHIP[x["level"]])} {E(x["means"])}</li>' for x in ru["rule"])
    mr = "".join(f'<li><b>Rule {x["n"]}:</b> {E(x["what"])}</li>' for x in ru["mismatch_rules"])
    rules = (f'<div class="pm-grid"><div class="pm-box"><b>The three questions, then the rule, in order</b><ul class="pm-list">{qs}</ul><ul class="pm-list">{rl}</ul></div>'
             f'<div class="pm-box"><b>When the level and what happened disagree</b><ul class="pm-list">{mr}<li><b>Loosening:</b> {E(ru["loosen_rule"])}</li></ul></div></div>')
    mrows = ""
    for i, m in enumerate(A["record_mismatches"]):
        mrows += (f'<tr data-mismatch="{E(m["kind"])}-{E(m["ref"])}"><td>{chip("FAIL", "MISMATCH")}</td><td>{E(m["what"])}</td>'
                  f'<td><code>{E(m["note"][:220])}</code> {pm_file(m["record"])}</td><td class="nowrap">{av(f"record_mismatches.{i}.date", m["date"])}</td>'
                  f'<td>{E(m["who"])}</td><td>{E(m["next"])}</td><td class="nowrap">{av(f"record_mismatches.{i}.due", m["due"])}</td></tr>')
    for i, m in enumerate(A["log_mismatches"]):
        mrows += (f'<tr data-mismatch="log-{E(m["step"])}"><td>{chip("FAIL", "MISMATCH")}</td><td>{E(m["step"])}: {E(m["result"])}</td><td>{pm_file("audit/" + m["log"])}</td>'
                  f'<td class="nowrap">{av(f"log_mismatches.{i}.date", m["date"])}</td><td>{E(m["who"])}</td><td>{E(m["next"])}</td><td class="nowrap">{av(f"log_mismatches.{i}.due", m["due"])}</td></tr>')
    mism = ('<h2>Mismatches: where the level and what happened disagree</h2><p class="lead">The logs show no run where an assistant sent, signed, paid, approved, '
            'ordered, scheduled, or entered anything on a step a person owns. The records show two places where the work went past a person\'s approval.</p>'
            '<table><thead><tr><th>Flag</th><th>What</th><th>The record says</th><th>Date</th><th>Who answers</th><th>Next step (rule 6)</th><th>Due</th></tr></thead><tbody>'
            + (mrows or '<tr><td colspan="7" class="muted">none</td></tr>') + '</tbody></table>')
    srows = ""
    for i, s in enumerate(A["steps"]):
        ready = "yes" if s["loosen_ready"] else f'no, {s["loosen_left"]} more runs'
        srows += (f'<tr data-step="{E(s["id"])}" data-level="{E(s["level"])}"><td>{E(s["area"])}</td><td>{E(s["step"])} <span class="muted">({E(s["id"])})</span></td>'
                  f'<td>{E(s["undo"])}</td><td>{E(s["signer"])}</td><td>{E(s["cost"])}</td><td>{chip(*AU_CHIP[s["level"]])} <span class="muted">rule {s["rule"]}</span></td>'
                  f'<td>{E(s["who"])}</td><td>{E(s["why"])}</td><td class="num">{av(f"steps.{i}.runs", s["runs"])}</td><td class="num">{av(f"steps.{i}.held", s["held"])}</td>'
                  f'<td class="num">{av(f"steps.{i}.mismatches", s["mismatches"])}</td><td class="nowrap">{E(s["first"])} to {E(s["last"])}</td><td>{E(ready)}</td></tr>')
    steps = ('<h2>Every step, its three answers, and what its runs did</h2><table><thead><tr><th>Area</th><th>Step</th><th>Undone cheaply?</th><th>Named signer</th>'
             '<th>Wrong answer costs</th><th>Level</th><th>Who acts</th><th>Why</th><th class="num">Runs</th><th class="num">Held as its level says</th>'
             '<th class="num">Log mismatches</th><th>First to last run</th><th>Ready to loosen</th></tr></thead><tbody>' + srows + '</tbody></table>')
    arows = "".join(f'<tr><td>{E(a["area"])}</td><td class="num">{av(f"areas.{i}.events", a["events"])}</td><td class="num">{av(f"areas.{i}.alone", a["alone"])}</td>'
                    f'<td class="num">{av(f"areas.{i}.person", a["person"])}</td><td class="num">{av(f"areas.{i}.straight_pct", a["straight_pct"])}%</td></tr>'
                    for i, a in enumerate(A["areas"]))
    hrows = "".join(f'<tr><td class="nowrap">{av(f"history.{i}.date", h["date"])}</td><td class="num">{av(f"history.{i}.events", h["events"])}</td>'
                    f'<td class="num">{av(f"history.{i}.alone", h["alone"])}</td><td class="num">{av(f"history.{i}.person", h["person"])}</td>'
                    f'<td class="num">{av(f"history.{i}.running", h["running"])}</td><td class="num">{av(f"history.{i}.running_straight_pct", h["running_straight_pct"])}%</td>'
                    f'<td class="num">{av(f"history.{i}.running_log_mismatches", h["running_log_mismatches"])}</td></tr>' for i, h in enumerate(A["history"]))
    rates = ('<div class="pm-grid"><div><h2>The rate after each day\'s runs</h2><p class="muted">Recounted from the first run on each day; every day is kept.</p>'
             '<table><thead><tr><th>Date</th><th class="num">Runs</th><th class="num">Alone</th><th class="num">Needed a person</th><th class="num">Running total</th>'
             '<th class="num">Ran alone, so far</th><th class="num">Log mismatches, so far</th></tr></thead><tbody>' + hrows + '</tbody></table></div>'
             '<div><h2>By area</h2><table><thead><tr><th>Area</th><th class="num">Runs</th><th class="num">Alone</th><th class="num">Needed a person</th>'
             '<th class="num">Ran alone</th></tr></thead><tbody>' + arows + '</tbody></table></div></div>')
    wrows = "".join(f'<li>{chip("PASS" if w["caught"] else "FAIL", "CAUGHT" if w["caught"] else "MISSED")} What if {E(w["what"])}? Planted result: '
                    f'<code>{E(w["result"])}</code></li>' for w in wi["rows"])
    whatif = (f'<h2>What if an assistant acted alone on a step a person owns?</h2><p class="lead">Each time this page is built, the same rule runs again on a copy of the '
              f'runs with {av("what_if.planted", wi["planted"])} planted rows added; the logs themselves are never touched. Caught: {av("what_if.caught", wi["caught"])} of {wi["planted"]}.</p>'
              f'<ul class="pm-terms">{wrows}</ul><p class="muted">{pm_file("tests/check_authority.py")} plants the same rows in a throwaway copy of the files, '
              'runs the tool on it, and checks that every one is caught and the shipped logs are unchanged.</p>')
    limits = ('<p class="muted">What this is and isn\'t: the three answers for each step are Palmquay\'s sample policy; a real office sets its own with its counsel. '
              'The logs hold the assistants\' runs; a person\'s approval shows on the record it signs, which is why rule 5 reads the Sign-offs lines and the phase gates.</p>')
    return head + now + rules + mism + steps + rates + whatif + limits


def signoffs_tab():
    j = ops_load()
    if not j:
        return ops_missing("Sign-offs")
    s = j["signoffs"]
    pu = s["purchases"]
    a, b = pu["PQ-1042"], pu["CR-001"]
    c = s["counts"]
    head = ('<h2>Sign-offs: the Unit 4B purchase, step by step</h2><p class="lead">The checklist an auditor asks for: each step of the purchase in order, '
            'who signs it, under which rule, and what the record shows. A line shows signed only when its record names a person. The assistant prepares '
            'records and never signs. A typed name on a record counts as its sign-off here; no wet-ink or e-signature is checked. Sample records.</p>')
    now = (f'<p class="pm-now"><b>Where it stands:</b> {ov("signoffs.lines", s["lines"])} sign-off lines across the records: {ov("signoffs.counts.SIGNED", c["SIGNED"])} signed by a named person, '
           f'{ov("signoffs.counts.ROLE ONLY", c["ROLE ONLY"])} that name only a team or role, {ov("signoffs.counts.BLANK", c["BLANK"])} still blank. '
           f'Signed in the assistant\'s name: {ov("signoffs.ai_signed", s["ai_signed"])}.</p>')
    rules = ('<div class="pm-grid"><div class="pm-box"><b>Order PQ-1042, by the purchasing rules</b><ul class="pm-list">'
             f'<li>Total {ov("signoffs.purchases.PQ-1042.total", a["total"])} with freight: a {ov("signoffs.purchases.PQ-1042.type", a["type"])}.</li>'
             f'<li>Rule: {E(s["competition"])}. Lines over that: {E(", ".join(a["lines_over_min"]))}; each needs prices from {ov("signoffs.purchases.PQ-1042.min_suppliers", a["min_suppliers"])} suppliers.</li>'
             f'<li>Approver for this amount: {E(", ".join(a["approvers"]))}.</li></ul></div>'
             '<div class="pm-box"><b>Change request CR-001</b><ul class="pm-list">'
             f'<li>New total {ov("signoffs.purchases.CR-001.total", b["total"])}: still a {ov("signoffs.purchases.CR-001.type", b["type"])}; approver {E(", ".join(b["approvers"]))}.</li>'
             f'<li>It runs {ov("signoffs.purchases.CR-001.over_budget", b["over_budget"])} over the budget line, so it restarts at the first approver and needs funding before anyone signs.</li></ul></div></div>')
    rows = ""
    for st in s["steps"]:
        first = (f'<td class="num">{{LABEL}}</td><td>{ov("signoffs.steps." + st["id"] + ".step", st["step"])}</td><td>{E(st["who"])}</td><td>{E(st["rule"])}</td>')
        if not st["lines"]:
            rows += f'<tr>{first.replace("{LABEL}", st["id"])}<td class="muted">no sign-off line; the record itself is the proof</td><td></td><td>{pm_file(st["file"])}</td></tr>'
        for l in st["lines"]:
            rows += (f'<tr data-signoff="{E(l["file"])}#{l["n"]}" data-status="{E(l["status"])}">{first.replace("{LABEL}", l["label"])}<td><code>{E(l["text"])}</code></td>'
                     f'<td><span class="chip st-{OPS_CLS[l["status"]]}"><i aria-hidden="true">{PM_ICON.get(OPS_CLS[l["status"]], "&#8226;")}</i>{E(l["status"])}</span></td><td>{pm_file(l["file"])}</td></tr>')
    table = ('<h2>Every step and its sign-off line</h2><table><thead><tr><th class="num">#</th><th>Step</th><th>Who signs</th><th>Rule</th><th>Line in the record</th>'
             '<th>Status</th><th>Evidence</th></tr></thead><tbody>' + rows + '</tbody></table>')
    def money_cap(x):
        return "and up" if x is None else f"up to ${x:,}"
    tiers = ('<h2>The dollar rules</h2><div class="pm-grid"><table><thead><tr><th>Purchase type</th><th>Order total</th><th>Competition</th></tr></thead><tbody>'
             + "".join(f'<tr><td>{E(x["name"])}</td><td>{money_cap(x["max"])}</td><td>{E(x["competition"])}</td></tr>' for x in s["types"])
             + '</tbody></table><table><thead><tr><th>Order total</th><th>Who approves, in order</th></tr></thead><tbody>'
             + "".join(f'<tr><td>{money_cap(x["max"])}</td><td>{E(", ".join(x["approvers"]))}</td></tr>' for x in s["tiers"]) + '</tbody></table></div>')
    seq = ('<h2>Approval order: what the records show</h2><ul class="pm-terms">'
           + "".join(f'<li>{E(f["what"])}: <span class="src" data-src="{E(f["record"])}">{E(f["quote"])}</span> {pm_file(f["record"])}</li>' for f in s["sequence_flags"])
           + f'<li>One role, the Facilities Manager, approves the order, signs the approval checklist and the change request, and verifies completion: {E(", ".join(s["one_approver_steps"]))}. '
           'The rules allow a single approver at this dollar size. My read: a second person at close-out would separate approving from accepting.</li>'
           '<li>CR-001 is Palmquay\'s own change request; CO-CR-001 on the Documents tab is the supplier\'s change order that carries it.</li></ul>')
    notes = ('<p class="muted">The header tile\'s blank sign-off count covers the contractor approval packets on the Onboarding tab; this tab counts the Unit 4B purchase.</p>'
             '<p class="lead">What an auditor would ask next: who on the building staff checked the delivery (the receipt names no person), '
             'and who at Finance approved the budget (the funding record names the team only). Both are ROLE ONLY above.</p>'
             '<p class="muted">What this is and isn\'t: a checklist read from the records; no e-signature or purchasing software is connected, and nothing here signs, approves, or pays.</p>')
    return head + now + rules + seq + tiers + table + notes


def documents_tab():
    j = ops_load()
    if not j:
        return ops_missing("Documents")
    d = j["documents"]
    c = d["counts"]
    head = ('<h2>Documents: signatures and edits as they come in</h2><p class="lead">Nine sample copies of four documents arrive in any order. Each one is sorted '
            '(a signature, an edit, a duplicate, or a document Palmquay never sent), compared field by field with the version sent, and routed. '
            f'A change to money or terms is held for its owner. {E(d["limit"])} This is a filing system, not legal advice: the Broker of Record or Legal decides whether a copy binds anyone.</p>')
    now = (f'<p class="pm-now"><b>This batch:</b> {ov("documents.counts.SIGNATURE", c["SIGNATURE"])} signature copies, {ov("documents.counts.EDIT", c["EDIT"])} edits held, '
           f'{ov("documents.counts.DUPLICATE", c["DUPLICATE"])} duplicate, {ov("documents.counts.NEW", c["NEW"])} new document.</p>')
    drows = ""
    for k, v in d["docs"].items():
        drows += (f'<tr><td>{E(v["title"])}<div class="pm-path">{E(k)}</div></td><td>{ochip("documents.docs." + k + ".status", v["status"])}</td>'
                  f'<td class="num">{ov("documents.docs." + k + ".signed", v["signed"])} of {ov("documents.docs." + k + ".required", v["required"])}</td>'
                  f'<td>{E("; ".join(v["signed_by"])) or "none"}</td><td>{E("; ".join(v["waiting"])) or "nobody"}</td>'
                  f'<td class="num">{ov("documents.docs." + k + ".days_waiting", v["days_waiting"]) if "days_waiting" in v else ""}</td>'
                  f'<td class="nowrap">{ov("documents.docs." + k + ".chase_by", v["chase_by"]) if "chase_by" in v else ""}{" <b>overdue</b>" if v.get("overdue") else ""}</td><td>{E(v["owner"])}</td></tr>')
    docs = (f'<h2>Who still has to sign</h2><p class="lead">Days waiting run from the last copy received to the status date; the chase date is {d["chase_days"]} days after it, the company\'s chase rule.</p>'
            '<table><thead><tr><th>Document</th><th>Status</th><th class="num">Signed</th><th>Counted signatures</th><th>Waiting on</th><th class="num">Days waiting</th><th>Chase by</th><th>Owner</th></tr></thead><tbody>'
            + drows + '</tbody></table>')
    wd = {a["id"]: a.get("withdrawn_by") for a in d["arrivals"]}
    crow = "".join(f'<tr><td>{E(x["arrival"])}</td><td>{E(x["field"])}</td><td>&ldquo;{E(x["before"])}&rdquo;</td><td>&ldquo;{E(x["after"])}&rdquo;</td>'
                   f'<td>{E(x["to"])} ({E(j["success"]["people"].get(x["to"], ""))})</td><td>{("held" if x["held"] else "routed") + (", withdrawn by " + wd[x["arrival"]] if wd.get(x["arrival"]) else "")}</td></tr>' for x in d["changes"])
    changes = ('<h2>What changed: each copy compared with the version sent</h2>' f'<p class="lead">Compared: {E(d["compared"])}.</p><table><thead><tr><th>Arrival</th><th>Field</th><th>Version sent</th><th>Copy that came back</th><th>Goes to</th><th></th></tr></thead><tbody>'
               + crow + '</tbody></table>')
    arows = ""
    for a in d["arrivals"]:
        flag = ochip("documents.arrivals." + a["id"] + ".flag", a["flag"]) if a.get("flag") else ""
        note = a.get("note", "") + (f'; withdrawn by {a["withdrawn_by"]}' if a.get("withdrawn_by") else "")
        arows += (f'<tr><td>{E(a["id"])}</td><td class="nowrap">{E(a["arrived"])}</td><td>{E(a["document"])}</td><td>{E(a["from"])}</td>'
                  f'<td>{ov("documents.arrivals." + a["id"] + ".type", a["type"])}</td><td>{flag}</td><td>{E(note)}</td></tr>')
    arr = ('<h2>Every arrival, in order</h2><table><thead><tr><th>#</th><th>Arrived</th><th>Document</th><th>From</th><th>Type</th><th>Flag</th><th>What happens</th></tr></thead><tbody>'
           + arows + '</tbody></table>')
    return head + now + docs + changes + arr


def marketing_tab():
    j = ops_load()
    if not j:
        return ops_missing("Marketing")
    m = j["marketing"]
    L, lay, ex, pb = m["layers"], m["layout"], m["exec"], m["public"]
    head = ('<h2>Marketing: from records to the public</h2><p class="lead">One set of records feeds every audience. Each layer up shows less detail and stays true: '
            'every number below is read from the records, and the public page leaves out every name, address, and account. Sample records.</p>')
    names = [("owners", "Owners under agreement", "owners/"), ("vendors", "Contractors onboarded", "vendors/"), ("unit_4b_files", "Records in the Unit 4B purchase", "projects/unit-4b/"),
             ("crm_rows", "Owner leads in the CRM", "crm/out/crm.json"), ("call_cards", "Call cards", "crm/calls/"), ("finance_items", "Bill and income lines", "finance/inputs/items.csv"),
             ("arrivals", "Document arrivals", "ops/inputs/documents/"), ("audit_logs", "Audit logs, each hash-chained", "audit/")]
    l1 = (f'<h2>1. {E(L[0])}</h2><table><thead><tr><th>Record type</th><th class="num">Count</th><th>Where</th></tr></thead><tbody>'
          + "".join(f'<tr><td>{E(n)}</td><td class="num">{ov("marketing.layout." + k, lay[k])}</td><td><code class="pm-path">{E(w)}</code></td></tr>' for k, n, w in names) + '</tbody></table>')
    srows = "".join(f'<tr><td>{E(k)}</td><td class="num">{ov("marketing.sources." + k + ".0", v[0])}</td><td class="num">{ov("marketing.sources." + k + ".1", v[1])}</td></tr>'
                    for k, v in m["sources"].items())
    l2 = (f'<h2>2. {E(L[1])}</h2><p class="lead">Leads counted: {ov("marketing.leads_counted", m["leads_counted"])} (a duplicate and a lead who is already an owner are left out). '
          'Referrals have gone furthest so far; public records bring the most leads. Too few leads to call it a conversion rate yet. The owners in onboarding came before the CRM and '
          'their sources weren\'t recorded, so this table covers the CRM\'s leads: ' + ov("marketing.notes.open_leads", m["notes"]["open_leads"]) + ' open and ' + ov("marketing.notes.lost_leads", m["notes"]["lost_leads"]) + ' lost. Public records = county records and tax rolls; for-rent-by-owner = the owner\'s own rental listing; '
          'takeovers = an owner whose current manager is leaving.</p>'
          '<table><thead><tr><th>Where the lead came from</th><th class="num">Leads</th><th class="num">Reached a walk-through or later</th></tr></thead><tbody>' + srows + '</tbody></table>')
    l3 = (f'<h2>3. {E(L[2])}</h2><div class="pm-box"><ul class="pm-list">'
          f'<li>Owners in onboarding: {ov("marketing.exec.doors_now", ex["doors_now"])}. Palmquay\'s Broker of Record has countersigned {ov("marketing.notes.broker_countersigned", m["notes"]["broker_countersigned"])} of their agreements so far, and Whitlock still lacks an owner\'s signature. '
          f'If every counted open lead signed: {ov("marketing.exec.doors_with_pipeline", ex["doors_with_pipeline"])}, the {ov("marketing.notes.pipeline_doors", m["notes"]["pipeline_doors"])} doors in open leads added (pipeline as of {ov("marketing.notes.pipeline_date", m["notes"]["pipeline_date"])}); the best case.</li>'
          f'<li>Management fees (recurring): {ov("marketing.exec.december_fees", ex["december_fees"], True)} in December (2 homes rented); {ov("marketing.exec.fees_all_rented", ex["fees_all_rented"], True)} a month once all are rented; '
          f'{ov("marketing.exec.revenue_per_door", ex["revenue_per_door"], True)} a door a month at full rent.</li>'
          f'<li>Onboarding: {ov("marketing.exec.owners_ready", ex["owners_ready"])} of 8 owners fully ready; {ov("marketing.exec.days_to_first_payout", ex["days_to_first_payout"])} days from the start of management to a first scheduled payout where a tenant was in place.</li>'
          f'<li>Cash: {ov("marketing.notes.operating_balance", m["notes"]["operating_balance"], True)} in the operating account, {ov("marketing.exec.runway_months_now", ex["runway_months_now"])} months of runway at today\'s fees (Finances tab).</li></ul></div>')
    l4 = (f'<h2>4. {E(L[3])}</h2><p class="lead">The page an owner would get. Every number on it comes from the fee schedule or the December records: '
          f'{ov("marketing.public.fee_pct", pb["fee_pct"])}% management fee, {ov("marketing.public.leasing_fee_pct", pb["leasing_fee_pct"])}% of the first month to place a tenant, '
          f'payouts on day {ov("marketing.public.payout_day", pb["payout_day"])}, a ${ov("marketing.public.reserve", pb["reserve"])} reserve, '
          f'owner approval over ${ov("marketing.public.repair_limit", pb["repair_limit"])}, and {ov("marketing.public.days_to_first_payout", pb["days_to_first_payout"])} days to a first payout. '
          'Left out on purpose: owner and tenant names, addresses, bank digits, and which owners are red.</p>'
          '<p><a href="../ops/out/owner-one-pager.html">Open the owner one-pager</a> &middot; <a href="../ops/out/owner-one-pager.pdf">PDF</a></p>')
    return head + l1 + l2 + l3 + l4


# ------------------------------------------------------------- Phase 4f: Contacts (12/1) -------------------------------------------------------------
# Reads only the three spreadsheet files in crm/contacts/ (people, companies, touches). Each number is a data-ct span; tests/check_phase4f.py N6 compares each.
# Swap the three files for real ones with the same headers and rebuild: IDs are read as written and never renumbered.
CONTACTS_DIR = ("crm", "contacts")
CT_HEADERS = {"people": ["person_id", "name", "title", "company_id", "kind", "email", "phone", "ring", "notes"],
              "companies": ["company_id", "name", "type", "lane", "what_they_do", "website", "notes"],
              "touches": ["touch_id", "person_id", "company_id", "date", "channel", "kind", "result"]}
CT_ID = {"people": r"^P-\d{4}$", "companies": r"^C-\d{4}$", "touches": r"^T-\d{4}$"}
CT_RINGS = [("Inner", "the organization's own team"), ("Close", "signed business worked on now"),
            ("Active", "something open and moving with the team: an order, a quote, an invoice, a deal, an approval, a lease, a letter"),
            ("Known", "on file, nothing moving with the team now"), ("Cold", "gone quiet or said no")]
CT_TYPE_ORDER = ["Contractor", "Supplier", "Owner", "Property manager", "Association", "Partner", "Lead"]
CT_COLORS = {"Self": "#23395b", "Contractor": "#1d5a85", "Supplier": "#2a9d8f", "Owner": "#d9822b", "Property manager": "#8a6d3b", "Association": "#6a8d2f",
             "Partner": "#b0506a", "Lead": "#7b5ea7"}
CT_MORE = ["#c44e52", "#4c72b0", "#55a868", "#8172b3", "#937860", "#da8bc3", "#8c8c8c"]


def ct_load():
    folder = path(*CONTACTS_DIR)
    D = {}
    for k, head in CT_HEADERS.items():
        f = os.path.join(folder, k + ".csv")
        if not os.path.exists(f):
            return None
        rows = list(csv.reader(io.StringIO(open(f, encoding="utf-8", newline="").read())))
        got = rows[0] if rows else []
        D[k] = {"head": got, "rows": [dict(zip(got, r)) for r in rows[1:] if any(c.strip() for c in r)]}
    P, C, T = D["people"]["rows"], D["companies"]["rows"], D["touches"]["rows"]
    cos = {c.get("company_id"): c for c in C}
    pps = {x.get("person_id"): x for x in P}
    probs = [f"{k}.csv: the headers should be {', '.join(h)}" for k, h in CT_HEADERS.items() if D[k]["head"] != h]
    for k, rows in (("people", P), ("companies", C), ("touches", T)):
        ids = [r.get(CT_HEADERS[k][0], "") for r in rows]
        probs += [f"{k}.csv: {i or '(blank)'} is not a well-formed ID" for i in ids if not re.match(CT_ID[k], i)]
        probs += [f"{k}.csv: {i} appears {ids.count(i)} times" for i in sorted(set(ids)) if ids.count(i) > 1]
    probs += [f"{x.get('person_id')}: company {x.get('company_id') or '(blank)'} is not on the list" for x in P if x.get("company_id") not in cos]
    probs += [f"{t.get('touch_id')}: person {t.get('person_id') or '(blank)'} is not on the list" for t in T if t.get("person_id") not in pps]
    probs += [f"{t.get('touch_id')}: company {t.get('company_id') or '(blank)'} is not on the list" for t in T if t.get("company_id") not in cos]
    probs += [f"{t.get('touch_id')}: date {t.get('date') or '(blank)'} is not YYYY-MM-DD" for t in T if not re.match(r"^\d{4}-\d{2}-\d{2}$", t.get("date", ""))]
    selfs = [c["company_id"] for c in C if c.get("type") == "Self"]
    if len(selfs) > 1:
        probs.append(f"companies.csv: {len(selfs)} rows have type Self; one at most")
    by_p, by_c = {}, {}
    for t in T:
        by_p.setdefault(t.get("person_id"), []).append(t)
        by_c.setdefault(t.get("company_id"), []).append(t)
    for v in list(by_p.values()) + list(by_c.values()):
        v.sort(key=lambda t: (t.get("date", ""), t.get("touch_id", "")))
    return {"P": P, "C": C, "T": T, "cos": cos, "pps": pps, "by_p": by_p, "by_c": by_c, "probs": probs, "center": selfs[0] if len(selfs) == 1 else None}


def cv_(key, value):
    return f'<span class="n" data-ct="{E(key)}">{E(str(value))}</span>'


def ct_tally(rows, k):
    out = {}
    for r in rows:
        out[r.get(k, "")] = out.get(r.get(k, ""), 0) + 1
    return out


def ct_colors(types):
    extra = iter(CT_MORE * 4)
    return {t: CT_COLORS.get(t) or next(extra) for t in types}


def ct_ego(d, colors):
    """The ego network as an SVG: the center organization in the middle, every other company on one circle grouped by type, each person beside their company."""
    W = H = 960
    cx0, cy0, RC, RP, RL = 480, 480, 240, 30, 50
    center = d["center"]
    cname = d["cos"][center]["name"] if center else "Your organization"
    cid = center or "center"
    ring = [c for c in d["C"] if c["company_id"] != center]
    tord = {t: i for i, t in enumerate(CT_TYPE_ORDER)}
    ring.sort(key=lambda c: (tord.get(c.get("type"), len(tord)), c.get("type", ""), c["company_id"]))
    groups = []
    for c in ring:
        if not groups or groups[-1][0] != c.get("type"):
            groups.append((c.get("type"), []))
        groups[-1][1].append(c)
    slots = len(ring) + (len(groups) if len(groups) > 1 else 0)
    lines, nodes, labels = [], [], []
    pos, slot = {}, 0
    for t, cs in groups:
        for c in cs:
            a = -math.pi / 2 + 2 * math.pi * slot / max(slots, 1)
            pos[c["company_id"]] = (a, slot)
            slot += 1
        slot += 1 if len(groups) > 1 else 0
    on_center = [x for x in d["P"] if x.get("company_id") == center or x.get("company_id") not in d["cos"]]
    for c in ring:
        a, s = pos[c["company_id"]]
        x, y = cx0 + RC * math.cos(a), cy0 + RC * math.sin(a)
        lines.append(f'<line data-edge="{E(cid)}/{E(c["company_id"])}" x1="{cx0}" y1="{cy0}" x2="{x:.2f}" y2="{y:.2f}" class="ct-spoke"/>')
        ppl = [x_ for x_ in d["P"] if x_.get("company_id") == c["company_id"]]
        step = min(0.5, 2.0 / max(len(ppl), 1))
        for j, person in enumerate(ppl):
            b = a + (j - (len(ppl) - 1) / 2) * step
            px, py = x + RP * math.cos(b), y + RP * math.sin(b)
            lines.append(f'<line data-edge="{E(c["company_id"])}/{E(person["person_id"])}" x1="{x:.2f}" y1="{y:.2f}" x2="{px:.2f}" y2="{py:.2f}" class="ct-tie"/>')
            nodes.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="4.5" data-node="{E(person["person_id"])}" data-node-type="person" data-of="{E(c["company_id"])}" '
                         f'stroke="{colors.get(c.get("type"), "#8c8c8c")}" class="ct-person"><title>{E(person.get("name", ""))}, {E(person.get("title", ""))} ({E(c.get("name", ""))})</title></circle>')
        r = 7 + 1.5 * min(len(ppl), 6)
        nodes.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.1f}" data-node="{E(c["company_id"])}" data-node-type="company" data-type="{E(c.get("type", ""))}" data-slot="{s}" '
                     f'fill="{colors.get(c.get("type"), "#8c8c8c")}"><title>{E(c.get("name", ""))} ({E(c.get("type", ""))}): {len(ppl)} people</title></circle>')
        lx, ly = cx0 + (RC + RL) * math.cos(a), cy0 + (RC + RL) * math.sin(a)
        deg = math.degrees(a)
        left = math.cos(a) < 0
        name = c.get("name", "")
        short = name if len(name) <= 28 else name[:27].rstrip() + "…"
        labels.append(f'<text x="{lx:.2f}" y="{ly:.2f}" transform="rotate({deg + 180 if left else deg:.2f} {lx:.2f} {ly:.2f})" text-anchor="{"end" if left else "start"}" '
                      f'dominant-baseline="middle" class="ct-label">{E(short)}</text>')
    for j, person in enumerate(on_center):
        b = -math.pi / 2 + 2 * math.pi * j / max(len(on_center), 1)
        px, py = cx0 + 64 * math.cos(b), cy0 + 64 * math.sin(b)
        lines.append(f'<line data-edge="{E(cid)}/{E(person["person_id"])}" x1="{cx0}" y1="{cy0}" x2="{px:.2f}" y2="{py:.2f}" class="ct-tie"/>')
        nodes.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="4.5" data-node="{E(person["person_id"])}" data-node-type="person" data-of="{E(person.get("company_id", ""))}" '
                     f'stroke="{colors.get("Self", "#23395b")}" class="ct-person"><title>{E(person.get("name", ""))}, {E(person.get("title", ""))} ({E(cname)})</title></circle>')
    words = cname.split()
    half = (len(words) + 1) // 2
    two = [" ".join(words[:half]), " ".join(words[half:])] if len(words) > 1 else [cname]
    two = [w if len(w) <= 12 else w[:11] + "…" for w in two if w]
    ctext = "".join(f'<tspan x="{cx0}" dy="{"-0.2em" if i == 0 and len(two) > 1 else ("1.2em" if i else "0.35em")}">{E(w)}</tspan>' for i, w in enumerate(two))
    nodes.append(f'<circle cx="{cx0}" cy="{cy0}" r="36" data-node="{E(cid)}" data-node-type="{"company" if center else "center"}" data-type="Self" data-center="1" '
                 f'fill="{colors.get("Self", "#23395b")}"><title>{E(cname)}: {len(on_center)} people of its own</title></circle>'
                 f'<text x="{cx0}" y="{cy0}" text-anchor="middle" class="ct-center">{ctext}</text>')
    return (f'<svg id="ct-ego" viewBox="0 0 {W} {H}" role="img" aria-label="Ego network: {E(cname)} in the middle, {len(ring)} companies around it, {len(d["P"])} people">'
            + "".join(lines) + "".join(nodes) + "".join(labels) + "</svg>")


def contacts_tab():
    d = ct_load()
    if not d:
        return ('<h2>Contacts</h2><p class="lead">Not built yet: add <code>crm/contacts/people.csv</code>, <code>companies.csv</code>, and <code>touches.csv</code>, '
                'then rebuild.</p>')
    P, C, T = d["P"], d["C"], d["T"]
    files = {k: "/".join(CONTACTS_DIR) + f"/{k}.csv" for k in CT_HEADERS}
    center = d["center"]
    cname = d["cos"][center]["name"] if center else "Your organization"
    kinds, types, rings = ct_tally(P, "kind"), ct_tally(C, "type"), ct_tally(P, "ring")
    colors = ct_colors(list(types) + ["Self"])
    dates = sorted(t.get("date", "") for t in T)
    first, last = (dates[0], dates[-1]) if dates else ("none", "none")
    nodes = len(C) + len(P) + (0 if center else 1)
    head = (f'<h2>Contacts: the people and companies {E(cname)} works with</h2><p class="lead">One list of people and companies, kept in three spreadsheet files: '
            'people, companies, and touches (each email, call, meeting, or payment with someone outside the team). Every person and company has a permanent ID '
            '(P-0001, C-0001) that never changes, so a name, title, or company can change and every link still holds. Sample records: every name, email, and phone is made up.</p>')
    kl = " &middot; ".join(f'{E(k)} {cv_("kinds." + k, v)}' for k, v in kinds.items())
    now = (f'<p class="pm-now"><b>On the list:</b> {cv_("people", len(P))} people at {cv_("companies", len(C))} companies, {cv_("touches", len(T))} touches '
           f'from {cv_("first_touch", first)} to {cv_("last_touch", last)}. People by kind: {kl}.</p>')
    same = {}
    for x in P:
        same.setdefault(x.get("name", ""), []).append(x.get("person_id", ""))
    same = {k: v for k, v in same.items() if len(v) > 1 and k}
    def ids_(v):
        return ", ".join('<span class="id">' + E(i) + "</span>" for i in v)
    same_t = (" Same name, different people: " + "; ".join(f"{E(k)} ({ids_(v)})" for k, v in same.items())
              + ". Their IDs keep each one's touches apart.") if same else ""
    plist = ('<ul class="pm-list" data-ct-problems>' + "".join(f"<li>{E(x)}</li>" for x in d["probs"]) + "</ul>") if d["probs"] else ""
    check = (f'<p class="muted" data-ct-check>Checked when this page was built: every ID unique and well formed (P-, C-, T- and four digits), every person\'s company on the list, '
             f'and every touch naming a person and a company on the list. Problems found: {cv_("problems", len(d["probs"]))}.{same_t}</p>' + plist)
    views = ('<div class="ct-views" role="group" aria-label="Contacts view"><button type="button" data-ct-view="people" aria-pressed="true">People</button>'
             '<button type="button" data-ct-view="companies" aria-pressed="false">Companies</button>'
             '<button type="button" data-ct-view="ego" aria-pressed="false">Ego network</button></div>')
    # People
    kopts = "".join(f'<option value="{E(k)}">{E(k)}</option>' for k in kinds)
    copts = "".join(f'<option value="{E(c["company_id"])}">{E(c.get("name", ""))}</option>' for c in C)
    prow = ""
    for x in P:
        pid, co = x["person_id"], d["cos"].get(x.get("company_id"), {})
        tl = d["by_p"].get(pid, [])
        prow += (f'<tr data-ct-person="{E(pid)}" data-kind="{E(x.get("kind", ""))}" data-company="{E(x.get("company_id", ""))}" data-ring="{E(x.get("ring", ""))}" tabindex="0">'
                 f'<td><span class="id">{E(pid)}</span></td><td>{E(x.get("name", ""))}</td><td>{E(x.get("title", ""))}</td>'
                 f'<td>{E(co.get("name", x.get("company_id", "")))}</td><td>{E(x.get("kind", ""))}</td><td>{E(x.get("ring", ""))}</td>'
                 f'<td class="ct-mail">{E(x.get("email", ""))}</td><td class="nowrap">{E(x.get("phone", ""))}</td>'
                 f'<td class="num">{cv_("person." + pid + ".touches", len(tl))}</td><td class="nowrap">{cv_("person." + pid + ".last", tl[-1]["date"] if tl else "none")}</td></tr>')
    rl = "; ".join(f'{E(r)} ({E(m)}): {cv_("rings." + r, rings[r])}' for r, m in CT_RINGS if r in rings)
    rl += "".join(f'; {E(r)}: {cv_("rings." + r, n)}' for r, n in rings.items() if r not in dict(CT_RINGS))
    people = ('<div data-ct-pane="people"><div class="ct-filters"><label>Search <input id="ct-search" type="search" placeholder="a name, title, email, or ID"></label>'
              f'<label>Kind <select id="ct-kind"><option value="">All kinds</option>{kopts}</select></label>'
              f'<label>Company <select id="ct-company"><option value="">All companies</option>{copts}</select></label>'
              '<span class="muted" id="ct-shown"></span></div>'
              f'<p class="muted">Ring: how close the tie is, in circles like Dunbar\'s. {rl}.</p>'
              '<div class="ct-grid"><div class="ct-scroll"><table id="ct-people"><thead><tr><th>ID</th><th>Name</th><th>Title</th><th>Company</th><th>Kind</th><th>Ring</th>'
              '<th>Email</th><th>Phone</th><th class="num">Touches</th><th>Last touch</th></tr></thead><tbody>' + prow + '</tbody></table></div>'
              '<div id="ct-panel" data-ct-for="" class="ct-panel" aria-live="polite"><p class="muted">Click a person to see every touch with them, oldest first.</p></div></div></div>')
    # Companies
    crow = ""
    for c in C:
        k_ = c["company_id"]
        tl = d["by_c"].get(k_, [])
        n_p = sum(1 for x in P if x.get("company_id") == k_)
        crow += (f'<tr data-ct-company="{E(k_)}" data-type="{E(c.get("type", ""))}" tabindex="0"><td><span class="id">{E(k_)}</span></td><td>{E(c.get("name", ""))}</td>'
                 f'<td class="nowrap"><span class="dot" style="background:{colors.get(c.get("type"), "#8c8c8c")}"></span>{E(c.get("type", ""))}</td><td>{E(c.get("lane", ""))}</td>'
                 f'<td>{E(c.get("what_they_do", ""))}</td><td class="num">{cv_("company." + k_ + ".people", n_p)}</td><td class="num">{cv_("company." + k_ + ".touches", len(tl))}</td>'
                 f'<td class="nowrap">{cv_("company." + k_ + ".last", tl[-1]["date"] if tl else "none")}</td><td class="ct-mail">{E(c.get("website", ""))}</td>'
                 f'<td data-ct-col="notes">{E(c.get("notes", ""))}</td></tr>')
    own = ('<div class="pm-box ct-own" data-ct-own><b>Add your own company field.</b> Need a column only you track, like a contract renewal date, a region, or a rating? '
           'Name it and add it: it shows as a column below, you type into any company\'s row, and it saves as you type. This page has no server, so your fields stay in this '
           'browser only (when the browser allows saving page data); download the CSV to keep them. '
           '<label>Field name <input id="ct-field-name" type="text" maxlength="40" placeholder="e.g. Contract renewal"></label> '
           '<button type="button" id="ct-add-field" class="ap-btn">Add your own company field</button> '
           '<button type="button" id="ct-download" class="ap-btn">Download as CSV</button> '
           '<button type="button" id="ct-clear-fields" class="ap-btn ghost">Remove my fields</button> <span id="ct-field-msg" class="muted" role="status"></span></div>')
    companies = ('<div data-ct-pane="companies">' + own + '<p class="muted">Click a company to see its people.</p><div class="ct-scroll">'
                 '<table id="ct-companies"><thead><tr><th>ID</th><th>Company</th><th>Type</th><th>Lane</th><th>What they do</th><th class="num">People</th>'
                 '<th class="num">Touches</th><th>Last touch</th><th>Website</th><th data-ct-col="notes">Notes</th></tr></thead><tbody>' + crow + '</tbody></table></div></div>')
    # Ego network
    legend = "".join(f'<span><span class="dot" style="background:{colors[t]}"></span>{E(t)} {cv_("types." + t, n)}</span>' for t, n in types.items())
    who = f"{E(cname)} sits in the middle" if center else "you sit in the middle"
    explain = (f'<p class="lead" data-ct-explain>An ego network is a map of one organization\'s own ties (drawn like this, it is called a sociogram): {who}, each company it '
               'works with sits on the outer circle, grouped by type, and each person sits beside their company.</p>')
    count = (f'<p class="muted">{cv_("ego.nodes", nodes)} dots: {cv_("companies", len(C))} companies{" (the one in the middle included)" if center else " and one center"} '
             f'and {cv_("people", len(P))} people. Click a person to see their touches, or a company to see its people.</p>')
    ego = ('<div data-ct-pane="ego">' + explain + count + f'<div class="ct-legend">{legend}</div><div class="ct-ego">' + ct_ego(d, colors) + '</div></div>')
    swap = ('<div class="pm-box ct-swap" data-ct-swap><b>Use it with your real people.</b> Replace the three files in <code>crm/contacts/</code> '
            f'({pm_file(files["people"])}, {pm_file(files["companies"])}, {pm_file(files["touches"])}) with your own, keep the same headers, and rebuild with '
            '<code>python -I -X utf8 dashboard/build.py</code>. Every ID stays put: the build reads each ID as written and never renumbers, so a person keeps the same ID '
            'when their name, title, or company changes, and a new person gets the next free number from you. A company row with type Self becomes the middle of the ego network. '
            'A broken ID or link shows above under Problems found.</div>')
    limits = ('<p class="muted">What this is and isn\'t: a contact list read from three files. Nothing here emails, calls, or syncs with another system; '
              'touches are logged by a person in the touches file.</p>')
    payload = {"center": center, "centerName": cname, "headers": CT_HEADERS["companies"], "companies": [{h: c.get(h, "") for h in CT_HEADERS["companies"]} for c in C],
               "cnames": {c["company_id"]: c.get("name", "") for c in C},
               "people": {x["person_id"]: {k: x.get(k, "") for k in ("name", "title", "company_id", "kind", "email", "phone", "ring", "notes")} for x in P},
               "touches": {pid: [[t.get("touch_id", ""), t.get("date", ""), t.get("channel", ""), t.get("kind", ""), t.get("result", ""), t.get("company_id", "")] for t in ts]
                           for pid, ts in d["by_p"].items()}}
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return (head + now + check + views + people + companies + ego + swap + limits
            + f'<script id="contacts-data" type="application/json">{data}</script>')


CONTACTS_CSS = """
.ct-views{display:flex;gap:6px;margin:12px 0 8px}.ct-views button{font:inherit;font-weight:600;padding:6px 14px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
.ct-views button[aria-pressed=true]{background:var(--accent);border-color:var(--accent);color:#fff}
[data-ct-pane]{display:none}section[data-ct-view=people] [data-ct-pane=people],section[data-ct-view=companies] [data-ct-pane=companies],section[data-ct-view=ego] [data-ct-pane=ego]{display:block}
section[data-tab=contacts]:not([data-ct-view]) [data-ct-pane=people]{display:block}
.ct-filters{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:4px 0 8px;font-size:13px}.ct-filters input,.ct-filters select,.ct-own input{font:inherit;padding:5px 8px;border:1px solid var(--line);border-radius:6px;margin-left:4px}
.ct-grid{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:14px;align-items:start}.ct-scroll{overflow-x:auto}
#ct-people tbody tr,#ct-companies tbody tr{cursor:pointer}#ct-people tbody tr:hover,#ct-companies tbody tr:hover,tr.ct-on{background:var(--soft)}
#ct-people .id,#ct-companies .id{white-space:nowrap}.ct-mail{font-size:12px;color:var(--ink2)}.ct-panel{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;position:sticky;top:8px;font-size:13px}
.ct-panel h3{margin:0 0 4px;font-size:15px}.ct-panel table{font-size:12px}.ct-panel th,.ct-panel td{padding:5px 6px}
.ct-own{margin:8px 0}.ct-own label{margin:0 6px}.ct-swap{margin:14px 0 8px}#ct-companies td input{font:inherit;width:9em;padding:3px 6px;border:1px solid var(--line);border-radius:5px}
.ct-legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12.5px;margin:4px 0 6px}.ct-ego{max-width:900px}.ct-ego svg{width:100%;height:auto;display:block}
.ct-spoke{stroke:#b9c7d4;stroke-width:1.2}.ct-tie{stroke:#cfd8e0;stroke-width:1}.ct-person{fill:#fff;stroke-width:2;cursor:pointer}#ct-ego circle[data-node-type=company]{cursor:pointer;stroke:#fff;stroke-width:1.5}
#ct-ego circle:hover{stroke:#222}.ct-label{font-size:11.5px;fill:#33475b}.ct-center{font-size:12px;font-weight:600;fill:#fff;pointer-events:none}
@media (max-width:1000px){.ct-grid{grid-template-columns:1fr}.ct-panel{position:static}}
"""


CONTACTS_JS = r"""
(function(){
  var sec=document.querySelector('section[data-tab="contacts"]');if(!sec)return;
  var el=document.getElementById('contacts-data');if(!el)return;
  var d=JSON.parse(el.textContent),KEY='palmquay-contacts-fields-v1',mem=null;
  function esc(t){return String(t==null?'':t).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function fresh(){return {fields:[],values:{}};}
  function load(){try{var t=window.localStorage.getItem(KEY);return t?JSON.parse(t):(mem||fresh());}catch(e){return mem||fresh();}}
  function save(s){mem=s;try{window.localStorage.setItem(KEY,JSON.stringify(s));}catch(e){}}
  function wipe(){mem=null;try{window.localStorage.removeItem(KEY);}catch(e){}}
  var canSave=(function(){try{window.localStorage.setItem(KEY+'-t','1');window.localStorage.removeItem(KEY+'-t');return true;}catch(e){return false;}})();
  var st=load();if(!st||!st.fields||!st.values)st=fresh();
  var rows=[].slice.call(sec.querySelectorAll('tr[data-ct-person]')),kind=document.getElementById('ct-kind'),co=document.getElementById('ct-company'),
      q=document.getElementById('ct-search'),panel=document.getElementById('ct-panel'),shown=document.getElementById('ct-shown');
  function setView(v){sec.setAttribute('data-ct-view',v);[].forEach.call(sec.querySelectorAll('button[data-ct-view]'),function(b){b.setAttribute('aria-pressed',b.getAttribute('data-ct-view')===v?'true':'false');});}
  function filter(){var k=kind.value,c=co.value,t=(q.value||'').trim().toLowerCase(),n=0;
    rows.forEach(function(r){var ok=(!k||r.getAttribute('data-kind')===k)&&(!c||r.getAttribute('data-company')===c)&&(!t||r.textContent.toLowerCase().indexOf(t)>=0);r.hidden=!ok;if(ok)n++;});
    shown.textContent=n+' of '+rows.length+' people shown';}
  function hash(extra){try{history.replaceState(null,'','#tab=contacts'+(extra||''));}catch(e){}}
  function person(pid){var x=d.people[pid];if(!x)return;var ts=d.touches[pid]||[];
    rows.forEach(function(r){r.classList.toggle('ct-on',r.getAttribute('data-ct-person')===pid);});
    var h='<h3>'+esc(x.name)+' <span class="id">'+esc(pid)+'</span></h3><p class="muted">'+esc(x.title)+' &middot; '+esc(d.cnames[x.company_id]||x.company_id)+' &middot; '+esc(x.kind)+(x.ring?' &middot; ring '+esc(x.ring):'')+'</p>';
    var reach=[x.email,x.phone].filter(function(v){return v;});if(reach.length)h+='<p>'+reach.map(esc).join(' &middot; ')+'</p>';
    if(x.notes)h+='<p class="muted">'+esc(x.notes)+'</p>';
    if(ts.length){h+='<table><thead><tr><th>Date</th><th>How</th><th>What</th><th>Result</th></tr></thead><tbody>'+ts.map(function(t){
      return '<tr data-ct-touch="'+esc(t[0])+'"><td class="nowrap">'+esc(t[1])+'</td><td>'+esc(t[2])+'</td><td>'+esc(t[3])+'</td><td>'+esc(t[4])+' <span class="id muted">'+esc(t[0])+'</span></td></tr>';}).join('')+'</tbody></table>';}
    else{h+='<p data-ct-none class="muted">'+(d.center&&x.company_id===d.center?'No touches logged: touches record contact with people outside the team, and this person is on '+esc(d.centerName)+'\'s own team.':'No touches logged yet.')+'</p>';}
    panel.innerHTML=h;panel.setAttribute('data-ct-for',pid);hash('&person='+pid);}
  function showCompany(cid){kind.value='';q.value='';co.value=cid;filter();setView('people');hash('&company='+cid);}
  rows.forEach(function(r){r.addEventListener('click',function(){person(r.getAttribute('data-ct-person'));});
    r.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();person(r.getAttribute('data-ct-person'));}});});
  [kind,co].forEach(function(s){s.addEventListener('change',filter);});q.addEventListener('input',filter);
  [].forEach.call(sec.querySelectorAll('button[data-ct-view]'),function(b){b.addEventListener('click',function(){setView(b.getAttribute('data-ct-view'));hash('&view='+b.getAttribute('data-ct-view'));});});
  var tbl=document.getElementById('ct-companies');
  [].forEach.call(tbl.querySelectorAll('tbody tr[data-ct-company]'),function(tr){
    tr.addEventListener('click',function(e){if(e.target&&e.target.tagName==='INPUT')return;showCompany(tr.getAttribute('data-ct-company'));});
    tr.addEventListener('keydown',function(e){if(e.target===tr&&(e.key==='Enter'||e.key===' ')){e.preventDefault();showCompany(tr.getAttribute('data-ct-company'));}});});
  var svg=document.getElementById('ct-ego');
  if(svg)svg.addEventListener('click',function(e){var n=e.target&&e.target.closest?e.target.closest('[data-node]'):null;if(!n)return;var id=n.getAttribute('data-node');
    if(n.getAttribute('data-node-type')==='person'){kind.value='';co.value='';q.value='';filter();setView('people');person(id);}
    else if(n.getAttribute('data-center')!=='1'){showCompany(id);}});
  var nm=document.getElementById('ct-field-name'),msg=document.getElementById('ct-field-msg'),clr=document.getElementById('ct-clear-fields');
  function drawFields(){[].forEach.call(tbl.querySelectorAll('[data-ct-custom]'),function(x){x.parentNode.removeChild(x);});
    var hr=tbl.querySelector('thead tr'),nth=hr.querySelector('th[data-ct-col="notes"]');
    st.fields.forEach(function(f){var th=document.createElement('th');th.setAttribute('data-ct-custom','');th.textContent=f;hr.insertBefore(th,nth);});
    [].forEach.call(tbl.querySelectorAll('tbody tr[data-ct-company]'),function(tr){var cid=tr.getAttribute('data-ct-company'),ntd=tr.querySelector('td[data-ct-col="notes"]');
      st.fields.forEach(function(f){var td=document.createElement('td');td.setAttribute('data-ct-custom','');var i=document.createElement('input');i.type='text';
        i.setAttribute('data-ct-field',f);i.setAttribute('aria-label',f+', '+(d.cnames[cid]||cid));i.value=((st.values[cid]||{})[f])||'';
        i.addEventListener('input',function(){st.values[cid]=st.values[cid]||{};st.values[cid][f]=i.value;save(st);});td.appendChild(i);tr.insertBefore(td,ntd);});});
    clr.disabled=!st.fields.length;}
  document.getElementById('ct-add-field').addEventListener('click',function(){var f=(nm.value||'').trim();
    if(!f){msg.textContent='Type a field name first.';return;}
    if(d.headers.concat(st.fields).some(function(x){return x.toLowerCase()===f.toLowerCase();})){msg.textContent='"'+f+'" is already a column; pick another name.';return;}
    st.fields.push(f);save(st);nm.value='';msg.textContent='Added "'+f+'". Type into any company’s row; '+(canSave?'it saves in this browser as you type.':'this browser is not saving page data, so your fields last until you reload; download the CSV to keep them.');drawFields();});
  clr.addEventListener('click',function(){st=fresh();wipe();drawFields();msg.textContent='Your fields are removed from this browser.';});
  function cell(v){v=v==null?'':String(v);return /[",\r\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v;}
  function csvText(){var lines=[d.headers.concat(st.fields).map(cell).join(',')];
    d.companies.forEach(function(c){lines.push(d.headers.map(function(h){return cell(c[h]);}).concat(st.fields.map(function(f){return cell((st.values[c.company_id]||{})[f]);})).join(','));});
    return lines.join('\n')+'\n';}
  window.palmquayContacts={csv:csvText};
  document.getElementById('ct-download').addEventListener('click',function(){var b=new Blob([csvText()],{type:'text/csv;charset=utf-8'}),u=URL.createObjectURL(b),a=document.createElement('a');
    a.href=u;a.setAttribute('download','companies.csv');document.body.appendChild(a);a.click();document.body.removeChild(a);setTimeout(function(){try{URL.revokeObjectURL(u);}catch(e){}},1000);
    msg.textContent='Downloaded companies.csv: '+d.companies.length+' companies'+(st.fields.length?' plus your '+st.fields.length+' field'+(st.fields.length>1?'s':''):'')+'.';});
  function fromHash(){var h=location.hash.replace('#','');if(!/(?:^|&)tab=contacts\b/.test(h))return;
    function g(k){var m=new RegExp('(?:^|&)'+k+'=([^&]*)').exec(h);return m?decodeURIComponent(m[1]):'';}
    var v=g('view'),pid=g('person'),cid=g('company'),k=g('kind'),t=g('q');
    if(k)kind.value=k;if(cid)co.value=cid;if(t)q.value=t;filter();
    if(pid&&d.people[pid]){setView('people');person(pid);}else if(v==='companies'||v==='ego'){setView(v);}else{setView('people');}}
  drawFields();filter();setView('people');fromHash();window.addEventListener('hashchange',fromHash);
  sec.setAttribute('data-ct-ready','1');
})();
"""


# ------------------------------------------------------------- one email, every gate (12/18) -------------------------------------------------------------
# The author's ask (12/18): the demo shows every part of the system his two-page sheet names, with one owner email walked through every gate.
# crm/outreach/gates/gates.py runs at every build and writes crm/outreach/gates/out/gates.json; this tab reads only that file and the gate
# rules, and each value carries its path (data-gt). tests/check_gates.py recounts.
GT_CHIP = {"PASS": ("PASS", "PASS"), "FLAG": ("HOLD", "FLAG"), "RECHECK": ("HOLD", "PASS, RE-READ"), "STOP": ("FAIL", "STOP"),
           "HELD": ("PERSON", "HELD FOR A PERSON"), "WAITING": ("WAITING", "AFTER THE SEND")}


def gv(path_, value):
    return f'<span class="n" data-gt="{E(path_)}">{E(str(value))}</span>'


def gt_chip(res):
    return chip(*GT_CHIP.get(res, ("WAITING", res)))


def gates_tab():
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", path("crm", "outreach", "gates", "gates.py")], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
    if r.returncode != 0 or not os.path.exists(path("crm", "outreach", "gates", "out", "gates.json")):
        return f'<h2>One email, every gate</h2><p class="lead">Not built: <code>python -I -X utf8 crm/outreach/gates/gates.py</code> stopped: {E((r.stderr or r.stdout)[-300:])}</p>'
    G = jread("crm", "outreach", "gates", "out", "gates.json")
    R = jread("crm", "outreach", "gates", "rules.json")
    PT = G["parts"]
    tabs = dict(TABS)
    fi = next(i for i, x in enumerate(G["runs"]) if x["lead"] == G["featured"]["lead"] and x["step"] == G["featured"]["step"])
    F = G["runs"][fi]
    t = G["totals"]
    head = ('<h2>One email, every gate</h2><p class="lead">One owner email from the Outreach tab\'s campaign, followed through every gate it passes before '
            f'{E(G["rep"])}, the Owner Growth Lead, sends it himself. Each gate names the part of my own system it stands for: these are the same steps I run on my '
            'own outreach, rebuilt on Palmquay\'s sample records, so no one\'s real data is shown. A plain script, <code>crm/outreach/gates/gates.py</code>, with no AI model in it, '
            f'works out every result from the records and the written rules ({pm_file("crm/outreach/gates/rules.json")}); the status date is {gv("status_date", G["status_date"])}.</p>'
            f'<p class="pm-now"><b>This run:</b> {gv("totals.drafts", t["drafts"])} campaign drafts went through the gates; {gv("totals.held_for_person", t["held_for_person"])} '
            f'are held for {E(G["rep"])} and {gv("totals.stopped", t["stopped"])} were stopped. {gv("totals.flags", t["flags"])} flags wait on him where two records disagree. '
            f'Emails sent by this system: {gv("totals.sent_by_this_system", t["sent_by_this_system"])}, because no email tool is connected.</p>')
    opts = f'<option value="feat">{E(F["lead"])} &middot; {E(G["runs"][fi]["to"])} &middot; email {E(F["step"][1:])}, due {E(F["date"])}</option>' + "".join(
        f'<option value="{E(w["id"])}">Planted: {E(w["what"])}</option>' for w in G["what_if"]["rows"])
    legend = "".join(f'<span>{gt_chip(k_)} {E(v_)}</span>' for k_, v_ in (("PASS", "it goes on"), ("FLAG", "two records disagree; a named person answers"),
                     ("RECHECK", "the record gets read again first"), ("HELD", "waits for a person"), ("STOP", "nothing goes out"), ("WAITING", "happens after he sends it")))
    words = (("The CRM", "Palmquay's list of owners it writes to, with each owner's next step and when it's due."),
             ("County record", "who the county says owns the home, and when it sold. A sample file stands in for the county site."),
             ("Bounce list", "every email address that ever came back undeliverable, from any list."),
             ("Template", "the approved wording. Only the [brackets] change for each owner."),
             ("Flag", "two records disagree. The email can go on, and a named person answers by a due date."),
             ("Re-read", "a record read more than a week before the send date gets read again first."),
             ("Held", "the system's part is done; it waits for a person's approval."),
             ("Stop", "the email doesn't go out, and the reason is shown."),
             ("The start report", "what the rep sees before the batch: what changed, the narrowest step, what's waiting, and what's due."),
             ("The rep", f"{G['rep']}, the Owner Growth Lead, who approves and sends every email himself."))
    guide = ('<div class="gt-guide"><b>How to follow it</b><ol>'
             '<li>Press <b>Next gate</b>. The email moves one gate, and the line under the buttons says what happened in plain words.</li>'
             '<li>Read the lit card: the question that gate asks, and its answer for this email.</li>'
             '<li>Open <b>The rule and the records</b> on any card for the written rule and the files it read. The grey tags name the part of my own system that gate stands for.</li></ol>'
             '<p>Short on time? Press <b>Run every gate</b>. Want to see one stop? Pick a <b>Planted</b> email in the Email box.</p>'
             '<div class="gt-legend"><b>What each result means:</b> ' + legend + '</div>'
             '<details class="gt-words"><summary>Words used on this page, in plain English</summary><dl>'
             + "".join(f'<dt>{E(a_)}</dt><dd>{E(b_)}</dd>' for a_, b_ in words) + '</dl></details></div>')
    jumps = (("gt-h-gates", "The gates"), ("gt-h-every", "Every draft"), ("gt-h-rates", "Rates and flags"), ("gt-h-g9", "Gate 9"), ("gt-h-g10", "Gate 10"),
             ("gt-h-g11", "Gate 11"), ("gt-h-whatif", "Planted breaks"), ("gt-h-parts", "Every part of my system"))
    jump = '<div class="gt-jump"><span class="muted">Jump to:</span> ' + "".join(f'<button type="button" data-jump="{a_}">{E(b_)}</button>' for a_, b_ in jumps) + '</div>'
    controls = (guide + jump + '<div class="gt-controls"><label>Email <select id="gt-which">' + opts + '</select></label> '
                '<button type="button" id="gt-next">Next gate</button> <button type="button" id="gt-all">Run every gate</button> '
                '<button type="button" id="gt-reset">Start over</button> '
                f'<button type="button" id="gt-approve" disabled>Approve as {E(G["rep"])}</button> '
                '<button type="button" id="gt-open" aria-pressed="false">Open every card</button></div>'
                '<p class="pm-now" id="gt-state">Press <b>Next gate</b> to walk it through one gate at a time. Every result below is already worked out from the records.</p>'
                '<ol class="gt-strip" id="gt-strip" aria-label="The eleven gates">' + "".join(f'<li data-s="{E(g["id"])}"><b>{g["n"]}</b> {E(g["name"])}</li>' for g in R["gates"]) + '</ol>'
                '<ol class="gt-decisions" id="gt-decisions"></ol>')
    email = ('<p class="pm-now" id="gt-plant" hidden></p>'
             f'<div class="callcard gt-email"><b>The email</b> <span class="muted">to {E(F["to"])}, campaign email {E(F["step"][1:])}, scheduled {E(F["date"])}</span>'
             f'<div class="calltitle">Subject: {E(F["subject"])}</div><div style="white-space:pre-line">{E(F["body"])}</div></div>')

    chips_by_gate = {}
    for k_, lab, box, mine, st, where, anc in PT["parts"]:
        if st == "here" and where == "gates" and anc in {g["id"] for g in R["gates"]}:
            chips_by_gate.setdefault(anc, []).append(f'<span class="gt-part" title="{E(mine)}">{E(lab)}</span>')
    S = G["start"]
    SRp, RS = S["report"], {x["id"]: x for x in R["start_report"]}
    cur, nar, wt, la, le, fl = SRp["current"], SRp["narrowest"], SRp["waiting"], SRp["lookahead"], SRp["learning"], SRp["files"]
    kind_words = {"CO_OWNER_NOT_IN_CRM": "a co-owner not in the CRM", "REPLY_NOT_IN_LOG": "a reply not in the try log"}

    def srow(i, body):
        return f'<tr data-sr="{i}"><th>{E(RS[i]["name"])}</th><td>{body}<div class="muted">Rule: {E(RS[i]["rule"])}</div></td></tr>'
    nar_n = next(x["n"] for x in R["gates"] if x["id"] == nar["gate"])
    mv = nar["move"]
    first = la["first"]
    start_report = ('<div class="gt-report"><b>The start report</b> <span class="muted">what ' + E(G["rep"]) + ' sees before the batch, each line worked out from the records</span>'
        '<table class="gt-sr"><tbody>'
        + srow("current", f'As of {gv("start.report.current.status_date", cur["status_date"])}: {gv("start.report.current.owners", cur["owners"])} owners in the campaign, '
               f'{gv("start.report.current.drafts", cur["drafts"])} emails drafted. Newest message {E(cur["newest_message"]["id"])} on {gv("start.report.current.newest_message.date", cur["newest_message"]["date"])}, '
               f'newest bounce {gv("start.report.current.newest_bounce", cur["newest_bounce"])}, newest lesson {gv("start.report.current.newest_lesson", cur["newest_lesson"])}.')
        + srow("narrowest", f'Gate {nar_n}, {E(nar["name"])}: {gv("start.report.narrowest.passed", nar["passed"])} of {gv("start.report.narrowest.reached", nar["reached"])} emails passed without a flag '
               f'(owners {E(", ".join(nar["leads"]))}). '
               + (f'First move: {E(mv["who"])} will {E(mv["what"])} for {E(mv["lead"])}, due {gv("start.report.narrowest.move.due", mv["due"])}.' if mv else 'Nothing held there.'))
        + srow("waiting", f'{gv("start.report.waiting.held", wt["held"])} emails held for {E(wt["who"])} to approve. {len(wt["flags"])} open flags: '
               + "; ".join(f'{E(kind_words.get(f["kind"], f["kind"].lower()))} ({E(f["lead"])}), {E(f["who"])}, due {gv(f"start.report.waiting.flags.{i}.due", f["due"])}' for i, f in enumerate(wt["flags"])) + '.')
        + srow("lookahead", f'{gv("start.report.lookahead.due_14", la["due_14"])} next steps due within 14 days, {gv("start.report.lookahead.late", la["late"])} of them late. '
               + (f'First: {E(first["owner"])}, {E(first["action"][:1].lower() + first["action"][1:])}, due {gv("start.report.lookahead.first.due", first["due"])}.' if first else ''))
        + srow("learning", f'{gv("start.report.learning.kinds", le["kinds"])} kinds of mistake in the lessons; {gv("start.report.learning.repeats", le["repeats"])} repeated; '
               f'{gv("start.report.learning.without_check", le["without_check"])} repeats without a check.')
        + srow("files", f'{gv("start.report.files.ok", fl["ok"])} of {gv("start.report.files.checked", fl["checked"])} files the gates read are there, open, and match tests/LOCK.txt.'
               + ("" if not fl["problems"] else " Changed: " + ", ".join(E(x["file"]) + " (" + E(x["problem"]) + ")" for x in fl["problems"]) + "."))
        + '</tbody></table></div>')
    extra = {
        "start": (f'<div class="muted">The rule file, read first: <q>{E(S["rule_quote"] or "")}</q> ({pm_file("CLAUDE.md")}); the outreach rules say: <q>{E(S["send_note"])}</q> '
                  f'They agree a person sends: {gv("start.agree", S["agree"])}. '
                  'People sign in to every account themselves at the start of the day; the assistant never types a password.</div>' + start_report),
        "record": "",
        "bounce": f'<div class="muted">The list holds every address that ever bounced: {gv("bounces.list_count", G["bounces"]["list_count"])} so far ({pm_file("crm/outreach/gates/inputs/bounced-ever.csv")}).</div>',
        "writing": '<ul class="gt-rules">' + "".join(f'<li>{chip("PASS" if w["ok"] else "FAIL", w["id"])} {E(next(x["rule"] for x in R["writing"] if x["id"] == w["id"]))}: '
                                                     f'<span class="muted">{E(w["detail"])}</span></li>' for w in next(g for g in F["gates"] if g["gate"] == "writing")["rules"]) + '</ul>',
        "person": (f'<div class="muted">The Who acts tab sets sending an owner email at <a href="#tab=authority">a person approves</a>. Approve here only records his decision in this browser; '
                   'he still sends it from his own mailbox.</div>'),
    }
    plain_words = {
        ("start", "PASS"): "The day starts from the written rules and the start report: what changed, the narrowest step, who is waiting, and what is due.",
        ("start", "STOP"): "The rule files disagree about who sends, so nothing starts until someone fixes the rules.",
        ("pick", "PASS"): "This owner is enrolled in the campaign and this email is on its schedule, so the system picks them up.",
        ("pick", "STOP"): "This email isn't on the campaign's schedule, so it isn't picked and nothing goes out.",
        ("record", "PASS"): "The county still lists this person as the owner, and the home isn't for sale, so writing to them still makes sense.",
        ("record", "FLAG"): "The county names a second owner the CRM doesn't have. The email goes on, and a flag asks the rep to add the co-owner or note why it goes to one owner.",
        ("record", "RECHECK"): "The record was read more than a week before this email's date, so it gets read again first.",
        ("record", "STOP"): "The home sold or went up for sale, so the email stops here and nothing goes out.",
        ("bounce", "PASS"): "This address isn't on the list of every address that ever bounced, so it goes on.",
        ("bounce", "STOP"): "This address bounced on an older list, so the email stops here and nothing goes out.",
        ("draft", "PASS"): "The email is filled in from the approved template, with this owner's details in the blanks.",
        ("writing", "PASS"): "All seven writing rules pass, and every fact in the email traces back to a record.",
        ("writing", "STOP"): "A writing rule failed, so the draft goes back and nothing goes out.",
        ("checker", "PASS"): "A second AI, allowed only to read, reviewed the campaign and the Outreach tab before either was used, and filed a pass or fail for each item.",
        ("person", "HELD"): f"Now it waits for {G['rep']}. Nothing moves until he approves it, and he sends it himself.",
        ("backup", "WAITING"): "After he sends it: if the address bounces, it goes on the bounce list the same day, and the next email goes to a tested backup address or stops.",
        ("replies", "WAITING"): "Every reply gets opened and sorted by written rules: a question gets an answer within a business day, and a no ends the emails.",
        ("learn", "WAITING"): "Every mistake goes in the lessons log, and the second time the same kind shows up, a check gets built for it that day.",
    }

    def plain(gid, result, detail=""):
        return plain_words.get((gid, result)) or detail

    cards = []
    for i, g in enumerate(R["gates"]):
        res = next((x for x in F["gates"] if x["gate"] == g["id"]), None)
        cards.append(f'<div class="gt-card" data-gate="{E(g["id"])}"><div class="gt-top"><span class="gt-n">{g["n"]}</span> <b>{E(g["name"])}</b> '
                     f'<span class="gt-res">{gt_chip(res["result"]) if res else ""}</span></div><div class="gt-asks">{E(g["asks"])}</div>'
                     f'<div class="gt-plain">{E(plain(g["id"], res["result"], res["detail"])) if res else ""}</div>'
                     f'<div class="gt-detail">{E(res["detail"]) if res else ""}</div>'
                     f'<details class="gt-more"{" open" if g["id"] == "start" else ""}><summary>The rule and the records</summary>'
                     f'<div class="gt-after muted">State after: <span class="gt-st">{E(res["state_after"]) if res else ""}</span></div>'
                     f'<div class="gt-rule muted"><b>Rule:</b> {E(g["rule"])}</div>{extra.get(g["id"], "")}</details>'
                     f'<div class="gt-parts"><span class="muted">Stands for in my system:</span> {" ".join(chips_by_gate.get(g["id"], []))}</div></div>')
    gates_html = '<h2 id="gt-h-gates">The gates</h2><div class="gt-gates">' + "".join(cards) + '</div>'

    order = [g["id"] for g in R["gates"]][1:8]
    trs = []
    for i, x in enumerate(G["runs"]):
        cells = "".join(f'<td data-g="{gid}">{gt_chip(next((g["result"] for g in x["gates"] if g["gate"] == gid), "-")) if any(g["gate"] == gid for g in x["gates"]) else ""}</td>' for gid in order)
        trs.append(f'<tr><td>{E(x["lead"])} &middot; email {E(x["step"][1:])}</td><td class="nowrap">{gv(f"runs.{i}.date", x["date"])}</td>{cells}'
                   f'<td>{E(x["next"]["who"])}: {E(x["next"]["what"])}<div class="muted">{E(x["next"]["why"])}</div></td><td class="nowrap">{gv(f"runs.{i}.next.due", x["next"]["due"])}</td></tr>')
    names = {g["id"]: g["name"] for g in R["gates"]}
    every = ('<h2 id="gt-h-every">Every draft, gate by gate</h2><p class="lead">All of the campaign\'s drafts go through the same gates. A record read more than a week before an email\'s date '
             'gets read again first, a dated step rather than a stop.</p><div class="scroll"><table><thead><tr><th>Draft</th><th>Date</th>' + "".join(f'<th>{E(names[g])}</th>' for g in order)
             + '<th>Next step (rule)</th><th>Due</th></tr></thead><tbody>' + "".join(trs) + '</tbody></table></div>')
    rrows = "".join(f'<tr><td>{E(names[x["gate"]])}</td><td class="num">{gv(f"rates.{i}.reached", x["reached"])}</td><td class="num">{gv(f"rates.{i}.passed", x["passed"])}</td>'
                    f'<td class="num">{gv(f"rates.{i}.flagged", x["flagged"])}</td><td class="num">{gv(f"rates.{i}.stopped", x["stopped"])}</td>'
                    f'<td class="num">{gv(f"rates.{i}.pct", x["pct"])}%</td></tr>' for i, x in enumerate(G["rates"]))
    frows = "".join(f'<tr><td>{chip("HOLD", kind_words.get(x["kind"], x["kind"].replace("_", " ").lower()))}</td><td>{E(x["what"])}<div class="muted">{" vs. ".join(pm_file(r_) for r_ in x["records"])}</div></td>'
                    f'<td>{E(x["who"])}</td><td>{E(x["next"])}</td><td class="nowrap">{gv(f"flags.{i}.due", x["due"])}<div class="muted">{E(x["due_rule"])}</div></td></tr>' for i, x in enumerate(G["flags"]))
    rates = ('<div><div><h2 id="gt-h-rates">The rate at each gate</h2><table><thead><tr><th>Gate</th><th class="num">Reached</th><th class="num">Passed</th><th class="num">Flagged</th>'
             '<th class="num">Stopped</th><th class="num">Went on</th></tr></thead><tbody>' + rrows + '</tbody></table></div>'
             '<div><h2>Where two records disagree</h2><div class="scroll"><table><thead><tr><th>Flag</th><th>What</th><th>Who answers</th><th>Next step</th><th>Due (rule)</th></tr></thead><tbody>'
             + frows + '</tbody></table></div></div></div>')

    b = G["bounces"]["rows"]
    brows = "".join(f'<tr><td>{E(x["lead"])} &middot; {E(x["owner"])}</td><td class="nowrap">{gv(f"bounces.rows.{i}.date", x["date"])}</td><td>{E(x["address"])}</td>'
                    f'<td>{"yes, the same day" if x["b1_listed_same_day"] else "no"}</td><td>{E("; ".join(y["address"] + ", tested " + y["tested"] + ": " + y["result"] for y in x["backups"]) or "none")}</td>'
                    f'<td>{E(x["rule"])}: {E(x["result"])}</td><td>{"agrees" if x["agrees"] else "disagrees"}: {E(x["campaign_says"] or "")}</td></tr>' for i, x in enumerate(b))
    bounce = ('<h2 id="gt-h-g9">Gate 9 at work: the one bounce so far</h2><table><thead><tr><th>Owner</th><th>Bounced</th><th>Address</th><th>On the list (B1)</th><th>Backup found and tested</th>'
              '<th>Rule</th><th>The campaign</th></tr></thead><tbody>' + brows + '</tbody></table>')
    Q = G["replies"]
    qrows = "".join(f'<tr><td class="nowrap">{gv(f"replies.rows.{i}.date", x["date"])}</td><td>{E(x["owner"])}</td><td>{E(x["subject"])}<div class="muted">{E(x["line"])}</div></td>'
                    f'<td>{chip("PASS" if x["sort"] != "S1" else "FAIL", x["sort_name"])} <span class="muted">{E(x["sort"])}</span></td><td>{E(x["effect"])}</td>'
                    f'<td>{"not a touch" if x["in_log"] is None else ("in the log, " + E(x["log_id"]) if x["in_log"] else chip("HOLD", "not in the try log"))}</td></tr>' for i, x in enumerate(Q["rows"]))
    srt = "".join(f'<li><b>{E(s[0])} {E(s[1])}:</b> {E(s[2])}, so {E(s[4])}</li>' for s in R["reply_sort"])
    replies = (f'<h2 id="gt-h-g10">Gate 10 at work: the inbox, sorted</h2><p class="lead">{gv("replies.sorted", Q["sorted"])} messages sorted, {gv("replies.unread_after", Q["unread_after"])} left unsorted. '
               'The first rule that fits wins.</p><ul class="pm-list">' + srt + '</ul><table><thead><tr><th>Came in</th><th>From</th><th>Message</th><th>Sorted as</th>'
               '<th>What it changes</th><th>The try log</th></tr></thead><tbody>' + qrows + '</tbody></table>')
    L = G["lessons"]
    lrows = "".join(f'<tr><td class="nowrap">{E(x["date"])}</td><td>{E(x["kind"])}</td><td>{E(x["what_happened"])}</td><td>{E(x["caught_by"])}</td></tr>' for x in L["rows"])
    krows = "".join(f'<tr><td>{E(x["kind"])}</td><td class="num">{gv(f"lessons.kinds.{i}.count", x["count"])}</td><td>{E(", ".join(x["dates"]))}</td>'
                    f'<td>{E(x["check"] or "none")}</td><td class="nowrap">{E(x["built"] or "")}</td><td>{chip("PASS" if "BUILT" in x["status"] or "ALREADY" in x["status"] else "HOLD", x["status"].capitalize())}</td></tr>'
                    for i, x in enumerate(L["kinds"]))
    learn = ('<h2 id="gt-h-g11">Gate 11 at work: a repeat mistake becomes a check</h2><p class="lead">Every mistake goes in the lessons log with its date '
             f'({pm_file("crm/outreach/gates/inputs/lessons.csv")}). The second time the same kind shows up, a check for it is built that day. Kinds seen twice: '
             f'{gv("lessons.repeats", L["repeats"])}; seen twice with no check: {gv("lessons.repeats_without_check", L["repeats_without_check"])}.</p>'
             '<div class="pm-grid"><table><thead><tr><th>Kind</th><th class="num">Times</th><th>Dates</th><th>Check</th><th>Built</th><th>Status</th></tr></thead><tbody>' + krows + '</tbody></table>'
             '<table><thead><tr><th>Date</th><th>Kind</th><th>What happened</th><th>Caught by</th></tr></thead><tbody>' + lrows + '</tbody></table></div>')
    W = G["what_if"]
    wrows = "".join(f'<li>{chip("PASS" if w["caught"] else "FAIL", "CAUGHT" if w["caught"] else "MISSED")} What if {E(w["what"])}? Stopped at gate '
                    f'{next(g["n"] for g in R["gates"] if g["id"] == w["stopped_at"]) if w["stopped_at"] else "none"}, {E(names.get(w["stopped_at"], "nowhere"))}: <span class="muted">{E(w["detail"] or "")}</span></li>'
                    for w in W["rows"])
    whatif = (f'<h2 id="gt-h-whatif">What if something were wrong with it?</h2><p class="lead">Each time this page is built, the same gates run again on copies of the email with '
              f'{gv("what_if.planted", W["planted"])} planted problems; the records themselves are never touched. Caught: {gv("what_if.caught", W["caught"])} of {W["planted"]}. '
              'Pick one in the Email box above and press Run every gate to watch where it stops.</p><ul class="pm-terms">' + wrows + '</ul>'
              f'<p class="muted">{pm_file("tests/check_gates.py")} writes the same problems into a throwaway copy of the files, runs the script on it, and checks each one stops at its own gate.</p>')

    boxes = [("Know", "Know: what the AI reads before it acts"), ("Do", "Do: the skills, connections and tools that do the work"), ("Check", "Check: what reads the work before anyone sees it"),
             ("Stop", "Stop: what blocks a send or an action until a person says yes"), ("Learn", "Learn: logs, scores and the loop that turns a repeat mistake into a check"),
             ("Capability", "Researched, not used")]
    prow = []
    for bx, title in boxes:
        rs = [x for x in PT["parts"] if x[2] == bx]
        if not rs:
            continue
        prow.append(f'<tr class="gt-box"><th colspan="3">{E(title)}</th></tr>')
        for k_, lab, box, mine, st, where, anc in rs:
            if st == "here":
                if where == "gates" and anc in {g["id"] for g in R["gates"]}:
                    gn = next(g for g in R["gates"] if g["id"] == anc)
                    w_html, anchor = f'This tab, gate {gn["n"]}: {E(gn["name"])}', lab
                else:
                    w_html, anchor = f'<a href="#tab={E(where)}">{E(tabs.get(where, where))}</a>: <q>{E(anc)}</q>', anc
                prow.append(f'<tr data-part="{E(k_)}" data-status="here" data-where="{E(where)}" data-anchor="{E(anchor)}"><td><b>{E(lab)}</b></td><td>{E(mine)}</td><td>{w_html}</td></tr>')
            else:
                why = anc if st == "mine" else anc
                lead_ = "My system only: " if st == "mine" else ""
                prow.append(f'<tr data-part="{E(k_)}" data-status="{E(st)}"><td><b>{E(lab)}</b></td><td>{E(mine)}</td><td class="muted">{lead_}{E(why)}</td></tr>')
    lanes = "".join(f'<tr data-lane="{E(c)}" data-status="{E(st)}" data-where="{E(w)}"><td><b>{E(lab)}</b></td><td>{E(what)}</td><td>'
                    + (f'<a href="#tab={E(w)}">{E(tabs.get(w, w))}</a>: <q>{E(a)}</q>' if st == "here" else '<span class="muted">My system only: no Palmquay twin, because it has no records of its own.</span>')
                    + '</td></tr>' for c, lab, what, st, w, a in PT["lanes"])
    n_here = sum(1 for x in PT["parts"] if x[4] == "here")
    n_mine = sum(1 for x in PT["parts"] if x[4] == "mine")
    n_nu = sum(1 for x in PT["parts"] if x[4] == "notused")
    index = (f'<div class="gt-index" data-parts="1"><h2 id="gt-h-parts">Every part of the system I run on my own work, and where it shows here</h2>'
             f'<p class="lead">The parts named on my two-page system sheet, in its five boxes: {gv("parts_counts.here", n_here)} show here, on this tab or the one linked; '
             f'{gv("parts_counts.mine", n_mine)} run in my own system only, each with the reason; {gv("parts_counts.notused", n_nu)} are Claude features I researched and don\'t use. '
             f'And {gv("parts.personal_count", PT["personal_count"])} more for my personal life: {E(PT["personal_note"])}, counted here and never named. File: {pm_file("crm/outreach/gates/system-parts.json")}</p>'
             '<table class="gt-ptable"><thead><tr><th>Part</th><th>What it does in my system</th><th>Where it shows here</th></tr></thead><tbody>' + "".join(prow) + '</tbody></table>'
             '<h4>The kinds of work I run it on, and their Palmquay twins</h4><table><thead><tr><th>Lane</th><th>The work</th><th>Its twin here</th></tr></thead><tbody>'
             + lanes + '</tbody></table></div><!-- /parts -->')
    limits = ('<p class="muted">What this is and isn\'t: sample records and Palmquay\'s sample policy. The county record, listing status, bounce list and inbox are files standing in '
              'for the real lookups; no email tool, county site, or listing service is connected, and nothing here sends.</p>')
    data_ = {"feat": [dict({k2: g.get(k2) for k2 in ("gate", "result", "detail", "state_after")}, plain=plain(g["gate"], g["result"], g["detail"])) for g in F["gates"]],
             "lead": F["lead"], "step": F["step"], "rep": G["rep"]}
    for w in W["rows"]:
        data_[w["id"]] = [dict({k2: g.get(k2) for k2 in ("gate", "result", "detail", "state_after")}, plain=plain(g["gate"], g["result"], g["detail"])) for g in w["gates"]]
    chipmap = {k2: [v[0], v[1]] for k2, v in GT_CHIP.items()}
    payload = json.dumps({"runs": data_, "chips": chipmap}, ensure_ascii=False).replace("</", "<\\/")
    return (head + controls + email + gates_html + every + rates + bounce + replies + learn + whatif + index + limits
            + f'<script id="gates-data" type="application/json">{payload}</script>')


GATES_CSS = """
.gt-controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}.gt-controls button,.gt-controls select{font:inherit;padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--card);cursor:pointer}
.gt-controls button:disabled{opacity:.45;cursor:default}#gt-approve:not(:disabled){border-color:var(--accent);color:#fff;background:var(--accent)}
.gt-decisions{margin:4px 0 8px;padding-left:20px;font-size:12.5px;color:var(--ink2)}
.gt-gates{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px}.gt-card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;transition:opacity .2s}
.gt-card.dim{opacity:.42}
.gt-strip{display:flex;flex-wrap:wrap;gap:4px;list-style:none;padding:0;margin:6px 0 10px}.gt-strip li{border:1px solid var(--line);border-radius:12px;padding:2px 9px;font-size:12.5px;background:var(--card)}.gt-strip li.dim{opacity:.5}.gt-strip li.lit{border-color:var(--accent)}.gt-strip li.now{outline:2px solid var(--accent)}.gt-strip li.stop{outline:2px solid var(--crit)}.gt-card.now{outline:3px solid var(--accent)}.gt-card.stop{outline:3px solid var(--crit)}.gt-card.lit{border-color:var(--accent)}
.gt-top{display:flex;gap:6px;align-items:center;flex-wrap:wrap}.gt-n{display:inline-block;min-width:22px;height:22px;border-radius:11px;background:var(--accent);color:#fff;text-align:center;font-weight:600;line-height:22px;font-size:12px}
.gt-report{margin-top:8px}.gt-sr{margin-top:4px}.gt-sr th{text-align:left;vertical-align:top;width:150px;white-space:nowrap;padding-right:10px}.gt-sr td .muted{font-size:12.5px}
.gt-asks{margin:4px 0;font-style:italic}.gt-detail{margin:4px 0}.gt-rule,.gt-after{font-size:12.5px;margin:3px 0}.gt-parts{margin-top:6px}
.gt-part{display:inline-block;margin:2px 3px 2px 0;padding:1px 7px;border-radius:10px;background:var(--soft);border:1px solid var(--line);font-size:12px;font-family:Consolas,monospace}
.gt-guide{background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin:10px 0;max-width:980px}.gt-guide ol{margin:6px 0 6px 20px;padding:0}.gt-guide li{margin:3px 0}.gt-guide p{margin:6px 0}
.gt-legend{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;font-size:12.5px;margin:6px 0}.gt-words{margin-top:6px}.gt-words summary,.gt-more>summary{cursor:pointer;color:var(--accent);font-size:13px}
.gt-words dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:6px 0;font-size:13px}.gt-words dt{font-weight:600}.gt-words dd{margin:0}
.gt-jump{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0 2px;font-size:13px}.gt-jump button{font:inherit;font-size:12.5px;padding:3px 10px;border:1px solid var(--line);border-radius:12px;background:var(--card);cursor:pointer}
#gt-state{font-size:15px;line-height:1.45}.gt-plain{margin:6px 0;font-size:14.5px;line-height:1.4}.gt-more{margin:4px 0}.gt-card.dim .gt-plain{opacity:.9}
.gt-rules{margin:4px 0;padding-left:16px;font-size:12.5px}.gt-email{margin:8px 0;max-width:820px}.gt-box th{background:var(--soft);text-align:left}
"""

GATES_JS = r"""
(function(){
  var sec=document.getElementById('tab-gates');if(!sec)return;var D=JSON.parse(document.getElementById('gates-data').textContent);
  var cards=[].slice.call(sec.querySelectorAll('.gt-card[data-gate]')),nx=document.getElementById('gt-next'),al=document.getElementById('gt-all'),
      rs=document.getElementById('gt-reset'),ap=document.getElementById('gt-approve'),wh=document.getElementById('gt-which'),st=document.getElementById('gt-state'),
      dl=document.getElementById('gt-decisions'),op=document.getElementById('gt-open'),allOpen=false,KEY='palmquay-gates',idx=-1,approved=false,done=false,icon={PASS:'\u2713',HOLD:'\u275a\u275a',FAIL:'\u2715',PERSON:'?',WAITING:'\u2026'};
  function run(){return D.runs[wh.value]||D.runs.feat;}
  function chipHtml(r){var c=D.chips[r]||['WAITING',r];return '<span class="chip st-'+c[0]+'"><i aria-hidden="true">'+(icon[c[0]]||'\u2022')+'</i>'+c[1]+'</span>';}
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function load(){try{return JSON.parse(localStorage.getItem(KEY)||'[]');}catch(e){return [];}}
  function draw(){var L=load();dl.innerHTML=L.map(function(x){return '<li>'+esc(x)+'</li>';}).join('');}
  function reset(){idx=-1;approved=false;done=false;var R=run();
    cards.forEach(function(c){c.classList.remove('now','lit','stop');c.classList.add('dim');
      var g=R.filter(function(x){return x.gate===c.getAttribute('data-gate');})[0];
      c.querySelector('.gt-res').innerHTML=g?chipHtml(g.result):'<span class="muted">not reached</span>';
      c.querySelector('.gt-detail').textContent=g?g.detail:'';c.querySelector('.gt-st').textContent=g?g.state_after:'';
      var pl=c.querySelector('.gt-plain');if(pl)pl.textContent=g?(g.plain||''):'';var dd=c.querySelector('details.gt-more');if(dd)dd.open=allOpen;});
    nx.disabled=false;al.disabled=false;ap.disabled=true;st.innerHTML='State: <b>DRAFTED</b>. Press <b>Next gate</b>.';
    var pn=document.getElementById('gt-plant'),o=wh.options[wh.selectedIndex];
    if(pn){if(wh.value==='feat'){pn.hidden=true;pn.textContent='';}else{pn.hidden=false;
      pn.textContent='This run uses a copy of the email below with one planted change: '+o.textContent.replace(/^Planted:\s*/,'')+'. The records themselves are never touched.';}}}
  function step(){if(done)return false;var R=run();
    if(idx>=0&&cards[idx].getAttribute('data-gate')==='person'&&!approved)return false;
    idx++;if(idx>=cards.length){done=true;nx.disabled=true;al.disabled=true;return false;}
    var c=cards[idx],g=R.filter(function(x){return x.gate===c.getAttribute('data-gate');})[0];
    cards.forEach(function(x){x.classList.remove('now');var d0=x.querySelector('details.gt-more');if(d0&&!allOpen&&x!==c&&!x.classList.contains('stop'))d0.open=false;});
    c.classList.remove('dim');c.classList.add('now');var dc=c.querySelector('details.gt-more');if(dc)dc.open=true;
    var nm=(c.querySelector('.gt-top b')||{}).textContent||'',hd='Gate '+(idx+1)+' of '+cards.length+' \u00b7 '+esc(nm)+(/[?.]$/.test(nm)?'':'.');
    if(!g){done=true;nx.disabled=true;al.disabled=true;return false;}
    if(g.result==='STOP'){c.classList.add('stop');done=true;nx.disabled=true;al.disabled=true;ap.disabled=true;
      st.innerHTML='<b>Stopped at gate '+(idx+1)+' of '+cards.length+' \u00b7 '+esc(nm)+(/[?.]$/.test(nm)?'':'.')+'</b> '+esc(g.plain||g.detail)+' <span class="muted">'+esc(g.detail)+'</span>';return false;}
    c.classList.add('lit');
    if(g.gate==='person'&&!approved){ap.disabled=false;nx.disabled=true;al.disabled=true;
      st.innerHTML='<b>'+hd+'</b> '+esc(g.plain||'')+' <span class="muted">State: '+esc(g.state_after)+'. Press <b>Approve as '+esc(D.runs.rep)+'</b> to go on.</span>';return false;}
    st.innerHTML='<b>'+hd+'</b> '+esc(g.plain||g.detail)+' <span class="muted">State after: '+esc(g.state_after)+'.</span>';
    if(idx===cards.length-1){done=true;nx.disabled=true;al.disabled=true;}
    return true;}
  var strip=[].slice.call(sec.querySelectorAll('#gt-strip li[data-s]'));
  function sync(){strip.forEach(function(li){var c=sec.querySelector('.gt-card[data-gate="'+li.getAttribute('data-s')+'"]');
    li.className=c?['dim','now','lit','stop'].filter(function(k){return c.classList.contains(k);}).join(' '):'';});}
  nx.addEventListener('click',function(){step();sync();});
  al.addEventListener('click',function(){var n=0;while(step()&&n<20)n++;sync();});
  rs.addEventListener('click',function(){reset();sync();});wh.addEventListener('change',function(){reset();sync();});
  ap.addEventListener('click',sync);
  ap.addEventListener('click',function(){if(ap.disabled)return;approved=true;ap.disabled=true;nx.disabled=false;al.disabled=false;
    var who=wh.value==='feat'?(D.runs.lead+' email '+D.runs.step.slice(1)):wh.value;
    var row=new Date().toLocaleString()+': '+D.runs.rep+' approved '+who+'. He sends it from his own mailbox; nothing on this page sends.';
    var L=load(),ok=true;L.unshift(row);try{localStorage.setItem(KEY,JSON.stringify(L.slice(0,20)));}catch(e){ok=false;}
    if(ok)draw();else dl.insertAdjacentHTML('afterbegin','<li>'+esc(row)+'</li>');
    st.innerHTML='State: <b>APPROVED</b>. '+esc(D.runs.rep)+' sends it himself. Press <b>Next gate</b> for what happens after the send.';});
  if(op)op.addEventListener('click',function(){allOpen=!allOpen;op.setAttribute('aria-pressed',allOpen?'true':'false');op.textContent=allOpen?'Fold every card':'Open every card';
    cards.forEach(function(c){var d=c.querySelector('details.gt-more');if(d)d.open=allOpen||c.classList.contains('now')||c.classList.contains('stop');});});
  [].forEach.call(sec.querySelectorAll('[data-jump]'),function(b){b.addEventListener('click',function(){var t=document.getElementById(b.getAttribute('data-jump'));
    if(t)t.scrollIntoView({behavior:'smooth',block:'start'});});});
  draw();
})();
"""


ROLE_LINKS = [("Project management", [("project", "Project", "charter, schedule, RAID log, gates"), ("signoffs", "Sign-offs", "who signs each step, under which rule"), ("authority", "Who acts", "which steps the AI runs alone, which a person approves, which it only flags"), ("buying", "Buying", "the work itself, step by step"),
                                      ("approve", "Approve and watch it land", "decisions with the proof"), ("checks", "Checks", "how the results are tested"), ("finances", "Finances", "budget against spend, runway"),
                                      ("map", "Map", "how it all fits on one page")]),
              ("Procurement", [("signoffs", "Sign-offs", "every step, who signs it, which rule, the proof"), ("buying", "Buying", "quotes, approvals, three-way match, close-out"), ("contacts", "Contacts", "each contractor's and supplier's people, and every touch"), ("documents", "Documents", "signed copies and edits as they arrive"), ("onboarding", "Onboarding", "contractor vetting and controls"),
                               ("audit", "Audit log", "every action, in order"), ("finances", "Finances", "bills, invoices held, the project budget line"), ("checks", "Checks", "how the match and controls are tested")]),
              ("Customer success", [("success", "Customer success", "health colors, days to first payout, a 30-60-90 plan"), ("owners", "New owners", "owner onboarding, acceptance review, the month's money"), ("documents", "Documents", "who still has to sign"),
                                    ("onboarding", "Onboarding", "an implementation checklist run on each contractor"),
                                    ("approve", "Approve and watch it land", "fixes a person approves"), ("byhand", "By hand vs. system", "the time it saves"),
                                    ("contacts", "Contacts", "every owner and tenant, and each touch with them")]),
              ("Sales", [("pipeline", "Pipeline", "a CRM of owner leads, with a spreadsheet that syncs both ways and a HubSpot-ready export"),
                         ("outreach", "Outreach", "how hot each lead is after every call, the next follow-up, a 4-email campaign, the funnel"),
                         ("gates", "One email, every gate", "one owner email through every check before the rep sends it, and where each part of the system shows"),
                         ("calls", "Calls", "every call card, filled for each lead, and a practice call"),
                         ("contacts", "Contacts", "people, companies, each touch, and the ego network"), ("marketing", "Marketing", "records to an executive page to a public one-pager"),
                         ("byhand", "By hand vs. system", "demo numbers to sell it with"), ("owners", "New owners", "what the firm earns per door"),
                         ("approve", "Approve and watch it land", "what a buyer would press in a demo")]),
              # 12/15/2026 (Phase 4h): a lane for HR and talent acquisition
              ("HR and hiring", [("hiring", "Hiring", "requests checked before posting, interview times from the calendars, kits and debriefs, offer approvals, new-hire paperwork"),
                                 ("authority", "Who acts", "what the hiring assistant may do alone, and what only a person decides"),
                                 ("onboarding", "Onboarding", "the same check-and-chase pattern, run on contractor paperwork"),
                                 ("checks", "Checks", "how every hiring number is tested")])]


def roles_row():
    have = {t for t, _ in TABS}
    out = []
    for role, links in ROLE_LINKS:
        ls = " &middot; ".join(f'<a href="#tab={t}">{E(lab)}</a> <span class="muted">({E(why)})</span>' for t, lab, why in links if t in have)
        out.append(f'<div class="role" data-role="{E(role)}"><b>{E(role)}</b> {ls}</div>')
    return ('<div class="roles" data-roles><h2>Start here by role</h2><p class="lead">Pick the work you do; each link opens the tab that shows it.</p>'
            + "".join(out) + "</div><!-- /roles -->")



def page():
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    head_tiles = tiles()
    secs = {"overview": overview(), "approve": approve_tab(), "authority": authority_tab(), "byhand": byhand(), "onboarding": onboarding(), "owners": owners_tab(), "hiring": hiring_tab(), "buying": buying(), "project": project_tab(), "pipeline": pipeline_tab(), "outreach": outreach_tab(), "gates": gates_tab(), "calls": calls_tab(), "contacts": contacts_tab(), "finances": finances_tab(), "success": success_tab(), "signoffs": signoffs_tab(), "documents": documents_tab(), "marketing": marketing_tab(), "checks": checks(), "audit": audit(), "map": diagram()}
    nav = "".join(f'<button type="button" data-for="{t}" data-tab-label="{lab}" aria-selected="false">{lab}</button>' for t, lab in TABS)
    body = "".join(f'<section data-tab="{t}" id="tab-{t}"{" class=on" if t == "overview" else ""}>{secs[t]}</section>' for t, _ in TABS)
    body = body.replace('<div class="replay">', '<div class="replay" id="replay" data-rstep="0">')
    def data(i, obj):
        payload = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
        return f'<script id="{i}" type="application/json">{payload}</script>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Palmquay Properties: AI operations dashboard (fictional)</title>'
            f"<style>{CSS}{CONTACTS_CSS}{GATES_CSS}</style></head>"
            '<body data-rendered="0" data-errors="0"><header><div class="top"><h1>Palmquay Properties &middot; AI operations dashboard</h1>'
            f'<div class="stamp">Fictional company with sample records. Built {stamp} from those records; '
            f'a test recounts every number in its tiles and tables. <a href="../video/">Watch the walkthrough</a></div></div>'
            f"{head_tiles}<nav>{nav}</nav></header><main>{body}</main>"
            + data("replay-data", events) + data("replay-vendors", rvendors) + data("replay-acts", racts)
            + f"<script>{JS}{APPROVE_JS}{CALLS_JS}{CONTACTS_JS}{GATES_JS}</script></body></html>")


def main():
    html_text = page()
    os.makedirs(OUT, exist_ok=True)
    html_text = html_text.replace("{SECS}", f"{time.time() - T0:.1f}")
    cut = html_text.index('<script id="replay-data"')  # line breaks between cells, so no two cells read as one word; never inside the scripts
    head_part, scripts = html_text[:cut], html_text[cut:]
    dg = re.search(r"<!-- DIAGRAM START -->.*?<!-- DIAGRAM END -->", head_part, re.S)  # the Map tab keeps the diagram byte for byte
    keep = dg.group(0) if dg else ""
    head_part = head_part.replace(keep, "\0DIAGRAM\0") if keep else head_part
    head_part = re.sub(r"(</t[dh]>|</tr>|</div>|</li>)", r"\1\n", head_part)
    html_text = (head_part.replace("\0DIAGRAM\0", keep) if keep else head_part) + scripts
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(html_text)
    json.dump({"built": dt.datetime.now().isoformat(timespec="seconds"), "facts": K,
               "waiting": [{"since": w[0], "key": w[1], "owner": w[2], "who": w[3], "record": w[7]} for w in W],
               "checks": {c: {kk: v[kk] for kk in ("label", "pass", "total", "rc")} for c, v in CHECKS.items()},
               "events": len(events)}, open(os.path.join(OUT, "data.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    fails = [c for c, v in CHECKS.items() if v["pass"] is None or v["pass"] != v["total"] or v["rc"] != 0]
    summary = ", ".join(f"{v['label']} {v['pass']} of {v['total']}" for v in CHECKS.values())
    print(f"{'PASS' if not fails and onb_links is not None and proc_links is not None else 'WARN'} - built {os.path.join(OUT, 'index.html')} "
          f"in {time.time() - T0:.1f} s: {len(K)} tagged facts, {len(W)} decisions waiting on people, {len(events)} replay events; "
          f"checks {summary}; chains {onb_links} + {proc_links} links")
    return 0


if __name__ == "__main__":
    sys.exit(main())
