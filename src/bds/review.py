"""Steward review loop: from findings to corrected master data, with an audit trail.

1. `bds review export` writes one line per distinct naming problem (not per
   observation) to output/steward_review_queue.csv, with a suggested fix.
2. The curator fills the `decision` column (and `target` where needed):

   germplasm  accept    - the raw spelling is a synonym of the suggested entry
              map       - the raw spelling is a synonym of `target` (an accepted name)
              register  - create a new germplasm entry (accepted name = target or the
                          normalised raw name), status 'provisional'
              reject    - leave it quarantined (e.g. the site must correct the record)
   location   alias     - the raw text is an alias of location code `target`

3. `bds review apply <file>` validates every decision, updates the master CSVs and
   appends each change to config/master_data/changelog.csv. The next run resolves
   those names automatically, so the queue shrinks season after season.
"""
from __future__ import annotations

import getpass
import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from bds.standardize import normalise_code

log = logging.getLogger(__name__)

QUEUE_COLUMNS = ["item_id", "kind", "crop", "raw_value", "suggestion", "rule_id", "severity", "n_observations",
                 "source_systems", "example_record", "decision", "target", "comment"]
VALID = {"germplasm": {"accept", "map", "register", "reject"}, "location": {"alias", "reject"}}


def build_queue(silver: pd.DataFrame, issues: pd.DataFrame) -> pd.DataFrame:
    rows = []
    g = issues[issues.rule_id.isin(["DQ-R01", "DQ-R02"])].merge(
        silver[["obs_id", "crop", "germplasm_raw", "germplasm_candidate"]], on="obs_id")
    for (crop, raw, rid), grp in g.groupby(["crop", "germplasm_raw", "rule_id"], dropna=False):
        rows.append({"kind": "germplasm", "crop": crop, "raw_value": raw,
                     "suggestion": grp.germplasm_candidate.dropna().iloc[0] if grp.germplasm_candidate.notna().any()
                     else "", "rule_id": rid, "severity": grp.severity.iloc[0], "n_observations": len(grp),
                     "source_systems": ",".join(sorted(grp.source_system.unique())),
                     "example_record": grp.record_key.iloc[0]})
    loc = issues[issues.rule_id.eq("DQ-R04")].merge(silver[["obs_id", "crop", "location_raw"]], on="obs_id")
    for (crop, raw), grp in loc.groupby(["crop", "location_raw"]):
        rows.append({"kind": "location", "crop": crop, "raw_value": raw, "suggestion": "", "rule_id": "DQ-R04",
                     "severity": grp.severity.iloc[0], "n_observations": len(grp),
                     "source_systems": ",".join(sorted(grp.source_system.unique())),
                     "example_record": grp.record_key.iloc[0]})
    q = pd.DataFrame(rows, columns=[c for c in QUEUE_COLUMNS if c not in ("item_id", "decision", "target",
                                                                          "comment")])
    q = q.sort_values(["severity", "n_observations"], ascending=[True, False]).reset_index(drop=True)
    q.insert(0, "item_id", [f"RV{i + 1:03d}" for i in range(len(q))])
    q["decision"], q["target"], q["comment"] = "", "", ""
    return q


class DecisionError(ValueError):
    pass


def apply_decisions(decisions: pd.DataFrame, master_dir: Path, user: str | None = None) -> pd.DataFrame:
    """Validate all decisions first, then apply them together (all or nothing)."""
    user = user or getpass.getuser()
    germ = pd.read_csv(master_dir / "germplasm_master.csv", dtype=str).fillna("")
    locs = pd.read_csv(master_dir / "locations_master.csv", dtype=str).fillna("")
    todo = decisions.fillna("").astype(str)
    todo = todo[todo.decision.str.strip() != ""]
    errors, changes = [], []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for r in todo.itertuples():
        d = r.decision.strip().lower()
        if d not in VALID.get(r.kind, set()):
            errors.append(f"{r.item_id}: decision '{d}' not allowed for {r.kind} (use {sorted(VALID[r.kind])})")
            continue
        if d == "reject":
            changes.append((r, "reject", "", "left quarantined"))
            continue
        if r.kind == "germplasm":
            crop_rows = germ[germ.crop == r.crop]
            if d in ("accept", "map"):
                target = r.suggestion if d == "accept" else r.target.strip()
                hit = crop_rows.index[crop_rows.accepted_name == target]
                if len(hit) != 1:
                    errors.append(f"{r.item_id}: '{target}' is not an accepted {r.crop} name")
                    continue
                i = hit[0]
                syns = [x for x in germ.at[i, "synonyms"].split("|") if x]
                if r.raw_value.strip() not in syns:
                    germ.at[i, "synonyms"] = "|".join(syns + [r.raw_value.strip()])
                changes.append((r, d, germ.at[i, "germplasm_id"], f"synonym '{r.raw_value.strip()}' added"))
            else:  # register
                name = r.target.strip() or normalise_code(r.raw_value)
                if (germ.accepted_name == name).any():
                    errors.append(f"{r.item_id}: '{name}' already exists; use map instead")
                    continue
                prefix = "GSB" if r.crop == "sugar_beet" else "GZM" if r.crop == "maize" else "G" + r.crop[:2].upper()
                n = germ.germplasm_id.str.extract(rf"^{prefix}(\d+)$")[0].dropna().astype(int)
                new_id = f"{prefix}{(n.max() if len(n) else 0) + 1:03d}"
                program = germ.loc[germ.crop == r.crop, "breeding_program"].mode()
                germ = pd.concat([germ, pd.DataFrame([{
                    "germplasm_id": new_id, "accepted_name": name, "crop": r.crop, "entry_type": "candidate",
                    "breeding_program": program.iat[0] if len(program) else "", "status": "provisional",
                    "synonyms": r.raw_value.strip() if r.raw_value.strip() != name else ""}])], ignore_index=True)
                changes.append((r, d, new_id, f"registered '{name}' (provisional)"))
        else:  # location alias
            hit = locs.index[locs.location_code == r.target.strip()]
            if len(hit) != 1:
                errors.append(f"{r.item_id}: location code '{r.target}' not in location master")
                continue
            i = hit[0]
            aliases = [x for x in locs.at[i, "aliases"].split("|") if x]
            if r.raw_value not in aliases:
                locs.at[i, "aliases"] = "|".join(aliases + [r.raw_value])
            changes.append((r, d, r.target.strip(), f"alias '{r.raw_value}' added"))

    if errors:
        raise DecisionError("No changes applied:\n  " + "\n  ".join(errors))

    germ.to_csv(master_dir / "germplasm_master.csv", index=False)
    locs.to_csv(master_dir / "locations_master.csv", index=False)
    log_rows = pd.DataFrame([{"changed_at": now, "changed_by": user, "item_id": r.item_id, "kind": r.kind,
                              "raw_value": r.raw_value, "decision": d, "master_id": mid, "change": text,
                              "comment": r.comment} for r, d, mid, text in changes])
    path = master_dir / "changelog.csv"
    log_rows.to_csv(path, mode="a", header=not path.exists(), index=False)
    log.info("review: applied %d decisions", len(changes))
    return log_rows
