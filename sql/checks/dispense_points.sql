-- Every dose as the dispensing station logged it, in time order per station.
-- SIMULATED data. Charts of dispensing read the station's own log, because
-- they monitor the equipment, not the upload path.

SELECT dispense_id,
       run_id,
       station_id,
       precursor,
       target_mass_g,
       dispensed_mass_g,
       dispensed_ts
FROM dispense_log
ORDER BY station_id, dispensed_ts, dispense_id;
