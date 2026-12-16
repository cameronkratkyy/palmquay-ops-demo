---
name: new-hire
description: Palmquay Properties new-hire paperwork (fictional demo, Phase 4h). Checks each new hire's required items for their role (Form I-9 both sections, W-4, direct deposit, handbook, emergency contact, the background check consent and clearance Florida requires for apartment staff, the E-Verify case, the state new-hire report, plus Fair Housing training, an EPA 608 card and the key policy, or a driver's license where the job needs one), dates each one, marks the hire READY, HOLD, or BLOCKED, and drafts one chase email per new hire with a gap. Never stores an ID, Social Security, or account number, and never sends. Use for "/new-hire <NH-nn | all>" or "what's missing for the new hires".
---
# /new-hire: every required item in before the deadline

**Why (the real office):** Form I-9 Section 2 has a hard federal deadline (3 business days after the first day, 8 CFR 274a.2), payroll breaks when a direct-deposit form is in someone else's name, and a technician can't drive the company van on an expired license. Mirrors vendor onboarding: the same chase, a different packet.

Rules for every step: `hr/CLAUDE.md` section 6. Items by role: `hr/rules.json` under `new_hire`.

1. **Run it:** `python -I -X utf8 hr/hiring.py --step new-hire`. It reads `hr/inputs/new-hires.csv` and `hr/inputs/paperwork.csv`, which hold only whether each item is in and when.
2. **Each item** gets a due date: the first day; the business day before it for the background check (Fla. Stat. 83.515, with the stand-alone consent of 15 U.S.C. 1681b(b)(2)); 3 business days after it for I-9 Section 2 and the E-Verify case (Fla. Stat. 448.095); 20 days after it for the state new-hire report (Fla. Stat. 409.2576); or 30 days after it for Fair Housing training (Palmquay policy). Past due and not in is late. Each item is the new hire's or the HR Generalist's (`hr_items` in `hr/rules.json`).
3. **Codes:** I9_SECTION2_OVERDUE, ITEM_OVERDUE, NAME_MISMATCH (the account holder isn't the new hire's legal name), LICENSE_EXPIRING_30D, LICENSE_EXPIRED.
4. **Status:** BLOCKED (late, mismatch, or expired), HOLD (only items not due yet, or a license expiring soon), READY.
5. **Drafts:** `hr/out/chase-<new hire>.md`, one per new hire with a gap in their own items; the HR Generalist's tasks never go in it. A name mismatch says the HR Generalist will call at the number on the application, never a number from the form.

Never read a background report or say what is in it, never read or repeat an I-9 document number, a Social Security number, or a bank account number, and never send: the HR Generalist sends each chase email and examines I-9 documents in person. The new hire picks which I-9 documents to show; never ask for more or different ones (8 U.S.C. 1324b(a)(6)).
