USE hms;
SELECT '--- T1 Admit available room (room 2 / patient 1)' AS test;
START TRANSACTION;
SELECT room_id FROM room WHERE room_id=2 FOR UPDATE;
INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,diagnosis)
SELECT 1,2,3,CURRENT_DATE,'Observation'
WHERE EXISTS (SELECT 1 FROM doctor WHERE doctor_id=3 AND is_active=TRUE)
AND NOT EXISTS (SELECT 1 FROM admission WHERE room_id=2 AND discharge_date IS NULL);
SELECT ROW_COUNT() AS rows_inserted;
COMMIT;
SELECT '--- T2 Admit occupied room 4 (must insert 0 rows)' AS test;
START TRANSACTION;
SELECT room_id FROM room WHERE room_id=4 FOR UPDATE;
INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,diagnosis)
SELECT 3,4,1,CURRENT_DATE,'Test'
WHERE EXISTS (SELECT 1 FROM doctor WHERE doctor_id=1 AND is_active=TRUE)
AND NOT EXISTS (SELECT 1 FROM admission WHERE room_id=4 AND discharge_date IS NULL);
SELECT ROW_COUNT() AS rows_inserted;
ROLLBACK;
SELECT '--- T3 Duplicate doctor email' AS test;
INSERT INTO doctor VALUES (9,1,'Dr. X','Cardiologist','9','rakesh@hms.edu',TRUE);
