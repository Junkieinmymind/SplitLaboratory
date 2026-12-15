# Independent Risk Benchmark: 50 Synthetic Cases + 9 Boundaries

**Issue:** #3  
**Owner:** Risk & Data Analyst  
**Implementation branch:** `fix/priority-three-hardening`  
**Status:** Frozen reference labels, executable evaluator and anti-circular tests are implemented in PR #18; CI passed on 5 Dec 2026. PR #18 reached main through #15 and the integration chain in #1.

## Purpose and limitation

The earlier generator called `calculate_limit()` to create expected values, while the evaluator called the same function to test them. That was circular validation and could conceal a defect in the implementation.

The expected labels in the checked-in fixtures are now treated as immutable reference data. They were independently recalculated using integer arithmetic from the approved educational rule. The input generator no longer imports the Risk Engine and cannot overwrite the frozen benchmark: it writes only input fields to `data/demo_cases.generated.csv`. The evaluator calls `calculate_limit()` only for actual outcomes.

This benchmark measures **rule-conformance** to the approved deterministic formula. It does not measure predictive credit risk, fairness, or absence of bias.

## Independent calculation

For integer RUB inputs:

1. `D = max(income - expenses - obligations, 0)`
2. `B = min(floor(D * 30 / 100), 30000)`
3. `L = floor(B * multiplier_percent / 10000) * 100`
4. Multipliers: `on_time=100`, `no_history=75`, `late=40`.
5. Reject when `L < 1000`; otherwise approve only when requested amount is no greater than `L`.

The reference arithmetic is separate from the application function and uses integer division only. The production Risk Engine remains unchanged.

## Frozen fixtures

- `data/demo_cases.csv`: 50 synthetic cases, expected limit, expected decision and expected reason code.
- `data/demo_cases_boundary.csv`: 9 boundary cases covering minimum limit, requested amount around the limit, rounding transitions, cap, and zero disposable income.

Boundary scenario B05 was corrected during implementation: its expected limit is 10,100 RUB and requested amount is 10,050 RUB, so the expected decision is **approved**. The previous false label contradicted the documented formula.

## Boundary decision table

Source: [PR #17](https://github.com/Junkieinmymind/SplitLaboratory/pull/17), reconciled with the [frozen fixture](../../data/demo_cases_boundary.csv). Values are in RUB.

| ID | Income | Expenses | Obligations | History | Request | D | B | L | Decision | Check |
|---|---:|---:|---:|---|---:|---:|---:|---:|---|---|
| B01 | 5000 | 1500 | 160 | on_time | 1000 | 3340 | 1002 | 1000 | approve | exact minimum, req=limit |
| B02 | 5000 | 1500 | 160 | on_time | 1001 | 3340 | 1002 | 1000 | reject | req 1 above limit |
| B03 | 5000 | 1500 | 160 | on_time | 999 | 3340 | 1002 | 1000 | approve | req 1 below limit |
| B04 | 44887 | 0 | 0 | no_history | 10000 | 44887 | 13466 | 10000 | approve | rounding transition (lower) |
| B05 | 44890 | 0 | 0 | no_history | 10050 | 44890 | 13467 | 10100 | approve | rounding transition (upper) |
| B06 | 100000 | 0 | 0 | on_time | 30000 | 100000 | 30000 | 30000 | approve | exact cap |
| B07 | 99999 | 0 | 0 | on_time | 29950 | 99999 | 29999 | 29900 | reject | cap boundary (below) |
| B08 | 10000 | 20000 | 5000 | on_time | 1000 | 0 | 0 | 0 | reject | negative D → minimum |
| B09 | 3170 | 0 | 0 | on_time | 1000 | 3170 | 951 | 900 | reject | L=900 < 1000 minimum |

## Automated protections

- `scripts/generate_demo_data.py` generates inputs only and writes to a separate `*.generated.csv` path.
- `tests/test_demo_data.py` verifies all 59 frozen cases, including reason codes, and checks the generator AST for any import/reference to `calculate_limit` or expected-label generation.
- `scripts/evaluate_demo_data.py` reports per-fixture and combined exact matches, reason-code matches, confusion matrix, and every mismatch; it exits non-zero on any mismatch.

## Expected verified totals

The 50-case fixture has 50 exact matches. The 9 boundary fixture has 9 exact matches after correcting B05. Combined expectation: 59/59 rule-conformance, with confusion matrix TN=33, FP=0, FN=0, TP=17 for the original 50-case set. Final CI run #135 passed after the Python 3.12 lock check was restored: 28 pytest passed (1 warning), Ruff passed, wheel packaging passed, and Docker API/persistence smoke passed. The evaluator confirmed 59/59 rule-conformance. The documentation values are not a substitute for the actual test output.

## Scope boundary

The risk formula, coefficients, thresholds and rounding are unchanged. No real financial information or personal data is used. This benchmark does not justify changing risk policy.
