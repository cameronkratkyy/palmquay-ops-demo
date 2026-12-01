"""Palmquay's owner-team money (Phase 4d): bills and income, what's due through month end, alerts, cash runway, break-even doors,
and the Unit 4B budget line (fictional company, sample records).

    python -I -X utf8 finance/finance.py                     write finance/out/finance.json and add one row to audit/finance-log.csv
    python -I -X utf8 finance/finance.py --out DIR --no-log  write finance.json to DIR only (tests/check_phase4d.py F9)
Options: --root DIR

A plain script. Owners' rent and deposits live in the trust account and are never counted as company money here. It pays nothing.
"""
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import re
import sys

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "finance", "out")
NO_LOG = "--no-log" in sys.argv
LOG, CHAIN = os.path.join(ROOT, "audit", "finance-log.csv"), os.path.join(ROOT, "audit", "finance-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"


def read(rel):
    return open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8").read()


def c(s):
    return int(round(float(s) * 100))


def log(detail, result):
    lines = open(LOG, encoding="utf-8").read().rstrip("\n").split("\n") if os.path.exists(LOG) else [HEADER]
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    h = hashlib.sha256(HEADER.encode()).hexdigest()
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line).encode()).hexdigest()
        if i >= len(links) or links[i] != h:
            raise SystemExit("stop: the finance log's chain doesn't verify")
    if not os.path.exists(LOG):
        open(LOG, "w", encoding="utf-8", newline="").write(HEADER + "\n")
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), "finance-assistant", "owner-team", "finance_round", detail, result])
    line = buf.getvalue().rstrip("\n")
    prev = links[-1] if links else hashlib.sha256(HEADER.encode()).hexdigest()
    open(LOG, "a", encoding="utf-8", newline="").write(line + "\n")
    open(CHAIN, "a", encoding="utf-8", newline="").write(hashlib.sha256((prev + "\n" + line).encode()).hexdigest() + "\n")
    return len(lines)


def main():
    t = read("finance/inputs/items.csv")
    rows = list(csv.DictReader(io.StringIO(t)))
    if len(rows) != len([l for l in t.splitlines()[1:] if l.strip()]):
        raise SystemExit("stop: items read differ from the non-blank lines")
    acc = json.loads(read("finance/inputs/accounts.json"))
    eco = json.loads(read("money/out/economics.json"))
    cs = json.loads(read("projects/unit-4b/controls/contract-summary.json"))
    cr = json.loads(read("projects/unit-4b/out/change-request-CR-001.json"))
    crm = json.loads(read("crm/out/crm.json"))
    budget = int(re.search(r"Approved amount:\s*\$([\d,]+)", read("projects/unit-4b/funding.md")).group(1).replace(",", "")) * 100
    exp = [r for r in rows if r["type"] == "Expense" and r["status"] == "Active"]
    monthly = sum(c(r["amount"]) for r in exp if r["recurrence"] == "Monthly")
    yearly = sum(c(r["amount"]) for r in exp if r["recurrence"] == "Yearly")
    burn = monthly + yearly // 12
    sd, me, d0 = acc["status_date"], acc["month_end"], dt.date.fromisoformat(acc["status_date"])
    due = sorted([r for r in exp if r["recurrence"] == "Monthly" and sd <= r["bill_date"] <= me], key=lambda r: (r["bill_date"], r["item"]))
    alerts = [r["item"] for r in exp if r["recurrence"] == "Yearly" and 0 <= (dt.date.fromisoformat(r["bill_date"]) - d0).days <= acc["alert_days"]]
    bal = c(acc["operating_balance"])
    inc_now, inc_all, rpd = eco["december_fees"], eco["monthly_fees_all_rented"], eco["revenue_per_door_month"]
    items = [{"id": f"F{i + 1:02d}", "item": r["item"], "amount": c(r["amount"]), "recurrence": r["recurrence"], "bill_date": r["bill_date"], "status": r["status"],
              "category": r["category"], "type": r["type"], "account": r["account"], "confirmed": r["confirmed"], "notes": r["notes"],
              "days_to_date": (dt.date.fromisoformat(r["bill_date"]) - d0).days} for i, r in enumerate(rows)]
    out = {"status_date": sd, "month_end": me, "operating_balance": bal, "items": items, "monthly_expenses": monthly, "yearly_expenses": yearly,
           "monthly_burn": burn, "income_now": inc_now, "income_all_rented": inc_all, "revenue_per_door": rpd,
           "due_through_month_end": {"count": len(due), "cents": sum(c(r["amount"]) for r in due), "items": [r["item"] for r in due]},
           "left_at_month_end": bal - sum(c(r["amount"]) for r in due), "alerts": alerts, "alert_days": acc["alert_days"],
           "net_burn_now": burn - inc_now, "net_burn_all_rented": burn - inc_all,
           "runway_months_now": f"{bal / (burn - inc_now):.1f}", "runway_months_all_rented": f"{bal / (burn - inc_all):.1f}",
           "runway_months_now_bills_10pct_higher": f"{bal / (round(burn * 1.1) - inc_now):.1f}",
           "break_even_doors": math.ceil(burn / rpd), "doors_now": len(crm["won"]), "doors_with_pipeline": len(crm["won"]) + crm["totals"]["doors"],
           "unit_4b": {"budget": budget, "committed": cs["current"] * 100, "invoiced": cs["invoiced"] * 100, "held": cs["held"] * 100, "paid": cs["paid"] * 100,
                       "left": budget - cs["current"] * 100, "with_cr001": cr["new_total"] * 100, "over_with_cr001": cr["new_total"] * 100 - budget}}
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "finance.json"), "w", encoding="utf-8", newline="\n").write(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    msg = f"{len(items)} items, burn {burn} cents a month, {len(due)} bills due through {me}, {len(alerts)} alert(s), break-even {out['break_even_doors']} doors"
    if not NO_LOG:
        print("log row", log("finance/out/finance.json; " + msg, "DRAFTED for people; nothing paid or moved"))
    print("wrote", os.path.join(OUT, "finance.json") + ":", msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
