"""Raw -> bronze: read each source exactly as delivered (all text) and add lineage.

A file that breaks its contract (missing columns, unreadable) is not loaded. The
error is recorded as a DQ-S00 finding so the rest of the season's data still flows.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

from bds.config import Settings, SourceContract

log = logging.getLogger(__name__)


@dataclass
class IngestResult:
    bronze: dict[str, pd.DataFrame] = field(default_factory=dict)
    schema_errors: list[dict] = field(default_factory=list)
    manifest: list[dict] = field(default_factory=list)


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_source(contract: SourceContract) -> pd.DataFrame:
    fmt = contract.fmt or {}
    kind = fmt.get("type", "csv")
    if kind == "csv":
        return pd.read_csv(contract.file, sep=fmt.get("sep", ","), encoding=fmt.get("encoding", "utf-8"),
                           dtype=str, keep_default_na=False)
    if kind == "excel":
        df = pd.read_excel(contract.file, sheet_name=fmt.get("sheet", 0), dtype=object)
        return df.map(lambda v: "" if pd.isna(v) else (v.strftime("%Y-%m-%d") if isinstance(v, (pd.Timestamp, datetime))
                                                       else str(v)))
    raise ValueError(f"{contract.source_system}: unsupported format type '{kind}'")


def load_bronze(settings: Settings) -> IngestResult:
    result = IngestResult()
    loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for c in settings.sources:
        entry = {"source_system": c.source_system, "file": str(c.file.relative_to(settings.root)),
                 "contract_version": c.version, "owner": c.owner}
        if not c.file.exists():
            msg = f"file not found: {entry['file']}"
            result.schema_errors.append({**entry, "error": msg})
            result.manifest.append({**entry, "status": "missing"})
            log.error("%s: %s", c.source_system, msg)
            continue
        entry["sha256"] = sha256(c.file)
        try:
            df = read_source(c)
        except Exception as exc:  # unreadable file: record and continue with other sources
            result.schema_errors.append({**entry, "error": f"unreadable: {exc}"})
            result.manifest.append({**entry, "status": "unreadable"})
            log.error("%s: unreadable (%s)", c.source_system, exc)
            continue
        df.columns = [str(col).strip() for col in df.columns]
        missing = [col for col in c.required_columns if col not in df.columns]
        if missing:
            msg = f"missing column(s) {missing}; found {list(df.columns)}"
            result.schema_errors.append({**entry, "error": msg})
            result.manifest.append({**entry, "rows": len(df), "status": "rejected"})
            log.error("%s: contract breach, %s", c.source_system, msg)
            continue
        df["_source_system"] = c.source_system
        df["_source_file"] = entry["file"]
        df["_source_row"] = range(2, len(df) + 2)   # spreadsheet row number (header = row 1)
        df["_ingested_at"] = loaded_at
        result.bronze[c.source_system] = df
        result.manifest.append({**entry, "rows": len(df), "status": "loaded"})
        log.info("%s: loaded %d rows from %s", c.source_system, len(df), entry["file"])
    return result
