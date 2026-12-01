import json
from types import SimpleNamespace

import pandas as pd

from bds.config import load_settings
from bds.onboard import draft_contract, profile, write_draft
from bds.pipeline import run


def test_partner_workbook_is_mapped_without_help(project):
    st = load_settings(project)
    contract, prof, notes = draft_contract(project / "data/raw/partner_cro_sugarbeet_2025.xlsx", "p", st,
                                           crop="sugar_beet")
    assert set(contract["fields"]) == {"plot_id", "trial_id", "location", "germplasm", "rep", "date"}
    assert {s["trait_id"] for s in contract["traits"].values()} == {"SB_RY", "SB_SC", "SB_CLS", "SB_BO"}
    assert any("plot_area_m2" in n for n in notes)       # the one thing a human must supply
    assert contract["format"] == {"type": "excel", "sheet": "Results"}


def test_drafted_contract_runs_once_completed(project):
    """Onboard -> complete TODO -> enable -> the new source flows with no code change."""
    st = load_settings(project)
    (project / "config/sources/partner_cro.yaml").unlink()
    contract, prof, notes = draft_contract(project / "data/raw/partner_cro_sugarbeet_2025.xlsx", "partner_new",
                                           st, crop="sugar_beet")
    contract.update({"enabled": True, "plot_area_m2": 10.8, "owner": "test"})
    path, _ = write_draft(contract, notes, prof, st)
    path.rename(project / "config/sources/partner_new.yaml")
    r = run(root=project, deliverables=False)
    assert "partner_new" in set(r["silver_observations"].source_system)
    assert r["gold_plot_traits"].location_code.eq("GB-NOR").sum() > 40


def test_profile_reports_types_and_missing_tokens():
    df = pd.DataFrame({"a": ["1", "2", "NA"], "b": ["x", "y", "z"], "c": ["2025-01-01", "2025-02-01", ""]})
    p = profile(df, {"na", ""}).set_index("column")
    assert p.at["a", "inferred_type"] == "integer" and p.at["a", "missing_tokens_seen"] == "NA"
    assert p.at["c", "inferred_type"] == "date" and p.at["b", "inferred_type"] == "text"


class FakeClient:
    """Stands in for anthropic.Anthropic(); records the request and returns a canned answer."""

    def __init__(self, mappings):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.mappings = mappings

    def _create(self, **kw):
        self.calls.append(kw)
        text = json.dumps({"mappings": self.mappings})
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


def test_ai_suggestions_fill_gaps_and_are_validated(project):
    st = load_settings(project)
    fake = FakeClient([
        {"column": "PLT", "maps_to": "field:plot_id", "unit": "", "confidence": "high", "reason": "plot code"},
        {"column": "GENO", "maps_to": "field:germplasm", "unit": "", "confidence": "high", "reason": "genotype"},
        {"column": "RTYLD_KGPLT", "maps_to": "trait:SB_RY", "unit": "kg/plot", "confidence": "medium",
         "reason": "root yield kg per plot"},
        {"column": "OPERATOR", "maps_to": "trait:NOT_A_TRAIT", "unit": "", "confidence": "low", "reason": "x"},
    ])
    contract, _, notes = draft_contract(project / "data/incoming/station_export_einbeck_2026.csv", "stn", st,
                                        crop="sugar_beet", use_ai=True, client=fake)
    assert contract["fields"]["plot_id"] == "PLT" and contract["fields"]["germplasm"] == "GENO"
    assert contract["traits"]["RTYLD_KGPLT"] == {"trait_id": "SB_RY", "unit": "kg/plot"}
    assert "OPERATOR" not in contract["traits"]                     # invalid target dropped
    assert sum("AI suggestion - verify" in n for n in notes) == 3
    req = fake.calls[0]
    assert req["model"] == "claude-opus-5-5"
    enum = req["output_config"]["format"]["schema"]["properties"]["mappings"]["items"]["properties"]["maps_to"]["enum"]
    assert "trait:SB_RY" in enum and "trait:ZM_GY" not in enum      # restricted to the crop


def test_ai_is_skipped_cleanly_when_model_refuses(project):
    st = load_settings(project)
    fake = FakeClient([])
    fake.beta.messages.create = lambda **kw: SimpleNamespace(stop_reason="refusal", content=[])
    contract, _, notes = draft_contract(project / "data/incoming/station_export_einbeck_2026.csv", "stn", st,
                                        crop="sugar_beet", use_ai=True, client=fake)
    assert not any("AI suggestion" in n for n in notes)
