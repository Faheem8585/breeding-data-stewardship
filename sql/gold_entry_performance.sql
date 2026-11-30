-- Entry performance across locations, expressed as % of the mean of the commercial
-- checks at the same location (the usual way variety trials are compared, because it
-- removes the location effect). Simple means: a production version would use
-- BLUEs from a mixed model, but the data contract is the same.
CREATE OR REPLACE TABLE gold_entry_performance AS
WITH loc_means AS (
    SELECT g.crop, g.location_code, g.germplasm_id, m.accepted_name, m.entry_type,
           count(*)                         AS n_plots,
           avg(white_sugar_yield_t_ha)      AS wsy,
           avg(root_yield_t_ha)             AS ry,
           avg(sugar_content_pct)           AS sc,
           avg(cercospora_score)            AS cls,
           avg(grain_yield_t_ha)            AS gy,
           avg(grain_moisture_pct)          AS gm
    FROM gold_plot_traits g
    JOIN germplasm_master m USING (germplasm_id)
    GROUP BY ALL
),
check_means AS (
    SELECT crop, location_code,
           avg(wsy) AS wsy_chk, avg(ry) AS ry_chk, avg(sc) AS sc_chk, avg(gy) AS gy_chk
    FROM loc_means WHERE entry_type = 'check'
    GROUP BY ALL
)
SELECT l.crop, l.germplasm_id, l.accepted_name, l.entry_type,
       count(DISTINCT l.location_code)                 AS n_locations,
       sum(l.n_plots)                                  AS n_plots,
       round(avg(l.wsy), 2)                            AS white_sugar_yield_t_ha,
       round(avg(100 * l.wsy / c.wsy_chk), 1)          AS wsy_pct_of_checks,
       round(avg(100 * l.ry  / c.ry_chk), 1)           AS root_yield_pct_of_checks,
       round(avg(l.sc), 2)                             AS sugar_content_pct,
       round(avg(l.cls), 1)                            AS cercospora_score,
       round(avg(l.gy), 2)                             AS grain_yield_t_ha,
       round(avg(100 * l.gy / c.gy_chk), 1)            AS grain_yield_pct_of_checks,
       round(avg(l.gm), 1)                             AS grain_moisture_pct
FROM loc_means l
JOIN check_means c USING (crop, location_code)
GROUP BY ALL
ORDER BY crop, coalesce(wsy_pct_of_checks, grain_yield_pct_of_checks) DESC;
