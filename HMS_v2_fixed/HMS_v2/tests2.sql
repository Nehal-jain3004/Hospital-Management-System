USE hms;
SELECT '--- T4 Double-book doctor slot (patient 2 tries doctor 3 at 10:00 on 2026-11-18, already taken)' AS test;
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time) VALUES (2,3,'2026-11-18','10:00:00');
