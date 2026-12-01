# CRM inputs (sample records)

*Sample records for a demo. Not real people, homes, or companies.*

- `prospects.csv`: 16 sample owners Palmquay would like to manage, as the Owner Growth Lead (Rafael Ibarra) entered them, each with the signal that made it a lead. Five rows hold a planted data-quality problem (see `crm/rules.json` "hygiene"). The one lost deal carries its loss reason.
- `after-export.csv`: one call the Owner Growth Lead logged in the database after the sheet was exported (P09 moved to Proposal sent).
- `pipeline-edited.csv`: the exported sheet as the Owner Onboarding Coordinator (Talia Brooks) sent it back, with three rows edited: P04 (walk-through booked), P07 (a new date), and P09 (marked Lost, which clashes with the call logged after the export).
