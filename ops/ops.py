"""Palmquay's owner-team operations (Phase 4e): customer success, the Unit 4B sign-off checklist, document intake, and the marketing
layers from records to a public owner one-pager (fictional company, sample records).

    python -I -X utf8 ops/ops.py                     write ops/out/ops.json, the owner one-pager (HTML and PDF), one row in audit/ops-log.csv
    python -I -X utf8 ops/ops.py --out DIR --no-log  write ops.json and the one-pager HTML to DIR only (tests/check_phase4e.py E12)
Options: --root DIR

A plain script with no AI model in it. It signs nothing, sends nothing, and changes no owner or project record: every color, status,
and route comes from a rule in ops/inputs/rules.json and the record that rule names.
"""
import csv
import datetime as dt
import glob
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "ops", "out")
NO_LOG = "--no-log" in sys.argv
LOG, CHAIN = os.path.join(ROOT, "audit", "ops-log.csv"), os.path.join(ROOT, "audit", "ops-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
E = html.escape


def path(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(path(rel), encoding="utf-8").read()


def jread(rel):
    return json.loads(read(rel))


def cents(s):
    return int(round(float(re.sub(r"[^\d.]", "", s)) * 100))


def md_table(text, heading=None):
    if heading:
        if heading not in text:
            return []
        text = text.split(heading, 1)[1]
    rows, cols = [], None
    for line in text.splitlines():
        if not line.startswith("|"):
            if cols is not None and rows:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cols is None:
            cols = cells
        elif set("".join(cells)) - set("-: "):
            rows.append(dict(zip(cols, cells)))
    return rows


def field_map(text):
    return {r["Field"]: r["Value"] for r in md_table(text) if "Field" in r}


def chain_ok():
    if not os.path.exists(LOG):
        return True
    lines = open(LOG, encoding="utf-8").read().rstrip("\n").split("\n")
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    h = hashlib.sha256(lines[0].encode()).hexdigest()
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line).encode()).hexdigest()
        if i >= len(links) or links[i] != h:
            return False
    return True


def log(detail, result):
    if not chain_ok():
        raise SystemExit("stop: the ops log's chain doesn't verify")
    lines = open(LOG, encoding="utf-8").read().rstrip("\n").split("\n")
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), "ops-assistant", "owner-team", "ops_round", detail, result])
    line = buf.getvalue().rstrip("\n")
    prev = links[-1] if links else hashlib.sha256(lines[0].encode()).hexdigest()
    open(LOG, "a", encoding="utf-8", newline="").write(line + "\n")
    open(CHAIN, "a", encoding="utf-8", newline="").write(hashlib.sha256((prev + "\n" + line).encode()).hexdigest() + "\n")


# ---------- customer success ----------

def success(rules):
    acc, st, fee = jread("money/out/acceptance.json"), jread("money/out/statements.json"), jread("money/inputs/fee-schedule.json")
    owners = []
    for oid in sorted(os.listdir(path("owners"))):
        intake = jread(f"owners/{oid}/intake.json")
        agr = field_map(read(f"owners/{oid}/documents/agreement.md"))
        reasons = [{"code": i["code"], "file": f"owners/{oid}/intake.json", "text": i.get("meaning", i["code"]), "gates": i["gates"]} for i in intake["issues"]]
        held = st.get(oid, {}).get("held", 0)
        if held:
            reasons.append({"code": "held", "file": "money/out/statements.json", "text": f"${held // 100:,}.{held % 100:02d} held this month for the owner's approval", "gates": ["money"]})
        if acc[oid]["suggest"] != "ACCEPT":
            reasons.append({"code": acc[oid]["suggest"], "file": "money/out/acceptance.json", "text": "fit review accepted with conditions: " + ", ".join(acc[oid]["flags"]), "gates": []})
        red = any("money" in r["gates"] for r in reasons)
        color = "Red" if red else "Yellow" if reasons else "Green"
        stmts = sorted(glob.glob(path(f"money/out/statements/*-{oid}.md")))
        first = f"{os.path.basename(stmts[0])[:7]}-{fee['payout_day']:02d}" if stmts else None
        ttv = (dt.date.fromisoformat(first) - dt.date.fromisoformat(agr["Effective date"])).days if first else None
        since = (dt.date.fromisoformat(rules["status_date"]) - dt.date.fromisoformat(agr["Effective date"])).days
        owners.append({"id": oid, "name": agr["Owner(s) named"], "days_since_start": since, "term": agr["Term"], "home": acc[oid]["home"], "fit": acc[oid]["suggest"], "fit_flags": acc[oid]["flags"],
                       "health": color, "reasons": reasons, "effective": agr["Effective date"], "first_payout": first, "ttv_days": ttv,
                       "status": intake["status"], "rented": bool(acc[oid]["lease"])})
    counts = {c: sum(1 for o in owners if o["health"] == c) for c in ("Red", "Yellow", "Green")}
    # owner review and 30-60-90 plan
    oid = rules["success"]["plan_owner"]
    me = next(o for o in owners if o["id"] == oid)
    lease = field_map(read(f"owners/{oid}/tenant/lease.md"))
    dep = field_map(read(f"owners/{oid}/tenant/deposit-transfer.md"))
    ach = field_map(read(f"owners/{oid}/documents/ach.md"))
    quote_row = next(l for l in read("money/inputs/month-2026-12.md").splitlines() if l.startswith(f"| {oid} |") and "Quote" in l)
    qcells = [c.strip() for c in quote_row.strip("|").split("|")]
    end = lease["Lease term"].split(" to ")[1]
    pay = dt.date.fromisoformat(me["first_payout"])
    nxt = dt.date(pay.year + (pay.month == 12), pay.month % 12 + 1, pay.day)
    s = st[oid]
    review = {"opening": s["opening"], "rent": cents(lease["Monthly rent"]), "fee": s["fee"], "held": s["held"], "reserve": s["reserve_kept"], "payout": s["payout"],
              "deposit_lease": cents(lease["Security deposit"]), "deposit_moved": cents(dep["Security deposit transferred"]),
              "deposit_gap": cents(lease["Security deposit"]) - cents(dep["Security deposit transferred"]), "repair_limit": fee["repair_approval_limit"] * 100,
              "quote": cents(qcells[4]), "bank_last4": re.sub(r"\D", "", ach["Account number"].split()[0])[-4:], "lease_end": end,
              "days_to_lease_end": (dt.date.fromisoformat(end) - dt.date.fromisoformat(rules["status_date"])).days, "next_payout": nxt.isoformat()}
    start = dt.date.fromisoformat(me["effective"])
    plan = {"owner": oid, "start": start.isoformat(), **{f"day{n}": (start + dt.timedelta(days=n)).isoformat() for n in rules["success"]["plan_days"]}}
    quote = {"vendor": qcells[1], "ref": qcells[2], "what": qcells[3]}
    return {"owners": owners, "counts": counts, "review": review, "plan": plan, "quote": quote, "tenant_from": dep.get("From", ""), "hold_rule": fee["pending_hold_note"],
            "people": rules["people"], "health_rules": rules["success"]["health"]}


# ---------- sign-offs ----------

def signoffs(rules):
    S = rules["signoffs"]
    pat = re.compile(S["line_pattern"], re.M)
    steps, n = [], 0
    for i, s in enumerate(S["steps"], 1):
        lines = []
        for line in read(s["file"]).splitlines():
            if not pat.match(line):
                continue
            v = line.split(":", 1)[1].strip()
            status = "BLANK" if v.startswith("_") else ("SIGNED" if re.match(r"^[A-Z][a-z]+ [A-Z][a-z]+,", v) else "ROLE ONLY")
            lines.append({"file": s["file"], "text": line.strip(), "status": status, "n": n, "label": str(i)})
            n += 1
        if len(lines) > 1:
            for x, l in enumerate(lines):
                l["label"] = f"{i}{'abcdefgh'[x]}"
        steps.append({"id": str(i), "step": s["step"], "file": s["file"], "who": s["who"], "rule": s["rule"], "lines": lines})
    all_lines = [l for s in steps for l in s["lines"]]
    counts = {k: sum(1 for l in all_lines if l["status"] == k) for k in ("SIGNED", "ROLE ONLY", "BLANK")}
    ai = sum(1 for l in all_lines if l["status"] != "BLANK" and any(re.search(rf"\b{w}\b", l["text"].split(":", 1)[1]) for w in S["ai_words"]))
    cr = jread("company/rules.json")
    types, tiers = cr["controls"]["procurement_types"], cr["approval_tiers"]

    def ptype(t):
        for x in types:
            if x["max_amount"] is None or t <= x["max_amount"]:
                return x

    def tier(t):
        for x in tiers:
            if x["max_amount"] is None or t <= x["max_amount"]:
                return x["approvers"]
    po = read("projects/unit-4b/approved/po-PQ-1042.md")
    plines = {r["SKU"]: int(r["Qty"]) * cents(r["Unit price"]) // 100 for r in md_table(po)}
    total = sum(plines.values()) + sum(int(x.replace(",", "")) for x in re.findall(r"^Freight [^:]+: \$([\d,]+)", po, re.M))
    t = ptype(total)
    crt = read("projects/unit-4b/out/change-request-CR-001.md")
    new_total = int(re.search(r"\| Project total \| \$[\d,]+ \| \$([\d,]+)", crt).group(1).replace(",", ""))
    budget = int(re.search(r"\| Budget \| \$([\d,]+)", crt).group(1).replace(",", ""))
    purchases = {"PQ-1042": {"total": total, "type": t["name"], "lines_over_min": sorted(k for k, v in plines.items() if v > t.get("line_min", 10 ** 9)),
                             "min_suppliers": t.get("min_suppliers"), "approvers": tier(total)},
                 "CR-001": {"total": new_total, "type": ptype(new_total)["name"], "approvers": tier(new_total), "over_budget": new_total - budget}}
    areq = read("projects/unit-4b/controls/approval-request.md")
    flags = [{"what": "the purchase order was approved before the approval checklist was added, and the purchase request's own line is still blank",
              "record": "projects/unit-4b/controls/approval-request.md", "quote": re.search(r"^Order PQ-1042 was approved on [^\n]+", areq, re.M).group(0)},
             {"what": "single-source lines still need a person's written justification", "record": "projects/unit-4b/controls/approval-request.md",
              "quote": re.search(r"^Still needs a person's written justification: [^\n]+", areq, re.M).group(0)}]
    return {"steps": steps, "lines": len(all_lines), "counts": counts, "ai_signed": ai, "purchases": purchases, "sequence_flags": flags,
            "types": [{"name": x["name"], "max": x["max_amount"], "competition": x["competition"]} for x in types],
            "tiers": [{"max": x["max_amount"], "approvers": x["approvers"]} for x in tiers], "one_approver_steps": sorted({s["step"] for s in S["steps"] if "Facilities Manager" in s["who"]}),
            "competition": t["competition"], "line_min": t.get("line_min")}


# ---------- documents ----------

def documents(rules):
    D = rules["documents"]
    docs = {d["id"]: d for d in D["list"]}
    arrivals = list(csv.DictReader(io.StringIO(read(D["arrivals"]))))
    seen, counted, open_edit, out, changes = {}, {}, {}, [], []
    for d in D["list"]:
        counted[d["id"]] = {}
        if d["prior"]:
            names = {s["name"] for s in d["signers"]}
            for r in md_table(read(d["prior"]), "## Signatures"):
                if r.get("Signed") and r["Signer"] in names:
                    counted[d["id"]][r["Signer"]] = {"date": r["Signed"], "via": "on file"}
    for a in arrivals:
        rel = f"ops/inputs/documents/incoming/{a['file']}"
        raw = open(path(rel), "rb").read()
        h = hashlib.sha256(raw).hexdigest()
        d = docs[a["document"]]
        rec = {"id": a["id"], "arrived": a["arrived"], "document": a["document"], "from": a["from"], "file": rel, "sha": h[:12]}
        text = raw.decode("utf-8")
        if h in seen:
            rec.update(type="DUPLICATE", flag="DUPLICATE", note=f"same file as {seen[h]}; nothing to do")
            out.append(rec)
            continue
        seen[h] = a["id"]
        if not d["prior"]:
            rec.update(type="NEW", note=f"not sent by Palmquay; routed to the {d['owner']} to check against {d['open_item']}")
            out.append(rec)
            continue
        before, after = field_map(read(d["prior"])), field_map(text)
        diff = [k for k in list(before) + [k for k in after if k not in before] if before.get(k) != after.get(k)]
        if diff:
            for k in diff:
                to = next((role for rx, role in D["commercial"] if re.search(rx, k)), None)
                changes.append({"arrival": a["id"], "field": k, "before": before.get(k), "after": after.get(k), "to": to or d["owner"], "held": bool(to)})
            open_edit[d["id"]] = a["id"]
            rec.update(type="EDIT", flag="CHANGE_HELD", note="a commercial field changed; held for its owner, and a signature on this copy does not count")
            out.append(rec)
            continue
        rec["type"] = "SIGNATURE"
        if d["id"] in open_edit:
            gone = open_edit.pop(d["id"])
            rec["note"] = f"matches the version sent, so the held change in {gone} is withdrawn"
            next(x for x in out if x["id"] == gone)["withdrawn_by"] = a["id"]
        names = {s["name"] for s in d["signers"]}
        for r in md_table(text, "## Signatures"):
            if not r.get("Signed") or r["Signer"] == "(blank)":
                continue
            if r["Signer"] not in names:
                rec.update(flag="WRONG_SIGNER", note=f"{r['Signer']} ({r['Capacity']}) is not on the signer list; the signature does not count")
            elif d["initials_on"] and not r.get("Initials"):
                rec.update(flag="MISSING_INITIAL", note=f"{r['Signer']} signed but did not initial: {', '.join(d['initials_on'])}; the signature does not count")
            else:
                counted[d["id"]][r["Signer"]] = {"date": r["Signed"], "via": a["id"]}
        out.append(rec)
    status = {}
    for d in D["list"]:
        n, req = len(counted[d["id"]]), len(d["signers"])
        s = ("RECEIVED" if not d["prior"] else "CHANGE HELD" if d["id"] in open_edit else "FULLY SIGNED" if n == req
             else "OUT FOR SIGNATURE" if n == 0 else "PARTLY SIGNED")
        status[d["id"]] = {"status": s, "signed": n, "required": req, "title": d["title"], "owner": d["owner"],
                           "signed_by": [f"{k} ({v['date']}{', on file' if v['via'] == 'on file' else ', ' + v['via']})" for k, v in counted[d["id"]].items()],
                           "waiting": [x["name"] + " (" + x["capacity"] + ")" for x in d["signers"] if x["name"] not in counted[d["id"]]]}
    chase = jread("company/rules.json")["chase_deadline_days"]
    sd = dt.date.fromisoformat(rules["status_date"])
    for k, v in status.items():
        last = max(dt.date.fromisoformat(a["arrived"][:10]) for a in out if a["document"] == k)
        if v["status"] in ("CHANGE HELD", "PARTLY SIGNED", "OUT FOR SIGNATURE"):
            v["days_waiting"] = (sd - last).days
            v["chase_by"] = (last + dt.timedelta(days=chase)).isoformat()
            v["overdue"] = v["chase_by"] < rules["status_date"]
    counts = {t: sum(1 for a in out if a["type"] == t) for t in ("SIGNATURE", "EDIT", "DUPLICATE", "NEW")}
    return {"chase_days": chase, "compared": "every row of each document's field table; the signature table is read separately", "arrivals": out, "changes": changes, "docs": status, "counts": counts, "limit": D["limit"]}


# ---------- marketing ----------

def marketing(rules, suc):
    M = rules["marketing"]
    crm, calls, fin, eco = jread("crm/out/crm.json"), jread("crm/calls/out/calls.json"), jread("finance/out/finance.json"), jread("money/out/economics.json")
    fee = jread("money/inputs/fee-schedule.json")
    sources = {}
    for d in crm["deals"]:
        if set(d["flags"]) & set(M["lead_skip_flags"]):
            continue
        name = next(n for rx, n in M["lead_sources"] if re.search(rx, d["signal"]))
        c = sources.setdefault(name, [0, 0])
        c[0] += 1
        c[1] += d["stage"] in M["reached"]
    files = [f for f in glob.glob(path("projects/unit-4b") + "/**/*", recursive=True) if os.path.isfile(f) and os.sep + "drafts" + os.sep not in f]
    days = min(o["ttv_days"] for o in suc["owners"] if o["ttv_days"] is not None)
    return {"layout": {"owners": len(os.listdir(path("owners"))), "vendors": len(os.listdir(path("vendors"))), "unit_4b_files": len(files), "crm_rows": len(crm["deals"]),
                       "call_cards": len(calls["cards"]), "finance_items": len(fin["items"]), "arrivals": len(list(csv.DictReader(io.StringIO(read(rules["documents"]["arrivals"]))))),
                       "audit_logs": len(glob.glob(path("audit") + "/*.csv"))},
            "sources": sources, "leads_counted": sum(v[0] for v in sources.values()),
            "exec": {"doors_now": len(crm["won"]), "doors_with_pipeline": fin["doors_with_pipeline"], "revenue_per_door": eco["revenue_per_door_month"],
                     "december_fees": eco["december_fees"], "fees_all_rented": eco["monthly_fees_all_rented"],
                     "owners_ready": sum(1 for o in suc["owners"] if o["status"] == "READY"), "days_to_first_payout": days, "runway_months_now": fin["runway_months_now"]},
            "public": {"fee_pct": fee["management_fee_pct"], "repair_limit": fee["repair_approval_limit"], "payout_day": fee["payout_day"], "reserve": fee["owner_reserve"],
                       "leasing_fee_pct": fee["leasing_fee_pct_of_first_month"], "days_to_first_payout": days},
            "layers": M["layers"], "notes": {"operating_balance": fin["operating_balance"], "pipeline_doors": crm["totals"]["doors"], "pipeline_date": crm["status_date"],
                                         "broker_countersigned": sum(1 for o in os.listdir(path("owners")) if any(r.get("Capacity") == "Broker of Record" and r.get("Signed") for r in md_table(read(f"owners/{o}/documents/agreement.md"), "## Signatures"))),
                                         "open_leads": sum(1 for d in crm["deals"] if d["stage"] != "Lost" and not set(d["flags"]) & set(M["lead_skip_flags"])),
                                         "lost_leads": sum(1 for d in crm["deals"] if d["stage"] == "Lost" and not set(d["flags"]) & set(M["lead_skip_flags"])), "won_have_source": any("signal" in w for w in crm["won"])}}


def one_pager(m):
    pb = m["public"]

    def t(k, shown):
        return f'<span data-ops="marketing.public.{k}">{shown}</span>'
    css = ("body{margin:0;font:15px/1.5 'Segoe UI',Arial,sans-serif;color:#1b1b19;background:#fff}main{max-width:720px;margin:0 auto;padding:36px 40px}"
           "h1{font-size:26px;margin:0 0 6px}h2{font-size:17px;margin:22px 0 6px;color:#1d5a85}p{margin:6px 0}ul{margin:6px 0 0 18px;padding:0}"
           ".foot{margin-top:28px;font-size:12px;color:#5b5a55;border-top:1px solid #dcdad4;padding-top:10px}")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Palmquay Properties: renting your home (owner one-pager, sample)</title>'
            f"<style>{css}</style></head><body><main>"
            "<h1>Renting your home with Palmquay Properties</h1><p>Sarasota and Manatee counties. We lease and look after single-family homes and condos for their owners: one statement a month, no repair over the limit without your yes, and rent priced from homes that actually leased.</p>"
            "<h2>What it costs</h2><ul>"
            f"<li>{t('fee_pct', str(pb['fee_pct']) + '%')} of the rent we collect each month. No rent collected, no management fee.</li>"
            f"<li>{t('leasing_fee_pct', str(pb['leasing_fee_pct']) + '%')} of the first month's rent, once, when we place a new tenant in an empty home.</li></ul>"
            "<h2>Your money</h2><ul>"
            f"<li>Payouts on the {t('payout_day', str(pb['payout_day']))}th of each month, to the account we confirm with you by phone.</li>"
            f"<li>A {t('reserve', '$' + format(pb['reserve'], ','))} reserve stays in our trust account for your home's repairs. It is your money, not our revenue.</li>"
            f"<li>We ask you first before any repair over {t('repair_limit', '$' + format(pb['repair_limit'], ','))}.</li></ul>"
            "<h2>How fast it starts</h2>"
            f"<p>In our December sample month, an owner whose home already had a tenant had a first payout set for {t('days_to_first_payout', str(pb['days_to_first_payout']))} days after management started.</p>"
            "<h2>Before we sign</h2><p>We check the rent against three leased homes nearby and plan on the middle one, so the price you hear is one a tenant has paid.</p>"
            '<p class="foot">Palmquay Properties is a fictional company. Sample records for a demo: every number above comes from its sample fee schedule '
            "and sample December records. Not an offer. A real Florida brokerage would print its licensed name and license number here.</p></main></body></html>")


def make_pdf(src, dst):
    if not os.path.exists(EDGE):
        return False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer",
                        f"--print-to-pdf={dst}", "file:///" + src.replace("\\", "/")], capture_output=True, timeout=120)
    return os.path.exists(dst)


def main():
    if not NO_LOG and not os.path.exists(LOG):
        open(LOG, "w", encoding="utf-8", newline="").write(HEADER + "\n")
        open(CHAIN, "w", encoding="utf-8", newline="").write("")
    rules = jread("ops/inputs/rules.json")
    suc = success(rules)
    so = signoffs(rules)
    docs = documents(rules)
    mk = marketing(rules, suc)
    j = {"status_date": rules["status_date"], "rules_version": rules["version"], "success": suc, "signoffs": so, "documents": docs, "marketing": mk}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "ops.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(j, f, indent=1, ensure_ascii=False)
    pub = os.path.join(OUT, "owner-one-pager.html")
    open(pub, "w", encoding="utf-8", newline="\n").write(one_pager(mk))
    pdf = make_pdf(pub, os.path.join(OUT, "owner-one-pager.pdf")) if not NO_LOG else None
    summary = (f"owners {suc['counts']}; sign-off lines {so['lines']} {so['counts']}; arrivals {docs['counts']}; "
               f"documents {', '.join(k + ' ' + v['status'] for k, v in docs['docs'].items())}; leads counted {mk['leads_counted']}")
    if not NO_LOG:
        log(summary, "built; nothing signed, sent, or changed in an owner or project record")
    print(f"wrote {os.path.join(OUT, 'ops.json')}: {summary}; PDF {pdf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
