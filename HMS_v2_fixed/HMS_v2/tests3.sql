USE hms;
SELECT '--- T5 Invalid FK (patient 99)' AS test;
INSERT INTO admission(patient_id,room_id,doctor_id,admit_date) VALUES (99,1,1,'2026-11-22');
