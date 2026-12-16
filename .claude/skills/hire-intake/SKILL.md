---
name: hire-intake
description: Palmquay Properties requisition intake (fictional demo, Phase 4h). Checks each hiring request before it is posted - every required field, the pay range against Florida's minimum wage, and the wording against the age and family-status list - and marks it CLEAR or HELD. Drafts a note for the HR Generalist on each held one; never posts, approves, or rewrites a request. Use for "/hire-intake <REQ-nn | all>" or "check the new requisitions".
---
# /hire-intake: check a hiring request before it is posted

**Why (the real office):** a help-wanted line like "someone young" or "a recent graduate" is the kind of wording federal age rules bar (29 CFR 1625.4(a)), and an ad may not state a preference by sex (42 U.S.C. 2000e-3(b)) or, in Florida, by marital status (Fla. Stat. 760.10(6)); words about children and caregiving are Palmquay's own wider rule. Such wording usually comes from a manager in a hurry, not on purpose. Catching it at intake costs a minute; catching it after posting costs a complaint.

Rules for every step: `hr/CLAUDE.md`. Numbers and lists: `hr/rules.json`.

1. **Run it:** `python -I -X utf8 hr/hiring.py --step hire-intake`. It reads `hr/inputs/requisitions/`, never anything else.
2. **Read the result** in `hr/out/hiring.json` under `requisitions.<id>.intake`: CLEAR or HELD, with its codes (WORDING, MISSING_FIELD, RANGE_BELOW_MIN_WAGE) and the flagged terms.
3. **A HELD request** gets `hr/out/intake-<id>.md`: each flagged sentence quoted, the manager's words with those sentences taken out, and the due date (rule H1, 1 business day). The HR Generalist rewrites it with the hiring manager and approves it.
4. **A CLEAR request** gets its interview kit (`/interview-kit`); a HELD one gets none until a person approves it.
5. One row in `audit/hiring-log.csv` per run; the result says nothing was sent, scheduled, decided, or signed.

Never rewrite the manager's words yourself, never post, and never approve: those are the HR Generalist's.
