"""Page decisions acceptance check: every Approve or Reject made on the dashboard becomes a row in the system's own log
(working demo, sample records).

Written 12/18/2026 before the Download button, tools/decisions.py, or the /decisions skill existed. It never imports
dashboard/build.py or tools/decisions.py: it reads the page and the logs itself, presses the page's buttons in a headless
browser (Edge, else Chrome) on a throwaway copy with its own throwaway profile, and runs the import script only on a
throwaway copy of the logs, so the real logs are never written.

    python -I -X utf8 tests/check_decisions.py              D1-D7, prints what it counted, exit 1 on any FAIL
    python -I -X utf8 tests/check_decisions.py --selftest   plants one break per check in a temp copy; each must FAIL its own check
Options: --root DIR (check a copy) · --copy (accepted for symmetry with the other checks; nothing here needs the author's machine)

The contract (dashboard/README.md, "Rule: page decisions reach the system's log"):
- The Audit log tab has button[data-ap-download] "Download decisions" and [data-ap-dlmsg]. With no decisions it saves nothing
  and says so. Otherwise it saves palmquay-decisions-YYYY-MM-DD-HHMMSS.json: {"format": "palmquay-page-decisions", "version": 1,
  "exported", "page", "rows": [{"time", "utc_offset", "approver", "card", "card_title", "subject", "fingerprint", "decision",
  "reason", "change"}]}, one row per decision in the tab's table, in the order made.
- tools/decisions.py import FILE appends one row per new decision to audit/decisions-log.csv (timestamp = when the person clicked,
  actor = the approver named on the card: the page has no sign-in, so it can't tell who clicked; action approve_fix / reject_fix) with a SHA-256 chain link in audit/decisions-log.chain.txt (the same
  chain as every other log: link = SHA-256(previous link + newline + row), the first previous link = SHA-256 of the header).
  A decision already in the log is skipped. Any bad row refuses the whole file and writes nothing; so does a broken chain.
- tools/decisions.py show prints every logged decision with the name on the card, what, and when; verify-log prints
  "decisions log: N rows, N of N chain links verify -> OK". The /decisions skill runs import, then show.
- The Audit log tab shows the log's rows (table[data-dec-log], one tr[data-dec-row] each) and counts ([data-dec-summary]
  data-dec-rows / data-dec-links). The Overview's [data-lastrun] is the newest time any audit log row was written.
"""
import csv
import glob
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(HERE)
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
HEADER = "timestamp,actor,subject,action,detail,result"
LOG, CHAIN = ("audit", "decisions-log.csv"), ("audit", "decisions-log.chain.txt")
REASON = "Checked by phone: already settled"
FILE_RX = re.compile(r"^palmquay-decisions-(\d{4}-\d{2}-\d{2})-(\d{6})\.json$")
TIME_RX = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")


def p(root, *a):
    return os.path.join(root, *a)


def read(root, *a):
    f = p(root, *a)
    return open(f, encoding="utf-8").read() if os.path.exists(f) else ""


def sha_file(f):
    return hashlib.sha256(open(f, "rb").read()).hexdigest() if os.path.exists(f) else None


def own_chain(root):
    """(rows, links that verify, links on file), recomputed here, never by the tool."""
    raw = open(p(root, *LOG), encoding="utf-8", newline="").read() if os.path.exists(p(root, *LOG)) else ""
    lines = raw.rstrip("\n").split("\n") if raw else []
    if not lines or lines[0].rstrip("\r") != HEADER:
        return -1, 0, 0
    links = read(root, *CHAIN).split()
    h, ok = hashlib.sha256(HEADER.encode()).hexdigest(), 0
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line.rstrip("\r")).encode("utf-8")).hexdigest()
        ok += i < len(links) and links[i] == h
    return len(lines) - 1, ok, len(links)


def log_rows(root):
    return list(csv.DictReader(io.StringIO(read(root, *LOG))))


def page_cards(page_html):
    """Each Approve card on the page: id -> fingerprint, approver ("Name, Role"), title, subject."""
    out = {}
    for m in re.finditer(r'<article class="ap-card"[^>]*>', page_html):
        a = {k: html.unescape(v) for k, v in re.findall(r'(data-[\w-]+)="([^"]*)"', m.group(0))}
        if "data-ap-card" in a:
            out[a["data-ap-card"]] = {"fp": a.get("data-fp", ""), "approver": f'{a.get("data-decider", "")}, {a.get("data-role", "")}',
                                      "title": a.get("data-title", ""), "subject": a.get("data-subject", ""), "change": a.get("data-change", "")}
    return out


def section(page_html, tab):
    m = re.search(r'<section data-tab="%s"[^>]*>(.*?)</section>' % tab, page_html, re.S)
    return m.group(1) if m else ""


def tool(root, *args):
    r = subprocess.run([sys.executable, "-I", "-X", "utf8", p(root, "tools", "decisions.py")] + list(args), capture_output=True,
                       text=True, encoding="utf-8", errors="replace", cwd=root, timeout=120)
    return r.returncode, r.stdout + r.stderr


def doc(rows):
    return {"format": "palmquay-page-decisions", "version": 1, "exported": "2026-12-18T13:30:00-06:00", "page": "check", "rows": rows}


def row(cards, cid, decision, time, reason="", offset="-06:00"):
    c = cards[cid]
    return {"time": time, "utc_offset": offset, "approver": c["approver"], "card": cid, "card_title": c["title"], "subject": c["subject"],
            "fingerprint": c["fp"], "decision": decision, "reason": reason, "change": c["change"] if decision == "approved" else ""}


def newest_written(root):
    """(time, file): the newest moment any audit log row was written, on this machine's clock: every other log's timestamp
    column, plus each import time the decisions log records in its detail. The decisions log's own timestamp column is left out:
    it is the click, on the clock of whatever computer clicked, which may sit in another time zone."""
    best = ("", "")
    for f in sorted(glob.glob(p(root, "audit", "*.csv"))):
        name = "audit/" + os.path.basename(f)
        dec = name.endswith("decisions-log.csv")
        for r in csv.DictReader(io.StringIO(open(f, encoding="utf-8").read())):
            for t in ([] if dec else [r.get("timestamp", "")]) + (re.findall(r"imported (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", r.get("detail", ""))
                                                               if dec else []):
                if TIME_RX.match(t or "") and t > best[0]:
                    best = (t, name)
    return best


# ------------------------------------------------------------- the browser run -------------------------------------------------------------
# On a copy of the page: reset, press Download with nothing decided (must save nothing and say so), approve card 1, reject
# card 2 with a reason, press Download. The file the page hands the browser is caught as it is made (the Blob it builds and
# the download name), so nothing lands in a real Downloads folder. Everything it sees goes into one JSON attribute on <body>.
DRIVER = r"""
<script>
(function(){
  var out={files:[],names:[]};
  function q(s,r){return (r||document).querySelector(s);} function qa(s,r){return [].slice.call((r||document).querySelectorAll(s));}
  try{
    var OB=window.Blob,lastBlob=null;
    window.Blob=function(parts,o){lastBlob=parts.map(String).join('');return new OB(parts,o);};window.Blob.prototype=OB.prototype;
    var oc=HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click=function(){if(this.hasAttribute('download')){out.names.push(this.getAttribute('download'));out.files.push(lastBlob);return;}return oc.call(this);};
    q('[data-ap-reset]').click();
    var btn=q('section[data-tab="audit"] button[data-ap-download]');out.hasButton=!!btn;out.buttonText=btn?btn.textContent:'';
    if(btn){btn.click();}
    out.emptyFiles=out.files.length;out.emptyMsg=(q('[data-ap-dlmsg]')||{}).textContent||'';
    var ids=qa('[data-ap-card]').map(function(c){return c.getAttribute('data-ap-card');}),a=ids[0],b=ids[1];out.a=a;out.b=b;
    q('[data-ap-approve]',q('[data-ap-card="'+a+'"]')).click();
    q('[data-ap-reject]',q('[data-ap-card="'+b+'"]')).click();q('[data-ap-reason]',q('[data-ap-card="'+b+'"]')).value='REASON';
    q('[data-ap-confirm]',q('[data-ap-card="'+b+'"]')).click();
    out.table=qa('table[data-ap-log] tr[data-ap-row]').map(function(r){return [].slice.call(r.cells).map(function(c){return c.textContent;});});
    if(btn){btn.click();}
    out.msg=(q('[data-ap-dlmsg]')||{}).textContent||'';out.when=new Date().toISOString();
  }catch(e){out.error=String(e&&e.stack||e);}
  document.body.setAttribute('data-dec-test',JSON.stringify(out));
})();
</script>
""".replace("REASON", REASON)


def browser():
    return next((x for x in BROWSERS if os.path.exists(x)), None)


def drive(page_html):
    b = browser()
    if not b:
        return {"error": "no Edge or Chrome on this machine"}, None
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        f = os.path.join(tmp, "page.html")
        open(f, "w", encoding="utf-8").write(page_html.replace("</body>", DRIVER + "</body>", 1))
        prof = os.path.join(tmp, "profile")
        url = "file:///" + f.replace("\\", "/") + "#tab=audit"
        r = subprocess.run([b, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--virtual-time-budget=8000",
                            "--window-size=1440,1600", "--dump-dom", url], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    m = re.search(r'<body[^>]*\sdata-dec-test="([^"]*)"', r.stdout)
    errs = re.search(r'<body[^>]*\sdata-errors="(\d+)"', r.stdout)
    if not m:
        return {"error": "no page came back: " + (r.stderr or "")[-200:]}, None
    try:
        return json.loads(html.unescape(m.group(1))), errs.group(1) if errs else None
    except ValueError:
        return {"error": "driver output unreadable"}, None


def scratch(root, tmp):
    """A throwaway copy of what the import touches: the logs, the page it checks cards against, and the script."""
    dst = os.path.join(tmp, "repo")
    shutil.copytree(p(root, "audit"), os.path.join(dst, "audit"), ignore=shutil.ignore_patterns("discarded-*"))
    os.makedirs(os.path.join(dst, "dashboard"))
    shutil.copy2(p(root, "dashboard", "index.html"), os.path.join(dst, "dashboard", "index.html"))
    os.makedirs(os.path.join(dst, "tools"))
    if os.path.exists(p(root, "tools", "decisions.py")):
        shutil.copy2(p(root, "tools", "decisions.py"), os.path.join(dst, "tools", "decisions.py"))
    return dst


# ------------------------------------------------------------- the checks -------------------------------------------------------------
def run(root):
    res = []
    rec = lambda ok, name, detail: res.append((bool(ok), name, detail))
    page_html = read(root, "dashboard", "index.html")
    audit_html, over_html = section(page_html, "audit"), section(page_html, "overview")
    cards = page_cards(page_html)
    rows_now = log_rows(root)
    n_rows, n_ok, n_links = own_chain(root)

    # D1 the Audit log tab: the Download button, where the rows go, and the system's own decisions log shown row for row
    btn = re.search(r"<button[^>]*data-ap-download[^>]*>([^<]*)</button>", audit_html)
    summ = re.search(r'<[^>]*data-dec-summary[^>]*data-dec-rows="(\d+)"[^>]*data-dec-links="(\d+)"', audit_html)
    shown = len(re.findall(r"<tr[^>]*data-dec-row", audit_html))
    shown_times = re.findall(r'<tr[^>]*data-dec-row[^>]*data-t="([^"]+)"', audit_html)
    says = {"download": "Download decisions" in re.sub(r"<[^>]+>", " ", audit_html), "dlmsg": "data-ap-dlmsg" in audit_html,
            "import step named": "tools/decisions.py import" in audit_html,
            "no site address read": not re.search(r"location\.(host|hostname|pathname|href|origin)", page_html or "")}
    ok = (btn is not None and (btn.group(1).strip() == "Download decisions") and all(says.values()) and summ is not None
          and n_rows >= 0 and int(summ.group(1)) == n_rows == shown and int(summ.group(2)) == n_ok == n_rows
          and shown_times == [r["timestamp"] for r in rows_now])
    rec(ok, "D1 the Audit log tab has a Download decisions button, names the import step, shows the system's decisions log row for row, and the page never reads its own address into the file",
        f"button {btn.group(1).strip() if btn else None!r}; says {says}; decisions log on disk {n_rows} rows ({n_ok} of {n_links} links "
        f"verify, recounted here); page says {summ.groups() if summ else None}, shows {shown} rows, times match {shown_times == [r['timestamp'] for r in rows_now]}")

    # D2 in a browser: Download with nothing decided saves nothing; approve one, reject one with a reason, Download: one dated file
    got, errs = drive(page_html) if page_html else ({"error": "no page"}, None)
    names, files = got.get("names") or [], got.get("files") or []
    try:
        dl = json.loads(files[0]) if len(files) == 1 else {}
    except (ValueError, TypeError):
        dl = {}
    rws = dl.get("rows") or []
    a, b = got.get("a"), got.get("b")
    table = got.get("table") or []
    want = {"a": {"card": a, "decision": "approved", "reason": "", "fingerprint": cards.get(a, {}).get("fp"), "approver": cards.get(a, {}).get("approver"),
                  "change": cards.get(a, {}).get("change")},
            "b": {"card": b, "decision": "rejected", "reason": REASON, "fingerprint": cards.get(b, {}).get("fp"), "approver": cards.get(b, {}).get("approver"),
                  "change": ""}}
    bad = []
    for i, key in enumerate(("a", "b")):
        r = rws[i] if i < len(rws) else {}
        bad += [f"row {i + 1} {f}: {r.get(f)!r} (want {v!r})" for f, v in want[key].items() if r.get(f) != v]
        t_page = table[i][0].replace(" ", "T") if i < len(table) else None
        if not TIME_RX.match(r.get("time") or "") or r.get("time") != t_page:
            bad.append(f"row {i + 1} time {r.get('time')!r} vs the page's {t_page!r}")
        if not re.match(r"^[+-]\d{2}:\d{2}$", r.get("utc_offset") or ""):
            bad.append(f"row {i + 1} utc_offset {r.get('utc_offset')!r}")
        if cards.get(r.get("card"), {}).get("title") != r.get("card_title"):
            bad.append(f"row {i + 1} card_title")
    fm = FILE_RX.match(names[0]) if len(names) == 1 else None
    if not fm or not (got.get("table") and fm.group(1) == table[-1][0][:10]):
        bad.append(f"file name {names}")
    if dl.get("page") not in ("a copy of the dashboard on this computer", "the hosted dashboard"):
        bad.append(f"page {dl.get('page')!r} (want fixed words, never an address or a folder)")
    if dl.get("format") != "palmquay-page-decisions" or dl.get("version") != 1 or len(rws) != 2 or len(table) != 2:
        bad.append(f"format {dl.get('format')} v{dl.get('version')}, {len(rws)} rows, page table {len(table)} rows")
    empty_ok = got.get("emptyFiles") == 0 and bool((got.get("emptyMsg") or "").strip())
    ok = got.get("hasButton") and empty_ok and not bad and not got.get("error") and errs == "0"
    rec(ok, "D2 in a browser: Download with nothing decided saves nothing and says so; after an approve and a reject it saves one dated file with both rows (time, approver, card, decision, reason)",
        f"button on the Audit log tab {got.get('hasButton')}; empty press: {got.get('emptyFiles')} files, message {(got.get('emptyMsg') or '')[:70]!r}; "
        f"then {len(names)} file(s) {names}, {len(rws)} rows, page table {len(table)} rows; problems {bad[:5]}; script errors {errs}; "
        f"error {(got.get('error') or 'none')[:160]}")

    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        dst = scratch(root, tmp)
        others = {f: sha_file(f) for f in glob.glob(os.path.join(dst, "audit", "*")) if os.path.basename(f) not in (LOG[1], CHAIN[1])}
        base_rows, _, _ = own_chain(dst)
        fa = os.path.join(tmp, "from-the-page.json")
        if rws:  # the file the browser made, as it came out
            open(fa, "w", encoding="utf-8").write(files[0])
            first = [(r["card"], r["decision"], r["time"], r["approver"], r.get("reason", "")) for r in rws]
        else:  # no browser file: the check writes its own, so D3-D6 still test the import
            mine = [row(cards, c, d, t, why) for c, d, t, why in ((list(cards)[0], "approved", "2026-12-18T13:05:22", ""),
                                                                (list(cards)[1], "rejected", "2026-12-18T13:06:40", REASON))] if len(cards) >= 2 else []
            json.dump(doc(mine), open(fa, "w", encoding="utf-8"))
            first = [(r["card"], r["decision"], r["time"], r["approver"], r["reason"]) for r in mine]

        # D3 import: one row per decision, the click time as the timestamp, each locked to the row before; no other log touched
        rc1, out1 = tool(dst, "import", fa)
        got_rows = log_rows(dst)[base_rows:] if base_rows >= 0 else []
        r_n, r_ok, r_links = own_chain(dst)
        bad3 = []
        for i, (cid, dec, t, who, why) in enumerate(first):
            r = got_rows[i] if i < len(got_rows) else {}
            act = "approve_fix" if dec == "approved" else "reject_fix"
            if r.get("timestamp") != t or r.get("actor") != who or r.get("action") != act or r.get("subject") != cards.get(cid, {}).get("subject"):
                bad3.append(f"row {i + 1}: {[r.get(x) for x in ('timestamp', 'actor', 'subject', 'action')]} vs {[t, who, cards.get(cid, {}).get('subject'), act]}")
            det = r.get("detail", "")
            if cid not in det or cards.get(cid, {}).get("fp", "?") not in det or (why and why not in det) or not re.search(r"imported \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", det):
                bad3.append(f"row {i + 1} detail lacks the card, fingerprint, reason, or import time: {det[:120]!r}")
            if dec == "approved" and f'change: {cards.get(cid, {}).get("change", "?")};' not in det:
                bad3.append(f"row {i + 1} detail lacks the card's own change text: {det[:120]!r}")
        # a decision clicked well before the import (the browser's clicks above happen seconds before it): its row keeps the click time;
        # its reason was typed on two lines (the reject box is a textarea): the log keeps it on one line, so the row stays one line and the chain verifies
        fc = os.path.join(tmp, "earlier.json")
        early = "2026-11-30T09:15:30"
        json.dump(doc([row(cards, list(cards)[3], "rejected", early, "The owner mailed\nthe deed on 11/28 ")] if len(cards) >= 4 else []), open(fc, "w", encoding="utf-8"))
        rce, oute = tool(dst, "import", fc)
        er = log_rows(dst)[-1] if log_rows(dst) else {}
        if rce != 0 or er.get("timestamp") != early or "reason: The owner mailed the deed on 11/28;" not in er.get("detail", ""):
            bad3.append(f"a decision clicked at {early}, reason typed on two lines: exit {rce}, logged as {er.get('timestamp')!r}, {er.get('detail', '')[:160]!r}, tool {oute.strip()[-120:]!r}")
        r_n, r_ok, r_links = own_chain(dst)
        touched = [os.path.basename(f) for f, h in others.items() if sha_file(f) != h]
        said = re.search(r"(\d+) new, logged; (\d+) already logged, skipped", out1)
        ok3 = (rc1 == 0 and len(got_rows) == len(first) == 2 and not bad3 and r_ok == r_n == r_links and r_n == base_rows + 3 and not touched
               and said is not None and said.groups() == ("2", "0"))
        rec(ok3, "D3 import: each decision becomes one row in audit/decisions-log.csv (when it was clicked, the name on the card, which card, the change or the reason, a reason typed on two lines kept on one), locked to the row before; no other log changes",
            f"exit {rc1}; tool says {said.group(0) if said else out1.strip()[-120:]!r}; then 1 decision clicked {early} with a two-line reason: logged as {er.get('timestamp')!r}; "
            f"rows {base_rows} -> {r_n}, {r_ok} of {r_links} links verify (recounted here); problems {bad3[:3]}; other audit files changed {touched} of {len(others)}")

        # D4 import again: nothing new; a later file holding one old and one new decision adds only the new one
        rc2, out2 = tool(dst, "import", fa)
        n_after2, _, _ = own_chain(dst)
        again = re.search(r"(\d+) new, logged; (\d+) already logged, skipped", out2)
        fb = os.path.join(tmp, "later.json")
        third = list(cards)[2] if len(cards) >= 3 else None
        old = json.load(open(fa, encoding="utf-8"))["rows"][:1]
        json.dump(doc(old + ([row(cards, third, "approved", "2026-12-18T13:09:05")] if third else [])), open(fb, "w", encoding="utf-8"))
        rc3, out3 = tool(dst, "import", fb)
        n_after3, ok_after3, _ = own_chain(dst)
        later = re.search(r"(\d+) new, logged; (\d+) already logged, skipped", out3)
        ok4 = (rc2 == 0 and again is not None and again.groups() == ("0", "2") and n_after2 == r_n and rc3 == 0 and later is not None
               and later.groups() == ("1", "1") and n_after3 == r_n + 1 == ok_after3 and log_rows(dst)[-1].get("subject") == cards.get(third, {}).get("subject"))
        rec(ok4, "D4 a decision already in the log is skipped: the same file again adds 0; a later file with 1 old and 1 new decision adds 1",
            f"again: exit {rc2}, {again.group(0) if again else out2.strip()[-100:]!r}, rows {r_n} -> {n_after2}; later file: exit {rc3}, "
            f"{later.group(0) if later else out3.strip()[-100:]!r}, rows {n_after2} -> {n_after3}")

        # D5 refusals: each bad file, and a log whose past row was edited, stops the import with nothing written. It runs on its own
        # fresh copy holding one good import, and each bad file meets a log whose chain verifies, so a refusal can't come from D3 or D4
        # leaving a broken log behind: a refusal that blames the chain doesn't count for a bad file.
        dst = scratch(root, os.path.join(tmp, "d5"))
        c0 = list(cards)[0] if cards else "none"
        good = row(cards, c0, "approved", "2026-12-18T14:00:00") if cards else {}
        fs = os.path.join(tmp, "d5-start.json")
        json.dump(doc([row(cards, list(cards)[1], "rejected", "2026-12-18T13:59:00", REASON)] if len(cards) >= 2 else []), open(fs, "w", encoding="utf-8"))
        rcs, _ = tool(dst, "import", fs)
        n5, ok5s, l5 = own_chain(dst)
        start_ok = rcs == 0 and n5 == ok5s == l5 and n5 >= 1
        # the words each refusal must print: its own cause, as the tool states it
        cause = {"a reject with no reason": "a reject with no reason", "a card not on the page": "is not on this page",
                 "a fingerprint that is not the page's": "fingerprint '0000", "an approver who is not the card's": "is not the person named on the card",
                 "a time that is not a time": "time 'yesterday'", "a file not from the page": "not a decisions file from the page",
                 "one bad row among good ones": "row 2: decision 'maybe'", "a change the card does not offer": "is not the card's own change",
                 "a value that is not text": "utc_offset is not text", "a version that is not 1": "not a decisions file from the page",
                 "a past row edited": "chain doesn't verify"}
        bads = {"a reject with no reason": doc([dict(row(cards, c0, "rejected", "2026-12-18T14:00:01"), reason="")]) if cards else {},
                "a card not on the page": doc([dict(good, card="owner-nobody")]),
                "a fingerprint that is not the page's": doc([dict(good, fingerprint="0" * 16)]),
                "an approver who is not the card's": doc([dict(good, approver="Someone Else, Intern")]),
                "a time that is not a time": doc([dict(good, time="yesterday")]),
                "a file not from the page": dict(doc([good]), format="something-else"),
                "one bad row among good ones": doc([good, dict(good, time="2026-12-18T14:00:02", decision="maybe")]),
                "a change the card does not offer": doc([dict(good, change="Insurance policy number: DEMO-GL-0004 \u2192 DEMO-GL-9999")]),
                "a value that is not text": doc([dict(good, utc_offset=5)]),
                "a version that is not 1": dict(doc([good]), version=True)}
        refused, wrote = {}, {}
        for what, body in bads.items():
            f = os.path.join(tmp, "bad.json")
            json.dump(body, open(f, "w", encoding="utf-8"))
            before = (sha_file(p(dst, *LOG)), sha_file(p(dst, *CHAIN)))
            cn, cok, cl = own_chain(dst)
            rc, out = tool(dst, "import", f)
            refused[what] = rc == 3 and "REFUSED" in out and cn == cok == cl and "chain doesn't verify" not in out and cause[what] in out
            wrote[what] = (sha_file(p(dst, *LOG)), sha_file(p(dst, *CHAIN))) != before
        # a past row edited by hand: the chain no longer verifies, so the import refuses to add to it
        lines = open(p(dst, *LOG), encoding="utf-8", newline="").read().split("\n") if os.path.exists(p(dst, *LOG)) else []
        if len(lines) > 1 and lines[1]:
            lines[1] = lines[1].replace("approve_fix", "reject_fix", 1) if "approve_fix" in lines[1] else lines[1] + " "
            open(p(dst, *LOG), "w", encoding="utf-8", newline="").write("\n".join(lines))
        fg = os.path.join(tmp, "good.json")
        json.dump(doc([good]), open(fg, "w", encoding="utf-8"))
        before = (sha_file(p(dst, *LOG)), sha_file(p(dst, *CHAIN)))
        rc, out = tool(dst, "import", fg)
        refused["a past row edited"] = rc == 3 and "REFUSED" in out and cause["a past row edited"] in out
        wrote["a past row edited"] = (sha_file(p(dst, *LOG)), sha_file(p(dst, *CHAIN))) != before
        rcv, outv = tool(dst, "verify-log")
        ok5 = start_ok and all(refused.values()) and not any(wrote.values()) and rcv == 3 and "BROKEN" in outv and len(refused) == 11
        rec(ok5, "D5 refusals: a reject with no reason, an unknown card, a wrong fingerprint or approver, a bad time, a file not from the page, one bad row among good ones, a change the card does not offer, a value that is not text, a version that is not 1, and an edited past row each stop the import with nothing written, each naming its own cause",
            f"fresh copy, 1 good import first: {'ok' if start_ok else 'FAILED'} ({n5} rows, {ok5s} of {l5} links); each bad file met a log that verifies and the refusal printed its own cause: "
            f"{sum(refused.values())} of {len(refused)} refused, {sum(wrote.values())} wrote anyway; refused {refused}; verify-log on the edited log: exit {rcv}, "
            f"{outv.strip()[-80:]!r}")

    # D6 what the next Claude Code run sees: show prints who, what, and when for every row; verify-log counts the chain; the skill runs both
    with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
        dst = scratch(root, tmp)
        base_rows, _, _ = own_chain(dst)
        f = os.path.join(tmp, "two.json")
        two = [row(cards, c, d, t, why) for c, d, t, why in ((list(cards)[0], "approved", "2026-12-18T13:05:22", ""),
                                                            (list(cards)[1], "rejected", "2026-12-18T13:06:40", REASON))] if len(cards) >= 2 else []
        json.dump(doc(two), open(f, "w", encoding="utf-8"))
        tool(dst, "import", f)
        rcs, outs = tool(dst, "show")
        rcv, outv = tool(dst, "verify-log")
        n6, ok6_, _ = own_chain(dst)
        lines = [l for l in outs.splitlines() if l.startswith("- ")]
        miss = []
        for r in log_rows(dst):
            t = r["timestamp"].replace("T", " ")
            if not any(t in l and r["actor"] in l and r["subject"] in l and ("approved" if r["action"] == "approve_fix" else "rejected") in l for l in lines):
                miss.append(t)
        vm = re.search(r"decisions log: (\d+) rows, (\d+) of (\d+) chain links verify -> OK", outv)
        skill = read(root, ".claude", "skills", "decisions", "SKILL.md")
        skill_ok = {"import": "tools/decisions.py import" in skill, "show": "tools/decisions.py show" in skill,
                    "never acts on it": bool(re.search(r"\bnever\b", skill, re.I)), "named": bool(re.search(r"^name:\s*decisions\s*$", skill, re.M))}
        ok6 = (rcs == 0 and len(lines) == n6 == base_rows + 2 and not miss and rcv == 0 and vm is not None and vm.groups() == (str(n6), str(ok6_), str(n6))
               and all(skill_ok.values()))
        rec(ok6, "D6 what the next Claude Code run sees: show prints every decision with when, who, the card, and the decision; verify-log counts the chain; the /decisions skill runs import then show",
            f"show: exit {rcs}, {len(lines)} lines for {n6} rows, rows missing their when/who/what {miss}; verify-log: exit {rcv}, "
            f"{vm.group(0) if vm else outv.strip()[-80:]!r}; skill {skill_ok}")

    # D7 the Overview's Last run stamp = the newest time any audit log row was written (an import's time counts for the decisions log)
    want_t, want_f = newest_written(root)
    lr = re.search(r'<[^>]*data-lastrun="([^"]*)"[^>]*data-lastrun-src="([^"]*)"[^>]*>(.*?)</p>', over_html, re.S)
    txt = re.sub(r"<[^>]+>", "", lr.group(3)) if lr else ""
    ok7 = (lr is not None and want_t and lr.group(1) == want_t and lr.group(2) == want_f and want_t[:16].replace("T", " ") in txt
           and "Last system run" in txt)
    rec(ok7, "D7 the Overview's Last system run stamp is the newest time any audit log row was written, recounted from the logs",
        f"newest by the logs {want_t} in {want_f}; page says {lr.group(1) if lr else None} in {lr.group(2) if lr else None}: {txt.strip()[:110]!r}")
    return res


def report(res):
    for ok, name, detail in res:
        print(("PASS" if ok else "FAIL"), "-", name, "-", detail)
    n = sum(ok for ok, _, _ in res)
    print(f"RESULT: {n} of {len(res)} checks PASS")
    return n == len(res) and len(res) == 7


def selftest():
    """One planted break per check, each in a temp copy; each must make its own check FAIL."""
    page, tool_ = "dashboard/index.html", "tools/decisions.py"
    breaks = [("D1", "the Download button lost its hook", page, "data-ap-download>", "data-ap-dl>"),
              ("D2", "the downloaded file drops the reject reason", page, "reason:(r.action==='reject_fix'?why:'')", "reason:''"),
              ("D3", "a chain link made without the row before it", tool_, 'sha256((prev + "\\n" + line)', 'sha256(("" + "\\n" + line)'),
              ("D3", "the log keeps the import time, not the click", tool_, "[r[\"time\"], r[\"approver\"]", "[now(), r[\"approver\"]"),
              ("D4", "a decision already logged is logged again", tool_, "if key in seen:", "if False:"),
              ("D3", "a reason typed on two lines goes into the log as typed", tool_, 'v["reason"] = " ".join(v["reason"].split())', 'v["reason"] = v["reason"]'),
              ("D5", "a reject with no reason is accepted", tool_, 'if v["decision"] == "rejected" and not v["reason"]:', "if False:"),
              ("D5", "a change the card does not offer is accepted", tool_, 'if v["change"] and " ".join(v["change"].split()) != c["change"]:', "if False:"),
              ("D5", "a value that is not text is accepted", tool_, "if odd:", "if False:"),
              ("D5", "JSON true passes as version 1", tool_, 'type(doc.get("version")) is not int or ', ""),
              ("D6", "show leaves out when it happened", tool_, 'print(f"- {when}', 'print(f"- '),
              ("D7", "the Last run stamp shows a wrong time", page, 'data-lastrun="', 'data-lastrun="1')]
    caught = 0
    for code, what, f, a, b in breaks:
        with tempfile.TemporaryDirectory(prefix="pq-check-", ignore_cleanup_errors=True) as tmp:
            dst = os.path.join(tmp, "repo")
            for d in ("audit", "dashboard", "tools", ".claude"):
                if os.path.isdir(os.path.join(ROOT, d)):
                    shutil.copytree(os.path.join(ROOT, d), os.path.join(dst, d),
                                    ignore=shutil.ignore_patterns("__pycache__", "*.png", "discarded-*"))
            fp = os.path.join(dst, *f.split("/"))
            old = open(fp, encoding="utf-8").read() if os.path.exists(fp) else ""
            new = old.replace(a, b, 1)
            planted = new != old
            open(fp, "w", encoding="utf-8", newline="").write(new)
            r = {n.split()[0]: ok for ok, n, _ in run(dst)}
            hit = planted and r.get(code) is False
            caught += hit
            print(f"self-test: {what} -> {code} {'caught' if hit else 'MISSED'}{'' if planted else ' (not planted: text not found)'}")
    print(f"self-test: {caught} of {len(breaks)} breaks caught")
    return caught == len(breaks)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(0 if selftest() else 1)
    sys.exit(0 if report(run(ROOT)) else 1)
