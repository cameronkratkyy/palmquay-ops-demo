---
name: interview-schedule
description: Palmquay Properties interview scheduling (fictional demo, Phase 4h). Finds booked interviews that clash with a panel member's calendar, converts a candidate's hours written in another time zone, and proposes the earliest hour that fits the whole panel and the candidate, with backups, held so two proposals never share a slot. Drafts the invite or reschedule email; never sends or books anything. Use for "/interview-schedule" or "who needs an interview time".
---
# /interview-schedule: propose interview times from the calendars

**Why (the real office):** scheduling is where a hiring process loses days. Each interview means emails to the candidate and every panel member, a look at each calendar, and one more round when someone turns out to be out. The two misses that cost the most: booking over someone's day off, and reading "9 to 11 my time" as Eastern.

Rules for every step: `hr/CLAUDE.md` section 3. Hours, panels, and the window: `hr/rules.json` under `scheduling`.

1. **Run it:** `python -I -X utf8 hr/hiring.py --step schedule`. It reads `hr/inputs/calendars.csv`, `hr/inputs/availability.csv`, and the event log.
2. **Conflicts first:** any booked interview after the status date that overlaps a panel member's busy time is CALENDAR_CONFLICT and gets a new time (rule H7, due today).
3. **Then everyone moved to interview with nothing booked** (rule H9, 2 business days), earliest decision first.
4. **Time zones:** hours written in Central, Mountain, or Pacific are converted to Eastern before matching (TIME_ZONE). The draft says the time both ways.
5. **Each proposal** is the earliest free hour 1 to 5 business days out, 9 AM to 5 PM Eastern, never starting at noon, with up to 2 backups. It is held so the next candidate can't get the same hour.
6. **Drafts:** `hr/out/invite-<candidate>.md`, from the templates in `hr/templates.md`. Each invite says how to ask for an accommodation for the interview. The HR Generalist reviews, sends, and books the calendar invite.

Never send an invite, never book a calendar, and never pick between candidates: the order is the order people were moved to interview.
