"""Rule-based data-quality engine.

Rules are declared in config/dq_rules.json (id, dimension, severity, owner, action)
so that business users can read and discuss them without reading code. Each rule has
one check function here. The engine returns an issue log (one row per finding) and
a de-duplicated silver table with an `is_quarantined` flag that the gold layer honours.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RULES = json.loads((ROOT / "config" / "dq_rules.json").read_text())
RULE_INDEX = {r["rule_id"]: r for r in RULES}
SEASON_START, SEASON_END = pd.Timestamp("2025-03-01"), pd.Timestamp("2025-12-31")


def _issues(df: pd.DataFrame, rule_id: str, detail) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["obs_id", "record_key", "plot_id", "source_system", "rule_id", "detail"])
    out = df[["obs_id", "record_key", "plot_id", "source_system"]].copy()
    out["rule_id"] = rule_id
    out["detail"] = detail(df) if callable(detail) else detail
    return out


def check_completeness(s: pd.DataFrame) -> list[pd.DataFrame]:
    missing = s[s.value.isna() & s.trait_id.ne("UNKNOWN")]
    found = [_issues(missing, "DQ-C01", lambda d: "raw value '" + d.raw_value + "'")]
    harvested = set(s.loc[(s.trait_id == "SB_RY"), "plot_id"])
    with_lab = set(s.loc[(s.trait_id == "SB_SC"), "plot_id"])
    lacking = s[(s.trait_id == "SB_RY") & s.plot_id.isin(harvested - with_lab)]
    found.append(_issues(lacking, "DQ-C02", "no lab sugar result for plot"))
    return found


def check_validity(s: pd.DataFrame, traits: pd.DataFrame) -> list[pd.DataFrame]:
    lim = traits[["valid_min", "valid_max"]]
    j = s.join(lim, on="trait_id")
    out_of_range = j[j.value.notna() & ((j.value < j.valid_min) | (j.value > j.valid_max))]
    found = [_issues(out_of_range, "DQ-V01", lambda d: d.value.astype(str) + " " + d.unit
                     + " outside [" + d.valid_min.astype(str) + ", " + d.valid_max.astype(str) + "]")]
    bad_date = s[s.obs_date.isna() | (s.obs_date < SEASON_START) | (s.obs_date > SEASON_END)]
    found.append(_issues(bad_date, "DQ-V02", lambda d: "date '" + d.obs_date_raw + "'"))
    inferred = s[s["transform"].str.contains("unit inferred", na=False)]
    found.append(_issues(inferred, "DQ-V03", "sugar content delivered as fraction, converted to %"))
    return found


def check_uniqueness(s: pd.DataFrame) -> tuple[list[pd.DataFrame], pd.Series]:
    key = ["source_system", "plot_id", "trait_id"]
    dup_mask = s.duplicated(key, keep=False)
    dups = s[dup_mask]
    n_values = dups.groupby(key)["raw_value"].transform("nunique")
    conflicting = dups[n_values > 1]
    identical_extra = dups[(n_values == 1) & dups.duplicated(key, keep="first")]
    found = [
        _issues(identical_extra, "DQ-U01", "identical re-upload removed"),
        _issues(conflicting, "DQ-U02", "conflicting values for the same plot and trait"),
    ]
    drop = pd.Series(False, index=s.index)
    drop.loc[identical_extra.index] = True
    return found, drop


def check_references(s: pd.DataFrame) -> list[pd.DataFrame]:
    unresolved = s[s.germplasm_id.isna() & s.source_system.ne("lims")]
    found = [_issues(unresolved, "DQ-R01", lambda d: "'" + d.germplasm_raw.astype(str) + "'"
                     + d.germplasm_candidate.map(lambda c: f" (closest: {c}, not auto-merged)" if isinstance(c, str) else ""))]
    fuzzy = s[s.germplasm_match.eq("fuzzy")]
    found.append(_issues(fuzzy, "DQ-R02", lambda d: "'" + d.germplasm_raw + "' -> " + d.germplasm_candidate
                         + " (score " + d.match_score.astype(str) + ")"))
    orphan = s[(s.source_system == "lims") & s.trial_id.isna()]
    found.append(_issues(orphan, "DQ-R03", lambda d: "plot '" + d.plot_id + "' not in field book"))
    no_loc = s[s.location_code.isna() & s.trial_id.notna()]
    found.append(_issues(no_loc, "DQ-R04", lambda d: "location '" + d.location_raw.astype(str) + "'"))
    return found


def check_consistency(s: pd.DataFrame) -> list[pd.DataFrame]:
    resolved = s[s.germplasm_id.notna()]
    n = resolved.groupby("plot_id")["germplasm_id"].transform("nunique")
    return [_issues(resolved[n > 1], "DQ-K01", "plot has more than one germplasm")]


def run_quality(silver: pd.DataFrame, traits: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (silver with flags, issue log)."""
    s = silver.copy()
    uniq, drop = check_uniqueness(s)
    parts = uniq + check_completeness(s) + check_validity(s, traits) + check_references(s) + check_consistency(s)
    issues = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    meta = pd.DataFrame(RULES).set_index("rule_id")
    issues = issues.join(meta[["dimension", "severity", "owner", "action"]], on="rule_id")

    critical_obs = set(issues.loc[issues.severity == "critical", "obs_id"])
    s["is_duplicate_removed"] = drop
    s["is_quarantined"] = s.obs_id.isin(critical_obs)
    s["dq_rules_failed"] = s.obs_id.map(issues.groupby("obs_id")["rule_id"].agg(lambda x: ",".join(sorted(set(x)))))
    return s, issues


def scorecard(s: pd.DataFrame, issues: pd.DataFrame) -> pd.DataFrame:
    """Pass rate per rule = share of in-scope observations without a finding."""
    total = len(s)
    rows = []
    for r in RULES:
        failed = issues.loc[issues.rule_id == r["rule_id"], "obs_id"].nunique()
        rows.append({**{k: r[k] for k in ("rule_id", "dimension", "severity", "description", "owner")},
                     "records_checked": total, "records_failed": failed,
                     "pass_rate": round(100 * (1 - failed / total), 2)})
    return pd.DataFrame(rows)
