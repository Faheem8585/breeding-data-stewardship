# Runbook: operating the pipeline during a season

## Routine (weekly during harvest)
1. Drop delivered files into `data/raw/` (same names as in the contracts, or update `file:`).
2. `bds validate`: rejects files that break their contract before anything runs.
3. `bds run`: exit code 0 = gates passed, publish; 2 = gate failed, outputs are written for diagnosis only.
4. Share `output/data_quality_dashboard.html` and `output/breeder_report.xlsx`.
5. Curator clears the review queue (`bds review export` → decide → `bds review apply`), then rerun.

## When a quality gate fails
| Gate | Typical cause | First action |
|---|---|---|
| `max_schema_errors` | a source changed its export (renamed/missing column) | Read DQ-S00 detail in the dashboard; ask the owner for a corrected file or update the contract version |
| `min_usable_pct` | one site/source with a systematic problem | Dashboard *Usable by source and site*: find the outlier bar, open the quarantine log filtered on it |
| `max_quarantined_pct` | a unit change or wrong file | Check DQ-V01/DQ-V04 findings for one source; often fixed by a contract unit or conversion |

Thresholds are in `config/pipeline.yaml`; changing them is a decision for the data steward, recorded in git.

## Traceability
Every run writes `output/run_manifest.json` (run id, configuration fingerprint, SHA-256 of every input file,
contract versions, gate results) and appends a row to `output/run_history.csv`. To answer *"where does this number
come from?"*: find the plot in `fact_observation` → `record_key`, `source_system`, `source_row` → the exact cell in
the delivered file, whose checksum is in the manifest.

## Scheduling
- **CI** (`.github/workflows/ci.yml`): on every push, pull request and weekly: lint, validate, run (fails on a gate),
  tests, catalogue check; job summary with metrics and gate results; deliverables kept as build artifacts.
- **CD** (`.github/workflows/cd.yml`): after green CI on `main`: rebuilds the deliverables and publishes them as the
  rolling `latest` GitHub Release (and to GitHub Pages when the repository is public); builds the Docker image, runs the full pipeline inside it as a
  smoke test, then pushes it to `ghcr.io`.
- **Docker**: `docker build -t bds . && docker run --rm -v $PWD/data:/app/data -v $PWD/output:/app/output bds`
- **Databricks**: `databricks/01_breeding_medallion.py` as a Workflow task; same contracts and SQL models.
