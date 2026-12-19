# Blind review 41: the decisions step merged onto the live main, and the Workplace page's address flags fixed, 12/18/2026

*Fictional company, sample records. Summarized from the reviewer's report.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent (read-only tools), two rounds. It read the code, the data, the built page and a fetch of the live page; it ran nothing. The author clicked the merged page in a browser: Approve on one card, Download decisions on the Audit log tab (one dated file, one row), the import of that file into a throwaway copy (1 new, then 0 new on a repeat, chain OK), the Overview's "Last system run" line, the tab bar at 1536 pixels wide (22 tabs on 2 rows, none off the edge), and every Workplace app screen plus a full run (12 steps, each with its app), with no console errors |
| What changed | The decisions step (review 40, built on 0f1d762) was rebased onto the live main (7bbd740: Who acts, the gates tab, the Workplace page). Conflicts were in the CI workflow, `tests/suite.json`, `tests/LOCK.txt`, `tests/check_phase3d.py`, the README, the explainer and the diagram (each kept both sides; the count is 212 + 7 = 219) and in the built files (rebuilt and re-rendered). Review 40 was renumbered from 38, which the gates tab's review already used. The Workplace page (live since 7bbd740) had turned CI red on Phases 1 to 3d: its dashboard link held the account's own web address (Phase 1 C6, Phase 2 P6), and its script read the app field with a dot after a one-letter name in 16 places, which P6's address pattern reads as domains ending in .app; the link is now `../dashboard/index.html#approve` and the reads are `r['app']` and so on, the same data |
| Brief | Eight checks: 1 nothing live is lost (every tab, every CI step, Phase 3f last); 2 one check count everywhere; 3 every suite script has a CI step and back; 4 Phase 3d's watched files keep every live path; 5 LOCK.txt keeps every live line, only appends; 6 the Workplace edits change no behavior; 7 no personal names or real addresses; 8 anything else wrong |
| Round 1 | PASS on 1 to 7: the live page's 22 tabs are all in `dashboard/build.py` and the built nav, the workflow only adds the Page decisions step and Phase 3f stays last, `tests/suite.json` sums to 219 and README lines 9 and 45, the explainer, the diagram, `dashboard/data.json` and the page tile all say 219, all 23 scripts match their CI steps, Phase 3d keeps `company/authority-rules.json` and `controls/out/authority.json`, LOCK.txt only gains the 4e v5 line, no dot before `app` is left in the Workplace page and each bracket read reads the same property, and none of the personal words the privacy check lists, and no web address outside .example, is left in the repo. FAIL on 8: the new 12/18 change-log entry still ended "The suite is now 198 checks." (its old base's count) |
| Applied after round 1 | That sentence now says 219, with 212 before it. Every one of the live README's 390 lines is still in the README except the two count lines and the "Limits, plainly" line the decisions step rewrote on purpose; the live change log had no gates-tab entry, so none was dropped |
| Round 2 | PASS on 8 and on 2 again: README lines 9, 45 and 398 say 219; the older change-log counts (94 to 191) are each the count at their date |
| Also run by the author | The whole CI suite, each step as CI runs it: on the first pass 211 of 219, every miss explained (B8, and 3c R6 and 3d D7 that re-run it, waited on this review; five headless-browser checks need Chrome here, since headless Edge does not run on this PC: 3i 6 of 6, 4f 12 of 12, decisions 7 of 7 with Chrome). The final pass, after this review: in the commit that adds it |
| Not checked | The rendered diagram and explainer PDFs and the PNG by eye (their text reads 219 of 219 in `pdftotext`); the LOCK.txt hashes beyond the review of round 40 |

Overall: PASS

## Manifest (SHA-256 of each file as reviewed, after the last fix)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | e81cd21c4640f5c056d2eb80fe1d28fafce8c837c321ce03f6ff88097536bfdd |
| `docs/diagram.html` | 180eb0dd081b2e8e788db517d70a290faf80fe0cf0cf01cf26c4a5a65559f252 |
| `dashboard/build.py` | 4f47a2c73556150fc64a9b7ff73c9ab07f9057e1d2e66cb4f58500d1788ada9a |
| `README.md` | 14d6ba615c11dbef37a9f6906f83103618410150a3f312aad293e0b973674d90 |
| `workplace/index.html` | 64bff889539f250cadd82f15f88b49bb6cf8e54664d3c22b385155708ea0caa8 |
| `.github/workflows/checks.yml` | 4b881ad1bf42320358fc391de74b13092cd9660d66e30d2790aad0fa946f0f9e |
| `tests/suite.json` | d291c4dbdc6fb85732fcb03bd364b0e5e776446955ae6fd034836a6c0e56d41f |
| `tests/LOCK.txt` | 08f8e7beee64356a6a92caaa402535d532ffb31dece8f99dd4d89d5f4d589b7b |
| `tests/check_phase3d.py` | 024fd19caa07bb1a805f9ada53ffc1c6b8ee335c31794b9812df295701601998 |
| `tests/check_decisions.py` | e3fd9025dac5467bcd9a7bd3da9b7b78590f1097422cff1e605a8e54dc35dc08 |
| `tools/decisions.py` | 7f20d51e9e4c0a4235befbf050b7dd6473a95c7f89bf472cfe473fc87d15d3f7 |
