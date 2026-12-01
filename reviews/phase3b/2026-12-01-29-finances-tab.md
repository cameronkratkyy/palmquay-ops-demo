# Blind review 29: the Finances tab, two new call cards, and the phone layout (Phase 4d), 12/1/2026

*Fictional company, sample records. Summarized from the reviewer's reports.*

| Field | Value |
|---|---|
| Reviewer | the author's registered `checker` agent, the same instance as reviews 25-28 (read-only tools), two rounds |
| What changed | A new Finances tab (the owner team's bills and income, what's due through month end, alerts before yearly bills, cash runway, break-even doors, the Unit 4B budget line; owners' trust money never counted), two call cards added to match the author's own notes (35), and phone-width layout rules |
| Round 1 | FAIL on G2, G6. Every total recounted right, but a line added after an outside review (employer payroll taxes on top of the coordinator's $25 an hour) double-counted: `money/inputs/assumptions.json` says the $25 already covers pay plus taxes and benefits. Also the README still said 15 callable leads (13) |
| Applied after round 1 | The payroll-tax line removed and the coordinator line labeled loaded cost, citing the record; break-even back to 28 doors and the runway to 3.4 / 4.4 / 3.1; the README's lead count; the tab's "personal finances page" wording and the internal decision codes in the README removed |
| Round 2 | PASS. Phone layout: not rendered by the reviewer; checked by the author's assistant in a phone-emulating browser at 375 px (page width 375 on every tab; the Map's diagram scrolls sideways). The runs it can't make were made after it: `check_phase4d.py` 9 of 9, self-test 9 of 9 |

Overall: PASS

Not changed (listed for the author): a 12-month cash forecast and an operating plan-vs-actual (suggested by the outside review); the header tile that calls committed money "spend" (predates this piece); the call-order line in the call cards doesn't name the two new cards.

## Manifest (SHA-256)
| File | SHA-256 |
|---|---|
| `docs/video-script.md` | 6bcb5c79f08fbad8619d713eed43ef628e479f51b73187c8f7401ccbb79760ce |
| `docs/explainer.md` | be9e719c3851edcf222588dc0f0bbca687ab37680a58a50634ebcb49ea4a576a |
| `docs/diagram.html` | f72253ba9486dc1e352f6d994a8e040ea1463421a517f730245d18cdccf88350 |
| `dashboard/build.py` | ea4e6fc1f9ab0a90895e8798ddc755b5f9f756afb3363a8f59a796177673108a |
| `README.md` | 335bd816fa337efbe261d0c1bf5379662fa814e33e7f8269137364dc143a8a86 |
| `dashboard/README.md` | 9c3535bbe17528dce8a76f74579be4d1d2cf5945af9803cd850dc5fb5f46e6c3 |
| `tests/check_phase3b.py` | ee0d7532ca77db9cdd4ff7c98e7bfc9d0c79b899487afb430d644706f7b32918 |
| `tests/check_phase3d.py` | 20d7f7efbdbb81f7e0b94c9b0340c408666df84510b6b252cd9d9504dbdda12a |
| `tests/check_phase3f.py` | 6b9f026da1058ff133ee47ca510df20d7fda282d1b01474d8e4c3104baa22cdf |
| `tests/check_phase3i.py` | a399687f7e8be51a3a3f0f71596d747415a9a9eb881647c2a79dd116c2475124 |
| `tests/check_phase4a.py` | 830c36cd441c104896e20302bd84ba423c0ea15a1be789eba1e16731a6d4ce64 |
| `tests/check_phase4b.py` | c19fccb9773f6005aefa30a53249f508b6708d72387d4684958324d0ec6fe164 |
| `tests/check_phase4c.py` | e3691281cf44301dbc112195957243da644e8f9ad03afe7cd13fbf2e90562178 |
| `tests/check_phase4d.py` | e42b0838e634e7512bfcf1e1dad6b1b7131320a27591bd62571bc997a67b361e |
| `tests/suite.json` | d7270657e58b2403f754c9f82a7451ede8f90d1518c9db8c90f2f987108c6124 |
| `.github/workflows/checks.yml` | 7f3283d114ae43a962c801263b8f369fcd0009e7aad2c60fec8a1b6ea9b63d3e |
| `tools/render.py` | 2b7ed6991fbc3f664201ae44af103df60932a0cadec8e2be2ae1095f0e60c6cc |
| `tools/pm.py` | 544e338fe6ef60a544db1d8019cca2ae06bfb198e439a6a205bb8a5102802213 |
| `crm/crm.py` | 4bed649ddbbad65756a4aaae13fc49ec01ff371f01e5dcad1ebaa24a8e2d3bc2 |
| `crm/calls/calls.py` | 508202d409baacf4517468bba34b120590c68297e3abf263007dc38b54bdc9bd |
| `crm/calls/call-script.md` | 0f5c42e4c8280c281a5e0b923e9d3ddcde768c121434f904a4273868f5686a57 |
| `finance/finance.py` | 0091bb9749fcfbf2d6e5fc66429393776c977970ccb349fb8105b52619d03c7e |
| `finance/inputs/items.csv` | 51b43174e2709dd8856b6619dd2cff1f30a708bca69c92f5bf63eebc9a31d366 |
