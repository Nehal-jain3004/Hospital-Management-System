USE hms;
SELECT '--- T10 Time not on a 10-minute slot (10:05)' AS test;
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time)
VALUES (3,2,DATE_ADD(CURRENT_DATE, INTERVAL 3 DAY),'10:05:00');
