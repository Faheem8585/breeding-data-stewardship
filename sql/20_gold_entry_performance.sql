-- Entry performance across locations, expressed as % of the mean of the commercial
-- checks at the same location (the usual way variety trials are compared, because it
-- removes the location effect). Simple means: a production version would use
-- BLUEs from a mixed model, but the output contract stays the same.
--
-- Averages are computed on DECIMAL values: floating-point sums depend on the order in
-- which parallel threads add them, which can flip a published value at the rounding
-- boundary between two runs on the same data.
CREATE OR REPLACE MACRO dmean(x) AS avg(x::DECIMAL(18, 6))::DOUBLE;

CREATE OR REPLACE TABLE gold_entry_performance AS
WITH loc_means AS (
    SELECT g.crop, g.location_code, g.germplasm_id, m.accepted_name, m.entry_type,
           count(*)                          AS n_plots,
           dmean(white_sugar_yield_t_ha)     AS wsy,
           dmean(root_yield_t_ha)            AS ry,
           dmean(sugar_content_pct)          AS sc,
           dmean(cercospora_score)           AS cls,
           dmean(grain_yield_t_ha)           AS gy,
           dmean(grain_moisture_pct)         AS gm
    FROM gold_plot_traits g
    JOIN germplasm_master m USING (germplasm_id)
    GROUP BY ALL
),
check_means AS (
    SELECT crop, location_code,
           dmean(wsy) AS wsy_chk, dmean(ry) AS ry_chk, dmean(gy) AS gy_chk
    FROM loc_means WHERE entry_type = 'check'
    GROUP BY ALL
)
SELECT l.crop, l.germplasm_id, l.accepted_name, l.entry_type,
       count(DISTINCT l.location_code)                     AS n_locations,
       sum(l.n_plots)                                      AS n_plots,
       round(dmean(l.wsy), 2)                              AS white_sugar_yield_t_ha,
       round(dmean(100 * l.wsy / c.wsy_chk), 1)            AS wsy_pct_of_checks,
       round(dmean(100 * l.ry  / c.ry_chk), 1)             AS root_yield_pct_of_checks,
       round(dmean(l.sc), 2)                               AS sugar_content_pct,
       round(dmean(l.cls), 1)                              AS cercospora_score,
       round(dmean(l.gy), 2)                               AS grain_yield_t_ha,
       round(dmean(100 * l.gy / c.gy_chk), 1)              AS grain_yield_pct_of_checks,
       round(dmean(l.gm), 1)                               AS grain_moisture_pct
FROM loc_means l
JOIN check_means c USING (crop, location_code)
GROUP BY ALL
ORDER BY crop, coalesce(wsy_pct_of_checks, grain_yield_pct_of_checks) DESC, accepted_name;
