# User guide: breeders, trial managers and lab staff

## Where to find things
| You want to… | Open |
|---|---|
| See if this season's data can be trusted | `output/data_quality_dashboard.html`: the banner at the top |
| Compare entries, filter, copy numbers into a presentation | `output/breeder_report.xlsx`, sheet *Entry performance* |
| Check whether a trial is precise enough to rank entries | Dashboard *Trial precision*, or workbook sheet *Trial quality* |
| Find out why a plot is missing | Workbook sheet *Quarantine*: search the plot ID |
| Build your own report in Power BI / Tableau | `output/exports/` (star schema, Parquet) |

## Reading the dashboard
1. **Banner**: green means all quality gates passed and the data is released. Red means do not use for decisions yet.
2. **Findings by rule**: red ▲ = held back (quarantined), yellow ● = usable but someone should confirm it. Hover a bar to see who owns the fix.
3. **Usable by source and site**: a site well below the others usually has one systematic cause (a re-upload, wrong unit). Fix it once at the source.
4. **Trial precision**: residual CV % per trial. A yellow bar means the trial is too noisy to separate entries reliably. *Repeatability* near 0 means differences between entries in that trial are mostly noise.
5. **Steward decisions**: if you are the germplasm curator, this is your list (see below).
6. **Performance charts**: entries as % of the check mean at each location, averaged over locations. Bars to the right beat the checks. Hover for root yield, sugar content and disease score.

## For the germplasm curator: clearing the review queue
```bash
bds review export                       # writes output/steward_review_queue.csv
# fill 'decision' (+ 'target' where needed) in Excel, save as CSV
bds review apply output/steward_review_queue.csv --user "your name"
bds run                                 # the fixed names now resolve automatically
```
| decision | when | target |
|---|---|---|
| `accept` | the suggestion is right (typo) | – |
| `map` | it is a different spelling of an existing entry, e.g. `ZM01` | accepted name, e.g. `STD-ZM-01` |
| `register` | it is a genuinely new line, e.g. `KWS-ZM-2013X` | optional accepted name |
| `reject` | the site must correct its record | – |
| `alias` | (location) a new spelling of a known site | location code, e.g. `DE-EIN` |

Every change is written to `config/master_data/changelog.csv` (who, when, what). If any line is invalid, nothing is changed.

## FAQ
- *Why is white sugar yield empty for a plot?* Root yield or the lab sugar result failed a check, or the lab result is missing (DQ-C02).
- *A value looks wrong but was not flagged.* Tell the data steward. The value range is in `config/master_data/trait_ontology.csv` and the outlier threshold in `config/pipeline.yaml`, and either can be tightened.
