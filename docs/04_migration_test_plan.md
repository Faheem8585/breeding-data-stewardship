# Migration test plan: legacy maize spreadsheet → central trial platform

Scope: move 2025 maize trial data from the legacy spreadsheet into the platform's
observation model, and retire the spreadsheet. The same plan applies to onboarding
any new source (e.g. the partner CRO workbook).

## Entry criteria
- Germplasm and location masters frozen for the migration window (fingerprint recorded in `run_manifest.json`)
- Source owner has signed off the contract `config/sources/legacy_maize.yaml`
- `bds validate` passes (contract and file agree)

## Test cases

| ID | Test | Method | Automated in |
|---|---|---|---|
| M1 | Row counts reconcile per source (long rows 1:1, wide rows × trait columns) | count compare | `test_reconciliation.py::test_row_counts_reconcile_per_source` |
| M2 | Every target row traces to a source file row and contract version | lineage columns | `test_every_silver_row_traces_to_a_source_row` |
| M3 | Unit conversions recompute from raw (dt/ha, m, kg/plot) | recompute | `test_conversions_recompute_from_raw` |
| M4 | One gold row per plot | uniqueness | `test_gold_has_one_row_per_plot` |
| M5 | 100 % of known defects detected, per defect type | injected ground truth | `test_quality_rules.py::test_every_injected_defect_is_detected` |
| M6 | Quarantined values never reach analysis tables | anti-join | `test_quarantined_values_never_reach_gold` |
| M7 | Derived traits recomputed correctly | recompute | `test_derived_white_sugar_yield` |
| M8 | Same inputs + same config → identical outputs | run twice, compare | `test_run_is_reproducible` |
| M9 | Broken delivery is rejected, other sources still flow, gate stops publication | fault injection | `test_contract_breach.py` |
| M10 | Business acceptance: breeder compares top-10 ranking old vs new | side-by-side in `breeder_report.xlsx` | manual, with breeder |
| M11 | Spot check 20 random plots against paper field notes | sample from `fact_observation` | manual, with site |

## Exit criteria
- M1–M9 green in CI; M10–M11 signed off by the maize breeding lead
- `bds run` quality gates pass
- All `critical` findings corrected at source or accepted with a documented reason
- Steward review queue empty, or every item assigned with a due date

## Rollback
Bronze is an unmodified copy of each delivered file (checksums in `run_manifest.json`);
silver and gold rebuild in about a second. Rollback = restore the previous master data
from git and rerun.
