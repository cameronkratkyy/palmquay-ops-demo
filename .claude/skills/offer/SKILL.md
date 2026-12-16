---
name: offer
description: Palmquay Properties offers (fictional demo, Phase 4h). Compares the pay a hiring manager asks for with the requisition's approved range, routes it to the right approvers (the HR Generalist inside the range; the HR Generalist then the Controller above it), and drafts the offer letter, marked HELD with blank approval lines until every approval is in. Never approves or sends an offer. Use for "/offer <C-nn | all>" or "where do the offers stand".
---
# /offer: the right approvals before an offer goes out

**Why (the real office):** an offer above the approved range changes the budget, so someone with budget authority has to see it first. The common miss is a manager under pressure ("he has two other offers") and an offer that goes out before Finance knows.

Rules for every step: `hr/CLAUDE.md` section 5. Tiers and hours: `hr/rules.json` under `offers`.

1. **Run it:** `python -I -X utf8 hr/hiring.py --step offer`. It reads `hr/inputs/offer-requests.csv` and the event log.
2. **Range:** pay above the top of the range is OVER_RANGE, shown as cents an hour and dollars a year at 2,080 hours.
3. **Approvers:** inside the range, the HR Generalist; above it, the HR Generalist and then the Controller. Each approval is a logged event in that person's role.
4. **Timing:** an offer decided before every scorecard was in is DECISION_BEFORE_SCORECARDS; the debrief packet says the same.
5. **Draft:** `hr/out/offer-<candidate>.md` for any offer not yet fully approved: HELD at the top, the reasons, a blank line for each approver, then the letter from `hr/templates.md`.

Never approve, never change the pay, and never send the letter: the approvers sign, and the HR Generalist sends it after the last signature.
