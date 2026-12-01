"""A broken delivery must not break the season: the file is rejected, the other
sources flow, the finding is visible, and the quality gate stops publication."""
import pandas as pd

from bds.cli import EXIT_GATE_FAILED, EXIT_OK, main
from bds.pipeline import run


def _break_lims(project):
    path = project / "data/raw/lims_root_quality_2025.csv"
    df = pd.read_csv(path, dtype=str)
    df.rename(columns={"sugar_pct": "sugar"}).to_csv(path, index=False)


def test_breached_file_is_rejected_and_others_flow(project):
    _break_lims(project)
    r = run(root=project, deliverables=False)
    assert r["summary"]["sources_loaded"] == 3 and r["summary"]["schema_errors"] == 1
    s00 = r["dq_issues"][r["dq_issues"].rule_id == "DQ-S00"]
    assert len(s00) == 1 and "sugar_pct" in s00.detail.iat[0]
    assert not r["summary"]["gates_passed"]


def test_cli_exit_codes(project):
    assert main(["--root", str(project), "run"]) == EXIT_OK
    _break_lims(project)
    assert main(["--root", str(project), "run"]) == EXIT_GATE_FAILED
    assert main(["--root", str(project), "run", "--no-fail"]) == EXIT_OK


def test_missing_file_is_reported(project):
    (project / "data/raw/legacy_maize_trials_2025.csv").unlink()
    r = run(root=project, deliverables=False)
    assert r["summary"]["schema_errors"] == 1 and "not found" in r["dq_issues"].detail.iat[-1]
