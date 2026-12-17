"""Who acts on each step: AI alone, a person approves, or AI only flags (12/16).

Reads company/authority-rules.json, the six step logs in audit/, the project's phase gates (projects/unit-4b/pm/pm.json),
and the Sign-offs lines (ops/out/ops.json). Writes controls/out/authority.json, which the dashboard's Who acts tab reads.
No AI model runs here: every level, count, rate, and date comes from the written rules.

Run: python -I -X utf8 tools/authority.py [--root DIR] [--out FILE]
"""
import argparse, csv, datetime, io, json, os, re, sys

LEVELS = ("RUNS_ALONE", "PERSON_APPROVES", "FLAG_ONLY")
# The planted what-if the page shows: the assistant acting alone on two steps a person owns. Never written to a log.
PLANTED = [
    {"log": "procurement-log.csv", "timestamp": "2026-11-13T09:00:00", "actor": "procurement-assistant", "action": "freight_credit",
     "result": "credit request sent to Gulfweave by the assistant", "what": "the assistant sent the shipping-credit request itself"},
    {"log": "controls-log.csv", "timestamp": "2026-11-13T09:05:00", "actor": "onboarding-assistant", "action": "screen",
     "result": "vendor approved by the assistant", "what": "the assistant approved a contractor its screen should only flag for Legal"},
    {"log": "owners-log.csv", "timestamp": "2026-11-13T09:10:00", "actor": "owner-assistant", "action": "owner_chase",
     "result": "no reply yet, follow-up sent by the assistant", "what": "the assistant sent an owner follow-up itself, in a result that also says no"},
]


def level(step):
    """Rules 1-3, in order."""
    if step["cost"] == "a person or the law":
        return "FLAG_ONLY", 1
    if step["signer"] != "none" or step["undo"] == "no" or step["cost"] == "money":
        return "PERSON_APPROVES", 2
    return "RUNS_ALONE", 3


def acted_words(result, words, negators, carries):
    """Rule 4: words saying the assistant acted. A not / nothing / never / no covers the acted words right after it and the rest of
    the same list ("nothing sent, scheduled, or signed"); any other word ends it, so "no changes, vendor approved" still counts."""
    found = []
    for clause in re.split(r"[;()]", result.lower()):
        negated = False
        for t in re.findall(r"[a-z\-]+", clause):
            if t in negators:
                negated = True
            elif t in words:
                if not negated:
                    found.append(t)
            elif t not in carries:
                negated = False
    return found


def next_business_day(day):
    d = datetime.date.fromisoformat(day) + datetime.timedelta(days=1)
    while d.weekday() >= 5:
        d += datetime.timedelta(days=1)
    return d.isoformat()


def load_rows(root, logs):
    rows = []
    for rel in logs:
        with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as f:
            text = f.read()
        nonblank = sum(1 for line in text.splitlines()[1:] if line.strip())
        got = list(csv.DictReader(io.StringIO(text)))
        if len(got) != nonblank:
            raise SystemExit(f"authority: {rel} read {len(got)} rows but has {nonblank} non-blank lines")
        for r in got:
            rows.append({"log": rel.split("/")[-1], "timestamp": r["timestamp"], "actor": r["actor"], "action": r["action"], "result": r["result"]})
    return rows


def analyze(rows, R, pm, ops):
    steps = {s["id"]: s for s in R["steps"]}
    missing = sorted({r["action"] for r in rows} - set(steps))
    if missing:
        raise SystemExit(f"authority: logged steps with no rule: {missing}")
    lv = {k: level(s) for k, s in steps.items()}
    words, negs, carries = set(R["acted_words"]), set(R["negators"]), set(R["negation_carries"])

    log_mm = []
    for r in rows:
        L = lv[r["action"]][0]
        hits = acted_words(r["result"], words, negs, carries) if L != "RUNS_ALONE" else []
        r["level"] = L
        r["mismatch"] = bool(hits)
        if hits:
            s = steps[r["action"]]
            log_mm.append({"step": r["action"], "date": r["timestamp"][:10], "log": r["log"], "level": L, "words": hits, "result": r["result"],
                           "who": s["who"], "due": next_business_day(r["timestamp"][:10]),
                           "next": f"{s['who']} reviews what the assistant did; until then the step stays at its level (rule 6)"})

    rec_mm = []
    for g in pm["gates"]:
        if g["state"] == "PASSED_WITH_EXCEPTION":
            rec_mm.append({"kind": "gate", "ref": g["id"], "date": g["date"], "who": g["signs"], "record": "projects/unit-4b/pm/pm.json",
                           "what": f"Gate {g['id']} ({g['plain']}) was passed with a required sign-off missing", "note": g["note"],
                           "due": next_business_day(g["date"]), "next": f"{g['signs']} signs the missing item or records why the work went ahead"})
    order = [s["id"] for s in ops["signoffs"]["steps"]]
    cut = order.index(R["order_approval_step"])
    approved = pm["charter"]["order_approved"]
    for s in ops["signoffs"]["steps"][:cut]:
        blank = [l for l in s["lines"] if l["status"] == "BLANK"]
        if blank:
            rec_mm.append({"kind": "signoff", "ref": s["id"], "date": approved, "who": s["who"], "record": blank[0]["file"],
                           "what": f"Sign-offs step {s['id']} ({s['step']}) still has a blank approval line, and the order was approved on {approved}",
                           "note": blank[0]["text"], "due": next_business_day(approved),
                           "next": f"The {s['who']} signs the line or records why the order went ahead without it"})

    n = len(rows)
    by = {L: sum(1 for r in rows if r["level"] == L) for L in LEVELS}
    totals = {"events": n, "by_level": by, "straight": by["RUNS_ALONE"], "needs_person": n - by["RUNS_ALONE"],
              "straight_pct": round(100 * by["RUNS_ALONE"] / n) if n else 0,
              "log_mismatches": len(log_mm), "record_mismatches": len(rec_mm),
              "steps": len(steps), "steps_by_level": {L: sum(1 for v in lv.values() if v[0] == L) for L in LEVELS}}

    history, run, alone, mm = [], 0, 0, 0
    for d in sorted({r["timestamp"][:10] for r in rows}):
        day = [r for r in rows if r["timestamp"][:10] == d]
        run += len(day)
        alone += sum(1 for r in day if r["level"] == "RUNS_ALONE")
        mm += sum(1 for r in day if r["mismatch"])
        history.append({"date": d, "events": len(day), "alone": sum(1 for r in day if r["level"] == "RUNS_ALONE"),
                        "person": sum(1 for r in day if r["level"] != "RUNS_ALONE"), "running": run,
                        "running_straight_pct": round(100 * alone / run), "running_log_mismatches": mm})

    per = []
    for s in R["steps"]:
        mine = [r for r in rows if r["action"] == s["id"]]
        L, n_rule = lv[s["id"]]
        mmc = sum(1 for r in mine if r["mismatch"])
        areas = sorted({R["areas"][r["log"]] for r in mine})
        first = min((r["timestamp"][:10] for r in mine), default="")
        last = max((r["timestamp"][:10] for r in mine), default="")
        ready = len(mine) >= R["loosen_after_runs"] and mmc == 0
        per.append({"id": s["id"], "step": s["step"], "area": ", ".join(areas), "who": s["who"], "undo": s["undo"], "signer": s["signer"],
                    "cost": s["cost"], "why": s["why"], "level": L, "rule": n_rule, "runs": len(mine), "held": len(mine) - mmc,
                    "mismatches": mmc, "first": first, "last": last, "loosen_ready": ready,
                    "loosen_left": max(R["loosen_after_runs"] - len(mine), 0)})

    areas = []
    for a in sorted(set(R["areas"].values())):
        ar = [r for r in rows if R["areas"][r["log"]] == a]
        al = sum(1 for r in ar if r["level"] == "RUNS_ALONE")
        areas.append({"area": a, "events": len(ar), "alone": al, "person": len(ar) - al, "straight_pct": round(100 * al / len(ar)) if ar else 0})
    return {"totals": totals, "history": history, "steps": per, "areas": areas, "log_mismatches": log_mm, "record_mismatches": rec_mm}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    root = a.root
    rd = lambda *x: json.load(open(os.path.join(root, *x), encoding="utf-8"))
    R = rd("company", "authority-rules.json")
    pm, ops = rd("projects", "unit-4b", "pm", "pm.json"), rd("ops", "out", "ops.json")
    rows = load_rows(root, R["logs"])
    out = analyze([dict(r) for r in rows], R, pm, ops)
    # the what-if: the same rule on a copy of the rows with the two planted runs added, in memory only
    plant = [dict(r) for r in rows] + [{k: p[k] for k in ("log", "timestamp", "actor", "action", "result")} for p in PLANTED]
    w = analyze(plant, R, pm, ops)
    got = {m["step"] for m in w["log_mismatches"]} - {m["step"] for m in out["log_mismatches"]}
    out["what_if"] = {"planted": len(PLANTED), "caught": sum(1 for p in PLANTED if p["action"] in got),
                      "rows": [{"step": p["action"], "result": p["result"], "what": p["what"], "caught": p["action"] in got} for p in PLANTED],
                      "events_with_planted": w["totals"]["events"], "log_mismatches_with_planted": w["totals"]["log_mismatches"]}
    out["rules"] = {"questions": R["questions"], "rule": R["rule"], "mismatch_rules": R["mismatch_rules"], "loosen_rule": R["loosen_rule"], "levels": R["levels"]}
    dest = a.out or os.path.join(root, "controls", "out", "authority.json")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    t = out["totals"]
    print(f"authority: {t['events']} runs read from {len(R['logs'])} logs; {t['straight']} ran alone ({t['straight_pct']}%), "
          f"{t['needs_person']} needed a person; mismatches {t['log_mismatches']} in the logs, {t['record_mismatches']} in the records; "
          f"what-if {out['what_if']['caught']} of {out['what_if']['planted']} caught -> {dest}")


if __name__ == "__main__":
    main()
