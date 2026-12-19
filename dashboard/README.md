# The operations dashboard (fictional company, sample records)

One offline page that shows the whole demo on one screen: what's waiting on people, every vendor, the new property owners, the furnishing project, the checks, and the audit log. It's built from the records in this folder: every number in its tiles and tables comes from a record and is recounted by a test. The Map tab's diagram is drawn by hand (`docs/diagram.html`).

**Open it:** double-click `dashboard/index.html`. It's a file on this PC: no server, no internet, no sign-in.
**Rebuild it** after any record changes: `python -I -X utf8 dashboard/build.py` (about 5 seconds; it also runs the Phase 1, 2, 3a, 3c, and 3d checks live).
**Pictures:** `python -I -X utf8 tools/render.py dashboard` saves one screenshot per tab as `dashboard/screenshot-<tab>.png`, plus `screenshot-approve-landed.png` and `screenshot-audit-decisions.png`: the Approve tab and the audit log after a person decides (the clicks run in a throwaway copy of the page, so the shipped page carries no test code).

## The tabs
| Tab | What it shows | Industry term |
|---|---|---|
| Overview | The tiles, every decision waiting on a person (with options and the AI's suggestion), and every problem caught, by cause | Control tower, exception queue, failure analysis |
| By hand vs. system | The same work counted two ways: every touch a coordinator makes by hand (emails, checks, lookups, retyped fields, packets, supplier tasks, sign-offs) next to what a person still makes with the system, by step and by kind, with minutes a viewer can change | Process mapping, before-and-after analysis |
| Onboarding | Each vendor's status, blocker, screen, approvers, and days waiting; insurance and licenses that ended or end soon; conflict-of-interest and exclusion screening; the record behind each vendor | Pipeline tracking, compliance monitoring, vendor due diligence |
| New owners | Bringing on a homeowner's rental (Phase 3g): the four gates and who signs each, every owner's status and problems, the sign-off matrix, what waits on the new-owner team, tenants already living there and their deposits, problems by cause and kind, what's still open, the records, and the owners log | Client onboarding, know-your-client checks, security deposit reconciliation, approval gates |
| Hiring | From a hiring request to the first day (Phase 4h): who to work today, each request's intake result and state, every candidate in the order they applied with their stage history, interview times proposed from the panel's calendars, the interview kits and scorecard timing, offers and their approvals, new-hire paperwork, the funnel, and by hand vs. system. It never ranks or scores a candidate | Applicant tracking, interview coordination, structured interviews, offer approval, I-9 compliance |
| Buying | The furnishing project's budget, the seven buying steps and what each caught, deliveries, invoices, what people already decided, and the controls from a real procurement packet (approval request, running totals, close-out) | Procure-to-pay (P2P), FF&E procurement, contract close-out |
| Finances | The owner team's own money (Phase 4d): where the money stands, what's due through month end, yearly bills within 30 days, every bill and income line, cash runway, break-even doors, and the Unit 4B budget line | Operating budget, runway, break-even |
| Customer success | Owners in onboarding (Phase 4e): a red, yellow, or green status per owner with the record behind it, days to the first scheduled payout, an owner review, and a 30-60-90 day plan |
| Who acts | Every step the assistants log (12/16): whether the AI runs it alone, a person approves it, or the AI only flags it, set by three questions (can it be undone cheaply, does a named person have to sign, what does a wrong answer cost); each step's runs and how many were held as its level says; mismatches between a step's level and what happened, from the logs and the records, each with who answers and a due date; the rate after each day's runs; and a planted what-if the build runs every time | Human-in-the-loop design, approval matrix, delegation of authority |
| One email, every gate | One owner email walked through eleven gates in order (12/18): the start report, the lead picked by rule, the county record, the bounce list, the template draft, seven writing rules, the saved review, a person's approval (Approve records only his decision; he sends from his own mailbox), the bounce backup, replies sorted, lessons that became checks; every draft gate by gate, flags, planted what-ifs, and the index of the author's system parts | Stage gates, human-in-the-loop approval, suppression list, exception queue |
| Sign-offs | Every step of the Unit 4B purchase (Phase 4e): who signs, which dollar rule, what the record shows, and the approval-order flags |
| Documents | Nine arriving copies (Phase 4e): sorted, compared field by field with the version sent, money edits held, days waiting and a chase date |
| Marketing | One set of records for four audiences (Phase 4e): data layout, lead sources, an executive page, and a public owner one-pager |
| Calls | The owner calls (Phase 4c): all 35 call cards grouped by moment, a lead picker that fills every line for that owner, a search box, one practice call built from the cards, and the touch plan | Call script, objection handling, cadence |
| Contacts | The people and companies the firm works with (Phase 4f): a people view with search, filters by kind and company, and each person's touches; a companies view with people, touches, and the last touch; an ego network drawing (a sociogram) with the firm in the middle; a company field a reader adds in the browser, a CSV download, and how to swap in real people | Contact management, ego network |
| Pipeline | The owner CRM (Phase 4b): the funnel by stage with expected and weighted monthly fees, every deal with its lead signal and data-quality flags, the two-way spreadsheet sync with the row held for a person, the eight owners in onboarding, and links to the exported sheet, the sync report, and a HubSpot-ready import file | CRM pipeline, pipeline hygiene, data sync |
| Project | The Unit 4B furnishing work reported the way a project manager would (Phase 4a): a weekly status report with written RAG rules, the change log, the charter, the schedule against its baseline with each milestone's slip and a small timeline, the RAID log with each row quoted from its record, and five checkpoints named for PMI's focus areas with their states, the RACI chart and stakeholder register, and lessons learned. The Overview's "Start here by role" row links each kind of reader to the tabs that show their work | Project charter, baseline schedule, RAID log, stage-gate review |
| Checks | The phase checks for Phases 1, 2, 3a, 3c, and 3d, run when the page was built (3c and 3d without their own older-phase steps, so the page and the Phase 3b check never call each other); the checker's reviews; guardrail counts | Acceptance testing, maker-checker review |
| Audit log | A replay that rebuilds the board from the four logs (onboarding, procurement, controls, exceptions) one row at a time, the hash chains, and every row | Audit trail, event replay |
| Map | The one-page diagram (`docs/diagram.html`), with the same replay played on it: the AI step that wrote each audit log row lights up with its count of rows, the person's box it hands to turns orange with what is waiting on them, and rows from the exceptions lane (not drawn on the diagram) are counted as such. The diagram's own markup never changes; the page lights its boxes as the replay runs. The Audit log tab's "See this run on the Map tab" button jumps there at the same row | System architecture, event replay |
| Approve and watch it land | Five problems the system caught, each with the proof side by side and a drafted fix; Approve makes the change land in a record on a sample software screen and logs it, Reject needs a reason; run the check again, the stuck list, and a reset | Human-in-the-loop approval queue, idempotent re-runs, audit trail |

## Rules: what counts as "waiting on people"
A decision is listed when its record shows a person hasn't acted yet:
1. A follow-up draft exists for a vendor that is blocked or on hold, and the vendor's screen doesn't hold it: the reviewer named in the draft sends it.
2. An approval packet exists: the first approver signs, or, if the screen recused that approver, the approver who replaces them.
3. The project brief still needs information: the person who made the request answers.
4. A change request's "Approved by" line is still blank: its approver decides.
5. A client update draft exists: the Facilities Manager sends it.
6. A follow-up task exists: its owner does it.
7. Every invoice after the three-way match: Finance decides (pay a match, or settle a held invoice).
8. A vendor's screen is REVIEW: Legal reviews the disclosure.
9. A vendor's screen is EXCLUDED: Legal reviews (its follow-up is held, so rule 1 doesn't list it).
10. Each order line the approval request says needs a person's justification: the Facilities Manager writes it.
11. The approval request's certification is blank: its first approver signs.
12. Each draft reply to a supplier in `projects/unit-4b/controls/drafts/`: the Facilities Manager sends it.
13. An approval packet with a newer version after a change during sign-off (`vendors/<vendor>/revision.json`): rule 2 applies to the newest version, so its first approver signs again; "since" is the date the change was asked for.
14. Each shipping-credit draft in `projects/unit-4b/exceptions/` whose first line says "not sent": the Facilities Manager sends it.

"Since" is the date on the record that created the decision: a draft's or packet's date; for the screening decisions, the disclosure's signing date or the exclusion list's "as of" date; for the justifications and the certification, the date the order was approved; for a reply to a supplier, the date of the supplier's notice. The AI's suggestion is only a suggestion; the named person decides.

## Rule: waiting on the new-owner team (New owners tab)
Kept on its own tab, apart from the Overview's list (the owners log isn't one of the four logs the replay rebuilds). Counted per person: each draft in `owners/*/drafts/` whose status says not sent (its sender: follow-ups the Owner Onboarding Coordinator, the outgoing-manager email the Trust Accountant, the tenant letter the Property Manager); each gate on an owner's intake that is ready or on hold (that gate's person in `company/owner-rules.json`); and each problem whose kind is "needs a professional's decision" (the person the rules name). `tests/check_phase3g.py` recounts the same rule from the raw packets.

## Rule: By hand vs. system
Every count on this tab comes from the records by the rule written for its step (`tests/check_phase3f.py` states each rule and recounts it from the raw records). "With the system" counts what a person still does: reviewing and sending the AI's drafts, reading its flags, supplier tasks, sign-offs, and anything the system doesn't do yet (quote requests). The minutes are assumptions, one per kind of touch and the same on both sides, kept in `dashboard/by-hand.json` and labeled "not measured"; the page's own script recomputes the minute totals when a viewer changes them. Waiting time, getting records into the folder, extra reminders, and rework aren't counted on either side.

## Rule: Approve and watch it land
- **The cards** are five problems the records already show, each tied to a locked answer key: a county record that still shows the seller, a tenant's deposit that came over short, and a payout account not in the owner's name (Phase 3g); a typed policy number that differs from the certificate PDF (Phase 3e); an invoice for more lamps, at a higher price, than were ordered (Phase 3a). Each card's values come from the records; the person who decides comes from `company/people.md` or `company/owner-team.md`.
- **The record** on the right is a sample screen, labeled as one; it stands in for the office's own software and copies no real product's name or look. Each changing field holds its value as typed from the paperwork and its value after the fix; both are written into the page when it's built, and Approve only shows the second. Nothing is written to a record file or a log file.
- **Decisions** are kept in the viewer's browser (local storage) and listed in the "Decisions made on this page" table on the Audit log tab, with the time on the viewer's computer. Reject needs a reason. Reset demo clears them.
- **The fingerprint** of a problem is the first 16 hex characters of SHA-256 over the card's id and each evidence line `file|field|value`, joined by line breaks. Running the check again compares each fingerprint with the decisions: a decided one is skipped ("already decided"), one never seen is new, the rest still wait. A changed record makes a new fingerprint. `tests/check_phase3i.py` works out the same fingerprints from the raw records and presses the buttons in a headless browser.

## Rule: the Project tab
- **Where it comes from:** `tools/pm.py` drafts `projects/unit-4b/pm/` (pm.json plus the charter, schedule, RAID log, and gates as Markdown) from the project's records and `company/pm-rules.json`. The tab reads only pm.json and the rules; each value it shows carries its path into pm.json (`data-pm`), and each quote names its file (`data-src`).
- **Status date:** the latest date in the tracking, receipt, invoice, and completion records (2026-11-12). Nothing after it is known, so the install forecast is the latest tracking date of any item not yet delivered.
- **States:** a delivery is DONE, ON_HOLD, LATE, AT_RISK (on time but an open task names it), or ON_TRACK, in that order of precedence. A gate passes when every exit item is on record, signed where a signature is needed, and never while an earlier gate is open; PASSED_WITH_EXCEPTION means the work went ahead with a required signature missing, and the gap is a RAID issue with an owner (G1: no signed charter, I8). G2 counts as passed on the order a person approved.
- **RAG:** schedule, budget, and scope each get red, amber, or green by the written rules in `company/pm-rules.json`; overall is the worst of the three.
- **RACI:** exactly one Accountable person per deliverable; the AI is Responsible only for drafts.
- **Open items at gate G4** are its own exit items (a change request, a held invoice, the follow-up tasks, the missing written reasons). The Overview's Waiting on people list is longer because it also counts each draft a person sends and each sign-off a person owes on the project's records.
- **Start here by role:** four lanes (project management, procurement, customer success, sales), each linking the tabs that show that work; every tab but the Overview sits under at least one lane (`tests/check_phase4a.py` Q7).

## Rule: the Pipeline tab
- **Where it comes from:** `crm/crm.py` builds `crm/crm.db` and `crm/out/` from `crm/inputs/`, `crm/rules.json`, the owner packets, and the acceptance review; the tab reads only `crm/out/crm.json`, and each value carries its path (`data-crm`).
- **Totals** count open deals without a DUPLICATE or ALREADY_CLIENT flag; those wait for a person to merge them. Stage odds are assumptions, shown as such.
- **Sync:** a sheet row comes back only if the database row still has the version the sheet was exported with; otherwise it's held for the Owner Growth Lead, with both values shown.

## Rule: the Who acts tab
- **Where it comes from:** `tools/authority.py` reads `company/authority-rules.json`, the six step logs in `audit/` (onboarding, procurement, controls, exceptions, owners, hiring), the phase gates in `projects/unit-4b/pm/pm.json`, and the Sign-offs lines in `ops/out/ops.json`, and writes `controls/out/authority.json`. The build runs it every time; the tab reads only that file, and each value carries its path (`data-au`).
- **Levels:** rule 1, a wrong answer costs a person or the law: the AI only flags. Rule 2, a named person signs, it can't be undone cheaply, or a wrong answer costs money: a person approves. Rule 3, anything else: the AI runs alone. The answers are sample policy; the level is never typed by hand.
- **Mismatches:** rule 4, a logged run of a step a person owns whose result says the assistant itself sent, signed, paid, approved, rejected, ordered, scheduled, hired, decided, entered, or posted something (a word right after not, nothing, never, or no doesn't count, nor do the next ones in the same list; any other word ends the not). Rule 5, a record shows work went past a person's approval: a phase gate passed with an exception, or a blank approval line on a Sign-offs step before the signed order approval. Rule 6, each is listed for that step's named person to answer by the next business day; nothing is sent to them.
- **What-if:** the build adds three planted runs to a copy of the rows in memory (the assistant sending the shipping-credit request, approving a contractor its screen only flags, and sending an owner follow-up in a result that also says "no") and shows whether both are caught; `tests/check_authority.py` does the same in a throwaway copy of the files and checks the shipped logs are unchanged.

## Rule: the One email, every gate tab
- **Where it comes from:** `crm/outreach/gates/gates.py` reads `crm/outreach/gates/rules.json`, the five files in `crm/outreach/gates/inputs/` (county records, every address that ever bounced, tested backup addresses, the inbox, lessons), the Outreach tab's `crm/outreach/out/outreach.json` and `campaign.md`, the CRM's `crm/inputs/prospects.csv`, the saved review it cites, and `crm/outreach/gates/system-parts.json`, and writes `crm/outreach/gates/out/gates.json`; the tab reads only that file, and each value carries its path (`data-gt`).
- **Gates:** eleven, in order, each with its written rule in `rules.json`. A STOP ends that email's run; a FLAG lets it go on with a dated step for a named person; a record read more than 7 days before the send gets a dated re-read, not a stop. Gate 8 holds every email for the rep: Approve on the page records his decision in this browser only, and nothing on the page or in `gates.py` sends anything.
- **Start report:** six sections, each by its rule in `rules.json` (`start_report`): where things stand, the narrowest step (the gate with the smallest share passed; the first move goes there), what waits on a person, the 14-day lookahead, learning, and a file check against `tests/LOCK.txt`.
- **What-if:** three planted problems (a sale after the lead was found, an address that bounced before, a stock opener plus a claim not on record) run on copies in memory and must each stop at their own gate; `tests/check_gates.py` (G7) also writes them into a throwaway copy of the files.
- **Parts index:** every part of the author's own system named on his system sheet, with the tab where the same pattern runs here, or the reason it runs in his system only; his personal-life checks are counted, never named.

## Rule: the Hiring tab
- **Where it comes from:** `hr/hiring.py` writes `hr/out/hiring.json` and the drafts from `hr/inputs/`, `hr/rules.json`, `hr/team.md`, `hr/question-bank.md`, and `hr/templates.md`; the tab reads only `hr/out/hiring.json`, and each value carries its path (`data-hr`).
- **Order:** candidates are listed in the order they applied, never by any rating. No total, average, or rank of ratings exists in the data, and the check fails if one appears.
- **Withheld:** a sentence in an interviewer's note that mentions a protected trait never reaches the tab or the debrief; the tab shows only the count.

## Rule: the check count
`tests/suite.json` lists every check script and how many checks it runs. The Checks tile shows that total; the build re-runs the Phase 1, 2, 3a, 3c, and 3d checks and shows their result; the rest test this page itself or the PDFs, so they run after the build (and every one runs on each push).

## Rule: the expiry list
Insurance certificates and licenses that ended before the demo date, or end within 60 days after it. Dates come from the documents themselves, not from the intake record.

## How the numbers are proven
`tests/check_phase3b.py` never imports this builder. It recounts every fact its own way and compares:
- every number in a tile or table carries a tag (`data-k`) naming the fact, and must equal the recount;
- every quote names its file (`data-src`) and must appear in that file word for word;
- every record shown in full (`<pre data-file>`) must equal the file;
- any other digit in a tile or table fails the check.
It also proves the page is offline, that building it changes no other file, that the replay ends where the records are (and that the Map tab's replay lights exactly the boxes the logs name, with the same counts, at the start, at the first follow-up, and at the end), and that the page renders in a headless browser with no script errors.
