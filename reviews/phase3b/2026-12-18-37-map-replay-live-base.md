# Blind review 37: the Map replay moved onto the live version (without the Who acts tab), 12/18/2026

*Fictional company, sample records. Summarized from the reviewer's report.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent (read-only tools), one round, on branch `map-replay-live` built from origin/main 3b2620a |
| What changed | The same Map replay that passed review 36 (on a local base that also had the Who acts tab), applied as a clean patch to the live version: `dashboard/build.py`, `dashboard/README.md`, `tests/check_phase3b.py`, plus review 36 itself; `dashboard/index.html` and `data.json` rebuilt. The author decided the Who acts tab stays off the live site, so it is not in this change. Line endings in the three edited files were put back to LF before the port, so the diff holds only real lines |
| Brief | Five checks: L1 the change holds the map replay and nothing else (no Who acts tab, no authority checks; 20 tabs); L2 the map script finds its boxes on this version's diagram and B2 reads 22 of 22 lit as expected; L3 every sentence on the strip is true and overclaims nothing; L4 the row-34 screenshot matches the counts; L5 nothing loads from the web |
| Result | PASS on all five. L1: 0 matches for Who acts, authority or data-tab="who in the page, build, diagram, or check; 20 tabs rendered. L2: "22 of 22 boxes lit as expected True", 0 lit at the start, /chase now 1 at row 2, 2 rows not drawn; the diagram unchanged. L3: the strip says the AI "prepared and left for that person to decide" and "sent, signed, ordered, or paid by the AI: 0"; no banned size words. L4: 26 AI steps, 12 handed to a person, 6 checker reviews, 2 exception rows, 0 sent; /status faded. The reviewer summed the orange badges as 13; the author re-read the screenshot: 6 + 2 + 1 + 1 + 1 + 1 = 12, matching the counts line. L5: 0 outside loads; the only link is the existing "Watch the walkthrough" |
| Also run by the author | Full check before this review: 8 of 9 (only B8, waiting on this file). Planted swap of the /screen and /request person boxes on a temp copy of this version: B2 FAIL ("22 of 22 boxes lit as expected False"), as it should |

Overall: PASS

## Manifest (SHA-256 of each file as reviewed)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | f890ce3aa56d6f02a3b3de7789421e3d781d4454ac7606511575cc9cfbd0e488 |
| `docs/diagram.html` | 2255fb09ce95c1f78d346d3b6dd7343be1338600f9bf8dfed5aa07fc418f6861 |
| `dashboard/build.py` | cf6cbfe96a36adf5f3cc2bde5d818e1d513b7a62dc3b39cc57b1cd47524234cd |
| `dashboard/README.md` | 179bc30f868458ea88c1c8f31ceb42e0e3f5e34fe77757a123de0203911011c2 |
| `tests/check_phase3b.py` | 6f22c14197e3ec993cad4372287731ea2621ac9b811397d4d938436f8937307f |
