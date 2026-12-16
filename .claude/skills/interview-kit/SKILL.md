---
name: interview-kit
description: Palmquay Properties interview kits and debriefs (fictional demo, Phase 4h). Builds one kit per approved requisition - one approved question per must-have, the 1-to-4 rating scale (yes or no for a job requirement such as a license), and the never-asked list - and a debrief packet that shows each interviewer's ratings as written, withholds any sentence about a protected trait, and flags late scorecards. Never adds up, averages, or ranks ratings. Use for "/interview-kit <REQ-nn | all>" or "build the debrief for C-nn".
---
# /interview-kit: the same questions for every candidate, and a fair debrief

**Why (the real office):** structured interviews (the same questions, the same scale, written evidence) are the most defensible way to hire, and the debrief is where they break down: a late scorecard, a decision made before everyone weighed in, or a note about someone's family that should never have been written.

Rules for every step: `hr/CLAUDE.md` section 4. Questions: `hr/question-bank.md`.

1. **Run it:** `python -I -X utf8 hr/hiring.py --step interview-kit`.
2. **Kits:** `hr/out/kit-<req>.md`, one per CLEAR requisition. Every must-have needs an approved question in the bank, or the run stops. A HELD requisition gets no kit.
3. **Scorecards:** each is due 1 business day after the interview. Late ones are SCORECARD_LATE; past due and not in, SCORECARD_MISSING.
4. **Notes:** any sentence in an interviewer's evidence that mentions age, family, or another protected trait is left out of the debrief and held for the HR Generalist (PROTECTED_NOTE). The rest of the note stays, and the interviewer's note itself is never changed or deleted (hiring records are kept at least 1 year, 29 CFR 1602.14).
5. **Debrief:** `hr/out/debrief-<candidate>.md` for the hiring manager: every rating as written, by interviewer and must-have, and a timing flag if the decision came before every scorecard (DECISION_BEFORE_SCORECARDS).

Never total, average, compare, or order the ratings, and never recommend a candidate: the hiring manager reads the scorecards and decides.
