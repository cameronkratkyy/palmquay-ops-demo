# Blind review 27: the Pipeline tab, the owner CRM (Phase 4b), 12/1/2026

*Fictional company, sample records. Summarized from the reviewer's reports.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent, the same instance as reviews 25 and 26 (read-only tools), three rounds |
| What changed | A new dashboard tab, Pipeline: `crm/crm.py`, a plain script, keeps an owner pipeline in SQLite (`crm/crm.db`) with the 8 owners from the New owners tab and 16 sample leads, flags data-quality problems by written rules, syncs a spreadsheet both ways (holding a row the database changed since the export), and writes a HubSpot-ready import file. After the first build, an outside AI research tool (Perplexity) reviewed screenshots with the hiring context; its points led to v2 (forecast categories, a loss reason, the activity history, open items per owner, the qualified-stage and 14-day notes, a Deal Owner column and import caveats, "a plain script", "no outreach here"), with the rules, inputs, and answer key re-locked by hand before the tool's v2 |
| How it ran | D1 every fee, count, funnel row, weighted figure, forecast category, and the three counts (16 / 13 / 22) recounted by hand; D2 the 5 flags true by the rules, none elsewhere, open items = each packet's issues; D3 the sync by its stated rule (P04, P07 applied; P09 held; nothing overwritten; 3 activities); D4 the HubSpot file; D5 CRM vocabulary and practice; D6 wording; D7 README claims; D8 no real person, company, or address |
| Round 1 | FAIL on D5, D6, D7 (D1-D4, D8 PASS: every number matched). Required: the 8 owners were called "signed" and "Closed won", but one co-owner hasn't signed, one condo waits on its association, and no acceptance decision is recorded |
| Applied after round 1 | They became "Accepted for onboarding" (rules v2.1, re-locked) with the reason on the tab; the HubSpot caveat names the assumed Deal Owner and that HubSpot needs the stage names; a double space in two Deal Names; "2 wait for a person, a duplicate to merge and an existing client" |
| Round 2 | PASS on D1-D8. Optional from the reviewer: "accepted" sits next to "the acceptance decisions are still blank"; two places still said "won" |
| Applied after round 2 | "In onboarding" everywhere a reader sees those 8 (rules v2.2, re-locked); the ALREADY_CLIENT rule and the README's last "won" reworded |
| Round 3 | PASS: nothing reader-facing calls them accepted, won, closed, or signed; the label and the caveat agree. The runs it can't make were made after it: `check_phase4b.py` 10 of 10, self-test 10 of 10; the full suite runs once this review is saved |

Overall: PASS

Not changed (listed for the author): the internal stage value for those 8 rows is still "Won" in the database and the rules (never shown); a stage-conversion history, an outreach cadence with call or email content, and a lead score were suggested by the outside review and not built.

## Manifest (SHA-256)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | 8ece34709c4b68fee0012015d24b4a6af3eafe5c54ebf619cb1a6a066516f6b5 |
| `docs/diagram.html` | 73a821255800838b7d9a8dc9eb4a4cb624559af5721cbd4a7f8cea3cae50e592 |
| `dashboard/build.py` | 06d77ccf3e5b9a1421a91f0e91dc981d4c6f93b85399f0d65dfadeb258b13db6 |
| `README.md` | 0811918213b1023d39861908821985ca489474b89e0282f684e2cf259ade6b16 |
| `dashboard/README.md` | 35892e571663cab19057b875fc4fa575aba2bf746934a97c6f032296c449432c |
| `tests/check_phase3b.py` | 2a0113d4225a5aa9fc25e5dc4ebec5889d3be4cb770613d505bb0a0a3672d723 |
| `tests/check_phase3d.py` | b42089c58bb1743a3524aca73ceb802df53b40ffd66f511adf2f2d22abfdcfa1 |
| `tests/check_phase3f.py` | 6b9f026da1058ff133ee47ca510df20d7fda282d1b01474d8e4c3104baa22cdf |
| `tests/check_phase3i.py` | a399687f7e8be51a3a3f0f71596d747415a9a9eb881647c2a79dd116c2475124 |
| `tests/check_phase4a.py` | 830c36cd441c104896e20302bd84ba423c0ea15a1be789eba1e16731a6d4ce64 |
| `tests/check_phase4b.py` | c19fccb9773f6005aefa30a53249f508b6708d72387d4684958324d0ec6fe164 |
| `tests/suite.json` | 407ebdf51a553f3a1ddf66328cd95fe6553899134a23b1e3e45da6bc60264139 |
| `.github/workflows/checks.yml` | 8ad48f41077027a999473cf71ffa4ae6ff00f0fc4de64c60ce14521678d88fa8 |
| `tools/render.py` | 2b7ed6991fbc3f664201ae44af103df60932a0cadec8e2be2ae1095f0e60c6cc |
| `tools/pm.py` | 544e338fe6ef60a544db1d8019cca2ae06bfb198e439a6a205bb8a5102802213 |
| `company/pm-rules.json` | fc4dab8a5338aab0b6ee0a4a5f24961c9aa526bf79ffc86820e1458e07cc4588 |
| `crm/crm.py` | 4bed649ddbbad65756a4aaae13fc49ec01ff371f01e5dcad1ebaa24a8e2d3bc2 |
| `crm/rules.json` | be21e0475389d98bad802b2a44820bdb9451fe7d9193104dbb45b124ebe57c32 |
