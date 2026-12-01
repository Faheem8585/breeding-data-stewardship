# Onboarding a new data source (no code changes)

Example: the partner CRO sends its results as an Excel workbook for the first time.

## 1. Profile the file
```bash
bds profile data/raw/partner_cro_sugarbeet_2025.xlsx
```
Shows every column with its inferred type, fill rate, distinct values, missing-value tokens and samples.
This is the basis for the conversation with the source owner.

## 2. Draft the contract
```bash
bds onboard data/raw/partner_cro_sugarbeet_2025.xlsx --name partner_cro --crop sugar_beet
```
The matcher maps headers to canonical fields (`Plot No` → plot_id, `Variety` → germplasm, …) and to traits in the
ontology (`Root yield (kg/plot)` → SB_RY with unit kg/plot). It writes:

- `config/sources/_drafts/partner_cro.yaml`: the draft contract, `enabled: false`, with TODOs
- `output/onboarding/partner_cro_profile.md`: the profile and open points

For the partner file, everything mapped automatically and one TODO remained: *kg/plot needs plot_area_m2*.
That is a question only the partner can answer (10.8 m²).

## 3. Files the matcher can't read: optional AI suggestions
```bash
bds onboard data/incoming/station_export_einbeck_2026.csv --name station_einbeck --crop sugar_beet --ai
```
Headers like `PLT`, `GENO`, `RTYLD_KGPLT` defeat rule-based matching. With `--ai`, the unmatched columns (header,
inferred type, sample values) and the crop's trait catalogue are sent to Claude. The answer is constrained to a JSON
schema whose targets are an enum of valid fields and trait IDs, so it can't invent a trait. Every suggestion is
written as `# AI suggestion - verify` in the draft. **The pipeline itself never calls a model**: production runs stay
deterministic and need no API key. Without credentials, onboarding falls back to rule-based mapping with a warning.

## 4. Complete, enable, run
Resolve the TODOs, set `enabled: true`, move the file to `config/sources/`, then:
```bash
bds validate   # contract vs. file
bds run        # the new source flows through quality rules, gold, dashboard and exports
bds docs       # the data catalogue now lists the new source and its mappings
```
`tests/test_onboarding.py::test_drafted_contract_runs_once_completed` proves this path end to end.

## Other changes that need only configuration
| Change | Where |
|---|---|
| New site or site spelling | `config/master_data/locations_master.csv` (or `bds review apply` with `alias`) |
| New trait, valid range, standard unit | `config/master_data/trait_ontology.csv` |
| New unit conversion | `unit_conversions` in `config/pipeline.yaml` |
| New crop | trait ontology rows + germplasm master rows + a contract with `crop: <name>` |
| Switch a rule off, change its severity or owner | `config/dq_rules.yaml` |
| Tighten outlier or CV thresholds, quality gates | `config/pipeline.yaml` |
| New gold table / KPI | add `sql/40_<name>.sql`; it runs automatically in file-name order |
