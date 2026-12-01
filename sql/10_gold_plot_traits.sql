-- One row per plot, traits as columns. Only trusted observations: not quarantined,
-- not a removed duplicate. White sugar yield is derived here, at plot level, so it
-- is only computed when BOTH inputs passed quality checks.
CREATE OR REPLACE TABLE gold_plot_traits AS
WITH trusted AS (
    SELECT * FROM silver_observations
    WHERE NOT is_quarantined AND NOT is_duplicate_removed
),
plot_dim AS (   -- germplasm and location come from field records, not from the lab
    SELECT plot_id,
           min(trial_id)      AS trial_id,
           min(crop)          AS crop,
           min(location_code) AS location_code,
           min(germplasm_id)  AS germplasm_id,
           min(rep)           AS rep
    FROM trusted
    WHERE germplasm_match NOT IN ('inherited', 'orphan')
    GROUP BY plot_id
)
SELECT p.*,
       max(CASE WHEN t.trait_id = 'SB_RY'  THEN value END) AS root_yield_t_ha,
       max(CASE WHEN t.trait_id = 'SB_SC'  THEN value END) AS sugar_content_pct,
       max(CASE WHEN t.trait_id = 'SB_PC'  THEN value END) AS plant_count,
       max(CASE WHEN t.trait_id = 'SB_BO'  THEN value END) AS bolting_pct,
       max(CASE WHEN t.trait_id = 'SB_CLS' THEN value END) AS cercospora_score,
       round(max(CASE WHEN t.trait_id = 'SB_RY' THEN value END)
           * max(CASE WHEN t.trait_id = 'SB_SC' THEN value END) / 100, 2) AS white_sugar_yield_t_ha,
       max(CASE WHEN t.trait_id = 'ZM_GY'  THEN value END) AS grain_yield_t_ha,
       max(CASE WHEN t.trait_id = 'ZM_GM'  THEN value END) AS grain_moisture_pct,
       max(CASE WHEN t.trait_id = 'ZM_PH'  THEN value END) AS plant_height_cm,
       max(CASE WHEN t.trait_id = 'ZM_LO'  THEN value END) AS lodging_pct
FROM plot_dim p
JOIN trusted t USING (plot_id)
GROUP BY ALL
ORDER BY p.plot_id;
