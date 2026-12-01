"""Palmquay's owner pipeline (Phase 4b): a small CRM in SQLite, a spreadsheet that syncs both ways, and a HubSpot-ready export
(fictional company, sample records).

    python -I -X utf8 crm/crm.py                     build crm/crm.db and crm/out/ (5 files), add one row to audit/crm-log.csv
    python -I -X utf8 crm/crm.py --out DIR --no-log  write the database and the 5 files to DIR only (tests/check_phase4b.py C6)
Options: --root DIR (run on a copy)

One run plays the whole round: the database is built from crm/inputs/prospects.csv and the 8 owners Palmquay is onboarding (not all have signed)
(owners/, money/), the sheet is exported, the Owner Growth Lead logs a call in the database (crm/inputs/after-export.csv), and
the sheet comes back with a teammate's edits (crm/inputs/pipeline-edited.csv). A row the database changed since the export is held
for a person, never overwritten. The AI drafts and sorts; it emails, calls, and signs nothing. Outputs carry no build time, so the
same inputs give the same files byte for byte.
"""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sqlite3
import sys

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUSTOM = "--out" in sys.argv
OUT = sys.argv[sys.argv.index("--out") + 1] if CUSTOM else os.path.join(ROOT, "crm", "out")
DB = os.path.join(OUT, "crm.db") if CUSTOM else os.path.join(ROOT, "crm", "crm.db")
NO_LOG = "--no-log" in sys.argv
LOG, CHAIN = os.path.join(ROOT, "audit", "crm-log.csv"), os.path.join(ROOT, "audit", "crm-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"


def path(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(path(rel), encoding="utf-8").read()


def rows_of(rel):
    t = read(rel)
    rows = list(csv.DictReader(io.StringIO(t)))
    if len(rows) != len([l for l in t.splitlines()[1:] if l.strip()]):
        raise SystemExit(f"stop: {rel}: rows read differ from the non-blank lines")
    return rows


def norm_addr(s):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\(fictional\)", "", s, flags=re.I).lower()).strip()


def street(s):
    parts = [x.strip() for x in re.sub(r"\(fictional\)", "", s, flags=re.I).split(",")]
    first = next((x for x in parts if x[:1].isdigit()), parts[0])
    return re.sub(r"[^a-z0-9]+", " ", first.lower()).strip()


def to_csv(cols, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow(["" if r[c] is None else str(r[c]) for c in cols])
    return buf.getvalue()


rules = json.loads(read("crm/rules.json"))
FEE_PCT = json.loads(read("money/inputs/fee-schedule.json"))["management_fee_pct"]
ACC = json.loads(read("money/out/acceptance.json"))
STATUS = rules["status_date"]
COLS = rules["export_columns"]
ODDS = dict(rules["stages"])


def build():
    if os.path.exists(DB):
        os.remove(DB)
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript("""
        CREATE TABLE deals (id TEXT PRIMARY KEY, kind TEXT NOT NULL, owner_name TEXT, property TEXT, city TEXT, county TEXT, home_type TEXT,
            doors INTEGER, est_rent INTEGER, monthly_fee_cents INTEGER, signal TEXT, stage TEXT, rep TEXT, last_touch TEXT, next_step TEXT,
            next_step_date TEXT, loss_reason TEXT, version INTEGER NOT NULL, onboarding_status TEXT, open_items INTEGER);
        CREATE TABLE activities (n INTEGER PRIMARY KEY, at TEXT, deal_id TEXT REFERENCES deals(id), who TEXT, what TEXT, source TEXT);
        CREATE TABLE conflicts (deal_id TEXT REFERENCES deals(id), field TEXT, sheet_value TEXT, db_value TEXT, sheet_version INTEGER,
            db_version INTEGER, decides TEXT);
    """)
    # the 8 owners Palmquay is onboarding (not all have signed) (Phase 3g packets, Phase 3h rents)
    for slug in sorted(os.listdir(path("owners"))):
        f = path(f"owners/{slug}/intake.json")
        if not os.path.isfile(f):
            continue
        d = json.load(open(f, encoding="utf-8"))
        city = d["property"].split(",")[-2].strip() if d["property"].count(",") >= 2 else ""
        con.execute("INSERT INTO deals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (slug, "won", d["name"], d["property"], city, d["county"], d["property_type"], 1, ACC[slug]["proposed"] // 100,
                     ACC[slug]["proposed"] * FEE_PCT // 100, "Owner packet received (New owners tab)", "Won", rules["team"]["rep"], d["date"], "", "", "", 1,
                     d["status"], len(d["issues"])))
    for r in rows_of("crm/inputs/prospects.csv"):
        con.execute("INSERT INTO deals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["id"], "prospect", r["owner_name"], r["property"], r["city"], r["county"], r["home_type"], int(r["doors"]),
                     int(r["est_rent"]), int(r["est_rent"]) * int(r["doors"]) * FEE_PCT, r["signal"], r["stage"], r["rep"], r["last_touch"],
                     r["next_step"], r["next_step_date"], r["loss_reason"], int(r["version"]), None, None))
    con.commit()
    return con


def prospects(con):
    con.row_factory = sqlite3.Row
    out = [dict(r) for r in con.execute("SELECT * FROM deals WHERE kind='prospect' ORDER BY id")]
    con.row_factory = None
    return out


def sync(con):
    exported = {r["id"]: r for r in prospects(con)}
    export_csv = to_csv(COLS, exported.values())
    n = 0
    # 1. after the export, the Owner Growth Lead logs a call in the database
    groups = {}
    for a in rows_of("crm/inputs/after-export.csv"):
        groups.setdefault((a["when"], a["id"], a["who"], a["what"]), []).append(a)
    for (when, did, who, what), changes in groups.items():
        for a in changes:
            con.execute(f"UPDATE deals SET {a['field']}=? WHERE id=?", (a["new_value"], did))
        con.execute("UPDATE deals SET version=version+1 WHERE id=?", (did,))
        n += 1
        con.execute("INSERT INTO activities VALUES (?,?,?,?,?,?)", (n, when, did, who, what, "database"))
    # 2. the sheet comes back with a teammate's edits
    applied, held = [], []
    for r in rows_of("crm/inputs/pipeline-edited.csv"):
        base = exported[r["id"]]
        changed = [f for f in rules["editable_in_sheet"] if r[f] != ("" if base[f] is None else str(base[f]))]
        if not changed:
            continue
        cur = dict(zip([c[0] for c in con.execute("SELECT * FROM deals LIMIT 0").description], con.execute("SELECT * FROM deals WHERE id=?", (r["id"],)).fetchone()))
        if int(r["version"]) == cur["version"]:
            for f in changed:
                con.execute(f"UPDATE deals SET {f}=? WHERE id=?", (r[f], r["id"]))
            con.execute("UPDATE deals SET version=version+1 WHERE id=?", (r["id"],))
            n += 1
            con.execute("INSERT INTO activities VALUES (?,?,?,?,?,?)",
                        (n, STATUS, r["id"], rules["team"]["sheet_editor"], "Edited in the sheet: " + ", ".join(changed), "sheet"))
            applied.append(r["id"])
        else:
            for f in changed:
                if r[f] != ("" if cur[f] is None else str(cur[f])):
                    con.execute("INSERT INTO conflicts VALUES (?,?,?,?,?,?,?)",
                                (r["id"], f, r[f], cur[f], int(r["version"]), cur["version"], rules["team"]["conflicts_decided_by"]))
            held.append(r["id"])
    con.commit()
    return export_csv, applied, held, n


def flags_for(deals, won):
    won_streets = {street(w["property"]) for w in won}
    seen, out = {}, {}
    for d in deals:
        if d["stage"] in ("Won", "Lost"):
            continue
        f = []
        a = norm_addr(d["property"])
        if a in seen:
            f.append("DUPLICATE")
        else:
            seen[a] = d["id"]
        if street(d["property"]) in won_streets:
            f.append("ALREADY_CLIENT")
        if not d["next_step"] or not d["next_step_date"]:
            f.append("NO_NEXT_STEP")
        if d["next_step_date"] and d["next_step_date"] < STATUS:
            f.append("PAST_DUE")
        if (dt.date.fromisoformat(STATUS) - dt.date.fromisoformat(d["last_touch"])).days > rules["stale_days"]:
            f.append("STALE")
        if f:
            out[d["id"]] = f
    return out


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
        raise SystemExit("stop: the crm log's hash chain doesn't verify; not appending")
    if not os.path.exists(LOG):
        with open(LOG, "w", encoding="utf-8", newline="") as f:
            f.write(HEADER + "\n")
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), "crm-assistant", "owner-pipeline", "crm_round", detail, result])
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
    con = build()
    export_csv, applied, held, n_act = sync(con)
    con.row_factory = sqlite3.Row
    won = [dict(r) for r in con.execute("SELECT * FROM deals WHERE kind='won' ORDER BY id")]
    conflicts = [dict(r) for r in con.execute("SELECT * FROM conflicts ORDER BY deal_id, field")]
    con.row_factory = None
    deals = prospects(con)
    flags = flags_for(deals, won)
    skip = set(rules["pipeline_totals_skip"])
    counted = [d for d in deals if d["stage"] not in ("Won", "Lost") and not set(flags.get(d["id"], [])) & skip]
    funnel = []
    for stage, odds in rules["stages"]:
        if stage in ("Won", "Lost"):
            continue
        ds = [d for d in counted if d["stage"] == stage]
        fees = sum(d["monthly_fee_cents"] for d in ds)
        funnel.append({"id": stage, "count": len(ds), "fees": fees, "odds": odds, "weighted": (fees * odds + 50) // 100})
    totals = {"rows": len(counted), "doors": sum(d["doors"] for d in counted), "fees": sum(d["monthly_fee_cents"] for d in counted),
              "weighted": sum(f["weighted"] for f in funnel), "skipped": sorted(k for k, v in flags.items() if set(v) & skip)}
    hub = rules["hubspot"]
    hrows = []
    for d in deals:
        if set(flags.get(d["id"], [])) & set(hub["skip"]):
            continue
        hrows.append([f"{d['owner_name']} - {d['property'].replace(' (fictional)', '')}", hub["pipeline"], hub["stage_names"].get(d["stage"], d["stage"]),
                      f"{d['monthly_fee_cents'] * 12 / 100:.2f}", "", d["rep"]])
    for w in won:
        hrows.append([f"{w['owner_name']} - {w['property'].split(',')[0] if not w['property'].startswith('Unit') else ', '.join(x.strip() for x in w['property'].split(',')[:2])}",
                      hub["pipeline"], hub["stage_names"]["Won"], f"{w['monthly_fee_cents'] * 12 / 100:.2f}", "", w["rep"]])
    buf = io.StringIO()
    wr = csv.writer(buf, lineterminator="\n")
    wr.writerow(hub["columns"])
    wr.writerows(hrows)
    sync_report = {"status_date": STATUS, "export_rows": len(export_csv.splitlines()) - 1, "applied": applied, "held": held, "activities": n_act,
                   "conflicts": conflicts, "rule": rules["sync_rule"], "sheet_editor": rules["team"]["sheet_editor"], "decides": rules["team"]["conflicts_decided_by"]}
    with open(os.path.join(OUT, "pipeline-export.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(export_csv)
    with open(os.path.join(OUT, "pipeline-current.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(to_csv(COLS, deals))
    with open(os.path.join(OUT, "hubspot-deals.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())
    with open(os.path.join(OUT, "sync-report.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(sync_report, indent=1, ensure_ascii=False) + "\n")
    lost = [d for d in deals if d["stage"] == "Lost"]
    forecast = [{"id": cat, "count": len([d for d in counted if d["stage"] in sts]), "fees": sum(d["monthly_fee_cents"] for d in counted if d["stage"] in sts),
                 "stages": sts} for cat, sts in rules["forecast_categories"]]
    con.row_factory = sqlite3.Row
    activities = [dict(r) for r in con.execute("SELECT * FROM activities ORDER BY n")]
    con.row_factory = None
    summary = {"status_date": STATUS, "team": rules["team"], "stage_odds_note": rules["stage_odds_note"],
               "won": [{"id": w["id"], "name": w["owner_name"], "property": w["property"], "county": w["county"], "home_type": w["home_type"],
                        "rent_cents": ACC[w["id"]]["proposed"], "monthly_fee_cents": w["monthly_fee_cents"], "onboarding_status": w["onboarding_status"],
                        "acceptance": ACC[w["id"]]["suggest"], "open_items": w["open_items"]} for w in won],
               "won_monthly_total": sum(w["monthly_fee_cents"] for w in won),
               "deals": [{**{k: d[k] for k in COLS}, "monthly_fee_cents": d["monthly_fee_cents"], "flags": flags.get(d["id"], [])} for d in deals],
               "funnel": funnel, "lost": {"count": len(lost), "fees": sum(d["monthly_fee_cents"] for d in lost)}, "totals": totals,
               "sync": {k: sync_report[k] for k in ("export_rows", "applied", "held", "activities")}, "conflicts": conflicts,
               "hubspot_rows": len(hrows), "hygiene": rules["hygiene"], "forecast": forecast, "activities": activities,
               "notes": {k: rules[k] for k in ("qualified_note", "stale_note", "forecast_note")} | {"term_note": rules["hubspot"]["term_note"]}}
    with open(os.path.join(OUT, "crm.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    con.close()
    msg = (f"{len(won)} owners in onboarding, {len(deals)} prospects, {len(flags)} flagged, sheet {sync_report['export_rows']} rows out, "
           f"{len(applied)} edits applied, {len(held)} held for a person, {len(hrows)} HubSpot rows")
    if not NO_LOG:
        print(f"log row {log(f'crm/crm.db; crm/out/ (5 files); {msg}', 'SORTED for people; nothing emailed, called, or signed')}")
    print(f"wrote {DB} and 5 files to {OUT}: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
