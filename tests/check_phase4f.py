"""Phase 4f acceptance check: the Contacts tab (people, companies, touches, an ego network) built from three spreadsheet files (fictional company, sample records).

Written 12/1/2026 before the tab existed. It never imports dashboard/build.py: it reads crm/contacts/*.csv itself, recounts every number its own
way, and compares that with the hand-written answer key (tests/answer-key-4f.json) and with the page (each value a span with data-ct="<key>").
It presses the tab's controls in a headless browser, and it rebuilds the page in a temp copy from a 2-person replacement set to prove the three
files can be swapped for real ones.

    python -I -X utf8 tests/check_phase4f.py              N1-N12, exit 1 on any FAIL
    python -I -X utf8 tests/check_phase4f.py --selftest   plants one break per check; each must FAIL
Options: --root DIR · --copy (the swap test's build is told it runs on a copy; it always does)
"""
import copy
import csv
import datetime as dt
import glob
import hashlib
import html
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
N_CHECKS = 12
N_FROZEN = 23
DIR = "crm/contacts"
HEADERS = {"people": ["person_id", "name", "title", "company_id", "kind", "email", "phone", "ring", "notes"],
           "companies": ["company_id", "name", "type", "lane", "what_they_do", "website", "notes"],
           "touches": ["touch_id", "person_id", "company_id", "date", "channel", "kind", "result"]}
ID_RX = {"people": r"^P-\d{4}$", "companies": r"^C-\d{4}$", "touches": r"^T-\d{4}$"}
RANGES = {"people": (40, 80), "companies": (15, 30), "touches": (60, 150)}
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
BANNED = [r"\bfake\b", r"\bbiggest\b", r"\blargest\b", r"\bguarantee\w*", r"\bseamless(?:ly)?\b", r"\brobust\b", r"\bleverag\w*", r"\bdelve\b", "\u2014"]
FIELD = "Contract renewal"
FIELD_VALUE = "2027-01-31"
STORE_KEY = "palmquay-contacts-fields-v1"
# The swap test's 2-person set: IDs picked out of order on purpose, so a build that renumbers would show.
SWAP = {"people": [["P-0007", "Avery Sample", "Office Manager", "C-0003", "Partner", "avery@sample-one.example", "(555) 010-0901", "Close", "Swap test row"],
                   ["P-0042", "Jordan Example", "Owner", "C-0011", "Owner", "jordan@sample-two.example", "(555) 010-0902", "Known", "Swap test row"]],
        "companies": [["C-0003", "Sample One Co.", "Partner", "Sales", "A swap test company", "sample-one.example", ""],
                      ["C-0011", "Sample Two LLC", "Owner", "Customer success", "A swap test company", "", ""]],
        "touches": [["T-0005", "P-0042", "C-0011", "2026-11-30", "Phone", "Check-in", "Swap test touch"],
                    ["T-0009", "P-0007", "C-0003", "2026-11-29", "Email", "Intro", "Swap test touch"]]}


def p(rel):
    return os.path.join(ROOT, *rel.split("/"))


def read(rel):
    return open(p(rel), encoding="utf-8").read()


def sha(rel):
    return hashlib.sha256(open(p(rel), "rb").read()).hexdigest()


def table(text):
    """'| Field | Value |' rows of a markdown file -> dict (first wins)."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|\s*$", line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def md_rows(text):
    rows, head = [], None
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if head is None:
                head = cells
            elif not set("".join(cells)) <= set("-: "):
                rows.append(dict(zip(head, cells)))
    return rows


# ---------- recount, from the three files only ----------

def load_csv(name, folder=None):
    f = os.path.join(folder, name + ".csv") if folder else p(f"{DIR}/{name}.csv")
    raw = open(f, encoding="utf-8", newline="").read()
    r = list(csv.reader(io.StringIO(raw)))
    head, rows = (r[0], r[1:]) if r else ([], [])
    lines = [l for l in raw.splitlines() if l.strip()]
    return {"head": head, "rows": [dict(zip(head, x)) for x in rows if any(c.strip() for c in x)], "nonblank": len(lines) - 1 if lines else 0}


def recount(folder=None):
    D = {k: load_csv(k, folder) for k in HEADERS}
    P, C, T = D["people"]["rows"], D["companies"]["rows"], D["touches"]["rows"]
    cos = {c.get("company_id"): c for c in C}
    pps = {x.get("person_id"): x for x in P}
    R = {"files": D, "P": P, "C": C, "T": T, "cos": cos, "pps": pps}

    def tally(rows, k):
        out = {}
        for r in rows:
            out[r.get(k, "")] = out.get(r.get(k, ""), 0) + 1
        return out
    R["kinds"], R["types"], R["rings"] = tally(P, "kind"), tally(C, "type"), tally(P, "ring")
    selfs = [c["company_id"] for c in C if c.get("type") == "Self"]
    R["center"] = selfs[0] if len(selfs) == 1 else None
    R["selfs"] = selfs
    by_p, by_c = {}, {}
    for t in T:
        by_p.setdefault(t.get("person_id"), []).append(t)
        by_c.setdefault(t.get("company_id"), []).append(t)
    for v in list(by_p.values()) + list(by_c.values()):
        v.sort(key=lambda t: (t.get("date", ""), t.get("touch_id", "")))
    R["by_p"], R["by_c"] = by_p, by_c
    dates = sorted(t.get("date", "") for t in T)
    E = {"people": len(P), "companies": len(C), "touches": len(T), "first_touch": dates[0] if dates else "none", "last_touch": dates[-1] if dates else "none"}
    E.update({f"kinds.{k}": v for k, v in R["kinds"].items()})
    E.update({f"types.{k}": v for k, v in R["types"].items()})
    E.update({f"rings.{k}": v for k, v in R["rings"].items()})
    for c in C:
        cid = c["company_id"]
        E[f"company.{cid}.people"] = sum(1 for x in P if x.get("company_id") == cid)
        E[f"company.{cid}.touches"] = len(by_c.get(cid, []))
        E[f"company.{cid}.last"] = by_c[cid][-1]["date"] if by_c.get(cid) else "none"
    for x in P:
        pid = x["person_id"]
        E[f"person.{pid}.touches"] = len(by_p.get(pid, []))
        E[f"person.{pid}.last"] = by_p[pid][-1]["date"] if by_p.get(pid) else "none"
    # data problems, the same rules the tab states
    probs = []
    for name, rows in (("people", P), ("companies", C), ("touches", T)):
        idk = HEADERS[name][0]
        ids = [r.get(idk, "") for r in rows]
        probs += [f"{name}: {i} is not a well-formed ID" for i in ids if not re.match(ID_RX[name], i)]
        probs += [f"{name}: {i} appears {ids.count(i)} times" for i in sorted(set(ids)) if ids.count(i) > 1]
    probs += [f"{x['person_id']}: company {x.get('company_id')} is not on the list" for x in P if x.get("company_id") not in cos]
    probs += [f"{t['touch_id']}: person {t.get('person_id')} is not on the list" for t in T if t.get("person_id") not in pps]
    probs += [f"{t['touch_id']}: company {t.get('company_id')} is not on the list" for t in T if t.get("company_id") not in cos]
    probs += [f"{t['touch_id']}: date {t.get('date')} is not YYYY-MM-DD" for t in T if not re.match(r"^\d{4}-\d{2}-\d{2}$", t.get("date", ""))]
    if len(selfs) > 1:
        probs.append(f"companies: {len(selfs)} rows have type Self; one at most")
    R["problems"] = probs
    E["problems"] = len(probs)
    E["ego.nodes"] = len(C) + len(P) + (0 if R["center"] else 1)
    R["off_company"] = sum(1 for t in T if t.get("person_id") in pps and pps[t["person_id"]].get("company_id") != t.get("company_id"))
    R["E"] = E
    return R


# ---------- the page ----------

def section(h, tab="contacts"):
    m = re.search(rf'<section data-tab="{tab}"[^>]*>(.*?)</section>', h, re.S)
    return m.group(1) if m else ""


def visible(fr):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", fr, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def tags(fr):
    return [(k, html.unescape(re.sub(r"<[^>]+>", "", v)).strip()) for k, v in re.findall(r'<span[^>]*data-ct="([^"]+)"[^>]*>(.*?)</span>', fr, re.S)]


def browser():
    return next((x for x in BROWSERS if os.path.exists(x)), None)


def dump(page_html, frag, inject=""):
    """Write the page to a throwaway folder, open it headless at #frag, return the DOM after its scripts ran."""
    b = browser()
    if not b:
        return ""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        d = os.path.join(tmp, "dashboard")
        os.makedirs(d)
        page = page_html.replace("</body>", f"<script>{inject}</script></body>") if inject else page_html
        f = os.path.join(d, "index.html")
        open(f, "w", encoding="utf-8").write(page)
        prof = os.path.join(tmp, "profile")
        r = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=4000", "--dump-dom",
                            "file:///" + f.replace("\\", "/") + "#" + frag], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        return r.stdout


# The test presses the tab's controls in a throwaway copy of the page (the shipped page carries no test code), then writes what it saw to the body.
PRESS = r"""
(function(){var R={};try{
var sec=document.querySelector('section[data-tab="contacts"]');
function q(s){return sec.querySelector(s);}function qa(s){return [].slice.call(sec.querySelectorAll(s));}
function fire(el,ev){el.dispatchEvent(new Event(ev,{bubbles:true}));}
function vis(){return qa('tr[data-ct-person]').filter(function(r){return !r.hidden&&r.offsetParent!==null;}).map(function(r){return r.getAttribute('data-ct-person');});}
function view(v){var b=q('button[data-ct-view="'+v+'"]');if(b)b.click();return sec.getAttribute('data-ct-view');}
R.view0=sec.getAttribute('data-ct-view');R.ready=sec.getAttribute('data-ct-ready');
var kind=document.getElementById('ct-kind'),co=document.getElementById('ct-company'),s=document.getElementById('ct-search');
R.all=vis();R.kinds={};[].slice.call(kind.options).forEach(function(o){if(!o.value)return;kind.value=o.value;fire(kind,'change');R.kinds[o.value]=vis();});kind.value='';fire(kind,'change');
R.cos={};[].slice.call(co.options).forEach(function(o){if(!o.value)return;co.value=o.value;fire(co,'change');R.cos[o.value]=vis();});co.value='';fire(co,'change');
R.search={};['reyes','PRATT','P-0033'].forEach(function(t){s.value=t;fire(s,'input');R.search[t]=vis();});s.value='';fire(s,'input');
R.panels={};qa('tr[data-ct-person]').forEach(function(r){var id=r.getAttribute('data-ct-person');r.click();var pn=document.getElementById('ct-panel');
  R.panels[id]={who:pn.getAttribute('data-ct-for'),touches:[].slice.call(pn.querySelectorAll('[data-ct-touch]')).map(function(x){return x.getAttribute('data-ct-touch');}),none:!!pn.querySelector('[data-ct-none]')};});
R.coclick={};view('companies');qa('tr[data-ct-company]').forEach(function(r){var id=r.getAttribute('data-ct-company');view('companies');r.click();R.coclick[id]={view:sec.getAttribute('data-ct-view'),rows:vis()};});
co.value='';fire(co,'change');
R.ego=view('ego');var svg=document.getElementById('ct-ego');R.egoShown=!!(svg&&svg.getBoundingClientRect().width>0);
var node=svg?svg.querySelector('[data-node="P-0033"]'):null;if(node){node.dispatchEvent(new MouseEvent('click',{bubbles:true}));}
R.egoClick={view:sec.getAttribute('data-ct-view'),who:document.getElementById('ct-panel').getAttribute('data-ct-for')};
view('companies');var nm=document.getElementById('ct-field-name');nm.value='__FIELD__';document.getElementById('ct-add-field').click();
var inp=q('tr[data-ct-company="C-0002"] input[data-ct-field="__FIELD__"]');R.fieldInput=!!inp;if(inp){inp.value='__VALUE__';fire(inp,'input');}
R.stored=window.localStorage.getItem('__KEY__');R.heads=qa('#ct-companies thead th').map(function(t){return t.textContent.trim();});
var blob=null,dl=null,oc=URL.createObjectURL,ok=HTMLAnchorElement.prototype.click;URL.createObjectURL=function(b){blob=b;return 'blob:test';};
HTMLAnchorElement.prototype.click=function(){dl=this.getAttribute('download');};document.getElementById('ct-download').click();URL.createObjectURL=oc;HTMLAnchorElement.prototype.click=ok;
R.download={name:dl,size:blob?blob.size:null,type:blob?blob.type:null};R.csv=window.palmquayContacts?window.palmquayContacts.csv():null;
nm.value='Name';document.getElementById('ct-add-field').click();R.dupMsg=document.getElementById('ct-field-msg').textContent;R.headsDup=qa('#ct-companies thead th').length;
document.getElementById('ct-clear-fields').click();R.cleared={stored:window.localStorage.getItem('__KEY__'),heads:qa('#ct-companies thead th').map(function(t){return t.textContent.trim();})};
}catch(e){R.error=String(e&&e.stack||e);}document.body.setAttribute('data-ct-test',JSON.stringify(R));})();
""".replace("__FIELD__", FIELD).replace("__VALUE__", FIELD_VALUE).replace("__KEY__", STORE_KEY)


def pressed(dom):
    m = re.search(r'<body[^>]*\sdata-ct-test="([^"]*)"', dom)
    return json.loads(html.unescape(m.group(1))) if m else {}


def load(page_html=None):
    cx = {"html": page_html if page_html is not None else (read("dashboard/index.html") if os.path.exists(p("dashboard/index.html")) else "")}
    return with_browser(cx)


def with_browser(cx):
    cx["dom"] = dump(cx["html"], "tab=contacts&person=P-0033") if section(cx["html"]) else ""
    cx["press"] = pressed(dump(cx["html"], "tab=contacts", PRESS)) if section(cx["html"]) else {}
    return cx


# ---------- the checks ----------

def n1(cx, R, K):
    lock = read("tests/LOCK.txt")
    bad = []
    for n, rel in (("answer-key-4f.json", "tests/answer-key-4f.json"), ("tests/frozen-4f.txt", "tests/frozen-4f.txt")):
        hs = re.findall(rf"^([0-9a-f]{{64}})\s+{re.escape(n)}\s", lock, re.M)
        if not hs or hs[-1] != sha(rel):
            bad.append(n)
    fr = [l.split(None, 1) for l in read("tests/frozen-4f.txt").splitlines() if l and not l.startswith("#")]
    ch = [f.strip() for h, f in fr if not os.path.exists(p(f.strip())) or sha(f.strip()) != h]
    mine = sum(1 for _, f in fr if f.strip().startswith(DIR + "/"))
    return (not bad and len(fr) == N_FROZEN and not ch and mine == 3), f"lock lines off {bad}; {len(fr)} frozen inputs (want {N_FROZEN}), {mine} of them the contact files; changed {ch}"


def n2(cx, R, K):
    D = R["files"]
    heads = {k: D[k]["head"] == HEADERS[k] for k in HEADERS}
    lines = {k: (len(D[k]["rows"]), D[k]["nonblank"]) for k in HEADERS}
    rows_ok = all(a == b for a, b in lines.values())
    rng = {k: RANGES[k][0] <= len(D[k]["rows"]) <= RANGES[k][1] for k in HEADERS}
    key = {k: len(D[k]["rows"]) == K[k] for k in HEADERS}
    ok = all(heads.values()) and rows_ok and all(rng.values()) and all(key.values()) and all(len(D[k]["rows"]) > 0 for k in HEADERS)
    return ok, f"headers exact {heads}; rows read vs non-blank lines {lines}; within the sample ranges {rng}; equal the key {key}"


def n3(cx, R, K):
    out, bad = {}, []
    for name, rows in (("people", R["P"]), ("companies", R["C"]), ("touches", R["T"])):
        ids = [r.get(HEADERS[name][0], "") for r in rows]
        malformed = [i for i in ids if not re.match(ID_RX[name], i)]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        out[name] = (len(ids), len(set(ids)))
        bad += malformed + dup
    same = {}
    for x in R["P"]:
        same.setdefault(x.get("name"), []).append(x.get("person_id"))
    same = {k: v for k, v in same.items() if len(v) > 1}
    ok = not bad and all(a == b > 0 for a, b in out.values()) and same == K["same_name"]
    return ok, f"IDs read / unique {out}; malformed or repeated {bad[:5]}; one name, two IDs {same} (key {K['same_name']})"


def n4(cx, R, K):
    no_co = [x["person_id"] for x in R["P"] if x.get("company_id") not in R["cos"]]
    no_p = [t["touch_id"] for t in R["T"] if t.get("person_id") not in R["pps"]]
    no_c = [t["touch_id"] for t in R["T"] if t.get("company_id") not in R["cos"]]
    bad_d = []
    for t in R["T"]:
        try:
            dt.date.fromisoformat(t.get("date", ""))
        except ValueError:
            bad_d.append(t["touch_id"])
    tallies = {"kinds": R["kinds"] == K["kinds"], "types": R["types"] == K["types"], "rings": R["rings"] == K["rings"]}
    ppc = {c: sum(1 for x in R["P"] if x.get("company_id") == c) for c in K["people_per_company"]}
    most = max(((pid, len(v)) for pid, v in R["by_p"].items()), key=lambda x: x[1], default=(None, 0))
    none = sorted(x["person_id"] for x in R["P"] if not R["by_p"].get(x["person_id"]))
    dates = (R["E"]["first_touch"], R["E"]["last_touch"]) == (K["first_touch"], K["last_touch"])
    ok = (not no_co and not no_p and not no_c and not bad_d and all(tallies.values()) and R["center"] == K["center"] and ppc == K["people_per_company"]
          and {most[0]: most[1]} == K["most_touches"] and none == K["no_touches"] and dates and R["off_company"] == K["touches_off_company"] and R["E"]["problems"] == K["problems"] == 0)
    return ok, (f"people with no company on the list {no_co}; touches with no person {no_p}, no company {no_c}, bad dates {bad_d}; tallies equal the key {tallies}; "
                f"center {R['center']} (key {K['center']}); people per company {ppc}; most touches {most}; no touches {len(none)}; first/last {R['E']['first_touch']}/{R['E']['last_touch']}; "
                f"touches under another company than the person's {R['off_company']}; problems {len(R['problems'])}")


def n5(cx, R, K):
    h = cx["html"]
    sec = section(h)
    nav = bool(re.search(r'<button[^>]*data-for="contacts"[^>]*>Contacts</button>', h))
    head = bool(re.search(r"<h2>Contacts\b", sec))
    ov = section(h, "overview")
    roles = re.search(r"<div[^>]*data-roles[^>]*>(.*?)<!-- /roles -->", ov, re.S)
    lanes = re.findall(r'data-role="([^"]+)"(.*?)(?=data-role="|$)', roles.group(1) if roles else "", re.S)
    linked = [r for r, body in lanes if 'href="#tab=contacts"' in body]
    dom = cx["dom"]
    body = re.search(r"<body([^>]*)>", dom)
    battrs = body.group(1) if body else ""
    errs = re.search(r'data-errors="(\d+)"', battrs)
    rend = re.search(r'data-rendered="(\d+)"', battrs)
    n_sec = len(re.findall(r'<section data-tab="', h))
    on = bool(re.search(r'<section data-tab="contacts"[^>]*class="on"', dom))
    ready = bool(re.search(r'<section data-tab="contacts"[^>]*data-ct-ready="1"', dom))
    deep = re.search(r'id="ct-panel"[^>]*data-ct-for="([^"]*)"', dom)
    ok = (sec and nav and head and "Sales" in linked and dom and errs and errs.group(1) == "0" and rend and int(rend.group(1)) == n_sec and on and ready
          and deep and deep.group(1) == "P-0033")
    return ok, (f"section {bool(sec)}, nav button 'Contacts' {nav}, heading {head}; lanes linking it {linked}; headless {os.path.basename(browser() or 'none')}: "
                f"script errors {errs.group(1) if errs else None}, tabs rendered {rend.group(1) if rend else None} of {n_sec}, tab shown {on}, script ready {ready}, "
                f"#person=P-0033 opens {deep.group(1) if deep else None}")


def n6(cx, R, K):
    sec = section(cx["html"])
    tg = tags(sec)
    E = R["E"]
    wrong = [(k, v, E.get(k)) for k, v in tg if k not in E or v != str(E[k])]
    absent = sorted(set(E) - {k for k, _ in tg})
    prow = re.findall(r'<tr data-ct-person="([^"]+)"[^>]*data-kind="([^"]*)"[^>]*data-company="([^"]*)"[^>]*>(.*?)</tr>', sec, re.S)
    want_p = [(x["person_id"], x["kind"], x["company_id"]) for x in R["P"]]
    names_ok = all(R["pps"][i]["name"] in html.unescape(body) and R["cos"].get(c, {}).get("name", "\0") in html.unescape(body) for i, _, c, body in prow if i in R["pps"])
    crow = re.findall(r'<tr data-ct-company="([^"]+)"[^>]*data-type="([^"]*)"', sec)
    want_c = [(c["company_id"], c["type"]) for c in R["C"]]
    key = (E["people"], E["companies"], E["touches"]) == (K["people"], K["companies"], K["touches"])
    ok = (not wrong and not absent and len(tg) >= len(E) and [(a, b, c) for a, b, c, _ in prow] == want_p and names_ok and crow == want_c and key)
    return ok, (f"{len(tg)} tagged values (recounted {len(E)}), wrong {wrong[:4]}, missing {absent[:5]}; people rows {len(prow)} of {len(want_p)} in file order "
                f"{[(a, b, c) for a, b, c, _ in prow] == want_p}, names and companies shown {names_ok}; company rows {len(crow)} of {len(want_c)} {crow == want_c}; "
                f"people/companies/touches {E['people']}/{E['companies']}/{E['touches']} equal the key {key}")


def n7(cx, R, K):
    sec = section(cx["html"])
    m = re.search(r'<svg[^>]*id="ct-ego"[^>]*>(.*?)</svg>', sec, re.S)
    svg = m.group(1) if m else ""
    nodes = re.findall(r'<circle([^>]*\sdata-node="[^"]+"[^>]*)>', svg)
    at = [dict(re.findall(r'([\w-]+)="([^"]*)"', n)) for n in nodes]
    by = {a["data-node"]: a for a in at}
    want = R["E"]["ego.nodes"]
    center = [a for a in at if a.get("data-center") == "1"]
    cx0, cy0 = (float(center[0]["cx"]), float(center[0]["cy"])) if len(center) == 1 else (0.0, 0.0)
    ring = [a for a in at if a.get("data-node-type") == "company" and a.get("data-center") != "1"]
    radii = [math.hypot(float(a["cx"]) - cx0, float(a["cy"]) - cy0) for a in ring]
    on_circle = bool(radii) and max(radii) - min(radii) < 0.5
    order = sorted(ring, key=lambda a: int(a.get("data-slot", "-1")))
    types = [a.get("data-type") for a in order]
    runs = [t for i, t in enumerate(types) if i == 0 or t != types[i - 1]]
    grouped = len(runs) == len(set(types))
    edges = set(re.findall(r'data-edge="([^"]+)"', svg))
    cid = center[0]["data-node"] if center else None
    person_ok = all(by.get(x["person_id"], {}).get("data-of") == x["company_id"] and f"{x['company_id']}/{x['person_id']}" in edges for x in R["P"])
    spoke_ok = all(f"{cid}/{a['data-node']}" in edges for a in ring)
    co_ok = all(c["company_id"] in by for c in R["C"])
    center_ok = (cid == R["center"]) if R["center"] else (cid == "center")
    explain = re.search(r"<p[^>]*data-ct-explain[^>]*>(.*?)</p>", sec, re.S)
    ex = visible(explain.group(1)) if explain else ""
    ex_ok = bool(re.search(r"\bego network\b", ex, re.I) and re.search(r"\bsociogram\b", ex, re.I) and "one organization" in ex)
    ok = (len(at) == want == K["ego_nodes"] and len(center) == 1 and center_ok and on_circle and grouped and person_ok and spoke_ok and co_ok and ex_ok)
    return ok, (f"{len(at)} nodes (companies {len(R['C'])} + people {len(R['P'])}{'' if R['center'] else ' + center'} = {want}; key {K['ego_nodes']}); center {cid}; "
                f"{len(ring)} companies on one circle {on_circle} (radius spread {round(max(radii) - min(radii), 2) if radii else None}); type groups in order {runs}, "
                f"each type together {grouped}; every person beside their company with a line {person_ok}; a line from the center to every company {spoke_ok}; "
                f"explaining sentence {ex_ok}")


def n8(cx, R, K):
    t = cx["press"]
    if not t:
        return False, "no headless result (no browser, no tab, or the page script stopped)"
    order = [x["person_id"] for x in R["P"]]
    kinds_ok = {k: v == [x["person_id"] for x in R["P"] if x["kind"] == k] for k, v in t.get("kinds", {}).items()}
    cos_ok = {k: v == [x["person_id"] for x in R["P"] if x["company_id"] == k] for k, v in t.get("cos", {}).items()}
    s = t.get("search", {})
    s_ok = (s.get("reyes") == [x["person_id"] for x in R["P"] if "reyes" in x["name"].lower()] and s.get("PRATT") == K["same_name"]["Owen Pratt"]
            and s.get("P-0033") == ["P-0033"])
    pan = t.get("panels", {})
    bad_pan = [pid for pid in order if pan.get(pid, {}).get("who") != pid or pan.get(pid, {}).get("touches") != [x["touch_id"] for x in R["by_p"].get(pid, [])]
               or pan.get(pid, {}).get("none") != (not R["by_p"].get(pid))]
    cc = t.get("coclick", {})
    bad_cc = [c["company_id"] for c in R["C"] if cc.get(c["company_id"], {}).get("view") != "people"
              or cc.get(c["company_id"], {}).get("rows") != [x["person_id"] for x in R["P"] if x["company_id"] == c["company_id"]]]
    ego = t.get("ego") == "ego" and t.get("egoShown") and t.get("egoClick") == {"view": "people", "who": "P-0033"}
    ok = (not t.get("error") and t.get("view0") == "people" and t.get("all") == order and set(kinds_ok) == set(R["kinds"]) and all(kinds_ok.values())
          and set(cos_ok) == set(R["cos"]) and all(cos_ok.values()) and s_ok and not bad_pan and len(pan) == len(order) and not bad_cc and ego)
    return ok, (f"error {t.get('error')}; first view {t.get('view0')}; all {len(t.get('all', []))} rows shown; filter by each of {len(kinds_ok)} kinds right "
                f"{sum(kinds_ok.values())}, each of {len(cos_ok)} companies right {sum(cos_ok.values())}; search right {s_ok}; {len(pan)} people clicked, touches "
                f"shown wrong for {bad_pan[:4]}; {len(cc)} company rows clicked, wrong {bad_cc[:4]}; ego network view and a click on a person {ego}")


def n9(cx, R, K):
    sec = section(cx["html"])
    btn = bool(re.search(r'<button[^>]*id="ct-add-field"[^>]*>Add your own company field</button>', sec))
    dlb = bool(re.search(r'<button[^>]*id="ct-download"[^>]*>Download as CSV</button>', sec))
    t = cx["press"]
    heads = t.get("heads") or []
    stored = json.loads(t["stored"]) if t.get("stored") else {}
    rows = list(csv.reader(io.StringIO(t.get("csv") or "")))
    want_head = HEADERS["companies"] + [FIELD]
    body = rows[1:]
    base_ok = len(body) == len(R["C"]) and all(r[:-1] == [c[h] for h in HEADERS["companies"]] for r, c in zip(body, R["C"]))
    vals = {r[0]: r[-1] for r in body if r}
    val_ok = vals.get("C-0002") == FIELD_VALUE and all(v == "" for k, v in vals.items() if k != "C-0002")
    stored_ok = FIELD in json.dumps(stored) and FIELD_VALUE in json.dumps(stored)
    d = t.get("download") or {}
    dl_ok = d.get("name") == "companies.csv" and d.get("size") == len((t.get("csv") or "").encode("utf-8")) and str(d.get("type", "")).startswith("text/csv")
    dup_ok = bool(t.get("dupMsg")) and t.get("headsDup") == len(heads)
    cl = t.get("cleared") or {}
    clear_ok = FIELD not in (cl.get("stored") or "") and FIELD not in cl.get("heads", [FIELD])
    ok = (btn and dlb and t.get("fieldInput") and FIELD in heads and rows and rows[0] == want_head and base_ok and val_ok and stored_ok and dl_ok and dup_ok and clear_ok)
    return ok, (f"buttons: add field {btn}, download {dlb}; added '{FIELD}': a column {FIELD in heads} with an input per row {t.get('fieldInput')}, kept in this "
                f"browser {stored_ok}; CSV {len(body)} rows (want {len(R['C'])}), header {rows[0] if rows else None}, every row equals companies.csv {base_ok}, value only on C-0002 {val_ok}; "
                f"download {d}; a repeat column name refused {dup_ok}; removed again {clear_ok}")


def build_swap(swap_rows, edit_build=None):
    """Copy the repo, replace the three contact files with swap_rows, rebuild the page in the copy, return (rc, page html, the real files unchanged)."""
    before = {k: sha(f"{DIR}/{k}.csv") for k in HEADERS}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        cp = os.path.join(tmp, "repo")
        shutil.copytree(ROOT, cp, ignore=shutil.ignore_patterns(".git", "video", "__pycache__", "screenshot-*.png", "*.mp4"))
        for k, rows in swap_rows.items():
            with open(os.path.join(cp, *DIR.split("/"), k + ".csv"), "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(HEADERS[k])
                w.writerows(rows)
        if edit_build:
            edit_build(cp)
        out = os.path.join(tmp, "out")
        r = subprocess.run([sys.executable, "-I", "-X", "utf8", os.path.join(cp, "dashboard", "build.py"), "--copy", "--out", out], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=cp, timeout=900)
        f = os.path.join(out, "index.html")
        page = open(f, encoding="utf-8").read() if os.path.exists(f) else ""
    same = before == {k: sha(f"{DIR}/{k}.csv") for k in HEADERS}
    return r.returncode, page, same


def n10(cx, R, K, edit_build=None):
    rc, page, same = build_swap(SWAP, edit_build)
    sec = section(page)
    tg = dict(tags(sec))
    rows = re.findall(r'<tr data-ct-person="([^"]+)"[^>]*>(.*?)</tr>', sec, re.S)
    want = [(r[0], r[1]) for r in SWAP["people"]]
    names = dict(want)
    got = [(i, names[i]) for i, body in rows if i in names and names[i] in html.unescape(body)]
    ids = [i for i, _ in rows]
    nodes = re.findall(r'<circle[^>]*\sdata-node="([^"]+)"', sec)
    sample_left = [n for n in ("Dana Reyes", "Palmquay Properties", "P-0054") if n in sec]
    ok = (rc == 0 and sec and ids == [w[0] for w in want] and got == want and tg.get("people") == "2" and tg.get("companies") == "2" and tg.get("touches") == "2"
          and tg.get("problems") == "0" and len(nodes) == 2 + 2 + 1 and "center" in nodes and not sample_left and same)
    return ok, (f"rebuilt in a temp copy from a 2-person set: build exit {rc}; people rows {ids} (want {[w[0] for w in want]}), names shown {len(got)} of 2; counts shown "
                f"people {tg.get('people')}, companies {tg.get('companies')}, touches {tg.get('touches')}, problems {tg.get('problems')}; ego nodes {len(nodes)} (2 + 2 + a center, "
                f"since the set has no Self row); sample names left on the tab {sample_left}; the real files untouched {same}")


def n11(cx, R, K):
    sec = section(cx["html"])
    vt = visible(sec)
    files = " ".join(open(p(f"{DIR}/{k}.csv"), encoding="utf-8").read() for k in HEADERS)
    hits = [m.group(0) for pat in BANNED for m in re.finditer(pat, vt + " " + files, re.I)]
    sample = bool(re.search(r"\bsample records\b|\billustrative\b", vt, re.I))
    box = re.search(r"<div[^>]*data-ct-swap[^>]*>(.*?)</div>", sec, re.S)
    bt = visible(box.group(1)) if box else ""
    box_ok = bool(box) and "Use it with your real people" in bt and all(f"{k}.csv" in bt for k in HEADERS) and "same headers" in bt and bool(re.search(r"\bID\w*\b", bt))
    own = re.search(r"<div[^>]*data-ct-own[^>]*>(.*?)</div>", sec, re.S)
    own_ok = bool(own) and re.search(r"this browser", visible(own.group(1)), re.I)
    rings = all(r in vt for r in R["rings"])
    return (not hits and sample and box_ok and own_ok and rings and len(vt) > 2000), (f"banned words or long dashes {hits[:5]} (tab and the three files); 'sample records' or 'illustrative' {sample}; "
                                                                                    f"use-your-own box names the three files, same headers, IDs {box_ok}; own-field box says it stays in this browser {bool(own_ok)}; "
                                                                                    f"every ring explained {rings}; {len(vt)} characters of text")


def n12(cx, R, K):
    P, C = R["P"], R["C"]
    bad_mail = [x["person_id"] for x in P if x["email"] and not re.match(r"^[\w.+-]+@[\w-]+(\.[\w-]+)*\.example$", x["email"])]
    bad_phone = [x["person_id"] for x in P if x["phone"] and not re.match(r"^\(555\) 010-\d{4}$", x["phone"])]
    bad_web = [c["company_id"] for c in C if c["website"] and (not c["website"].endswith(".example") or re.search(r"https?:|www\.", c["website"]))]
    staff = md_rows(read("company/people.md")) + md_rows(read("company/owner-team.md"))
    center = R["center"]
    pe = {(x["name"], x["email"]) for x in P if x["company_id"] == center}
    staff_miss = [s["Name"] for s in staff if (s.get("Name"), s.get("Email (reserved demo domain)")) not in pe]
    owners = [table(open(f, encoding="utf-8").read()) for f in sorted(glob.glob(p("owners/*/owner.md")))]
    oe = {(x["email"], x["phone"]) for x in P if R["cos"].get(x["company_id"], {}).get("type") == "Owner"}
    own_miss = [o.get("Contact email") for o in owners if (o.get("Contact email"), o.get("Phone")) not in oe]
    vendors = [table(open(f, encoding="utf-8").read()) for f in sorted(glob.glob(p("vendors/*/vendor.md")))]
    vmiss = []
    for v in vendors:
        c = next((c for c in C if c["name"] == v.get("Legal name") and c["type"] == "Contractor"), None)
        if not c or (v.get("Contact email"), v.get("Phone")) not in {(x["email"], x["phone"]) for x in P if x["company_id"] == c["company_id"]}:
            vmiss.append(v.get("Legal name"))
    sup = [r["Supplier"] for r in md_rows(read("company/approved-suppliers.md"))]
    sup_miss = [s for s in sup if s not in {c["name"] for c in C if c["type"] == "Supplier"}]
    crm = {d["owner_name"] for d in json.loads(read("crm/out/crm.json"))["deals"]}
    leads = [x["name"] for x in P if x["kind"] == "Lead"]
    lead_miss = [n for n in leads if n not in crm]
    ok = (not bad_mail and not bad_phone and not bad_web and staff and not staff_miss and len(owners) == 8 and not own_miss and len(vendors) == 8 and not vmiss
          and len(sup) == 3 and not sup_miss and leads and not lead_miss)
    return ok, (f"emails not on a .example domain {bad_mail}; phones not (555) 010-#### {bad_phone}; websites not .example {bad_web}; the story: {len(staff)} staff rows "
                f"in company/, missing or different {staff_miss}; {len(owners)} owners' email and phone, missing {own_miss}; {len(vendors)} contractors with their "
                f"office email and phone, missing {vmiss}; {len(sup)} approved suppliers, missing {sup_miss}; {len(leads)} leads all in the CRM, missing {lead_miss}")


CHECKS = [("N1 inputs locked", n1), ("N2 three files, exact headers, every row read", n2), ("N3 IDs unique and well formed", n3),
          ("N4 every link holds; tallies equal the key", n4), ("N5 the tab, its name, a lane link; renders with no script errors", n5),
          ("N6 every count shown equals the files", n6), ("N7 ego network: one node per company and person, grouped by type", n7),
          ("N8 search, filters, and each person's touches (pressed headless)", n8), ("N9 own company field and CSV download (pressed headless)", n9),
          ("N10 swap test: a 2-person set rebuilds to exactly those 2", n10), ("N11 wording and the two boxes", n11), ("N12 sample data only; the story matches the records", n12)]


def run_all(cx, R, K, quiet=False, only=None):
    out = []
    for i, (name, fn) in enumerate(CHECKS):
        if only is not None and i not in only:
            out.append((True, name, "skipped"))
            continue
        try:
            ok, c = fn(cx, R, K)
        except Exception as e:
            ok, c = False, f"crashed: {type(e).__name__}: {e}"
        out.append((bool(ok), name, c))
        if not quiet:
            print(f"{'PASS' if ok else 'FAIL'} - {name}\n       counted: {c}")
    return out


def selftest(cx, R, K):
    if not section(cx["html"]):
        print("FAIL - needs the Contacts tab built")
        return 1
    global ROOT
    real = ROOT
    caught, total = 0, 0

    def on_disk(desc, idx, fn):
        global ROOT  # the recount below reads the planted copy
        nonlocal caught, total
        total += 1
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            for d in ("crm", "tests", "company", "owners", "vendors"):
                shutil.copytree(os.path.join(real, d), os.path.join(tmp, d), ignore=shutil.ignore_patterns("__pycache__", "*.db"))
            fn(tmp)
            ROOT = tmp
            try:
                ok, _ = CHECKS[idx][1](cx, recount(), K)
            except Exception:
                ok = False
            finally:
                ROOT = real
        print(f"{'caught' if not ok else 'MISSED'} - {desc} -> {CHECKS[idx][0].split(' ')[0]}")
        caught += not ok

    def edit(rel, old, new):
        def f(tmp):
            fp = os.path.join(tmp, *rel.split("/"))
            s = open(fp, encoding="utf-8").read()
            assert old in s, f"selftest setup: {old!r} not in {rel}"
            open(fp, "w", encoding="utf-8", newline="").write(s.replace(old, new, 1))
        return f
    on_disk("a locked input edited (a touch's result)", 0, edit(f"{DIR}/touches.csv", "Sent quote Q-MH-1", "Sent quote Q-MH-2"))
    on_disk("a header renamed (ring -> tier)", 1, edit(f"{DIR}/people.csv", ",ring,", ",tier,"))
    on_disk("a person ID used twice", 2, edit(f"{DIR}/people.csv", "P-0002,", "P-0001,"))
    on_disk("a person's company not on the list", 3, edit(f"{DIR}/people.csv", "P-0010,Tomas Ferreira,Managing Member,C-0002", "P-0010,Tomas Ferreira,Managing Member,C-0099"))
    real_mail = "".join(["tomas", "@", "realmail", ".", "com"])  # built in pieces so this file passes Phase 2's P6 address scan
    on_disk("a real-looking email address", 11, edit(f"{DIR}/people.csv", "tomas@kestrelbay-air-heat.example", real_mail))

    def in_page(desc, idx, fn, browser_too=False):
        nonlocal caught, total
        total += 1
        c = copy.deepcopy({k: v for k, v in cx.items()})
        c["html"] = fn(c["html"])
        if browser_too:
            c = with_browser(c)
        ok = run_all(c, R, K, quiet=True, only={idx})[idx][0]
        print(f"{'caught' if not ok else 'MISSED'} - {desc} -> {CHECKS[idx][0].split(' ')[0]}")
        caught += not ok
    in_page("the nav button renamed", 4, lambda h: h.replace('data-tab-label="Contacts" aria-selected="false">Contacts</button>', 'data-tab-label="Contacts" aria-selected="false">People</button>', 1))
    in_page("a script error on the page", 4, lambda h: h.replace("</body>", "<script>undefinedFunctionCall();</script></body>", 1), True)
    in_page("a count shown off by one", 5, lambda h: re.sub(r'(data-ct="touches">)(\d+)', lambda m: m.group(1) + str(int(m.group(2)) + 1), h, count=1))
    in_page("a person's row dropped", 5, lambda h: re.sub(r'<tr data-ct-person="P-0020".*?</tr>', "", h, count=1, flags=re.S))
    in_page("one ego node missing", 6, lambda h: re.sub(r'<circle[^>]*data-node="P-0020"[^>]*>(?:</circle>)?', "", h, count=1))
    in_page("one touch renamed in the page's data", 7, lambda h: re.sub(r'(<script id="contacts-data"[^>]*>.*?)"T-0050"', r'\g<1>"T-9050"', h, count=1, flags=re.S), True)
    in_page("the own-field button removed", 8, lambda h: re.sub(r'<button[^>]*id="ct-add-field"[^>]*>.*?</button>', "", h, count=1, flags=re.S), True)
    in_page("'fake' on the tab", 10, lambda h: h.replace('<section data-tab="contacts"', '<section data-tab="contacts"><p>fake</p><x', 1))

    total += 1

    def ignore_swap(cp):  # the planted break: the build reads a stashed copy of the sample files, so swapping the real ones does nothing
        shutil.copytree(os.path.join(real, *DIR.split("/")), os.path.join(cp, "crm", "contacts-stash"))
        f = os.path.join(cp, "dashboard", "build.py")
        s = open(f, encoding="utf-8").read()
        assert 'CONTACTS_DIR = ("crm", "contacts")' in s, "selftest setup: CONTACTS_DIR line not found in build.py"
        open(f, "w", encoding="utf-8").write(s.replace('CONTACTS_DIR = ("crm", "contacts")', 'CONTACTS_DIR = ("crm", "contacts-stash")', 1))
    ok, _ = n10(cx, R, K, ignore_swap)
    print(f"{'caught' if not ok else 'MISSED'} - a build that ignores the swapped files -> N10")
    caught += not ok
    print(f"\nSELFTEST: {caught} of {total} planted breaks caught")
    return 0 if caught == total else 1


def main():
    K = json.loads(read("tests/answer-key-4f.json"))
    R = recount()
    cx = load()
    if "--selftest" in sys.argv:
        return selftest(cx, R, K)
    res = run_all(cx, R, K)
    n = sum(1 for ok, _, _ in res if ok)
    print(f"\nRESULT: {n} of {len(res)} checks PASS")
    return 0 if n == len(res) == N_CHECKS else 1


if __name__ == "__main__":
    sys.exit(main())
