"""Bronze -> silver: map every source onto one observation model, driven by its contract.

Grain of silver: one source record x trait. Each row keeps the raw value, raw unit,
raw names and a plain-language `transform` note, so any number in a report can be
traced back to a cell in a delivered file. Nothing is dropped here; questionable rows
are flagged and the quality layer decides what reaches gold.
"""
from __future__ import annotations

import difflib
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pandas as pd

from bds.config import Settings, SourceContract

log = logging.getLogger(__name__)

SILVER_COLUMNS = [
    "obs_id", "record_key", "source_system", "contract_version", "source_row", "trial_id", "plot_id", "crop",
    "location_raw", "location_code", "germplasm_raw", "germplasm_id", "germplasm_match", "germplasm_candidate",
    "match_score", "rep", "obs_date_raw", "obs_date", "trait_label", "trait_id", "raw_value", "raw_unit",
    "value", "unit", "unit_status", "transform",
]


def fold(text: str) -> str:
    """Case-, accent- and punctuation-insensitive key: 'Poznań' == 'POZNAN' == 'poznan'."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def normalise_code(name: str) -> str:
    """'kws_sb 1002 ' -> 'KWS-SB-1002';  'SB1002' -> 'KWS-SB-1002'."""
    s = re.sub(r"[\s_]+", "-", str(name).strip().upper())
    s = re.sub(r"-+", "-", s).strip("-")
    m = re.fullmatch(r"(SB|ZM)-?(\d{4})", s)
    if m:
        s = f"KWS-{m.group(1)}-{m.group(2)}"
    return s


# --------------------------------------------------------------------------- master data
@dataclass
class Resolution:
    germplasm_id: str | None
    method: str              # exact | synonym | normalised | fuzzy | unresolved
    candidate: str | None = None
    score: float | None = None


@dataclass
class MasterData:
    germplasm: pd.DataFrame
    locations: pd.DataFrame
    traits: pd.DataFrame                       # indexed by trait_id
    fuzzy_cutoff: float = 0.9
    same_length_only: bool = True
    _by_name: dict = field(default_factory=dict)
    _by_synonym: dict = field(default_factory=dict)
    _loc_alias: dict = field(default_factory=dict)

    @classmethod
    def load(cls, folder: Path, matching: dict | None = None) -> MasterData:
        matching = matching or {}
        md = cls(
            germplasm=pd.read_csv(folder / "germplasm_master.csv", dtype={"synonyms": str}).fillna({"synonyms": ""}),
            locations=pd.read_csv(folder / "locations_master.csv").fillna({"aliases": ""}),
            traits=pd.read_csv(folder / "trait_ontology.csv").set_index("trait_id"),
            fuzzy_cutoff=matching.get("fuzzy_cutoff", 0.9),
            same_length_only=matching.get("auto_accept_same_length_only", True),
        )
        for r in md.germplasm.itertuples():
            md._by_name[(r.crop, r.accepted_name)] = r.germplasm_id
            for syn in filter(None, str(r.synonyms).split("|")):
                md._by_synonym[(r.crop, syn.strip())] = r.germplasm_id
        for r in md.locations.itertuples():
            for alias in [r.location_name, r.location_code, *filter(None, str(r.aliases).split("|"))]:
                md._loc_alias[fold(alias)] = r.location_code
        return md

    def resolve_germplasm(self, raw: str, crop: str) -> Resolution:
        return self._resolve(str(raw), crop)

    @cache  # noqa: B019 - master data is immutable for the object's life
    def _resolve(self, name: str, crop: str) -> Resolution:
        if (crop, name) in self._by_name:
            return Resolution(self._by_name[(crop, name)], "exact")
        if (crop, name.strip()) in self._by_synonym:
            return Resolution(self._by_synonym[(crop, name.strip())], "synonym")
        norm = normalise_code(name)
        if (crop, norm) in self._by_name:
            return Resolution(self._by_name[(crop, norm)], "normalised")
        if (crop, norm) in self._by_synonym:
            return Resolution(self._by_synonym[(crop, norm)], "synonym")
        # Fuzzy matching only *suggests*. A suggestion is auto-accepted only when the code
        # has the same length (one mistyped character). 'KWS-ZM-2009X' may be a new line
        # and must never be merged into KWS-ZM-2009 without a curator's decision.
        pool = [n for (c, n) in self._by_name if c == crop]
        best = difflib.get_close_matches(norm, pool, n=2, cutoff=self.fuzzy_cutoff)
        if best:
            score = difflib.SequenceMatcher(None, norm, best[0]).ratio()
            runner_up = difflib.SequenceMatcher(None, norm, best[1]).ratio() if len(best) > 1 else 0
            unique = score - runner_up > 0.05
            if unique and (len(norm) == len(best[0]) or not self.same_length_only):
                return Resolution(self._by_name[(crop, best[0])], "fuzzy", best[0], round(score, 3))
            return Resolution(None, "unresolved", best[0], round(score, 3))
        return Resolution(None, "unresolved")

    def resolve_location(self, raw: str) -> str | None:
        return self._loc_alias.get(fold(raw))

    def __hash__(self) -> int:  # needed for lru_cache on a method
        return id(self)


# --------------------------------------------------------------------------- units & values
class UnitConverter:
    def __init__(self, settings: Settings):
        self.aliases = settings.unit_aliases
        self.table = {(c["from"], c["to"]): c for c in settings.conversions}

    def canonical(self, unit: str | None) -> str | None:
        if unit is None:
            return None
        unit = str(unit).strip()
        return self.aliases.get(unit, unit)

    def convert(self, value: float | None, raw_unit: str, std_unit: str,
                plot_area_m2: float | None) -> tuple[float | None, str, str]:
        """Return (converted value, status, note). status: ok | converted | not_convertible."""
        if raw_unit == std_unit:
            return value, "ok", ""
        rule = self.table.get((raw_unit, std_unit))
        if rule is None:
            return None, "not_convertible", f"no conversion {raw_unit}->{std_unit}"
        if rule.get("per_plot_area"):
            if not plot_area_m2:
                return None, "not_convertible", f"{raw_unit}->{std_unit} needs plot_area_m2 in the contract"
            factor = 10.0 / plot_area_m2
        else:
            factor = float(rule["factor"])
        out = None if value is None else round(value * factor, 4)
        return out, "converted", f"{raw_unit}->{std_unit} x{factor:.4g}"


def parse_value(raw, missing_tokens: set[str]) -> float | None:
    s = str(raw).strip()
    if s.lower() in missing_tokens:
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def parse_date(raw, formats: list[str]) -> pd.Timestamp | None:
    s = str(raw).strip()
    for fmt in formats:
        try:
            return pd.to_datetime(s, format=fmt)
        except (ValueError, TypeError):
            continue
    return None


# --------------------------------------------------------------------------- standardiser
class Standardiser:
    def __init__(self, settings: Settings, md: MasterData):
        self.s = settings
        self.md = md
        self.units = UnitConverter(settings)
        self.missing = settings.missing_tokens

    def _base(self, c: SourceContract, r: dict, plots: pd.DataFrame | None) -> dict:
        f = c.fields
        plot_id = str(r.get(f["plot_id"], "")).strip()
        base = {
            "source_system": c.source_system, "contract_version": c.version, "source_row": int(r["_source_row"]),
            "plot_id": plot_id, "crop": c.crop, "obs_date_raw": str(r.get(f.get("date"), "")),
        }
        if c.inherit_from_plot:
            p = plots.loc[plot_id] if plots is not None and plot_id in plots.index else None
            base.update({
                "trial_id": None if p is None else p.trial_id,
                "location_raw": "" if p is None else p.location_code,
                "location_code": None if p is None else p.location_code,
                "germplasm_raw": "" if p is None else p.germplasm_raw,
                "germplasm_id": None if p is None else p.germplasm_id,
                "germplasm_match": "orphan" if p is None else "inherited",
                "germplasm_candidate": None, "match_score": None,
                "rep": 0 if p is None else int(p.rep),
            })
        else:
            loc_raw = str(r.get(f.get("location"), ""))
            loc = self.md.resolve_location(loc_raw)
            germ_raw = str(r.get(f.get("germplasm"), ""))
            res = self.md.resolve_germplasm(germ_raw, c.crop)
            if f.get("trial_id"):
                trial = str(r.get(f["trial_id"]))
            elif c.trial_id_template:
                trial = c.trial_id_template.format(season=self.s.season["year"], location_code=loc or "UNKNOWN")
            else:
                trial = f"{c.crop.upper()}-{self.s.season['year']}-{loc or 'UNKNOWN'}"
            rep_raw = parse_value(r.get(f.get("rep"), ""), self.missing)
            base.update({
                "trial_id": trial, "location_raw": loc_raw, "location_code": loc,
                "germplasm_raw": germ_raw, "germplasm_id": res.germplasm_id, "germplasm_match": res.method,
                "germplasm_candidate": res.candidate, "match_score": res.score,
                "rep": int(rep_raw) if rep_raw is not None else 0,
            })
        base["obs_date"] = parse_date(base["obs_date_raw"], c.date_formats)
        return base

    def _observation(self, c: SourceContract, base: dict, label: str, spec_trait: str | None,
                     raw_value, raw_unit: str | None, infer_fraction: bool, record_key: str) -> dict:
        obs = {**base, "record_key": record_key, "trait_label": label, "raw_value": str(raw_value)}
        notes = [] if c.layout == "long" else ["wide->long"]
        if spec_trait is None or spec_trait not in self.md.traits.index:
            obs.update({"trait_id": f"UNMAPPED:{label}", "raw_unit": raw_unit or "", "value": None,
                        "unit": None, "unit_status": "unknown_trait", "transform": "trait label not mapped"})
            return obs
        std_unit = self.md.traits.loc[spec_trait, "standard_unit"]
        unit = self.units.canonical(raw_unit) or std_unit
        value = parse_value(raw_value, self.missing)
        if infer_fraction and value is not None and value <= 1:
            unit, notes = "fraction", notes + ["unit inferred: value <= 1 read as fraction"]
        converted, status, note = self.units.convert(value, unit, std_unit, c.plot_area_m2)
        if notes and "unit inferred" in notes[-1]:
            status = "inferred"
        obs.update({"trait_id": spec_trait, "raw_unit": unit, "value": converted, "unit": std_unit,
                    "unit_status": status, "transform": "; ".join(n for n in [note, *notes] if n)})
        return obs

    def standardise(self, c: SourceContract, df: pd.DataFrame, plots: pd.DataFrame | None) -> list[dict]:
        out = []
        key_col = c.fields.get("record_key")
        for r in df.to_dict("records"):
            base = self._base(c, r, plots)
            if c.layout == "long":
                lg = c.long
                label = str(r[lg["trait_column"]]).strip()
                unit = r.get(lg["unit_column"]) if lg.get("unit_column") else None
                key = str(r[key_col]) if key_col else f"{base['plot_id']}|{label}"
                out.append(self._observation(c, base, label, lg["traits"].get(label), r[lg["value_column"]],
                                             unit, False, key))
            else:
                for col, spec in c.traits.items():
                    if key_col:
                        key = str(r[key_col]) if len(c.traits) == 1 else f"{r[key_col]}|{col}"
                    else:
                        key = f"{base['plot_id']}|{col}"
                    out.append(self._observation(c, base, col, spec.trait_id, r[col], spec.unit,
                                                 spec.infer_fraction, key))
        return out


def plot_dimension(silver_field: pd.DataFrame) -> pd.DataFrame:
    """One row per plot from field sources (first record wins); used by lab sources."""
    cols = ["plot_id", "trial_id", "location_code", "germplasm_raw", "germplasm_id", "rep", "crop"]
    return (silver_field.sort_values(["source_system", "source_row"])
            .drop_duplicates("plot_id")[cols].set_index("plot_id"))


def build_silver(bronze: dict[str, pd.DataFrame], settings: Settings, md: MasterData) -> pd.DataFrame:
    std = Standardiser(settings, md)
    contracts = {c.source_system: c for c in settings.sources if c.source_system in bronze}
    rows: list[dict] = []
    for name, c in contracts.items():
        if not c.inherit_from_plot:
            rows += std.standardise(c, bronze[name], None)
    field_obs = pd.DataFrame(rows)
    plots = plot_dimension(field_obs) if not field_obs.empty else None
    for name, c in contracts.items():
        if c.inherit_from_plot:
            rows += std.standardise(c, bronze[name], plots)
    silver = pd.DataFrame(rows)
    if silver.empty:
        return pd.DataFrame(columns=SILVER_COLUMNS)
    silver.insert(0, "obs_id", range(1, len(silver) + 1))
    silver["obs_date"] = pd.to_datetime(silver["obs_date"])
    log.info("silver: %d observations from %d sources", len(silver), len(contracts))
    return silver[SILVER_COLUMNS]
