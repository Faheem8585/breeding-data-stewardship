"""Deliverables for business users and BI tools.

* exports/  - a star schema (dimensions + facts) as Parquet, ready for Power BI,
              Tableau or a Databricks SQL warehouse; CSV if pyarrow is missing
* breeder_report.xlsx - formatted workbook for breeders and trial managers
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)


def star_schema(r: dict, md, season: int) -> dict[str, pd.DataFrame]:
    s = r["silver_observations"]
    trusted = s[~s.is_quarantined & ~s.is_duplicate_removed & s.trait_id.isin(md.traits.index)]
    trials = (s[s.trial_id.notna()].groupby("trial_id")
              .agg(crop=("crop", "first"), location_code=("location_code", lambda x: x.dropna().mode().iat[0]
                                                           if x.notna().any() else None),
                   source_system=("source_system", lambda x: ",".join(sorted(set(x)))))
              .reset_index().assign(season=season))
    return {
        "dim_germplasm": md.germplasm,
        "dim_location": md.locations,
        "dim_trait": md.traits.reset_index(),
        "dim_trial": trials,
        "fact_observation": trusted[["obs_id", "trial_id", "plot_id", "germplasm_id", "location_code", "rep",
                                     "trait_id", "obs_date", "value", "unit", "source_system", "record_key"]],
        "fact_plot": r["gold_plot_traits"],
        "agg_entry_performance": r["gold_entry_performance"],
        "agg_trial_quality": r["trial_quality"],
    }


def write_star_schema(tables: dict[str, pd.DataFrame], out: Path) -> str:
    out.mkdir(parents=True, exist_ok=True)
    try:
        import pyarrow  # noqa: F401
        fmt = "parquet"
    except ImportError:
        fmt = "csv"
    for name, df in tables.items():
        if fmt == "parquet":
            df.to_parquet(out / f"{name}.parquet", index=False)
        else:
            df.to_csv(out / f"{name}.csv", index=False)
    log.info("exports: %d tables as %s in %s", len(tables), fmt, out)
    return fmt


def write_breeder_workbook(r: dict, path: Path) -> None:
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    summary = r["summary"]
    about = pd.DataFrame({
        "Item": ["Run ID", "Season", "Observations", "Usable for analysis", "Quarantined",
                 "Quality gates", "How to read entry performance", "Data"],
        "Value": [summary["run_id"], summary["season"], summary["silver_observations"],
                  f"{summary['usable_pct']} %", summary["quarantined"],
                  "PASSED" if summary["gates_passed"] else "FAILED - see dashboard",
                  "% of checks = entry mean / mean of check varieties at the same location, averaged",
                  "Synthetic demonstration data"],
    })
    sheets = {
        "About": about,
        "Entry performance": r["gold_entry_performance"],
        "Trial quality": r["trial_quality"],
        "Review queue": r["review_queue"],
        "Quarantine": r["dq_issues"][r["dq_issues"].severity.eq("critical")],
        "DQ scorecard": r["dq_scorecard"],
    }
    with pd.ExcelWriter(path, engine="openpyxl") as xl:
        for name, df in sheets.items():
            df.to_excel(xl, sheet_name=name, index=False)
            ws = xl.sheets[name]
            ws.freeze_panes = "A2"
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1757AC")
            for i, col in enumerate(df.columns, start=1):
                width = max([len(str(col))] + [len(str(v)) for v in df[col].head(200)]) + 2
                ws.column_dimensions[get_column_letter(i)].width = min(width, 60)
            if len(df):
                ws.auto_filter.ref = ws.dimensions
    log.info("exports: breeder workbook %s", path)
