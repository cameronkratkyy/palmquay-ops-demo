# Blind review 32: the Outreach tab (lead heat, next steps, the email campaign, the funnel; Phase 4g), 12/2/2026

*Fictional company, sample records. Summarized from the reviewer's reports.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent (read-only tools), two rounds; round 2 was the same instance checking its round-1 notes |
| What changed | A new Outreach tab built by `dashboard/build.py` from `crm/outreach/out/outreach.json`, which `crm/outreach/outreach.py` (a plain script, no AI model) makes from a try log of 32 sample tries with the CRM's 16 leads, a research file, written rules, and a 4-email campaign: each lead's heat after every try with its history, the next step with its due date and reason by rule R0 to R7, flags where the try log and the CRM disagree, the campaign drafted for the rep and never sent, and the funnel step by step. Also: the README's Phase 4g section, row, and change-log line; the explainer and diagram counts (179 checks); the video page's tab count |
| Brief | Eight checks: C1 numbers against outreach.json and the hand-written answer key; C2 three leads' heat re-derived by hand; C3 sample-data wording; C4 nothing sends, the lawyer line; C5 no overclaims; C6 plain English for a hiring manager; C7 the README and the tab agree; C8 banned words |
| Round 1 | PASS on all eight. About 40 numbers checked (all 16 final scores and bands, two histories, overdue days, due dates, the campaign's 5 sent, 1 reply, 1 bounce, the band counts); the funnel recounted from the try log (18 dials, 12 reached, 6 booked) and 7 percentages recomputed; P08 (63), P11 (42), and P06 (4) re-derived by hand, 8 more leads hand-checked. Notes: "touch plan", "dials", and "signal" used without a gloss; the intro said the campaign fills in for each owner who hasn't answered (only open leads with an email on file are enrolled); a word on the author's banned list in the README's RAG section ("... limit:") |
| Applied after round 1 | The intro now says each open lead with an email on file; touch plan glossed as the call schedule (tries on days 1, 3, 8); "dials (calls placed)"; the funnel column reads "Signal (the reason to call)"; the README's RAG line now opens "Limit:" |
| Round 2 | PASS on all five fixes; 5 numbers spot-checked unchanged (5 hot / 4 warm / 4 cold, P11 42, P08 63, P06 4, 5 sent / 1 reply / 1 bounce) and the funnel line unchanged. FAIL on the same banned word, lowercase, twice more in the README outside the Outreach section (the Customer success paragraph and one resume-line row) |
| Applied after round 2 | Both reworded ("plain labels", "keeps a workload comparison fair"); a word count of the README now finds 0 |
| Not changed | The sample emails end with a "reply stop" line and no mailing address; the tab says a real campaign needs one, and a lawyer looks at the email and calling rules before any real outreach |

Overall: PASS

## Manifest (SHA-256)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | 91aad409576f9d429e3f26d9db45cfe873199e736f5155445724fab4b7847ced |
| `docs/diagram.html` | 3ec07c39d645995258670e58974f66c03ec62de352d676cab5e1723ddfdcee6a |
| `dashboard/build.py` | 8f32b326c9c3e5567c1834f5b4d82e6f9615079de7a32b9c072d373134f0b9c5 |
| `README.md` | 3763c2e87943732fb8bd1b63ebabb92cc9de2c8d65cf6dffeec973ddbdb12477 |
| `video/index.html` | 5972b17c954aeb671a89d31c85435fd300a54c2d20c1f5b87c5d7ab1a25b1928 |
| `crm/outreach/inputs/attempts.csv` | 14af057d75c239644f6d1df9ed32d3a99977e721d1cf202714e3b49f967dfd4f |
| `crm/outreach/inputs/lead-research.csv` | 13cf53e28455a7b95c76ede0a42074ae7788eb2e5dbe18b3a50b77bffa67fc8c |
| `crm/outreach/rules.json` | 7dd54f96d00330c63a920bf41efb5b96cf76f1fa4a8cdbb8128e7a8525ce3f51 |
| `crm/outreach/campaign.md` | 30a53e75250143be5f818ae86fb98d85a6a4a01b6425d3f3b23b8e3219fa34ef |
| `crm/outreach/outreach.py` | 860803f27017fa579ca05542f308a66a54b3af2df31370288675c5f2dfa4a4b6 |
| `crm/outreach/out/outreach.json` | 5a878af1949fc19ee263ffbf8f6a66d88122cbfd0fbb7c05a919281d9aea518a |
| `tests/check_phase4g.py` | 67de69fd256e2775b19f50dc428dd222d9da18bbc58ccd0d71ce02566f58dec5 |
| `tests/answer-key-4g.json` | 9026edfa5d8a036012f574cc713c1afe5d5e97cdcc8c5a110b4bc7e6d4112a07 |
| `tests/frozen-4g.txt` | 953def9e5fee53bd1204d834e456c4c555a3a21e184a7029b8e01cc06c5fd6bc |
| `tests/answer-key-4e.json` | cf6f168e39273d0d90324ee7c58c6884ace4d58fc6bb09d866331a5b540c50ec |
| `tests/LOCK.txt` | 148fa09038853e13f049a4e08d97cfc635cd5ba364334d9d11571bea2fecd463 |
| `tests/check_phase3b.py` | 187df7410c48f35c92514162cde0208178549f90f054e05b0e6ad7011f0d3c30 |
| `tests/check_phase3d.py` | 7df4f04840a47c2997fab5eb525ae7c243381fa6e5e6508eb5d3be07b878c037 |
| `tests/suite.json` | e99aa39dc6cae2e3946e7618c0ea2abbed5a5a469864b7ab0ab2ce54493fba62 |
| `.github/workflows/checks.yml` | dc8ce05d6b7e9f1e7a87657e8274dc613ba96089dcc25d5c4ed94ab1c1f67bfd |
