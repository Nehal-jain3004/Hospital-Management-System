USE hms;
-- New rules of the portal (all of these must be REJECTED by the database)
SELECT '--- T9 Same patient, second appointment on the same day (patient 1 already has one tomorrow)' AS test;
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time)
VALUES (1,2,DATE_ADD(CURRENT_DATE, INTERVAL 1 DAY),'14:00:00');
