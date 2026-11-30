"""Do the rules catch the defects we know are in the data?

data/raw/_injected_defects.json is the ground truth written by the generator. Each
defect type maps to the rule that is supposed to catch it; the test fails if recall
for any type drops below 100 %, so a change to a rule or a mapping that lets bad
data through is caught before it ships.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_RULE = {
    "missing_value": "DQ-C01", "out_of_range": "DQ-V01", "duplicate_record": "DQ-U01",
    "germplasm_typo": "DQ-R02", "unknown_germplasm": "DQ-R01", "orphan_sample": "DQ-R03",
    "missing_lab_result": "DQ-C02",
}


def _caught(defect, issues):
    rule = EXPECTED_RULE[defect["defect"]]
    hits = issues[issues.rule_id == rule]
    key = defect["record_key"]
    return (key in set(hits.record_key)) or (key in set(hits.plot_id))


@pytest.mark.parametrize("defect_type", sorted(EXPECTED_RULE))
def test_every_injected_defect_is_detected(results, defect_type):
    log = [d for d in json.loads((ROOT / "data/raw/_injected_defects.json").read_text())
           if d["defect"] == defect_type]
    missed = [d for d in log if not _caught(d, results["dq_issues"])]
    assert not missed, f"{len(missed)}/{len(log)} {defect_type} not detected: {missed[:3]}"


def test_quarantined_rows_never_reach_gold(results):
    s = results["silver_observations"]
    bad_plots = set(s.loc[s.is_quarantined & s.trait_id.eq("SB_RY"), "plot_id"])
    gold = results["gold_plot_traits"]
    leaked = gold[gold.plot_id.isin(bad_plots) & gold.root_yield_t_ha.notna()]
    assert leaked.empty


def test_every_rule_has_owner_and_action():
    rules = json.loads((ROOT / "config/dq_rules.json").read_text())
    assert all(r["owner"] and r["action"] and r["severity"] in {"critical", "warning"} for r in rules)
