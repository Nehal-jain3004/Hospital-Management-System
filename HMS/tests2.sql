USE hms;
SELECT '--- T4 Double-book doctor slot' AS test;
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time) VALUES (1,3,'2026-11-18','10:00:00');
