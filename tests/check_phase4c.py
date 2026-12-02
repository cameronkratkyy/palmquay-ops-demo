"""Phase 4c acceptance check: the owner calls (every call card, filled for each lead; one practice call) and the dashboard's Calls tab
(fictional company, sample records).

Written 12/1/2026 before crm/calls/calls.py existed, so its first run fails. It never imports calls.py or dashboard/build.py: it parses
the call cards itself, fills them for each lead by the written rules, renders the practice call its own way, and compares that with
the hand-written answer key (tests/answer-key-4c.json, hash-locked) and with what crm/calls/out/calls.json and the page show.

    python -I -X utf8 tests/check_phase4c.py              K1-K9, prints what it counted, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4c.py --selftest   plants one break per check; each must FAIL
Options: --root DIR (check a copy) · --copy (accepted for symmetry with the other checks)

The contract: crm/calls/out/calls.json holds "cards" (id, title, group, text, parts), "leads" (id, fills), "practice" (lead, turns with
who and text, outcome, cards_used), "touch_plan". section[data-tab="calls"] has one [data-card] per card with its words in a
data-src span, one [data-turn] per practice-call turn, a [data-touch] row per touch step, and a #calls-filled pane the page fills for the
lead named in the address (#tab=calls&lead=P01).
"""
import copy
import calendar
import csv
import datetime as dt
import hashlib
import json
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
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bguarantee\w*", r"\bseamless(?:ly)?\b", r"\brobust\b", r"\bleverag\w*", r"\bdelve\b", "\u2014"]


def p(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def norm(t):
    return re.sub(r"\s+", " ", t.replace("\u2019", "'")).strip()


def parse_cards(text):
    cards, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"^\[([^\].]+)\.\s*([^\]]+)\]\s*(.*)$", line)
        if m:
            cur = m.group(1).strip()
            cards[cur] = {"title": m.group(2).strip(), "lines": [m.group(3).strip()] if m.group(3).strip() else []}
        elif cur and line.startswith("- "):
            cards[cur]["lines"].append(line[2:].strip())
        elif cur and (line.startswith("#") or not line.strip()):
            cur = None if line.startswith("#") else cur
    return cards


def part_text(card, name):
    for l in card["lines"]:
        if re.match(r"^" + re.escape(name) + r"\b", l):
            m = re.search(r'"([^"]+)"', l)
            return m.group(1) if m else None
    return None


def fill(text, fills):
    for k_, v in sorted(fills.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(k_, v)
    return text


def street_of(prop):
    parts = [x.strip() for x in re.sub(r"\(fictional\)", "", prop).split(",")]
    s = next((x for x in parts if re.match(r"^\d", x)), parts[0])
    return re.sub(r"^\d+\s+", "", s).strip()


def recount():
    rules = json.loads(read("crm/calls/rules.json"))
    cards = parse_cards(read("crm/calls/call-script.md"))
    crm = json.loads(read("crm/out/crm.json"))
    leads = {}
    for d in crm["deals"]:
        if d["stage"] == "Lost" or set(d.get("flags", [])) & set(rules["skip_flags"]):
            continue
        st = street_of(d["property"])
        sig = src = None
        for pat, tpl, stpl in rules["signal_lines"]:
            m = re.search(pat, d["signal"])
            if m:
                s = tpl.replace("{street}", st)
                if "{month}" in s:
                    s = s.replace("{month}", calendar.month_name[int(m.group(1))])
                if "{1}" in s:
                    s = s.replace("{1}", m.group(1))
                sig = s
                src = stpl.replace("{1}", m.group(1)) if "{1}" in stpl else stpl
                break
        f = {"[name]": d["owner_name"].split()[0], "[street]": st, "[area]": d["city"], "[their signal]": sig, "[their source]": src}
        f["[home]"] = "the home on " + st
        leads[d["id"]] = f
    pc = json.loads(read("crm/calls/practice-call.json"))
    lf = dict(leads[pc["lead"]])
    lf.update(pc["fills"])
    turns = []
    for t in pc["turns"]:
        if t["who"] == "owner":
            turns.append({"who": "owner", "text": t["says"]})
        elif "adlib" in t:
            turns.append({"who": "rep", "card": None, "text": t["adlib"]})
        elif "parts" in t:
            turns.append({"who": "rep", "card": t["card"], "text": " ".join(fill(part_text(cards[t["card"]], x), lf) for x in t["parts"])})
        else:
            turns.append({"who": "rep", "card": t["card"], "text": fill(cards[t["card"]]["lines"][0], lf)})
    return {"rules": rules, "cards": cards, "leads": leads, "turns": turns, "practice": pc, "crm": crm}


def load():
    cx = {"j": None, "html": "", "dom": ""}
    if os.path.exists(p("crm/calls/out/calls.json")):
        cx["j"] = json.loads(read("crm/calls/out/calls.json"))
    if os.path.exists(p("dashboard/index.html")):
        cx["html"] = read("dashboard/index.html")
    return cx


def section(h, tab):
    m = re.search(rf'<section data-tab="{tab}"[^>]*>(.*?)</section>', h, re.S)
    return m.group(1) if m else ""


def visible(fr):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fr, flags=re.S)
    return norm(re.sub(r"<[^>]+>", " ", t).replace("&amp;", "&").replace("&#x27;", "'").replace("&quot;", '"'))


def k1(cx, R, KEY):
    lock = read("tests/LOCK.txt")
    bad = []
    for name, rel in (("answer-key-4c.json", "tests/answer-key-4c.json"), ("crm/calls/rules.json", "crm/calls/rules.json"), ("tests/frozen-4c.txt", "tests/frozen-4c.txt")):
        hs = re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(name)}\s", lock, re.M)
        if not hs or hs[-1] != sha(rel):
            bad.append(name)
    frozen = [l.split(None, 1) for l in read("tests/frozen-4c.txt").splitlines() if l and not l.startswith("#")]
    changed = [f for h, f in frozen if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    ok = not bad and len(frozen) == 4 and not changed
    return ok, f"lock lines that don't match {bad}; {len(frozen)} frozen inputs (want 4), changed or missing {changed}"


def k2(cx, R, KEY):
    j = cx["j"] or {}
    groups = R["rules"]["groups"]
    in_groups = [c for _, cs in groups for c in cs]
    dup = sorted({c for c in in_groups if in_groups.count(c) > 1})
    missing = sorted(set(R["cards"]) - set(in_groups))
    extra = sorted(set(in_groups) - set(R["cards"]))
    sizes = {g: len(cs) for g, cs in groups}
    got = {c["id"]: c for c in j.get("cards", [])}
    off = [c for c, v in R["cards"].items() if not got.get(c) or got[c].get("title") != v["title"] or norm(got[c].get("text", "")) != norm(" ".join(v["lines"]))]
    ok = len(R["cards"]) == KEY["cards"] == len(got) and not dup and not missing and not extra and sizes == KEY["groups"] and not off
    return ok, (f"{len(R['cards'])} cards in the file (key {KEY['cards']}), {len(got)} in calls.json; groups {sizes} (key {KEY['groups']}); "
                f"in two groups {dup}; in no group {missing}; grouped but no card {extra}; calls.json cards that differ from the file {off[:4]}")


def k3(cx, R, KEY):
    j = cx["j"] or {}
    got = {l["id"]: l["fills"] for l in j.get("leads", [])}
    off_key = [k for k, v in KEY["fills"].items() if any(R["leads"].get(k, {}).get(f) != x for f, x in v.items())]
    off_out = [k for k, v in R["leads"].items() if got.get(k) != v]
    empty = [k for k, v in R["leads"].items() if not all(v.values())]
    ok = len(R["leads"]) == KEY["fill_leads"] == len(got) and not off_key and not off_out and not empty
    return ok, (f"{len(R['leads'])} open leads filled (key {KEY['fill_leads']}), {len(got)} in calls.json; recount vs key off {off_key}; "
                f"calls.json vs recount off {off_out[:4]}; leads with an empty fill {empty}")


def k4(cx, R, KEY):
    j = cx["j"] or {}
    pr = j.get("practice", {})
    turns = pr.get("turns", [])
    probs = []
    if [(t.get("who"), norm(t.get("text", ""))) for t in turns] != [(t["who"], norm(t["text"])) for t in R["turns"]]:
        probs.append("turns differ from the recount")
    rep = [t for t in R["turns"] if t["who"] == "rep"]
    left = [t["card"] for t in rep if "[" in t["text"]]
    adl = [i for i, t in enumerate(rep) if t["card"] is None]
    if adl != [len(rep) - 1]:
        probs.append(f"ad-libs at {adl} (one, the last line)")
    order = [t["card"] for t in rep]
    if order[0] not in ("Pk", "G"):
        probs.append("doesn't start with Pk or G")
    op = next((i for i, c in enumerate(order) if c in ("0e", "0ne")), None)
    if op is None or order.index("0s") < op:
        probs.append("0s before the opener")
    if order.index("8") > order.index("Wh") or order.index("Wh") > adl[-1]:
        probs.append("8, Wh, goodbye out of order")
    used = [c for c in order if c]
    k = KEY["practice"]
    o = R["practice"]["outcome"]
    lead = next(d for d in R["crm"]["deals"] if d["id"] == R["practice"]["lead"])
    wd = dt.date.fromisoformat(o["next_step_date"]).strftime("%A")
    stages = [s for s, _ in json.loads(read("crm/rules.json"))["stages"]]
    day_said = R["practice"]["fills"].get("[day 2]", "")
    if not (o["stage_from"] == lead["stage"] == k["stage_from"] and o["stage_to"] == k["stage_to"] and o["stage_to"] in stages
            and o["next_step_date"] == k["date"] and wd == k["weekday"] and wd in day_said and str(int(o["next_step_date"][-2:])) in day_said
            and o["next_step_date"] > R["crm"]["status_date"] and o.get("logged") is False):
        probs.append(f"outcome {o} vs lead stage {lead['stage']}, weekday {wd}, said '{day_said}'")
    qs = sum(t["text"].count("?") for t in rep)
    rw = sum(len(t["text"].split()) for t in rep)
    ow = sum(len(t["text"].split()) for t in R["turns"] if t["who"] == "owner")
    talk = pr.get("talk", {})
    if (talk.get("questions"), talk.get("rep_words"), talk.get("owner_words")) != (qs, rw, ow) or qs != k["questions"]:
        probs.append(f"talk counts calls.json {talk} vs recount questions {qs} (key {k['questions']}), rep words {rw}, owner words {ow}")
    disp = R["practice"].get("disposition")
    if disp != k["disposition"] or disp not in R["rules"]["dispositions"] or pr.get("disposition") != disp:
        probs.append(f"disposition {disp} / {pr.get('disposition')} not in the rules' outcomes")
    ok = (not probs and not left and used == k["cards_used"] and len(rep) == k["rep_turns"] and len(R["turns"]) - len(rep) == k["owner_turns"]
          and len(adl) == k["adlibs"] and pr.get("outcome") == o)
    return ok, (f"{len(rep)} rep lines (key {k['rep_turns']}), {len(R['turns']) - len(rep)} owner lines (key {k['owner_turns']}); cards used {used}; "
                f"brackets left {left}; {probs}")


def k5(cx, R, KEY):
    allowed = set(R["rules"]["names_ok"]) | {"Tampa", "AC", "I", "OK"}
    for d in R["crm"]["deals"]:
        for f in ("owner_name", "property", "city", "signal"):
            allowed |= set(re.findall(r"[A-Z][a-z]+", d[f]))
    allowed |= set(calendar.day_name) | set(calendar.month_name[1:])
    texts = [t["text"] for t in R["turns"]] + [" ".join(c["lines"]) for c in R["cards"].values()]
    odd = set()
    for t in texts:
        for m in re.finditer(r"(?<![.?!:\"\-\[]\s)(?<!^)\b([A-Z][a-z]+)\b", t):
            w, start = m.group(1), m.start()
            before = t[:start].rstrip()
            if not before or before[-1] in '.?!:"(-[)' or before.endswith("Hi") or w in allowed:  # a word after "(...)" starts a sentence
                continue
            odd.add(w)
    ok = not odd
    return ok, f"capitalized words mid-sentence that aren't sample names, places, days, or months: {sorted(odd)}"


def dump(page, frag):
    b = next((x for x in BROWSERS if os.path.exists(x)), None)
    if not b or not os.path.exists(page):
        return ""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
        r = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000",
                            "--dump-dom", "file:///" + page.replace("\\", "/") + frag], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    return r.stdout


def k6(cx, R, KEY):
    h = cx["html"]
    sec = section(h, "calls")
    nav = bool(re.search(r'<button[^>]*data-for="calls"[^>]*>Calls</button>', h))
    cards = re.findall(r'data-card="([^"]+)"', sec)
    srcs = re.findall(r'data-src="crm/calls/call-script.md"[^>]*>(.*?)</span>', sec, re.S)
    bad_src = [s[:40] for s in srcs if norm(visible(s)) not in norm(read("crm/calls/call-script.md"))]
    heads = [g for g, _ in R["rules"]["groups"] if f">{g}<" not in sec]
    turns = re.findall(r'data-turn="(\d+)"[^>]*>(.*?)</(?:p|div|li|tr)>', sec, re.S)
    t_off = [i for i, (n, t) in enumerate(turns) if i >= len(R["turns"]) or norm(R["turns"][i]["text"]) not in norm(visible(t))]
    touch = re.findall(r"data-touch=", sec)
    vis = visible(sec).lower()
    words = all(w in vis for w in ("sample", "do-not-call", "practice call", "8 am", "8 pm", "three calls in 24 hours", "broker of record", "lawyer", "not legal advice", "aren't called until a person merges them"))
    rules_shown = sum(1 for x in R["rules"]["calling_rules"] if norm(x).lower() in vis) == KEY["calling_rules"]
    disp_shown = sum(1 for x in R["rules"]["dispositions"] if norm(x).lower() in vis) == KEY["dispositions"]
    words = words and rules_shown and disp_shown
    roles = re.search(r'data-role="Sales"(.*?)(?=data-role="|</div>\s*<!-- /roles -->)', section(h, "overview"), re.S)
    in_sales = bool(roles and 'href="#tab=calls"' in roles.group(1))
    dom = cx.get("dom", "")
    pane = re.search(r'id="calls-filled"[^>]*>(.*?)</div>\s*<!-- /calls-filled -->', dom, re.S) if dom else None
    filled = visible(pane.group(1)) if pane else ""
    live = (pane is not None and "Marcus" in filled and "Pelican Shoal Dr" in filled and "[name]" not in filled and "[street]" not in filled
            and 'data-errors="0"' in dom) if dom else None
    ok = sec and nav and sorted(cards) == sorted(R["cards"]) and len(srcs) >= len(R["cards"]) and not bad_src and not heads \
        and len(turns) == len(R["turns"]) and not t_off and len(touch) == KEY["touch_steps"] and words and in_sales and live is not False
    return ok, (f"tab {bool(sec)}, nav {nav}; {len(cards)} cards on the tab (want {len(R['cards'])}); {len(srcs)} card quotes, not word for word {bad_src[:3]}; "
                f"group headings missing {heads}; {len(turns)} practice-call lines (want {len(R['turns'])}), off {t_off[:4]}; {len(touch)} touch steps "
                f"(key {KEY['touch_steps']}); says sample, do-not-call, practice call, the 6 calling rules, the 6 outcomes {words}; under Sales {in_sales}; headless #lead=P01 "
                f"{'not run' if live is None else ('fills the pane, no brackets, 0 script errors' if live else 'did NOT fill cleanly')}")


def k7(cx, R, KEY):
    texts = {"cards": read("crm/calls/call-script.md"), "tab": visible(section(cx["html"], "calls")),
             "practice": " ".join(t["text"] for t in R["turns"])}
    hits = {n: [m.group(0) for pat in BANNED for m in re.finditer(pat, t, re.I)] for n, t in texts.items()}
    hits = {n: v for n, v in hits.items() if v}
    ok = not hits and all(texts.values())
    return ok, f"{len(texts)} texts read; banned words or long dashes {hits}"


def k8(cx, R, KEY):
    if not os.path.exists(p("crm/calls/calls.py")):
        return False, "no crm/calls/calls.py"
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", p("crm/calls/calls.py"), "--root", ROOT, "--out", tmp, "--no-log"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode != 0:
            return False, "calls.py --out failed: " + (r.stdout + r.stderr)[-160:]
        same = open(os.path.join(tmp, "calls.json"), "rb").read() == open(p("crm/calls/out/calls.json"), "rb").read()
    return same, f"a fresh run into a temp folder equals the shipped calls.json: {same}"


def k9(cx, R, KEY):
    rows = list(csv.reader(read("audit/crm-log.csv").splitlines()[1:])) if os.path.exists(p("audit/crm-log.csv")) else []
    calls = [r for r in rows if len(r) == 6 and r[3] == "calls_round"]
    claims = [r for r in calls if re.search(r"\b(called|dialed|sent|emailed|logged in the CRM)\b", r[5], re.I) and not re.search(r"\bnot\b|\bnothing\b|\bno\b", r[5], re.I)]
    ok = len(calls) >= 1 and not claims
    return ok, f"{len(calls)} calls_round rows in the crm log; rows that say a call was made or logged {len(claims)}"


CHECKS = [("K1 inputs locked; the OK'd cards unchanged", k1), ("K2 all 33 cards, each in one group", k2), ("K3 each lead's fills by the rules", k3),
          ("K4 the practice call: card words as written, order, outcome", k4), ("K5 no names but sample ones", k5),
          ("K6 the Calls tab: every card word for word, the call, the touch plan, live fill", k6), ("K7 wording", k7),
          ("K8 a fresh run equals the shipped file", k8), ("K9 the run is logged; no claim a call was made", k9)]


def run_all(cx, R, KEY, quiet=False):
    out = []
    for name, fn in CHECKS:
        try:
            ok, counted = fn(cx, R, KEY)
        except Exception as e:
            ok, counted = False, f"crashed: {type(e).__name__}: {e}"
        out.append((bool(ok), name, counted))
        if not quiet:
            print(f"{'PASS' if ok else 'FAIL'} - {name}\n       counted: {counted}")
    return out


def selftest(cx, R, KEY):
    if cx["j"] is None:
        print("FAIL - self-test needs crm/calls/out/calls.json")
        return 1

    def plant(desc, i, fn, r_fn=None):
        c, r = copy.deepcopy(cx), copy.deepcopy(R)
        fn(c) if fn else None
        r_fn(r) if r_fn else None
        res = run_all(c, r, KEY, quiet=True)[i]
        print(f"{'caught' if not res[0] else 'MISSED'} - {desc} -> {res[1].split(' ')[0]}")
        return not res[0]

    plans = [("a card's words changed in calls.json", 1, lambda c: c["j"]["cards"][3].update(text="Different words."), None),
             ("a lead's street filled wrong", 2, lambda c: c["j"]["leads"][0]["fills"].update({"[street]": "Elm St"}), None),
             ("a practice line ad-libbed off the card", 3, lambda c: c["j"]["practice"]["turns"][3].update(text="Hey, quick question about your house."), None),
             ("a real-sounding name slipped into a line", 4, None, lambda r: r["turns"][2].update(text="Yeah, this is Marcus. My broker Jennifer Holt said you'd call.")),
             ("a card missing from the tab", 5, lambda c: c.update(html=re.sub(r'data-card="Vol"', 'data-card-x="Vol"', c["html"], count=1)), None),
             ("'guaranteed' on the tab", 6, lambda c: c.update(html=c["html"].replace('<section data-tab="calls"', '<section data-tab="calls"><p>guaranteed</p><x', 1)), None),
             ("the log row claims a call was made", 8, None, None)]
    caught = 0
    for d, i, fn, rf in plans[:-1]:
        caught += plant(d, i, fn, rf)
    global ROOT
    real = ROOT
    disk = 0
    for desc, idx, rel, add in (("the OK'd cards edited", 0, "crm/calls/call-script.md", "\n[X. Extra] An extra line.\n"),
                                ("a stale calls.json shipped", 7, "crm/calls/out/calls.json", " "),
                                ("the log row claims a call was made", 8, "audit/crm-log.csv", "2026-12-01T00:00:00,crm-assistant,owner-pipeline,calls_round,x,Called P01 and logged it\n")):
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            for dd in ("crm", "tests", "audit", "dashboard", "money", "owners", "company", "vendors"):
                shutil.copytree(os.path.join(real, dd), os.path.join(tmp, dd), ignore=shutil.ignore_patterns("__pycache__", "*.png", "*.mp4"))
            if idx == 8:
                t = open(os.path.join(tmp, "audit", "crm-log.csv"), encoding="utf-8").read().splitlines()
                t = [l for l in t if ",calls_round," not in l]
                open(os.path.join(tmp, "audit", "crm-log.csv"), "w", encoding="utf-8", newline="").write("\n".join(t) + "\n")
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
    total = len(plans) - 1 + 3
    print(f"\nSELFTEST: {caught + disk} of {total} planted breaks caught")
    return 0 if caught + disk == total else 1


def main():
    if not os.path.isdir(p("vendors")):
        print(f"FAIL - root {ROOT} has no vendors/ folder")
        return 1
    KEY = json.loads(read("tests/answer-key-4c.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, KEY)
    cx["dom"] = dump(p("dashboard/index.html"), "#tab=calls&lead=P01") if section(cx["html"], "calls") else ""
    res = run_all(cx, R, KEY)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
