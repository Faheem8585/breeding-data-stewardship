"""Trial-level statistics breeders use to judge whether a trial can be trusted.

For every trial x trait (continuous traits, trusted observations only) a one-way
ANOVA with entries as groups gives:

* residual CV %  = sqrt(MS_error) / mean * 100      - trial precision
* repeatability  = s2_g / (s2_g + s2_e / r)         - broad-sense heritability on an
                   entry-mean basis, with s2_g = (MS_entry - MS_error) / r

A trial whose CV exceeds the threshold in pipeline.yaml is flagged; a production
system would use a mixed model with the real field design, but the output contract
(one row per trial x trait with precision metrics) would stay the same.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def one_way_anova(df: pd.DataFrame, group: str = "germplasm_id", value: str = "value") -> dict:
    d = df[[group, value]].dropna()
    k, n = d[group].nunique(), len(d)
    if k < 2 or n <= k:
        return {}
    grand = d[value].mean()
    grp = d.groupby(group)[value]
    ss_entry = (grp.count() * (grp.mean() - grand) ** 2).sum()
    ss_error = ((d[value] - grp.transform("mean")) ** 2).sum()
    ms_entry, ms_error = ss_entry / (k - 1), ss_error / (n - k)
    r = n / k                                   # mean replication (handles missing plots)
    s2g = max((ms_entry - ms_error) / r, 0.0)
    h2 = s2g / (s2g + ms_error / r) if (s2g + ms_error / r) > 0 else np.nan
    return {"n_entries": k, "n_obs": n, "mean": grand, "ms_entry": ms_entry, "ms_error": ms_error,
            "cv_pct": 100 * np.sqrt(ms_error) / grand if grand else np.nan, "repeatability": h2,
            "mean_reps": r}


def trial_quality(silver: pd.DataFrame, traits: pd.DataFrame, stats_cfg: dict) -> pd.DataFrame:
    cont = traits.index[traits.scale_type.eq("continuous")]
    trusted = silver[~silver.is_quarantined & ~silver.is_duplicate_removed & silver.trait_id.isin(cont)
                     & silver.germplasm_id.notna() & silver.trial_id.notna()]
    thresholds = stats_cfg.get("cv_warning_pct", {})
    min_reps = stats_cfg.get("min_reps", 2)
    rows = []
    for (trial, trait), g in trusted.groupby(["trial_id", "trait_id"]):
        res = one_way_anova(g)
        if not res:
            continue
        limit = thresholds.get(trait, thresholds.get("default", 15))
        status = "ok"
        if res["mean_reps"] < min_reps:
            status = "too few reps"
        elif res["cv_pct"] > limit:
            status = "low precision"
        rows.append({"trial_id": trial, "trait_id": trait, "trait_name": traits.loc[trait, "trait_name"],
                     "location_code": g.location_code.mode().iat[0] if g.location_code.notna().any() else None,
                     "n_entries": res["n_entries"], "n_obs": res["n_obs"], "mean": round(res["mean"], 2),
                     "cv_pct": round(res["cv_pct"], 1), "cv_limit_pct": limit,
                     "repeatability": round(res["repeatability"], 2), "status": status})
    return pd.DataFrame(rows)
