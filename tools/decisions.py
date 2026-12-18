"""Page decisions into the system's own log (working demo, sample records). A plain script with no AI model in it.

An Approve or Reject on the dashboard's "Approve and watch it land" tab is saved in that browser only. The Audit log tab's
"Download decisions" button saves those rows as a dated file (palmquay-decisions-YYYY-MM-DD-HHMMSS.json). This script reads
that file into audit/decisions-log.csv, one row per decision, each locked to the row before it by a SHA-256 chain link in
audit/decisions-log.chain.txt (the same chain as every other log here), so the next Claude Code run sees what was decided, on which
card, when, and in whose name. The name is the person the card names: the page has no sign-in, so it can't tell who clicked.

    python -I -X utf8 tools/decisions.py import <file>   check every row, then append the new ones (a decision already logged is skipped)
    python -I -X utf8 tools/decisions.py show            print every logged decision: when, who, the card, the decision, the reason (read-only)
    python -I -X utf8 tools/decisions.py verify-log      recompute the chain (read-only)

Each row: timestamp = when the person clicked (the page's own clock), actor = the approver named on the card, subject, action
(approve_fix or reject_fix), detail (decision id, card, fingerprint, the clock's UTC offset, the card's own change or the reason,
when and from which file it was imported), result. It logs what a person decided; it applies no fix, sends nothing, and changes no
other record. Any bad row (an unknown card, a fingerprint, approver or change text that isn't the page's, a reject with no reason,
a bad time, a value that isn't text) refuses the whole file and writes nothing; so does a chain that doesn't verify. A reason typed
on several lines is logged on one, so each log row stays one line. The cards are read from dashboard/index.html.

Exit codes: 0 ok, 3 refused (nothing written).
"""
import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import sys

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "audit", "decisions-log.csv")
CHAIN = os.path.join(ROOT, "audit", "decisions-log.chain.txt")
PAGE = os.path.join(ROOT, "dashboard", "index.html")
HEADER = "timestamp,actor,subject,action,detail,result"
FORMAT = "palmquay-page-decisions"
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}")  # ASCII digits only (\d would take any script's digits)
OFFSET = re.compile(r"[+-][0-9]{2}:[0-9]{2}")
ACTION = {"approved": ("approve_fix", "approved on the page"), "rejected": ("reject_fix", "rejected on the page")}
FIELDS = ("time", "utc_offset", "approver", "card", "fingerprint", "decision", "reason", "change")


class Refused(Exception):
    pass


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def chain_ok():
    """(ok, rows, links that verify): recompute the chain over every row in the decisions log."""
    if not os.path.exists(LOG):
        return False, 0, 0
    lines = open(LOG, encoding="utf-8", newline="").read().rstrip("\n").split("\n")
    if lines[0].rstrip("\r") != HEADER:
        return False, 0, 0
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    h, ok = hashlib.sha256(HEADER.encode()).hexdigest(), 0
    for i, line in enumerate(lines[1:]):
        h = hashlib.sha256((h + "\n" + line.rstrip("\r")).encode("utf-8")).hexdigest()
        ok += i < len(links) and links[i] == h
    rows = len(lines) - 1
    return ok == rows == len(links), rows, ok


def rows():
    return list(csv.DictReader(io.StringIO(open(LOG, encoding="utf-8").read()))) if os.path.exists(LOG) else []


def cards():
    """Each Approve card on the built page: id -> fingerprint, approver ("Name, Role"), title, subject, the change an approve makes."""
    out = {}
    for m in re.finditer(r'<article class="ap-card"[^>]*>', open(PAGE, encoding="utf-8").read()):
        a = {k: html.unescape(v) for k, v in re.findall(r'(data-[\w-]+)="([^"]*)"', m.group(0))}
        if "data-ap-card" in a:
            out[a["data-ap-card"]] = {"fp": a.get("data-fp", ""), "approver": f'{a.get("data-decider", "")}, {a.get("data-role", "")}',
                                      "title": a.get("data-title", ""), "subject": a.get("data-subject", ""),
                                      "change": " ".join(a.get("data-change", "").split())}
    return out


def decision_id(r):
    """The same decision always gets the same id, so a second import of it is skipped."""
    return hashlib.sha256("|".join([r["card"], r["fingerprint"], r["decision"], r["time"], r["approver"]]).encode("utf-8")).hexdigest()[:12]


def check(doc, known):
    """(every problem with the file as plain sentences, the rows as they will be logged); no problems means every row can be logged."""
    if (not isinstance(doc, dict) or doc.get("format") != FORMAT or type(doc.get("version")) is not int or doc.get("version") != 1
            or not isinstance(doc.get("rows"), list)):  # type check: JSON true would pass "== 1" in Python
        return [f"not a decisions file from the page (format {doc.get('format') if isinstance(doc, dict) else '?'!r}, want {FORMAT!r} version 1)"], []
    probs, clean = [], []
    for i, r in enumerate(doc["rows"], 1):
        if not isinstance(r, dict):
            probs.append(f"row {i}: not a decision")
            continue
        odd = [k for k in FIELDS if r.get(k) is not None and not isinstance(r.get(k), str)]
        if odd:
            probs.append(f"row {i}: {', '.join(odd)} is not text")
            continue
        v = {k: r.get(k) or "" for k in FIELDS}
        v["reason"] = " ".join(v["reason"].split())  # a reason typed on two lines is logged on one, so each log row stays one line
        c = known.get(v["card"])
        if c is None:
            probs.append(f"row {i}: card {v['card']!r} is not on this page")
            continue
        if v["fingerprint"] != c["fp"]:
            probs.append(f"row {i}: fingerprint {v['fingerprint']!r} is not the page's {c['fp']} for {v['card']} (the record changed since the click; a person decides again)")
        if v["approver"] != c["approver"]:
            probs.append(f"row {i}: approver {v['approver']!r} is not the person named on the card ({c['approver']})")
        if v["decision"] not in ACTION:
            probs.append(f"row {i}: decision {v['decision']!r} (want approved or rejected)")
        if v["decision"] == "rejected" and not v["reason"]:
            probs.append(f"row {i}: a reject with no reason (the page requires one)")
        if v["change"] and " ".join(v["change"].split()) != c["change"]:
            probs.append(f"row {i}: change {v['change']!r} is not the card's own change ({c['change']})")
        try:
            ok_time = bool(TIME.fullmatch(v["time"])) and dt.datetime.fromisoformat(v["time"]) is not None
        except ValueError:
            ok_time = False
        if not ok_time:
            probs.append(f"row {i}: time {v['time']!r} (want YYYY-MM-DDTHH:MM:SS)")
        if v["utc_offset"] and not OFFSET.fullmatch(v["utc_offset"]):
            probs.append(f"row {i}: UTC offset {v['utc_offset']!r}")
        clean.append(v)
    return probs, clean


def import_file(path):
    good, n, _ = chain_ok()
    if not good:
        raise Refused("the decisions log's chain doesn't verify; not adding to it (run verify-log)")
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused(f"can't read {os.path.basename(path)}: {e}")
    known = cards()
    probs, clean = check(doc, known)
    if probs:
        raise Refused("; ".join(probs))
    # the id each logged row starts its detail with (so a reason that happens to say "decision <id>" can't hide a new decision)
    seen = {m.group(1) for m in (re.match(r"decision ([0-9a-f]{12});", x["detail"] or "") for x in rows()) if m}
    new, skipped, ts = [], 0, now()
    for r in sorted(clean, key=lambda x: x["time"]):
        key = decision_id(r)
        if key in seen:
            skipped += 1
            continue
        seen.add(key)
        new.append((key, r))
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    prev = links[-1] if links else hashlib.sha256(HEADER.encode()).hexdigest()
    out_rows, out_links = [], []
    for key, r in new:
        action, result = ACTION[r["decision"]]
        what = f'change: {known[r["card"]]["change"]}' if r["decision"] == "approved" else f'reason: {r["reason"]}'
        detail = (f'decision {key}; card {r["card"]} ({known[r["card"]]["title"]}); fingerprint {r["fingerprint"]}; clicked on the page, '
                  f'clock UTC{r["utc_offset"] or " offset not given"}; {what}; imported {ts} from {os.path.basename(path)}')
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerow([r["time"], r["approver"], known[r["card"]]["subject"], action, detail, result])
        line = buf.getvalue().rstrip("\n")
        if "\n" in line or "\r" in line:  # every row one line, or the chain (and every reader of the log) would split it
            raise Refused(f"decision {key} would take more than one line in the log")
        prev = hashlib.sha256((prev + "\n" + line).encode("utf-8")).hexdigest()
        out_rows.append(line)
        out_links.append(prev)
    with open(LOG, "a", encoding="utf-8", newline="") as f:
        f.write("".join(line + "\n" for line in out_rows))
    with open(CHAIN, "a", encoding="utf-8", newline="") as f:
        f.write("".join(h + "\n" for h in out_links))
    for i, line in enumerate(out_rows, n + 1):
        print(f"decisions row {i}: {line}")
    print(f"read {len(doc['rows'])} decisions from {os.path.basename(path)}: {len(new)} new, logged; {skipped} already logged, skipped")
    good, n2, ok = chain_ok()
    print(f"decisions log: {n2} rows, {ok} of {n2} chain links verify -> {'OK' if good else 'BROKEN'}")


def show():
    good, n, ok = chain_ok()
    print(f"decisions log: {n} rows, chain {'OK' if good else 'BROKEN'} (decisions made on the dashboard, in the order imported)")
    for r in rows():
        d = r["detail"]
        why = re.search(r"; (change: .*|reason: .*); imported ", d)  # greedy: the import note is the last "; imported " in the detail
        imp = re.search(r"imported (\S+) from (.+)$", d)  # a browser's repeat download is named "... (1).json"
        off = re.search(r"clock UTC([+-]\d{2}:\d{2})", d)
        when = r["timestamp"].replace("T", " ") + (f" (UTC{off.group(1)})" if off else "")
        card = re.search(r"card (\S+) \((.*?)\); fingerprint", d)
        print(f"- {when} · {r['actor']} · {'approved' if r['action'] == 'approve_fix' else 'rejected'} · {r['subject']} · "
              f"card {card.group(1) if card else '?'}: {card.group(2) if card else '?'} · {why.group(1) if why else ''} · "
              f"imported {imp.group(1).replace('T', ' ') if imp else '?'}")
    if not n:
        print("No page decisions imported yet. Press Download decisions on the Audit log tab, then run: python -I -X utf8 tools/decisions.py import <file>")
    if not good:
        raise Refused("hash chain broken")


def verify_log():
    good, n, ok = chain_ok()
    print(f"decisions log: {n} rows, {ok} of {n} chain links verify -> {'OK' if good else 'BROKEN'}")
    if not good:
        raise Refused("hash chain broken")


def main():
    args = [a for i, a in enumerate(sys.argv[1:], 1) if a != "--root" and sys.argv[i - 1] != "--root"]
    try:
        if args[:1] == ["import"] and len(args) == 2:
            import_file(args[1])
        elif args == ["show"]:
            show()
        elif args == ["verify-log"]:
            verify_log()
        else:
            print(__doc__)
            return 3
    except Refused as e:
        print(f"REFUSED: {e}. Nothing written.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
