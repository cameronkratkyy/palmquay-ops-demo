# Blind review 39: the gates tab made easy to follow, merged with the Map replay, 12/18/2026

*Fictional company, sample records. Summarized from the reviewer's report.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent (read-only tools), two rounds. It read the code, the data and the built page; it did not render the page. The author clicked the new parts in a browser: the guide, each Next gate line, the fold opening on the lit card, Open every card (11 open, then 1), the jump buttons, a planted stop at gate 4, and the Map replay after the merge, with no console errors |
| What changed | The owner asked for the "One email, every gate" tab to be "super friendly and easy to follow but complex". Added in `dashboard/build.py`: a "How to follow it" box (three steps, a legend for every result, a plain-English word list), Jump to buttons for each section, one plain sentence per gate on each card and in the line under the buttons ("Gate 4 of 11 . Ever bounced? ..."), each card's rule and records folded under "The rule and the records" (gate 1 open; the card being walked opens by itself), and an "Open every card" switch. Nothing was removed. Then origin/main (the Map replay, 0f1d762) was merged into main: conflicts only in the built `dashboard/data.json` and `dashboard/index.html` (rebuilt) and in review 35 (the live copy kept) |
| Brief | Six checks: F1 each plain sentence is true to its gate's written rule and result; F2 the word list and legend say nothing false; F3 nothing removed, the start report still inside gate 1's card; F4 the page script keeps Next gate, Run every gate, Start over, Approve and the planted stops working, every jump target exists once, nothing sends; F5 the merge kept both sides; F6 no real names or job tools on the page |
| Round 1 | PASS on F3, F4, F5, F6. FAIL on F1 (the fresh-eyes sentence said it reviewed this page, but the review on file covers the Outreach tab; the flag sentence said the email waits, but a flagged email goes on with a dated step; "today", "never picked" and "safe to use" said more than the rules) and F2 (the word list's Flag line had the same flaw as the flag sentence). F6 also noted "largest" in an older furnishing sample line, kept: the word is barred only in the author's newsletter |
| Applied after round 1 | The five sentences and the Flag line now say only what the rules and data say: the fresh-eyes gate reviewed the campaign and the Outreach tab; a flagged email goes on and the flag asks the rep to add the co-owner or note why it goes to one owner; the pick gate names the campaign's schedule; the bounce gate says the address isn't on the list of every address that ever bounced |
| Round 2 | PASS on every fixed sentence and the Flag line, each checked against rules.json and gates.json (the flag sentence against P02's move; the fresh-eyes sentence against review 32, the Outreach tab, Overall: PASS) |

Overall: PASS

## Manifest (SHA-256 of each file as reviewed, after the last fix)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | 224cef5ff1f5e94d698f2ebf6b69ee2f5bddfe980c05a9fb1e4a24a1ddd68cfd |
| `docs/diagram.html` | 66797dedc58363e2e400b9525b48e7f93e937e738b834f5cbbabb847bbc056fa |
| `dashboard/build.py` | 0daf880308a0fde2b4f5c3d6c989760cf6640acecfe7d5ace06380af2a05721b |
| `crm/outreach/gates/gates.py` | 8d17a2ebb66bf932fd5cfe83d97fd18cc60c783b384af99d2bb96de8ecf8a43b |
| `crm/outreach/gates/rules.json` | f7505ea4057bf3351ac48a5e07a4fa81887459f4006aa7aff237767e1745a8f2 |
| `crm/outreach/gates/system-parts.json` | df861aaa423ac02aa9e22c3ccf1b063f868cd958b5e116955f4a92a2862e2c60 |
| `crm/outreach/gates/out/gates.json` | bba1d82512821f072d80521c4316c32943442ddbabc6ede9b92ea3c05c0b4673 |
| `tests/check_gates.py` | 828a32564a347f1df462938f4bedeb39ecb95cca2479598b7ec3835bf5913ed8 |
| `tests/answer-key-gates.json` | 598faf2b49ae6f5dbf146234945cffac625aa4ac32475c38a05f6078756b27d7 |
| `tests/check_phase3b.py` | 9da39d5aadd260a8687dfe50eedf3749da9abb0c4fc8c9e9f2ee23cc96ddb188 |
| `tests/suite.json` | e700024280d37ffe7cf43ff9b401807701856e162706db1c9e226369f2fd714b |
| `.github/workflows/checks.yml` | 4ff005f9154c507f847c9551c0b6547d39f88754bff2da1a19d95092d84dd51e |
