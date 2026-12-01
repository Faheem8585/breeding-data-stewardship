"""Onboard a new data source: profile the file and draft its data contract.

    bds profile data/incoming/new_file.xlsx
    bds onboard data/incoming/new_file.xlsx --name partner_x --crop sugar_beet [--ai]

The draft contract lands in config/sources/_drafts/ with `enabled: false`; the steward
completes the TODOs, moves it to config/sources/ and the next run picks it up. No code
changes are needed to add a source, a site, a trait or a crop.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

from bds.config import CANONICAL_FIELDS, Settings, dump_yaml
from bds.standardize import MasterData, fold

log = logging.getLogger(__name__)

FIELD_ALIASES = {
    "plot_id": ["plotno", "plotid", "plot", "parzelle", "plotnumber", "plotcode"],
    "trial_id": ["trial", "versuch", "experiment", "study", "trialid"],
    "location": ["site", "location", "standort", "loc", "station", "field"],
    "germplasm": ["variety", "sorte", "entryname", "entry", "genotype", "germplasm", "line", "hybrid", "pedigree"],
    "rep": ["rep", "replicate", "replication", "block", "wdh", "wiederholung"],
    "date": ["harvestdate", "date", "datum", "obsdate", "observationdate", "analysisdate"],
    "record_key": ["sampleid", "sample", "barcode"],
}


def read_any(path: Path, sheet: str | int | None = None) -> tuple[pd.DataFrame, dict]:
    if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        book = pd.read_excel(path, sheet_name=None, dtype=object)
        if sheet is None:   # pick the sheet with the most cells
            sheet = max(book, key=lambda k: book[k].size)
        return book[sheet], {"type": "excel", "sheet": sheet}
    sample = path.read_text(encoding="utf-8", errors="replace")[:5000]
    sep = max([",", ";", "\t", "|"], key=sample.count)
    return pd.read_csv(path, sep=sep, dtype=str, keep_default_na=False), {"type": "csv", "sep": sep,
                                                                           "encoding": "utf-8"}


def _infer_type(values: pd.Series) -> str:
    v = values[values.astype(str).str.strip() != ""]
    if v.empty:
        return "empty"
    if all(isinstance(x, pd.Timestamp) for x in v):
        return "date"
    s = v.astype(str).str.strip()
    num = pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce")
    if num.notna().mean() > 0.9:
        return "integer" if (num.dropna() % 1 == 0).all() else "decimal"
    dates = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=True)
    if dates.notna().mean() > 0.9:
        return "date"
    return "text"


def profile(df: pd.DataFrame, missing_tokens: set[str]) -> pd.DataFrame:
    rows = []
    for col in df.columns:
        v = df[col]
        s = v.astype(str).str.strip().where(v.notna(), "")
        missing = s.str.lower().isin(missing_tokens) | (s == "")
        typ = _infer_type(v[~missing])
        num = pd.to_numeric(s[~missing].str.replace(",", ".", regex=False), errors="coerce")
        rows.append({
            "column": str(col), "inferred_type": typ, "rows": len(v),
            "filled_pct": round(100 * (1 - missing.mean()), 1), "distinct": int(s[~missing].nunique()),
            "missing_tokens_seen": ", ".join(sorted(set(s[missing & (s != "")]))),
            "min": num.min() if typ in ("integer", "decimal") else "",
            "max": num.max() if typ in ("integer", "decimal") else "",
            "samples": " | ".join(s[~missing].drop_duplicates().head(4)),
        })
    return pd.DataFrame(rows)


def _split_unit(header: str) -> tuple[str, str | None]:
    m = re.match(r"^(.*?)\s*[\(\[]\s*(.+?)\s*[\)\]]\s*$", header)
    return (m.group(1), m.group(2)) if m else (header, None)


def match_field(header: str) -> str | None:
    key = fold(_split_unit(header)[0])
    for fld, aliases in FIELD_ALIASES.items():
        if key in aliases:
            return fld
    for fld, aliases in FIELD_ALIASES.items():
        if any(len(a) > 3 and a in key for a in aliases):
            return fld
    return None


def match_trait(header: str, ontology: pd.DataFrame, crop: str | None) -> tuple[str | None, str | None]:
    name, unit = _split_unit(header)
    key = fold(name)
    cands = ontology if crop is None else ontology[ontology.crop == crop]
    for tid, r in cands.iterrows():
        names = [r.trait_name, tid, *str(r.aliases).split("|")]
        if key in {fold(n) for n in names if n}:
            return tid, unit
    return None, unit


def draft_contract(path: Path, name: str, settings: Settings, crop: str | None = None,
                   use_ai: bool = False, client=None) -> tuple[dict, pd.DataFrame, list[str]]:
    md = MasterData.load(settings.master_dir)
    df, fmt = read_any(path)
    prof = profile(df, settings.missing_tokens)
    fields, traits, notes, unmatched = {}, {}, [], []
    for col in df.columns:
        col = str(col)
        fld = match_field(col)
        if fld and fld not in fields:
            fields[fld] = col
            continue
        tid, unit = match_trait(col, md.traits, crop)
        if tid:
            spec = {"trait_id": tid}
            if unit:
                spec["unit"] = settings.unit_aliases.get(unit, unit)
            traits[col] = spec
        else:
            unmatched.append(col)

    if use_ai and unmatched:
        from bds.ai_mapping import suggest_mappings
        cols = [{"column": c, "inferred_type": prof.set_index("column").at[c, "inferred_type"],
                 "samples": prof.set_index("column").at[c, "samples"]} for c in unmatched]
        for col, m in suggest_mappings(cols, md.traits, crop, CANONICAL_FIELDS, client=client).items():
            kind, _, target = m["maps_to"].partition(":")
            if kind == "field" and target not in fields:
                fields[target] = col
            elif kind == "trait":
                traits[col] = {"trait_id": target, **({"unit": m["unit"]} if m["unit"] else {})}
            else:
                continue
            unmatched.remove(col)
            notes.append(f"AI suggestion - verify: '{col}' -> {m['maps_to']} ({m['confidence']}): {m['reason']}")

    # Units that the pipeline cannot convert yet are the most common onboarding gap.
    known_units = set(settings.unit_aliases.values()) | {c["from"] for c in settings.conversions} | \
        set(md.traits.standard_unit)
    for col, spec in traits.items():
        u = spec.get("unit")
        if u and u not in known_units:
            notes.append(f"TODO unit '{u}' of '{col}' has no conversion; add it to pipeline.yaml")
        if u == "kg/plot":
            notes.append("TODO kg/plot needs plot_area_m2 (harvested plot area) in the contract")
    for req in ("plot_id", "germplasm"):
        if req not in fields:
            notes.append(f"TODO no column found for required field '{req}'")
    for col in unmatched:
        notes.append(f"TODO column '{col}' is not mapped (add to traits, fields, or leave out)")

    contract = {
        "source_system": name, "version": "0.1", "enabled": False,
        "owner": "TODO", "description": f"Drafted from {path.name}",
        "file": str(path.relative_to(settings.root)) if path.is_relative_to(settings.root) else str(path),
        "format": fmt, "crop": crop or "TODO", "role": "field", "layout": "wide",
        "fields": fields, "traits": traits,
        "date_formats": ["%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y"],
    }
    return contract, prof, notes


def md_table(df: pd.DataFrame) -> str:
    """Markdown table without the optional 'tabulate' dependency."""
    esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = ["| " + " | ".join(map(esc, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(esc(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def write_draft(contract: dict, notes: list[str], prof: pd.DataFrame, settings: Settings) -> tuple[Path, Path]:
    drafts = settings.root / settings.raw["paths"]["sources"] / "_drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    yaml_path = drafts / f"{contract['source_system']}.yaml"
    header = "# DRAFT data contract generated by `bds onboard`. Review, resolve TODOs, set enabled: true\n"
    header += "".join(f"# {n}\n" for n in notes)
    yaml_path.write_text(header + dump_yaml(contract), encoding="utf-8")
    out = settings.output_dir / "onboarding"
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / f"{contract['source_system']}_profile.md"
    md_path.write_text(
        f"# Source profile: {contract['source_system']}\n\nFile: `{contract['file']}`\n\n"
        + md_table(prof) + "\n\n## Open points\n\n" + "\n".join(f"- {n}" for n in notes) + "\n",
        encoding="utf-8")
    return yaml_path, md_path
