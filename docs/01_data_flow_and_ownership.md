# Data flow, handovers and ownership

## End-to-end flow

```mermaid
flowchart LR
  subgraph Field["Field (5 sites)"]
    FB["Digital field book<br/>sugar beet traits<br/>long format, German labels"]
    XL["Legacy maize spreadsheet<br/>wide format, dt/ha, metres"]
  end
  subgraph Ext["External partner"]
    CRO["CRO results workbook (.xlsx)<br/>English headers, kg per plot"]
  end
  subgraph Lab["Quality laboratory"]
    LIMS["LIMS export<br/>sugar content per sample<br/>Lab-FR-02 reports fractions"]
  end
  subgraph Ref["Reference data (steward-owned)"]
    GM[(Germplasm master)]
    LM[(Location master)]
    TO[(Trait ontology)]
  end
  FB -->|"CSV ; weekly"| B[Bronze<br/>as delivered + lineage]
  XL -->|"CSV, end of season"| B
  LIMS -->|"CSV, after analysis"| B
  CRO -->|"Excel, end of season"| B
  B -->|"contract check<br/>(DQ-S00)"| S[Silver<br/>plot x trait, standard units]
  GM & LM & TO --> S
  S --> Q{DQ rules<br/>16 checks}
  Q -->|critical| QL[Quarantine log]
  Q -->|warning| RQ[Steward review queue]
  Q -->|pass / warning| G[Gold<br/>plot traits, entry performance]
  RQ -->|"bds review apply<br/>(audited)"| GM
  G --> TQ[Trial precision<br/>CV %, repeatability]
  G --> D[Dashboard · Excel · BI star schema]
  TQ --> D
```

## Handovers and where things break

| # | Handover | From → To | Contract (what must be true) | Observed failure in 2025 data |
|---|----------|-----------|------------------------------|-------------------------------|
| H1 | Field book upload | Site trial manager → platform | One row per plot × trait; units declared; germplasm as registered | Re-upload of 24 rows at DE-KWZ; 23 % of names not in accepted form; dt/ha in one PL-POZ rep; 3 implausible but in-range yields |
| H2 | Sample labelling | Site → lab | Sample label = plot ID | 1 sample attached to a non-existent plot |
| H3 | Lab result export | Lab → platform | Sugar content in % | Lab-FR-02 delivers fractions (0.18) for all FR-CHR samples |
| H4 | Legacy spreadsheet | Maize team → platform | Registered codes; numeric missing values blank | Unregistered `-X` codes, `ZM02` shorthand for a check, `n/a` and `.` as blanks |
| H6 | Partner results | CRO → trial coordinator → platform | Plot area stated; units per column; ISO dates | Yield delivered in kg per plot (needs plot area to convert); one harvest date "TBC" |
| H5 | Reference data change | Germplasm curator → all | New lines registered *before* sowing | Experimental lines appear in trial data without registration |

## RACI

R = responsible, A = accountable, C = consulted, I = informed.

| Activity | Trial manager | Lab coordinator | Germplasm curator | Data steward | Data engineer | Breeder |
|---|---|---|---|---|---|---|
| Correct plot-level values | R/A | | | C | | I |
| Register new germplasm, maintain synonyms | C | | R/A | C | | C |
| Location and trait master | | | | R/A | C | C |
| DQ rule definitions & thresholds | C | C | C | R/A | C | C |
| Pipeline, rule implementation, tests | | | | C | R/A | |
| Onboard a new source (contract) | | | | R/A | C | I |
| Quality gate breach: decide to publish or hold | | | | R | C | A |
| Sample tracking | C | R/A | | I | | |
| Release gold data to analysis | | | | A | R | I |
