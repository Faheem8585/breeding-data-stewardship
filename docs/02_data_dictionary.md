# Data dictionary

## Silver: `silver_observations` (grain: one source record × trait)

| Column | Type | Description |
|---|---|---|
| obs_id | int | Surrogate key |
| record_key | text | Natural key from the source (`plot|trait`, or lab sample ID) — used to trace back |
| source_system | text | `fieldbook`, `lims`, `legacy_maize` |
| source_row | int | Row number in the delivered file (spreadsheet numbering) |
| trial_id, plot_id, rep | text, text, int | Trial design keys |
| crop | text | `sugar_beet`, `maize` |
| location_raw / location_code | text | As delivered / resolved against location master |
| germplasm_raw / germplasm_id | text | As delivered / resolved against germplasm master |
| germplasm_match | text | `exact`, `synonym`, `normalised`, `fuzzy`, `unresolved` |
| germplasm_candidate, match_score | text, float | Fuzzy suggestion and its similarity (0–1) |
| obs_date_raw / obs_date | text / date | As delivered / parsed (ISO, DE and US formats) |
| trait_id | text | Trait ontology ID |
| raw_value, raw_unit | text | As delivered |
| value, unit | float, text | Standardised value in the ontology's standard unit |
| transform | text | Human-readable list of transformations applied |
| is_quarantined | bool | Has at least one *critical* finding — excluded from gold |
| is_duplicate_removed | bool | Identical re-upload — excluded from gold |
| dq_rules_failed | text | Comma-separated rule IDs |

## Gold

**`gold_plot_traits`** — one row per plot; one column per trait; `white_sugar_yield_t_ha = root_yield × sugar_content / 100`,
computed only if both inputs passed the quality rules.

**`gold_entry_performance`** — one row per crop × germplasm. Trait means and `*_pct_of_checks`: entry mean at a
location divided by the mean of the commercial checks at that location, averaged across locations.

**`gold_dq_by_source`** — observations, quarantined, duplicates and usable % per source system × location.

## Reference data

| Table | Key | Maintained by | Notes |
|---|---|---|---|
| `germplasm_master` | germplasm_id | Germplasm curator | accepted name, crop, entry type (candidate/check), programme, synonyms |
| `locations_master` | location_code | Data steward | `CC-XXX` code, coordinates, known aliases |
| `trait_ontology` | trait_id | Data steward with breeders | name, standard unit, plausible range, scale type; aliases per source. Mirrors the structure of public crop ontologies (e.g. Crop Ontology) so mapping to them later is straightforward |
