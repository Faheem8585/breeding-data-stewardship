# Using the data-quality dashboard (for breeders and trial managers)

**Open:** `output/data_quality_dashboard.html` (rebuilt on every pipeline run).

1. **Top row**: how much of this season's data is usable. Below ~95 % usable, check the source and site panel
   before comparing entries.
2. **Findings by rule**: red ▲ = held back (quarantined), yellow ● = usable but needs someone to confirm. Hover a
   bar to see who owns the fix.
3. **Usable by source and site**: a site well below the others usually has one systematic cause (a re-upload,
   wrong unit). Fix that once instead of correcting single values.
4. **What the steward has to do**: if your name is in *owner*, this is your list. Confirming a fuzzy match adds the
   spelling as a synonym, so the same message does not appear next season.
5. **Performance charts**: entries are shown as % of the check mean at each location, averaged over locations.
   Bars to the right beat the checks. Hover for root yield, sugar content and disease score. Open *Table view*
   to copy the numbers.

**FAQ**

- *Why is my plot missing from the performance chart?* It has a critical finding — search the quarantine log for
  the plot ID.
- *Why is white sugar yield empty for a plot?* Either root yield or the lab sugar result failed a check, or the
  lab result is missing (rule DQ-C02).
