"""Steward decisions flow back into master data and fix the problem at its root."""
import pandas as pd
import pytest

from bds.pipeline import run
from bds.review import DecisionError, apply_decisions


def _decide(queue: pd.DataFrame) -> pd.DataFrame:
    q = queue.copy()
    for i, r in q.iterrows():
        if r.rule_id == "DQ-R02":
            q.at[i, "decision"] = "accept"
        elif r.raw_value in ("ZM01", "ZM02"):
            q.at[i, "decision"], q.at[i, "target"] = "map", "STD-ZM-" + r.raw_value[-2:]
        elif r.raw_value.endswith("X"):
            q.at[i, "decision"] = "register"
    return q


def test_decisions_shrink_the_queue_on_the_next_run(project):
    before = run(root=project, deliverables=False)
    log = apply_decisions(_decide(before["review_queue"]), project / "config/master_data", user="tester")
    after = run(root=project, deliverables=False)

    assert len(log) == len(before["review_queue"])
    assert (project / "config/master_data/changelog.csv").exists()
    assert len(after["review_queue"]) == 0
    assert after["summary"]["quarantined"] < before["summary"]["quarantined"]
    germ = pd.read_csv(project / "config/master_data/germplasm_master.csv")
    new = germ[germ.status == "provisional"]
    assert set(new.accepted_name) == {r for r in before["review_queue"].raw_value if r.endswith("X")}


def test_invalid_decision_changes_nothing(project):
    master = project / "config/master_data/germplasm_master.csv"
    snapshot = master.read_text()
    q = run(root=project, deliverables=False)["review_queue"]
    q.loc[0, "decision"], q.loc[0, "target"] = "map", "DOES-NOT-EXIST"
    q.loc[1, "decision"] = "accept"
    with pytest.raises(DecisionError, match="not an accepted"):
        apply_decisions(q, project / "config/master_data")
    assert master.read_text() == snapshot   # all-or-nothing


def test_unknown_decision_word_is_rejected(project):
    q = run(root=project, deliverables=False)["review_queue"]
    q.loc[0, "decision"] = "delete"
    with pytest.raises(DecisionError, match="not allowed"):
        apply_decisions(q, project / "config/master_data")
