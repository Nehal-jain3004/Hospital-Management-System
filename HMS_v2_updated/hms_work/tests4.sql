USE hms;
SELECT '--- T6 Discharge before admit' AS test;
UPDATE admission SET discharge_date='2026-11-01' WHERE admission_id=2;
