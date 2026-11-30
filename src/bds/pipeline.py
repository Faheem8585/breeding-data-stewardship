"""End-to-end run: raw -> bronze -> silver (+ quality) -> gold -> report.

    python -m bds.pipeline            # uses data/raw, writes output/
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

from bds.ingest import load_bronze
from bds.quality import run_quality, scorecard
from bds.standardize import MasterData, build_silver

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output"
SQL = ROOT / "sql"
GOLD_MODELS = ["gold_plot_traits.sql", "gold_entry_performance.sql", "gold_dq_by_source.sql"]


def run(out_dir: Path = OUT, write_report: bool = True) -> dict[str, pd.DataFrame]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = MasterData.load()

    bronze = load_bronze()
    silver = build_silver(bronze, md)
    silver, issues = run_quality(silver, md.traits)
    card = scorecard(silver, issues)

    db_path = out_dir / "breeding.duckdb"
    db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    for name, df in bronze.items():
        con.register("tmp", df)
        con.execute(f"CREATE TABLE bronze_{name} AS SELECT * FROM tmp")
        con.unregister("tmp")
    for name, df in {"silver_observations": silver, "dq_issues": issues, "dq_scorecard": card,
                     "germplasm_master": md.germplasm, "locations_master": md.locations,
                     "trait_ontology": md.traits.reset_index()}.items():
        con.register("tmp", df)
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM tmp")
        con.unregister("tmp")
    for model in GOLD_MODELS:
        con.execute((SQL / model).read_text())

    results = {
        "silver_observations": silver, "dq_issues": issues, "dq_scorecard": card,
        "gold_plot_traits": con.table("gold_plot_traits").df(),
        "gold_entry_performance": con.table("gold_entry_performance").df(),
        "gold_dq_by_source": con.table("gold_dq_by_source").df(),
        "bronze_row_counts": pd.DataFrame(
            [{"source_system": k, "rows": len(v)} for k, v in bronze.items()]),
    }
    con.close()

    for name in ("dq_issues", "dq_scorecard", "gold_entry_performance", "gold_dq_by_source"):
        results[name].to_csv(out_dir / f"{name}.csv", index=False)
    review = issues[issues.rule_id.isin(["DQ-R01", "DQ-R02", "DQ-R04"])]
    review.drop_duplicates(["rule_id", "detail"]).to_csv(out_dir / "steward_review_queue.csv", index=False)

    summary = {
        "bronze_rows": int(sum(len(v) for v in bronze.values())),
        "silver_observations": int(len(silver)),
        "issues": int(len(issues)),
        "quarantined": int(silver.is_quarantined.sum()),
        "duplicates_removed": int(silver.is_duplicate_removed.sum()),
        "usable_pct": round(100 * float((~silver.is_quarantined & ~silver.is_duplicate_removed).mean()), 1),
        "germplasm_match": silver.groupby("germplasm_match").size().to_dict(),
    }
    (out_dir / "run_summary.json").write_text(json.dumps(summary, indent=2))
    results["summary"] = summary

    if write_report:
        from bds.report import build_report
        build_report(results, out_dir / "data_quality_dashboard.html")
    return results


if __name__ == "__main__":
    r = run()
    print(json.dumps(r["summary"], indent=2))
