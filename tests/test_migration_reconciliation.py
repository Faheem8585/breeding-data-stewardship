"""Reconciliation checks of the kind run before signing off a data migration:
nothing lost, nothing invented, units converted correctly, values traceable."""
import pandas as pd

from bds.ingest import load_bronze


def test_row_counts_reconcile(results):
    bronze = load_bronze()
    s = results["silver_observations"]
    expected = len(bronze["fieldbook"]) + len(bronze["lims"]) + 4 * len(bronze["legacy_maize"])
    assert len(s) == expected                                    # no rows lost in silver
    by_src = s.groupby("source_system").size()
    assert by_src["legacy_maize"] == 4 * len(bronze["legacy_maize"])   # 4 trait columns -> long


def test_every_silver_row_traces_to_a_source_row(results):
    s = results["silver_observations"]
    assert s.source_row.notna().all() and (s.source_row >= 2).all()


def test_units_are_standardised(results):
    s = results["silver_observations"].dropna(subset=["value"])
    md = pd.read_csv("config/master_data/trait_ontology.csv").set_index("trait_id")
    assert (s.unit == s.trait_id.map(md.standard_unit)).all()
    dt = s[(s.raw_unit == "dt/ha") & s.value.notna()]
    assert ((dt.raw_value.astype(float) * 0.1 - dt.value).abs() < 1e-6).all()


def test_plot_totals_match_design(results):
    gold = results["gold_plot_traits"]
    # 18 sugar beet entries x 4 locations x 3 reps, 15 maize entries x 3 x 3
    assert gold[gold.crop == "sugar_beet"].plot_id.nunique() <= 216
    assert gold[gold.crop == "maize"].plot_id.nunique() <= 135
    assert gold.plot_id.is_unique


def test_derived_white_sugar_yield(results):
    g = results["gold_plot_traits"].dropna(subset=["white_sugar_yield_t_ha"])
    calc = (g.root_yield_t_ha * g.sugar_content_pct / 100).round(2)
    assert ((calc - g.white_sugar_yield_t_ha).abs() < 0.011).all()
