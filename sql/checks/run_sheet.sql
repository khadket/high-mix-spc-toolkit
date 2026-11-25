-- One row per run, with what was measured next to what its recipe predicts.
-- SIMULATED data.
--
-- Input masses come from uploaded_records, because those are the masses the
-- lab has on record. If an upload is wrong, the expected recovered mass is
-- wrong too, which is one way upload errors become visible downstream.
--
-- expected_recovered_g = (mass that survives firing) x (recipe's expected recovery)
-- where the mass that survives firing = sum of each powder x (1 - its CO2 loss).

WITH uploaded_mass AS (
    SELECT u.run_id,
           SUM(u.recorded_mass_g)                              AS m_in_g,
           SUM(u.recorded_mass_g * (1 - p.volatile_loss_frac)) AS m_stable_g
    FROM uploaded_records AS u
    JOIN precursors AS p USING (precursor)
    GROUP BY u.run_id
)
SELECT r.run_id,
       r.sample_id,
       r.recipe_id,
       r.firing_id,
       f.furnace_id,
       r.zone,
       r.position,
       r.unload_ts,
       c.measured_ts,
       m.m_in_g,
       m.m_stable_g,
       r.recovered_mass_g,
       rc.expected_recovery_frac,
       m.m_stable_g * rc.expected_recovery_frac AS expected_recovered_g,
       c.d50_um,
       rc.expected_d50_um
FROM runs AS r
JOIN recipes          AS rc USING (recipe_id)
JOIN furnace_log      AS f  ON f.firing_id = r.firing_id AND f.zone = r.zone
JOIN uploaded_mass    AS m  USING (run_id)
JOIN characterization AS c  USING (sample_id)
ORDER BY r.unload_ts, r.run_id;
