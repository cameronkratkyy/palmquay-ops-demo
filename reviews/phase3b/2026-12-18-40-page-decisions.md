# Blind review 40: page decisions reach the system's own log (the Download decisions button, `tools/decisions.py`, `/decisions`), 12/18/2026

*Fictional company, sample records. Summarized from the reviewer's reports.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent (read-only tools), three rounds, each a fresh instance, on branch `decisions-log` built from origin/main 0f1d762 (the live version, without the Who acts tab) |
| What changed | The Audit log tab gains a **Download decisions** button that saves the page's Approve and Reject rows (kept in the browser) as `palmquay-decisions-YYYY-MM-DD-HHMMSS.json`; `tools/decisions.py import` checks each row against the built page and appends every new decision to the new `audit/decisions-log.csv`, chained like every other log, a repeat skipped and one bad row refusing the whole file; `show` and `verify-log` read it; the `/decisions` skill runs import, show, and a rebuild; the Overview gains a Last system run stamp; `tests/check_decisions.py` (D1-D7, written first) joins the suite (191 to 198 checks, every place the count is stated); Phase 4e's key counts the new log (12 to 13, re-locked with a dated line) and Phase 3d's list of later phases' logs names it |
| Brief | Seven checks: L1 scope (this feature and the counts it forces, no new tab, no address or folder exported); L2 every new sentence true of the code; L3 the importer (chain math as `tools/onboard.py`, refusals write nothing, the click time kept); L4 the page script; L5 the check (each D tests what it says, none passes on empty output, every planted break really planted); L6 the 4e key and lock; L7 wording |
| Round 1 | PASS on L1, L4, L5, L6, L7. FAIL on L2 and L3. L2: the page lead and the README said "who decided", but the importer only knows the person the card names (no sign-in), and the README table said each decision "becomes" a row when that needs a download and an import. L3: a reject reason typed on two lines (the reject box is a textarea) made a two-line CSV record, so the chain broke and every later import was refused; a value that isn't text passed and its repr was logged; the change text was never compared to the card's; the dedupe could read "decision &lt;id&gt;" inside a reason; `show` cut a reason holding "; imported " |
| Applied after round 1 | The check first (its run before the fix: 4 of 7): D3 imports a two-line reason and needs it on one line with the chain verifying; approve rows must carry the card's own change; D5 runs on its own clean copy, so a refusal can't come from a log an earlier step broke, and gains two refusals (a change the card doesn't offer, a value that isn't text). Then the importer: non-text values refused, the reason's whitespace collapsed, the change compared with the card's and the card's own text logged, a row that would take two lines refused, the dedupe anchored to the start of the detail, `show` greedy. The page, README, `dashboard/README.md`, and the skill now say the name logged is the person the card names and the page can't tell who clicked; the skill gained the rebuild step |
| Round 2 | PASS on L3 (every round 1 fix found in the code), L4, L5, L6, L7. FAIL on L1 (on an http copy the file's `page` field held the site's address and path) and L2 (the README said a hosted log was "designed", with no design in the repo; a resume line said "each reviewer's decision"). Notes: JSON `true` passed as version 1; `\d` took any script's digits; a browser's repeat download "(1).json" broke one line of `show`; the D5 pass line claimed each refusal's own cause without matching it; Last system run counted the decisions log's click times, which are the clicking computer's clock |
| Applied after round 2 | The check first (its run before the fix: 5 of 7): D1 fails if the page reads its own address, D2 needs the file's `page` to be one of two fixed phrases, each D5 refusal must print its own cause, a new refusal for a version that isn't 1 (11 kinds of bad input), and D7's recount leaves out the decisions log's click column. Then the code: `page` is "the hosted dashboard" or "a copy of the dashboard on this computer"; ASCII digits only; a type check on the version; `show` reads the whole file name; Last system run counts only this machine's clock; both README sentences reworded. Self-test grew to 12 planted breaks |
| Round 3 | PASS on all seven: the counts add up (198 in `tests/suite.json`; 10 bad files plus an edited past row; 12 breaks), every round 1 and 2 fix is in the code, every planted-break string appears exactly once in its target, and the D7 recount matches the build's |
| Also run by the author | `tests/check_decisions.py`: 7 of 7; `--selftest`: 12 of 12 caught. End to end on a throwaway copy: Download pressed in a headless browser after an approve and a reject, the file imported (2 new), `show` lists both, `verify-log` 2 of 2 OK; the same file named "(1).json" imports and shows. Full CI suite on the first pass (before the round 1 fixes): 195 of 198, the 3 misses being B8 (waiting on this file) and the two checks that re-run Phase 3b; re-run after this file |
| Not changed | The log and its chain are written as two appends, as every other log in this repo is; the Audit tab lead keeps the import command (the tab is the operator's view); the "Who" column is the person the card names, not a checked login, and every place that shows it says so |

Overall: PASS

## Manifest (SHA-256 of each file as reviewed)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | 9e0c5631ae457ba367fdf24a51ec22c045de81f036888c1f8830a3daa408eda2 |
| `docs/diagram.html` | b7bba0699001b4dbfd8c72bed7e3feb1db7df7a2d8ce77dbe11a5d9e583fe89f |
| `dashboard/build.py` | e3568207181bebe8316c12d8e10764dd84cf25dfedb87c5b8a5a0c3c4ef5d134 |
| `dashboard/README.md` | 480dc5355f51cb7c231e11f4bdbcac13b828192953f7d0bb8e439c596186bdef |
| `README.md` | 2c178287ecbb2adde1d47b8a09044674cd44f5693dfedea94763bd00bb45c25c |
| `tools/decisions.py` | 7f20d51e9e4c0a4235befbf050b7dd6473a95c7f89bf472cfe473fc87d15d3f7 |
| `tests/check_decisions.py` | e3fd9025dac5467bcd9a7bd3da9b7b78590f1097422cff1e605a8e54dc35dc08 |
| `.claude/skills/decisions/SKILL.md` | bc3f57ba79f29c2bd7fe85985706c38e7fb34182bcddac1869b5ccd46e4560b0 |
| `tests/check_phase3b.py` | 6f22c14197e3ec993cad4372287731ea2621ac9b811397d4d938436f8937307f |
| `tests/suite.json` | 0fd2810a8372488caaf6c4f441b325242b40f2c440a2ee903faf3850f90aee48 |
| `tests/answer-key-4e.json` | eb13d33652828a2465e26e93e555889f1b4e6d76e78f0fcd789af2288ebcd1f1 |
| `tests/LOCK.txt` | 45da01d419d38542d8b7bbf4b406c07cb0ca841f677d77cb536ed2519495f935 |
