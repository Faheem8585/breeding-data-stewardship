# Findings and recommendations: 2025 trial data

*Memo to: sugar beet and maize breeding leads, lab coordinator, digital product team*

## Summary
1,235 raw records from three systems became 1,640 standardised observations. **95.4 % are usable for analysis
without manual work.** The remaining 4.6 % come from five root causes, all fixable at the source rather than
by cleaning data every season.

## Findings

| # | Finding | Evidence | Impact |
|---|---|---|---|
| F1 | **Germplasm names are typed, not picked.** 19 % of field book and 27 % of maize spreadsheet names are not in accepted form. Most are resolved automatically, but 25 observations needed a fuzzy match (letter `l` for digit `1`) and 12 could not be matched safely. | DQ-R01, DQ-R02 | Wrong or missing entries in variety comparisons; checks (`ZM02`) silently lost. |
| F2 | **Unregistered experimental codes** (`KWS-ZM-2001X`, `-2009X`) appear in trial data. A naive fuzzy match would have merged them into their parent lines. | DQ-R01 | Risk of mixing two genotypes in one mean, which could change selection decisions. |
| F3 | **Partner lab reports sugar content as a fraction.** All 53 FR-CHR results arrive as 0.17–0.20. | DQ-V03 | Without the rule, white sugar yield at FR-CHR would be 100× too small. |
| F4 | **Duplicate upload at DE-KWZ** (24 rows), currently identical, so removed safely. | DQ-U01 | If a correction is uploaded as an append, conflicting values will appear. |
| F5 | **Mixed conventions inside one file**: three date formats, dt/ha in one rep, sentinels `999`, `NA`, `-`. | DQ-C01, DQ-V02 | 32 values lost and 8 implausible values; each needs a site check. |

## Recommendations (ordered by effort vs. impact)

1. **Picklists, not free text** for germplasm and location in the field book app, fed from the masters
   (fixes F1 and most of F5). *Owner: digital product team.*
2. **Register before sowing**: experimental lines get a master entry when the trial plan is made, not after
   harvest (F2). *Owner: germplasm curator.*
3. **Unit clause in the lab data contract** and a one-line schema check at ingest that rejects files where
   `sugar_pct ≤ 1` (F3). *Owner: lab coordinator.*
4. **Replace, don't append** for corrected uploads; the platform keeps versions (F4). *Owner: data engineer.*
5. **Add confirmed spellings as synonyms**: each confirmed fuzzy match becomes a synonym, so the review queue
   shrinks each season. *Owner: germplasm curator, supported by the steward.*

## Breeding signal, once data is clean
- Sugar beet: KWS-SB-1013 leads at 104.4 % of checks for white sugar yield, combining high sugar content
  (18.7 %) with moderate Cercospora susceptibility (3.8).
- KWS-SB-1003 has the best Cercospora resistance (2.5) at 102.3 % of checks, a candidate for high-pressure regions
  such as FR-CHR.
- Maize: KWS-ZM-2004 at 115.5 % of checks; compare grain moisture before advancing, as later maturity can
  inflate yield.

*All data is synthetic; the numbers show the method, not real varieties.*
