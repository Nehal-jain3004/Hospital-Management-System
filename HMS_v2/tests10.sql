USE hms;
-- This one must SUCCEED: a rejected/withdrawn slot becomes free again
SELECT '--- T12 Doctor withdraws appointment 8, slot becomes bookable again, status change is logged by trigger' AS test;
UPDATE appointment SET status='WITHDRAWN', decision_note='Doctor on emergency duty', decided_at=NOW() WHERE status='APPROVED' AND doctor_id=2 AND appt_date > CURRENT_DATE;
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time)
SELECT 5,2,appt_date,appt_time FROM appointment WHERE status='WITHDRAWN' AND doctor_id=2 ORDER BY appointment_id DESC LIMIT 1;
SELECT appointment_id, old_status, new_status, note, logged_at FROM appointment_log ORDER BY log_id DESC LIMIT 4;
