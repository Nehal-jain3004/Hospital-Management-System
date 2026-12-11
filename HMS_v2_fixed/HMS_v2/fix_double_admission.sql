-- Run this ONCE on your existing database (no need to re-run schema.sql / data.sql).
-- 1) keeps each patient's FIRST active admission and removes the extra active ones that have no bill yet
-- 2) adds the database rule: a patient can have only one current admission
USE hms;
DELETE a FROM admission a
JOIN admission b ON b.patient_id = a.patient_id AND b.discharge_date IS NULL AND b.admission_id < a.admission_id
WHERE a.discharge_date IS NULL
  AND NOT EXISTS (SELECT 1 FROM bill WHERE bill.admission_id = a.admission_id);

ALTER TABLE admission
  ADD COLUMN active_key TINYINT GENERATED ALWAYS AS (IF(discharge_date IS NULL, 1, NULL)) STORED,
  ADD CONSTRAINT uq_patient_one_active UNIQUE (patient_id, active_key);

SELECT admission_id, patient_id, room_id, admit_date, discharge_date FROM admission ORDER BY admission_id;
