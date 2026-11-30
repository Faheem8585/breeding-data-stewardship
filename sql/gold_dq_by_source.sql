-- Data-quality health per source system and site: the view a steward reviews with
-- each source owner.
CREATE OR REPLACE TABLE gold_dq_by_source AS
SELECT s.source_system,
       coalesce(s.location_code, 'unresolved')                      AS location_code,
       count(*)                                                     AS observations,
       count(*) FILTER (WHERE s.is_quarantined)                     AS quarantined,
       count(*) FILTER (WHERE s.is_duplicate_removed)               AS duplicates_removed,
       count(*) FILTER (WHERE s.dq_rules_failed IS NOT NULL)        AS with_any_finding,
       round(100.0 * count(*) FILTER (WHERE NOT s.is_quarantined AND NOT s.is_duplicate_removed)
             / count(*), 1)                                         AS usable_pct
FROM silver_observations s
GROUP BY ALL
ORDER BY source_system, location_code;
