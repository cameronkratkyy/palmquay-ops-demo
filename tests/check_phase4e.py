"""Phase 4e acceptance check: Customer success, Sign-offs, Documents, and Marketing tabs (fictional company, sample records).

Written 12/1/2026 before ops/ops.py existed. It never imports ops.py or dashboard/build.py: it reads the records itself, works out
every color, status, count, and amount its own way, and compares that with the hand-written answer key (tests/answer-key-4e.json),
with ops/out/ops.json, and with the page (each value a span with data-ops="<path into ops.json>").

    python -I -X utf8 tests/check_phase4e.py              E1-E12, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4e.py --selftest   plants one break per check; each must FAIL
Options: --root DIR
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
N_FROZEN = 55
TABS = ("success", "signoffs", "documents", "marketing")
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bguarantee\w*", r"\bseamless(?:ly)?\b", r"\brobust\b", r"\bleverag\w*", "\u2014"]


def p(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def money(s):
    return int(round(float(re.sub(r"[^\d.]", "", s)) * 100))


def table(text, after=None):
    """Rows of the first markdown table (after a heading, if given) as dicts keyed by its header."""
    if after:
        text = text.split(after, 1)[1] if after in text else ""
    rows, head = [], None
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if head is None:
                head = cells
            elif not set("".join(cells)) <= set("-: "):
                rows.append(dict(zip(head, cells)))
        elif head is not None and rows:
            break
    return rows


def fields(text):
    return {r["Field"]: r["Value"] for r in table(text) if "Field" in r}


def sigs(text):
    return table(text, "## Signatures")


# ---------- recount, from the records only ----------

def recount():
    rules = json.loads(read("ops/inputs/rules.json"))
    acc = json.loads(read("money/out/acceptance.json"))
    st = json.loads(read("money/out/statements.json"))
    fee = json.loads(read("money/inputs/fee-schedule.json"))
    sd = dt.date.fromisoformat(rules["status_date"])
    R = {"rules": rules, "owners": {}}
    for o in sorted(os.listdir(p("owners"))):
        intake = json.loads(read(f"owners/{o}/intake.json"))
        eff = fields(read(f"owners/{o}/documents/agreement.md"))["Effective date"]
        reasons = [{"code": i["code"], "file": f"owners/{o}/intake.json"} for i in intake["issues"]]
        held = st.get(o, {}).get("held", 0)
        money_stuck = any("money" in i["gates"] for i in intake["issues"]) or held > 0
        if held:
            reasons.append({"code": "held", "file": "money/out/statements.json"})
        if acc[o]["suggest"] != "ACCEPT":
            reasons.append({"code": acc[o]["suggest"], "file": "money/out/acceptance.json"})
        color = "Red" if money_stuck else ("Yellow" if reasons else "Green")
        pay = None
        for f in sorted(glob.glob(p(f"money/out/statements/*-{o}.md"))):
            month = os.path.basename(f)[:7]
            pay = f"{month}-{fee['payout_day']:02d}"
            break
        ttv = (dt.date.fromisoformat(pay) - dt.date.fromisoformat(eff)).days if pay else None
        R["owners"][o] = {"fit": acc[o]["suggest"], "health": color, "reasons": reasons, "effective": eff, "first_payout": pay, "ttv": ttv, "status": intake["status"]}
    # success plan and owner review (haddad)
    o = rules["success"]["plan_owner"]
    lease = fields(read(f"owners/{o}/tenant/lease.md"))
    dep = fields(read(f"owners/{o}/tenant/deposit-transfer.md"))
    ach = fields(read(f"owners/{o}/documents/ach.md"))
    month = read("money/inputs/month-2026-12.md")
    qrow = next(l for l in month.splitlines() if l.startswith(f"| {o} |") and "Quote" in l)
    lease_end = lease["Lease term"].split(" to ")[1]
    start = dt.date.fromisoformat(R["owners"][o]["effective"])
    nxt = dt.date.fromisoformat(R["owners"][o]["first_payout"])
    nxt = nxt.replace(year=nxt.year + (nxt.month == 12), month=nxt.month % 12 + 1)
    R["review"] = {"opening": st[o]["opening"], "rent": money(lease["Monthly rent"]), "fee": st[o]["fee"], "held": st[o]["held"], "reserve": st[o]["reserve_kept"], "payout": st[o]["payout"],
                   "deposit_lease": money(lease["Security deposit"]), "deposit_moved": money(dep["Security deposit transferred"]),
                   "deposit_gap": money(lease["Security deposit"]) - money(dep["Security deposit transferred"]),
                   "repair_limit": fee["repair_approval_limit"] * 100, "quote": money(re.findall(r"\$[\d,]+", qrow)[-1]),
                   "bank_last4": re.sub(r"\D", "", ach["Account number"].split()[0])[-4:], "lease_end": lease_end,
                   "days_to_lease_end": (dt.date.fromisoformat(lease_end) - sd).days, "next_payout": nxt.isoformat()}
    R["plan"] = {"owner": o, "start": start.isoformat(), **{f"day{n}": (start + dt.timedelta(days=n)).isoformat() for n in rules["success"]["plan_days"]}}
    # sign-offs
    pat = re.compile(rules["signoffs"]["line_pattern"], re.M)
    lines = []
    for s in rules["signoffs"]["steps"]:
        for line in read(s["file"]).splitlines():
            if pat.match(line):
                v = line.split(":", 1)[1].strip()
                status = "BLANK" if v.startswith("_") else ("SIGNED" if re.match(r"^[A-Z][a-z]+ [A-Z][a-z]+,", v) else "ROLE ONLY")
                lines.append({"file": s["file"], "text": line.strip(), "status": status,
                              "ai": status != "BLANK" and any(re.search(rf"\b{w}\b", v) for w in rules["signoffs"]["ai_words"])})
    R["lines"] = lines
    R["steps"] = [s["step"] for s in rules["signoffs"]["steps"]]
    # purchases
    cr = json.loads(read("company/rules.json"))
    po = read("projects/unit-4b/approved/po-PQ-1042.md")
    plines = [(r["SKU"], int(r["Qty"]) * money(r["Unit price"]) // 100) for r in table(po)]
    total = sum(t for _, t in plines) + sum(int(x.replace(",", "")) for x in re.findall(r"^Freight [^:]+: \$([\d,]+)", po, re.M))
    crt = read("projects/unit-4b/out/change-request-CR-001.md")
    cr_total = int(re.search(r"\| Project total \| \$[\d,]+ \| \$([\d,]+)", crt).group(1).replace(",", ""))
    budget = int(re.search(r"\| Budget \| \$([\d,]+)", crt).group(1).replace(",", ""))

    def ptype(t):
        return next(x for x in cr["controls"]["procurement_types"] if x["max_amount"] is None or t <= x["max_amount"])

    def tier(t):
        return next(x["approvers"] for x in cr["approval_tiers"] if x["max_amount"] is None or t <= x["max_amount"])
    std = ptype(total)
    R["purchases"] = {"PQ-1042": {"total": total, "type": std["name"], "lines_over_min": sorted(k for k, t in plines if t > std.get("line_min", 10 ** 9)),
                                  "min_suppliers": std.get("min_suppliers"), "approvers": tier(total)},
                      "CR-001": {"total": cr_total, "type": ptype(cr_total)["name"], "approvers": tier(cr_total), "over_budget": cr_total - budget}}
    # documents
    D = rules["documents"]
    docs = {d["id"]: d for d in D["list"]}
    arr = list(csv.DictReader(io.StringIO(read(D["arrivals"]))))
    seen, types, flags, changes = set(), {}, {}, []
    counted = {}
    open_edit = {}
    for d in D["list"]:
        counted[d["id"]] = {}
        if d["prior"]:
            names = {s["name"] for s in d["signers"]}
            for r in sigs(read(d["prior"])):
                if r.get("Signed") and r["Signer"] in names:
                    counted[d["id"]][r["Signer"]] = r["Signed"]
    for a in arr:
        rel = f"ops/inputs/documents/incoming/{a['file']}"
        h, d = sha(rel), docs[a["document"]]
        text = read(rel)
        if h in seen:
            types[a["id"]], flags[a["id"]] = "DUPLICATE", "DUPLICATE"
            continue
        seen.add(h)
        if not d["prior"]:
            types[a["id"]] = "NEW"
            continue
        before, after = fields(read(d["prior"])), fields(text)
        diff = [k for k in list(before) + [k for k in after if k not in before] if before.get(k) != after.get(k)]
        if diff:
            types[a["id"]], flags[a["id"]] = "EDIT", "CHANGE_HELD"
            open_edit[d["id"]] = a["id"]
            for k in diff:
                to = next((role for rx, role in D["commercial"] if re.search(rx, k)), None)
                changes.append({"arrival": a["id"], "field": k, "before": before.get(k), "after": after.get(k), "to": to or d["owner"], "held": bool(to)})
            continue
        types[a["id"]] = "SIGNATURE"
        open_edit.pop(d["id"], None)
        names = {s["name"] for s in d["signers"]}
        for r in sigs(text):
            if not r.get("Signed") or r["Signer"] == "(blank)":
                continue
            if r["Signer"] not in names:
                flags[a["id"]] = "WRONG_SIGNER"
            elif d["initials_on"] and not r.get("Initials"):
                flags[a["id"]] = "MISSING_INITIAL"
            else:
                counted[d["id"]][r["Signer"]] = r["Signed"]
    status = {}
    for d in D["list"]:
        n, req = len(counted[d["id"]]), len(d["signers"])
        s = "RECEIVED" if not d["prior"] else "CHANGE HELD" if d["id"] in open_edit else "FULLY SIGNED" if n == req else "OUT FOR SIGNATURE" if n == 0 else "PARTLY SIGNED"
        status[d["id"]] = {"status": s, "signed": n, "required": req}
    R.update(arrivals=types, flags=flags, changes=changes, docs=status, n_arrivals=len(arr))
    # marketing
    crm = json.loads(read("crm/out/crm.json"))
    calls = json.loads(read("crm/calls/out/calls.json"))
    fin = json.loads(read("finance/out/finance.json"))
    eco = json.loads(read("money/out/economics.json"))
    M = rules["marketing"]
    src = {}
    for d in crm["deals"]:
        if set(d["flags"]) & set(M["lead_skip_flags"]):
            continue
        k = next(name for rx, name in M["lead_sources"] if re.search(rx, d["signal"]))
        c = src.setdefault(k, [0, 0])
        c[0] += 1
        c[1] += d["stage"] in M["reached"]
    files = [f for f in glob.glob(p("projects/unit-4b/**/*"), recursive=True) if os.path.isfile(f) and os.sep + "drafts" + os.sep not in f]
    R["marketing"] = {
        "layout": {"owners": len(os.listdir(p("owners"))), "vendors": len(os.listdir(p("vendors"))), "unit_4b_files": len(files), "crm_rows": len(crm["deals"]),
                   "call_cards": len(calls["cards"]), "finance_items": len(fin["items"]), "arrivals": len(arr), "audit_logs": len(glob.glob(p("audit/*.csv")))},
        "sources": src, "leads_counted": sum(v[0] for v in src.values()),
        "exec": {"doors_now": len(crm["won"]), "doors_with_pipeline": fin["doors_with_pipeline"], "revenue_per_door": eco["revenue_per_door_month"],
                 "december_fees": eco["december_fees"], "fees_all_rented": eco["monthly_fees_all_rented"],
                 "owners_ready": sum(1 for v in R["owners"].values() if v["status"] == "READY"),
                 "days_to_first_payout": min(v["ttv"] for v in R["owners"].values() if v["ttv"] is not None), "runway_months_now": fin["runway_months_now"]},
        "public": {"fee_pct": fee["management_fee_pct"], "repair_limit": fee["repair_approval_limit"], "payout_day": fee["payout_day"], "reserve": fee["owner_reserve"],
                   "leasing_fee_pct": fee["leasing_fee_pct_of_first_month"],
                   "days_to_first_payout": min(v["ttv"] for v in R["owners"].values() if v["ttv"] is not None)}}
    # names that must never reach the public page
    names = set()
    for o in os.listdir(p("owners")):
        names |= {n.strip() for n in fields(read(f"owners/{o}/documents/agreement.md"))["Owner(s) named"].split(";")}
        for f in glob.glob(p(f"owners/{o}/tenant/lease.md")):
            names |= {v for k, v in fields(open(f, encoding="utf-8").read()).items() if "Tenant" in k and re.match(r"^[A-Z][a-z]+ [A-Z][a-z]+", v)}
    names |= {d["owner_name"] for d in crm["deals"]}
    names |= set(re.findall(r"^\| \w+ \| ([A-Z][a-z]+ [A-Z][a-z]+) \| 2026", month, re.M))
    R["private_names"] = sorted(n for n in names if n)
    return R


def load():
    cx = {"j": None, "html": "", "dom": "", "pub": ""}
    if os.path.exists(p("ops/out/ops.json")):
        cx["j"] = json.loads(read("ops/out/ops.json"))
    if os.path.exists(p("dashboard/index.html")):
        cx["html"] = read("dashboard/index.html")
    if os.path.exists(p("ops/out/owner-one-pager.html")):
        cx["pub"] = read("ops/out/owner-one-pager.html")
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
            hit = next((x for x in o if isinstance(x, dict) and str(x.get("id")) == part), None)
            o = hit if hit is not None or not part.isdigit() or int(part) >= len(o) else o[int(part)]
        elif isinstance(o, dict):
            o = o.get(part)
        else:
            return None
    return o


def shown_ok(v, s):
    s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip().replace("&amp;", "&")
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, int):
        return s in {str(v), f"{v:,}", f"${v // 100:,}.{v % 100:02d}", f"${v // 100:,}", f"{v}%", f"${v:,}"}
    return s == str(v)


def tags(fr):
    return re.findall(r'<span[^>]*data-ops="([^"]+)"[^>]*>(.*?)</span>', fr, re.S)


# ---------- the checks ----------

def e1(cx, R, K):
    lock = read("tests/LOCK.txt")
    bad = []
    for n, rel in (("answer-key-4e.json", "tests/answer-key-4e.json"), ("tests/frozen-4e.txt", "tests/frozen-4e.txt")):
        hs = re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M)
        if not hs or hs[-1] != sha(rel):
            bad.append(n)
    fr = [l.split(None, 1) for l in read("tests/frozen-4e.txt").splitlines() if l and not l.startswith("#")]
    ch = [f.strip() for h, f in fr if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    return (not bad and len(fr) == N_FROZEN and not ch), f"lock lines off {bad}; {len(fr)} frozen inputs (want {N_FROZEN}), changed {ch}"


def e2(cx, R, K):
    j = (cx["j"] or {}).get("success", {})
    got = {o["id"]: o.get("fit") for o in j.get("owners", [])}
    rec = {o: v["fit"] for o, v in R["owners"].items()}
    key = {o: f for f, os_ in K["fit"].items() for o in os_}
    cnt = {f: sum(1 for v in rec.values() if v == f) for f in sorted(set(rec.values()))}
    return (got == rec == key and len(rec) == K["owners"]), f"{len(rec)} owners; fit counts {cnt}; ops.json matches {got == rec}, key matches {key == rec}"


def e3(cx, R, K):
    j = (cx["j"] or {}).get("success", {})
    got = {o["id"]: o.get("health") for o in j.get("owners", [])}
    rec = {o: v["health"] for o, v in R["owners"].items()}
    key = {o: c for c, os_ in K["health"].items() for o in os_}
    cnt = {c: sum(1 for v in rec.values() if v == c) for c in ("Red", "Yellow", "Green")}
    no_src = []
    for o in j.get("owners", []):
        want = {(r["code"], r["file"]) for r in R["owners"].get(o["id"], {}).get("reasons", [])}
        have = {(r.get("code"), r.get("file")) for r in o.get("reasons", [])}
        for code, f in have:
            if not f or not os.path.exists(p(f)) or code not in read(f):
                no_src.append(f"{o['id']}:{code}")
        if have != want:
            no_src.append(f"{o['id']}: reasons {sorted(have)} vs records {sorted(want)}")
    ttv = {o["id"]: o.get("ttv_days") for o in j.get("owners", [])}
    ttv_rec = {o: v["ttv"] for o, v in R["owners"].items()}
    ttv_key = {o: K["time_to_value_days"].get(o) for o in R["owners"]}
    ok = got == rec == key and not no_src and ttv == ttv_rec == ttv_key and j.get("counts") == cnt
    return ok, f"colors {cnt}; ops.json matches {got == rec}, key matches {key == rec}; reasons without a record {no_src[:3]}; days to first payout {ttv_rec} (ops.json same {ttv == ttv_rec})"


def e4(cx, R, K):
    j = (cx["j"] or {}).get("success", {})
    rv, pl = j.get("review", {}), j.get("plan", {})
    ok = rv == K["review"] == R["review"] and pl == K["plan"] == R["plan"]
    sec = section(cx["html"], "success")
    bank = "XXXXXX" not in sec and "DEMO-ROUTING" not in sec and R["review"]["bank_last4"] in visible(sec)
    diff = [k for k in R["review"] if rv.get(k) != R["review"][k]] + [k for k in R["plan"] if pl.get(k) != R["plan"][k]]
    return ok and bank, f"review and plan fields off {diff} ({len(R['review']) + len(R['plan'])} recounted); bank shown as last 4 only {bank}"


def e5(cx, R, K):
    j = (cx["j"] or {}).get("signoffs", {})
    got = [(l.get("file"), l.get("text"), l.get("status")) for s in j.get("steps", []) for l in s.get("lines", [])]
    rec = [(l["file"], l["text"], l["status"]) for l in R["lines"]]
    cnt = {s: sum(1 for l in R["lines"] if l["status"] == s) for s in ("SIGNED", "ROLE ONLY", "BLANK")}
    keyc = {s: K["signoffs"][s] for s in cnt}
    signed_files = sorted({l["file"] for l in R["lines"] if l["status"] == "SIGNED"})
    ai = sum(1 for l in R["lines"] if l["ai"])
    steps = [s.get("step") for s in j.get("steps", [])]
    page = re.findall(r'data-signoff="([^"]+)"[^>]*data-status="([^"]+)"', section(cx["html"], "signoffs"))
    want_page = [(f"{l['file']}#{i}", l["status"]) for i, l in enumerate(R["lines"])]
    ok = (got == rec and len(rec) == K["signoffs"]["lines"] and cnt == keyc and signed_files == K["signoffs"]["signed_files"] and ai == K["signoffs"]["ai_signed"] == 0
          and steps == R["steps"] and len(steps) == K["signoffs"]["steps"] and page == want_page)
    return ok, f"{len(steps)} steps in order {steps == R['steps']}; sign-off lines in records {len(rec)}, in ops.json {len(got)}, on the page {len(page)}; {cnt}; in the assistant's name {ai}; page statuses match {page == want_page}"


def e6(cx, R, K):
    j = (cx["j"] or {}).get("signoffs", {}).get("purchases")
    return (j == K["purchases"] == R["purchases"]), f"PQ-1042 {R['purchases']['PQ-1042']['total']} {R['purchases']['PQ-1042']['type']}, lines over $500 {R['purchases']['PQ-1042']['lines_over_min']}, approvers {R['purchases']['PQ-1042']['approvers']}; CR-001 {R['purchases']['CR-001']['total']} over budget {R['purchases']['CR-001']['over_budget']}; ops.json matches {j == R['purchases']}"


def e7(cx, R, K):
    j = (cx["j"] or {}).get("documents", {})
    got = {a["id"]: a.get("type") for a in j.get("arrivals", [])}
    cnt = {t: sum(1 for v in R["arrivals"].values() if v == t) for t in ("SIGNATURE", "EDIT", "DUPLICATE", "NEW")}
    return (got == R["arrivals"] == K["arrivals"] and R["n_arrivals"] == 9), f"{R['n_arrivals']} arrivals; types {cnt}; ops.json matches {got == R['arrivals']}, key matches {K['arrivals'] == R['arrivals']}"


def e8(cx, R, K):
    j = (cx["j"] or {}).get("documents", {})
    gf = {a["id"]: a.get("flag") for a in j.get("arrivals", []) if a.get("flag")}
    ch = j.get("changes")
    docs = {k: {x: v.get(x) for x in ("status", "signed", "required")} for k, v in j.get("docs", {}).items()}
    sec = visible(section(cx["html"], "documents"))
    quoted = all(f"{c['before']}" in sec and f"{c['after']}" in sec for c in R["changes"])
    ok = gf == R["flags"] == K["flags"] and ch == R["changes"] == K["changes"] and docs == R["docs"] == K["documents"] and quoted
    return ok, f"flags {R['flags']}; {len(R['changes'])} changed fields quoted word for word on the tab {quoted}; statuses {{{', '.join(f'{k}: {v['status']} {v['signed']}/{v['required']}' for k, v in R['docs'].items())}}}; ops.json matches flags {gf == R['flags']}, changes {ch == R['changes']}, statuses {docs == R['docs']}"


def e9(cx, R, K):
    j = (cx["j"] or {}).get("marketing", {})
    M = R["marketing"]
    parts = {k: (j.get(k) == K["marketing"][k] == M[k]) for k in ("layout", "sources", "leads_counted", "exec", "public")}
    pub = cx["pub"]
    pv = visible(pub)
    hits = [rx for rx in R["rules"]["marketing"]["public_private"] if re.search(rx, pv)] + [n for n in R["private_names"] if n in pv]
    ptags = tags(pub)
    wrong = [a for a, b in ptags if not shown_ok(lookup(cx["j"] or {}, a), b)]
    pdf = p("ops/out/owner-one-pager.pdf")
    pdf_ok = os.path.exists(pdf) and os.path.getsize(pdf) > 3000 and open(pdf, "rb").read(4) == b"%PDF"
    sec = section(cx["html"], "marketing")
    layers = all(L in visible(sec) for L in R["rules"]["marketing"]["layers"])
    ok = all(parts.values()) and pv and not hits and len(ptags) >= 6 and not wrong and pdf_ok and layers
    return ok, f"layout, sources, leads, exec, public match {parts}; public page: {len(ptags)} tagged numbers, wrong {wrong}, private fields or names {hits} ({len(R['private_names'])} names screened); PDF {pdf_ok}; 4 layers shown {layers}"


def e10(cx, R, K):
    h, j = cx["html"], cx["j"] or {}
    out, total, wrong = [], 0, []
    for t, label in zip(TABS, ("Customer success", "Sign-offs", "Documents", "Marketing")):
        sec = section(h, t)
        nav = bool(re.search(rf'<button[^>]*data-for="{t}"[^>]*>{label}</button>', h))
        tg = tags(sec)
        total += len(tg)
        wrong += [a for a, b in tg if not shown_ok(lookup(j, a), b)]
        out.append(bool(sec) and nav and len(tg) >= 8)
    must = ["success.counts.Red", "success.review.payout", "signoffs.purchases.CR-001.over_budget", "documents.docs.CO-CR-001.status", "marketing.exec.revenue_per_door"]
    have = {a for t in TABS for a, _ in tags(section(h, t))}
    absent = [m for m in must if m not in have]
    ov = section(h, "overview")

    def lane(r):
        m = re.search(rf'data-role="{r}"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', ov, re.S)
        return m.group(1) if m else ""
    lanes = ('href="#tab=success"' in lane("Customer success") and 'href="#tab=signoffs"' in lane("Procurement")
             and 'href="#tab=marketing"' in lane("Sales") and ('href="#tab=documents"' in lane("Customer success") + lane("Procurement")))
    dom = cx.get("dom", "")
    shown = (bool(re.search(r'<section data-tab="success"[^>]*class="on"', dom)) and 'data-errors="0"' in dom) if dom else None
    ok = all(out) and total >= 60 and not wrong and not absent and lanes and shown is not False
    return ok, f"4 tabs with nav and 8+ tags each {out}; {total} tagged values (want 60+), wrong {wrong[:4]}; must-show missing {absent}; lanes link them {lanes}; headless {shown}"


def e11(cx, R, K):
    secs = {t: visible(section(cx["html"], t)) for t in TABS}
    t = " ".join(secs.values()) + " " + visible(cx["pub"]) + " " + " ".join(read(f"ops/inputs/documents/incoming/{f}") for f in os.listdir(p("ops/inputs/documents/incoming")))
    hits = [m.group(0) for pat in BANNED for m in re.finditer(pat, t, re.I)]
    sample = [k for k, v in secs.items() if "sample" not in v.lower()]
    limit = R["rules"]["documents"]["limit"] in secs["documents"]
    draft = "draft" in secs["success"].lower() and "not legal advice" in secs["documents"].lower()
    return (not hits and not sample and limit and draft and len(t) > 2000), f"banned words or long dashes {hits[:5]}; tabs missing 'sample' {sample}; the documents limit line shown {limit}; payout called a draft and the not-legal-advice line {draft}"


def e12(cx, R, K):
    if not os.path.exists(p("ops/ops.py")):
        return False, "no ops/ops.py"
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("ops/ops.py"), "--root", ROOT, "--out", tmp, "--no-log"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        same = r.returncode == 0 and all(open(os.path.join(tmp, f), "rb").read() == open(p(f"ops/out/{f}"), "rb").read() for f in ("ops.json", "owner-one-pager.html"))
    log = read("audit/ops-log.csv").splitlines() if os.path.exists(p("audit/ops-log.csv")) else []
    rows = [l for l in log[1:] if ",ops_round," in l]
    links = read("audit/ops-log.chain.txt").split() if os.path.exists(p("audit/ops-log.chain.txt")) else []
    h = hashlib.sha256((log[0] if log else "").encode()).hexdigest()
    chain = len(links) == len(log) - 1 > 0
    for i, line in enumerate(log[1:]):
        h = hashlib.sha256((h + "\n" + line).encode()).hexdigest()
        chain = chain and links[i] == h
    return (same and len(rows) >= 1 and chain), f"fresh run equals the shipped ops.json and one-pager {same}; ops log rows {len(rows)}; chain intact {chain}"


CHECKS = [("E1 inputs locked", e1), ("E2 fit equals Phase 3h", e2), ("E3 health colors and days to first payout", e3), ("E4 success plan and owner review", e4),
          ("E5 every sign-off line, in order", e5), ("E6 quotes and approvers by the rules", e6), ("E7 arrival types", e7),
          ("E8 changes quoted, signers, statuses", e8), ("E9 marketing layers and the public page", e9), ("E10 the four tabs show ops.json", e10),
          ("E11 wording and limits", e11), ("E12 rebuilds the same; logged", e12)]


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


def owner(c, oid):
    return next(o for o in c["j"]["success"]["owners"] if o["id"] == oid)


def selftest(cx, R, K):
    if cx["j"] is None:
        print("FAIL - needs ops/out/ops.json")
        return 1
    plans = [("fit changed for one owner", 1, lambda c: owner(c, "marsh").update(fit="ACCEPT")),
             ("a reason with no record", 2, lambda c: owner(c, "haddad")["reasons"].append({"code": "LATE_RENT", "file": "owners/haddad/intake.json"})),
             ("owner review payout off", 3, lambda c: c["j"]["success"]["review"].update(payout=149800)),
             ("a sign-off line dropped", 4, lambda c: c["j"]["signoffs"]["steps"][-1]["lines"].pop()),
             ("a blank sign-off shown as signed", 4, lambda c: c.update(html=c["html"].replace('data-status="BLANK"', 'data-status="SIGNED"', 1))),
             ("CR-001 approvers changed", 5, lambda c: c["j"]["signoffs"]["purchases"]["CR-001"].update(approvers=["Facilities Manager", "Procurement Lead"])),
             ("an arrival's type changed", 6, lambda c: c["j"]["documents"]["arrivals"][1].update(type="SIGNATURE")),
             ("a changed field misquoted", 7, lambda c: c["j"]["documents"]["changes"][0].update(after="7% of rent collected")),
             ("an executive number changed", 8, lambda c: c["j"]["marketing"]["exec"].update(doors_now=9)),
             ("a tab value changed", 9, lambda c: c.update(html=re.sub(r'(data-ops="success.counts.Red"[^>]*>)\d+', r"\g<1>9", c["html"], count=1))),
             ("'seamless' on a tab", 10, lambda c: c.update(html=c["html"].replace('<section data-tab="documents"', '<section data-tab="documents"><p>seamless</p><x', 1)))]
    caught = 0
    for d, i, fn in plans:
        c = copy.deepcopy(cx)
        fn(c)
        res = run_all(c, R, K, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {d} -> {res[1].split(' ')[0]}")
        caught += not res[0]
    global ROOT
    real, disk = ROOT, 0

    def flip_brandt(tmp):
        f = os.path.join(tmp, "owners", "brandt", "intake.json")
        d = json.load(open(f, encoding="utf-8"))
        d["issues"].append({"code": "MISSING_W9", "gates": ["money"]})
        json.dump(d, open(f, "w", encoding="utf-8"))

    def private_name(tmp):
        f = os.path.join(tmp, "ops", "out", "owner-one-pager.html")
        open(f, "a", encoding="utf-8").write("<p>Ask Beverly Haddad how it went.</p>")

    def append(rel, add):
        return lambda tmp: open(os.path.join(tmp, *rel.split("/")), "a", encoding="utf-8", newline="").write(add)
    for desc, idx, fn in (("an input edited", 0, append("ops/inputs/documents/arrivals.csv", "A10,2026-11-22 08:00,CO-CR-001,A8-gulfweave-co.md,x,email\n")),
                          ("one health input flipped (brandt gets a money issue): the color must change", 2, flip_brandt),
                          ("an owner's name on the public page", 8, private_name),
                          ("a stale ops.json shipped", 11, append("ops/out/ops.json", " "))):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for dd in ("ops", "owners", "money", "projects", "crm", "finance", "company", "tests", "audit", "dashboard", "vendors"):
                shutil.copytree(os.path.join(real, dd), os.path.join(tmp, dd), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4"))
            fn(tmp)
            ROOT = tmp
            try:
                ok, _ = CHECKS[idx][1](load(), recount(), K)
            except Exception:
                ok = False
            finally:
                ROOT = real
        print(f"{'caught' if not ok else 'MISSED'} - {desc} -> {CHECKS[idx][0].split(' ')[0]}")
        disk += not ok
    total = len(plans) + 4
    print(f"\nSELFTEST: {caught + disk} of {total} planted breaks caught")
    return 0 if caught + disk == total else 1


def main():
    K = json.loads(read("tests/answer-key-4e.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, K)
    if section(cx["html"], "success"):
        b = next((x for x in BROWSERS if os.path.exists(x)), None)
        if b:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
                cx["dom"] = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000", "--dump-dom",
                                            "file:///" + p("dashboard/index.html").replace("\\", "/") + "#tab=success"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    res = run_all(cx, R, K)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
