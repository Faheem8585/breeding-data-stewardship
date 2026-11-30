"""Raw -> bronze: load every source file as-is (all columns as text) plus lineage columns."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"

SOURCES = {
    # source_system: (file, csv separator, owning team)
    "fieldbook": ("fieldbook_export_sugarbeet_2025.csv", ";", "Sugar beet field trials"),
    "lims": ("lims_root_quality_2025.csv", ",", "Quality laboratory"),
    "legacy_maize": ("legacy_maize_trials_2025.csv", ",", "Maize breeding (legacy spreadsheet)"),
}


def load_bronze(raw_dir: Path = RAW) -> dict[str, pd.DataFrame]:
    loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = {}
    for name, (file, sep, owner) in SOURCES.items():
        df = pd.read_csv(raw_dir / file, sep=sep, dtype=str, keep_default_na=False)
        df["_source_system"] = name
        df["_source_file"] = file
        df["_source_owner"] = owner
        df["_source_row"] = range(2, len(df) + 2)        # row number as seen in a spreadsheet
        df["_ingested_at"] = loaded_at
        out[name] = df
    return out
