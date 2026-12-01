"""Configuration: pipeline settings, source contracts and rules, loaded and validated.

All paths are resolved against a project root, so the same code runs on a laptop,
in CI, in Docker or against a copy of the configuration in a test.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PACKAGE_ROOT = Path(__file__).resolve().parents[2]

CANONICAL_FIELDS = ("record_key", "plot_id", "trial_id", "location", "germplasm", "rep", "date")


class ConfigError(ValueError):
    """Raised when a configuration file is inconsistent. The message names the file and key."""


@dataclass
class TraitSpec:
    trait_id: str
    unit: str | None = None
    infer_fraction: bool = False


@dataclass
class SourceContract:
    source_system: str
    file: Path
    crop: str
    layout: str                       # long | wide
    role: str = "field"               # field | lab
    owner: str = ""
    description: str = ""
    version: str = "1.0"
    fmt: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)
    traits: dict[str, TraitSpec] = field(default_factory=dict)       # wide: column -> spec
    long: dict = field(default_factory=dict)                        # long: trait/value/unit cols
    date_formats: list[str] = field(default_factory=lambda: ["%Y-%m-%d"])
    inherit_from_plot: bool = False
    trial_id_template: str | None = None
    plot_area_m2: float | None = None
    enabled: bool = True
    contract_path: Path | None = None

    @property
    def required_columns(self) -> list[str]:
        cols = [c for c in self.fields.values() if c]
        if self.layout == "long":
            cols += [self.long["trait_column"], self.long["value_column"]]
            if self.long.get("unit_column"):
                cols.append(self.long["unit_column"])
        else:
            cols += list(self.traits)
        return list(dict.fromkeys(cols))

    @classmethod
    def from_yaml(cls, path: Path, root: Path) -> SourceContract:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        where = f"{path.name}"
        for key in ("source_system", "file", "crop", "layout"):
            if key not in raw:
                raise ConfigError(f"{where}: missing required key '{key}'")
        if raw["layout"] not in ("long", "wide"):
            raise ConfigError(f"{where}: layout must be 'long' or 'wide'")
        unknown = set(raw.get("fields", {})) - set(CANONICAL_FIELDS)
        if unknown:
            raise ConfigError(f"{where}: unknown canonical field(s) {sorted(unknown)}; allowed {CANONICAL_FIELDS}")
        if "plot_id" not in raw.get("fields", {}):
            raise ConfigError(f"{where}: fields.plot_id is required")
        traits = {}
        if raw["layout"] == "wide":
            if not raw.get("traits"):
                raise ConfigError(f"{where}: a wide layout needs a 'traits' mapping")
            for col, spec in raw["traits"].items():
                spec = {"trait_id": spec} if isinstance(spec, str) else spec
                traits[col] = TraitSpec(**spec)
        else:
            lg = raw.get("long", {})
            for key in ("trait_column", "value_column", "traits"):
                if key not in lg:
                    raise ConfigError(f"{where}: long.{key} is required for a long layout")
        return cls(
            source_system=raw["source_system"], file=root / raw["file"], crop=raw["crop"],
            layout=raw["layout"], role=raw.get("role", "field"), owner=raw.get("owner", ""),
            description=raw.get("description", ""), version=str(raw.get("version", "1.0")),
            fmt=raw.get("format", {"type": "csv"}), fields=raw.get("fields", {}), traits=traits,
            long=raw.get("long", {}), date_formats=raw.get("date_formats", ["%Y-%m-%d"]),
            inherit_from_plot=bool(raw.get("inherit_from_plot", False)),
            trial_id_template=raw.get("trial_id_template"), plot_area_m2=raw.get("plot_area_m2"),
            enabled=raw.get("enabled", True), contract_path=path,
        )


@dataclass
class Settings:
    root: Path
    raw: dict
    sources: list[SourceContract]
    rules: list[dict]

    # convenient accessors ---------------------------------------------------------------
    @property
    def master_dir(self) -> Path:
        return self.root / self.raw["paths"]["master_data"]

    @property
    def output_dir(self) -> Path:
        return self.root / self.raw["paths"]["output"]

    @property
    def season(self) -> dict:
        return self.raw["season"]

    @property
    def missing_tokens(self) -> set[str]:
        return {str(t).lower() for t in self.raw.get("missing_tokens", [])}

    @property
    def unit_aliases(self) -> dict[str, str]:
        return self.raw.get("unit_aliases", {})

    @property
    def conversions(self) -> list[dict]:
        return self.raw.get("unit_conversions", [])

    @property
    def stats(self) -> dict:
        return self.raw.get("statistics", {})

    @property
    def gates(self) -> dict:
        return self.raw.get("quality_gates", {})

    @property
    def enabled_rules(self) -> dict[str, dict]:
        return {r["rule_id"]: r for r in self.rules if r.get("enabled", True)}

    def fingerprint(self) -> str:
        """Hash of all configuration, recorded with each run so results are reproducible."""
        h = hashlib.sha256(json.dumps(self.raw, sort_keys=True, default=str).encode())
        for p in sorted((self.root / self.raw["paths"]["sources"]).glob("*.yaml")):
            h.update(p.read_bytes())
        h.update((self.root / self.raw["paths"]["rules"]).read_bytes())
        for p in sorted(self.master_dir.glob("*.csv")):
            h.update(p.read_bytes())
        return h.hexdigest()[:12]


def load_settings(root: Path | str | None = None) -> Settings:
    root = Path(root or PACKAGE_ROOT).resolve()
    cfg_path = root / "config" / "pipeline.yaml"
    if not cfg_path.exists():
        raise ConfigError(f"{cfg_path} not found")
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    for key in ("season", "paths"):
        if key not in raw:
            raise ConfigError(f"pipeline.yaml: missing '{key}'")
    src_dir = root / raw["paths"]["sources"]
    sources = [SourceContract.from_yaml(p, root) for p in sorted(src_dir.glob("*.yaml"))]
    names = [s.source_system for s in sources]
    if len(names) != len(set(names)):
        raise ConfigError(f"duplicate source_system names in {src_dir}: {names}")
    rules = yaml.safe_load((root / raw["paths"]["rules"]).read_text(encoding="utf-8"))
    ids = [r["rule_id"] for r in rules]
    if len(ids) != len(set(ids)):
        raise ConfigError("dq_rules.yaml: duplicate rule_id")
    for r in rules:
        if r.get("severity") not in ("critical", "warning"):
            raise ConfigError(f"dq_rules.yaml: {r['rule_id']} severity must be critical or warning")
    return Settings(root=root, raw=raw, sources=[s for s in sources if s.enabled], rules=rules)


def dump_yaml(data: Any) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110)
