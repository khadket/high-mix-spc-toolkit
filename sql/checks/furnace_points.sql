-- Control thermocouple readings per firing and zone, with the deviation from
-- setpoint. SIMULATED data.

SELECT firing_id,
       furnace_id,
       zone,
       setpoint_c,
       tc_mean_c,
       tc_mean_c - setpoint_c AS tc_dev_c,
       start_ts
FROM furnace_log
ORDER BY furnace_id, zone, start_ts;
