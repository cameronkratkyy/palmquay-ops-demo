---
name: decisions
description: Palmquay Properties (fictional demo, sample records). Reads the decisions people made on the dashboard's "Approve and watch it land" tab into the system's own decisions log, then shows what was decided, on which card, when, and under whose name. Use for "/decisions", "import the page decisions", "what did people approve", or at the start of a run, before acting on any card a person may have decided.
---

# /decisions: page decisions into the system's log

An Approve or Reject on the dashboard is saved in that browser only, until someone presses **Download decisions** on the Audit log tab. That saves a dated file, `palmquay-decisions-YYYY-MM-DD-HHMMSS.json`, to the browser's download folder.

1. Find the file: the path the person gives, else the newest `palmquay-decisions-*.json` in their Downloads folder. If there is none, say so in one line (no decisions were downloaded) and go to step 3.
2. Import it:
   ```
   python -I -X utf8 tools/decisions.py import <file>
   ```
   It checks every row against the built page (the card, its fingerprint, the person named on the card, the card's own change text, a reason for every reject, the time), skips any decision already logged, and appends one row per new decision to `audit/decisions-log.csv`, each locked to the row before it. Any bad row refuses the whole file: report the REFUSED line as printed and stop. Never edit the file to make it pass, and never edit the log.
3. Show what the log now holds:
   ```
   python -I -X utf8 tools/decisions.py show
   ```
   Report in plain words: how many were new and how many skipped (from step 2), then each new decision with its time, the name on the card, approved or rejected, the card, and the reason. The name is the person the card names: the page has no sign-in, so say "under Dana Reyes's name", never that she was checked.
4. If step 2 added rows, rebuild the dashboard so its Audit log tab lists them (the page decisions check compares that tab with the log):
   ```
   python -I -X utf8 dashboard/build.py
   ```

Before acting on a card's subject in the same run, read the log: a rejected fix is never redone, and an approved one is still applied only through the step that owns that record. This skill never applies a fix, sends, signs, approves, or pays anything itself: it records what a person decided. The import itself adds the rows; reading the log adds none. Sample records only.
