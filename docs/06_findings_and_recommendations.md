# Findings and recommendations: 2025 trial data

*Memo to: sugar beet and maize breeding leads, lab coordinator, external trials coordinator, digital product team*

## Summary
1,289 raw records from four systems (field book, lab, legacy maize spreadsheet, partner CRO workbook) became
1,856 standardised observations. **94.8 % are usable for analysis without manual work** and all quality gates pass.
The rest come from six root causes, all fixable at the source rather than by cleaning data every season. One trial
is too imprecise to rank entries.

## Findings

| # | Finding | Evidence | Impact |
|---|---|---|---|
| F1 | **Germplasm names are typed, not picked.** 23 % of field book, 28 % of partner and 32 % of maize spreadsheet names are not in accepted form. 97.5 % resolve automatically; 17 observations needed a fuzzy match (letter `l` for digit `1`) and 24 could not be matched safely. | DQ-R01, DQ-R02 | Wrong or missing entries in comparisons; the check `ZM01`/`ZM02` shorthand silently drops check plots. |
| F2 | **Unregistered experimental codes** (`KWS-ZM-2006X`, `-2013X`) appear in trial data. A naive fuzzy match would have merged them into their parent lines. | DQ-R01 | Two genotypes mixed in one mean could change a selection decision. |
| F3 | **Partner lab reports sugar content as a fraction.** All 53 FR-CHR results arrive as 0.17–0.20. | DQ-V03 | Without the rule, white sugar yield at FR-CHR would be 100× too small. |
| F4 | **Duplicate upload at DE-KWZ** (24 rows), currently identical, so removed safely. | DQ-U01 | If a correction is uploaded as an append, conflicting values will appear. |
| F5 | **Mixed conventions inside files**: three date formats, dt/ha in one rep, kg/plot from the CRO, sentinels `999`, `NA`, `-`; one CRO harvest date "TBC". | DQ-C01, DQ-V01, DQ-V02 | 33 values missing, 13 out of range, 4 undated; each needs a site check. |
| F6 | **Plausible but wrong values**: 3 root yields 50 % above their trial median pass the range check but not the statistical one. | DQ-A01 | Range checks alone miss them; they would inflate an entry's mean by ~10 %. |
| F7 | **ZM2025-DE-REG grain yield is not usable for ranking**: residual CV 19.2 % (limit 12 %), repeatability 0.0. | trial quality | Rankings from this site are noise; across-location means are diluted. |

## Recommendations (ordered by effort vs. impact)

1. **Picklists, not free text** for germplasm and location in the field book app and the CRO template, fed from the
   masters (fixes F1 and most of F5). *Owner: digital product team.*
2. **Register before sowing**: experimental lines get a master entry when the trial plan is made (F2).
   *Owner: germplasm curator.*
3. **Contract clauses with the partner lab and CRO**: percent not fraction; plot area and units on the template;
   ISO dates. `bds validate` rejects a non-conforming file on arrival (F3, F5). *Owner: lab coordinator, trials coordinator.*
4. **Replace, don't append** for corrected uploads (F4). *Owner: data engineer.*
5. **Review DE-REG maize with the site**: field heterogeneity, harvest problems or plot mix-ups; consider dropping it
   from the across-location analysis this season (F7). *Owner: maize breeding lead.*
6. **Clear the review queue every week**: 8 decisions this season; each confirmed spelling becomes a synonym, so the
   queue shrinks every season. *Owner: germplasm curator, supported by the steward.*

## Breeding signal, once data is clean
- Sugar beet: KWS-SB-1013 leads at 105.9 % of checks for white sugar yield across 5 locations, driven by high sugar
  content (18.8 %), with moderate Cercospora susceptibility (4.1).
- KWS-SB-1003 combines 103.3 % of checks with good Cercospora resistance (2.7): a candidate for high-pressure
  regions such as FR-CHR.
- Maize: KWS-ZM-2004 at 116.0 % of checks, but with the highest grain moisture of the top three (25.2 %). Compare
  maturity before advancing.

*All data is synthetic; the numbers demonstrate the method, not real varieties.*
