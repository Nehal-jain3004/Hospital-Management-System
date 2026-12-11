USE hms;
SELECT '--- T11 Login account linked to two people (role/ID rule)' AS test;
INSERT INTO users(username,password_hash,role,patient_id,doctor_id) VALUES ('bad','x','PATIENT',1,1);
