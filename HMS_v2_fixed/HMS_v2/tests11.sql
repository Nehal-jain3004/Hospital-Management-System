USE hms;
-- T13 must FAIL: patient 4 is already admitted (admission 2, ICU) - a second active admission is rejected
SELECT '--- T13 Same patient admitted to a second room (must fail: uq_patient_one_active)' AS test;
INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,diagnosis) VALUES (4,2,1,CURRENT_DATE,'duplicate admission');
