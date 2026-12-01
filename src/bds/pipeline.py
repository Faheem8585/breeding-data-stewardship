"""Orchestration: raw -> bronze -> silver -> quality -> gold -> deliverables.

Every run gets a run id and writes a manifest (input checksums, contract versions,
configuration fingerprint, gate results), so any published number can be traced to
the exact files and rules that produced it. The run *fails* (exit code 2 from the CLI)
when a quality gate in pipeline.yaml is not met, so bad data cannot silently flow to
breeders or downstream systems.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from bds.config import Settings, load_settings
from bds.exports import star_schema, write_breeder_workbook, write_star_schema
from bds.ingest import load_bronze
from bds.quality import run_quality, scorecard
from bds.review import build_queue
from bds.standardize import MasterData, build_silver
from bds.stats import trial_quality

log = logging.getLogger(__name__)


def evaluate_gates(summary: dict, gates: dict) -> list[dict]:
    checks = [
        ("min_usable_pct", summary["usable_pct"], lambda v, t: v >= t, ">="),
        ("max_quarantined_pct", summary["quarantined_pct"], lambda v, t: v <= t, "<="),
        ("max_schema_errors", summary["schema_errors"], lambda v, t: v <= t, "<="),
    ]
    out = []
    for name, value, ok, op in checks:
        if name in gates:
            out.append({"gate": name, "value": value, "threshold": f"{op} {gates[name]}",
                        "passed": bool(ok(value, gates[name]))})
    return out


def _gold(settings: Settings, tables: dict[str, pd.DataFrame], db_path: Path) -> dict[str, pd.DataFrame]:
    db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        for name, df in tables.items():
            con.register("tmp_df", df)
            con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM tmp_df')
            con.unregister("tmp_df")
        created = []
        for sql_file in sorted((settings.root / "sql").glob("*.sql")):
            con.execute(sql_file.read_text(encoding="utf-8"))
            created.append(sql_file.stem.split("_", 1)[1])
            log.info("gold: ran %s", sql_file.name)
        return {name: con.table(name).df() for name in created}
    finally:
        con.close()


def run(root: Path | str | None = None, out_dir: Path | None = None, deliverables: bool = True) -> dict:
    t0 = time.perf_counter()
    settings = load_settings(root)
    out = Path(out_dir) if out_dir else settings.output_dir
    out.mkdir(parents=True, exist_ok=True)
    fingerprint = settings.fingerprint()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + fingerprint[:6]
    log.info("run %s started (config %s)", run_id, fingerprint)

    md = MasterData.load(settings.master_dir, settings.raw.get("germplasm_matching"))
    ingest = load_bronze(settings)
    silver = build_silver(ingest.bronze, settings, md)
    silver, issues = run_quality(silver, settings, md.traits, ingest.schema_errors)
    card = scorecard(silver, issues, settings)
    tq = trial_quality(silver, md.traits, settings.stats)
    queue = build_queue(silver, issues)

    tables = {f"bronze_{k}": v for k, v in ingest.bronze.items()}
    tables.update({"silver_observations": silver, "dq_issues": issues, "dq_scorecard": card,
                   "trial_quality": tq, "germplasm_master": md.germplasm, "locations_master": md.locations,
                   "trait_ontology": md.traits.reset_index()})
    gold = _gold(settings, tables, out / "breeding.duckdb")

    usable = ~silver.is_quarantined & ~silver.is_duplicate_removed
    n = max(len(silver), 1)
    summary = {
        "run_id": run_id, "config_fingerprint": fingerprint, "season": settings.season["year"],
        "started_utc": run_id[:16], "sources_loaded": len(ingest.bronze), "schema_errors": len(ingest.schema_errors),
        "bronze_rows": int(sum(len(v) for v in ingest.bronze.values())),
        "silver_observations": int(len(silver)), "findings": int(len(issues)),
        "quarantined": int(silver.is_quarantined.sum()),
        "quarantined_pct": round(100 * float(silver.is_quarantined.sum()) / n, 2),
        "duplicates_removed": int(silver.is_duplicate_removed.sum()),
        "usable_pct": round(100 * float(usable.mean()) if len(silver) else 0.0, 1),
        "review_items": int(len(queue)),
        "low_precision_trials": int((tq.status != "ok").sum()) if len(tq) else 0,
        "germplasm_match": {k: int(v) for k, v in silver.groupby("germplasm_match").size().items()},
    }
    summary["gates"] = evaluate_gates(summary, settings.gates)
    summary["gates_passed"] = all(g["passed"] for g in summary["gates"])
    summary["duration_s"] = round(time.perf_counter() - t0, 2)

    results = {"settings": settings, "master": md, "manifest": ingest.manifest,
               "silver_observations": silver, "dq_issues": issues, "dq_scorecard": card,
               "trial_quality": tq, "review_queue": queue, "summary": summary, **gold}

    if deliverables:
        _write_deliverables(results, out)
    log.info("run %s finished in %.1fs - usable %.1f%%, gates %s", run_id, summary["duration_s"],
             summary["usable_pct"], "PASSED" if summary["gates_passed"] else "FAILED")
    return results


def _write_deliverables(r: dict, out: Path) -> None:
    from bds.report import build_report

    s = r["summary"]
    for name in ("dq_issues", "dq_scorecard", "trial_quality", "gold_entry_performance", "gold_dq_by_source"):
        r[name].to_csv(out / f"{name}.csv", index=False)
    r["review_queue"].to_csv(out / "steward_review_queue.csv", index=False)
    fmt = write_star_schema(star_schema(r, r["master"], s["season"]), out / "exports")
    write_breeder_workbook(r, out / "breeder_report.xlsx")
    build_report(r, out / "data_quality_dashboard.html")
    manifest = {"summary": s, "inputs": r["manifest"], "export_format": fmt,
                "rules": [x["rule_id"] for x in r["settings"].rules if x.get("enabled", True)]}
    (out / "run_manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    hist = out / "run_history.csv"
    row = pd.DataFrame([{k: s[k] for k in ("run_id", "config_fingerprint", "sources_loaded", "bronze_rows",
                                           "silver_observations", "findings", "quarantined", "usable_pct",
                                           "review_items", "low_precision_trials", "gates_passed",
                                           "duration_s")}])
    row.to_csv(hist, mode="a", header=not hist.exists(), index=False)
