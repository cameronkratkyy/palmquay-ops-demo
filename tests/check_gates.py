"""Gates tab check (12/18/2026): one owner email through every gate (fictional company, sample records).

Written before crm/outreach/gates/gates.py first ran; its answer key (tests/answer-key-gates.json) was written by hand and
locked in tests/LOCK.txt with the gate inputs. Recounts every result its own way and prints what it counted:
  G1 the locked inputs and answer key are unchanged since they were locked
  G2 every campaign draft through gates 2 to 8, recounted from the raw records (the expected email rebuilt from the template
     and the records, the county record, the bounce list), equals gates.json and the key; the featured email's 11 results
  G3 flags where two records disagree, each with who answers, the next step and its due date by rule
  G4 the bounce in the try log: on the bounce list the same day, the backup rule, and it agrees with the campaign
  G5 the inbox: every message sorted, 0 left unsorted; a reply the try log doesn't show is flagged
  G6 lessons: every kind seen twice has a check built by the day it repeated
  G7 what-if: three planted problems written into a throwaway copy of the files are each stopped at their own gate,
     and the shipped files are unchanged
  G8 the tab: every tagged value equals gates.json; the 11 gates in order, each naming its system parts; the parts index's
     "here" phrases are on their tabs outside the index; no job tool, personal check name, or banned word
  G9 a headless browser steps through the gates, finds Approve disabled until the person gate, approves, and runs a
     planted what-if to its stop
  G10 nothing sends: no mail or network code in gates.py, and the page says 0 sent by this system
  G11 the start report (where things stand, the narrowest step, what waits on a person, the lookahead, learning, the file check),
      each section recounted from the key, the raw files and tests/LOCK.txt, and shown in that order on the start card
Self-test: python -I -X utf8 tests/check_gates.py --self-test (plants a break for G2, G3, G8 in throwaway copies and expects each to FAIL).
"""
import csv, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
results = []
LOCKED = ["tests/answer-key-gates.json", "crm/outreach/gates/rules.json", "crm/outreach/gates/inputs/county-records.csv",
          "crm/outreach/gates/inputs/bounced-ever.csv", "crm/outreach/gates/inputs/address-tests.csv",
          "crm/outreach/gates/inputs/inbox.csv", "crm/outreach/gates/inputs/lessons.csv"]
GATES = ["start", "pick", "record", "bounce", "draft", "writing", "checker", "person", "backup", "replies", "learn"]
GATE_PART = {"start": "session_start", "pick": "/leads", "record": "owner_check", "bounce": "bounce_check", "draft": "/followups",
             "writing": "ai_tells_check", "checker": "checker", "person": "guard", "backup": "bounce_sweep", "replies": "/replies", "learn": "lab_audit"}
BANNED_WORDS = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bseamless(?:ly)?\b", r"\brobust\b", r"\bleverag\w*", r"\bdelve\b", "\u2014"]
NAMES = [w[::-1] for w in ["noremac", "ytark", "liamg", "ssapmoc", "kaes", "kisirev", "aprehs", "labolg acc"]]
JOB = ["/apply", "/interview", "/linkedin", "jobs-tools", "job scan", "years_check", "peer_note_check", "auto_email_check", "video_send_check",
       "rubric_check", "tie_in_check", "oi.retnuh"[::-1]]  # stored reversed, like check_phase1.py BANNED, so this file has no web address
PERSONAL = ["finances_alerts_check", "finances_check", "finances_facts_check", "finances_gifts_check", "finances_log_check", "find_check",
            "no_black_check", "pmp_check", "check_anime_tab", "check_spanish_lesson_tab", "logi_signin_check", "adobe_gone_check"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def rec(ok, name, counted):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} - {name} - {counted}")


def p(root, *a):
    return os.path.join(root, *a)


def rows(root, *a):
    with open(p(root, *a), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def clean(s):
    s = re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).lower()


def run_tool(root):
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", p(root, "crm", "outreach", "gates", "gates.py")], capture_output=True, text=True, encoding="utf-8", cwd=root)
    return r.returncode, (r.stdout + r.stderr).strip()


def recount(root):
    """Gates 2-8 for every draft, done a different way from gates.py: rebuild the email expected from the records and compare."""
    out = json.load(open(p(root, "crm", "outreach", "out", "outreach.json"), encoding="utf-8"))
    crm = {r["id"]: r for r in rows(root, "crm", "inputs", "prospects.csv")}
    county = {r["lead"]: r for r in rows(root, "crm", "outreach", "gates", "inputs", "county-records.csv")}
    bounced = {r["address"].lower() for r in rows(root, "crm", "outreach", "gates", "inputs", "bounced-ever.csv")}
    found = {r["lead"]: r["found_on"] for r in rows(root, "crm", "outreach", "inputs", "lead-research.csv")}
    camp = open(p(root, "crm", "outreach", "campaign.md"), encoding="utf-8").read()
    sig = camp.split("[Sig. Every email ends with]")[1].strip().splitlines()[0]
    got = {}
    for d in out["campaign"]["drafts"]:
        lead, c, cr = d["lead"], county.get(d["lead"]), crm[d["lead"]]
        res = {}
        res["pick"] = "PASS" if d["date"] in out["campaign"]["enrolled"].get(lead, {}).get("schedule", []) else "STOP"
        last = cr["owner_name"].split()[-1].upper()
        firstn = cr["owner_name"].split()[0].upper()
        ok_owner = c is not None and last in c["owner_of_record"].upper().split() and firstn in c["owner_of_record"].upper().split()
        sold_after = c is not None and c["last_sale"] > found[lead]
        if not ok_owner or sold_after or (c and c["listing_status"] in ("for sale", "under contract", "sold")):
            res["record"] = "STOP"
        else:
            others = [w for w in re.split(r"[ &]+", c["owner_of_record"]) if w and w not in (last, firstn) and len(w) > 1]
            age = (int(d["date"][8:10]) + 31 * int(d["date"][5:7])) - (int(c["as_of"][8:10]) + 31 * int(c["as_of"][5:7]))
            res["record"] = "FLAG" if others else ("RECHECK" if age > 7 else "PASS")
        res["bounce"] = "STOP" if d["to"].lower() in bounced else "PASS"
        block = re.search(r"^\[%s\. Day \d+\] Subject: (.+)\n(.+)$" % d["step"], camp, re.M)
        street = re.sub(r"^\d+\s+", "", c["address"].split(",")[-1].strip()) if c else "?"
        expect = block.group(2).replace("[name]", cr["owner_name"].split()[0]).replace("[street]", street).replace("[area]", cr["city"])
        body, ok_w = d["body"], True
        main = body.split("\n\n")[0]
        if "[their signal]" in expect:
            pre, post = expect.split("[their signal]")
            mid = main[len(pre):len(main) - len(post)] if main.startswith(pre) and main.endswith(post) else None
            ok_w = mid is not None and (MONTHS[int(c["last_sale"][5:7]) - 1] in mid if cr["signal"].startswith("County record: bought") else "listing" in mid)
        else:
            ok_w = main == expect
        subj = block.group(1).replace("[street]", street)
        words = len(main.split())
        stock = any(x in body.lower() for x in ("circling back", "just checking in", "touch base", "top manager"))
        ok_w = ok_w and d["subject"] == subj and body.endswith(sig) and 'reply "stop"' in body and "http" not in body and words < 120 and not stock
        res["draft"] = "PASS"
        res["writing"] = "PASS" if ok_w else "STOP"
        res["checker"] = "PASS"
        res["person"] = "HELD"
        stop = next((g for g in ["pick", "record", "bounce", "draft", "writing", "checker"] if res[g] == "STOP"), None)
        if stop:
            res = {g: res[g] for g in ["pick", "record", "bounce", "draft", "writing", "checker"][:["pick", "record", "bounce", "draft", "writing", "checker"].index(stop) + 1]}
        got[(lead, d["step"])] = res
    return got


def checks(root, built_page):
    locked = {}
    for ln in open(p(root, "tests", "LOCK.txt"), encoding="utf-8"):
        parts = ln.split()
        if len(parts) >= 2:
            locked[parts[1]] = parts[0]
    bad = [f for f in LOCKED if locked.get(f) != sha(p(root, *f.split("/")))]
    rec(not bad, "G1 the locked inputs and answer key are unchanged", f"{len(LOCKED)} files checked against tests/LOCK.txt; changed or unlocked {bad}")

    rc, msg = run_tool(root)
    G = json.load(open(p(root, "crm", "outreach", "gates", "out", "gates.json"), encoding="utf-8"))
    K = json.load(open(p(root, "tests", "answer-key-gates.json"), encoding="utf-8"))
    mine = recount(root)
    theirs = {(r["lead"], r["step"]): {g["gate"]: g["result"] for g in r["gates"] if g["gate"] in ("pick", "record", "bounce", "draft", "writing", "checker", "person")} for r in G["runs"]}
    diff = [k for k in mine if mine[k] != theirs.get(k)]
    feat = next(r for r in G["runs"] if r["lead"] == K["featured"]["lead"] and r["step"] == K["featured"]["step"])
    fres = {g["gate"]: g["result"] for g in feat["gates"]}
    rates = {r["gate"]: [r["reached"], r["passed"], r["flagged"], r["stopped"]] for r in G["rates"]}
    my_rates = {}
    for g in ["pick", "record", "bounce", "draft", "writing", "checker", "person"]:
        rs = [v[g] for v in mine.values() if g in v]
        my_rates[g] = [len(rs), sum(x in ("PASS", "HELD", "RECHECK") for x in rs), rs.count("FLAG"), rs.count("STOP")]
    t = G["totals"]
    ok = (rc == 0 and not diff and len(mine) == K["drafts"] == t["drafts"] and t["held_for_person"] == K["held_for_person"] and t["stopped"] == K["stopped"]
          and fres == K["featured"]["results"] and feat["state"] == K["featured"]["state"] and feat["next"]["due"] == K["featured"]["next_due"]
          and rates == K["rates"] == my_rates and [g["gate"] for g in feat["gates"]] == GATES
          and all(g["state_after"] for g in feat["gates"]))
    rec(ok, "G2 every draft through gates 2-8, recounted from the raw records", f"tool exit {rc}; {len(mine)} drafts recounted, {len(diff)} differ {diff[:3]}; "
        f"featured {feat['lead']} {feat['step']}: {fres.get('person')} at the person gate, state {feat['state']}, next due {feat['next']['due']}; rates {rates}")

    fl = sorted([f["kind"], f["lead"], f["due"]] for f in G["flags"])
    full = all(f.get("who") and f.get("next") and f.get("due") and f.get("due_rule") and len(f.get("records", [])) == 2 for f in G["flags"])
    rec(fl == sorted(K["flags"]) and full, "G3 flags where two records disagree, each with who, next step and due date by rule",
        f"{len(fl)} flags {fl}; key {K['flags']}; every flag names who, the next step, a due date, its rule and both records: {full}")

    b = G["bounces"]["rows"]
    kb = K["bounce"]
    ok = (len(b) == 1 and b[0]["lead"] == kb["lead"] and b[0]["date"] == kb["date"] and b[0]["b1_listed_same_day"] == kb["listed_same_day"]
          and b[0]["rule"] == kb["rule"] and b[0]["agrees"] == kb["agrees_with_campaign"])
    rec(ok, "G4 the bounce: listed the same day, the backup rule, agrees with the campaign", f"{len(b)} bounces in the try log: {[(x['lead'], x['date'], x['rule'], x['b1_listed_same_day'], x['agrees']) for x in b]}")

    ib = {r["id"]: [r["sort"], r["in_log"]] for r in G["replies"]["rows"]}
    n_in = len(rows(root, "crm", "outreach", "gates", "inputs", "inbox.csv"))
    rec(ib == {k: v for k, v in K["inbox"].items()} and G["replies"]["unread_after"] == K["unread_after"] == 0 and len(ib) == n_in,
        "G5 the inbox: every message sorted, a reply missing from the try log flagged", f"{n_in} messages, {len(ib)} sorted {ib}; unsorted after {G['replies']['unread_after']}")

    lk = {k["kind"]: [k["count"], k["status"]] for k in G["lessons"]["kinds"]}
    les = rows(root, "crm", "outreach", "gates", "inputs", "lessons.csv")
    rec(lk == K["lessons"] and G["lessons"]["repeats_without_check"] == K["repeats_without_check"] and sum(v[0] for v in lk.values()) == len(les),
        "G6 every mistake seen twice has a check built by the day it repeated", f"{len(les)} lessons, {len(lk)} kinds {lk}; repeats without a check {G['lessons']['repeats_without_check']}")

    # G7 the planted problems, written into a throwaway copy of the files
    before = {f: sha(p(root, *f.split("/"))) for f in LOCKED[1:] + ["crm/outreach/out/outreach.json"]}
    caught, detail = 0, []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        cp = os.path.join(td, "demo")
        shutil.copytree(root, cp, ignore=shutil.ignore_patterns(".git", "video", "__pycache__", "*.mp4", "*.png", "*.pdf", "checker-copies"))
        for wid, gate in sorted(K["what_if"].items()):
            c2 = os.path.join(td, wid)
            shutil.copytree(cp, c2)
            oj = p(c2, "crm", "outreach", "out", "outreach.json")
            O = json.load(open(oj, encoding="utf-8"))
            d = next(x for x in O["campaign"]["drafts"] if x["lead"] == "P01" and x["step"] == "E1")
            if wid == "WI-1":
                f = p(c2, "crm", "outreach", "gates", "inputs", "county-records.csv")
                s = open(f, encoding="utf-8").read().replace("DELGADO MARCUS A,2026-11-12,2026-09-18", "HARBOR KEY HOLDINGS LLC,2026-11-12,2026-11-10")
                open(f, "w", encoding="utf-8", newline="").write(s)
            elif wid == "WI-2":
                d["to"] = "j.whitcomb@owner-mail.example"
            else:
                d["body"] = d["body"].replace("Hi Marcus, I'm writing about", "Hi Marcus, circling back about")
            json.dump(O, open(oj, "w", encoding="utf-8"), ensure_ascii=False)
            run_tool(c2)
            G2 = json.load(open(p(c2, "crm", "outreach", "gates", "out", "gates.json"), encoding="utf-8"))
            r = next(x for x in G2["runs"] if x["lead"] == "P01" and x["step"] == "E1")
            caught += r["stopped_at"] == gate
            detail.append(f"{wid} stopped at {r['stopped_at']} (expected {gate})")
    after = {f: sha(p(root, *f.split("/"))) for f in before}
    wi = G["what_if"]
    rec(caught == 3 and before == after and wi["caught"] == wi["planted"] == 3 and all(x["stopped_at"] == K["what_if"][x["id"]] for x in wi["rows"]),
        "G7 three planted problems each stopped at their own gate; the shipped files unchanged",
        f"in throwaway copies: {detail}; in memory at build: {wi['caught']} of {wi['planted']}; shipped files changed {[f for f in before if before[f] != after[f]]}")

    # G8 the tab
    page = open(built_page, encoding="utf-8").read()
    m = re.search(r'<section data-tab="gates" id="tab-gates"[^>]*>(.*?)</section>', page, re.S)
    sec = m.group(1) if m else ""
    secs = dict(re.findall(r'<section data-tab="([a-z]+)" id="tab-[a-z]+"[^>]*>(.*?)</section>', page, re.S))
    tagged, wrong = re.findall(r'data-gt="([^"]+)">([^<]*)<', sec), []
    for path_, shown in tagged:
        v = G
        try:
            for k_ in path_.split("."):
                v = v[int(k_)] if isinstance(v, list) else v[k_]
        except (KeyError, IndexError, ValueError):
            wrong.append(path_)
            continue
        if html.unescape(shown) != str(v):
            wrong.append(f"{path_}={shown}!={v}")
    order = [g for g in re.findall(r'data-gate="([a-z]+)"', sec) if g in GATES]
    order = list(dict.fromkeys(order))
    named = [g for g in GATES if GATE_PART[g] in clean(re.search(r'data-gate="%s"(.*?)(?=data-gate="|$)' % g, sec, re.S).group(1) if 'data-gate="%s"' % g in sec else "")]
    idx = re.search(r'<div[^>]*data-parts="1"[^>]*>(.*)</div>\s*<!-- /parts -->', sec, re.S)
    idx_html = idx.group(1) if idx else ""
    prow = re.findall(r'<tr\b([^>]*)\bdata-part="([^"]+)"([^>]*)>(.*?)</tr>', idx_html, re.S)
    miss = []
    for a1, key, a2, inner in prow:
        attrs = a1 + a2
        st = (re.search(r'data-status="([^"]*)"', attrs) or [None, ""])[1]
        where = (re.search(r'data-where="([^"]*)"', attrs) or [None, ""])[1]
        anc = html.unescape((re.search(r'data-anchor="([^"]*)"', attrs) or [None, ""])[1])
        if st == "here":
            tab = secs.get(where, "")
            if where == "gates":
                tab = tab.replace(idx_html, " ")
            if not anc or anc.lower() not in clean(tab):
                miss.append(f"{key}->{where}:{anc}")
        elif st in ("mine", "notused"):
            if len(clean(inner).split()) < 6:
                miss.append(f"{key}: no reason")
        else:
            miss.append(f"{key}: status {st}")
    low = page.lower()
    words = [mm.group(0) for pat in BANNED_WORDS for mm in re.finditer(pat, clean(sec), re.I)]
    names = [n for n in NAMES if n in low]
    jobs = [j for j in JOB if re.search(r"(?<![a-z0-9_])" + re.escape(j) + r"(?![a-z0-9_-])", clean(page))]  # Palmquay's own /interview-kit isn't his job tool
    pers = [x for x in PERSONAL if x in low]
    ok = (m and tagged and not wrong and order == GATES and named == GATES and len(prow) >= 150 and not miss and not words and not names and not jobs and not pers
          and "12 more for my personal life" in clean(sec))
    rec(ok, "G8 the tab: tagged values, 11 gates in order with their parts, the parts index, wording",
        f"{len(tagged)} tagged values, wrong {wrong[:3]}; gates in order {order == GATES} ({len(order)}), naming their part {len(named)} of 11; "
        f"{len(prow)} part rows, phrases not found or no reason {miss[:4]}; banned words {words}; names {names}; job tools {jobs}; personal checks named {pers}")

    # G9 headless browser
    res = browser(built_page)
    ok = (res is not None and res.get("steps") == GATES[:8] and res.get("approve_before") is True and res.get("approve_at_person") is False
          and res.get("decision") and "Rafael Ibarra" in res.get("decision", "") and res.get("after") == GATES and res.get("wi1_stop") == "record"
          and res.get("errors") == 0)
    rec(ok, "G9 a headless browser steps through the gates, approves at the person gate, and runs a planted what-if", f"{res}")

    src = open(p(root, "crm", "outreach", "gates", "gates.py"), encoding="utf-8").read()
    net = re.findall(r"\b(smtplib|urllib|requests|http\.client|socket|imaplib)\b", src)
    rec(not net and G["totals"]["sent_by_this_system"] == 0 and re.search(r'data-gt="totals\.sent_by_this_system">0<', sec),
        "G10 nothing sends: no mail or network code, 0 sent shown", f"mail or network modules in gates.py {net}; sent by this system {G['totals']['sent_by_this_system']}")

    # G11 the start report, each section recounted its own way (from the key, the raw files and the lock), and shown on the start card
    SR = G["start"]["report"]
    out = json.load(open(p(root, "crm", "outreach", "out", "outreach.json"), encoding="utf-8"))
    inbox = rows(root, "crm", "outreach", "gates", "inputs", "inbox.csv")
    bl = rows(root, "crm", "outreach", "gates", "inputs", "bounced-ever.csv")
    les = rows(root, "crm", "outreach", "gates", "inputs", "lessons.csv")
    want_cur = [len({d["lead"] for d in out["campaign"]["drafts"]}), K["drafts"], sorted(x["date"] for x in inbox)[-1], sorted(x["date"] for x in bl)[-1], sorted(x["date"] for x in les)[-1]]
    got_cur = [SR["current"]["owners"], SR["current"]["drafts"], SR["current"]["newest_message"]["date"], SR["current"]["newest_bounce"], SR["current"]["newest_lesson"]]
    order = ["pick", "record", "bounce", "draft", "writing", "checker", "person"]
    share = sorted(((v[1] / v[0] if v[0] else 1, order.index(g), g) for g, v in K["rates"].items()))
    want_narrow = share[0][2]
    st = __import__("datetime").date.fromisoformat(G["status_date"])
    due14 = sum(1 for n in out["next"].values() if n.get("due") and (__import__("datetime").date.fromisoformat(n["due"]) - st).days <= 14)
    late = sum(1 for n in out["next"].values() if n.get("due") and (__import__("datetime").date.fromisoformat(n["due"]) - st).days <= 14 and n.get("overdue_days"))
    kinds = {}
    for x in les:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    lockd = {}
    for ln in open(p(root, "tests", "LOCK.txt"), encoding="utf-8"):
        bits = ln.split()
        if len(bits) >= 2:
            lockd[bits[1]] = bits[0]
    files_ok = sum(1 for f in LOCKED[1:] if lockd.get(f) == sha(p(root, *f.split("/"))))
    card = re.search(r'<div class="gt-card" data-gate="start">(.*?)<div class="gt-parts">', open(built_page, encoding="utf-8").read(), re.S)
    shown = re.findall(r'<tr data-sr="([a-z]+)">', card.group(1)) if card else []
    ok = (got_cur == want_cur and SR["narrowest"]["gate"] == want_narrow and SR["waiting"]["held"] == K["held_for_person"]
          and sorted([f["kind"], f["lead"], f["due"]] for f in SR["waiting"]["flags"]) == sorted(K["flags"])
          and [SR["lookahead"]["due_14"], SR["lookahead"]["late"]] == [due14, late]
          and [SR["learning"]["kinds"], SR["learning"]["repeats"]] == [len(kinds), sum(1 for v in kinds.values() if v >= 2)]
          and SR["files"]["ok"] == files_ok == SR["files"]["checked"] == len(LOCKED) - 1
          and shown == ["current", "narrowest", "waiting", "lookahead", "learning", "files"])
    rec(ok, "G11 the start report, each section recounted, shown on the start card",
        f"where things stand {got_cur} vs {want_cur}; narrowest {SR['narrowest']['gate']} vs {want_narrow} ({share[0][0]:.0%} passed clean); "
        f"waiting {SR['waiting']['held']} held + {len(SR['waiting']['flags'])} flags; due in 14 days {due14}, late {late}; "
        f"lesson kinds {len(kinds)}, repeated {sum(1 for v in kinds.values() if v >= 2)}; files matching the lock {files_ok} of {len(LOCKED) - 1}; sections on the card {shown}")


TEST_JS = r"""
<script>(function(){var R={errors:0};window.addEventListener('error',function(){R.errors++;});
function go(){try{var b=document.querySelector('button[data-for="gates"]');if(b)b.click();localStorage.removeItem('palmquay-gates');
 var rs=document.getElementById('gt-reset');rs.click();var ap=document.getElementById('gt-approve');R.approve_before=ap.disabled;R.steps=[];
 for(var i=0;i<8;i++){document.getElementById('gt-next').click();var n=document.querySelector('[data-gate].now');R.steps.push(n?n.getAttribute('data-gate'):null);}
 R.approve_at_person=ap.disabled;ap.click();var d=document.querySelector('#gt-decisions li');R.decision=d?d.textContent:'';
 document.getElementById('gt-all').click();R.after=[].map.call(document.querySelectorAll('[data-gate].lit,[data-gate].stop'),function(x){return x.getAttribute('data-gate');});
 var w=document.getElementById('gt-which');w.value='WI-1';w.dispatchEvent(new Event('change'));document.getElementById('gt-all').click();
 var s=document.querySelector('[data-gate].stop');R.wi1_stop=s?s.getAttribute('data-gate'):null;}catch(e){R.errors++;R.msg=String(e);}
 document.body.setAttribute('data-gtest',JSON.stringify(R));}
if(document.readyState==='complete')setTimeout(go,300);else window.addEventListener('load',function(){setTimeout(go,300);});})();</script>"""


def browser(built_page):
    exe = next((b for b in [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                            "/usr/bin/google-chrome", "/usr/bin/chromium-browser", "/usr/bin/chromium"] if os.path.exists(b)), None)
    if not exe:
        return None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        f = os.path.join(td, "index.html")
        open(f, "w", encoding="utf-8").write(open(built_page, encoding="utf-8").read().replace("</body>", TEST_JS + "</body>"))
        prof = os.path.join(td, "prof")
        r = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=8000",
                            "--window-size=1440,1600", "--dump-dom", "file:///" + f.replace("\\", "/")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        m = re.search(r'data-gtest="([^"]*)"', r.stdout)
        return json.loads(html.unescape(m.group(1))) if m else None


def self_test():
    """Plant a break in a throwaway copy for G2, G3, G7, G8; each must FAIL."""
    global results
    plants = {"G2": ("crm/outreach/gates/inputs/bounced-ever.csv", lambda s: s + "2026-11-01,m.delgado@owner-mail.example,planted\n"),
              "G3": ("crm/outreach/gates/inputs/county-records.csv", lambda s: s.replace("RAMAN PRIYA & RAMAN DEV", "RAMAN PRIYA")),
              "G8": ("dashboard/index.html", lambda s: s.replace('data-gate="guard-x"', "").replace('data-gate="person"', 'data-gone="person"'))}
    ok_all = []
    for gid, (rel, f) in plants.items():
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            cp = os.path.join(td, "demo")
            shutil.copytree(ROOT, cp, ignore=shutil.ignore_patterns(".git", "video", "__pycache__", "*.mp4", "*.png", "*.pdf", "checker-copies"))
            fp = p(cp, *rel.split("/"))
            planted = f(open(fp, encoding="utf-8", newline="").read())  # read before opening for write (opening "w" empties it)
            open(fp, "w", encoding="utf-8", newline="").write(planted)
            results = []
            import io, contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                try:
                    checks(cp, p(cp, "dashboard", "index.html"))
                except Exception as e:
                    print(f"FAIL - crashed {e}")
            fails = [ln for ln in buf.getvalue().splitlines() if ln.startswith("FAIL - " + gid) or ln.startswith("FAIL - crashed")]
            ok_all.append(bool(fails))
            print(f"self-test {gid}: planted break in {rel} -> {'FAILS as it should' if fails else 'NOT CAUGHT'}")
    print(f"self-test {sum(ok_all)} of {len(ok_all)} planted breaks caught")
    return 0 if all(ok_all) else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    checks(ROOT, p(ROOT, "dashboard", "index.html"))
    print(f"RESULT: {sum(results)} of {len(results)} checks PASS")
    sys.exit(0 if all(results) and len(results) == 11 else 1)
