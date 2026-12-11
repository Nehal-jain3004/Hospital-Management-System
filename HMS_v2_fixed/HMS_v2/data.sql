USE hms;
INSERT INTO department VALUES (1,'Cardiology',2),(2,'Orthopedics',1),(3,'General Medicine',1),(4,'Pediatrics',3);
INSERT INTO doctor VALUES
(1,1,'Dr. Rakesh Verma','Cardiologist','9000000001','rakesh@hms.edu',TRUE),
(2,2,'Dr. Sneha Patel','Orthopedic Surgeon','9000000002','sneha@hms.edu',TRUE),
(3,3,'Dr. Amit Joshi','Physician','9000000003','amit@hms.edu',TRUE),
(4,4,'Dr. Neha Gupta','Pediatrician','9000000004','neha@hms.edu',TRUE);
INSERT INTO doctor_schedule VALUES
(1,'09:00:00','17:00:00'),(2,'09:00:00','17:00:00'),(3,'09:00:00','17:00:00'),(4,'10:00:00','14:00:00');
INSERT INTO patient VALUES
(1,'Asha Sharma','F','1990-05-14','9999999001','asha@example.com','Indore'),
(2,'Rohit Mehta','M','1985-11-02','9999999002','rohit@example.com','Bhopal'),
(3,'Priya Singh','F','2015-03-21','9999999003',NULL,'Rewa'),
(4,'Karan Yadav','M','1972-08-09','9999999004','karan@example.com','Satna'),
(5,'Meena Tiwari','F','1960-01-30','9999999005',NULL,'Rewa');
INSERT INTO staff VALUES
(1,'Sunita Rao','Receptionist','9100000001','sunita@hms.edu'),
(2,'Manoj Kale','Billing Clerk','9100000002','manoj@hms.edu');
INSERT INTO users(username,password_hash,role,patient_id,doctor_id,staff_id) VALUES
('asha','pbkdf2:sha256:1000000$64oce50COI25DphW$4f395eb9b4a36a94c90d4adb87b29efa3fe463b7a301105bdae78b3791370e46','PATIENT',1,NULL,NULL),
('rohit','pbkdf2:sha256:1000000$LJM7l9ruZylcrJcg$9728cb7029c6bf4e247fe86d6ce5b142ec231a13baa6a5c14673d602524abbc7','PATIENT',2,NULL,NULL),
('priya','pbkdf2:sha256:1000000$977XxurUGuOzAiNO$4efdc7ff5312ddde8ce889b59fa1c1095c4bfaf82dc0e0f99b101f1e7061584b','PATIENT',3,NULL,NULL),
('karan','pbkdf2:sha256:1000000$NzUMOyctZWp1i7Kc$9b3513a52a5002512f4a19b678220d9e96e932f8804908e2506d343fbd8d16ec','PATIENT',4,NULL,NULL),
('meena','pbkdf2:sha256:1000000$XEdIjnVye8oeq6JN$fae851a6aea1ff61f5c40d40fdeda1b858f0671d978fb1ac403998d438e0ddd0','PATIENT',5,NULL,NULL),
('rakesh','pbkdf2:sha256:1000000$endCJqRICDNx2NXt$072a3da49e3604746f6831c8cfcb7462f4ffd0fc866e0fd7044c6dbd066b4d5a','DOCTOR',NULL,1,NULL),
('sneha','pbkdf2:sha256:1000000$m4wLoiDAyd4Xts95$085bfb93ffbf56fa39cec6b8550b83ad8a970a1c3df517bb29412499f74f040e','DOCTOR',NULL,2,NULL),
('amit','pbkdf2:sha256:1000000$0XWZhFMTAMV0buuh$3ab5267ec3f739e6846ffcd53bdb08a044a629792f7c59c01bbea4c1bb51e57c','DOCTOR',NULL,3,NULL),
('neha','pbkdf2:sha256:1000000$h7N7GKjtXZBO2KgM$6fdf296ae08b18a140ce14b9dd974e4ffff78ead17fc63b2cd9b976a9915d785','DOCTOR',NULL,4,NULL),
('sunita','pbkdf2:sha256:1000000$gZbsDI2V8O1rkMl3$571a43d7b7941178c230830cda045241ae1921ba56477732a5ab608417b3d86f','STAFF',NULL,NULL,1),
('manoj','pbkdf2:sha256:1000000$Krz5RyTH6NhGknCw$f9828cdb826a1116314c30d82303b2256d264a7d42412d581f85322f82dabe71','STAFF',NULL,NULL,2);
INSERT INTO room VALUES (1,'G-101','General',800.00),(2,'G-102','General',800.00),(3,'P-201','Private',2000.00),(4,'I-301','ICU',5000.00);
-- past appointments (history)
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,status,reason,decision_note,decided_at) VALUES
(1,3,'2026-11-18','10:00:00','COMPLETED','Fever and cough','Approved',NOW()),
(2,2,'2026-11-19','11:30:00','COMPLETED','Knee pain','Approved',NOW()),
(3,4,'2026-11-21','10:30:00','COMPLETED','Routine check-up','Approved',NOW()),
(4,1,'2026-11-22','12:00:00','COMPLETED','Chest discomfort','Approved',NOW());
-- live demo appointments (dates are relative to today so the demo always has data)
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,status,reason,decision_note,decided_at) VALUES
(1,3,DATE_ADD(CURRENT_DATE, INTERVAL 1 DAY),'10:20:00','PENDING','Follow-up for fever',NULL,NULL),
(4,1,DATE_ADD(CURRENT_DATE, INTERVAL 1 DAY),'11:00:00','PENDING','Chest pain follow-up',NULL,NULL),
(3,4,DATE_ADD(CURRENT_DATE, INTERVAL 2 DAY),'10:30:00','PENDING','Vaccination advice',NULL,NULL),
(2,2,DATE_ADD(CURRENT_DATE, INTERVAL 1 DAY),'09:40:00','APPROVED','Knee review','Approved',NOW()),
(5,3,CURRENT_DATE,'16:50:00','APPROVED','BP check','Approved',NOW());
INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,discharge_date,diagnosis) VALUES
(2,3,2,'2026-11-10','2026-11-15','Knee ligament repair'),
(4,4,1,'2026-11-17',NULL,'Cardiac observation'),
(5,1,3,'2026-11-19',NULL,'Viral fever');
INSERT INTO bill(admission_id,room_charges,doctor_fee,medicine_charges,total_amount,paid,bill_date) VALUES
(1,10000.00,3000.00,2500.00,15500.00,TRUE,'2026-11-15');
