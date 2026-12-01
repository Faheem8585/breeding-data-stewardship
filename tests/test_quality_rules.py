"""Do the rules catch the defects we know are in the data?

data/raw/_injected_defects.json is the ground truth written by the generator. The
test fails if recall for any defect type drops below 100 %, so a change to a rule,
a threshold or a mapping that lets bad data through is caught before it ships.
"""
import json

import pytest
import yaml

from bds.quality import RULES
from tests.conftest import REPO

EXPECTED_RULE = {
    "missing_value": "DQ-C01", "out_of_range": "DQ-V01", "duplicate_record": "DQ-U01",
    "germplasm_typo": "DQ-R02", "unknown_germplasm": "DQ-R01", "orphan_sample": "DQ-R03",
    "missing_lab_result": "DQ-C02", "plausible_outlier": "DQ-A01", "invalid_date": "DQ-V02",
}


def _log():
    return json.loads((REPO / "data/raw/_injected_defects.json").read_text())


def test_ground_truth_covers_every_defect_type():
    assert {d["defect"] for d in _log()} == set(EXPECTED_RULE)


@pytest.mark.parametrize("defect_type", sorted(EXPECTED_RULE))
def test_every_injected_defect_is_detected(results, defect_type):
    issues = results["dq_issues"]
    hits = issues[issues.rule_id == EXPECTED_RULE[defect_type]]
    keys = set(hits.record_key) | set(hits.plot_id.dropna())
    missed = [d for d in _log() if d["defect"] == defect_type and d["record_key"] not in keys]
    assert not missed, f"{len(missed)} {defect_type} not detected by {EXPECTED_RULE[defect_type]}: {missed[:3]}"


def test_quarantined_values_never_reach_gold(results):
    s = results["silver_observations"]
    bad_plots = set(s.loc[s.is_quarantined & s.trait_id.eq("SB_RY"), "plot_id"])
    gold = results["gold_plot_traits"]
    assert gold[gold.plot_id.isin(bad_plots) & gold.root_yield_t_ha.notna()].empty


def test_every_configured_rule_is_implemented():
    ids = {r["rule_id"] for r in yaml.safe_load((REPO / "config/dq_rules.yaml").read_text())}
    assert ids - {"DQ-S00"} == set(RULES)


def test_rule_can_be_switched_off_in_config(project):
    from bds.pipeline import run
    path = project / "config/dq_rules.yaml"
    rules = yaml.safe_load(path.read_text())
    for r in rules:
        if r["rule_id"] == "DQ-A01":
            r["enabled"] = False
    path.write_text(yaml.safe_dump(rules))
    r = run(root=project, deliverables=False)
    assert "DQ-A01" not in set(r["dq_issues"].rule_id)


def test_severity_change_in_config_changes_quarantine(project):
    """Making the fuzzy-match rule critical must quarantine those observations."""
    from bds.pipeline import run
    path = project / "config/dq_rules.yaml"
    rules = yaml.safe_load(path.read_text())
    for r in rules:
        if r["rule_id"] == "DQ-R02":
            r["severity"] = "critical"
    path.write_text(yaml.safe_dump(rules))
    s = run(root=project, deliverables=False)["silver_observations"]
    assert s[s.germplasm_match.eq("fuzzy")].is_quarantined.all()
