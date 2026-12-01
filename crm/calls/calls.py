"""Palmquay's owner calls (Phase 4c): every call card, filled for each open lead in the CRM, and one practice call (fictional company,
sample records).

    python -I -X utf8 crm/calls/calls.py                     write crm/calls/out/calls.json and add one row to audit/crm-log.csv
    python -I -X utf8 crm/calls/calls.py --out DIR --no-log  write calls.json to DIR only (tests/check_phase4c.py K8)
Options: --root DIR (run on a copy)

A plain script: it reads the cards the author OK'd (crm/calls/call-script.md), the call rules, the practice call, and the CRM's
leads, and writes what the dashboard's Calls tab shows. It dials, emails, and logs nothing in the CRM; the practice call is marked
as practice. Same inputs, same file, byte for byte.
"""
import calendar
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys

ROOT = sys.argv[sys.argv.index("--root") + 1] if "--root" in sys.argv else os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else os.path.join(ROOT, "crm", "calls", "out")
NO_LOG = "--no-log" in sys.argv
LOG, CHAIN = os.path.join(ROOT, "audit", "crm-log.csv"), os.path.join(ROOT, "audit", "crm-log.chain.txt")
HEADER = "timestamp,actor,project,action,detail,result"


def read(rel):
    return open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8").read()


def cards_of(text):
    out, order, cur = {}, [], None
    for line in text.splitlines():
        m = re.match(r"^\[([^\].]+)\.\s*([^\]]+)\]\s*(.*)$", line)
        if m:
            cur = m.group(1).strip()
            order.append(cur)
            out[cur] = {"title": m.group(2).strip(), "lines": [m.group(3).strip()] if m.group(3).strip() else []}
        elif cur and line.startswith("- "):
            out[cur]["lines"].append(line[2:].strip())
        elif line.startswith("#"):
            cur = None
    return out, order


def quoted(lines, part):
    for l in lines:
        if re.match(r"^" + re.escape(part) + r"\b", l):
            return re.search(r'"([^"]+)"', l).group(1)
    raise SystemExit(f"stop: no '{part}' line")


def put(text, fills):
    for k, v in sorted(fills.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(k, v)
    return text


def street(prop):
    parts = [x.strip() for x in re.sub(r"\(fictional\)", "", prop).split(",")]
    first = next((x for x in parts if x[:1].isdigit()), parts[0])
    return re.sub(r"^\d+\s+", "", first).strip()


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
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerow([dt.datetime.now().isoformat(timespec="seconds"), "crm-assistant", "owner-pipeline", "calls_round", detail, result])
    line = buf.getvalue().rstrip("\n")
    links = open(CHAIN, encoding="utf-8").read().split() if os.path.exists(CHAIN) else []
    prev = links[-1] if links else hashlib.sha256(HEADER.encode()).hexdigest()
    with open(LOG, "a", encoding="utf-8", newline="") as f:
        f.write(line + "\n")
    with open(CHAIN, "a", encoding="utf-8", newline="") as f:
        f.write(hashlib.sha256((prev + "\n" + line).encode("utf-8")).hexdigest() + "\n")
    return n + 1


def main():
    rules = json.loads(read("crm/calls/rules.json"))
    cards, order = cards_of(read("crm/calls/call-script.md"))
    group_of = {c: g for g, cs in rules["groups"] for c in cs}
    crm = json.loads(read("crm/out/crm.json"))
    leads = []
    for d in crm["deals"]:
        if d["stage"] == "Lost" or set(d.get("flags", [])) & set(rules["skip_flags"]):
            continue
        st = street(d["property"])
        said = source = None
        for pat, tpl, stpl in rules["signal_lines"]:
            m = re.search(pat, d["signal"])
            if m:
                said = tpl.replace("{street}", st).replace("{month}", calendar.month_name[int(m.group(1))] if "{month}" in tpl else "")
                said = said.replace("{1}", m.group(1)) if "{1}" in tpl else said
                source = stpl.replace("{1}", m.group(1)) if "{1}" in stpl else stpl
                break
        if said is None:
            raise SystemExit(f"stop: no rule says {d['id']}'s signal out loud")
        leads.append({"id": d["id"], "owner": d["owner_name"], "stage": d["stage"],
                      "fills": {"[name]": d["owner_name"].split()[0], "[street]": st, "[area]": d["city"], "[their signal]": said, "[their source]": source, "[home]": "the home on " + st}})
    pc = json.loads(read("crm/calls/practice-call.json"))
    lf = dict(next(l for l in leads if l["id"] == pc["lead"])["fills"])
    lf.update(pc["fills"])
    turns = []
    for t in pc["turns"]:
        if t["who"] == "owner":
            turns.append({"who": "owner", "text": t["says"]})
        elif "adlib" in t:
            turns.append({"who": "rep", "card": None, "text": t["adlib"], "note": "the one ad-lib: the goodbye"})
        elif "parts" in t:
            turns.append({"who": "rep", "card": t["card"], "parts": t["parts"], "text": " ".join(put(quoted(cards[t["card"]]["lines"], x), lf) for x in t["parts"])})
        else:
            turns.append({"who": "rep", "card": t["card"], "text": put(cards[t["card"]]["lines"][0], lf)})
    left = [t["card"] for t in turns if t["who"] == "rep" and "[" in t["text"]]
    if left:
        raise SystemExit(f"stop: brackets left unfilled on {left}")
    out = {"rep": "Rafael Ibarra, Owner Growth Lead", "groups": rules["groups"],
           "cards": [{"id": c, "title": cards[c]["title"], "group": group_of.get(c), "text": " ".join(cards[c]["lines"]), "lines": cards[c]["lines"]} for c in order],
           "leads": leads, "fill_help": rules["fills"],
           "practice": {"lead": pc["lead"], "owner": next(l["owner"] for l in leads if l["id"] == pc["lead"]), "turns": turns, "outcome": pc["outcome"],
                        "disposition": pc["disposition"],
                        "talk": {"questions": sum(t["text"].count("?") for t in turns if t["who"] == "rep"),
                                 "rep_words": sum(len(t["text"].split()) for t in turns if t["who"] == "rep"),
                                 "owner_words": sum(len(t["text"].split()) for t in turns if t["who"] == "owner")},
                        "cards_used": [t["card"] for t in turns if t["who"] == "rep" and t["card"]], "rules": rules["practice_rules"], "note": pc["_note"]},
           "touch_plan": rules["touch_plan"], "touch_note": rules["touch_note"], "calling_rules": rules["calling_rules"],
           "dispositions": rules["dispositions"], "frozen_note": rules["frozen_note"], "rules_note": rules["rules_note"],
           "skipped": [d["id"] for d in crm["deals"] if set(d.get("flags", [])) & set(rules["skip_flags"])], "skip_note": rules["skip_note"]}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "calls.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    msg = f"{len(cards)} cards, {len(leads)} leads filled, a practice call of {len(turns)} lines to {pc['lead']}"
    if not NO_LOG:
        print(f"log row {log('crm/calls/out/calls.json; ' + msg, 'DRAFTED for the rep; nothing dialed, emailed, or entered in the CRM')}")
    print(f"wrote {os.path.join(OUT, 'calls.json')}: {msg}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
