"""Generate a realistic, deliberately messy breeding-trial dataset.

The data is synthetic. It mimics three source systems that typically coexist in a
breeding organisation and that disagree on naming, units, formats and structure:

  A. Digital field book export (sugar beet field traits, long format, German headers)
  B. Laboratory (LIMS) export   (sugar beet root quality, one row per sample)
  C. Legacy maize spreadsheet   (wide format, one row per plot, older conventions)

Alongside the raw files it writes the *curated master data* (germplasm, locations,
trait ontology) that the stewardship pipeline uses as its reference, and a
ground-truth log of every defect that was injected. The tests use that log to
measure how many of the defects the data-quality rules actually catch.

Run:  python -m bds.generate
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
MASTER = ROOT / "config" / "master_data"
SEED = 42
SEASON = 2025

# --------------------------------------------------------------------------- master data
SB_ENTRIES = [f"KWS-SB-{n}" for n in range(1001, 1017)]          # 16 candidates
SB_CHECKS = ["STD-SB-01", "STD-SB-02"]                             # 2 commercial checks
ZM_ENTRIES = [f"KWS-ZM-{n}" for n in range(2001, 2014)]          # 13 candidates
ZM_CHECKS = ["STD-ZM-01", "STD-ZM-02"]

LOCATIONS = [
    # code, name, country, lat, lon, aliases used by the various systems
    ("DE-EIN", "Einbeck", "DE", 51.82, 9.87, ["Einbeck", "EINBECK", "Einbek", "Einb."]),
    ("DE-KWZ", "Klein Wanzleben", "DE", 52.06, 11.37, ["Klein Wanzleben", "Kl. Wanzleben", "KLEINWANZLEBEN"]),
    ("DE-REG", "Regensburg", "DE", 49.01, 12.10, ["Regensburg", "Rgb", "REGENSBURG"]),
    ("FR-CHR", "Chartres", "FR", 48.44, 1.49, ["Chartres", "CHARTRES", "Chartres (FR)"]),
    ("PL-POZ", "Poznan", "PL", 52.41, 16.93, ["Poznan", "Poznań", "POZNAN"]),
    ("GB-NOR", "Norwich", "GB", 52.63, 1.30, ["Norwich", "Norwich UK", "NORWICH"]),
]
SB_LOCS = ["DE-EIN", "DE-KWZ", "FR-CHR", "PL-POZ"]
ZM_LOCS = ["DE-EIN", "DE-REG", "FR-CHR"]

TRAITS = [
    # trait_id, name, crop, std_unit, min, max, scale, description, aliases
    ("SB_RY", "root_yield", "sugar_beet", "t/ha", 20, 140, "continuous",
     "Clean root yield at harvest, adjusted to plot area", ["Rübenertrag", "root yield", "RY", "Root yield"]),
    ("SB_SC", "sugar_content", "sugar_beet", "%", 12, 22, "continuous",
     "Polarised sugar content of the root (lab)", ["Zuckergehalt", "sugar_pct", "pol", "Sugar"]),
    ("SB_PC", "plant_count", "sugar_beet", "plants/plot", 0, 400, "count",
     "Established plants per plot after thinning", ["Bestand", "plant stand"]),
    ("SB_BO", "bolting", "sugar_beet", "%", 0, 100, "percent",
     "Share of bolted plants per plot", ["Schosser", "bolters", "Bolters"]),
    ("SB_CLS", "cercospora_score", "sugar_beet", "score 1-9", 1, 9, "ordinal",
     "Cercospora leaf spot severity, 1 = no symptoms, 9 = fully affected", ["Cercospora", "CLS"]),
    ("SB_WSY", "white_sugar_yield", "sugar_beet", "t/ha", 2, 25, "derived",
     "Derived: root_yield x sugar_content / 100", ["Bereinigter Zuckerertrag"]),
    ("ZM_GY", "grain_yield", "maize", "t/ha", 4, 18, "continuous",
     "Grain yield adjusted to 15.5 % moisture", ["YIELD", "Kornertrag"]),
    ("ZM_GM", "grain_moisture", "maize", "%", 15, 40, "continuous",
     "Grain moisture at harvest", ["MOIST", "Kornfeuchte"]),
    ("ZM_PH", "plant_height", "maize", "cm", 150, 350, "continuous",
     "Plant height to tassel tip", ["PH", "Wuchshöhe"]),
    ("ZM_LO", "lodging", "maize", "%", 0, 100, "percent",
     "Share of lodged plants per plot", ["LODGING", "Lager"]),
]


def _name_variants(code: str) -> list[str]:
    """Spellings of one germplasm code the source systems might produce."""
    prefix, crop, num = code.split("-")
    return [
        code,
        code.lower(),
        f"{prefix} {crop} {num}",
        f"{prefix}_{crop}_{num}",
        f"{crop}{num}",
        f" {code} ",
    ]


def write_master_data() -> None:
    MASTER.mkdir(parents=True, exist_ok=True)
    rows = []
    for crop, entries, checks, prog in (
        ("sugar_beet", SB_ENTRIES, SB_CHECKS, "SB-EU-North"),
        ("maize", ZM_ENTRIES, ZM_CHECKS, "ZM-EU-Central"),
    ):
        for i, code in enumerate(entries + checks):
            is_check = code in checks
            rows.append({
                "germplasm_id": f"G{('SB' if crop == 'sugar_beet' else 'ZM')}{i + 1:03d}",
                "accepted_name": code,
                "crop": crop,
                "entry_type": "check" if is_check else "candidate",
                "breeding_program": prog,
                "status": "active",
                # documented synonyms only; typos are left for fuzzy matching to find
                "synonyms": "|".join(v.strip() for v in _name_variants(code)[1:4]),
            })
    pd.DataFrame(rows).to_csv(MASTER / "germplasm_master.csv", index=False)

    pd.DataFrame([
        {"location_code": c, "location_name": n, "country": k, "lat": la, "lon": lo,
         "aliases": "|".join(a)}
        for c, n, k, la, lo, a in LOCATIONS
    ]).to_csv(MASTER / "locations_master.csv", index=False)

    pd.DataFrame([
        {"trait_id": t, "trait_name": n, "crop": c, "standard_unit": u, "valid_min": lo,
         "valid_max": hi, "scale_type": s, "description": d, "aliases": "|".join(a)}
        for t, n, c, u, lo, hi, s, d, a in TRAITS
    ]).to_csv(MASTER / "trait_ontology.csv", index=False)


# --------------------------------------------------------------------------- raw sources
class Injector:
    """Applies defects at fixed rates and records each one as ground truth."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.log: list[dict] = []

    def hit(self, p: float) -> bool:
        return self.rng.random() < p

    def record(self, source: str, key: str, defect: str, detail: str = "") -> None:
        self.log.append({"source": source, "record_key": key, "defect": defect, "detail": detail})


def _date(rng: random.Random, month: int, day: int, style: str) -> str:
    d = pd.Timestamp(SEASON, month, day) + pd.Timedelta(days=rng.randint(0, 9))
    return {"iso": d.strftime("%Y-%m-%d"), "de": d.strftime("%d.%m.%Y"),
            "us": d.strftime("%m/%d/%Y")}[style]


def build_sugar_beet(rng: random.Random, nrng: np.random.Generator, inj: Injector):
    loc_alias = {c: a for c, _, _, _, _, a in LOCATIONS}
    genetic = {g: nrng.normal(0, 6) for g in SB_ENTRIES + SB_CHECKS}       # root yield effect
    sugar_g = {g: nrng.normal(0, 0.6) for g in SB_ENTRIES + SB_CHECKS}      # sugar content effect
    cls_g = {g: nrng.normal(0, 1.0) for g in SB_ENTRIES + SB_CHECKS}
    loc_eff = {"DE-EIN": 8, "DE-KWZ": 3, "FR-CHR": 10, "PL-POZ": -6}
    cls_pressure = {"DE-EIN": 3.5, "DE-KWZ": 3.0, "FR-CHR": 5.5, "PL-POZ": 3.0}

    fb_rows, lims_rows = [], []
    sample_no = 1
    for loc in SB_LOCS:
        trial = f"SB{SEASON}-{loc}"
        plot_no = 100
        for rep in (1, 2, 3):
            entries = SB_ENTRIES + SB_CHECKS
            rng.shuffle(entries)
            for g in entries:
                plot_no += 1
                plot = f"{trial}-P{plot_no}"
                # --- germplasm spelling chosen by the person typing into the field book
                gname = rng.choice(_name_variants(g)[:4]) if inj.hit(0.25) else g
                if inj.hit(0.02):
                    gname = g.replace("SB-1", "SB-l")  # letter l instead of digit 1
                    inj.record("fieldbook", plot, "germplasm_typo", gname)
                loc_name = rng.choice(loc_alias[loc])
                date_style = "de" if inj.hit(0.7) else rng.choice(["iso", "us"])

                ry = 75 + loc_eff[loc] + genetic[g] + nrng.normal(0, 4)
                pc = int(nrng.normal(270, 18))
                bo = max(0.0, round(nrng.gamma(1.2, 0.6), 1))
                cls = int(np.clip(round(cls_pressure[loc] + cls_g[g] + nrng.normal(0, 0.7)), 1, 9))

                traits = [("Rübenertrag", round(ry, 1), "t/ha", (9, 20)),
                          ("Bestand", pc, "Pfl./Parzelle", (5, 25)),
                          ("Schosser", bo, "%", (8, 15)),
                          ("Cercospora", cls, "1-9", (8, 28))]
                for trait, val, unit, (m, d) in traits:
                    key = f"{plot}|{trait}"
                    raw_val, raw_unit = val, unit
                    if trait == "Rübenertrag" and loc == "PL-POZ" and rep == 3:
                        raw_val, raw_unit = round(val * 10, 0), "dt/ha"   # unit drift, no defect
                    if inj.hit(0.03):
                        raw_val = rng.choice(["", "NA", "-", "999"])
                        inj.record("fieldbook", key, "missing_value", str(raw_val))
                    elif trait == "Rübenertrag" and inj.hit(0.012) and raw_unit == "t/ha":
                        raw_val = min(round(val * 1.5, 1), 135.0)   # inside the valid range, but implausible
                        inj.record("fieldbook", key, "plausible_outlier", str(raw_val))
                    elif trait == "Rübenertrag" and inj.hit(0.012):
                        raw_val = round(-val, 1) if inj.hit(0.5) else round(val * 4, 1)
                        inj.record("fieldbook", key, "out_of_range", str(raw_val))
                    elif trait == "Cercospora" and inj.hit(0.015):
                        raw_val = rng.choice([0, 10, 12])
                        inj.record("fieldbook", key, "out_of_range", str(raw_val))
                    fb_rows.append({
                        "Parzelle": plot, "Versuch": trial, "Standort": loc_name, "Sorte": gname,
                        "Wdh": rep, "Datum": _date(rng, m, d, date_style),
                        "Merkmal": trait, "Wert": raw_val, "Einheit": raw_unit,
                    })

                # --- lab sample for the same plot
                sc = 17.5 + sugar_g[g] - 0.08 * genetic[g] + nrng.normal(0, 0.35)
                sample = f"L{SEASON}-{sample_no:05d}"
                sample_no += 1
                plot_ref = plot
                sc_out: float | str = round(sc, 2)
                if loc == "FR-CHR":
                    sc_out = round(sc / 100, 4)   # partner lab reports a fraction, not percent
                if inj.hit(0.015):
                    plot_ref = f"{trial}-P9{plot_no}"   # sample attached to a non-existent plot
                    inj.record("lims", sample, "orphan_sample", plot_ref)
                lims_rows.append({
                    "sample_id": sample, "plot_ref": plot_ref,
                    "analysis_date": _date(rng, 10, 20, "iso"),
                    "sugar_pct": sc_out, "k_mmol": round(nrng.normal(38, 4), 1),
                    "na_mmol": round(nrng.normal(4, 1.2), 1), "amino_n_mmol": round(nrng.normal(14, 3), 1),
                    "lab": "Lab-FR-02" if loc == "FR-CHR" else "Lab-DE-01", "_plot": plot,
                })

    fb = pd.DataFrame(fb_rows)
    # duplicated export batch: a slice of one trial uploaded twice
    dup = fb[fb["Versuch"] == f"SB{SEASON}-DE-KWZ"].sample(24, random_state=SEED)
    for _, r in dup.iterrows():
        inj.record("fieldbook", f"{r.Parzelle}|{r.Merkmal}", "duplicate_record")
    fb = pd.concat([fb, dup]).sample(frac=1, random_state=SEED).reset_index(drop=True)

    lims = pd.DataFrame(lims_rows)
    # ~2 % of plots never got a lab result (sample lost)
    lost = lims[lims.plot_ref == lims._plot].sample(frac=0.02, random_state=SEED)
    for _, r in lost.iterrows():
        inj.record("lims", r._plot, "missing_lab_result")
    lims = lims.drop(lost.index).drop(columns="_plot").reset_index(drop=True)
    effects = {"genetic": genetic, "sugar": sugar_g, "cls": cls_g}
    return fb, lims, effects


def build_partner(rng: random.Random, nrng: np.random.Generator, inj: Injector, effects: dict) -> pd.DataFrame:
    """External CRO workbook: English headers, kg per plot, real Excel dates."""
    plot_area = 10.8
    rows = []
    for rep in (1, 2, 3):
        entries = SB_ENTRIES + SB_CHECKS
        rng.shuffle(entries)
        for i, g in enumerate(entries, start=1):
            plot = f"NOR25-{rep}{i:02d}"
            ry = 70 + effects["genetic"][g] + nrng.normal(0, 4)            # t/ha
            sc = 17.2 + effects["sugar"][g] - 0.08 * effects["genetic"][g] + nrng.normal(0, 0.35)
            cls = int(np.clip(round(2.5 + effects["cls"][g] + nrng.normal(0, 0.7)), 1, 9))
            name = g if not inj.hit(0.3) else rng.choice([g.replace("-", " "), g.lower(), g.replace("KWS-", "")])
            harvest: object = pd.Timestamp(SEASON, 10, 1) + pd.Timedelta(days=rng.randint(0, 6))
            if inj.hit(0.02):
                harvest = "TBC"
                inj.record("partner_cro", f"{plot}", "invalid_date", "TBC")
            rows.append({
                "Plot No": plot, "Trial": f"SB{SEASON}-GB-NOR", "Site": rng.choice(["Norwich", "Norwich UK"]),
                "Variety": name, "Block": rep, "Harvest date": harvest,
                "Root yield (kg/plot)": round(ry * plot_area / 10, 2),
                "Sugar (%)": round(sc, 2), "Cercospora (1-9)": cls,
                "Bolters (%)": max(0.0, round(nrng.gamma(1.0, 0.5), 1)),
            })
    return pd.DataFrame(rows)


def build_maize(rng: random.Random, nrng: np.random.Generator, inj: Injector) -> pd.DataFrame:
    loc_alias = {c: a for c, _, _, _, _, a in LOCATIONS}
    genetic = {g: nrng.normal(0, 0.8) for g in ZM_ENTRIES + ZM_CHECKS}
    maturity = {g: nrng.normal(0, 2.0) for g in ZM_ENTRIES + ZM_CHECKS}
    loc_eff = {"DE-EIN": 0.0, "DE-REG": 1.2, "FR-CHR": 1.8}
    rows = []
    for loc in ZM_LOCS:
        for rep in (1, 2, 3):
            entries = ZM_ENTRIES + ZM_CHECKS
            rng.shuffle(entries)
            for i, g in enumerate(entries, start=1):
                plot = f"ZM{SEASON % 100}{loc[-3:]}{rep}{i:02d}"
                noise = 1.9 if loc == "DE-REG" else 0.6       # DE-REG: a deliberately imprecise trial
                gy = 11 + loc_eff[loc] + genetic[g] + 0.15 * maturity[g] + nrng.normal(0, noise)
                gm = 24 + maturity[g] + nrng.normal(0, 1.0)
                ph = nrng.normal(265, 15)
                lo = max(0.0, round(nrng.gamma(0.8, 2.5), 1))
                name = g if not inj.hit(0.3) else rng.choice(_name_variants(g)[1:5])
                if inj.hit(0.02) or (rep == 1 and i == 2 and loc != "FR-CHR"):
                    name = g + "X"  # unregistered experimental code
                    inj.record("legacy_maize", plot, "unknown_germplasm", name)
                rec = {
                    "PLOT": plot, "LOC": rng.choice(loc_alias[loc]), "ENTRY_NAME": name, "REP": rep,
                    "HARVEST_DATE": _date(rng, 10, 5, "us"),
                    "YIELD_DT_HA": round(gy * 10, 1), "MOIST": round(gm, 1),
                    "PH_M": round(ph / 100, 2), "LODGING": lo,
                }
                for col in ("YIELD_DT_HA", "MOIST", "PH_M"):
                    if inj.hit(0.025):
                        rec[col] = rng.choice(["", "n/a", "."])
                        inj.record("legacy_maize", f"{plot}|{col}", "missing_value", str(rec[col]))
                if inj.hit(0.012):
                    rec["MOIST"] = round(gm * 10, 1)   # decimal point slipped
                    inj.record("legacy_maize", f"{plot}|MOIST", "out_of_range", str(rec["MOIST"]))
                rows.append(rec)
    return pd.DataFrame(rows)


def main() -> None:
    rng = random.Random(SEED)
    nrng = np.random.default_rng(SEED)
    inj = Injector(rng)
    RAW.mkdir(parents=True, exist_ok=True)
    write_master_data()
    fb, lims, effects = build_sugar_beet(rng, nrng, inj)
    zm = build_maize(rng, nrng, inj)
    partner = build_partner(rng, nrng, inj, effects)
    with pd.ExcelWriter(RAW / "partner_cro_sugarbeet_2025.xlsx", engine="openpyxl") as xl:
        pd.DataFrame({"Info": ["Partner trial results 2025", "Plot area harvested: 10.8 m2",
                               "Yield in kg per plot"]}).to_excel(xl, sheet_name="Notes", index=False)
        partner.to_excel(xl, sheet_name="Results", index=False)
    fb.to_csv(RAW / "fieldbook_export_sugarbeet_2025.csv", index=False, sep=";")
    lims.to_csv(RAW / "lims_root_quality_2025.csv", index=False)
    zm.to_csv(RAW / "legacy_maize_trials_2025.csv", index=False)
    # A file nobody has a contract for yet: cryptic station-system headers. Used to demo
    # `bds onboard` (rule-based mapping gets part of it; --ai or the steward does the rest).
    inc = ROOT / "data" / "incoming"
    inc.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{
        "PLT": f"EIN26-{i:03d}", "STN": "Einbeck", "GENO": g, "RP": 1 + i % 3,
        "HDATE": f"2026-10-{1 + i % 9:02d}", "RTYLD_KGPLT": round(nrng.normal(8.6, 0.6), 2),
        "POL": round(nrng.normal(17.6, 0.4), 2), "CLS_SCR": int(nrng.integers(2, 7)),
        "OPERATOR": rng.choice(["mk", "jt", "ab"]),
    } for i, g in enumerate((SB_ENTRIES + SB_CHECKS) * 2, start=1)]).to_csv(
        inc / "station_export_einbeck_2026.csv", index=False)
    (RAW / "_injected_defects.json").write_text(json.dumps(inj.log, indent=1, ensure_ascii=False))
    print(f"field book rows: {len(fb)} | lims rows: {len(lims)} | maize plots: {len(zm)} | "
          f"partner plots: {len(partner)} | injected defects: {len(inj.log)}")


if __name__ == "__main__":
    main()
