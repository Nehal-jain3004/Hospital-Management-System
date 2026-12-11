USE hms;
SELECT '--- T8 Discharge + bill (admission 2, discharge 2026-11-22)' AS test;
START TRANSACTION;
UPDATE admission SET discharge_date='2026-11-22' WHERE admission_id=2 AND discharge_date IS NULL;
SELECT ROW_COUNT() AS rows_updated;
INSERT INTO bill(admission_id,room_charges,doctor_fee,medicine_charges,total_amount,bill_date)
SELECT a.admission_id, DATEDIFF(a.discharge_date,a.admit_date)*r.daily_charge, 2500, 1800,
       DATEDIFF(a.discharge_date,a.admit_date)*r.daily_charge+2500+1800, a.discharge_date
FROM admission a JOIN room r ON r.room_id=a.room_id WHERE a.admission_id=2;
COMMIT;
SELECT * FROM bill WHERE admission_id=2;
