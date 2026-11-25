-- Reconciliation: the dispensing station's own log against the lab database.
-- SIMULATED data.
--
-- Flags three kinds of problem:
--   value_mismatch     both records exist but the masses disagree
--   not_uploaded       the station dispensed a dose the lab database never got
--   no_station_record  the lab database holds a dose the station never logged
--
-- The two tables have different keys, so doses are matched on what they are:
-- (run_id, precursor).
--
-- prev_on_station_g is the previous dose on the same station. It helps tell a
-- "stale value" error apart from other kinds. LAG() is a window function: it
-- reads a value from the previous row in the stated order, without a self-join.
--
-- :tolerance_g is half the balance resolution. Anything larger is a real
-- disagreement, not rounding.

WITH station AS (
    SELECT d.*,
           LAG(d.dispensed_mass_g) OVER (
               PARTITION BY d.station_id
               ORDER BY d.dispensed_ts, d.dispense_id
           ) AS prev_on_station_g
    FROM dispense_log AS d
)
SELECT 'value_mismatch'                    AS issue,
       s.run_id, s.precursor, s.station_id, s.dispense_id, u.record_id,
       s.target_mass_g, s.dispensed_mass_g, u.recorded_mass_g,
       u.recorded_mass_g - s.dispensed_mass_g AS diff_g,
       s.prev_on_station_g,
       u.uploaded_ts                       AS ts
FROM station AS s
JOIN uploaded_records AS u
  ON u.run_id = s.run_id AND u.precursor = s.precursor
WHERE ABS(u.recorded_mass_g - s.dispensed_mass_g) > :tolerance_g

UNION ALL

SELECT 'not_uploaded',
       s.run_id, s.precursor, s.station_id, s.dispense_id, NULL,
       s.target_mass_g, s.dispensed_mass_g, NULL,
       NULL,
       s.prev_on_station_g,
       s.dispensed_ts
FROM station AS s
LEFT JOIN uploaded_records AS u
  ON u.run_id = s.run_id AND u.precursor = s.precursor
WHERE u.record_id IS NULL

UNION ALL

SELECT 'no_station_record',
       u.run_id, u.precursor, NULL, NULL, u.record_id,
       u.target_mass_g, NULL, u.recorded_mass_g,
       NULL,
       NULL,
       u.uploaded_ts
FROM uploaded_records AS u
LEFT JOIN dispense_log AS d
  ON d.run_id = u.run_id AND d.precursor = u.precursor
WHERE d.dispense_id IS NULL

ORDER BY ts;
