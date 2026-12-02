# Contacts (sample records)

*Sample records for a demo. Not real people, homes, or companies.*

- `people.csv`: 54 people, one row each: `person_id, name, title, company_id, kind, email, phone, ring, notes`. Ring says how close the tie is: Inner (the firm's own team), Close (signed business worked on now: here the people at the eight owners and at the furnishing supplier with the change order), Active (something open and moving with the team: here the contractors approved or on hold, both other suppliers, the two service vendors with a quote or an invoice, the past manager with the deposit gap, the association that sent the letter, the two tenants, and five leads in talks), Known (on file, nothing moving with the team now: here the five blocked contractors and a part owner with no work contact), Cold (gone quiet or said no).
- `companies.csv`: 30 companies: `company_id, name, type, lane, what_they_do, website, notes`. The one row with type Self (Palmquay) sits in the middle of the ego network.
- `touches.csv`: 79 touches, each email, call, meeting, or payment with someone outside the team: `touch_id, person_id, company_id, date, channel, kind, result`.

The Contacts tab (`dashboard/build.py`) reads these three files directly; `tests/check_phase4f.py` recounts them.

**Use it with your real people:** replace the three files, keep the same headers, and rebuild with `python -I -X utf8 dashboard/build.py`. IDs (P-0001, C-0001, T-0001) are read as written and never renumbered: a person keeps the same ID when their name, title, or company changes, and a new person gets the next free number from you. A broken ID or link is listed on the tab under Problems found.
