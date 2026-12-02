"""Phase 4b acceptance check: the owner pipeline CRM (a SQLite database, a spreadsheet that syncs both ways, a HubSpot-ready
export) and the dashboard's Pipeline tab (fictional company, sample records).

Written 12/1/2026 before crm/crm.py existed, so its first run fails. It never imports crm/crm.py or dashboard/build.py: it reads
the inputs and the database itself, works out every stage, flag, fee, and sync result its own way, and compares three things that
must agree: its own recount, the hand-written answer key (tests/answer-key-4b.json, hash-locked), and what the database, the files,
and the page show.

    python -I -X utf8 tests/check_phase4b.py              C1-C10, prints what it counted, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4b.py --selftest   plants one break per check (in memory, or on disk in a throwaway copy)
Options: --root DIR (check a copy) · --copy (accepted for symmetry with the other checks)

The contract the outputs must meet:
- crm/crm.db (SQLite): table deals (id, kind 'won' or 'prospect', owner_name, property, city, county, home_type, doors, est_rent,
  monthly_fee_cents, signal, stage, rep, last_touch, next_step, next_step_date, version, onboarding_status), table activities
  (n, at, deal_id, who, what, source), table conflicts (deal_id, field, sheet_value, db_value, sheet_version, db_version, decides).
- crm/out/: pipeline-export.csv (the sheet as exported), pipeline-current.csv (after the sync), hubspot-deals.csv, sync-report.json,
  crm.json (what the dashboard shows: won, deals with flags, funnel, totals, sync, hubspot_rows, won_monthly_total).
- section[data-tab="pipeline"]: every value is a span with data-crm="<path into crm.json>" (dots; a list item by its "id").
- audit/crm-log.csv + audit/crm-log.chain.txt: one row per crm/crm.py run, chained like the other logs.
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
import sqlite3
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(HERE)
N_CHECKS = 10
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bseamless(?:ly)?\b", r"\brobust\b", r"\bleverag\w*", r"\bdelve\b",
          r"\bgame[- ]changer\b", r"\bcutting[- ]edge\b", r"\bin production\b", "\u2014"]
OUT_FILES = ["crm.json", "hubspot-deals.csv", "pipeline-current.csv", "pipeline-export.csv", "sync-report.json"]


def p(*a):
    return os.path.join(ROOT, *[x for part in a for x in part.split("/")])


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def norm(t):
    return re.sub(r"\s+", " ", t.replace("\u2019", "'")).strip()


def csv_rows(rel):
    t = read(rel)
    rows = list(csv.DictReader(io.StringIO(t)))
    lines = [l for l in t.splitlines()[1:] if l.strip()]
    return rows, len(lines)


def addr_key(s):
    s = re.sub(r"\(fictional\)", "", s, flags=re.I).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def street_key(s):
    parts = [x.strip() for x in re.sub(r"\(fictional\)", "", s, flags=re.I).split(",")]
    st = next((x for x in parts if re.match(r"^\d", x)), parts[0])
    return re.sub(r"[^a-z0-9]+", " ", st.lower()).strip()


def half_up(cents, pct):
    return (cents * pct + 50) // 100


# ------------------------------------------------------------- recount from the inputs -------------------------------------------------------------
def recount():
    rules = json.loads(read("crm/rules.json"))
    fee_pct = json.loads(read("money/inputs/fee-schedule.json"))["management_fee_pct"]
    acc = json.loads(read("money/out/acceptance.json"))
    status = rules["status_date"]
    won = {}
    for slug in sorted(os.listdir(p("owners"))):
        f = p("owners", slug, "intake.json")
        if os.path.isfile(f):
            d = json.load(open(f, encoding="utf-8"))
            won[slug] = {"name": d["name"], "property": d["property"], "fee": acc[slug]["proposed"] * fee_pct // 100, "status": d["status"],
                         "open_items": len(d["issues"])}
    prospects, _ = csv_rows("crm/inputs/prospects.csv")
    deals = {r["id"]: dict(r) for r in prospects}
    export_rows = len(deals)
    versions = {k: int(v["version"]) for k, v in deals.items()}
    after, _ = csv_rows("crm/inputs/after-export.csv")
    touched = set()
    for a in after:
        deals[a["id"]][a["field"]] = a["new_value"]
        touched.add(a["id"])
    for k in touched:
        versions[k] += 1
    activities = len({(a["when"], a["id"], a["what"]) for a in after})
    edited, _ = csv_rows("crm/inputs/pipeline-edited.csv")
    exported = {r["id"]: r for r in prospects}
    applied, held = [], []
    for r in edited:
        changed = [f for f in rules["editable_in_sheet"] if r[f] != exported[r["id"]][f]]
        if not changed:
            continue
        if int(r["version"]) == versions[r["id"]]:
            for f in changed:
                deals[r["id"]][f] = r[f]
            versions[r["id"]] += 1
            applied.append(r["id"])
            activities += 1
        else:
            held.append(r["id"])
    # hygiene
    open_ = {k: v for k, v in deals.items() if v["stage"] not in ("Won", "Lost")}
    flags = {}
    seen = {}
    won_streets = {street_key(w["property"]) for w in won.values()}
    for k in sorted(deals):
        v = deals[k]
        f = []
        if k in open_:
            a = addr_key(v["property"])
            if a in seen:
                f.append("DUPLICATE")
            seen.setdefault(a, k)
            if street_key(v["property"]) in won_streets:
                f.append("ALREADY_CLIENT")
            if not v["next_step"] or not v["next_step_date"]:
                f.append("NO_NEXT_STEP")
            if v["next_step_date"] and v["next_step_date"] < status:
                f.append("PAST_DUE")
            if (dt.date.fromisoformat(status) - dt.date.fromisoformat(v["last_touch"])).days > rules["stale_days"]:
                f.append("STALE")
        if f:
            flags[k] = f
    stages = {}
    for v in deals.values():
        stages[v["stage"]] = stages.get(v["stage"], 0) + 1
    odds = dict(rules["stages"])
    skip = set(rules["pipeline_totals_skip"])
    counted = [k for k in sorted(open_) if not set(flags.get(k, [])) & skip]
    fee = lambda v: int(v["est_rent"]) * int(v["doors"]) * fee_pct
    funnel = {}
    for s, o in rules["stages"]:
        if s in ("Won", "Lost"):
            continue
        ks = [k for k in counted if deals[k]["stage"] == s]
        fs = sum(fee(deals[k]) for k in ks)
        funnel[s] = [len(ks), fs, half_up(fs, o)]
    hub = len([k for k in deals if not set(flags.get(k, [])) & set(rules["hubspot"]["skip"])]) + len(won)
    forecast = {}
    for cat, sts in rules["forecast_categories"]:
        ks = [k for k in counted if deals[k]["stage"] in sts]
        forecast[cat] = [len(ks), sum(fee(deals[k]) for k in ks)]
    return {"rules": rules, "won": won, "deals": deals, "versions": versions, "export_rows": export_rows, "applied": applied, "held": held,
            "activities": activities, "flags": flags, "stages": stages, "funnel": funnel, "counted": counted,
            "open_fees": sum(fee(deals[k]) for k in counted), "doors": sum(int(deals[k]["doors"]) for k in counted),
            "weighted": sum(v[2] for v in funnel.values()), "hub": hub, "fee": fee, "odds": odds, "forecast": forecast}


# ------------------------------------------------------------- load what was built -------------------------------------------------------------
def load():
    cx = {"db": None, "j": None, "out": {}, "html": "", "dom": ""}
    if os.path.exists(p("crm/crm.db")):
        con = sqlite3.connect("file:" + p("crm/crm.db").replace("\\", "/") + "?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        cx["db"] = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t}")] for t in ("deals", "activities", "conflicts")
                    if con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()}
        con.close()
    if os.path.exists(p("crm/out/crm.json")):
        cx["j"] = json.loads(read("crm/out/crm.json"))
    for f in OUT_FILES:
        if os.path.exists(p("crm/out/" + f)):
            cx["out"][f] = read("crm/out/" + f)
    if os.path.exists(p("dashboard/index.html")):
        cx["html"] = read("dashboard/index.html")
    return cx


def section(h, tab):
    m = re.search(rf'<section data-tab="{tab}"[^>]*>(.*?)</section>', h, re.S)
    return m.group(1) if m else ""


def visible(fragment):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return norm(t.replace("&amp;", "&").replace("&#x27;", "'").replace("&#39;", "'").replace("&quot;", '"'))


def lookup(obj, path):
    cur = obj
    for part in path.split("."):
        if isinstance(cur, list):
            cur = next((x for x in cur if isinstance(x, dict) and str(x.get("id")) == part), None)
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
        if cur is None:
            return None
    return cur


def shown_ok(v, s):
    s = norm(re.sub(r"<[^>]+>", "", s))
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, int):
        return s in {str(v), f"{v:,}", f"${v // 100:,}.{v % 100:02d}", f"{v}%"}
    if isinstance(v, list):
        return s == ", ".join(map(str, v))
    return s == str(v)


# ------------------------------------------------------------- the checks -------------------------------------------------------------
def c1(cx, R, KEY):
    lock = read("tests/LOCK.txt")
    bad = []
    for name, rel in (("answer-key-4b.json", "tests/answer-key-4b.json"), ("crm/rules.json", "crm/rules.json"), ("tests/frozen-4b.txt", "tests/frozen-4b.txt")):
        hs = re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(name)}\s", lock, re.M)
        if not hs or hs[-1] != sha(rel):
            bad.append(name)
    frozen = [l.split(None, 1) for l in read("tests/frozen-4b.txt").splitlines() if l and not l.startswith("#")]
    changed = [f for h, f in frozen if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    counts = {f: csv_rows(f) for f in ("crm/inputs/prospects.csv", "crm/inputs/after-export.csv", "crm/inputs/pipeline-edited.csv")}
    short = {f: c for f, c in counts.items() if len(c[0]) != c[1] or c[1] == 0}
    ok = not bad and len(frozen) >= 50 and not changed and not short
    return ok, (f"lock lines that don't match {bad}; {len(frozen)} frozen records (want 50+), changed or missing {len(changed)} {changed[:3]}; "
                f"CSV rows read = non-blank lines: { {os.path.basename(f): (len(c[0]), c[1]) for f, c in counts.items()} } off {list(short)}")


def c2(cx, R, KEY):
    db, j = cx["db"] or {}, cx["j"] or {}
    won_db = {d["id"]: d for d in db.get("deals", []) if d.get("kind") == "won"}
    won_j = {w["id"]: w for w in j.get("won", [])}
    probs = []
    for slug, fee in KEY["won"].items():
        r = R["won"].get(slug, {})
        if r.get("fee") != fee:
            probs.append(f"recount {slug} {r.get('fee')} vs key {fee}")
        if won_db.get(slug, {}).get("monthly_fee_cents") != fee or won_j.get(slug, {}).get("monthly_fee_cents") != fee:
            probs.append(f"{slug}: db {won_db.get(slug, {}).get('monthly_fee_cents')} / crm.json {won_j.get(slug, {}).get('monthly_fee_cents')} vs {fee}")
        if won_db.get(slug, {}).get("owner_name") != r.get("name") or won_db.get(slug, {}).get("onboarding_status") != r.get("status"):
            probs.append(f"{slug}: name or onboarding status differs from its packet")
        if not (won_j.get(slug, {}).get("open_items") == r.get("open_items") == KEY["open_items"][slug]):
            probs.append(f"{slug}: open onboarding items crm.json {won_j.get(slug, {}).get('open_items')}, packet {r.get('open_items')}, key {KEY['open_items'][slug]}")
    eco = json.loads(read("money/out/economics.json"))["monthly_fees_all_rented"]
    tot = sum(KEY["won"].values())
    ok = len(won_db) == len(KEY["won"]) == len(won_j) and not probs and tot == KEY["won_monthly_total"] == eco == j.get("won_monthly_total")
    return ok, (f"won accounts db {len(won_db)} / crm.json {len(won_j)} / key {len(KEY['won'])}; monthly fees total key {tot}, economics {eco}, "
                f"crm.json {j.get('won_monthly_total')}; problems {probs[:4]}")


def c3(cx, R, KEY):
    db = cx["db"] or {}
    pro = {d["id"]: d for d in db.get("deals", []) if d.get("kind") == "prospect"}
    cols = [c for c in R["rules"]["export_columns"] if c != "version"]
    off = [k for k, v in R["deals"].items() if not pro.get(k) or any(str(pro[k].get(c) if pro[k].get(c) is not None else "") != str(v[c]) for c in cols)]
    ver = [k for k in R["versions"] if pro.get(k, {}).get("version") != R["versions"][k]]
    st = {}
    for v in pro.values():
        st[v["stage"]] = st.get(v["stage"], 0) + 1
    no_signal = [k for k, v in pro.items() if not v.get("signal")]
    lost_off = {k: pro.get(k, {}).get("loss_reason") for k in KEY["loss_reasons"] if pro.get(k, {}).get("loss_reason") != KEY["loss_reasons"][k]}
    no_reason = [k for k, v in pro.items() if v.get("stage") == "Lost" and not v.get("loss_reason")]
    no_signal += [f"loss reason off {lost_off}"] if lost_off else []
    no_signal += [f"lost with no reason {no_reason}"] if no_reason else []
    ok = len(pro) == KEY["prospects"] == len(R["deals"]) and not off and not ver and st == KEY["stages_final"] == R["stages"] and not no_signal
    return ok, (f"prospects db {len(pro)} / key {KEY['prospects']}; rows that differ from the recount {off[:4]}; versions off {ver}; stages db {st}, "
                f"key {KEY['stages_final']}, recount {R['stages']}; rows with no lead signal {no_signal}")


def c4(cx, R, KEY):
    j = cx["j"] or {}
    got = {d["id"]: d.get("flags", []) for d in j.get("deals", []) if d.get("flags")}
    ok = got == KEY["flags"] == R["flags"] and len(j.get("deals", [])) == KEY["prospects"]
    clean = KEY["prospects"] - len(KEY["flags"])
    return ok, f"flags in crm.json {got}; key {KEY['flags']}; recount {R['flags']}; {clean} rows should carry none"


def c5(cx, R, KEY):
    probs = []
    cols = R["rules"]["export_columns"]
    exp = cx["out"].get("pipeline-export.csv", "")
    rows = list(csv.DictReader(io.StringIO(exp)))
    lines = len([l for l in exp.splitlines()[1:] if l.strip()])
    src, _ = csv_rows("crm/inputs/prospects.csv")
    if not exp or list(rows[0].keys()) != cols:
        probs.append("export columns differ from the rules")
    if rows != [{c: r[c] for c in cols} for r in src]:
        probs.append("the export isn't the database as it stood at the export (the prospects as entered)")
    cur = list(csv.DictReader(io.StringIO(cx["out"].get("pipeline-current.csv", ""))))
    db = {d["id"]: d for d in (cx["db"] or {}).get("deals", []) if d.get("kind") == "prospect"}
    cur_off = [r["id"] for r in cur if any(str(db.get(r["id"], {}).get(c) if db.get(r["id"], {}).get(c) is not None else "") != r[c] for c in cols)]
    ok = not probs and len(rows) == lines == KEY["sync"]["export_rows"] == R["export_rows"] and len(cur) == KEY["prospects"] and not cur_off
    return ok, (f"export: {len(rows)} rows read, {lines} non-blank lines, key {KEY['sync']['export_rows']}; current sheet {len(cur)} rows, "
                f"differ from the database {cur_off}; {probs}")


def c6(cx, R, KEY):
    db, s = cx["db"] or {}, json.loads(cx["out"].get("sync-report.json", "{}") or "{}")
    k = KEY["sync"]
    deals = {d["id"]: d for d in db.get("deals", [])}
    probs = []
    if (s.get("applied"), s.get("held")) != (k["applied"], k["held"]) or (R["applied"], R["held"]) != (k["applied"], k["held"]):
        probs.append(f"applied/held report {s.get('applied')}/{s.get('held')}, recount {R['applied']}/{R['held']}, key {k['applied']}/{k['held']}")
    if deals.get("P09", {}).get("stage") != k["p09_stage_in_db"] or deals.get("P04", {}).get("stage") != k["p04_stage_in_db"] \
            or deals.get("P07", {}).get("next_step_date") != k["p07_next_step_date"]:
        probs.append("the database doesn't show the applied edits, or the held row was overwritten")
    con = db.get("conflicts", [])
    if sorted({c["deal_id"] for c in con}) != k["held"] or not all(c.get("sheet_value") != c.get("db_value") and c.get("decides") for c in con):
        probs.append(f"conflicts table {[(c.get('deal_id'), c.get('field')) for c in con]}")
    if len(db.get("activities", [])) != k["activities"] or R["activities"] != k["activities"]:
        probs.append(f"activities db {len(db.get('activities', []))}, recount {R['activities']}, key {k['activities']}")
    same = None
    if os.path.exists(p("crm/crm.py")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("crm/crm.py"), "--root", ROOT, "--out", tmp, "--no-log"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            if r.returncode != 0:
                probs.append("crm/crm.py --out failed: " + (r.stdout + r.stderr)[-160:])
            else:
                diff = [f for f in OUT_FILES if not os.path.exists(os.path.join(tmp, f)) or open(os.path.join(tmp, f), "rb").read() != open(p("crm/out/" + f), "rb").read()]
                dumps = []
                for base in (tmp, p("crm")):
                    c2_ = sqlite3.connect(os.path.join(base, "crm.db"))
                    dumps.append("\n".join(c2_.iterdump()))
                    c2_.close()
                same = not diff and dumps[0] == dumps[1]
                if not same:
                    probs.append(f"a fresh run differs from the shipped files: {diff or 'the database'}")
    else:
        probs.append("no crm/crm.py")
    ok = not probs and same
    return ok, (f"sync: applied {s.get('applied')}, held {s.get('held')}; P09 in the database {deals.get('P09', {}).get('stage')}; "
                f"conflicts {len(con)}; activities {len(db.get('activities', []))}; a fresh run into a temp folder equals the shipped database and "
                f"{len(OUT_FILES)} files {same}; {probs}")


def c7(cx, R, KEY):
    j = cx["j"] or {}
    fun = {f["id"]: [f.get("count"), f.get("fees"), f.get("weighted")] for f in j.get("funnel", [])}
    odds_ok = all(f.get("odds") == R["odds"].get(f["id"]) for f in j.get("funnel", []))
    t = j.get("totals", {})
    tk = (KEY["open_counted_rows"], KEY["open_counted_doors"], KEY["open_counted_fees"], KEY["weighted_total"], KEY["skipped_from_totals"])
    tj = (t.get("rows"), t.get("doors"), t.get("fees"), t.get("weighted"), t.get("skipped"))
    tr = (len(R["counted"]), R["doors"], R["open_fees"], R["weighted"], sorted(k for k, v in R["flags"].items() if set(v) & set(R["rules"]["pipeline_totals_skip"])))
    fc = {f["id"]: [f.get("count"), f.get("fees")] for f in j.get("forecast", [])}
    ok = fun == KEY["funnel_counted"] == R["funnel"] and odds_ok and tj == tk == tr and fc == KEY["forecast"] == R["forecast"]
    return ok, f"funnel crm.json {fun}; key {KEY['funnel_counted']}; recount {R['funnel']}; odds as the rules {odds_ok}; totals crm.json {tj}, key {tk}, recount {tr}; forecast crm.json {fc}, key {KEY['forecast']}, recount {R['forecast']}"


def c8(cx, R, KEY):
    h = cx["out"].get("hubspot-deals.csv", "")
    rows = list(csv.DictReader(io.StringIO(h)))
    hub = R["rules"]["hubspot"]
    probs = []
    if not rows or list(rows[0].keys()) != hub["columns"]:
        probs.append("columns differ from the rules")
    skipped = {k for k, v in R["flags"].items() if set(v) & set(hub["skip"])}
    names = " ".join(r.get("Deal Name", "") for r in rows)
    bad_skip = [k for k in skipped if R["deals"][k]["owner_name"] in names and R["deals"][k]["property"].split(" (")[0] in names
                and sum(1 for r in rows if R["deals"][k]["owner_name"] in r.get("Deal Name", "")) > (1 if k == "P15" else 0)]
    amts = []
    for k, v in R["deals"].items():
        if k in skipped:
            continue
        want = f"{R['fee'](v) * 12 / 100:.2f}"
        stage = hub["stage_names"].get(v["stage"], v["stage"])
        if not any(r.get("Amount") == want and r.get("Deal Stage") == stage and v["owner_name"] in r.get("Deal Name", "") for r in rows):
            amts.append(k)
    won_ok = all(any(w["name"] in r.get("Deal Name", "") and r.get("Deal Stage") == hub["stage_names"]["Won"] and r.get("Amount") == f"{w['fee'] * 12 / 100:.2f}"
                     for r in rows) for w in R["won"].values())
    ok = not probs and len(rows) == KEY["hubspot_rows"] == R["hub"] and not bad_skip and not amts and won_ok \
        and all(r.get("Pipeline") == hub["pipeline"] for r in rows) and len(hub["columns"]) == KEY["hubspot_columns"]         and all(r.get("Deal Owner") == R["rules"]["team"]["rep"] for r in rows)
    return ok, (f"{len(rows)} HubSpot rows (key {KEY['hubspot_rows']}, recount {R['hub']}); flagged rows exported anyway {bad_skip}; prospects with a "
                f"wrong amount or stage {amts}; won accounts right {won_ok}; {probs}")


def c9(cx, R, KEY):
    h, j = cx["html"], cx["j"] or {}
    sec = section(h, "pipeline")
    nav = bool(re.search(r'<button[^>]*data-for="pipeline"[^>]*>Pipeline</button>', h))
    tags = re.findall(r'<span[^>]*data-crm="([^"]+)"[^>]*>(.*?)</span>', sec, re.S)
    wrong = [(a, norm(re.sub(r"<[^>]+>", "", b))[:24]) for a, b in tags if not shown_ok(lookup(j, a), b)]
    paths = {a for a, _ in tags}
    must = ["totals.rows", "totals.fees", "totals.weighted", "won_monthly_total", "sync.applied", "sync.held"] + \
        [f"funnel.{s}.count" for s in KEY["funnel_counted"]] + [f"deals.{k}.flags" for k in KEY["flags"]] + [f"won.{w}.monthly_fee_cents" for w in KEY["won"]] +         [f"won.{w}.open_items" for w in KEY["won"]] + [f"forecast.{c_}.fees" for c_ in KEY["forecast"]] + [f"deals.{k}.loss_reason" for k in KEY["loss_reasons"]]
    absent = [m for m in must if m not in paths]
    vis = visible(sec)
    words = all(w in vis.lower() for w in ("sample records", "assumption", "held for a person"))
    links = re.findall(r'href="\.\./(crm/out/[^"]+)"', sec)
    dead = [l for l in links if not os.path.exists(p(l))]
    roles = re.search(r'data-role="Sales"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', section(h, "overview"), re.S)
    in_sales = bool(roles and 'href="#tab=pipeline"' in roles.group(1))
    banned = [m.group(0) for pat in BANNED for m in re.finditer(pat, vis, re.I)]
    dom = cx.get("dom", "")
    shown = (bool(re.search(r'<section data-tab="pipeline"[^>]*class="on"', dom)) and 'data-errors="0"' in dom) if dom else None
    ok = sec and nav and len(tags) >= 60 and not wrong and not absent and words and links and not dead and in_sales and not banned and shown is not False
    return ok, (f"tab {bool(sec)}, nav {nav}; {len(tags)} tagged values (want 60+), wrong {wrong[:4]}; must-show missing {absent[:5]}; says sample records / "
                f"assumption / held for a person {words}; {len(links)} file links, dead {dead}; under Sales in the role row {in_sales}; banned {banned}; "
                f"headless {'not run' if shown is None else ('shows the tab, 0 script errors' if shown else 'did NOT show the tab cleanly')}")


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


def c10(cx, R, KEY):
    ok_chain, n = chain_ok("audit/crm-log.csv", "audit/crm-log.chain.txt")
    rows = list(csv.reader(read("audit/crm-log.csv").splitlines()[1:])) if os.path.exists(p("audit/crm-log.csv")) else []
    claims = [r for r in rows if len(r) == 6 and re.search(r"\b(signed|sent|paid|emailed)\b", r[5], re.I) and not re.search(r"\bnot\b|\bnothing\b", r[5], re.I)]
    ok = ok_chain and n >= 1 and not claims
    return ok, f"crm log: {n} rows, chain verifies {ok_chain}; rows that say the AI signed, sent, emailed, or paid {len(claims)}"


CHECKS = [("C1 inputs locked; no earlier record changed; every CSV row read", c1), ("C2 won accounts = the owner packets and the 9% fee", c2),
          ("C3 prospects in the database = the inputs after the sync", c3), ("C4 data-quality flags by the written rules", c4),
          ("C5 the spreadsheet: export and current sheet = the database", c5), ("C6 two-way sync: 2 applied, 1 held for a person; rebuilds the same", c6),
          ("C7 funnel and weighted pipeline by the rules", c7), ("C8 HubSpot-ready export", c8), ("C9 the Pipeline tab shows crm.json exactly", c9),
          ("C10 crm log chained; no claims of sending or signing", c10)]


def dump(page, frag):
    b = next((x for x in BROWSERS if os.path.exists(x)), None)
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
            ok, counted = fn(cx, R, KEY)
        except Exception as e:  # a crash is a FAIL, never a pass
            ok, counted = False, f"crashed: {type(e).__name__}: {e}"
        out.append((bool(ok), name, counted))
        if not quiet:
            print(f"{'PASS' if ok else 'FAIL'} - {name}\n       counted: {counted}")
    return out


def selftest(cx, R, KEY):
    if cx["j"] is None or cx["db"] is None:
        print("FAIL - self-test needs the built files (crm/crm.db, crm/out/crm.json)")
        return 1

    def plant(desc, i, fn):
        c = copy.deepcopy(cx)
        fn(c)
        res = run_all(c, R, KEY, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {desc} -> {res[1].split(' ')[0]}")
        return not res[0]

    def won_fee(c):
        next(d for d in c["db"]["deals"] if d["id"] == "haddad")["monthly_fee_cents"] = 21000

    def prospect_stage(c):
        next(d for d in c["db"]["deals"] if d["id"] == "P09")["stage"] = "Lost"

    def drop_flag(c):
        next(d for d in c["j"]["deals"] if d["id"] == "P13")["flags"] = []

    def sheet_row(c):
        c["out"]["pipeline-export.csv"] = "\n".join(c["out"]["pipeline-export.csv"].splitlines()[:-1]) + "\n"

    def held_lost(c):
        c["out"]["sync-report.json"] = json.dumps({"applied": ["P04", "P07", "P09"], "held": []})

    def weighted(c):
        c["j"]["totals"]["weighted"] += 100

    def hub_row(c):
        c["out"]["hubspot-deals.csv"] += "Extra deal,Owner pipeline,New lead,1.00,\n"

    def page_val(c):
        c["html"] = re.sub(r'(data-crm="totals\.rows"[^>]*>)\d+', r"\g<1>99", c["html"], count=1)

    plans = [("a won account's fee changed in the database", 1, won_fee), ("the held row overwritten in the database", 2, prospect_stage),
             ("the duplicate's flag dropped", 3, drop_flag), ("a row missing from the exported sheet", 4, sheet_row),
             ("the clashing row reported as applied", 5, held_lost), ("the weighted pipeline off by $1", 6, weighted),
             ("an extra row in the HubSpot file", 7, hub_row), ("a pipeline count changed on the page", 8, page_val)]
    caught = sum(plant(d, i, f) for d, i, f in plans)
    global ROOT
    real, disk = ROOT, 0
    for desc, idx, rel, add in (("one prospect edited in the inputs", 0, "crm/inputs/prospects.csv", "P17,Extra,1 X St,Sarasota,Sarasota,House,1,1000,x,New lead,x,2026-11-11,x,2026-11-13,1\n"),
                                ("a row slipped into the crm log without its chain link", 9, "audit/crm-log.csv", "2026-12-01T00:00:00,someone,crm,edit,x,y\n")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for d in ("crm", "owners", "money", "company", "tests", "audit", "dashboard", "vendors"):
                shutil.copytree(os.path.join(real, d), os.path.join(tmp, d), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4"))
            with open(os.path.join(tmp, *rel.split("/")), "a", encoding="utf-8", newline="") as f:
                f.write(add)
            ROOT = tmp
            try:
                ok, _ = CHECKS[idx][1](load(), R, KEY)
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
    KEY = json.loads(read("tests/answer-key-4b.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, KEY)
    cx["dom"] = dump(p("dashboard/index.html"), "#tab=pipeline") if section(cx["html"], "pipeline") else ""
    res = run_all(cx, R, KEY)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
