import json

import pandas as pd


def test_deliverables_written(results):
    out = results["settings"].output_dir
    for f in ("data_quality_dashboard.html", "breeder_report.xlsx", "run_manifest.json", "run_history.csv",
              "steward_review_queue.csv", "breeding.duckdb"):
        assert (out / f).exists(), f


def test_star_schema_is_consistent(results):
    ex = results["settings"].output_dir / "exports"
    fact = pd.read_parquet(ex / "fact_observation.parquet")
    dim_g = pd.read_parquet(ex / "dim_germplasm.parquet")
    dim_t = pd.read_parquet(ex / "dim_trait.parquet")
    assert fact.germplasm_id.dropna().isin(dim_g.germplasm_id).all()
    assert fact.trait_id.isin(dim_t.trait_id).all()
    assert fact.obs_id.is_unique


def test_workbook_sheets(results):
    xl = pd.ExcelFile(results["settings"].output_dir / "breeder_report.xlsx")
    assert xl.sheet_names == ["About", "Entry performance", "Trial quality", "Review queue", "Quarantine",
                              "DQ scorecard"]


def test_manifest_has_checksums_and_gates(results):
    m = json.loads((results["settings"].output_dir / "run_manifest.json").read_text())
    assert all(len(i["sha256"]) == 64 for i in m["inputs"])
    assert m["summary"]["gates_passed"] is True
