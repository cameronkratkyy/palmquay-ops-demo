"""Check for the Who acts tab (12/16): who acts on each logged step, AI alone, a person approves, or AI only flags.

Written before tools/authority.py existed. The answer key below was counted by hand from the six logs and the rules on 2026-12-16;
every other number is recounted here from the raw files by this script's own code, never read from the tool's output and trusted.
The planted what-if runs in a throwaway copy (tempfile, removed on exit) and proves the shipped logs are left as they were.

Run: python -I -X utf8 tests/check_authority.py
"""
import csv, datetime, hashlib, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = lambda *a: os.path.join(ROOT, *a)

# ---- answer key, counted by hand before the build (2026-12-16) ----
KEY = {
    # 12/16, after blind review 34 (round 1): interview_kit_round moved from runs alone to flag only (it withholds protected-trait
    # note sentences for the HR Generalist, hr/CLAUDE.md sections 1 and 4), so 1 step and 2 runs moved; recounted by hand again.
    "steps": 27, "steps_by_level": {"RUNS_ALONE": 5, "PERSON_APPROVES": 18, "FLAG_ONLY": 4},
    "events": 76, "events_by_level": {"RUNS_ALONE": 26, "PERSON_APPROVES": 43, "FLAG_ONLY": 7},
    "straight_pct": 34, "log_mismatches": 0,
    "record_mismatches": {("gate", "G1"): "2026-11-06", ("signoff", "4"): "2026-11-09"},
    "days": ["2026-11-05", "2026-11-06", "2026-11-08", "2026-11-10", "2026-12-15"],
    "loosen_ready": 0, "planted": {"freight_credit", "screen", "owner_chase"},
}
BANNED = ["production", "secure", "enterprise-ready", "enterprise ready", "fake", "biggest", "largest"]

results = []
def rec(ok, name, detail):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + ": " + detail)

def jload(*a):
    with open(p(*a), encoding="utf-8") as f:
        return json.load(f)

def level_of(s):  # the written rule, recomputed here
    if s["cost"] == "a person or the law":
        return "FLAG_ONLY"
    if s["signer"] != "none" or s["undo"] == "no" or s["cost"] == "money":
        return "PERSON_APPROVES"
    return "RUNS_ALONE"

def acted(result, words, negs, carries):  # rule 4, this script's own reading: a "not" covers acted words and list joiners after it
    hits = []
    for clause in re.split(r"[;()]", result.lower()):
        toks = re.findall(r"[a-z\-]+", clause)
        i = 0
        while i < len(toks):
            if toks[i] in negs:
                i += 1
                while i < len(toks) and (toks[i] in words or toks[i] in carries):
                    i += 1
                continue
            if toks[i] in words:
                hits.append(toks[i])
            i += 1
    return hits

def read_rows(root, logs):
    rows, lines = [], 0
    for rel in logs:
        with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as f:
            text = f.read()
        lines += sum(1 for l in text.splitlines()[1:] if l.strip())
        for r in csv.DictReader(text.splitlines()):
            r["_log"] = rel.split("/")[-1]
            rows.append(r)
    return rows, lines

R = jload("company", "authority-rules.json") if os.path.exists(p("company", "authority-rules.json")) else None
steps = {s["id"]: s for s in (R or {}).get("steps", [])}
lv = {k: level_of(s) for k, s in steps.items()}
by = {L: sum(1 for v in lv.values() if v == L) for L in KEY["steps_by_level"]}
rec(R is not None and len(steps) == KEY["steps"] and by == KEY["steps_by_level"] and all(s.get("why") and s.get("who") for s in steps.values()),
    "A1 the rules: 27 steps, each with its 3 answers, who, and why; levels from the written rule",
    f"steps {len(steps)}, by level {by}, key {KEY['steps_by_level']}")

rows, lines = read_rows(ROOT, R["logs"]) if R else ([], 0)
unmapped = sorted({r["action"] for r in rows} - set(steps))
ev = {L: sum(1 for r in rows if lv.get(r["action"]) == L) for L in KEY["events_by_level"]}
rec(len(rows) == lines == KEY["events"] and not unmapped and ev == KEY["events_by_level"],
    "A2 every logged run maps to a step: rows read = non-blank lines",
    f"rows {len(rows)}, non-blank lines {lines}, unmapped {unmapped}, by level {ev}")

out_path = p("controls", "out", "authority.json")
A = jload("controls", "out", "authority.json") if os.path.exists(out_path) else {}
t = A.get("totals", {})
pct = round(100 * ev.get("RUNS_ALONE", 0) / max(len(rows), 1))
rec(t.get("events") == len(rows) and t.get("by_level") == ev and t.get("straight_pct") == pct == KEY["straight_pct"]
    and t.get("needs_person") == len(rows) - ev.get("RUNS_ALONE", 0),
    "A3 the tool's totals match this recount: events, by level, straight-through rate",
    f"tool {t}; recount events {len(rows)}, {ev}, straight {pct}%")

words, negs, carries = (set(R["acted_words"]), set(R["negators"]), set(R["negation_carries"])) if R else (set(), set(), set())
mine = [(r["action"], r["result"]) for r in rows if lv.get(r["action"]) != "RUNS_ALONE" and acted(r["result"], words, negs, carries)]
tool_lm = A.get("log_mismatches")
rec(tool_lm is not None and len(mine) == len(tool_lm) == KEY["log_mismatches"],
    "A4 rule 4 on the shipped logs: runs where the assistant acted on a step a person owns",
    f"this script {len(mine)} {mine[:3]}, tool {None if tool_lm is None else len(tool_lm)}, key {KEY['log_mismatches']}")

def next_bday(d):
    d = datetime.date.fromisoformat(d) + datetime.timedelta(days=1)
    while d.weekday() >= 5:
        d += datetime.timedelta(days=1)
    return d.isoformat()
pm = jload("projects", "unit-4b", "pm", "pm.json")
ops = jload("ops", "out", "ops.json")
mine_rm = {("gate", g["id"]): next_bday(g["date"]) for g in pm["gates"] if g["state"] == "PASSED_WITH_EXCEPTION"}
order = [s["id"] for s in ops["signoffs"]["steps"]]
cut = order.index(R["order_approval_step"]) if R else 0
for s in ops["signoffs"]["steps"][:cut]:
    if any(l["status"] == "BLANK" for l in s["lines"]):
        mine_rm[("signoff", s["id"])] = next_bday(pm["charter"]["order_approved"])
tool_rm = {(m["kind"], m["ref"]): m["due"] for m in A.get("record_mismatches", [])}
rec(mine_rm == tool_rm == KEY["record_mismatches"] and all(m.get("who") and m.get("next") for m in A.get("record_mismatches", [])),
    "A5 rule 5 on the records: work that went past a person's approval, each with a named person and a next-business-day due date",
    f"this script {mine_rm}, tool {tool_rm}")

days = sorted({r["timestamp"][:10] for r in rows})
hist = A.get("history", [])
run, ok_h = 0, len(hist) == len(days) == len(KEY["days"]) and days == KEY["days"]
for d, h in zip(days, hist):
    day = [r for r in rows if r["timestamp"][:10] == d]
    run += len(day)
    alone = sum(1 for r in rows if r["timestamp"][:10] <= d and lv.get(r["action"]) == "RUNS_ALONE")
    ok_h = ok_h and h["date"] == d and h["events"] == len(day) and h["running"] == run and h["running_straight_pct"] == round(100 * alone / run)
rec(ok_h and run == len(rows), "A6 history: the rate recomputed after each day's runs, every day kept",
    f"days {days}; tool {[(h['date'], h['events'], h['running'], h['running_straight_pct']) for h in hist]}")

per = {x["id"]: x for x in A.get("steps", [])}
ok_s = len(per) == len(steps)
for k, s in steps.items():
    n = sum(1 for r in rows if r["action"] == k)
    x = per.get(k, {})
    ok_s = ok_s and x.get("level") == lv[k] and x.get("runs") == n and x.get("runs") == x.get("held", 0) + x.get("mismatches", 0) \
        and x.get("loosen_ready") is (n >= R["loosen_after_runs"] and x.get("mismatches") == 0)
ready = sum(1 for x in per.values() if x.get("loosen_ready"))
rec(ok_s and ready == KEY["loosen_ready"], "A7 step by step: level, runs, held as its level says, mismatches, ready to loosen (30 runs, 0 mismatches)",
    f"steps in output {len(per)}, ready to loosen {ready}, most runs {max((x.get('runs', 0) for x in per.values()), default=0)}")

# A8: the planted what-if, in a throwaway copy
def digest(files):
    h = hashlib.sha256()
    for f in files:
        with open(p(*f.split("/")), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()
need = R["logs"] + ["company/authority-rules.json", "projects/unit-4b/pm/pm.json", "ops/out/ops.json"] if R else []
before = digest(need) if R else ""
caught, detail = set(), "not run"
if R and os.path.exists(p("tools", "authority.py")):
    with tempfile.TemporaryDirectory(prefix="authority-whatif-", ignore_cleanup_errors=True) as tmp:
        for f in need:
            os.makedirs(os.path.dirname(os.path.join(tmp, *f.split("/"))), exist_ok=True)
            shutil.copyfile(p(*f.split("/")), os.path.join(tmp, *f.split("/")))
        with open(os.path.join(tmp, "audit", "procurement-log.csv"), "a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(["2026-11-13T09:00:00", "procurement-assistant", "Gulfweave Furnishings", "freight_credit", "PLANTED what-if", "credit request sent to Gulfweave by the assistant"])
        with open(os.path.join(tmp, "audit", "controls-log.csv"), "a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(["2026-11-13T09:05:00", "onboarding-assistant", "Bayvane", "screen", "PLANTED what-if", "vendor approved by the assistant"])
        with open(os.path.join(tmp, "audit", "owners-log.csv"), "a", encoding="utf-8", newline="") as f:  # a "no" earlier must not hide a later act
            csv.writer(f).writerow(["2026-11-13T09:10:00", "owner-assistant", "O-01", "owner_chase", "PLANTED what-if", "no reply yet, follow-up sent by the assistant"])
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("tools", "authority.py"), "--root", tmp, "--out", os.path.join(tmp, "a.json")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            with open(os.path.join(tmp, "a.json"), encoding="utf-8") as f:
                w = json.load(f)
            caught = {m["step"] for m in w["log_mismatches"]}
            detail = f"copy: {len(w['log_mismatches'])} log mismatches {sorted(caught)}, events {w['totals']['events']}"
        else:
            detail = "tool failed on the copy: " + (r.stderr or r.stdout)[-300:]
after = digest(need) if R else "x"
wi = A.get("what_if", {})
rec(caught == KEY["planted"] and before == after and wi.get("caught") == len(KEY["planted"]) == wi.get("planted"),
    "A8 planted what-if: three rows where the assistant acted alone on a step a person owns are all caught; shipped files unchanged",
    f"{detail}; shipped files unchanged {before == after}; page what-if {wi.get('caught')} of {wi.get('planted')}")

# A9: the page shows it, every tagged value matches the output, it sits in a role lane
html = open(p("dashboard", "index.html"), encoding="utf-8").read()
m = re.search(r'<section[^>]*id="tab-authority".*?</section>', html, re.S)
sec = m.group(0) if m else ""
def get(path_):
    cur = A
    for part in path_.split("."):
        cur = cur[int(part)] if isinstance(cur, list) else cur.get(part) if isinstance(cur, dict) else None
        if cur is None:
            return None
    return cur
tags = re.findall(r'data-au="([^"]+)">([^<]*)<', sec)
bad = [(k, v) for k, v in tags if str(get(k)) != v.replace(",", "").replace("%", "")]
rows_on_page = len(re.findall(r'<tr data-step="', sec))
roles = re.search(r"<div class=\"roles\" data-roles>.*?<!-- /roles -->", html, re.S)
lane = bool(roles) and 'href="#tab=authority"' in roles.group(0)
rec(bool(sec) and len(tags) >= 20 and not bad and rows_on_page == len(steps) and bool(lane),
    "A9 the Who acts tab: every tagged value matches the output, one row per step, linked from a role lane",
    f"section found {bool(sec)}, tags {len(tags)}, mismatched {bad[:3]}, step rows {rows_on_page}, in a lane {bool(lane)}")

# A10: words
text = re.sub(r"<[^>]+>", " ", sec) + json.dumps(R or {}) + (open(p("tools", "authority.py"), encoding="utf-8").read() if os.path.exists(p("tools", "authority.py")) else "")
found = sorted({w for w in BANNED if re.search(r"\b" + re.escape(w) + r"\b", text, re.I)})
rec(bool(sec) and not found, "A10 no banned words in the tab, the rules, or the tool", f"found {found} in {len(text)} characters")

n = len(results)
print(f"RESULT: {sum(results)} of {n} checks PASS")
sys.exit(0 if all(results) else 1)
