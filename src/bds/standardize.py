"""Bronze -> silver: harmonise three source systems into one observation model.

Every transformation is recorded on the row (`transform`, `germplasm_match`) so a
steward or a breeder can see *why* a value looks the way it does. Nothing is
silently dropped here: questionable rows are kept and flagged, and the quality
layer decides what reaches the gold layer.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MASTER = ROOT / "config" / "master_data"

MISSING_TOKENS = {"", "na", "n/a", "-", ".", "nan", "none", "999", "-999"}
DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y")

# Source-specific vocabulary. This is the part a steward maintains with each source
# owner; it is the documented contract between the system and the data platform.
FIELDBOOK_TRAITS = {"Rübenertrag": "SB_RY", "Bestand": "SB_PC", "Schosser": "SB_BO", "Cercospora": "SB_CLS"}
MAIZE_COLUMNS = {  # column -> (trait_id, raw unit)
    "YIELD_DT_HA": ("ZM_GY", "dt/ha"), "MOIST": ("ZM_GM", "%"),
    "PH_M": ("ZM_PH", "m"), "LODGING": ("ZM_LO", "%"),
}
UNIT_CONVERSIONS = {  # (raw unit, standard unit) -> factor
    ("dt/ha", "t/ha"): 0.1, ("m", "cm"): 100.0, ("t/ha", "t/ha"): 1.0, ("%", "%"): 1.0,
    ("cm", "cm"): 1.0, ("Pfl./Parzelle", "plants/plot"): 1.0, ("1-9", "score 1-9"): 1.0,
    ("fraction", "%"): 100.0,
}


def _fold(text: str) -> str:
    """Case-, accent- and punctuation-insensitive key."""
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", text.lower())


def normalise_code(name: str) -> str:
    """'kws_sb 1002 ' -> 'KWS-SB-1002';  'SB1002' -> 'KWS-SB-1002'."""
    s = re.sub(r"[\s_]+", "-", str(name).strip().upper())
    s = re.sub(r"-+", "-", s)
    m = re.fullmatch(r"(SB|ZM)-?(\d{4})", s)
    if m:
        s = f"KWS-{m.group(1)}-{m.group(2)}"
    return s


@dataclass
class Resolution:
    germplasm_id: str | None
    method: str            # exact | synonym | normalised | fuzzy | unresolved
    candidate: str | None = None
    score: float | None = None


@dataclass
class MasterData:
    germplasm: pd.DataFrame
    locations: pd.DataFrame
    traits: pd.DataFrame
    _by_name: dict = field(default_factory=dict)
    _by_synonym: dict = field(default_factory=dict)
    _loc_alias: dict = field(default_factory=dict)

    @classmethod
    def load(cls, folder: Path = MASTER) -> "MasterData":
        md = cls(
            germplasm=pd.read_csv(folder / "germplasm_master.csv"),
            locations=pd.read_csv(folder / "locations_master.csv"),
            traits=pd.read_csv(folder / "trait_ontology.csv").set_index("trait_id"),
        )
        for r in md.germplasm.itertuples():
            md._by_name[(r.crop, r.accepted_name)] = r.germplasm_id
            for syn in str(r.synonyms).split("|"):
                md._by_synonym[(r.crop, syn)] = r.germplasm_id
        for r in md.locations.itertuples():
            for alias in [r.location_name, r.location_code, *str(r.aliases).split("|")]:
                md._loc_alias[_fold(alias)] = r.location_code
        return md

    # -- germplasm ---------------------------------------------------------------------
    def resolve_germplasm(self, raw: str, crop: str, fuzzy_cutoff: float = 0.9) -> Resolution:
        name = str(raw)
        if (crop, name) in self._by_name:
            return Resolution(self._by_name[(crop, name)], "exact")
        if (crop, name.strip()) in self._by_synonym:
            return Resolution(self._by_synonym[(crop, name.strip())], "synonym")
        norm = normalise_code(name)
        if (crop, norm) in self._by_name:
            return Resolution(self._by_name[(crop, norm)], "normalised")
        # Fuzzy matching is only a *suggestion*. It is accepted automatically only for
        # same-length codes (a single mistyped character); anything that adds or removes
        # characters, e.g. 'KWS-ZM-2009X', may be a genuinely new line and must not be
        # merged into an existing one.
        pool = self.germplasm.loc[self.germplasm.crop == crop, "accepted_name"].tolist()
        best = difflib.get_close_matches(norm, pool, n=2, cutoff=fuzzy_cutoff)
        if best:
            score = difflib.SequenceMatcher(None, norm, best[0]).ratio()
            unique = len(best) == 1 or score - difflib.SequenceMatcher(None, norm, best[1]).ratio() > 0.05
            if unique and len(norm) == len(best[0]):
                return Resolution(self._by_name[(crop, best[0])], "fuzzy", best[0], round(score, 3))
            return Resolution(None, "unresolved", best[0], round(score, 3))
        return Resolution(None, "unresolved")

    def resolve_location(self, raw: str) -> str | None:
        return self._loc_alias.get(_fold(raw))


# --------------------------------------------------------------------------- helpers
def parse_value(raw) -> float | None:
    s = str(raw).strip()
    if s.lower() in MISSING_TOKENS:
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def parse_date(raw) -> pd.Timestamp | None:
    s = str(raw).strip()
    for fmt in DATE_FORMATS:
        try:
            return pd.to_datetime(s, format=fmt)
        except ValueError:
            continue
    return None


def _convert(value: float | None, raw_unit: str, std_unit: str) -> tuple[float | None, str]:
    factor = UNIT_CONVERSIONS.get((raw_unit, std_unit))
    if factor is None:
        return None, f"no conversion {raw_unit}->{std_unit}"
    if value is None:
        return None, ""
    return round(value * factor, 4), ("" if factor == 1 else f"{raw_unit}->{std_unit} x{factor:g}")


# --------------------------------------------------------------------------- sources
def _obs_row(md: MasterData, *, source, source_row, record_key, trial_id, plot_id, crop, loc_raw,
             germ_raw, rep, date_raw, trait_id, raw_value, raw_unit, extra_transform="") -> dict:
    res = md.resolve_germplasm(germ_raw, crop)
    std_unit = md.traits.loc[trait_id, "standard_unit"]
    value = parse_value(raw_value)
    value_std, transform = _convert(value, raw_unit, std_unit)
    return {
        "record_key": record_key, "source_system": source, "source_row": source_row,
        "trial_id": trial_id, "plot_id": plot_id, "crop": crop,
        "location_raw": loc_raw, "location_code": md.resolve_location(loc_raw),
        "germplasm_raw": germ_raw, "germplasm_id": res.germplasm_id,
        "germplasm_match": res.method, "germplasm_candidate": res.candidate, "match_score": res.score,
        "rep": int(rep), "obs_date_raw": date_raw, "obs_date": parse_date(date_raw),
        "trait_id": trait_id, "raw_value": str(raw_value), "raw_unit": raw_unit,
        "value": value_std, "unit": std_unit,
        "transform": "; ".join(t for t in (transform, extra_transform) if t),
    }


def standardise_fieldbook(df: pd.DataFrame, md: MasterData) -> list[dict]:
    out = []
    for r in df.rename(columns=lambda c: c.lstrip("_")).itertuples():
        out.append(_obs_row(
            md, source="fieldbook", source_row=int(r.source_row), record_key=f"{r.Parzelle}|{r.Merkmal}",
            trial_id=r.Versuch, plot_id=r.Parzelle, crop="sugar_beet", loc_raw=r.Standort,
            germ_raw=r.Sorte, rep=r.Wdh, date_raw=r.Datum,
            trait_id=FIELDBOOK_TRAITS.get(r.Merkmal, "UNKNOWN"),
            raw_value=r.Wert, raw_unit=r.Einheit,
        ))
    return out


def standardise_lims(df: pd.DataFrame, plots: pd.DataFrame, md: MasterData) -> list[dict]:
    """Lab rows carry no germplasm or location: both are inherited from the plot."""
    plot_info = plots.set_index("plot_id")
    out = []
    for r in df.rename(columns=lambda c: c.lstrip("_")).itertuples():
        value = parse_value(r.sugar_pct)
        raw_unit, note = "%", ""
        if value is not None and value <= 1:          # partner lab delivers a fraction
            raw_unit, note = "fraction", "unit inferred: value <= 1 read as fraction"
        p = plot_info.loc[r.plot_ref] if r.plot_ref in plot_info.index else None
        out.append(_obs_row(
            md, source="lims", source_row=int(r.source_row), record_key=r.sample_id,
            trial_id=None if p is None else p.trial_id, plot_id=r.plot_ref, crop="sugar_beet",
            loc_raw="" if p is None else p.location_code,
            germ_raw="" if p is None else p.germplasm_raw,
            rep=0 if p is None else p.rep, date_raw=r.analysis_date, trait_id="SB_SC",
            raw_value=r.sugar_pct, raw_unit=raw_unit, extra_transform=note,
        ))
    return out


def standardise_maize(df: pd.DataFrame, md: MasterData) -> list[dict]:
    out = []
    for r in df.rename(columns=lambda c: c.lstrip("_")).itertuples():
        loc = md.resolve_location(r.LOC)
        trial = f"ZM2025-{loc}" if loc else "ZM2025-UNKNOWN"
        for col, (trait_id, unit) in MAIZE_COLUMNS.items():
            out.append(_obs_row(
                md, source="legacy_maize", source_row=int(r.source_row), record_key=f"{r.PLOT}|{col}",
                trial_id=trial, plot_id=r.PLOT, crop="maize", loc_raw=r.LOC, germ_raw=r.ENTRY_NAME,
                rep=r.REP, date_raw=r.HARVEST_DATE, trait_id=trait_id,
                raw_value=getattr(r, col), raw_unit=unit, extra_transform="wide->long",
            ))
    return out


def build_silver(bronze: dict[str, pd.DataFrame], md: MasterData | None = None) -> pd.DataFrame:
    md = md or MasterData.load()
    fb = pd.DataFrame(standardise_fieldbook(bronze["fieldbook"], md))
    plots = (fb.sort_values("source_row")
               .drop_duplicates("plot_id")[["plot_id", "trial_id", "location_code", "germplasm_raw", "rep"]])
    lims = pd.DataFrame(standardise_lims(bronze["lims"], plots, md))
    zm = pd.DataFrame(standardise_maize(bronze["legacy_maize"], md))
    silver = pd.concat([fb, lims, zm], ignore_index=True)
    silver.insert(0, "obs_id", range(1, len(silver) + 1))
    return silver
