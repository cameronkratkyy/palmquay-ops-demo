# Blind review 31: the Contacts tab (people, companies, touches, the ego network; Phase 4f), 12/1/2026

*Fictional company, sample records. Summarized from the reviewer's reports.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent (read-only tools), three rounds; round 2 was a fresh instance given only the brief and round 1's findings, and round 3 was that instance re-checking round 2's one failed item |
| What changed | A new Contacts tab built by `dashboard/build.py` from three sample files in `crm/contacts/` (54 people, 30 companies, 79 touches, each row with a permanent ID): a people view (search, filter by kind and company, each person's touches), a companies view (people, touches, last touch), an ego network drawing with Palmquay in the middle, a company field a reader adds in the browser with a CSV download, and a box on swapping in real people |
| Round 1 | FAIL on five points: six owner households' notes said "Palmquay manages it from 2026-11-15" (the December month records say management started that day for Brandt and Haddad only; the other six have the agreement in effect and onboarding open); the ring definitions ("in touch every week", "this month") didn't fit the rows; the heading and the README overclaimed ("every person and company"; 6 of the CRM's 16 leads appear); "saves as you type" held only when the browser allows saving; the Marsh letter's sender is not the unit's association. Minor: "His people map" in the README, and "Signed the management agreement" where only the owner's line is signed (the broker line is blank on all 8) |
| Applied after round 1 | All reworded from the records in the three files and the tab; the frozen list re-locked with no count, ID, link, or date changed; the own-field box now says when the browser won't save |
| Round 2 | PASS on items 1 and 3 to 7, and on 10 spot-checked touches (deposits, quote dates, the backorder, vendor submissions, the lost lead, the reserve, the nine document arrivals, December rent). FAIL on the rings: 7 people with an open item (two supplier contacts on an open backorder, two service vendors with a quote or an invoice, the past manager with the deposit gap, the association that sent the letter, a lead in talks) sat in Known |
| Applied after round 2 | Ring rules narrowed (Active = something open and moving with the team; Known = on file, nothing moving now); those 7 moved to Active; answer key v2 (the ring counts only: Active 21, Known 11) written by hand and re-locked |
| Round 3 | PASS: every row's ring recounted by hand against the rules (9 / 12 / 21 / 11 / 1, total 54) and matching the page |
| Script runs | `check_phase4f.py` 12 of 12 (first run 5 of 12, before the tab existed); self-test 14 of 14 planted breaks caught |

Overall: PASS

Not changed (listed for the author): the 10-27 checklist touches, two 12-01 vendor dates, and several vendor office contacts appear in no other record; they contradict nothing and are labeled sample records. The ring is a judgment by written rules, not a measured score.

## Manifest (SHA-256)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | 5f0547b5dec820ddcddc4252fc127763e8e292d10f8e3d8d9ec2cf5062f45f01 |
| `docs/diagram.html` | 85f8a14f4845e4b97b4acdbc14acf0d2d736fe4b8e4920209c404df84fd82ce6 |
| `dashboard/build.py` | 11daa31bf47f76cd5015b874503d6218d9197f253348f15fa52fa5bcba2a49d2 |
| `README.md` | e4ac1f8d28337b653105f7b7ca255c2dd87a94b5196259adeaefc9482bf6becb |
| `dashboard/README.md` | ffbbf019867835524fc61b89216698b65292f459fd225e37bb6a08ee6e8ea360 |
| `crm/contacts/people.csv` | 59540f4c37886569f4371920b6322e7d8d82d1853f11eadcd84d8bc1575e442b |
| `crm/contacts/companies.csv` | ea82af14e303230f184d2b1a6d8298cd4451fa870551ee3796486b3bdcef4655 |
| `crm/contacts/touches.csv` | aead6385d4d84d4f1f2136aa4c4f6f8e9aa183fa4c3974d6f0e90dcb0dc4a58b |
| `crm/contacts/README.md` | bda5975ffbced5a722108ccb4f0a554fd34d02902b335ed9e2eac2b5c6ba6747 |
| `tests/check_phase4f.py` | 4212d210ac91bb01173bd9b9007663d6b8f4014e9b97d99f8bfa9e99f366fc90 |
| `tests/answer-key-4f.json` | 1c5d481f4ad781d5d41b57c9b8dae207153f87805b07687da2dcdc8715bde6da |
| `tests/frozen-4f.txt` | 1555e6af5691e09a81d04c67619b4c6e5b1ae5c4f8a49e97a837313672e6fc54 |
| `tests/LOCK.txt` | eeae496496d2d429374847a7fce118314516f7e3c108f066919c0558669edabc |
| `tests/check_phase3b.py` | c024e1d08424b4b259dd6f4a0cd6efe979f9c23a8cc2b87bc53363cbb81c3b3b |
| `tests/suite.json` | 7a848a72d4a119db68a31c8bcbbbbd553e1c33be84acab2ee25b9b8646c46a39 |
| `.github/workflows/checks.yml` | 912b6a9abd7170e80e3d39c637172b7dc6d9746c155a7eed040aa63589688949 |
