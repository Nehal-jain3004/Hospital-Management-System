USE hms;
INSERT INTO department VALUES (1,'Cardiology',2),(2,'Orthopedics',1),(3,'General Medicine',1),(4,'Pediatrics',3);
INSERT INTO doctor VALUES
(1,1,'Dr. Rakesh Verma','Cardiologist','9000000001','rakesh@hms.edu',TRUE),
(2,2,'Dr. Sneha Patel','Orthopedic Surgeon','9000000002','sneha@hms.edu',TRUE),
(3,3,'Dr. Amit Joshi','Physician','9000000003','amit@hms.edu',TRUE),
(4,4,'Dr. Neha Gupta','Pediatrician','9000000004','neha@hms.edu',TRUE);
INSERT INTO patient VALUES
(1,'Asha Sharma','F','1990-05-14','9999999001','asha@example.com','Indore'),
(2,'Rohit Mehta','M','1985-11-02','9999999002','rohit@example.com','Bhopal'),
(3,'Priya Singh','F','2015-03-21','9999999003',NULL,'Rewa'),
(4,'Karan Yadav','M','1972-08-09','9999999004','karan@example.com','Satna'),
(5,'Meena Tiwari','F','1960-01-30','9999999005',NULL,'Rewa');
INSERT INTO room VALUES (1,'G-101','General',800.00),(2,'G-102','General',800.00),(3,'P-201','Private',2000.00),(4,'I-301','ICU',5000.00);
INSERT INTO appointment(patient_id,doctor_id,appt_date,appt_time,status,reason) VALUES
(1,3,'2026-11-18','10:00:00','COMPLETED','Fever and cough'),
(2,2,'2026-11-19','11:30:00','COMPLETED','Knee pain'),
(3,4,'2026-11-21','09:30:00','BOOKED','Routine check-up'),
(4,1,'2026-11-22','12:00:00','BOOKED','Chest discomfort');
INSERT INTO admission(patient_id,room_id,doctor_id,admit_date,discharge_date,diagnosis) VALUES
(2,3,2,'2026-11-10','2026-11-15','Knee ligament repair'),
(4,4,1,'2026-11-17',NULL,'Cardiac observation'),
(5,1,3,'2026-11-19',NULL,'Viral fever');
INSERT INTO bill(admission_id,room_charges,doctor_fee,medicine_charges,total_amount,paid,bill_date) VALUES
(1,10000.00,3000.00,2500.00,15500.00,TRUE,'2026-11-15');
