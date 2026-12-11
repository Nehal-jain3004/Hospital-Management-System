USE hms;
-- Report A: room occupancy (JOIN + LEFT JOIN)
SELECT r.room_no, r.room_type, r.daily_charge,
       CASE WHEN a.admission_id IS NULL THEN 'Available' ELSE 'Occupied' END AS status
FROM room r LEFT JOIN admission a ON a.room_id=r.room_id AND a.discharge_date IS NULL ORDER BY r.room_no;
-- Report B: current in-patients
SELECT p.name AS patient, r.room_no, d.name AS doctor, a.admit_date, DATEDIFF(CURRENT_DATE,a.admit_date) AS days_admitted
FROM admission a JOIN patient p ON p.patient_id=a.patient_id JOIN room r ON r.room_id=a.room_id
JOIN doctor d ON d.doctor_id=a.doctor_id WHERE a.discharge_date IS NULL ORDER BY days_admitted DESC;
-- Report C: doctor workload (GROUP BY)
SELECT d.name, dep.dept_name, COUNT(DISTINCT ap.appointment_id) AS appointments, COUNT(DISTINCT ad.admission_id) AS admissions
FROM doctor d JOIN department dep ON dep.dept_id=d.dept_id
LEFT JOIN appointment ap ON ap.doctor_id=d.doctor_id LEFT JOIN admission ad ON ad.doctor_id=d.doctor_id
GROUP BY d.doctor_id,d.name,dep.dept_name ORDER BY d.name;
-- Report D: patient history
SELECT 'Appointment' AS type, ap.appt_date AS on_date, d.name AS doctor, ap.reason AS detail
FROM appointment ap JOIN doctor d ON d.doctor_id=ap.doctor_id WHERE ap.patient_id=2
UNION ALL SELECT 'Admission', a.admit_date, d.name, a.diagnosis FROM admission a JOIN doctor d ON d.doctor_id=a.doctor_id WHERE a.patient_id=2
ORDER BY on_date DESC;
-- Report E: billing summary (aggregation)
SELECT COUNT(*) AS bills, SUM(total_amount) AS total_billed, SUM(IF(paid,total_amount,0)) AS collected FROM bill;
-- Report F: appointment workflow summary (GROUP BY)
SELECT status, COUNT(*) AS appointments FROM appointment GROUP BY status ORDER BY appointments DESC;
-- Report G: how each doctor handled requests
SELECT d.name AS doctor, SUM(ap.status='PENDING') AS pending, SUM(ap.status IN ('APPROVED','COMPLETED')) AS approved,
       SUM(ap.status='REJECTED') AS rejected, SUM(ap.status='WITHDRAWN') AS withdrawn
FROM doctor d LEFT JOIN appointment ap ON ap.doctor_id=d.doctor_id GROUP BY d.doctor_id, d.name ORDER BY d.name;
-- Report H: audit trail written by the triggers
SELECT l.log_id, l.appointment_id, l.old_status, l.new_status, l.note, l.logged_at FROM appointment_log l ORDER BY l.log_id DESC LIMIT 20;
