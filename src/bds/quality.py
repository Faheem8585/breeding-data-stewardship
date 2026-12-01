"""Rule-based data-quality engine.

Each rule is a small function registered under its rule id. Whether it runs, its
severity, owner and action come from config/dq_rules.yaml, so the business can tune
the rules without touching code. Output:

* an issue log - one row per (observation, rule) finding, with owner and action
* the silver table with `is_quarantined` / `is_duplicate_removed` flags
* a scorecard - pass rate per rule
"""
from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np
import pandas as pd

from bds.config import Settings

log = logging.getLogger(__name__)

ISSUE_COLUMNS = ["obs_id", "record_key", "plot_id", "trial_id", "source_system", "rule_id", "detail"]
RULES: dict[str, Callable] = {}


def rule(rule_id: str):
    def register(fn):
        RULES[rule_id] = fn
        return fn
    return register


def _issues(df: pd.DataFrame, rule_id: str, detail) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=ISSUE_COLUMNS)
    out = df[["obs_id", "record_key", "plot_id", "trial_id", "source_system"]].copy()
    out["rule_id"] = rule_id
    out["detail"] = detail(df) if callable(detail) else detail
    return out


def _s(x) -> pd.Series:
    return x.astype(str)


# --------------------------------------------------------------------------- rules
@rule("DQ-C01")
def missing_value(s, ctx):
    d = s[s.value.isna() & s.unit_status.isin(["ok", "converted", "inferred"])]
    return _issues(d, "DQ-C01", lambda d: "raw value '" + d.raw_value + "'")


@rule("DQ-C02")
def missing_lab_result(s, ctx):
    ry = s[(s.trait_id == "SB_RY") & s.trial_id.notna()]
    with_sc = set(s.loc[s.trait_id == "SB_SC", "plot_id"])
    d = ry[~ry.plot_id.isin(with_sc)]
    return _issues(d, "DQ-C02", "no sugar content result for plot")


@rule("DQ-V01")
def out_of_range(s, ctx):
    j = s.join(ctx["traits"][["valid_min", "valid_max"]], on="trait_id")
    d = j[j.value.notna() & ((j.value < j.valid_min) | (j.value > j.valid_max))]
    return _issues(d, "DQ-V01", lambda d: _s(d.value) + " " + _s(d.unit) + " outside ["
                   + _s(d.valid_min) + ", " + _s(d.valid_max) + "]")


@rule("DQ-V02")
def invalid_date(s, ctx):
    start, end = pd.Timestamp(ctx["season"]["start"]), pd.Timestamp(ctx["season"]["end"])
    d = s[s.obs_date.isna() | (s.obs_date < start) | (s.obs_date > end)]
    return _issues(d, "DQ-V02", lambda d: "date '" + d.obs_date_raw + "'")


@rule("DQ-V03")
def inferred_unit(s, ctx):
    d = s[s.unit_status == "inferred"]
    return _issues(d, "DQ-V03", lambda d: "raw " + d.raw_value + " read as fraction, converted to %")


@rule("DQ-V04")
def unit_not_convertible(s, ctx):
    d = s[s.unit_status == "not_convertible"]
    return _issues(d, "DQ-V04", lambda d: d["transform"])


@rule("DQ-T01")
def unmapped_trait(s, ctx):
    d = s[s.unit_status == "unknown_trait"]
    return _issues(d, "DQ-T01", lambda d: "label '" + d.trait_label + "' not in contract or ontology")


@rule("DQ-U01")
def identical_duplicate(s, ctx):
    return _issues(s[ctx["dup_identical"]], "DQ-U01", "identical re-upload removed")


@rule("DQ-U02")
def conflicting_duplicate(s, ctx):
    return _issues(s[ctx["dup_conflict"]], "DQ-U02", "conflicting values for the same plot and trait")


@rule("DQ-R01")
def unresolved_germplasm(s, ctx):
    d = s[s.germplasm_match.eq("unresolved")]
    return _issues(d, "DQ-R01", lambda d: "'" + d.germplasm_raw + "'" + d.germplasm_candidate.map(
        lambda c: f" (closest: {c}, not auto-merged)" if isinstance(c, str) else ""))


@rule("DQ-R02")
def fuzzy_germplasm(s, ctx):
    d = s[s.germplasm_match.eq("fuzzy")]
    return _issues(d, "DQ-R02", lambda d: "'" + d.germplasm_raw + "' -> " + _s(d.germplasm_candidate)
                   + " (score " + _s(d.match_score) + ")")


@rule("DQ-R03")
def orphan_lab_record(s, ctx):
    d = s[s.germplasm_match.eq("orphan")]
    return _issues(d, "DQ-R03", lambda d: "plot '" + d.plot_id + "' not found in any field source")


@rule("DQ-R04")
def unresolved_location(s, ctx):
    d = s[s.location_code.isna() & s.germplasm_match.ne("orphan")]
    return _issues(d, "DQ-R04", lambda d: "location '" + _s(d.location_raw) + "'")


@rule("DQ-K01")
def plot_germplasm_conflict(s, ctx):
    r = s[s.germplasm_id.notna()]
    n = r.groupby("plot_id")["germplasm_id"].transform("nunique")
    return _issues(r[n > 1], "DQ-K01", "plot has more than one germplasm")


@rule("DQ-A01")
def statistical_outlier(s, ctx):
    """Robust z-score (median / MAD) inside trial x trait, continuous traits only.
    Values already failing a critical rule are excluded so they don't distort the median."""
    cont = ctx["traits"].index[ctx["traits"].scale_type.eq("continuous")]
    base = s[s.trait_id.isin(cont) & s.value.notna() & ~s.obs_id.isin(ctx["critical_so_far"])
             & ~ctx["dup_identical"]]
    g = base.groupby(["trial_id", "trait_id"])["value"]
    med = g.transform("median")
    mad = g.transform(lambda v: (v - v.median()).abs().median())
    z = (base.value - med) / (1.4826 * mad.replace(0, np.nan))
    thr = ctx["stats"].get("outlier_robust_z", 3.5)
    d = base[z.abs() > thr].assign(z=z[z.abs() > thr], med=med[z.abs() > thr])
    return _issues(d, "DQ-A01", lambda d: _s(d.value) + " " + d.unit + " vs trial median "
                   + d.med.round(1).astype(str) + " (robust z " + d.z.round(1).astype(str) + ")")


# --------------------------------------------------------------------------- engine
def _duplicates(s: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    key = ["source_system", "plot_id", "trait_id"]
    dups = s.duplicated(key, keep=False)
    n_values = s[dups].groupby(key)["raw_value"].transform("nunique")
    conflict = pd.Series(False, index=s.index)
    conflict.loc[n_values[n_values > 1].index] = True
    identical = dups & ~conflict & s.duplicated(key, keep="first")
    return identical, conflict


def run_quality(silver: pd.DataFrame, settings: Settings, traits: pd.DataFrame,
                schema_errors: list[dict] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    s = silver.copy()
    enabled = settings.enabled_rules
    identical, conflict = _duplicates(s)
    ctx = {"traits": traits, "season": settings.season, "stats": settings.stats,
           "dup_identical": identical, "dup_conflict": conflict, "critical_so_far": set()}

    parts = []
    # statistical rules run last, after critical findings are known
    order = [r for r in RULES if r != "DQ-A01"] + ["DQ-A01"]
    for rid in order:
        if rid not in enabled:
            continue
        found = RULES[rid](s, ctx)
        if not found.empty:
            parts.append(found)
            if enabled[rid]["severity"] == "critical":
                ctx["critical_so_far"] |= set(found.obs_id)
    for err in schema_errors or []:
        if "DQ-S00" in enabled:
            parts.append(pd.DataFrame([{"obs_id": None, "record_key": err["file"], "plot_id": None, "trial_id": None,
                                        "source_system": err["source_system"], "rule_id": "DQ-S00",
                                        "detail": err["error"]}]))
    issues = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=ISSUE_COLUMNS)
    meta = pd.DataFrame(settings.rules).set_index("rule_id")[["dimension", "severity", "owner", "action"]]
    issues = issues.join(meta, on="rule_id")

    critical = set(issues.loc[issues.severity.eq("critical") & issues.obs_id.notna(), "obs_id"])
    s["is_duplicate_removed"] = identical.values
    s["is_quarantined"] = s.obs_id.isin(critical)
    failed = issues.dropna(subset=["obs_id"]).groupby("obs_id")["rule_id"].agg(lambda x: ",".join(sorted(set(x))))
    s["dq_rules_failed"] = s.obs_id.map(failed)
    log.info("quality: %d findings, %d quarantined, %d duplicates removed",
             len(issues), int(s.is_quarantined.sum()), int(identical.sum()))
    return s, issues


def scorecard(s: pd.DataFrame, issues: pd.DataFrame, settings: Settings) -> pd.DataFrame:
    total = max(len(s), 1)
    rows = []
    for r in settings.rules:
        hits = issues[issues.rule_id == r["rule_id"]]
        failed = hits.obs_id.nunique() if r["rule_id"] != "DQ-S00" else len(hits)
        rows.append({"rule_id": r["rule_id"], "dimension": r["dimension"], "severity": r["severity"],
                     "enabled": r.get("enabled", True), "description": r["description"], "owner": r["owner"],
                     "records_failed": int(failed),
                     "pass_rate": round(100 * (1 - failed / total), 2) if r["rule_id"] != "DQ-S00" else None})
    return pd.DataFrame(rows)
