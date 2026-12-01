import pytest
import yaml

from bds.config import ConfigError, load_settings


def test_repository_config_loads():
    st = load_settings()
    assert {s.source_system for s in st.sources} == {"fieldbook", "lims", "legacy_maize", "partner_cro"}
    assert len(st.fingerprint()) == 12


@pytest.mark.parametrize("patch,message", [
    ({"layout": "diagonal"}, "layout must be"),
    ({"fields": {"plot_id": "PLOT", "variety": "X"}}, "unknown canonical field"),
    ({"fields": {"location": "LOC"}}, "fields.plot_id is required"),
])
def test_invalid_contract_is_rejected_with_a_clear_message(project, patch, message):
    path = project / "config/sources/legacy_maize.yaml"
    data = yaml.safe_load(path.read_text())
    data.update(patch)
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match=message):
        load_settings(project)


def test_invalid_rule_severity_is_rejected(project):
    path = project / "config/dq_rules.yaml"
    rules = yaml.safe_load(path.read_text())
    rules[0]["severity"] = "urgent"
    path.write_text(yaml.safe_dump(rules))
    with pytest.raises(ConfigError, match="severity"):
        load_settings(project)


def test_disabled_source_is_skipped(project):
    path = project / "config/sources/partner_cro.yaml"
    data = yaml.safe_load(path.read_text())
    data["enabled"] = False
    path.write_text(yaml.safe_dump(data))
    assert "partner_cro" not in {s.source_system for s in load_settings(project).sources}
