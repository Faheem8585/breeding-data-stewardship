"""Reconciliation checks of the kind run before signing off a data migration:
nothing lost, nothing invented, units converted correctly, every value traceable."""
import pandas as pd
import pytest

from bds.config import load_settings
from bds.ingest import load_bronze


def test_row_counts_reconcile_per_source(results):
    st = results["settings"]
    bronze = load_bronze(st).bronze
    by_src = results["silver_observations"].groupby("source_system").size()
    for c in st.sources:
        n_traits = 1 if c.layout == "long" else len(c.traits)
        assert by_src[c.source_system] == len(bronze[c.source_system]) * n_traits, c.source_system


def test_every_silver_row_traces_to_a_source_row(results):
    s = results["silver_observations"]
    assert s.source_row.notna().all() and (s.source_row >= 2).all()
    assert s.contract_version.notna().all()


def test_units_are_standardised(results):
    s = results["silver_observations"].dropna(subset=["value"])
    md = results["master"]
    assert (s.unit == s.trait_id.map(md.traits.standard_unit)).all()


@pytest.mark.parametrize("raw_unit,factor", [("dt/ha", 0.1), ("m", 100.0), ("kg/plot", 10 / 10.8)])
def test_conversions_recompute_from_raw(results, raw_unit, factor):
    s = results["silver_observations"]
    x = s[(s.raw_unit == raw_unit) & s.value.notna()]
    assert len(x) > 0
    assert ((x.raw_value.astype(float) * factor - x.value).abs() < 1e-3).all()


def test_partner_excel_source_lands_in_gold(results):
    gold = results["gold_plot_traits"]
    nor = gold[gold.location_code == "GB-NOR"]
    assert len(nor) > 40 and nor.white_sugar_yield_t_ha.notna().mean() > 0.9


def test_gold_has_one_row_per_plot(results):
    assert results["gold_plot_traits"].plot_id.is_unique


def test_derived_white_sugar_yield(results):
    g = results["gold_plot_traits"].dropna(subset=["white_sugar_yield_t_ha"])
    calc = (g.root_yield_t_ha * g.sugar_content_pct / 100).round(2)
    assert ((calc - g.white_sugar_yield_t_ha).abs() < 0.011).all()


def test_checks_average_100_percent(results):
    p = results["gold_entry_performance"]
    checks = p[(p.entry_type == "check") & (p.crop == "sugar_beet")]
    assert checks.wsy_pct_of_checks.mean() == pytest.approx(100, abs=0.5)


def test_run_is_reproducible(project):
    from bds.pipeline import run
    a = run(root=project, deliverables=False)["gold_entry_performance"]
    b = run(root=project, deliverables=False)["gold_entry_performance"]
    pd.testing.assert_frame_equal(a, b)
    assert load_settings(project).fingerprint() == load_settings(project).fingerprint()
