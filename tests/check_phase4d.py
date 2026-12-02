"""Phase 4d acceptance check: the Finances tab, the owner team's own operating money (fictional company, sample records).

Written 12/1/2026 before finance/finance.py existed. It never imports finance.py or dashboard/build.py: it reads the inputs and the
records itself, works out every total its own way, and compares that with the hand-written answer key (tests/answer-key-4d.json)
and with finance/out/finance.json and the page (each value a span with data-fin="<path into finance.json>").

    python -I -X utf8 tests/check_phase4d.py              F1-F9, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4d.py --selftest   plants one break per check; each must FAIL
Options: --root DIR · --copy (accepted for symmetry)
"""
import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(HERE)
N_CHECKS = 9
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bguarantee\w*", r"\bseamless(?:ly)?\b", r"\brobust\b", "\u2014"]


def p(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def cents(s):
    return int(round(float(s) * 100))


def recount():
    t = read("finance/inputs/items.csv")
    rows = list(csv.DictReader(io.StringIO(t)))
    lines = len([l for l in t.splitlines()[1:] if l.strip()])
    acc = json.loads(read("finance/inputs/accounts.json"))
    eco = json.loads(read("money/out/economics.json"))
    cs = json.loads(read("projects/unit-4b/controls/contract-summary.json"))
    cr = json.loads(read("projects/unit-4b/out/change-request-CR-001.json"))
    crm = json.loads(read("crm/out/crm.json"))
    budget = int(re.search(r"Approved amount:\s*\$([\d,]+)", read("projects/unit-4b/funding.md")).group(1).replace(",", "")) * 100
    exp = [r for r in rows if r["type"] == "Expense" and r["status"] == "Active"]
    monthly = sum(cents(r["amount"]) for r in exp if r["recurrence"] == "Monthly")
    yearly = sum(cents(r["amount"]) for r in exp if r["recurrence"] == "Yearly")
    burn = monthly + yearly // 12
    sd, me = acc["status_date"], acc["month_end"]
    due = [r for r in exp if r["recurrence"] == "Monthly" and sd <= r["bill_date"] <= me]
    due = sorted(due, key=lambda r: (r["bill_date"], r["item"]))
    import datetime as dt
    d0 = dt.date.fromisoformat(sd)
    alerts = [r["item"] for r in exp if r["recurrence"] == "Yearly" and 0 <= (dt.date.fromisoformat(r["bill_date"]) - d0).days <= acc["alert_days"]]
    bal = cents(acc["operating_balance"])
    inc_now = eco["december_fees"]
    inc_all = eco["monthly_fees_all_rented"]
    rpd = eco["revenue_per_door_month"]
    return {"rows": rows, "lines": lines, "monthly": monthly, "yearly": yearly, "burn": burn, "inc_now": inc_now, "inc_all": inc_all,
            "due": due, "due_cents": sum(cents(r["amount"]) for r in due), "left": bal - sum(cents(r["amount"]) for r in due), "alerts": alerts,
            "run_now": f"{bal / (burn - inc_now):.1f}", "run_all": f"{bal / (burn - inc_all):.1f}", "be_doors": math.ceil(burn / rpd),
            "run_hi": f"{bal / (round(burn * 1.1) - inc_now):.1f}",
            "doors_now": len(crm["won"]), "doors_pipe": len(crm["won"]) + crm["totals"]["doors"],
            "u4b": {"budget": budget, "committed": cs["current"] * 100, "invoiced": cs["invoiced"] * 100, "held": cs["held"] * 100, "paid": cs["paid"] * 100,
                    "left": budget - cs["current"] * 100, "with_cr001": cr["new_total"] * 100, "over_with_cr001": (cr["new_total"] * 100) - budget}}


def load():
    cx = {"j": None, "html": "", "dom": ""}
    if os.path.exists(p("finance/out/finance.json")):
        cx["j"] = json.loads(read("finance/out/finance.json"))
    if os.path.exists(p("dashboard/index.html")):
        cx["html"] = read("dashboard/index.html")
    return cx


def section(h, tab):
    m = re.search(rf'<section data-tab="{tab}"[^>]*>(.*?)</section>', h, re.S)
    return m.group(1) if m else ""


def visible(fr):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fr, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t).replace("&amp;", "&").replace("&#x27;", "'")).strip()


def lookup(o, path):
    for part in path.split("."):
        if isinstance(o, list):
            o = next((x for x in o if isinstance(x, dict) and str(x.get("id")) == part), None)
        elif isinstance(o, dict):
            o = o.get(part)
        else:
            return None
    return o


def shown_ok(v, s):
    s = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()
    if isinstance(v, int) and not isinstance(v, bool):
        return s in {str(v), f"{v:,}", f"${v // 100:,}.{v % 100:02d}", f"-${abs(v) // 100:,}.{abs(v) % 100:02d}"}
    return s == str(v)


def f1(cx, R, K):
    lock = read("tests/LOCK.txt")
    bad = [n for n, rel in (("answer-key-4d.json", "tests/answer-key-4d.json"), ("tests/frozen-4d.txt", "tests/frozen-4d.txt"))
           if not re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M) or re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M)[-1] != sha(rel)]
    fr = [l.split(None, 1) for l in read("tests/frozen-4d.txt").splitlines() if l and not l.startswith("#")]
    ch = [f for h, f in fr if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    return (not bad and len(fr) == 8 and not ch), f"lock lines off {bad}; {len(fr)} frozen inputs (want 8), changed {ch}"


def f2(cx, R, K):
    j = cx["j"] or {}
    ok = len(R["rows"]) == R["lines"] == K["items"] == len(j.get("items", []))
    return ok, f"items read {len(R['rows'])}, non-blank lines {R['lines']}, key {K['items']}, finance.json {len(j.get('items', []))}"


def f3(cx, R, K):
    j = cx["j"] or {}
    got = (j.get("monthly_expenses"), j.get("yearly_expenses"), j.get("monthly_burn"), j.get("income_now"), j.get("income_all_rented"))
    want = (K["monthly_expenses"], K["yearly_expenses"], K["monthly_burn"], K["income_now"], K["income_all_rented"])
    rec = (R["monthly"], R["yearly"], R["burn"], R["inc_now"], R["inc_all"])
    return got == want == rec, f"monthly, yearly, burn, income now, income all rented: finance.json {got}, key {want}, recount {rec}"


def f4(cx, R, K):
    j = cx["j"] or {}
    d = j.get("due_through_month_end", {})
    rec = {"count": len(R["due"]), "cents": R["due_cents"], "items": [r["item"] for r in R["due"]]}
    ok = d == K["due_through_month_end"] == rec and j.get("left_at_month_end") == K["left_at_month_end"] == R["left"] and j.get("alerts") == K["alerts"] == R["alerts"]
    return ok, f"due {d.get('count')} / {d.get('cents')} (key {K['due_through_month_end']['cents']}, recount {R['due_cents']}); left {j.get('left_at_month_end')} (recount {R['left']}); alerts {j.get('alerts')} (recount {R['alerts']})"


def f5(cx, R, K):
    j = cx["j"] or {}
    got = (j.get("runway_months_now"), j.get("runway_months_all_rented"), j.get("runway_months_now_bills_10pct_higher"), j.get("break_even_doors"), j.get("doors_now"), j.get("doors_with_pipeline"))
    want = (K["runway_months_now"], K["runway_months_all_rented"], K["runway_months_now_bills_10pct_higher"], K["break_even_doors"], K["doors_now"], K["doors_with_pipeline"])
    rec = (R["run_now"], R["run_all"], R["run_hi"], R["be_doors"], R["doors_now"], R["doors_pipe"])
    return got == want == rec, f"runway now, runway all rented, break-even doors, doors now, doors with pipeline: {got}, key {want}, recount {rec}"


def f6(cx, R, K):
    j = cx["j"] or {}
    return (j.get("unit_4b") == K["unit_4b"] == R["u4b"]), f"Unit 4B budget line: finance.json {j.get('unit_4b')}, recount {R['u4b']}"


def f7(cx, R, K):
    h, j = cx["html"], cx["j"] or {}
    sec = section(h, "finances")
    nav = bool(re.search(r'<button[^>]*data-for="finances"[^>]*>Finances</button>', h))
    tags = re.findall(r'<span[^>]*data-fin="([^"]+)"[^>]*>(.*?)</span>', sec, re.S)
    wrong = [a for a, b in tags if not shown_ok(lookup(j, a), b)]
    must = ["monthly_burn", "net_burn_now", "runway_months_now_bills_10pct_higher", "income_now", "left_at_month_end", "runway_months_now", "break_even_doors", "doors_with_pipeline", "unit_4b.held", "due_through_month_end.cents"]
    absent = [m for m in must if m not in {a for a, _ in tags}]
    vis = visible(sec).lower()
    words = all(w in vis for w in ("sample", "trust account", "estimate"))
    ov = section(h, "overview")
    lanes = all(re.search(rf'data-role="{r}"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', ov, re.S) and 'href="#tab=finances"' in
                re.search(rf'data-role="{r}"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', ov, re.S).group(1) for r in ("Procurement", "Project management"))
    dom = cx.get("dom", "")
    shown = (bool(re.search(r'<section data-tab="finances"[^>]*class="on"', dom)) and 'data-errors="0"' in dom) if dom else None
    ok = sec and nav and len(tags) >= 30 and not wrong and not absent and words and lanes and shown is not False
    return ok, f"tab {bool(sec)}, nav {nav}; {len(tags)} tagged values (want 30+), wrong {wrong[:4]}; must-show missing {absent}; words {words}; under Procurement and PM {lanes}; headless {shown}"


def f8(cx, R, K):
    t = visible(section(cx["html"], "finances")) + " " + read("finance/inputs/items.csv")
    hits = [m.group(0) for pat in BANNED for m in re.finditer(pat, t, re.I)]
    return (not hits and len(t) > 200), f"banned words or long dashes {hits}"


def f9(cx, R, K):
    if not os.path.exists(p("finance/finance.py")):
        return False, "no finance/finance.py"
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("finance/finance.py"), "--root", ROOT, "--out", tmp, "--no-log"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        same = r.returncode == 0 and open(os.path.join(tmp, "finance.json"), "rb").read() == open(p("finance/out/finance.json"), "rb").read()
    logrows = [l for l in (read("audit/finance-log.csv").splitlines()[1:] if os.path.exists(p("audit/finance-log.csv")) else []) if ",finance_round," in l]
    return (same and len(logrows) >= 1), f"fresh run equals the shipped finance.json {same}; finance log rows {len(logrows)}"


CHECKS = [("F1 inputs locked", f1), ("F2 every item read", f2), ("F3 burn and income", f3), ("F4 due through month end, alerts", f4),
          ("F5 runway and break-even doors", f5), ("F6 Unit 4B budget line", f6), ("F7 the Finances tab shows finance.json", f7), ("F8 wording", f8),
          ("F9 rebuilds the same; logged", f9)]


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
        print("FAIL - needs finance/out/finance.json")
        return 1
    plans = [("an item dropped", 1, lambda c: c["j"]["items"].pop()), ("burn off by a dollar", 2, lambda c: c["j"].update(monthly_burn=c["j"]["monthly_burn"] + 100)),
             ("an alert missed", 3, lambda c: c["j"].update(alerts=[])), ("break-even doors wrong", 4, lambda c: c["j"].update(break_even_doors=20)),
             ("Unit 4B held changed", 5, lambda c: c["j"]["unit_4b"].update(held=0)),
             ("a tab value changed", 6, lambda c: c.update(html=re.sub(r'(data-fin="break_even_doors"[^>]*>)\d+', r"\g<1>99", c["html"], count=1))),
             ("'guaranteed' on the tab", 7, lambda c: c.update(html=c["html"].replace('<section data-tab="finances"', '<section data-tab="finances"><p>guaranteed</p><x', 1)))]
    caught = 0
    for d, i, fn in plans:
        c = copy.deepcopy(cx)
        fn(c)
        res = run_all(c, R, K, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {d} -> {res[1].split(' ')[0]}")
        caught += not res[0]
    global ROOT
    real, disk = ROOT, 0
    for desc, idx, rel, add in (("an input edited", 0, "finance/inputs/items.csv", "Extra,1.00,Monthly,2026-11-20,Active,Software,Expense,Operating,Estimate,x,3\n"),
                                ("a stale finance.json shipped", 8, "finance/out/finance.json", " ")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for dd in ("finance", "money", "projects", "crm", "tests", "audit", "dashboard", "vendors"):
                shutil.copytree(os.path.join(real, dd), os.path.join(tmp, dd), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4"))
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
    K = json.loads(read("tests/answer-key-4d.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, K)
    if section(cx["html"], "finances"):
        b = next((x for x in BROWSERS if os.path.exists(x)), None)
        if b:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
                cx["dom"] = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000", "--dump-dom",
                                            "file:///" + p("dashboard/index.html").replace("\\", "/") + "#tab=finances"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    res = run_all(cx, R, K)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
