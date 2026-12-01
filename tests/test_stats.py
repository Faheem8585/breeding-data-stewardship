import numpy as np
import pandas as pd
import pytest

from bds.stats import one_way_anova


def _sim(genetic_sd, error_sd, entries=30, reps=4, seed=1):
    rng = np.random.default_rng(seed)
    g = rng.normal(0, genetic_sd, entries)
    rows = [{"germplasm_id": f"G{e}", "value": 100 + g[e] + rng.normal(0, error_sd)}
            for e in range(entries) for _ in range(reps)]
    return pd.DataFrame(rows)


def test_repeatability_matches_theory():
    # s2g = 25, s2e = 25, r = 4 -> H2 = 25 / (25 + 25/4) = 0.8
    res = one_way_anova(_sim(5, 5, entries=200))
    assert res["repeatability"] == pytest.approx(0.8, abs=0.06)
    assert res["cv_pct"] == pytest.approx(5.0, abs=0.5)


def test_no_genetic_variance_gives_low_repeatability():
    assert one_way_anova(_sim(0, 5, entries=200))["repeatability"] < 0.2


def test_noisy_trial_is_flagged(results):
    tq = results["trial_quality"]
    flagged = tq[tq.status != "ok"]
    assert ("ZM2025-DE-REG", "ZM_GY") in set(zip(flagged.trial_id, flagged.trait_id, strict=True))
