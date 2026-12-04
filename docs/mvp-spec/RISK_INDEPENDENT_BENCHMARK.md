# Independent Benchmark: 50 Synthetic Scenarios + Boundary Tests

**Issue:** #3  
**Owner:** Risk & Data Analyst  
**Branch:** feature/SL-risk-independent-benchmark  
**Status:** Benchmark labels independently recalculated; implementation pending.

---

## 1. Problem: Circular Validation

### Current architecture (before fix)

- `generate_demo_data.py` → calls `calculate_limit()` → writes `expected_limit`
- `demo_cases.csv` → contains `expected_limit` and `expected_approved`
- `evaluate_demo_data.py` → calls `calculate_limit()` again → compares with expected

### Why it's circular

The same function (`calculate_limit`) produces both the expected label and the actual result. A defect in the formula would appear in both places, and the evaluator would not detect it. This is **self-consistency testing**, not independent validation.

### Solution

Fix 50 expected labels as an **immutable benchmark**. The generator must not call `calculate_limit`. The evaluator calls `calculate_limit` only for actual results and compares with frozen expected labels.

---

## 2. Independent Reference Methodology

**Important:** This reference procedure does NOT import `splitlab.risk` and does NOT call `calculate_limit`.

### Formula (from README.md)

1. **Disposable income:** `D = max(Income - Expenses - Obligations, 0)`
2. **Baseline limit:** `B = min(floor(D * 30 / 100), 30000)`
3. **Final limit:** `L* = floor(B * multiplier_percent / 10000) * 100`
   - `on_time` → multiplier = 100 (1.00)
   - `no_history` → multiplier = 75 (0.75)
   - `late` → multiplier = 40 (0.40)
4. **Decision:**
   - If `L* < 1000` → reject with reason `limit_below_minimum`
   - If `Requested > L*` → reject with reason `requested_amount_exceeds_limit`
   - Otherwise → approve with reason `approved`

### Interpretation

This is **rule-conformance accuracy** (correspondence to the documented deterministic rule), NOT:
- Predictive accuracy
- Credit risk performance
- Fairness evidence
- Proof of absence of bias

---

## 3. Decision Table: 50 Synthetic Scenarios

All amounts are synthetic RUB.

| ID | Income | Expenses | Obligations | History | Requested | D | B | Multiplier | L* | Expected | Reason |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S001 | 45000 | 10000 | 0 | on_time | 1000 | 35000 | 10500 | 1.00 | 10500 | approve | approved |
| S002 | 52919 | 13571 | 1879 | no_history | 4000 | 37469 | 11240 | 0.75 | 8400 | approve | approved |
| S003 | 60838 | 17142 | 3758 | late | 7000 | 39938 | 11981 | 0.40 | 4700 | reject | requested_amount_exceeds_limit |
| S004 | 68757 | 20713 | 5637 | on_time | 10000 | 42407 | 12722 | 1.00 | 12700 | approve | approved |
| S005 | 76676 | 24284 | 7516 | no_history | 13000 | 44876 | 13462 | 0.75 | 10000 | reject | requested_amount_exceeds_limit |
| S006 | 84595 | 27855 | 9395 | late | 16000 | 47345 | 14203 | 0.40 | 5600 | reject | requested_amount_exceeds_limit |
| S007 | 92514 | 31426 | 11274 | on_time | 19000 | 49814 | 14944 | 1.00 | 14900 | reject | requested_amount_exceeds_limit |
| S008 | 100433 | 34997 | 13153 | no_history | 22000 | 52283 | 15684 | 0.75 | 11700 | reject | requested_amount_exceeds_limit |
| S009 | 108352 | 38568 | 15032 | late | 25000 | 54752 | 16425 | 0.40 | 6500 | reject | requested_amount_exceeds_limit |
| S010 | 116271 | 42139 | 16911 | on_time | 28000 | 57221 | 17166 | 1.00 | 17100 | reject | requested_amount_exceeds_limit |
| S011 | 124190 | 45710 | 18790 | no_history | 31000 | 59690 | 17907 | 0.75 | 13400 | reject | requested_amount_exceeds_limit |
| S012 | 132109 | 49281 | 20669 | late | 34000 | 62159 | 18647 | 0.40 | 7400 | reject | requested_amount_exceeds_limit |
| S013 | 140028 | 52852 | 22548 | on_time | 2000 | 64628 | 19388 | 1.00 | 19300 | approve | approved |
| S014 | 147947 | 56423 | 24427 | no_history | 5000 | 67097 | 20129 | 0.75 | 15000 | approve | approved |
| S015 | 155866 | 59994 | 1306 | late | 8000 | 94566 | 28369 | 0.40 | 11300 | approve | approved |
| S016 | 163785 | 13565 | 3185 | on_time | 11000 | 147035 | 30000 | 1.00 | 30000 | approve | approved |
| S017 | 171704 | 17136 | 5064 | no_history | 14000 | 149504 | 30000 | 0.75 | 22500 | approve | approved |
| S018 | 179623 | 20707 | 6943 | late | 17000 | 151973 | 30000 | 0.40 | 12000 | reject | requested_amount_exceeds_limit |
| S019 | 47542 | 24278 | 8822 | on_time | 20000 | 14442 | 4332 | 1.00 | 4300 | reject | requested_amount_exceeds_limit |
| S020 | 55461 | 27849 | 10701 | no_history | 23000 | 16911 | 5073 | 0.75 | 3800 | reject | requested_amount_exceeds_limit |
| S021 | 63380 | 31420 | 12580 | late | 26000 | 19380 | 5814 | 0.40 | 2300 | reject | requested_amount_exceeds_limit |
| S022 | 71299 | 34991 | 14459 | on_time | 29000 | 21849 | 6554 | 1.00 | 6500 | reject | requested_amount_exceeds_limit |
| S023 | 79218 | 38562 | 16338 | no_history | 32000 | 24318 | 7295 | 0.75 | 5400 | reject | requested_amount_exceeds_limit |
| S024 | 87137 | 42133 | 18217 | late | 35000 | 26787 | 8036 | 0.40 | 3200 | reject | requested_amount_exceeds_limit |
| S025 | 95056 | 45704 | 20096 | on_time | 3000 | 29256 | 8776 | 1.00 | 8700 | approve | approved |
| S026 | 102975 | 49275 | 21975 | no_history | 6000 | 31725 | 9517 | 0.75 | 7100 | approve | approved |
| S027 | 110894 | 52846 | 23854 | late | 9000 | 34194 | 10258 | 0.40 | 4100 | reject | requested_amount_exceeds_limit |
| S028 | 118813 | 56417 | 733 | on_time | 12000 | 61663 | 18498 | 1.00 | 18400 | approve | approved |
| S029 | 126732 | 59988 | 2612 | no_history | 15000 | 64132 | 19239 | 0.75 | 14400 | reject | requested_amount_exceeds_limit |
| S030 | 134651 | 13559 | 4491 | late | 18000 | 116601 | 30000 | 0.40 | 12000 | reject | requested_amount_exceeds_limit |
| S031 | 142570 | 17130 | 6370 | on_time | 21000 | 119070 | 30000 | 1.00 | 30000 | approve | approved |
| S032 | 150489 | 20701 | 8249 | no_history | 24000 | 121539 | 30000 | 0.75 | 22500 | reject | requested_amount_exceeds_limit |
| S033 | 158408 | 24272 | 10128 | late | 27000 | 124008 | 30000 | 0.40 | 12000 | reject | requested_amount_exceeds_limit |
| S034 | 166327 | 27843 | 12007 | on_time | 30000 | 126477 | 30000 | 1.00 | 30000 | approve | approved |
| S035 | 174246 | 31414 | 13886 | no_history | 33000 | 128946 | 30000 | 0.75 | 22500 | reject | requested_amount_exceeds_limit |
| S036 | 182165 | 34985 | 15765 | late | 1000 | 131415 | 30000 | 0.40 | 12000 | approve | approved |
| S037 | 50084 | 38556 | 17644 | on_time | 4000 | 0 | 0 | 1.00 | 0 | reject | limit_below_minimum |
| S038 | 58003 | 42127 | 19523 | no_history | 7000 | 0 | 0 | 0.75 | 0 | reject | limit_below_minimum |
| S039 | 65922 | 45698 | 21402 | late | 10000 | 0 | 0 | 0.40 | 0 | reject | limit_below_minimum |
| S040 | 73841 | 49269 | 23281 | on_time | 13000 | 1291 | 387 | 1.00 | 300 | reject | limit_below_minimum |
| S041 | 81760 | 52840 | 160 | no_history | 16000 | 28760 | 8628 | 0.75 | 6400 | reject | requested_amount_exceeds_limit |
| S042 | 89679 | 56411 | 2039 | late | 19000 | 31229 | 9368 | 0.40 | 3700 | reject | requested_amount_exceeds_limit |
| S043 | 97598 | 59982 | 3918 | on_time | 22000 | 33698 | 10109 | 1.00 | 10100 | reject | requested_amount_exceeds_limit |
| S044 | 105517 | 13553 | 5797 | no_history | 25000 | 86167 | 25850 | 0.75 | 19300 | reject | requested_amount_exceeds_limit |
| S045 | 113436 | 17124 | 7676 | late | 28000 | 88636 | 26590 | 0.40 | 10600 | reject | requested_amount_exceeds_limit |
| S046 | 121355 | 20695 | 9555 | on_time | 31000 | 91105 | 27331 | 1.00 | 27300 | reject | requested_amount_exceeds_limit |
| S047 | 129274 | 24266 | 11434 | no_history | 34000 | 93574 | 28072 | 0.75 | 21000 | reject | requested_amount_exceeds_limit |
| S048 | 137193 | 27837 | 13313 | late | 2000 | 96043 | 28812 | 0.40 | 11500 | approve | approved |
| S049 | 145112 | 31408 | 15192 | on_time | 5000 | 98512 | 29553 | 1.00 | 29500 | approve | approved |
| S050 | 153031 | 34979 | 17071 | no_history | 8000 | 100981 | 30000 | 0.75 | 22500 | approve | approved |

---

## 4. Boundary Tests: 9 Additional Scenarios

The original 50 cases do not isolate all required boundary conditions. Added dedicated tests for:
- Exact minimum limit (L=1000)
- Rounding transitions (L=10000 ↔ L=10100)
- Cap boundary (B=30000 ↔ B=29999)
- Negative disposable income (D=0)
- Requested amount exactly at/above/below limit

| ID | Income | Expenses | Obligations | History | Requested | D | B | L* | Expected | Reason |
|---|---|---|---|---|---|---|---|---|---|---|
| B01 | 5000 | 1500 | 160 | on_time | 1000 | 3340 | 1002 | 1000 | approve | exact minimum, req=limit |
| B02 | 5000 | 1500 | 160 | on_time | 1001 | 3340 | 1002 | 1000 | reject | req 1 above limit |
| B03 | 5000 | 1500 | 160 | on_time | 999 | 3340 | 1002 | 1000 | approve | req 1 below limit |
| B04 | 44887 | 0 | 0 | no_history | 10000 | 44887 | 13466 | 10000 | approve | rounding transition (lower) |
| B05 | 44890 | 0 | 0 | no_history | 10050 | 44890 | 13467 | 10100 | reject | rounding transition (upper) |
| B06 | 100000 | 0 | 0 | on_time | 30000 | 100000 | 30000 | 30000 | approve | exact cap |
| B07 | 99999 | 0 | 0 | on_time | 29950 | 99999 | 29999 | 29900 | reject | cap boundary (below) |
| B08 | 10000 | 20000 | 5000 | on_time | 1000 | 0 | 0 | 0 | reject | negative D → minimum |
| B09 | 3170 | 0 | 0 | on_time | 1000 | 3170 | 951 | 900 | reject | L=900 < 1000 minimum |

---

## 5. Evaluation Results

### 50 synthetic scenarios
- **Exact matches (limit + decision):** 50/50
- **Rule-conformance agreement:** 100.0%
- **Confusion matrix:** TN=33, FP=0, FN=0, TP=17, mismatches=0

### 9 boundary tests
- **Exact matches:** 9/9
- **Rule-conformance agreement:** 100.0%

**Total: 59/59 (100.0%)**

---

## 6. Status

- [x] Circular validation analysis
- [x] Independent recalculation of 50 labels (50/50)
- [x] Decision table + confusion matrix
- [x] Boundary expansion (9 cases)
- [ ] Implementation in `generate_demo_data.py` / `evaluate_demo_data.py` / CI — handed off to Backend
- [ ] PR with this document — in branch `feature/SL-risk-independent-benchmark`

**Closes #3**