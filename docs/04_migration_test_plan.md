# Migration test plan: legacy maize spreadsheet → central trial database

Scope: move 2025 maize trial data from the legacy spreadsheet into the platform's
observation model, and retire the spreadsheet.

## Entry criteria
- Germplasm and location masters frozen for the migration window
- Source owner has signed off the column mapping (`MAIZE_COLUMNS` in `standardize.py`)

## Test cases

| ID | Test | Method | Automated in |
|---|---|---|---|
| M1 | Row-count reconciliation: plots × 4 traits = silver rows | count compare | `test_row_counts_reconcile` |
| M2 | Every target row traces to a source row | lineage columns not null | `test_every_silver_row_traces_to_a_source_row` |
| M3 | Unit conversions correct (dt/ha → t/ha, m → cm) | recompute from raw | `test_units_are_standardised` |
| M4 | No duplicate plots in target | uniqueness | `test_plot_totals_match_design` |
| M5 | Known defects detected (recall 100 %) | injected ground truth | `test_every_injected_defect_is_detected` |
| M6 | Quarantined data does not leak into analysis tables | anti-join | `test_quarantined_rows_never_reach_gold` |
| M7 | Derived traits recomputed correctly | recompute | `test_derived_white_sugar_yield` |
| M8 | Business acceptance: breeder compares top-10 ranking old vs new | side-by-side review | manual, with breeder |
| M9 | Spot check 20 random plots against paper field notes | sample | manual, with site |

## Exit criteria
- M1–M7 green in CI; M8–M9 signed off by maize breeding lead
- All `critical` findings either corrected at source or accepted with a documented reason
- Steward review queue empty or assigned with due dates

## Rollback
Bronze tables are immutable copies of the delivered files; silver and gold are rebuilt
from bronze in under a minute, so rollback = rerun with the previous master data version.
