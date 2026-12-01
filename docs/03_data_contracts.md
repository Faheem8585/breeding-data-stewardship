# Data contracts (proposed)

Agreed per source with the source owner. Each clause maps to a DQ rule, so a breach is
visible in the dashboard rather than discovered in an analysis.

## Field book export (owner: site trial managers)
| Clause | Rule |
|---|---|
| Columns: `Parzelle; Versuch; Standort; Sorte; Wdh; Datum; Merkmal; Wert; Einheit` | schema check at ingest |
| `Sorte` uses the accepted name from the germplasm master (picklist in the app) | DQ-R01, DQ-R02 |
| `Standort` uses the location code, not free text | DQ-R04 |
| `Datum` ISO 8601 (`YYYY-MM-DD`) | DQ-V02 |
| `Einheit` is the ontology standard unit; root yield in t/ha | unit conversion table |
| No sentinel values; not measured = empty | DQ-C01 |
| One upload per trial and date; corrections as replacement, not append | DQ-U01, DQ-U02 |

## LIMS export (owner: lab coordinator)
| Clause | Rule |
|---|---|
| `plot_ref` scanned from the plot barcode, not typed | DQ-R03 |
| `sugar_pct` in percent (12–22), for every lab including partner labs | DQ-V03, DQ-V01 |
| Every harvested plot has a result or an explicit "sample lost" status | DQ-C02 |

## Legacy maize spreadsheet (owner: maize breeding; to be retired after migration)
| Clause | Rule |
|---|---|
| `ENTRY_NAME` registered before sowing; no local suffixes | DQ-R01 |
| Yield in dt/ha at 15.5 % moisture, height in metres (converted on load) | conversion table |
| Missing = blank cell (not `n/a`, `.`) | DQ-C01 |

## Partner CRO workbook (owner: external partner via trial coordinator)
| Clause | Rule |
|---|---|
| Sheet `Results`, one row per plot; columns as in `config/sources/partner_cro.yaml` | DQ-S00 |
| Harvested plot area stated (yield is delivered in kg per plot) | `plot_area_m2`, DQ-V04 |
| Harvest date is a real date, not "TBC" | DQ-V02 |
| Variety names from the shared germplasm list | DQ-R01, DQ-R02 |

## How a contract is enforced
The YAML files in `config/sources/` *are* the contracts: `bds validate` checks every delivered file against its
contract before a run, a breach is recorded as DQ-S00 and blocks publication through the `max_schema_errors` gate,
and the contract version is stored on every observation (`contract_version`).
